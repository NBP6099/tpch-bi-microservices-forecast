"""Dashboard cliente y académica para Solemne II (TPC-H / Package 5).

Prioriza el flujo predictivo requerido en Solemne II y conserva los tres
análisis del Data Mart original de Solemne I. Los análisis pesados filtrados
solo se ejecutan cuando el usuario los solicita explícitamente.
"""
from __future__ import annotations

import json
import time
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

st.set_page_config(
    page_title="TPC-H | Pronóstico y Business Intelligence",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

API_DEFAULT = "http://127.0.0.1:8100"
API_TIMEOUT = 1800

st.markdown("""
<style>
    .block-container {max-width: 1480px; padding-top: 1.35rem; padding-bottom: 2.4rem;}
    h1, h2, h3 {letter-spacing: -0.025em;}
    h1 {font-weight: 760;}
    h2 {font-weight: 700;}
    [data-testid="stMetric"] {background: #fff; border: 1px solid #e4eaf0;
        border-radius: 12px; padding: 13px 16px; min-height: 100px;}
    [data-testid="stMetricLabel"] {color: #536579; font-size: .82rem;}
    [data-testid="stMetricValue"] {color: #15283b; font-weight: 700; font-size: clamp(1.15rem, 2vw, 1.8rem);}
    div[data-testid="stAlert"] {border-radius: 10px;}
    .eyebrow {color: #58738d; text-transform: uppercase; letter-spacing: .13em;
        font-size: .72rem; font-weight: 800; margin-bottom: .25rem;}
    .lead {color: #526477; font-size: 1.02rem; line-height: 1.55;}
    .small-note {color: #68798b; font-size: .82rem;}
    .step-card {background: #f7f9fb; border: 1px solid #e3eaf0; border-radius: 12px;
        padding: 15px 17px; min-height: 105px;}
    .step-number {color: #3e6685; font-size: .72rem; font-weight: 800; letter-spacing: .1em;}
    .step-title {color: #203246; font-size: 1.02rem; font-weight: 700; margin-top: .2rem;}
    .step-text {color: #66778a; font-size: .84rem; margin-top: .25rem;}
    hr {border-color: #e4eaf0;}
</style>
""", unsafe_allow_html=True)


# -----------------------------------------------------------------------------
# API y utilidades
# -----------------------------------------------------------------------------
def api_get(base: str, path: str, params: dict | None = None, timeout: int = 120):
    response = requests.get(f"{base}{path}", params=params, timeout=timeout)
    response.raise_for_status()
    return response.json()


def api_post(base: str, path: str, payload: dict | None = None, timeout: int = API_TIMEOUT):
    response = requests.post(f"{base}{path}", json=payload or {}, timeout=timeout)
    if not response.ok:
        try:
            detail = response.json().get("detail", response.text)
        except Exception:
            detail = response.text
        raise RuntimeError(str(detail))
    return response.json()


def graphql(base: str, query: str) -> dict[str, Any]:
    response = requests.post(f"{base}/graphql", json={"query": query}, timeout=120)
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        raise RuntimeError("GraphQL: " + "; ".join(e.get("message", "Error") for e in payload["errors"]))
    return payload["data"]


@st.cache_data(ttl=900, show_spinner=False)
def cached_filter_options(base: str) -> dict[str, Any]:
    return api_get(base, "/api/filter-options", timeout=API_TIMEOUT)


@st.cache_data(ttl=3600, show_spinner=False)
def cached_region_financial(base: str) -> list[dict[str, Any]]:
    data = graphql(base, """{ regionFinancial { region customerAccountBalance pendingOrdersValue financialCapacity } }""")
    return data["regionFinancial"]


@st.cache_data(ttl=3600, show_spinner=False)
def cached_manufacturer_performance(base: str) -> list[dict[str, Any]]:
    data = graphql(base, """{ manufacturerPerformance { manufacturer grossSales netRevenue totalQuantity uniqueOrders } }""")
    return data["manufacturerPerformance"]


@st.cache_data(ttl=3600, show_spinner=False)
def cached_monthly_sales(base: str) -> list[dict[str, Any]]:
    data = graphql(base, """{ monthlySales(yearFrom: 1992, yearTo: 1998) { period netRevenue totalQuantity orderCount } }""")
    return data["monthlySales"]


@st.cache_data(ttl=3600, show_spinner=False)
def cached_lead_time(base: str) -> dict[str, Any]:
    return api_get(base, "/api/package5/lead-time", timeout=API_TIMEOUT)


@st.cache_data(ttl=600, show_spinner=False)
def cached_filtered_analytics(base: str, payload_json: str) -> dict[str, Any]:
    return api_post(base, "/api/analytics", json.loads(payload_json), timeout=API_TIMEOUT)


def fmt_num(value: Any, decimals: int = 2) -> str:
    try:
        raw = f"{float(value):,.{decimals}f}"
        return raw.replace(",", "_").replace(".", ",").replace("_", ".")
    except (TypeError, ValueError):
        return "—"


def fmt_compact(value: Any, decimals: int = 2) -> str:
    try:
        v = float(value)
        a = abs(v)
        if a >= 1_000_000_000:
            return f"{fmt_num(v / 1_000_000_000, decimals)} mil M"
        if a >= 1_000_000:
            return f"{fmt_num(v / 1_000_000, decimals)} M"
        if a >= 1_000:
            return f"{fmt_num(v / 1_000, 1)} mil"
        return fmt_num(v, 0)
    except (TypeError, ValueError):
        return "—"


def fmt_money(value: Any) -> str:
    return fmt_num(value, 2)


def draw_bar(df: pd.DataFrame, x: str, y: str, title: str, x_title: str, height: int = 390):
    if df.empty:
        st.info("No hay datos disponibles para mostrar.")
        return
    plot = px.bar(df, x=x, y=y, orientation="h", text_auto=".3s", color=x,
                  color_continuous_scale="Blues", title=title)
    plot.update_layout(height=height, coloraxis_showscale=False,
                       margin=dict(l=10, r=15, t=50, b=10),
                       xaxis_title=x_title, yaxis_title=None,
                       yaxis={"categoryorder": "total ascending"})
    plot.update_traces(textposition="outside", cliponaxis=False)
    st.plotly_chart(plot, use_container_width=True)


def _select_range_slider(label: str, bounds: dict[str, Any], key: str, integer: bool = False):
    low = float(bounds.get("min") or 0)
    high = float(bounds.get("max") or 0)
    if high <= low:
        st.caption(f"{label}: {fmt_num(low, 0 if integer else 2)} (sin variación)")
        return low, high
    if integer:
        return st.slider(label, min_value=int(low), max_value=int(high),
                         value=(int(low), int(high)), key=key)
    return st.slider(label, min_value=low, max_value=high, value=(low, high),
                     step=max((high - low) / 100, 0.01), format="%.2f", key=key)


def _filter_signature(filters: dict[str, Any]) -> str:
    return json.dumps(filters, sort_keys=True, ensure_ascii=False)


def _has_extra_filters(filters: dict[str, Any]) -> bool:
    list_keys = [
        "regions", "nations", "market_segments", "manufacturers", "brands",
        "part_types", "containers", "order_statuses", "order_priorities",
        "return_flags", "line_statuses", "ship_modes", "ship_instructions",
    ]
    numeric_keys = [
        "quantity_min", "quantity_max", "discount_min_pct", "discount_max_pct",
        "tax_min_pct", "tax_max_pct", "net_revenue_min", "net_revenue_max",
        "lead_time_min", "lead_time_max", "part_size_min", "part_size_max",
    ]
    return any(filters.get(k) for k in list_keys) or any(filters.get(k) is not None for k in numeric_keys)


def build_forecast_filters(options: dict[str, Any]) -> dict[str, Any]:
    current = st.session_state.get("applied_filters", {})
    date_labels = {
        "order_date": "Fecha del pedido",
        "ship_date": "Fecha de envío",
        "commit_date": "Fecha comprometida",
        "receipt_date": "Fecha de recepción",
    }
    ranges = options["date_ranges"]
    numeric = options["numeric_ranges"]
    with st.sidebar.form("forecast_filters"):
        st.markdown("### Filtros del pronóstico")
        st.caption("Se aplican al histórico utilizado para entrenar y proyectar ingresos netos mensuales.")
        date_field_label = st.selectbox(
            "Fecha de referencia", list(date_labels.values()),
            index=list(date_labels).index(current.get("date_field", "order_date"))
            if current.get("date_field", "order_date") in date_labels else 0,
            key="forecast_date_field",
        )
        date_field = {v: k for k, v in date_labels.items()}[date_field_label]
        date_bounds = ranges.get(date_field, {})
        min_date = pd.to_datetime(date_bounds.get("min") or "1992-01-01").date()
        max_date = pd.to_datetime(date_bounds.get("max") or "1998-12-31").date()
        # Al cambiar el campo de fecha (pedido/envío/compromiso/recepción),
        # los límites disponibles también cambian. El rango aplicado al campo
        # anterior puede quedar fuera de estos límites; por eso se ajusta antes
        # de construir los date_input y se usa una key independiente por campo.
        def _bounded_date(value: Any, fallback: Any) -> Any:
            try:
                parsed = pd.to_datetime(value).date()
            except (TypeError, ValueError, OverflowError):
                parsed = fallback
            return min(max(parsed, min_date), max_date)

        c1, c2 = st.columns(2)
        same_date_field = current.get("date_field", "order_date") == date_field
        if same_date_field:
            default_from = _bounded_date(current.get("date_from"), min_date)
            default_to = _bounded_date(current.get("date_to"), max_date)
        else:
            # Al cambiar de referencia temporal, empezar con todo el rango válido.
            default_from, default_to = min_date, max_date
        date_from = c1.date_input(
            "Desde", value=default_from, min_value=min_date, max_value=max_date,
            key=f"forecast_date_from_{date_field}",
        )
        date_to = c2.date_input(
            "Hasta", value=default_to, min_value=min_date, max_value=max_date,
            key=f"forecast_date_to_{date_field}",
        )
        regions = st.multiselect("Región", options.get("regions", []), default=current.get("regions", []), key="forecast_regions")
        with st.expander("Filtros avanzados", expanded=False):
            nations = st.multiselect("País", options.get("nations", []), default=current.get("nations", []), key="forecast_nations")
            segments = st.multiselect("Segmento de cliente", options.get("market_segments", []), default=current.get("market_segments", []), key="forecast_segments")
            manufacturers = st.multiselect("Fabricante", options.get("manufacturers", []), default=current.get("manufacturers", []), key="forecast_manufacturers")
            brands = st.multiselect("Marca", options.get("brands", []), default=current.get("brands", []), key="forecast_brands")
            part_types = st.multiselect("Tipo de producto", options.get("part_types", []), default=current.get("part_types", []), key="forecast_part_types")
            containers = st.multiselect("Contenedor", options.get("containers", []), default=current.get("containers", []), key="forecast_containers")
            st.markdown("**Pedidos y logística**")
            order_statuses = st.multiselect("Estado del pedido", options.get("order_statuses", []), default=current.get("order_statuses", []), key="forecast_order_statuses")
            order_priorities = st.multiselect("Prioridad", options.get("order_priorities", []), default=current.get("order_priorities", []), key="forecast_order_priorities")
            return_flags = st.multiselect("Indicador de devolución", options.get("return_flags", []), default=current.get("return_flags", []), key="forecast_return_flags")
            line_statuses = st.multiselect("Estado de línea", options.get("line_statuses", []), default=current.get("line_statuses", []), key="forecast_line_statuses")
            ship_modes = st.multiselect("Medio de transporte", options.get("ship_modes", []), default=current.get("ship_modes", []), key="forecast_ship_modes")
            ship_instructions = st.multiselect("Instrucción de envío", options.get("ship_instructions", []), default=current.get("ship_instructions", []), key="forecast_ship_instructions")
            st.markdown("**Parámetros cuantitativos**")
            q_min, q_max = _select_range_slider("Cantidad por línea", numeric["quantity"], "adv_quantity", True)
            d_min, d_max = _select_range_slider("Descuento (%)", numeric["discount_pct"], "adv_discount")
            t_min, t_max = _select_range_slider("Impuesto (%)", numeric["tax_pct"], "adv_tax")
            rev_min, rev_max = _select_range_slider("Ingreso neto por línea", numeric["net_revenue"], "adv_revenue")
            lead_min, lead_max = _select_range_slider("Duración de entrega (días)", numeric["lead_time_days"], "adv_lead")
            size_min, size_max = _select_range_slider("Tamaño del producto", numeric["part_size"], "adv_size", True)
        submitted = st.form_submit_button("Aplicar filtros al pronóstico", type="primary", use_container_width=True)

    if not submitted:
        return current
    if date_from > date_to:
        st.sidebar.error("La fecha inicial no puede ser posterior a la fecha final.")
        return current

    filters: dict[str, Any] = {
        "date_field": date_field, "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
        "regions": regions, "nations": nations, "market_segments": segments,
        "manufacturers": manufacturers, "brands": brands, "part_types": part_types,
        "containers": containers, "order_statuses": order_statuses,
        "order_priorities": order_priorities, "return_flags": return_flags,
        "line_statuses": line_statuses, "ship_modes": ship_modes,
        "ship_instructions": ship_instructions,
    }
    for min_key, max_key, selected_min, selected_max, bounds in [
        ("quantity_min", "quantity_max", q_min, q_max, numeric["quantity"]),
        ("discount_min_pct", "discount_max_pct", d_min, d_max, numeric["discount_pct"]),
        ("tax_min_pct", "tax_max_pct", t_min, t_max, numeric["tax_pct"]),
        ("net_revenue_min", "net_revenue_max", rev_min, rev_max, numeric["net_revenue"]),
        ("lead_time_min", "lead_time_max", lead_min, lead_max, numeric["lead_time_days"]),
        ("part_size_min", "part_size_max", size_min, size_max, numeric["part_size"]),
    ]:
        if float(selected_min) > float(bounds.get("min") or 0) or float(selected_max) < float(bounds.get("max") or 0):
            filters[min_key], filters[max_key] = selected_min, selected_max
    return filters


def render_forecast(api_base: str, health: dict[str, Any], filters: dict[str, Any], options: dict[str, Any]):
    st.markdown('<div class="eyebrow">Modelo predictivo · Prophet</div>', unsafe_allow_html=True)
    st.title("Pronóstico de ingresos netos")
    st.markdown(
        '<p class="lead">Entrena el modelo con el histórico seleccionado, evalúa su precisión y genera una proyección de los próximos meses.</p>',
        unsafe_allow_html=True,
    )
    st.caption("Variable objetivo: ingresos netos mensuales. Los importes corresponden a unidades monetarias sintéticas del benchmark TPC-H, no a euros ni a ventas reales.")

    signature = _filter_signature(filters)
    selected_filters = sum(bool(filters.get(k)) for k in [
        "regions", "nations", "market_segments", "manufacturers", "brands", "part_types", "containers",
        "order_statuses", "order_priorities", "return_flags", "line_statuses", "ship_modes", "ship_instructions",
    ])
    custom_period = (
        filters.get("date_from") != options["date_ranges"].get(filters.get("date_field", "order_date"), {}).get("min")
        or filters.get("date_to") != options["date_ranges"].get(filters.get("date_field", "order_date"), {}).get("max")
        or filters.get("date_field", "order_date") != "order_date"
    )
    custom_filters = _has_extra_filters(filters) or custom_period

    k1, k2, k3 = st.columns(3)
    k1.metric("Líneas en FACT_SALES", f"{health.get('fact_rows', 0):,}")
    k2.metric("Meses históricos disponibles", f"{health.get('monthly_periods', 0):,}")
    k3.metric("Horizonte recomendado", "12 meses")

    with st.container(border=True):
        st.markdown("### Ejecutar el modelo predictivo")
        st.markdown("**Flujo de trabajo**")
        s1, s2, s3 = st.columns(3)
        with s1:
            st.markdown('<div class="step-card"><div class="step-number">PASO 1</div><div class="step-title">Entrenar</div><div class="step-text">Ajustar Prophet con la serie mensual filtrada.</div></div>', unsafe_allow_html=True)
        with s2:
            st.markdown('<div class="step-card"><div class="step-number">PASO 2</div><div class="step-title">Evaluar</div><div class="step-text">Validar con meses históricos reservados.</div></div>', unsafe_allow_html=True)
        with s3:
            st.markdown('<div class="step-card"><div class="step-number">PASO 3</div><div class="step-title">Predecir</div><div class="step-text">Proyectar ingresos y banda de incertidumbre.</div></div>', unsafe_allow_html=True)

        h1, h2 = st.columns([1, 2])
        horizon = h1.slider("Meses futuros a proyectar", min_value=3, max_value=36, value=12, step=1, key="forecast_horizon_ui")
        h2.caption(f"La predicción se generará para {horizon} meses posteriores al último mes histórico disponible.")
        with st.expander("Configuración avanzada del modelo (opcional)", expanded=False):
            ca, cb, cc = st.columns(3)
            seasonality_mode = ca.selectbox("Estacionalidad", ["Aditiva", "Multiplicativa"], index=0)
            interval_pct = cb.selectbox("Intervalo de incertidumbre", [80, 90, 95], index=1, format_func=lambda x: f"{x}%")
            changepoint = cc.selectbox("Flexibilidad de tendencia", [0.01, 0.05, 0.1, 0.2], index=1)
            seasonality = st.selectbox("Fuerza de estacionalidad", [1.0, 5.0, 10.0, 15.0, 20.0], index=2)

        if custom_filters:
            st.info("Has aplicado filtros específicos. El modelo calculará la serie desde FACT_SALES para respetar exactamente esa selección; esta consulta puede tardar más que el entrenamiento global.")
        else:
            st.success("Sin filtros adicionales: Prophet utilizará la serie mensual precalculada en SQLite para acelerar el entrenamiento.")

        run_forecast = st.button("ENTRENAR PROPHET Y GENERAR PRONÓSTICO", type="primary", use_container_width=True)
        if run_forecast:
            # Evita mostrar una predicción anterior si el nuevo entrenamiento falla.
            for state_key in ["s2_training_metrics", "s2_trained_signature", "s2_forecast", "s2_forecast_signature"]:
                st.session_state.pop(state_key, None)
            config = {
                "seasonality_mode": "additive" if seasonality_mode == "Aditiva" else "multiplicative",
                "interval_width": interval_pct / 100,
                "changepoint_prior_scale": float(changepoint),
                "seasonality_prior_scale": float(seasonality),
            }
            try:
                with st.spinner("1/3 · Preparando serie mensual y entrenando Prophet…"):
                    trained = api_post(api_base, "/api/train", {"filters": filters, "configuration": config}, timeout=API_TIMEOUT)
                st.session_state["s2_training_metrics"] = trained["metrics"]
                st.session_state["s2_trained_signature"] = signature
                st.session_state["s2_model_configuration"] = config
                with st.spinner("2/3 · Generando la proyección y los intervalos de incertidumbre…"):
                    forecast = api_get(api_base, "/api/forecast", {"months": horizon}, timeout=API_TIMEOUT)
                st.session_state["s2_forecast"] = forecast
                st.session_state["s2_forecast_signature"] = signature
                st.session_state["s2_forecast_horizon"] = horizon
                st.success("Modelo entrenado, evaluado y pronóstico generado correctamente.")
            except Exception as exc:
                st.error(f"No se pudo completar el proceso predictivo: {exc}")
                st.info("Comprueba que hay al menos 24 meses mensuales después de aplicar los filtros.")

    metrics = st.session_state.get("s2_training_metrics")
    trained_signature = st.session_state.get("s2_trained_signature")
    forecast = st.session_state.get("s2_forecast")
    forecast_signature = st.session_state.get("s2_forecast_signature")

    if metrics and trained_signature == signature and forecast and forecast_signature == signature:
        st.markdown("## Resultado del modelo")
        st.markdown("### Evaluación de precisión")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("MAE", fmt_compact(metrics.get("mae")), help=f"Error absoluto medio: {fmt_money(metrics.get('mae'))} unidades TPC-H.")
        m2.metric("RMSE", fmt_compact(metrics.get("rmse")), help=f"Raíz del error cuadrático medio: {fmt_money(metrics.get('rmse'))} unidades TPC-H.")
        m3.metric("MAPE", "N/D" if metrics.get("mape_percent") is None else f"{fmt_num(metrics['mape_percent'])}%")
        m4.metric("WAPE", f"{fmt_num(metrics.get('wape_percent', 0))}%")
        improvement = metrics.get("improvement_vs_naive_percent")
        st.caption(
            f"Validación temporal: {metrics.get('training_months')} meses de entrenamiento y "
            f"{metrics.get('holdout_months')} meses reservados · "
            f"Histórico {metrics.get('first_month')} – {metrics.get('last_month')} · "
            f"Comparación frente a baseline ingenuo: "
            f"{'N/D' if improvement is None else fmt_num(improvement) + '%'}"
        )
        st.markdown("### Histórico observado frente a predicción futura")
        saved_horizon = int(forecast.get("horizon_months", 0))
        if saved_horizon and saved_horizon != int(horizon):
            st.info(f"El gráfico mostrado contiene el último pronóstico guardado de {saved_horizon} meses. Pulsa el botón principal para actualizarlo a {horizon} meses.")
        hist = pd.DataFrame(forecast.get("historical", []))
        fut = pd.DataFrame(forecast.get("future", []))
        if not hist.empty and not fut.empty:
            hist["period"] = pd.to_datetime(hist["period"])
            fut["period"] = pd.to_datetime(fut["period"])
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=hist["period"], y=hist["actual"], mode="lines", name="Histórico real",
                line=dict(color="#315f82", width=2.8),
                hovertemplate="%{x|%b %Y}<br>Real: %{y:,.0f}<extra></extra>",
            ))
            fig.add_trace(go.Scatter(x=fut["period"], y=fut["upper"], mode="lines",
                                     line=dict(width=0), showlegend=False, hoverinfo="skip"))
            saved_interval = int(round(float(forecast.get("configuration", {}).get("interval_width", 0.90)) * 100))
            fig.add_trace(go.Scatter(x=fut["period"], y=fut["lower"], mode="lines",
                                     fill="tonexty", fillcolor="rgba(61, 145, 111, 0.18)",
                                     line=dict(width=0), name=f"Intervalo de incertidumbre ({saved_interval}%)",
                                     hoverinfo="skip"))
            fig.add_trace(go.Scatter(
                x=fut["period"], y=fut["predicted"], mode="lines+markers", name="Pronóstico Prophet",
                line=dict(color="#27845c", width=3, dash="dash"), marker=dict(size=6),
                hovertemplate="%{x|%b %Y}<br>Previsto: %{y:,.0f}<extra></extra>",
            ))
            last_month = pd.to_datetime(forecast["last_historical_month"])
            fig.add_vline(x=last_month, line_dash="dot", line_color="#bd8536", line_width=2,
                          annotation_text="Fin del histórico", annotation_position="top")
            fig.update_layout(
                height=510, hovermode="x unified", margin=dict(l=10, r=20, t=45, b=10),
                xaxis_title="Mes", yaxis_title="Ingresos netos (unidades TPC-H)",
                legend=dict(orientation="h", y=1.12),
            )
            st.plotly_chart(fig, use_container_width=True)
            st.caption("La zona sombreada representa el intervalo estadístico estimado por Prophet; no es una garantía del resultado futuro.")
            f1, f2, f3 = st.columns(3)
            f1.metric("Ingreso mensual previsto medio", fmt_compact(fut["predicted"].mean()), help=fmt_money(fut["predicted"].mean()) + " unidades TPC-H")
            f2.metric("Ingreso acumulado previsto", fmt_compact(fut["predicted"].sum()), help=fmt_money(fut["predicted"].sum()) + " unidades TPC-H")
            f3.metric("Último mes proyectado", fut["period"].max().strftime("%m/%Y"))
            forecast_table = fut.rename(columns={
                "period": "Mes", "predicted": "Ingreso previsto",
                "lower": "Límite inferior", "upper": "Límite superior",
            }).copy()
            forecast_table["Mes"] = forecast_table["Mes"].dt.strftime("%Y-%m")
            st.markdown("#### Tabla de predicciones")
            display_table = forecast_table.copy()
            for col in ["Ingreso previsto", "Límite inferior", "Límite superior"]:
                display_table[col] = display_table[col].map(lambda value: fmt_num(value, 2))
            st.dataframe(display_table, use_container_width=True, hide_index=True)
            st.download_button("Descargar predicción en CSV", fut.to_csv(index=False).encode("utf-8-sig"),
                               "pronostico_ingresos_mensuales.csv", "text/csv")
        else:
            st.warning("El modelo terminó, pero no devolvió puntos históricos y futuros para representar.")
    else:
        if metrics and trained_signature != signature:
            st.warning("Los filtros han cambiado. Ejecuta de nuevo el proceso para que la predicción corresponda a esta selección.")
        st.markdown("## Histórico disponible")
        if not custom_filters:
            try:
                monthly = pd.DataFrame(cached_monthly_sales(api_base))
                if not monthly.empty:
                    monthly["period"] = pd.to_datetime(monthly["period"])
                    fig = px.line(monthly, x="period", y="netRevenue", markers=False,
                                  labels={"period": "Mes", "netRevenue": "Ingresos netos"})
                    fig.update_traces(line_color="#315f82", line_width=2.5)
                    fig.update_layout(height=350, margin=dict(l=10, r=10, t=20, b=10),
                                      xaxis_title="Mes", yaxis_title="Ingresos netos (unidades TPC-H)")
                    st.plotly_chart(fig, use_container_width=True)
                    st.caption("Vista histórica global de la serie mensual precalculada en SQLite. Al ejecutar Prophet se mostrará la comparación exacta con la proyección futura.")
            except Exception as exc:
                st.warning(f"No se pudo cargar la vista histórica global: {exc}")
        else:
            st.info("Los filtros seleccionados se aplicarán al entrenamiento. Ejecuta el modelo para generar la serie histórica filtrada y la proyección futura.")
        st.info("Todavía no existe un pronóstico generado para esta selección. Pulsa el botón **ENTRENAR PROPHET Y GENERAR PRONÓSTICO** para completar los tres pasos.")


def render_region_financial(api_base: str):
    st.markdown('<div class="eyebrow">Solemne I · Package 5 · Dimensión espacial</div>', unsafe_allow_html=True)
    st.title("Capacidad financiera por región")
    st.markdown('<p class="lead">Combina el saldo agregado de clientes y el valor de los pedidos pendientes para comparar la capacidad financiera de las regiones.</p>', unsafe_allow_html=True)
    st.caption("Este análisis recupera el Data Mart original de la Solemne I y conserva su definición. No aplica los filtros de entrenamiento de Prophet.")
    try:
        df = pd.DataFrame(cached_region_financial(api_base))
    except Exception as exc:
        st.error(f"No se pudo recuperar mart_region_financial mediante GraphQL: {exc}")
        return
    if df.empty:
        st.warning("El Data Mart no contiene filas.")
        return
    total_balance = df["customerAccountBalance"].sum()
    total_pending = df["pendingOrdersValue"].sum()
    total_capacity = df["financialCapacity"].sum()
    a, b, c = st.columns(3)
    a.metric("Saldo de clientes", fmt_compact(total_balance), help=fmt_money(total_balance) + " unidades TPC-H")
    b.metric("Pedidos pendientes", fmt_compact(total_pending), help=fmt_money(total_pending) + " unidades TPC-H")
    c.metric("Capacidad financiera", fmt_compact(total_capacity), help=fmt_money(total_capacity) + " unidades TPC-H")
    st.markdown("### Comparación de capacidad por región")
    chart_df = df.rename(columns={"region": "Región", "financialCapacity": "Capacidad financiera"}).sort_values("Capacidad financiera")
    fig = px.bar(chart_df, x="Capacidad financiera", y="Región", orientation="h", color="Capacidad financiera",
                 color_continuous_scale="Blues", text_auto=".3s")
    fig.update_layout(height=390, coloraxis_showscale=False, margin=dict(l=10, r=25, t=15, b=10),
                      xaxis_title="Unidades monetarias sintéticas TPC-H", yaxis_title=None)
    fig.update_traces(textposition="outside", cliponaxis=False)
    st.plotly_chart(fig, use_container_width=True)
    detail = df.rename(columns={
        "region": "Región", "customerAccountBalance": "Saldo de clientes",
        "pendingOrdersValue": "Valor de pedidos pendientes", "financialCapacity": "Capacidad financiera",
    })
    st.markdown("### Detalle por región")
    st.dataframe(detail, use_container_width=True, hide_index=True)


def render_manufacturers(api_base: str):
    st.markdown('<div class="eyebrow">Solemne I · Package 5 · Dimensión estructural</div>', unsafe_allow_html=True)
    st.title("Rendimiento de fabricantes")
    st.markdown('<p class="lead">Compara ventas brutas, ingresos netos, cantidades comercializadas y pedidos únicos por fabricante.</p>', unsafe_allow_html=True)
    st.caption("Este análisis recupera mart_manufacturer, el Data Mart original de la Solemne I. Se conserva su cálculo y no se sustituye por una agregación distinta.")
    try:
        df = pd.DataFrame(cached_manufacturer_performance(api_base))
    except Exception as exc:
        st.error(f"No se pudo recuperar mart_manufacturer mediante GraphQL: {exc}")
        return
    if df.empty:
        st.warning("El Data Mart no contiene filas.")
        return
    a, b, c, d = st.columns(4)
    a.metric("Ventas brutas", fmt_compact(df["grossSales"].sum()), help=fmt_money(df["grossSales"].sum()) + " unidades TPC-H")
    b.metric("Ingresos netos", fmt_compact(df["netRevenue"].sum()), help=fmt_money(df["netRevenue"].sum()) + " unidades TPC-H")
    c.metric("Artículos vendidos", fmt_compact(df["totalQuantity"].sum()))
    d.metric("Pedidos únicos", fmt_compact(df["uniqueOrders"].sum(), 0))
    st.markdown("### Ventas e ingresos netos por fabricante")
    chart_df = df.rename(columns={"manufacturer": "Fabricante", "grossSales": "Ventas brutas", "netRevenue": "Ingresos netos"})
    chart_df = chart_df.melt(id_vars="Fabricante", value_vars=["Ventas brutas", "Ingresos netos"],
                             var_name="Indicador", value_name="Importe")
    fig = px.bar(chart_df, x="Importe", y="Fabricante", color="Indicador", barmode="group", orientation="h",
                 color_discrete_sequence=["#8aa8bf", "#2f6e91"])
    fig.update_layout(height=420, margin=dict(l=10, r=15, t=20, b=10), xaxis_title="Unidades monetarias sintéticas TPC-H", yaxis_title=None)
    st.plotly_chart(fig, use_container_width=True)
    detail = df.rename(columns={
        "manufacturer": "Fabricante", "grossSales": "Ventas brutas", "netRevenue": "Ingresos netos",
        "totalQuantity": "Cantidad vendida", "uniqueOrders": "Pedidos únicos",
    })
    st.markdown("### Detalle de fabricantes")
    st.dataframe(detail, use_container_width=True, hide_index=True)


def render_lead_time(api_base: str):
    st.markdown('<div class="eyebrow">Solemne I · Package 5 · Optimización operativa</div>', unsafe_allow_html=True)
    st.title("Tiempo de ciclo de los pedidos")
    st.markdown('<p class="lead">Mide el tiempo transcurrido entre la fecha del pedido y la recepción final de sus productos.</p>', unsafe_allow_html=True)
    st.caption("Se utiliza el Data Mart original mart_lead_time, calculado a nivel de pedido en la Solemne I.")
    try:
        data = cached_lead_time(api_base)
    except Exception as exc:
        st.error(f"No se pudo recuperar mart_lead_time: {exc}")
        return
    summary = data["summary"]
    a, b, c, d = st.columns(4)
    a.metric("Pedidos analizados", f"{summary.get('order_count', 0):,}")
    b.metric("Lead Time promedio", f"{fmt_num(summary.get('average_days'), 1)} días")
    c.metric("Lead Time mínimo", f"{fmt_num(summary.get('minimum_days'), 0)} días")
    d.metric("Lead Time máximo", f"{fmt_num(summary.get('maximum_days'), 0)} días")
    hist = pd.DataFrame(data.get("histogram", []))
    dist = pd.DataFrame(data.get("distribution", []))
    st.markdown("### Distribución exacta del Lead Time")
    if not hist.empty:
        fig = px.bar(hist, x="lead_time_days", y="order_count", color="order_count",
                     color_continuous_scale="Teal", labels={
                         "lead_time_days": "Días entre pedido y recepción", "order_count": "Pedidos",
                     })
        fig.update_layout(height=390, coloraxis_showscale=False, margin=dict(l=10, r=10, t=15, b=10),
                          xaxis_title="Lead Time (días)", yaxis_title="Pedidos")
        st.plotly_chart(fig, use_container_width=True)
    if not dist.empty:
        st.markdown("### Resumen por tramos de duración")
        st.dataframe(dist.rename(columns={
            "bucket": "Tramo de duración", "order_count": "Pedidos", "average_days": "Promedio (días)",
            "minimum_days": "Mínimo (días)", "maximum_days": "Máximo (días)",
        }), use_container_width=True, hide_index=True)
    with st.expander("Muestra de los 100 pedidos con mayor tiempo de ciclo"):
        sample = pd.DataFrame(data.get("longest_orders", []))
        st.dataframe(sample.rename(columns={
            "orderkey": "Pedido", "custkey": "Cliente", "order_date": "Fecha de pedido",
            "order_status": "Estado", "order_total_price": "Valor total", "final_receipt_date": "Recepción final",
            "lead_time_days": "Lead Time (días)",
        }), use_container_width=True, hide_index=True)


def render_explorer(api_base: str, filters: dict[str, Any]):
    st.markdown('<div class="eyebrow">Análisis complementario · Consultas filtradas</div>', unsafe_allow_html=True)
    st.title("Exploración analítica avanzada")
    st.markdown('<p class="lead">Analiza la serie histórica y distribuciones aplicando los filtros del panel lateral a FACT_SALES.</p>', unsafe_allow_html=True)
    st.warning("Esta consulta explora FACT_SALES (6 millones de filas) y puede tardar más. Se ejecuta solo cuando pulsas el botón.")
    c1, c2 = st.columns(2)
    frequency = c1.selectbox("Frecuencia temporal", ["Mes", "Trimestre", "Año", "Semana", "Día"], index=0)
    breakdown = c2.selectbox("Dimensión para comparar", ["region", "manufacturer", "brand", "part_type", "ship_mode", "order_status"],
                             format_func=lambda x: {
                                 "region": "Región", "manufacturer": "Fabricante", "brand": "Marca",
                                 "part_type": "Tipo de producto", "ship_mode": "Medio de transporte", "order_status": "Estado del pedido",
                             }[x])
    if st.button("Consultar FACT_SALES con estos filtros", type="primary", use_container_width=True):
        payload = {"filters": filters, "frequency": frequency, "breakdown": breakdown, "include_details": False}
        try:
            with st.spinner("Consultando y agregando FACT_SALES en SQLite…"):
                result = cached_filtered_analytics(api_base, json.dumps(payload, sort_keys=True, ensure_ascii=False))
            st.session_state["s2_explorer_result"] = result
            st.session_state["s2_explorer_signature"] = _filter_signature(filters) + frequency + breakdown
        except Exception as exc:
            st.error(f"No se pudo completar el análisis: {exc}")
    result = st.session_state.get("s2_explorer_result")
    expected_sig = _filter_signature(filters) + frequency + breakdown
    if result and st.session_state.get("s2_explorer_signature") == expected_sig:
        summary = result["summary"]
        m1, m2, m3 = st.columns(3)
        m1.metric("Ingresos netos", fmt_compact(summary.get("net_revenue")), help=fmt_money(summary.get("net_revenue")) + " unidades TPC-H")
        m2.metric("Pedidos", f"{summary.get('order_count', 0):,}")
        m3.metric("Tiempo medio", f"{fmt_num(summary.get('average_lead_time'), 1)} días")
        series = pd.DataFrame(result.get("series", []))
        if not series.empty:
            parsed_periods = pd.to_datetime(series["period"], errors="coerce")
            x_column = "period_date" if parsed_periods.notna().all() else "period"
            if x_column == "period_date":
                series["period_date"] = parsed_periods
            fig = px.line(series, x=x_column, y="net_revenue", markers=True,
                          labels={x_column: "Periodo", "net_revenue": "Ingresos netos"})
            fig.update_traces(line_color="#315f82", line_width=2.5)
            fig.update_layout(height=370, margin=dict(l=10, r=10, t=15, b=10), xaxis_title="Periodo", yaxis_title="Unidades TPC-H")
            st.markdown("### Evolución temporal filtrada")
            st.plotly_chart(fig, use_container_width=True)
        df = pd.DataFrame(result.get("breakdown", []))
        if not df.empty:
            st.markdown("### Distribución por dimensión seleccionada")
            chart_df = df.rename(columns={"label": "Categoría"}).sort_values("net_revenue")
            fig = px.bar(chart_df, x="net_revenue", y="Categoría", orientation="h", color="net_revenue",
                         color_continuous_scale="Blues", text_auto=".3s")
            fig.update_layout(height=max(330, 42 * len(chart_df)), coloraxis_showscale=False,
                              margin=dict(l=10, r=20, t=15, b=10), xaxis_title="Ingresos netos TPC-H", yaxis_title=None)
            st.plotly_chart(fig, use_container_width=True)
            st.dataframe(df.rename(columns={
                "label": "Categoría", "net_revenue": "Ingresos netos", "total_quantity": "Artículos",
                "order_count": "Pedidos", "average_lead_time": "Entrega media (días)",
            }), use_container_width=True, hide_index=True)


# -----------------------------------------------------------------------------
# Cabecera, estado y carga
# -----------------------------------------------------------------------------
st.sidebar.markdown("## SOLEMNE II")
api_base = st.sidebar.text_input("API de datos", API_DEFAULT).rstrip("/")
st.sidebar.caption("FastAPI · GraphQL · SQLite · Prophet")

st.markdown('<div class="eyebrow">Business intelligence · TPC-H benchmark</div>', unsafe_allow_html=True)
st.title("Análisis comercial, logístico y predictivo")
st.markdown('<p class="lead">Extensión de la arquitectura Kimball de la Solemne I. Análisis del Package 5 y pronóstico temporal mediante Prophet.</p>', unsafe_allow_html=True)

try:
    health = api_get(api_base, "/health", timeout=10)
except Exception as exc:
    st.error(f"No se puede conectar con FastAPI: {exc}")
    st.info("Desde la raíz del proyecto, ejecuta `python src/api_solemne2.py` en una terminal y déjala abierta.")
    st.stop()

with st.sidebar.expander("Administración de SQLite", expanded=False):
    st.caption("La base ya está cargada. Solo usa esta acción para reconstruirla desde los Parquet.")
    if st.button("Cargar / actualizar SQLite", use_container_width=True):
        try:
            started = api_post(api_base, "/api/load/start", {})
            if started.get("started"):
                bar = st.progress(0, text="Iniciando carga…")
                state_slot = st.empty()
                while True:
                    state = api_get(api_base, "/api/load/status", timeout=30)
                    pct = float(state.get("percent") or 0)
                    bar.progress(min(100, int(pct)), text=f"{state.get('table') or 'Preparando'} · {pct:.1f}%")
                    state_slot.caption(f"{state.get('loaded', 0):,} / {state.get('expected', 0):,} filas de la tabla actual")
                    if state.get("done"):
                        if state.get("error"):
                            st.error(state["error"])
                        else:
                            st.success("SQLite actualizada correctamente.")
                            st.cache_data.clear()
                            st.rerun()
                        break
                    time.sleep(1.2)
            else:
                st.info(started.get("message", "La carga ya está en ejecución."))
        except Exception as exc:
            st.error(f"No se pudo iniciar la carga: {exc}")

if not health.get("database_ready"):
    st.warning("SQLite todavía no está preparada. Abre Administración de SQLite y ejecuta la carga una vez.")
    st.stop()

s1, s2, s3 = st.columns(3)
s1.metric("Estado API", "Operativa")
s2.metric("Filas en FACT_SALES", f"{health.get('fact_rows', 0):,}")
s3.metric("Periodos mensuales", f"{health.get('monthly_periods', 0):,}")

# Filtros (solo afectan al pronóstico y al explorador; los Data Marts históricos
# del Package 5 se presentan con su alcance original de Solemne I).
try:
    options = cached_filter_options(api_base)
except Exception as exc:
    st.error(f"No se pudieron cargar las opciones de filtros: {exc}")
    st.stop()

filter_widget_keys = [
    "forecast_date_field", "forecast_date_from", "forecast_date_to", "forecast_regions",
    "forecast_nations", "forecast_segments", "forecast_manufacturers", "forecast_brands",
    "forecast_part_types", "forecast_containers", "forecast_order_statuses", "forecast_order_priorities",
    "forecast_return_flags", "forecast_line_statuses", "forecast_ship_modes", "forecast_ship_instructions",
    "adv_quantity", "adv_discount", "adv_tax", "adv_revenue", "adv_lead", "adv_size",
]
if st.sidebar.button("Restablecer filtros", use_container_width=True):
    for key in ["applied_filters", "s2_training_metrics", "s2_trained_signature", "s2_forecast", "s2_forecast_signature"] + filter_widget_keys:
        st.session_state.pop(key, None)
    st.rerun()

if "applied_filters" not in st.session_state:
    default_dates = options["date_ranges"].get("order_date", {})
    st.session_state["applied_filters"] = {
        "date_field": "order_date", "date_from": default_dates.get("min"),
        "date_to": default_dates.get("max"),
    }
filters_before = st.session_state["applied_filters"].copy()
filters_after = build_forecast_filters(options)
if filters_after != filters_before:
    st.session_state["applied_filters"] = filters_after
    for key in ["s2_training_metrics", "s2_trained_signature", "s2_forecast", "s2_forecast_signature"]:
        st.session_state.pop(key, None)
    st.sidebar.success("Filtros actualizados. El próximo entrenamiento usará esta selección.")
filters = st.session_state["applied_filters"]

with st.sidebar:
    st.markdown("---")
    page = st.radio(
        "Navegación",
        ["Pronóstico (principal)", "Capacidad financiera por región", "Rendimiento de fabricantes", "Tiempo de ciclo de pedidos", "Exploración analítica avanzada"],
        index=0,
    )

if page == "Pronóstico (principal)":
    render_forecast(api_base, health, filters, options)
elif page == "Capacidad financiera por región":
    render_region_financial(api_base)
elif page == "Rendimiento de fabricantes":
    render_manufacturers(api_base)
elif page == "Tiempo de ciclo de pedidos":
    render_lead_time(api_base)
else:
    render_explorer(api_base, filters)

st.divider()
st.caption("Solemne II · FastAPI + GraphQL + SQLite + Prophet · Datos sintéticos del benchmark TPC-H. Importes expresados en unidades monetarias TPC-H, no en euros.")
