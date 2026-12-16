# Datos locales necesarios para una ejecución reproducible

El archivo ZIP de entrega contiene el código y la documentación, pero no incluye los CSV/Parquet ni la base SQLite generada en el ordenador del estudiante. No se han sustituido por datos inventados ni por muestras.

Para la ejecución de Solemne II se reutilizan:

- `data/parquet/` (incluye, entre otros, `nation` y `region`)
- `marts/fact_sales.parquet`
- `marts/dim_customer.parquet`
- `marts/dim_supplier.parquet`
- `marts/dim_part.parquet`
- `marts/dim_time.parquet`
- `marts/mart_lead_time.parquet`
- `marts/mart_region_financial.parquet`
- `marts/mart_manufacturer.parquet`

La base SQLite se crea como `data/solemne_ii.sqlite3` al cargar los Parquet mediante la aplicación. En la ejecución verificada, SQLite informa 6.001.215 filas en FACT_SALES y 80 periodos mensuales.

Si se prepara un ZIP desde el equipo local, incluir `data/parquet/` y `marts/` cuando las normas de entrega y el tamaño máximo lo permitan. No incluir `.venv/`, `__pycache__/` ni archivos `.pyc`.
