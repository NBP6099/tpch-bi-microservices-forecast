# Diseño analítico de la dashboard — Solemne II

## 1. Pregunta de negocio

¿Cómo evoluciona el ingreso neto generado por las líneas de pedido de TPC-H y cómo cambia su comportamiento al segmentar por periodo, región de cliente, fabricante, tipo de producto y condiciones logísticas?

## 2. Unidad de análisis y medidas

- **Grano:** una fila de `FACT_SALES` representa una línea de un pedido (`l_orderkey`, `l_linenumber`).
- **Ingreso bruto de línea:** `l_extendedprice`.
- **Ingreso neto de línea:** `net_revenue = l_extendedprice × (1 − l_discount)`.
- **Volumen:** `l_quantity`.
- **Descuento e impuesto:** `l_discount` y `l_tax`, convertidos a porcentaje en la interfaz.
- **Duración logística:** `lead_time_days`, derivada de la diferencia entre fecha de recepción y fecha de pedido.
- **Pedidos:** conteo distinto de `l_orderkey`, para no confundir líneas de pedido con pedidos.

## 3. Dimensiones utilizadas en los filtros

| Dimensión de análisis | Fuente | Uso |
|---|---|---|
| Tiempo | `o_orderdate`, `l_shipdate`, `l_commitdate`, `l_receiptdate` | Comparar ciclo comercial y ciclo logístico |
| Geografía | `dim_customer` → `dim_nation` → `dim_region` | Comparar actividad según región/nación del cliente |
| Cliente | `dim_customer.c_mktsegment` | Segmentar el mercado atendido |
| Producto | `dim_part.p_mfgr`, `p_brand`, `p_type`, `p_container`, `p_size` | Comparar composición del portafolio |
| Operación | estado/prioridad de pedido, devolución, estado de línea, transporte e instrucción | Explorar el comportamiento operativo |
| Medidas | cantidad, descuento, impuesto, ingreso neto y duración | Acotar el conjunto y estudiar sensibilidad |

Las opciones de los filtros se leen de SQLite; no se enumeran categorías manualmente ni se generan datos de demostración en la dashboard.

## 4. Granularidad temporal

La exploración admite día, semana, mes, trimestre y año. La predicción se mantiene mensual porque es una escala apropiada para observar tendencias y estacionalidad anual en este histórico. El selector de fecha permite analizar la fecha de pedido, envío, compromiso o recepción. Para pronosticar ingresos de ventas, la fecha de pedido es la interpretación principal; las otras fechas permiten un análisis operativo alternativo.

## 5. Modelo predictivo

Se utiliza Prophet sobre la suma mensual de `net_revenue` después de aplicar los filtros seleccionados. Los meses que no tienen actividad dentro del subconjunto filtrado se incorporan con valor cero para mantener la continuidad temporal.

La evaluación es cronológica: los últimos meses se reservan como conjunto de prueba y el entrenamiento se realiza con los meses anteriores. Se presentan:

- MAE: error absoluto medio, en unidades monetarias TPC-H.
- RMSE: penaliza más los errores grandes, en las mismas unidades.
- MAPE: error porcentual medio, solo sobre observaciones distintas de cero.
- WAPE: error absoluto total relativo a la suma de valores observados.
- RMSE frente a baseline ingenuo: comparación con una referencia constante basada en el último valor del entrenamiento.

Después de evaluar, el modelo final se ajusta con todo el histórico disponible para generar el horizonte futuro. Se parametrizan modo estacional, anchura del intervalo, flexibilidad de puntos de cambio y fuerza de estacionalidad.

## 6. Lectura espacial/estructural

TPC-H no contiene coordenadas de tiendas ni sucursales físicas. Por ello, la representación espacial se hace a partir de las cinco regiones y las naciones del benchmark, usando la relación cliente–nación–región. Se complementa con desgloses estructurales por fabricante, marca, tipo de producto y medio de transporte. No se presenta un mapa con coordenadas inventadas.

## 7. Decisiones de interfaz

- Los filtros se agrupan por tiempo, geografía/clientes, producto/fabricante, operación y medidas.
- La acción **Aplicar filtros** hace explícito cuándo cambia el universo analizado.
- Las vistas de resumen, evolución, pronóstico, regiones, productos, operaciones y detalle responden a preguntas distintas.
- La consulta de detalle se limita a 2.000 filas por usabilidad; los indicadores y agregados se calculan con todo el conjunto que cumple los filtros.
- La importación a SQLite informa de la tabla y lote que se está procesando.

## 8. Alcance y limitaciones

TPC-H es un conjunto sintético de benchmark. Sus ingresos no son ventas reales y los pronósticos demuestran el proceso técnico, no predicciones comerciales aplicables a una empresa. Los intervalos de Prophet expresan incertidumbre estadística del modelo, no garantías de resultado.
