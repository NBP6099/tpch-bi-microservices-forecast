from pyspark.sql import SparkSession
from pyspark.sql.types import (
    StructType,
    StructField,
    IntegerType,
    StringType,
    DecimalType,
    DateType
)
from pyspark.sql.functions import year


# ============================================================
# 1. INICIAR SPARK
# ============================================================

spark = (
    SparkSession.builder
    .master("local[2]")
    .appName("TPC-H ETL")
    .config("spark.sql.shuffle.partitions", "4")
    .config("spark.default.parallelism", "2")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")


# ============================================================
# 2. RUTAS
# ============================================================

RAW_PATH = "data/raw"
PARQUET_PATH = "data/parquet"


# ============================================================
# 3. ESQUEMAS
# ============================================================

customer_schema = StructType([
    StructField("c_custkey", IntegerType(), False),
    StructField("c_name", StringType(), True),
    StructField("c_address", StringType(), True),
    StructField("c_nationkey", IntegerType(), True),
    StructField("c_phone", StringType(), True),
    StructField("c_acctbal", DecimalType(18, 3), True),
    StructField("c_mktsegment", StringType(), True),
    StructField("c_comment", StringType(), True)
])


lineitem_schema = StructType([
    StructField("l_orderkey", IntegerType(), False),
    StructField("l_partkey", IntegerType(), False),
    StructField("l_suppkey", IntegerType(), False),
    StructField("l_linenumber", IntegerType(), False),
    StructField("l_quantity", DecimalType(18, 3), True),
    StructField("l_extendedprice", DecimalType(18, 3), True),
    StructField("l_discount", DecimalType(18, 3), True),
    StructField("l_tax", DecimalType(18, 3), True),
    StructField("l_returnflag", StringType(), True),
    StructField("l_linestatus", StringType(), True),
    StructField("l_shipdate", DateType(), True),
    StructField("l_commitdate", DateType(), True),
    StructField("l_receiptdate", DateType(), True),
    StructField("l_shipinstruct", StringType(), True),
    StructField("l_shipmode", StringType(), True),
    StructField("l_comment", StringType(), True)
])


nation_schema = StructType([
    StructField("n_nationkey", IntegerType(), False),
    StructField("n_name", StringType(), True),
    StructField("n_regionkey", IntegerType(), True),
    StructField("n_comment", StringType(), True)
])


orders_schema = StructType([
    StructField("o_orderkey", IntegerType(), False),
    StructField("o_custkey", IntegerType(), True),
    StructField("o_orderstatus", StringType(), True),
    StructField("o_totalprice", DecimalType(18, 3), True),
    StructField("o_orderdate", DateType(), True),
    StructField("o_orderpriority", StringType(), True),
    StructField("o_clerk", StringType(), True),
    StructField("o_shippriority", IntegerType(), True),
    StructField("o_comment", StringType(), True)
])


part_schema = StructType([
    StructField("p_partkey", IntegerType(), False),
    StructField("p_name", StringType(), True),
    StructField("p_mfgr", StringType(), True),
    StructField("p_brand", StringType(), True),
    StructField("p_type", StringType(), True),
    StructField("p_size", IntegerType(), True),
    StructField("p_container", StringType(), True),
    StructField("p_retailprice", DecimalType(18, 3), True),
    StructField("p_comment", StringType(), True)
])


partsupp_schema = StructType([
    StructField("ps_partkey", IntegerType(), False),
    StructField("ps_suppkey", IntegerType(), False),
    StructField("ps_availqty", IntegerType(), True),
    StructField("ps_supplycost", DecimalType(18, 3), True),
    StructField("ps_comment", StringType(), True)
])


region_schema = StructType([
    StructField("r_regionkey", IntegerType(), False),
    StructField("r_name", StringType(), True),
    StructField("r_comment", StringType(), True)
])


supplier_schema = StructType([
    StructField("s_suppkey", IntegerType(), False),
    StructField("s_name", StringType(), True),
    StructField("s_address", StringType(), True),
    StructField("s_nationkey", IntegerType(), True),
    StructField("s_phone", StringType(), True),
    StructField("s_acctbal", DecimalType(18, 3), True),
    StructField("s_comment", StringType(), True)
])


# ============================================================
# 4. FUNCIÓN PARA LEER CSV
# ============================================================

def leer_csv(nombre, schema):

    ruta = f"{RAW_PATH}/{nombre}.csv"

    print(f"\nLeyendo: {ruta}")

    return (
        spark.read
        .option("header", "true")
        .option("sep", ",")
        .schema(schema)
        .csv(ruta)
    )


# ============================================================
# 5. LEER LAS 8 TABLAS
# ============================================================

print("\n========================================")
print("        INICIO ETL TPC-H")
print("========================================")


customer = leer_csv("customer", customer_schema)

nation = leer_csv("nation", nation_schema)

part = leer_csv("part", part_schema)

region = leer_csv("region", region_schema)

supplier = leer_csv("supplier", supplier_schema)

partsupp = leer_csv("partsupp", partsupp_schema)

orders = leer_csv("orders", orders_schema)

lineitem = leer_csv("lineitem", lineitem_schema)


# ============================================================
# 6. TRANSFORMACIONES
# ============================================================

print("\nAplicando transformaciones...")


# Año de pedido para particionar ORDERS
orders = orders.withColumn(
    "order_year",
    year("o_orderdate")
)


# Año de envío para particionar LINEITEM
lineitem = lineitem.withColumn(
    "ship_year",
    year("l_shipdate")
)


# ============================================================
# 7. GUARDAR EN PARQUET
# ============================================================

print("\n========================================")
print("       GUARDANDO PARQUET")
print("========================================")


print("\n[1/8] Guardando customer...")
customer.write.mode("overwrite").parquet(
    f"{PARQUET_PATH}/customer"
)


print("\n[2/8] Guardando nation...")
nation.write.mode("overwrite").parquet(
    f"{PARQUET_PATH}/nation"
)


print("\n[3/8] Guardando part...")
part.write.mode("overwrite").parquet(
    f"{PARQUET_PATH}/part"
)


print("\n[4/8] Guardando region...")
region.write.mode("overwrite").parquet(
    f"{PARQUET_PATH}/region"
)


print("\n[5/8] Guardando supplier...")
supplier.write.mode("overwrite").parquet(
    f"{PARQUET_PATH}/supplier"
)


print("\n[6/8] Guardando partsupp...")
partsupp.write.mode("overwrite").parquet(
    f"{PARQUET_PATH}/partsupp"
)


print("\n[7/8] Guardando orders...")
orders.write.mode("overwrite").partitionBy(
    "order_year"
).parquet(
    f"{PARQUET_PATH}/orders"
)


print("\n[8/8] Guardando lineitem...")
print("Esta es la tabla más grande. Puede tardar.")

lineitem.write.mode("overwrite").partitionBy(
    "ship_year"
).parquet(
    f"{PARQUET_PATH}/lineitem"
)


# ============================================================
# 8. FINAL
# ============================================================

print("\n========================================")
print("       ETL PYSPARK TERMINADO")
print("========================================")

spark.stop()