"""Persistencia y consultas analíticas de Solemne II sobre el Kimball de Solemne I.

Carga FACT_SALES, dimensiones y Data Marts desde Parquet a SQLite por lotes.
Incluye filtros parametrizados para tiempo, región, cliente, producto y operación.
"""
from __future__ import annotations

import datetime as dt
import os
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import pyarrow as pa
import pyarrow.dataset as ds

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MARTS_DIR = PROJECT_ROOT / "marts"
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "solemne_ii.sqlite3"
TEMP_DB_PATH = DATA_DIR / "solemne_ii.loading.sqlite3"
BATCH_SIZE = 40_000

REQUIRED_FILES = {
    "fact_sales": MARTS_DIR / "fact_sales.parquet",
    "mart_lead_time": MARTS_DIR / "mart_lead_time.parquet",
    "mart_region_financial": MARTS_DIR / "mart_region_financial.parquet",
    "mart_manufacturer": MARTS_DIR / "mart_manufacturer.parquet",
    "dim_customer": MARTS_DIR / "dim_customer.parquet",
    "dim_supplier": MARTS_DIR / "dim_supplier.parquet",
    "dim_part": MARTS_DIR / "dim_part.parquet",
    "dim_time": MARTS_DIR / "dim_time.parquet",
}
LOOKUP_DATASETS = {
    "dim_nation": DATA_DIR / "parquet" / "nation",
    "dim_region": DATA_DIR / "parquet" / "region",
}

DATE_FIELDS = {
    "order_date": "f.o_orderdate",
    "ship_date": "f.l_shipdate",
    "commit_date": "f.l_commitdate",
    "receipt_date": "f.l_receiptdate",
}
FREQUENCIES = {
    "Día": lambda d: f"date({d})",
    "Semana": lambda d: f"date({d}, '-' || ((CAST(strftime('%w', {d}) AS INTEGER) + 6) % 7) || ' days')",
    "Mes": lambda d: f"strftime('%Y-%m-01', {d})",
    "Trimestre": lambda d: f"strftime('%Y', {d}) || '-T' || CAST(((CAST(strftime('%m', {d}) AS INTEGER) - 1) / 3) + 1 AS INTEGER)",
    "Año": lambda d: f"strftime('%Y', {d}) || '-01-01'",
}

JOIN_SQL = """
FROM fact_sales f
LEFT JOIN dim_customer c ON f.customer_key = c.customer_key
LEFT JOIN dim_nation n ON c.c_nationkey = n.n_nationkey
LEFT JOIN dim_region r ON n.n_regionkey = r.r_regionkey
LEFT JOIN dim_part p ON f.part_key = p.part_key
LEFT JOIN dim_supplier s ON f.supplier_key = s.supplier_key
"""

LIST_FILTER_COLUMNS = {
    "regions": "r.r_name",
    "nations": "n.n_name",
    "market_segments": "c.c_mktsegment",
    "manufacturers": "p.p_mfgr",
    "brands": "p.p_brand",
    "part_types": "p.p_type",
    "containers": "p.p_container",
    "order_statuses": "f.o_orderstatus",
    "order_priorities": "f.o_orderpriority",
    "return_flags": "f.l_returnflag",
    "line_statuses": "f.l_linestatus",
    "ship_modes": "f.l_shipmode",
    "ship_instructions": "f.l_shipinstruct",
}
NUMERIC_FILTER_COLUMNS = {
    "quantity_min": ("f.l_quantity", ">=", 1.0),
    "quantity_max": ("f.l_quantity", "<=", 1.0),
    "discount_min_pct": ("f.l_discount", ">=", 0.01),
    "discount_max_pct": ("f.l_discount", "<=", 0.01),
    "tax_min_pct": ("f.l_tax", ">=", 0.01),
    "tax_max_pct": ("f.l_tax", "<=", 0.01),
    "net_revenue_min": ("f.net_revenue", ">=", 1.0),
    "net_revenue_max": ("f.net_revenue", "<=", 1.0),
    "lead_time_min": ("f.lead_time_days", ">=", 1.0),
    "lead_time_max": ("f.lead_time_days", "<=", 1.0),
    "part_size_min": ("p.p_size", ">=", 1.0),
    "part_size_max": ("p.p_size", "<=", 1.0),
}


def _sqlite_type(arrow_type: pa.DataType) -> str:
    if pa.types.is_integer(arrow_type) or pa.types.is_boolean(arrow_type):
        return "INTEGER"
    if pa.types.is_floating(arrow_type) or pa.types.is_decimal(arrow_type):
        return "REAL"
    return "TEXT"


def _to_sqlite(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("utf-8", errors="replace")
    if isinstance(value, (int, float, str)):
        return value
    if hasattr(value, "item"):
        return _to_sqlite(value.item())
    return str(value)


def _load_dataset(conn: sqlite3.Connection, table_name: str, parquet_path: Path,
                  progress: Callable[[str, int, int], None] | None = None) -> int:
    if not parquet_path.exists():
        raise FileNotFoundError(f"No se encuentra la fuente requerida: {parquet_path}")
    dataset = ds.dataset(str(parquet_path), format="parquet")
    schema = dataset.schema
    columns = schema.names
    definitions = [f'"{field.name}" {_sqlite_type(field.type)}' for field in schema]
    conn.execute(f'DROP TABLE IF EXISTS "{table_name}"')
    conn.execute(f'CREATE TABLE "{table_name}" ({", ".join(definitions)})')
    col_sql = ", ".join(f'"{name}"' for name in columns)
    placeholders = ", ".join("?" for _ in columns)
    insert_sql = f'INSERT INTO "{table_name}" ({col_sql}) VALUES ({placeholders})'
    expected = int(dataset.count_rows())
    inserted = 0
    scanner = dataset.scanner(batch_size=BATCH_SIZE)
    for batch in scanner.to_batches():
        rows = [tuple(_to_sqlite(row.get(name)) for name in columns) for row in batch.to_pylist()]
        if rows:
            conn.executemany(insert_sql, rows)
            inserted += len(rows)
            if progress:
                progress(table_name, inserted, expected)
            if table_name == "fact_sales":
                print(f"  FACT_SALES: {inserted:,}/{expected:,} registros", flush=True)
    return inserted


def _create_indexes_and_monthly_sales(conn: sqlite3.Connection) -> int:
    indexes = {
        "idx_fact_order_date": "o_orderdate",
        "idx_fact_ship_date": "l_shipdate",
        "idx_fact_commit_date": "l_commitdate",
        "idx_fact_receipt_date": "l_receiptdate",
        "idx_fact_customer": "customer_key",
        "idx_fact_part": "part_key",
        "idx_fact_supplier": "supplier_key",
        "idx_fact_order_status": "o_orderstatus",
        "idx_fact_ship_mode": "l_shipmode",
    }
    for index_name, column in indexes.items():
        conn.execute(f'CREATE INDEX IF NOT EXISTS "{index_name}" ON fact_sales("{column}")')
    conn.execute("CREATE INDEX IF NOT EXISTS idx_customer_nation ON dim_customer(c_nationkey)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_nation_region ON dim_nation(n_regionkey)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_part_brand ON dim_part(p_brand)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_part_mfgr ON dim_part(p_mfgr)")

    conn.execute("DROP TABLE IF EXISTS monthly_sales")
    conn.execute("""
        CREATE TABLE monthly_sales AS
        SELECT strftime('%Y-%m-01', f.o_orderdate) AS period,
               SUM(COALESCE(f.net_revenue, 0)) AS net_revenue,
               SUM(COALESCE(f.l_quantity, 0)) AS total_quantity,
               COUNT(DISTINCT f.l_orderkey) AS order_count
        FROM fact_sales f
        WHERE f.o_orderdate IS NOT NULL
        GROUP BY strftime('%Y-%m-01', f.o_orderdate)
        ORDER BY period
    """)
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_monthly_sales_period ON monthly_sales(period)")
    return int(conn.execute("SELECT COUNT(*) FROM monthly_sales").fetchone()[0])


def load_project_to_sqlite(progress: Callable[[str, int, int], None] | None = None) -> dict[str, Any]:
    missing = [str(path) for path in REQUIRED_FILES.values() if not path.is_file()]
    missing += [str(path) for path in LOOKUP_DATASETS.values() if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Faltan archivos del modelo Kimball o dimensiones geográficas. Comprueba estas rutas:\n- "
            + "\n- ".join(missing)
        )

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if TEMP_DB_PATH.exists():
        TEMP_DB_PATH.unlink()
    counts: dict[str, int] = {}
    conn = sqlite3.connect(TEMP_DB_PATH, timeout=120)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA cache_size=-64000")
        conn.execute("BEGIN")
        sources = {**REQUIRED_FILES, **LOOKUP_DATASETS}
        for table_name, path in sources.items():
            print(f"Cargando {table_name} desde {path}...", flush=True)
            counts[table_name] = _load_dataset(conn, table_name, path, progress)
        monthly_periods = _create_indexes_and_monthly_sales(conn)
        conn.execute("CREATE TABLE IF NOT EXISTS project_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        metadata = {
            "created_at": dt.datetime.now().isoformat(timespec="seconds"),
            "source": "Solemne I - TPC-H / Kimball / Package 5",
            "fact_sales_rows": str(counts.get("fact_sales", 0)),
            "monthly_periods": str(monthly_periods),
            "loaded_tables": ",".join(counts.keys()),
        }
        conn.executemany("INSERT OR REPLACE INTO project_metadata(key, value) VALUES (?, ?)", list(metadata.items()))
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        conn.rollback()
        conn.close()
        if TEMP_DB_PATH.exists():
            TEMP_DB_PATH.unlink()
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass
    if DB_PATH.exists():
        DB_PATH.unlink()
    os.replace(TEMP_DB_PATH, DB_PATH)
    return {
        "database": str(DB_PATH),
        "counts": counts,
        "fact_sales_rows": counts.get("fact_sales", 0),
        "monthly_periods": monthly_periods,
    }


def get_connection() -> sqlite3.Connection:
    if not DB_PATH.is_file():
        raise FileNotFoundError("SQLite todavía no está cargada. Pulsa primero 'Cargar datos'.")
    conn = sqlite3.connect(DB_PATH, timeout=120)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = OFF")
    return conn


def database_status() -> dict[str, Any]:
    """Estado ligero: usa metadatos de carga para no contar 6M filas en cada rerun."""
    if not DB_PATH.is_file():
        return {"database_ready": False, "fact_rows": 0, "monthly_periods": 0, "database_size_mb": 0.0}
    with closing(get_connection()) as conn:
        metadata_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_metadata'"
        ).fetchone()
        metadata: dict[str, str] = {}
        if metadata_exists:
            metadata = {str(row[0]): str(row[1]) for row in conn.execute(
                "SELECT key, value FROM project_metadata WHERE key IN ('fact_sales_rows', 'monthly_periods')"
            ).fetchall()}
        fact = int(metadata.get("fact_sales_rows") or conn.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0])
        periods = int(metadata.get("monthly_periods") or conn.execute("SELECT COUNT(*) FROM monthly_sales").fetchone()[0])
    size_mb = DB_PATH.stat().st_size / (1024 * 1024)
    return {"database_ready": True, "fact_rows": fact, "monthly_periods": periods, "database_size_mb": round(size_mb, 2)}


def _joins_for(filters: dict[str, Any], breakdown: str | None = None, include_details: bool = False) -> str:
    """Construye solo los JOIN necesarios para filtros/desgloses activos.

    FACT_SALES se consulta sin unir las dimensiones cuando el usuario no ha
    seleccionado geografía, clientes o productos. Esto reduce mucho el coste
    de las consultas sobre los 6 millones de registros.
    """
    joins = ["FROM fact_sales f"]
    customer_needed = bool(filters.get("market_segments")) or include_details
    nation_needed = bool(filters.get("nations") or filters.get("regions")) or breakdown == "region" or include_details
    region_needed = bool(filters.get("regions")) or breakdown == "region" or include_details
    part_needed = any(filters.get(key) for key in ("manufacturers", "brands", "part_types", "containers")) or any(
        filters.get(key) is not None for key in ("part_size_min", "part_size_max")
    ) or breakdown in ("manufacturer", "brand", "part_type") or include_details

    if customer_needed or nation_needed or region_needed:
        joins.append("LEFT JOIN dim_customer c ON f.customer_key = c.customer_key")
    if nation_needed or region_needed:
        joins.append("LEFT JOIN dim_nation n ON c.c_nationkey = n.n_nationkey")
    if region_needed:
        joins.append("LEFT JOIN dim_region r ON n.n_regionkey = r.r_regionkey")
    if part_needed:
        joins.append("LEFT JOIN dim_part p ON f.part_key = p.part_key")
    return "\n".join(joins)


def _where_from_filters(filters: dict[str, Any]) -> tuple[str, list[Any], str]:
    date_key = str(filters.get("date_field") or "order_date")
    date_expr = DATE_FIELDS.get(date_key, DATE_FIELDS["order_date"])
    where = [f"{date_expr} IS NOT NULL"]
    params: list[Any] = []
    date_from = filters.get("date_from")
    date_to = filters.get("date_to")
    if date_from:
        where.append(f"{date_expr} >= ?")
        params.append(str(date_from))
    if date_to:
        where.append(f"{date_expr} <= ?")
        params.append(str(date_to))

    for key, column in LIST_FILTER_COLUMNS.items():
        values = filters.get(key) or []
        if isinstance(values, str):
            values = [values]
        values = [str(v) for v in values if str(v).strip()]
        if values:
            placeholders = ",".join("?" for _ in values)
            where.append(f"{column} IN ({placeholders})")
            params.extend(values)

    for key, (column, operator, factor) in NUMERIC_FILTER_COLUMNS.items():
        value = filters.get(key)
        if value is not None and value != "":
            numeric = float(value)
            if factor != 1.0:
                numeric /= 100.0
            where.append(f"{column} {operator} ?")
            params.append(numeric)
    return " AND ".join(where), params, date_expr


def get_filter_options() -> dict[str, Any]:
    with closing(get_connection()) as conn:
        def distinct(sql: str) -> list[str]:
            return [str(row[0]) for row in conn.execute(sql).fetchall() if row[0] is not None]
        date_ranges = {}
        for key, col in DATE_FIELDS.items():
            row = conn.execute(f"SELECT MIN({col}), MAX({col}) FROM fact_sales f").fetchone()
            date_ranges[key] = {"min": row[0], "max": row[1]}
        ranges_row = conn.execute("""
            SELECT MIN(l_quantity), MAX(l_quantity), MIN(l_discount)*100, MAX(l_discount)*100,
                   MIN(l_tax)*100, MAX(l_tax)*100, MIN(net_revenue), MAX(net_revenue),
                   MIN(lead_time_days), MAX(lead_time_days)
            FROM fact_sales
        """).fetchone()
        size_row = conn.execute("SELECT MIN(p_size), MAX(p_size) FROM dim_part").fetchone()
        numeric = {
            "quantity": {"min": float(ranges_row[0] or 0), "max": float(ranges_row[1] or 0)},
            "discount_pct": {"min": float(ranges_row[2] or 0), "max": float(ranges_row[3] or 0)},
            "tax_pct": {"min": float(ranges_row[4] or 0), "max": float(ranges_row[5] or 0)},
            "net_revenue": {"min": float(ranges_row[6] or 0), "max": float(ranges_row[7] or 0)},
            "lead_time_days": {"min": float(ranges_row[8] or 0), "max": float(ranges_row[9] or 0)},
            "part_size": {"min": int(size_row[0] or 0), "max": int(size_row[1] or 0)},
        }
        options = {
            "regions": distinct("SELECT r_name FROM dim_region ORDER BY r_name"),
            "nations": distinct("SELECT n_name FROM dim_nation ORDER BY n_name"),
            "market_segments": distinct("SELECT DISTINCT c_mktsegment FROM dim_customer WHERE c_mktsegment IS NOT NULL ORDER BY 1"),
            "manufacturers": distinct("SELECT DISTINCT p_mfgr FROM dim_part WHERE p_mfgr IS NOT NULL ORDER BY 1"),
            "brands": distinct("SELECT DISTINCT p_brand FROM dim_part WHERE p_brand IS NOT NULL ORDER BY 1"),
            "part_types": distinct("SELECT DISTINCT p_type FROM dim_part WHERE p_type IS NOT NULL ORDER BY 1"),
            "containers": distinct("SELECT DISTINCT p_container FROM dim_part WHERE p_container IS NOT NULL ORDER BY 1"),
            "order_statuses": distinct("SELECT DISTINCT o_orderstatus FROM fact_sales WHERE o_orderstatus IS NOT NULL ORDER BY 1"),
            "order_priorities": distinct("SELECT DISTINCT o_orderpriority FROM fact_sales WHERE o_orderpriority IS NOT NULL ORDER BY 1"),
            "return_flags": distinct("SELECT DISTINCT l_returnflag FROM fact_sales WHERE l_returnflag IS NOT NULL ORDER BY 1"),
            "line_statuses": distinct("SELECT DISTINCT l_linestatus FROM fact_sales WHERE l_linestatus IS NOT NULL ORDER BY 1"),
            "ship_modes": distinct("SELECT DISTINCT l_shipmode FROM fact_sales WHERE l_shipmode IS NOT NULL ORDER BY 1"),
            "ship_instructions": distinct("SELECT DISTINCT l_shipinstruct FROM fact_sales WHERE l_shipinstruct IS NOT NULL ORDER BY 1"),
            "date_ranges": date_ranges,
            "numeric_ranges": numeric,
        }
    return options


def get_analytics(
    filters: dict[str, Any],
    frequency: str = "Mes",
    breakdown: str | None = None,
    include_details: bool = False,
    details_limit: int = 500,
) -> dict[str, Any]:
    if frequency not in FREQUENCIES:
        raise ValueError(f"Frecuencia no válida: {frequency}")
    if breakdown not in (None, "region", "manufacturer", "brand", "part_type", "ship_mode", "order_status"):
        raise ValueError("Dimensión de desglose no válida")
    where_sql, params, date_expr = _where_from_filters(filters)
    period_expr = FREQUENCIES[frequency](date_expr)
    response: dict[str, Any] = {}
    base_joins = _joins_for(filters)
    with closing(get_connection()) as conn:
        summary_row = conn.execute(f"""
            SELECT COUNT(*) AS line_count,
                   COUNT(DISTINCT f.l_orderkey) AS order_count,
                   SUM(COALESCE(f.net_revenue,0)) AS net_revenue,
                   SUM(COALESCE(f.l_extendedprice,0)) AS gross_sales,
                   SUM(COALESCE(f.l_quantity,0)) AS total_quantity,
                   AVG(f.l_discount)*100 AS average_discount_pct,
                   AVG(f.l_tax)*100 AS average_tax_pct,
                   AVG(f.lead_time_days) AS average_lead_time,
                   SUM(CASE WHEN f.l_returnflag = 'R' THEN 1 ELSE 0 END)*100.0/NULLIF(COUNT(*),0) AS returned_line_pct
            {base_joins}
            WHERE {where_sql}
        """, params).fetchone()
        series_rows = conn.execute(f"""
            SELECT {period_expr} AS period,
                   SUM(COALESCE(f.net_revenue,0)) AS net_revenue,
                   SUM(COALESCE(f.l_quantity,0)) AS total_quantity,
                   COUNT(DISTINCT f.l_orderkey) AS order_count,
                   AVG(f.l_discount)*100 AS average_discount_pct,
                   AVG(f.lead_time_days) AS average_lead_time
            {base_joins}
            WHERE {where_sql}
            GROUP BY period
            ORDER BY period
        """, params).fetchall()
        response["summary"] = dict(summary_row)
        response["series"] = [dict(row) for row in series_rows]

        if breakdown:
            expression_map = {
                "region": "COALESCE(r.r_name, 'Sin región')",
                "manufacturer": "COALESCE(p.p_mfgr, 'Sin fabricante')",
                "brand": "COALESCE(p.p_brand, 'Sin marca')",
                "part_type": "COALESCE(p.p_type, 'Sin tipo')",
                "ship_mode": "COALESCE(f.l_shipmode, 'Sin transporte')",
                "order_status": "COALESCE(f.o_orderstatus, 'Sin estado')",
            }
            expression = expression_map[breakdown]
            breakdown_joins = _joins_for(filters, breakdown=breakdown)
            rows = conn.execute(f"""
                SELECT {expression} AS label,
                       SUM(COALESCE(f.net_revenue,0)) AS net_revenue,
                       SUM(COALESCE(f.l_quantity,0)) AS total_quantity,
                       COUNT(DISTINCT f.l_orderkey) AS order_count,
                       AVG(f.lead_time_days) AS average_lead_time
                {breakdown_joins}
                WHERE {where_sql}
                GROUP BY {expression}
                ORDER BY net_revenue DESC
                LIMIT 50
            """, params).fetchall()
            response["breakdown"] = [dict(row) for row in rows]
            response["breakdown_dimension"] = breakdown

        if breakdown == "ship_mode":
            bucket_joins = _joins_for(filters, breakdown="ship_mode")
            bucket_rows = conn.execute(f"""
                SELECT CASE
                    WHEN f.lead_time_days < 0 THEN 'Fecha inconsistente'
                    WHEN f.lead_time_days <= 30 THEN '0–30 días'
                    WHEN f.lead_time_days <= 60 THEN '31–60 días'
                    WHEN f.lead_time_days <= 90 THEN '61–90 días'
                    WHEN f.lead_time_days <= 120 THEN '91–120 días'
                    ELSE 'Más de 120 días' END AS bucket,
                    COUNT(*) AS line_count,
                    AVG(f.lead_time_days) AS average_days
                {bucket_joins}
                WHERE {where_sql} AND f.lead_time_days IS NOT NULL
                GROUP BY bucket
                ORDER BY MIN(f.lead_time_days)
            """, params).fetchall()
            response["lead_time_buckets"] = [dict(row) for row in bucket_rows]

        if include_details:
            details_joins = _joins_for(filters, include_details=True)
            details_rows = conn.execute(f"""
                SELECT {date_expr} AS selected_date,
                       f.l_orderkey AS order_id,
                       f.l_linenumber AS line_number,
                       COALESCE(r.r_name, 'Sin región') AS region,
                       COALESCE(n.n_name, 'Sin nación') AS nation,
                       COALESCE(p.p_mfgr, 'Sin fabricante') AS manufacturer,
                       COALESCE(p.p_brand, 'Sin marca') AS brand,
                       COALESCE(p.p_type, 'Sin tipo') AS product_type,
                       f.l_quantity AS quantity,
                       f.l_extendedprice AS gross_line_value,
                       f.l_discount*100 AS discount_pct,
                       f.l_tax*100 AS tax_pct,
                       f.net_revenue AS net_revenue,
                       f.lead_time_days AS lead_time_days,
                       f.o_orderstatus AS order_status,
                       f.o_orderpriority AS order_priority,
                       f.l_returnflag AS return_flag,
                       f.l_linestatus AS line_status,
                       f.l_shipmode AS ship_mode
                {details_joins}
                WHERE {where_sql}
                ORDER BY {date_expr} DESC, f.l_orderkey DESC
                LIMIT ?
            """, [*params, int(max(1, min(details_limit, 2000)))]).fetchall()
            response["details"] = [dict(row) for row in details_rows]

    summary = response["summary"]
    for key, value in list(summary.items()):
        if key in ("line_count", "order_count"):
            summary[key] = int(value or 0)
        else:
            summary[key] = float(value or 0)
    response["frequency"] = frequency
    response["date_field"] = filters.get("date_field", "order_date")
    response["applied_filters"] = filters
    return response


def get_monthly_series(filters: dict[str, Any]) -> list[dict[str, Any]]:
    """Serie mensual para Prophet. Usa la tabla agregada cuando el análisis es global.

    La carga ya materializa monthly_sales (80 filas en este TPC-H). Para el caso
    habitual sin filtros dimensionales/cuantiativos se evita volver a recorrer
    FACT_SALES (6M filas). Con filtros de negocio se calcula desde FACT_SALES para
    mantener la semántica exacta de la selección.
    """
    non_date_keys = [
        key for key in LIST_FILTER_COLUMNS
        if filters.get(key)
    ] + [
        key for key in NUMERIC_FILTER_COLUMNS
        if filters.get(key) is not None and filters.get(key) != ""
    ]
    date_field = str(filters.get("date_field") or "order_date")
    if date_field == "order_date" and not non_date_keys:
        with closing(get_connection()) as conn:
            bounds = conn.execute("SELECT MIN(o_orderdate), MAX(o_orderdate) FROM fact_sales").fetchone()
            date_from = str(filters.get("date_from") or bounds[0] or "")
            date_to = str(filters.get("date_to") or bounds[1] or "")
            # monthly_sales contiene meses completos. Solo se usa cuando el rango
            # solicitado cubre el conjunto entero, evitando incluir meses parciales.
            if bounds[0] and bounds[1] and date_from <= str(bounds[0]) and date_to >= str(bounds[1]):
                rows = conn.execute(
                    "SELECT period, net_revenue, total_quantity, order_count "
                    "FROM monthly_sales ORDER BY period"
                ).fetchall()
                return [dict(row) for row in rows]

    where_sql, params, date_expr = _where_from_filters(filters)
    period_expr = FREQUENCIES["Mes"](date_expr)
    joins = _joins_for(filters)
    with closing(get_connection()) as conn:
        rows = conn.execute(f"""
            SELECT {period_expr} AS period,
                   SUM(COALESCE(f.net_revenue, 0)) AS net_revenue,
                   SUM(COALESCE(f.l_quantity, 0)) AS total_quantity,
                   COUNT(DISTINCT f.l_orderkey) AS order_count
            {joins}
            WHERE {where_sql}
            GROUP BY period
            ORDER BY period
        """, params).fetchall()
    return [dict(row) for row in rows]


def get_package5_lead_time() -> dict[str, Any]:
    """Recupera el análisis original de tiempo de ciclo desde mart_lead_time."""
    with closing(get_connection()) as conn:
        histogram_rows = conn.execute("""
            SELECT lead_time_days, COUNT(*) AS order_count
            FROM mart_lead_time
            WHERE lead_time_days IS NOT NULL
            GROUP BY lead_time_days
            ORDER BY lead_time_days
        """).fetchall()
        sample_rows = conn.execute("""
            SELECT orderkey, custkey, order_date, order_status,
                   order_total_price, final_receipt_date, lead_time_days
            FROM mart_lead_time
            WHERE lead_time_days IS NOT NULL
            ORDER BY lead_time_days DESC
            LIMIT 100
        """).fetchall()

    histogram = [
        {"lead_time_days": float(row["lead_time_days"]), "order_count": int(row["order_count"])}
        for row in histogram_rows
    ]
    total_orders = sum(row["order_count"] for row in histogram)
    weighted_total = sum(row["lead_time_days"] * row["order_count"] for row in histogram)
    summary = {
        "order_count": total_orders,
        "average_days": weighted_total / total_orders if total_orders else 0.0,
        "minimum_days": histogram[0]["lead_time_days"] if histogram else 0.0,
        "maximum_days": histogram[-1]["lead_time_days"] if histogram else 0.0,
    }

    bucket_limits = [
        ("Fecha inconsistente", lambda value: value < 0),
        ("0–30 días", lambda value: 0 <= value <= 30),
        ("31–60 días", lambda value: 30 < value <= 60),
        ("61–90 días", lambda value: 60 < value <= 90),
        ("91–120 días", lambda value: 90 < value <= 120),
        ("Más de 120 días", lambda value: value > 120),
    ]
    distribution = []
    for label, predicate in bucket_limits:
        selected = [row for row in histogram if predicate(row["lead_time_days"])]
        count = sum(row["order_count"] for row in selected)
        if count:
            distribution.append({
                "bucket": label,
                "order_count": count,
                "average_days": sum(row["lead_time_days"] * row["order_count"] for row in selected) / count,
                "minimum_days": min(row["lead_time_days"] for row in selected),
                "maximum_days": max(row["lead_time_days"] for row in selected),
            })

    return {
        "summary": summary,
        "histogram": histogram,
        "distribution": distribution,
        "longest_orders": [dict(row) for row in sample_rows],
    }

