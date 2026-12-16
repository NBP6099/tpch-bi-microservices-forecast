import polars as pl
import time
from pathlib import Path


# ============================================================
# CONFIGURACIÓN
# ============================================================

PARQUET_PATH = Path("data/parquet")
MARTS_PATH = Path("marts")

MARTS_PATH.mkdir(parents=True, exist_ok=True)


print("\n========================================")
print("         INICIO ETL POLARS")
print("========================================")


inicio_total = time.perf_counter()


# ============================================================
# 1. LEER PARQUET
# ============================================================

print("\n[1/3] Cargando tablas Parquet...")

orders = pl.scan_parquet(PARQUET_PATH / "orders/**/*.parquet")
lineitem = pl.scan_parquet(PARQUET_PATH / "lineitem/**/*.parquet")
customer = pl.scan_parquet(PARQUET_PATH / "customer/**/*.parquet")
nation = pl.scan_parquet(PARQUET_PATH / "nation/**/*.parquet")
region = pl.scan_parquet(PARQUET_PATH / "region/**/*.parquet")
part = pl.scan_parquet(PARQUET_PATH / "part/**/*.parquet")


# ============================================================
# 2. PREGUNTA 1
#    TIEMPO DE CICLO / LEAD TIME
# ============================================================

print("\n[2/3] Calculando Lead Time...")

inicio = time.perf_counter()


# Fecha de recepción final de cada pedido
recepcion_final = (
    lineitem
    .group_by("l_orderkey")
    .agg(
        pl.col("l_receiptdate")
        .max()
        .alias("final_receipt_date")
    )
)


# Unión pedido + recepción final
mart_lead_time = (
    orders
    .select([
        "o_orderkey",
        "o_custkey",
        "o_orderdate",
        "o_orderstatus",
        "o_totalprice"
    ])
    .join(
        recepcion_final,
        left_on="o_orderkey",
        right_on="l_orderkey",
        how="left"
    )
    .with_columns(
        (
            pl.col("final_receipt_date") - pl.col("o_orderdate")
        )
        .dt.total_days()
        .alias("lead_time_days")
    )
    .rename({
        "o_orderkey": "orderkey",
        "o_custkey": "custkey",
        "o_orderdate": "order_date",
        "o_orderstatus": "order_status",
        "o_totalprice": "order_total_price"
    })
    .sort("lead_time_days", descending=True)
)


mart_lead_time.collect().write_parquet(
    MARTS_PATH / "mart_lead_time.parquet"
)


tiempo = time.perf_counter() - inicio
print(f"Lead Time terminado: {tiempo:.2f} segundos")


# ============================================================
# 3. PREGUNTA 2
#    CAPACIDAD FINANCIERA POR REGIÓN
# ============================================================

print("\n[3/3] Calculando capacidad financiera por región...")

inicio = time.perf_counter()


# ------------------------------------------------------------
# Saldo financiero de clientes por región
# ------------------------------------------------------------

saldo_clientes = (
    customer
    .select([
        "c_custkey",
        "c_acctbal",
        "c_nationkey"
    ])
    .join(
        nation.select([
            "n_nationkey",
            "n_regionkey"
        ]),
        left_on="c_nationkey",
        right_on="n_nationkey",
        how="left"
    )
    .join(
        region.select([
            "r_regionkey",
            "r_name"
        ]),
        left_on="n_regionkey",
        right_on="r_regionkey",
        how="left"
    )
    .group_by("r_name")
    .agg(
        pl.col("c_acctbal")
        .sum()
        .alias("customer_account_balance")
    )
)


# ------------------------------------------------------------
# Valor de pedidos pendientes por región
# ------------------------------------------------------------

pedidos_pendientes = (
    orders
    .filter(
        pl.col("o_orderstatus") == "P"
    )
    .select([
        "o_custkey",
        "o_totalprice"
    ])
    .join(
        customer.select([
            "c_custkey",
            "c_nationkey"
        ]),
        left_on="o_custkey",
        right_on="c_custkey",
        how="left"
    )
    .join(
        nation.select([
            "n_nationkey",
            "n_regionkey"
        ]),
        left_on="c_nationkey",
        right_on="n_nationkey",
        how="left"
    )
    .join(
        region.select([
            "r_regionkey",
            "r_name"
        ]),
        left_on="n_regionkey",
        right_on="r_regionkey",
        how="left"
    )
    .group_by("r_name")
    .agg(
        pl.col("o_totalprice")
        .sum()
        .alias("pending_orders_value")
    )
)


# ------------------------------------------------------------
# Resultado final por región
# ------------------------------------------------------------

mart_region_financial = (
    saldo_clientes
    .join(
        pedidos_pendientes,
        on="r_name",
        how="full"
    )
    .with_columns([
        pl.col("customer_account_balance").fill_null(0),
        pl.col("pending_orders_value").fill_null(0)
    ])
    .with_columns(
        (
            pl.col("customer_account_balance")
            + pl.col("pending_orders_value")
        )
        .alias("financial_capacity")
    )
    .rename({
        "r_name": "region"
    })
    .sort("financial_capacity", descending=True)
)


mart_region_financial.collect().write_parquet(
    MARTS_PATH / "mart_region_financial.parquet"
)


tiempo = time.perf_counter() - inicio
print(f"Capacidad financiera terminada: {tiempo:.2f} segundos")


# ============================================================
# 4. RENDIMIENTO DE FABRICANTES
# ============================================================

print("\nCalculando rendimiento de fabricantes...")

inicio = time.perf_counter()


mart_manufacturer = (
    lineitem
    .select([
        "l_orderkey",
        "l_partkey",
        "l_quantity",
        "l_extendedprice",
        "l_discount"
    ])
    .join(
        part.select([
            "p_partkey",
            "p_mfgr"
        ]),
        left_on="l_partkey",
        right_on="p_partkey",
        how="inner"
    )
    .with_columns(
        (
            pl.col("l_extendedprice")
            * (1 - pl.col("l_discount"))
        )
        .alias("net_revenue")
    )
    .group_by("p_mfgr")
    .agg([
        pl.col("l_extendedprice")
        .sum()
        .alias("gross_sales"),

        pl.col("net_revenue")
        .sum()
        .alias("net_revenue"),

        pl.col("l_quantity")
        .sum()
        .alias("total_quantity"),

        pl.col("l_orderkey")
        .n_unique()
        .alias("unique_orders")
    ])
    .rename({
        "p_mfgr": "manufacturer"
    })
    .sort("net_revenue", descending=True)
)


mart_manufacturer.collect().write_parquet(
    MARTS_PATH / "mart_manufacturer.parquet"
)


tiempo = time.perf_counter() - inicio
print(f"Rendimiento fabricantes terminado: {tiempo:.2f} segundos")


# ============================================================
# FINAL
# ============================================================

tiempo_total = time.perf_counter() - inicio_total

print("\n========================================")
print("        ETL POLARS TERMINADO")
print("========================================")

print(f"Tiempo total: {tiempo_total:.2f} segundos")

print("\nMarts generados:")
print(" - marts/mart_lead_time.parquet")
print(" - marts/mart_region_financial.parquet")
print(" - marts/mart_manufacturer.parquet")