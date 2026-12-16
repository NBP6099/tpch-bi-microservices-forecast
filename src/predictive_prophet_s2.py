"""Entrenamiento mensual con Prophet y validación temporal reproducible."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from sqlite_store_s2 import PROJECT_ROOT

MODEL_DIR = PROJECT_ROOT / "models"
MODEL_JSON = MODEL_DIR / "prophet_sales_model.json"
METRICS_JSON = MODEL_DIR / "prophet_metrics.json"
FORECAST_CSV = MODEL_DIR / "forecast_monthly.csv"


class MonthlySalesForecaster:
    def __init__(self) -> None:
        self.model = None
        self.series: pd.DataFrame | None = None
        self.metrics: dict[str, Any] | None = None
        self.configuration: dict[str, Any] | None = None

    @staticmethod
    def _new_model(config: dict[str, Any], history_months: int):
        try:
            from prophet import Prophet
        except ImportError as exc:
            raise RuntimeError("Prophet no está instalado. Ejecuta: python -m pip install prophet") from exc
        return Prophet(
            yearly_seasonality=history_months >= 24,
            weekly_seasonality=False,
            daily_seasonality=False,
            seasonality_mode=config["seasonality_mode"],
            interval_width=float(config["interval_width"]),
            changepoint_prior_scale=float(config["changepoint_prior_scale"]),
            seasonality_prior_scale=float(config["seasonality_prior_scale"]),
        )

    @staticmethod
    def _prepare_series(rows: list[dict[str, Any]] | pd.DataFrame) -> pd.DataFrame:
        df = rows.copy() if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
        if df.empty or "period" not in df or "net_revenue" not in df:
            raise ValueError("No hay serie mensual con periodo e ingresos netos para entrenar.")
        df["ds"] = pd.to_datetime(df["period"], errors="coerce")
        df["y"] = pd.to_numeric(df["net_revenue"], errors="coerce")
        df = df[["ds", "y"]].dropna().groupby("ds", as_index=False)["y"].sum().sort_values("ds")
        if df.empty:
            raise ValueError("La serie no contiene valores numéricos válidos.")
        # Prophet requiere una serie temporal continua. Meses sin líneas para los filtros
        # activos se consideran meses con cero actividad, no se eliminan silenciosamente.
        df = df.set_index("ds").asfreq("MS", fill_value=0).reset_index()
        df["y"] = df["y"].fillna(0).astype(float)
        if len(df) < 24:
            raise ValueError(
                f"Hay {len(df)} meses en el periodo filtrado. Se requieren al menos 24 meses "
                "para una evaluación temporal mínimamente razonable. Amplía las fechas o quita filtros."
            )
        return df

    def train(self, rows: list[dict[str, Any]] | pd.DataFrame, config: dict[str, Any] | None = None) -> dict[str, Any]:
        configuration = {
            "seasonality_mode": "additive",
            "interval_width": 0.90,
            "changepoint_prior_scale": 0.05,
            "seasonality_prior_scale": 10.0,
        }
        configuration.update(config or {})
        if configuration["seasonality_mode"] not in ("additive", "multiplicative"):
            raise ValueError("La estacionalidad debe ser aditiva o multiplicativa.")
        if not 0.5 <= float(configuration["interval_width"]) <= 0.99:
            raise ValueError("El intervalo de confianza debe estar entre 0.50 y 0.99.")
        if not 0.001 <= float(configuration["changepoint_prior_scale"]) <= 0.5:
            raise ValueError("La sensibilidad a cambios de tendencia debe estar entre 0.001 y 0.5.")
        if not 0.01 <= float(configuration["seasonality_prior_scale"]) <= 20:
            raise ValueError("La fuerza de estacionalidad debe estar entre 0.01 y 20.")

        df = self._prepare_series(rows)
        # Validación cronológica: los últimos meses se reservan como conjunto de prueba.
        holdout = min(12, max(3, len(df) // 5))
        train_df = df.iloc[:-holdout][["ds", "y"]]
        test_df = df.iloc[-holdout:][["ds", "y"]]

        evaluation_model = self._new_model(configuration, len(train_df))
        evaluation_model.fit(train_df)
        predicted_test = evaluation_model.predict(test_df[["ds"]])
        y_true = test_df["y"].to_numpy(dtype=float)
        y_pred = predicted_test["yhat"].to_numpy(dtype=float)
        errors = y_true - y_pred
        mae = float(np.mean(np.abs(errors)))
        rmse = float(np.sqrt(np.mean(errors ** 2)))
        wape = float(np.sum(np.abs(errors)) / max(np.sum(np.abs(y_true)), 1e-9) * 100)
        nonzero = np.abs(y_true) > 1e-9
        mape = float(np.mean(np.abs(errors[nonzero] / y_true[nonzero])) * 100) if nonzero.any() else None
        baseline_pred = np.repeat(float(train_df["y"].iloc[-1]), len(y_true))
        baseline_rmse = float(np.sqrt(np.mean((y_true - baseline_pred) ** 2)))
        baseline_improvement = None if baseline_rmse <= 1e-9 else float((baseline_rmse - rmse) / baseline_rmse * 100)

        final_model = self._new_model(configuration, len(df))
        final_model.fit(df[["ds", "y"]])
        self.model = final_model
        self.series = df
        self.configuration = configuration
        self.metrics = {
            "mae": mae,
            "rmse": rmse,
            "mape_percent": mape,
            "wape_percent": wape,
            "baseline_rmse": baseline_rmse,
            "improvement_vs_naive_percent": baseline_improvement,
            "holdout_months": int(holdout),
            "training_months": int(len(train_df)),
            "historical_months": int(len(df)),
            "first_month": df["ds"].min().strftime("%Y-%m-%d"),
            "last_month": df["ds"].max().strftime("%Y-%m-%d"),
            "target": "Ingresos netos mensuales (unidades monetarias TPC-H)",
            "validation": "Validación temporal: últimos meses reservados, sin mezclar futuro con entrenamiento",
            "configuration": configuration,
        }
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        try:
            from prophet.serialize import model_to_json
            MODEL_JSON.write_text(model_to_json(final_model), encoding="utf-8")
        except Exception as exc:
            (MODEL_DIR / "model_persistence_warning.txt").write_text(str(exc), encoding="utf-8")
        METRICS_JSON.write_text(json.dumps(self.metrics, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.metrics

    def forecast(self, months: int = 12) -> dict[str, Any]:
        if self.model is None or self.series is None:
            raise RuntimeError("Primero debes entrenar el modelo con los filtros seleccionados.")
        months = int(months)
        if not 1 <= months <= 36:
            raise ValueError("El horizonte debe estar entre 1 y 36 meses.")
        future = self.model.make_future_dataframe(periods=months, freq="MS", include_history=True)
        predicted = self.model.predict(future)
        last_actual = self.series["ds"].max()
        actual_map = dict(zip(self.series["ds"].dt.strftime("%Y-%m-%d"), self.series["y"].astype(float)))
        historical: list[dict[str, Any]] = []
        future_rows: list[dict[str, Any]] = []
        for row in predicted.to_dict(orient="records"):
            period = pd.Timestamp(row["ds"]).strftime("%Y-%m-%d")
            item = {
                "period": period,
                "predicted": float(row["yhat"]),
                "lower": float(row["yhat_lower"]),
                "upper": float(row["yhat_upper"]),
            }
            if pd.Timestamp(row["ds"]) <= last_actual:
                item["actual"] = actual_map.get(period)
                historical.append(item)
            else:
                future_rows.append(item)
        result = {
            "horizon_months": months,
            "last_historical_month": last_actual.strftime("%Y-%m-%d"),
            "historical": historical,
            "future": future_rows,
            "metrics": self.metrics,
            "configuration": self.configuration,
        }
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(future_rows).to_csv(FORECAST_CSV, index=False, encoding="utf-8-sig")
        return result


forecaster = MonthlySalesForecaster()
