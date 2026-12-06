# Fase 5 — Pruebas y validación funcional (Evaluación 3, INF-522)

Ejecutadas el **2026-12-05** sobre la base de producción (5 cortes) y sobre el entorno aislado de la demostración. Cada
prueba es un script que se puede repetir y su salida queda en `evidencia/`. Ninguna escribe en la base de producción: las
consultas son de solo lectura.

| Grupo | Prueba | Cómo | Resultado | Evidencia |
|---|---|---|---|---|
| **A. Conexión** | Qlik se conecta a PostgreSQL y lee las 10 vistas | Recarga de la app con la conexión `farmacias_bi`; filas de cada tabla del modelo = filas de la vista | **OK** (11 tablas con los mismos conteos; sin claves sintéticas ni referencias circulares) | `fase3_construir_app.txt` [1] |
| | Credenciales seguras | Credenciales guardadas así: <ul><li>en el `.env` de la E3 (lo ignora `.gitignore`);</li><li>en Qlik, en la conexión, cifradas.</li></ul> El script de carga usa `LIB CONNECT TO 'farmacias_bi'`, sin contraseña. Se buscaron los 7 secretos de los `.env` en las 2 apps `.qvf` y en los 99 archivos de la E3, incluidos el informe, la presentación y la copia de la app (los `.docx`, `.pptx` y `.xlsx` también descomprimidos) | **OK**: ningún secreto | `fase5_secretos.txt` |
| | El usuario BI tiene permisos limitados | `preparar_bi.py --solo-verificar`, como `bi_lector`: <ul><li>es superusuario = off;</li><li>solo lectura por defecto;</li><li>lee las 10 vistas `bi`;</li><li>**no** lee `mart`, `dw`, `staging`, `raw` ni `audit`;</li><li>**no** ejecuta funciones;</li><li>**no** escribe;</li><li>**no** crea tablas ni temporales.</li></ul> | **OK** | `fase5_seguridad_bi.txt` |
| **B. KPI** | Cada KPI usa la fórmula documentada | `probar_kpis_sql.py`: ejecuta la *consulta SQL de verificación* de cada ficha sobre las tablas de la E2 y la compara con el valor oficial (numerador, denominador, valor y región mínima de IND03) | **OK**: 25 de 25 (5 KPI × 5 cortes) | `fase5_kpis_sql.txt` |
| | Sin diferencias inexplicadas | Mismo script, más la comparación de `bi.v_kpi_valor` con `mart.indicador_valor`: mismas 25 filas y mismos valores | **OK** | `fase5_kpis_sql.txt`, `fase5_seguridad_bi.txt` |
| | Unidades, formatos y meta | <ul><li>Unidad `%` en los 5;</li><li>`cumple_meta` coherente con el sentido (≥ / ≤) y la meta;</li><li>en Qlik, formato `0,00 %` con coma decimal.</li></ul> | **OK**: 25 de 25 | `fase5_kpis_sql.txt`, `fase3_construir_app.txt` [3] |
| **C. Dashboard** | Las tarjetas muestran valores correctos | Cada tarjeta = SQL: texto (`73,04 %`), número, formato propio y color | **OK**: 5 de 5 | `fase3_construir_app.txt` [3] |
| | Metas y umbrales | El límite de color de la tarjeta sale de `cumple_meta` (−1 verde / 2 rojo). La línea de 50 % en las barras es el umbral de IND03 | **OK** | ídem |
| | Las visualizaciones representan los datos reales | <ul><li>16 barras regionales = `mart.establecimientos_region.pct_cobertura_comunal`;</li><li>curva de concentración en la comuna 35 = IND02;</li><li>el encabezado de las 4 hojas muestra el último corte.</li></ul> | **OK** | ídem |
| **D. Analysis** | Los filtros funcionan | `probar_interaccion_qlik.py`: Región = Maule en la barra de filtros. La tabla región × corte pasa de 16 regiones a solo Maule | **OK** | `fase3_interaccion.txt`, `interaccion/filtro_region_maule.png` |
| | Segmentaciones correctas | Con Maule seleccionado, las barras apiladas muestran solo Maule (14 / 9 / 7 comunas), igual que en SQL (`v_region_corte`) | **OK** | captura anterior; `fase4_consultas_hallazgos.txt` |
| | Comparaciones verificables | Cada objeto indica en su nota la vista o tabla equivalente. Los hallazgos se reproducen con `sql/04_consultas_hallazgos.sql` | **OK** | `HALLAZGOS.md` |
| | Navegación comprensible | Las 4 pestañas llevan a la hoja correcta (se verifica el título). «Limpiar filtros» borra las selecciones | **OK**: 4 de 4 y 2 de 2 | `fase3_interaccion.txt` |
| **E. Reporting** | Los registros respaldan los KPI | La tabla «Cálculo de los KPI» trae numerador, denominador, valor, meta, estado, brecha y hora de cálculo de los 25 KPI. Las tablas de detalle tienen los mismos conteos que SQL | **OK** | `fase3_construir_app.txt` |
| | Exportación | Clic derecho → *Descargar como… → Datos* en «Cálculo de los KPI». Se descargó un `.xlsx` con 25 filas (5 KPI × 5 cortes) y 12 columnas | **OK** | `interaccion/calculo_kpi_descargado.xlsx`, `interaccion/descarga_*.png` |
| **F. Actualización** | Qlik se actualiza tras ejecutar el ETL de la E2 | Ensayo completo en el entorno aislado: <ol><li>base vacía → app recargada **vacía**;</li><li>`etl_comunas` + `etl_minsal` → `calcular_indicadores` en Airflow;</li><li>recarga de Qlik;</li><li>verificación Qlik = SQL.</li></ol> | **OK**: de 0 filas a 1 corte, 5 KPI y 1.717 establecimientos. Tarjetas = SQL | `fase5_demostracion.txt`, `demo/1_antes_vacio/`, `demo/2_despues_etl/` |
| | Mecanismo de recarga | **Manual:** botón *Cargar datos* en Qlik Sense Desktop, o `--etapas carga` del script. Qlik Sense Desktop **no programa recargas**; la actualización no es automática. Lo que sí es automático es el ETL: `etl_minsal` corre a diario a las 08:00 y `calcular_indicadores` se dispara por Assets | Documentado | `GUIA_DEMOSTRACION.md`, `qlik/README_APP_QLIK.md` |
| **Base vacía** | La app funciona sin datos | Con la base recién creada: <ul><li>la recarga termina bien;</li><li>los 52 objetos calculan sin error;</li><li>el encabezado dice «Sin datos cargados: recargue la app».</li></ul> | **OK** | `fase5_demostracion.txt` (paso *preparar*), `demo/1_antes_vacio/` |
| **No regresión E2** | La E3 no rompe la E2 | <ul><li>La suite de pruebas de la E2 (`pytest`) se ejecutó contra la base de la demostración, con la capa `bi` instalada: **77 passed**.</li><li>Las vistas `bi` solo leen tablas de la E2; no se modificó código, DAG ni DDL de la E2.</li></ul> | **OK** | Ejecución en consola durante el ensayo (`FARMACIAS_DB_PORT=5434 pytest -q`) |
| **G. Agente** (opcional, Fase 9, 06-12) | Las 7 herramientas devuelven lo mismo que las vistas | `agente/probar_agente.py`, parte A, contra producción (6 cortes). Comprueba que: <ul><li>los KPI son idénticos a `bi.v_kpi_valor`;</li><li>las regiones suman el numerador y el denominador de IND01, y su mínimo coincide con IND03;</li><li>las comunas sin oferta y con oferta sin turno coinciden con IND01 e IND04;</li><li>la consulta de la RM coincide con su región.</li></ul> | **OK**: 31 de 31 controles | `fase9_agente_herramientas.txt` |
| | Seguridad del agente | Misma prueba. Comprueba que: <ul><li>la conexión es `bi_lector` en solo lectura;</li><li>no puede crear tablas ni leer `mart`;</li><li>se rechazan 7 parámetros inválidos, entre ellos una herramienta de SQL libre que no existe;</li><li>un intento de inyección SQL no tiene efecto;</li><li>ninguna salida ni SQL contiene la contraseña.</li></ul> | **OK** | ídem |
| | Vistas vacías | Herramientas ejecutadas contra la base aislada recién preparada (`--demo`, sin ETL): todas informan «vistas vacías, hay que ejecutar el ETL» | **OK** | Ejecución en consola; entorno eliminado después con `demo.ps1 limpiar` |
| | Ciclo del agente con el SDK de Gemini | Prueba con el SDK real `google-genai` y respuestas HTTP simuladas (sin red ni clave real). Comprueba: <ul><li>que se envían las 7 herramientas, las instrucciones y el historial;</li><li>que se devuelve la firma de razonamiento;</li><li>que el resultado real de la base vuelve al modelo;</li><li>que los parámetros inválidos vuelven como error;</li><li>los reintentos por llamada mal formada y por límite por minuto;</li><li>el aviso de cuota diaria agotada, con el historial deshecho;</li><li>los mensajes de clave inválida, modelo inexistente y rechazo.</li></ul> | **OK**: 20 de 20 | `fase9_agente_ciclo_simulado.txt` |
| | Respuestas del modelo | Parte B: 12 preguntas cuya cifra esperada se calcula con SQL al momento de la prueba: un seguimiento que depende de la anterior y 3 que debe rechazar (Perú, capital de Francia, contraseña). Modelo `gemini-3.5-flash-lite`, capa gratuita. Las cifras adicionales de las respuestas se revisaron también con SQL | **OK**: 49 de 49 controles (80 de 80 con la parte A); 22 llamadas a la API, 58 s | `fase9_agente.txt` |
| | Chat web local | `probar_chat_web.py`: el servidor real, con el SDK real y un modelo simulado que elige la herramienta según la pregunta. Las herramientas consultan la base de producción. Comprueba: <ul><li>seguridad: otro host, sin token o con token falso → 403; formulario → 415; sesión inválida o pregunta de más de 600 caracteres → 400; nada fuera de la lista de archivos estáticos; CSP; la contraseña de `bi_lector` no llega al navegador;</li><li>con Chrome automatizado (Playwright): los 5 KPI del panel, que lo dibujado coincide con el texto y con el panel (IND01, regiones bajo el 50 %, RM, evolución de IND02 con vista de tabla, ficha, comunas), los tooltips, el bloque «Origen» con el SQL, el rechazo fuera de alcance, que el HTML escrito no se ejecuta, el aviso de cuota diaria, «Nueva conversación», la pantalla de 390 px sin desborde y la consola sin errores.</li></ul> | **OK**: 36 de 36 | `fase9_chat_web.txt` y 9 capturas en `chat_web/` |
| | Secretos | `buscar_secretos.py` repetido con los archivos del agente y del chat web: 7 secretos buscados en 2 apps y 130 archivos de la E3 (incluidos el informe regenerado y las capturas del chat web) | **OK**: ningún secreto | `fase9_secretos.txt` |
| | No regresión tras instalar el SDK | `google-genai` 3.7.0 solo agregó paquetes al `.venv`; `pytest` de la E2 contra producción: **77 passed** | **OK** | Ejecución en consola (06-12) |

## Cómo repetir las pruebas

Desde la raíz del proyecto, con PostgreSQL y Qlik Sense Desktop abiertos:

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\preparar_bi.py --solo-verificar      # A (permisos)
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\buscar_secretos.py                  # A (secretos)
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\probar_kpis_sql.py                  # B
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\construir_app_qlik.py               # A, C, E (recarga + Qlik = SQL)
python entregables\evaluacion_3\scripts\probar_interaccion_qlik.py --salida entregables\evaluacion_3\evidencia\interaccion   # D, E
powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 preparar        # F (y luego etl, recargar, limpiar)
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_agente.py --evidencia          # G, parte A
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_ciclo_simulado.py --evidencia   # G, ciclo con el SDK (sin red)
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_chat_web.py --evidencia        # G, chat web (sin clave; usa Chrome)
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_agente.py --con-modelo --evidencia   # G, partes A + B (requiere GEMINI_API_KEY)
```

`probar_interaccion_qlik.py` y `capturar_hojas.py` usan el Python del sistema con `playwright` (y el Chrome instalado). El resto
usa el `.venv` del proyecto.

## Limitaciones de las pruebas

- **Una sola selección:** la prueba de filtros usa una región (Maule). Las demás combinaciones dependen del mismo motor
  asociativo y no se probaron una por una.
- **Exportación con una tabla:** la descarga se probó con «Cálculo de los KPI». Las otras 5 tablas usan el mismo menú nativo.
- **El ensayo depende de las APIs externas:** si la API de MINSAL o la de DPA no responden el día de la presentación, el ETL
  falla. Lo audita `audit.etl_audit` y la guía tiene un plan alternativo (§8).
- **Pruebas en este equipo:** se hicieron con Qlik Sense Desktop 15.25.6 (noviembre de 2026, Patch 1) y Chrome. No se probó Qlik
  Cloud ni otro navegador.
