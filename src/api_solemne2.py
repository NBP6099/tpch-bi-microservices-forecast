"""API FastAPI + Strawberry GraphQL de Solemne II.

GraphQL sirve las consultas estructuradas del BI; REST gestiona la carga,
los filtros analíticos y el ciclo de entrenamiento/pronóstico.
Ejecutar desde la raíz: python src/api_solemne2.py
"""
from __future__ import annotations

import threading
from typing import Any

import strawberry
import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException
from strawberry.fastapi import GraphQLRouter

from sqlite_store_s2 import (
    DB_PATH,
    database_status,
    get_analytics,
    get_connection,
    get_filter_options,
    get_monthly_series,
    get_package5_lead_time,
    load_project_to_sqlite,
)
from predictive_prophet_s2 import forecaster


@strawberry.type
class ApiStatus:
    database_ready: bool
    fact_rows: int
    monthly_periods: int


@strawberry.type
class MonthlySale:
    period: str
    net_revenue: float
    total_quantity: float
    order_count: int


@strawberry.type
class RegionFinancial:
    region: str
    customer_account_balance: float
    pending_orders_value: float
    financial_capacity: float


@strawberry.type
class ManufacturerPerformance:
    manufacturer: str
    gross_sales: float
    net_revenue: float
    total_quantity: float
    unique_orders: int


@strawberry.type
class LeadTimeSummary:
    orders: int
    average_days: float
    minimum_days: int
    maximum_days: int


@strawberry.type
class Query:
    @strawberry.field
    def status(self) -> ApiStatus:
        status = database_status()
        return ApiStatus(
            database_ready=status["database_ready"],
            fact_rows=status["fact_rows"],
            monthly_periods=status["monthly_periods"],
        )

    @strawberry.field
    def monthly_sales(self, year_from: int = 1992, year_to: int = 1998) -> list[MonthlySale]:
        if year_from > year_to:
            raise ValueError("yearFrom no puede ser posterior a yearTo")
        from contextlib import closing
        with closing(get_connection()) as conn:
            rows = conn.execute(
                "SELECT period, net_revenue, total_quantity, order_count FROM monthly_sales "
                "WHERE CAST(substr(period,1,4) AS INTEGER) BETWEEN ? AND ? ORDER BY period",
                (year_from, year_to),
            ).fetchall()
        return [MonthlySale(
            period=str(r["period"]),
            net_revenue=float(r["net_revenue"] or 0),
            total_quantity=float(r["total_quantity"] or 0),
            order_count=int(r["order_count"] or 0),
        ) for r in rows]

    @strawberry.field
    def region_financial(self) -> list[RegionFinancial]:
        from contextlib import closing
        with closing(get_connection()) as conn:
            rows = conn.execute(
                "SELECT region, customer_account_balance, pending_orders_value, financial_capacity "
                "FROM mart_region_financial ORDER BY financial_capacity DESC"
            ).fetchall()
        return [RegionFinancial(
            region=str(r["region"]),
            customer_account_balance=float(r["customer_account_balance"] or 0),
            pending_orders_value=float(r["pending_orders_value"] or 0),
            financial_capacity=float(r["financial_capacity"] or 0),
        ) for r in rows]

    @strawberry.field
    def manufacturer_performance(self) -> list[ManufacturerPerformance]:
        from contextlib import closing
        with closing(get_connection()) as conn:
            rows = conn.execute(
                "SELECT manufacturer, gross_sales, net_revenue, total_quantity, unique_orders "
                "FROM mart_manufacturer ORDER BY net_revenue DESC"
            ).fetchall()
        return [ManufacturerPerformance(
            manufacturer=str(r["manufacturer"]),
            gross_sales=float(r["gross_sales"] or 0),
            net_revenue=float(r["net_revenue"] or 0),
            total_quantity=float(r["total_quantity"] or 0),
            unique_orders=int(r["unique_orders"] or 0),
        ) for r in rows]

    @strawberry.field
    def lead_time_summary(self) -> LeadTimeSummary:
        from contextlib import closing
        with closing(get_connection()) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS orders, AVG(lead_time_days) AS average_days, "
                "MIN(lead_time_days) AS minimum_days, MAX(lead_time_days) AS maximum_days "
                "FROM mart_lead_time WHERE lead_time_days IS NOT NULL"
            ).fetchone()
        return LeadTimeSummary(
            orders=int(row["orders"] or 0),
            average_days=float(row["average_days"] or 0),
            minimum_days=int(row["minimum_days"] or 0),
            maximum_days=int(row["maximum_days"] or 0),
        )


schema = strawberry.Schema(query=Query)
app = FastAPI(title="Solemne II - TPC-H Predictive Analytics", version="2.0.0")
app.include_router(GraphQLRouter(schema), prefix="/graphql")

_LOAD_LOCK = threading.Lock()
_LOAD_STATE: dict[str, Any] = {
    "running": False, "done": False, "error": None, "table": None,
    "loaded": 0, "expected": 0, "percent": 0.0, "result": None,
}


def _load_in_background() -> None:
    def report(table: str, loaded: int, expected: int) -> None:
        with _LOAD_LOCK:
            _LOAD_STATE.update({
                "table": table,
                "loaded": int(loaded),
                "expected": int(expected),
                "percent": round((loaded / expected * 100) if expected else 0.0, 1),
            })
    try:
        result = load_project_to_sqlite(progress=report)
        with _LOAD_LOCK:
            _LOAD_STATE.update({"running": False, "done": True, "error": None, "result": result, "percent": 100.0})
    except Exception as exc:
        with _LOAD_LOCK:
            _LOAD_STATE.update({"running": False, "done": True, "error": str(exc), "result": None})


@app.get("/health")
def health() -> dict[str, Any]:
    return {"service": "solemne2-api", **database_status(), "database": str(DB_PATH)}


@app.post("/api/load/start")
def start_load(background_tasks: BackgroundTasks) -> dict[str, Any]:
    with _LOAD_LOCK:
        if _LOAD_STATE["running"]:
            return {"started": False, "message": "La carga ya está en ejecución."}
        _LOAD_STATE.update({
            "running": True, "done": False, "error": None, "table": "Preparando",
            "loaded": 0, "expected": 0, "percent": 0.0, "result": None,
        })
    background_tasks.add_task(_load_in_background)
    return {"started": True, "message": "Carga iniciada."}


@app.get("/api/load/status")
def load_status() -> dict[str, Any]:
    with _LOAD_LOCK:
        return dict(_LOAD_STATE)


@app.post("/api/load")
def load_data() -> dict[str, Any]:
    """Ruta síncrona de compatibilidad; la dashboard usa /api/load/start."""
    try:
        return load_project_to_sqlite()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/package5/lead-time")
def package5_lead_time() -> dict[str, Any]:
    """Consulta el Data Mart de tiempo de ciclo de la Solemne I."""
    try:
        return get_package5_lead_time()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/filter-options")
def filter_options() -> dict[str, Any]:
    try:
        return get_filter_options()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analytics")
def analytics(payload: dict[str, Any]) -> dict[str, Any]:
    filters = payload.get("filters") or {}
    frequency = payload.get("frequency", "Mes")
    breakdown = payload.get("breakdown")
    include_details = bool(payload.get("include_details", False))
    details_limit = int(payload.get("details_limit", 500))
    try:
        return get_analytics(filters, frequency, breakdown, include_details, details_limit)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/train")
def train_model(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        filters = payload.get("filters") or {}
        series = get_monthly_series(filters)
        config = payload.get("configuration") or {}
        metrics = forecaster.train(series, config)
        return {"message": "Prophet entrenado y validado temporalmente", "metrics": metrics,
                "filters": filters, "periods_used": len(series)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/forecast")
def create_forecast(months: int = 12) -> dict[str, Any]:
    try:
        return forecaster.forecast(months)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8100, reload=False)
