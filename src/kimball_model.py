import polars as pl
from pathlib import Path


# ============================================================
# CONFIGURACIÓN
# ============================================================

PARQUET_PATH = Path("data/parquet")
MARTS_PATH = Path("marts")

print("\n========================================")
print("       MODELO KIMBALL - TPC-H")
print("========================================")


# ============================================================
# 1. CARGAR TABLAS
# ============================================================

print("\nCargando datos...")

customer = pl.read_parquet(str(PARQUET_PATH / "customer/**/*.parquet"))
supplier = pl.read_parquet(str(PARQUET_PATH / "supplier/**/*.parquet"))
part = pl.read_parquet(str(PARQUET_PATH / "part/**/*.parquet"))
orders = pl.read_parquet(str(PARQUET_PATH / "orders/**/*.parquet"))
lineitem = pl.read_parquet(str(PARQUET_PATH / "lineitem/**/*.parquet"))

# ============================================================
# 2. DIM_CUSTOMER
# ============================================================

print("\n[1/5] Creando DIM_CUSTOMER...")

dim_customer = (
    customer
    .select([
        "c_custkey",
        "c_name",
        "c_address",
        "c_nationkey",
        "c_phone",
        "c_acctbal",
        "c_mktsegment"
    ])
    .sort("c_custkey")
    .with_row_index("customer_key", offset=1)
)

dim_customer.write_parquet(
    MARTS_PATH / "dim_customer.parquet"
)


# ============================================================
# 3. DIM_SUPPLIER
# ============================================================

print("[2/5] Creando DIM_SUPPLIER...")

dim_supplier = (
    supplier
    .select([
        "s_suppkey",
        "s_name",
        "s_address",
        "s_nationkey",
        "s_phone",
        "s_acctbal"
    ])
    .sort("s_suppkey")
    .with_row_index("supplier_key", offset=1)
)

dim_supplier.write_parquet(
    MARTS_PATH / "dim_supplier.parquet"
)


# ============================================================
# 4. DIM_PART
# ============================================================

print("[3/5] Creando DIM_PART...")

dim_part = (
    part
    .select([
        "p_partkey",
        "p_name",
        "p_mfgr",
        "p_brand",
        "p_type",
        "p_size",
        "p_container",
        "p_retailprice"
    ])
    .sort("p_partkey")
    .with_row_index("part_key", offset=1)
)

dim_part.write_parquet(
    MARTS_PATH / "dim_part.parquet"
)


# ============================================================
# 5. DIM_TIME
# ============================================================

print("[4/5] Creando DIM_TIME...")

fechas_orders = orders.select(
    pl.col("o_orderdate").alias("date")
)

fechas_ship = lineitem.select(
    pl.col("l_shipdate").alias("date")
)

fechas_receipt = lineitem.select(
    pl.col("l_receiptdate").alias("date")
)

dim_time = (
    pl.concat([
        fechas_orders,
        fechas_ship,
        fechas_receipt
    ])
    .drop_nulls()
    .unique()
    .sort("date")
    .with_columns([
        pl.col("date").dt.year().alias("year"),
        pl.col("date").dt.month().alias("month"),
        pl.col("date").dt.day().alias("day"),
        pl.col("date").dt.ordinal_day().alias("day_of_year"),
        pl.col("date").dt.week().alias("week"),
        pl.col("date").dt.weekday().alias("weekday")
    ])
    .with_row_index("time_key", offset=1)
)

dim_time.write_parquet(
    MARTS_PATH / "dim_time.parquet"
)


# ============================================================
# 6. FACT_SALES
# ============================================================

print("[5/5] Creando FACT_SALES...")

fact_sales = (
    lineitem
    .join(
        orders.select([
            "o_orderkey",
            "o_custkey",
            "o_orderdate",
            "o_orderstatus",
            "o_orderpriority",
            "o_shippriority"
        ]),
        left_on="l_orderkey",
        right_on="o_orderkey",
        how="inner"
    )

    # Customer
    .join(
        dim_customer.select([
            "customer_key",
            "c_custkey"
        ]),
        left_on="o_custkey",
        right_on="c_custkey",
        how="inner"
    )

    # Supplier
    .join(
        dim_supplier.select([
            "supplier_key",
            "s_suppkey"
        ]),
        left_on="l_suppkey",
        right_on="s_suppkey",
        how="inner"
    )

    # Part
    .join(
        dim_part.select([
            "part_key",
            "p_partkey"
        ]),
        left_on="l_partkey",
        right_on="p_partkey",
        how="inner"
    )

    # Time - order date
    .join(
        dim_time.select([
            "time_key",
            "date"
        ]),
        left_on="o_orderdate",
        right_on="date",
        how="inner"
    )

    .select([
        # Claves dimensionales
        "l_orderkey",
        "l_linenumber",
        "customer_key",
        "supplier_key",
        "part_key",
        "time_key",

        # Fechas operativas
        "o_orderdate",
        "l_shipdate",
        "l_commitdate",
        "l_receiptdate",

        # Estado pedido
        "o_orderstatus",
        "o_orderpriority",
        "o_shippriority",

        # Estado y logística de línea (requeridos por filtros de Solemne II)
        "l_returnflag",
        "l_linestatus",
        "l_shipmode",
        "l_shipinstruct",

        # Medidas
        "l_quantity",
        "l_extendedprice",
        "l_discount",
        "l_tax",

        # Medidas calculadas
        (
            pl.col("l_extendedprice")
            * (1 - pl.col("l_discount"))
        ).alias("net_revenue"),

        (
            pl.col("l_extendedprice")
            * (1 + pl.col("l_tax"))
        ).alias("gross_with_tax"),

        (
            pl.col("l_receiptdate") - pl.col("o_orderdate")
        ).dt.total_days().alias("lead_time_days")
    ])
)

fact_sales.write_parquet(
    MARTS_PATH / "fact_sales.parquet"
)


# ============================================================
# RESUMEN
# ============================================================

print("\n========================================")
print("       KIMBALL TERMINADO")
print("========================================")

print(f"\nDIM_CUSTOMER: {dim_customer.height:,} filas")
print(f"DIM_SUPPLIER: {dim_supplier.height:,} filas")
print(f"DIM_PART: {dim_part.height:,} filas")
print(f"DIM_TIME: {dim_time.height:,} filas")
print(f"FACT_SALES: {fact_sales.height:,} filas")

print("\nArchivos generados:")
print(" - dim_customer.parquet")
print(" - dim_supplier.parquet")
print(" - dim_part.parquet")
print(" - dim_time.parquet")
print(" - fact_sales.parquet")