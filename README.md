# TPC-H BI, microservicios y predicción temporal

Proyecto académico desarrollado en Programación de Aplicaciones durante la movilidad internacional en la Universidad Central de Chile (2026). Amplía un sistema de Business Intelligence basado en el benchmark sintético TPC-H e integra persistencia analítica, servicios REST/GraphQL, predicción temporal y un dashboard interactivo.

## Funcionalidades

- Pipeline y modelo dimensional Kimball reutilizando PySpark y Polars.
- Persistencia analítica en Parquet y SQLite.
- API REST con FastAPI y consultas GraphQL con Strawberry.
- Predicción de ingresos netos mensuales con Prophet.
- Validación cronológica con un periodo reservado de prueba.
- Dashboard con Streamlit y Plotly para pronóstico y análisis de Data Marts.

## Arquitectura

| Capa | Tecnologías |
|---|---|
| Procesamiento / ETL | Python, PySpark, Polars |
| Almacenamiento | Parquet, SQLite |
| Servicios | FastAPI, Strawberry GraphQL |
| Predicción | Prophet |
| Visualización | Streamlit, Plotly |

Consulta `docs/Arquitectura_Solemne_II.png` y `docs/DISENO_ANALITICO_DASHBOARD.md` para más detalle.

## Resultados documentados

En una ejecución académica sobre TPC-H se utilizó una tabla `FACT_SALES` de 6.001.215 filas y una serie agregada de 80 periodos mensuales. La validación cronológica reservó 12 meses de prueba. En esa ejecución, Prophet obtuvo MAE de 23,74 millones de unidades sintéticas TPC-H, RMSE de 28.842.487,66, MAPE de 0,87 % y WAPE de 0,86 %. El RMSE fue un 70,81 % menor que el de un baseline ingenuo que repite el último valor de entrenamiento.

**Importante:** TPC-H es un benchmark sintético. Estas métricas no representan ventas reales, euros ni precisión garantizada en datos empresariales. Son resultados observados en una ejecución académica y deben reproducirse antes de compararlos con otros entornos.

## Requisitos de datos

Este repositorio incluye código, documentación y capturas, pero no distribuye los CSV originales, los Parquet de entrada/salida ni la base SQLite. Para ejecutar la aplicación necesitas los ficheros indicados en [`DATOS_REQUERIDOS_NO_INCLUIDOS.md`](DATOS_REQUERIDOS_NO_INCLUIDOS.md), generados a partir del conjunto TPC-H y del pipeline base de la Solemne I.

No subas datos privados, bases SQLite ni ficheros Parquet de gran tamaño al repositorio.

## Instalación en Windows / PowerShell

Se recomienda Python 3.10+ y Java compatible con la versión de PySpark instalada. Desde la raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Prepara las carpetas y datos requeridos siguiendo `DATOS_REQUERIDOS_NO_INCLUIDOS.md`.

## Ejecución

Terminal 1 — API REST y GraphQL:

```powershell
python src/api_solemne2.py
```

- Salud: `http://127.0.0.1:8100/health`
- GraphQL / GraphiQL: `http://127.0.0.1:8100/graphql`

Terminal 2 — Dashboard:

```powershell
python -m streamlit run dashboard/app_solemne2.py
```

Dashboard: `http://localhost:8501`

La dashboard de la Solemne I se conserva en `dashboard/app.py` como referencia del proyecto base.

## Evidencias

Las capturas de la predicción, capacidad financiera regional, rendimiento de fabricantes y tiempos de ciclo están en `docs/evidencias/`. También se incluye el diagrama de arquitectura y el modelo dimensional Kimball.

## Limitaciones conocidas

- El conjunto TPC-H es sintético y los resultados no deben extrapolarse directamente a un entorno productivo.
- La prueba GraphQL documentada verifica `status` e introspección de esquema; el informe no afirma que todas las consultas analíticas se probaran manualmente desde GraphiQL.
- El RMSE mejoró frente a un baseline ingenuo, no frente a todos los modelos alternativos.
- La ejecución depende de disponer de los datos Parquet de la etapa previa.

## Contexto académico

Proyecto desarrollado en la asignatura Programación de Aplicaciones, Universidad Central de Chile, durante 2026. Si el código fue elaborado en equipo, revisa y acuerda la publicación con los demás integrantes antes de hacer público el repositorio.
