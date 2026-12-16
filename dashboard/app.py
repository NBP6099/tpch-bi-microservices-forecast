import streamlit as st
import polars as pl
from pathlib import Path


# ==========================================
# CONFIGURACIÓN
# ==========================================

st.set_page_config(
    page_title="TPC-H - Business Intelligence",
    page_icon="📊",
    layout="wide"
)

MARTS_PATH = Path("marts")


# ==========================================
# CARGA DE DATOS
# ==========================================

@st.cache_data
def cargar_datos():

    lead_time = pl.read_parquet(
        MARTS_PATH / "mart_lead_time.parquet"
    )

    region_financial = pl.read_parquet(
        MARTS_PATH / "mart_region_financial.parquet"
    )

    manufacturer = pl.read_parquet(
        MARTS_PATH / "mart_manufacturer.parquet"
    )

    return lead_time, region_financial, manufacturer


lead_time, region_financial, manufacturer = cargar_datos()


# ==========================================
# TÍTULO
# ==========================================

st.title("📊 TPC-H Business Intelligence")

st.markdown(
    """
    ### Package 5 — Optimización Operativa y Tiempos de Ciclo

    Dashboard desarrollado sobre el modelo dimensional **Kimball**
    utilizando los resultados procesados mediante **PySpark y Polars**.
    """
)

st.divider()


# ==========================================
# MENÚ
# ==========================================

opcion = st.sidebar.radio(
    "Selecciona un análisis:",
    [
        "🚚 Tiempo de ciclo",
        "💰 Capacidad financiera",
        "🏭 Rendimiento de fabricantes"
    ]
)


# ==========================================
# 1. LEAD TIME
# ==========================================

if opcion == "🚚 Tiempo de ciclo":

    st.header("🚚 Tiempo de ciclo de los pedidos")

    st.markdown(
        """
        Analiza el tiempo transcurrido entre la fecha del pedido
        y la fecha final de recepción de sus productos.
        """
    )

    # Métricas
    promedio = lead_time["lead_time_days"].mean()
    minimo = lead_time["lead_time_days"].min()
    maximo = lead_time["lead_time_days"].max()

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Lead Time promedio",
        f"{promedio:.1f} días"
    )

    col2.metric(
        "Lead Time mínimo",
        f"{minimo:.0f} días"
    )

    col3.metric(
        "Lead Time máximo",
        f"{maximo:.0f} días"
    )

    st.divider()

    # Gráfico
    st.subheader("Distribución del Lead Time")

    histograma = (
        lead_time
        .group_by("lead_time_days")
        .len()
        .sort("lead_time_days")
        .to_pandas()
        .set_index("lead_time_days")
    )

    st.bar_chart(histograma)

    st.subheader("Datos")

    st.dataframe(
        lead_time.to_pandas(),
        use_container_width=True
    )


# ==========================================
# 2. CAPACIDAD FINANCIERA
# ==========================================

elif opcion == "💰 Capacidad financiera":

    st.header("💰 Capacidad financiera por región")

    st.markdown(
        """
        Analiza el saldo de los clientes y el valor de los pedidos
        pendientes para estimar la capacidad financiera por región.
        """
    )

    # Métricas
    total_balance = region_financial["customer_account_balance"].sum()
    total_pending = region_financial["pending_orders_value"].sum()
    total_capacity = region_financial["financial_capacity"].sum()

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Saldo de clientes",
        f"${total_balance:,.0f}"
    )

    col2.metric(
        "Pedidos pendientes",
        f"${total_pending:,.0f}"
    )

    col3.metric(
        "Capacidad financiera",
        f"${total_capacity:,.0f}"
    )

    st.divider()

    st.subheader("Capacidad financiera por región")

    grafico = (
        region_financial
        .select([
            "region",
            "financial_capacity"
        ])
        .to_pandas()
        .set_index("region")
    )

    st.bar_chart(grafico)

    st.subheader("Detalle por región")

    st.dataframe(
        region_financial.to_pandas(),
        use_container_width=True
    )


# ==========================================
# 3. FABRICANTES
# ==========================================

elif opcion == "🏭 Rendimiento de fabricantes":

    st.header("🏭 Rendimiento de fabricantes")

    st.markdown(
        """
        Compara las ventas y los ingresos netos generados por
        cada fabricante.
        """
    )

    # Métricas
    total_gross = manufacturer["gross_sales"].sum()
    total_net = manufacturer["net_revenue"].sum()
    total_quantity = manufacturer["total_quantity"].sum()

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Ventas brutas",
        f"${total_gross:,.0f}"
    )

    col2.metric(
        "Ingresos netos",
        f"${total_net:,.0f}"
    )

    col3.metric(
        "Cantidad vendida",
        f"{total_quantity:,.0f}"
    )

    st.divider()

    st.subheader("Ventas por fabricante")

    grafico = (
        manufacturer
        .select([
            "manufacturer",
            "gross_sales",
            "net_revenue"
        ])
        .to_pandas()
        .set_index("manufacturer")
    )

    st.bar_chart(grafico)

    st.subheader("Detalle de fabricantes")

    st.dataframe(
        manufacturer.to_pandas(),
        use_container_width=True
    )


# ==========================================
# PIE
# ==========================================

st.sidebar.divider()

st.sidebar.info(
    "TPC-H · PySpark · Polars · Kimball"
)