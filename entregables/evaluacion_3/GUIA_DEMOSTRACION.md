# Guía de la demostración obligatoria: ETL de la E2 en vivo → PostgreSQL → Qlik Sense

La pauta pide que las vistas BI estén **vacías al comenzar**. Luego se ejecuta el ETL de la E2 y se comprueba que los KPI
se actualizan en Qlik Sense.

Esta guía lo hace **sin borrar ni alterar la producción**, con un **entorno aislado**:
- **El mismo ETL:** mismo código, DAGs, DDL y vistas `bi`.
- **Una base nueva y vacía.**
- **Una copia de la app** conectada a esa base.

Ensayo completo del 2026-12-05 (`evidencia/fase5_demostracion.txt`): preparar 71 s, ETL 64 s, recarga y verificación 4 s.
Resultado **TODO OK**.

## 1. Cómo está armado

| | Producción (se deja encendida) | Demostración (aislada) |
|---|---|---|
| Proyecto Docker | `etl_farmacias_final` | `farmacias_demo` |
| PostgreSQL | `127.0.0.1:5433`, volumen `etl_farmacias_final_postgres-db-volume` (5 cortes) | `127.0.0.1:5434`, volumen `farmacias_demo_postgres-db-volume` (**vacío**) |
| Airflow | <http://127.0.0.1:8080> | <http://127.0.0.1:8081> (mismo usuario y contraseña del `.env`) |
| Conexión Qlik | `farmacias_bi` | `farmacias_bi_demo` (usuario `bi_lector`, solo lectura) |
| App Qlik | `Farmacias Chile DAR` | `Farmacias Chile DAR - DEMO` (misma definición) |
| Logs / evidencia de Airflow | `logs/`, `evidence/` | `entregables/evaluacion_3/demo/runtime/` |

**Archivos** (en `entregables/evaluacion_3/demo/`):

| Archivo | Qué hace |
|---|---|
| `docker-compose.demo.yaml` | Cambia **solo** los puertos y las carpetas de logs y evidencia. Se usa junto al `docker-compose.yaml` de la E2 |
| `demo.ps1` | Ejecuta cada paso: `preparar`, `estado`, `etl`, `recargar`, `capturas`, `limpiar` |
| `preparar_base_demo.py` | Aplica el DDL de la E2 (la misma función que usan los DAGs) y la capa `bi`. Se niega a correr contra el puerto 5433 |
| `crear_app_demo.py` | Copia la app, crea la conexión `farmacias_bi_demo` y recarga y verifica Qlik = SQL |

**Por qué así:**
- **Sin tocar producción:**
  - no se borran tablas ni datos de producción;
  - no se modifica el ETL ni se introducen datos ficticios.
- **Vacío de verdad:** las vistas parten vacías porque la base es nueva, no porque se haya ocultado nada.
- **ETL real:** al ejecutar el ETL se consultan las APIs reales (MINSAL Farmanet y DPA).
- **Datos del momento:** la demostración carga **una foto nueva del día**. Sus valores pueden diferir de los del último corte de
  producción, porque la fuente cambia durante el día (ver `HALLAZGOS.md` H3).

## 2. Preparación previa (antes de la clase, unos 5 minutos)

1. **Encender lo necesario:**
   - Docker Desktop con la producción encendida (`docker ps` muestra `etl_farmacias_final-*` *healthy*);
   - Qlik Sense Desktop con la sesión iniciada;
   - acceso a internet (el ETL consulta las APIs).
2. **Preparar la demo** desde la raíz del proyecto, en PowerShell:

   ```powershell
   powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 preparar
   ```

   El paso hace lo siguiente:
   - **Docker:** levanta el entorno aislado;
   - **Base:** aplica el DDL de la E2 y crea el esquema `bi` y el rol `bi_lector` (el registro muestra los `[OK]` de permisos);
   - **App:** crea o actualiza la conexión `farmacias_bi_demo` y deja la app `Farmacias Chile DAR - DEMO` **recargada desde la
     base vacía**;
   - **Al terminar:** muestra la tabla de conteos en 0.
3. **Abrir la app** en Qlik Sense Desktop:
   - abrir `Farmacias Chile DAR - DEMO` en la hoja Dashboard;
   - en otra pestaña del navegador, abrir el Airflow de la demo: <http://127.0.0.1:8081>.
4. **Revisar el estado inicial esperado** (§3). Si algo no calza, ver §8.

## 3. Estado inicial esperado (vistas vacías)

| Dónde | Qué se ve |
|---|---|
| `demo.ps1 estado` | `bi.v_corte`, `bi.v_kpi_valor`, `bi.v_region_corte`, `bi.v_comuna_corte`, `bi.v_establecimiento_corte` y `bi.v_ejecucion_etl` = **0 filas**. `bi.v_territorio` = 1 (solo el miembro «sin comuna» que crea el DDL) |
| Dashboard | El encabezado dice **«Sin datos cargados: recargue la app»**. Las 5 tarjetas muestran «-» y la nota «Sin datos cargados». Los gráficos dicen «El gráfico no se muestra porque solo contiene valores indefinidos» |
| Analysis / Reporting | Gráficos y tablas sin filas |
| Fichas de KPI | **Sí muestra las 5 fichas**: son la *definición* de los indicadores (catálogo `mart.indicador`, que crea el DDL), no datos. Los «Valores por corte» están vacíos |
| Airflow (8081) | Los DAGs `etl_comunas`, `etl_minsal` y `calcular_indicadores` en pausa, sin ejecuciones |

Capturas de este estado: `evidencia/demo/1_antes_vacio/`.

## 4. Demostración en vivo: orden y comandos

| # | Acción | Comando o lugar | Qué decir |
|---|---|---|---|
| 1 | Mostrar las vistas vacías | Qlik: app DEMO, hojas Dashboard → Reporting | «La app lee solo las vistas `bi` de PostgreSQL; la base está vacía» |
| 2 | Comprobarlo en SQL | `demo.ps1 estado` | Todas las vistas en 0 |
| 3 | **Ejecutar el ETL de la E2** | `demo.ps1 etl` (activa y lanza `etl_comunas` y `etl_minsal`; `calcular_indicadores` se dispara solo por Assets). En paralelo se muestra la UI de Airflow en 8081 | Extracción de las APIs → raw → staging → dw → mart → indicadores. Tarda ~1 minuto |
| 4 | Verificar la carga en PostgreSQL | La salida del paso 3 ya muestra los conteos y los 5 KPI; o `demo.ps1 estado` | Ahora hay 1 corte, 5 KPI, 345 comunas y ~1.700 establecimientos |
| 5 | **Recargar Qlik** | En Qlik: menú desplegable de la barra superior (dice «Hoja») → **Editor de carga de datos** → botón **Cargar datos** → volver a **Hoja** | La recarga es **manual** (Qlik Sense Desktop no programa recargas) |
| 6 | Comprobar que los KPI se actualizaron | Dashboard | Encabezado con el corte, la hora de la foto y la hora de la recarga; tarjetas con valor, estado y meta; barras por región |
| 7 | Recorrer las 3 vistas | Analysis (filtrar una región) → Reporting | Los filtros se mantienen entre hojas; Reporting exporta lo filtrado |
| 8 | **Trazabilidad de un KPI** (ej. IND01) | Ver §5 | De la tarjeta al SQL |
| 9 | Decisión asociada | Ficha del KPI (campo «Decisión») y `HALLAZGOS.md` | Ver §5 |
| 10 | Verificación automática (opcional) | `demo.ps1 recargar` | Recarga por la Engine API y compara tarjetas, barras y curva con SQL: **TODO OK** |

Todos los comandos se ejecutan desde la raíz del proyecto, en PowerShell, con
`powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 <paso>`.

Alternativa manual al paso 3, desde la UI de Airflow (8081):
1. Activar (*toggle*) los 3 DAGs.
2. *Trigger* sobre `etl_comunas` y `etl_minsal`.
3. Esperar a que `calcular_indicadores` termine en verde.

Al activar un DAG, Airflow agrega una ejecución `scheduled__…`. Es normal: las cargas son idempotentes.

## 5. Trazabilidad de un KPI (paso 8), ejemplo IND01

1. **Dashboard:** la tarjeta IND01 muestra el valor del corte (en el ensayo, `62,61 %`), «No cumple» y «Meta ≥ 90 %».
2. **Reporting → «Cálculo de los KPI nacionales»:** la fila IND01 muestra el numerador y el denominador. En el ensayo eran 216
   comunas con ≥ 1 establecimiento de 345 comunas DPA (216 / 345 = 62,61 %).
3. **Fichas de KPI → IND01:** fórmula, cálculo oficial (`mart.calcular_indicadores(fecha) → mart.indicador_valor`), tablas de
   origen y la **consulta SQL de verificación**.
4. **SQL**, con la base de la demo:

   ```powershell
   $env:FARMACIAS_DB_PORT = "5434"
   .\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\consultar_bi.py -c "SELECT codigo, numerador, denominador, valor, estado_meta, calculado_en_chile FROM bi.v_kpi_valor ORDER BY codigo"
   ```

   Muestra los mismos números que la tarjeta y la tabla de cálculo.
5. **Origen del dato:** Reporting → «Ejecuciones del ETL (Airflow)» muestra los `run_id` que acaban de correr en el paso 3, y
   «¿De cuándo son los datos?» la hora de la carga y la del cálculo.

**Decisión asociada** (paso 9):
- **IND01 no cumple:** derivar a revisión las comunas sin establecimiento publicado (Analysis → «¿Qué comunas no tienen
  establecimientos publicados…?»). La responsable es la jefatura de nivel central (P1).
- **IND03:** la región en rojo es la que se prioriza.
- **IND04 bajo la meta:** pedir verificación de la publicación de turnos (P2).

## 6. Verificaciones SQL útiles

```powershell
$env:FARMACIAS_DB_PORT = "5434"     # base de la demostración (sin esta línea se consulta producción, 5433)
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\consultar_bi.py -c "SELECT * FROM bi.v_actualizacion"
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\consultar_bi.py -c "SELECT dag_id, estado_final, inicio_chile, duracion_s FROM bi.v_ejecucion_etl ORDER BY inicio_chile"
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\probar_kpis_sql.py   # recalcula los 5 KPI con la consulta de su ficha (= oficial)
```

## 7. Resultado esperado

- Las vistas `bi` pasan de **0 filas** a un corte completo. En el ensayo:
  - 1 corte;
  - 5 KPI;
  - 16 regiones;
  - 345 comunas;
  - 1.717 establecimientos;
  - 8 registros de ejecución.
- Tras la recarga, la app muestra el corte del día en las 4 hojas.
- `demo.ps1 recargar` termina con **«Resultado: TODO OK»**. Compara:
  - las tarjetas con SQL (valor, formato y color);
  - el encabezado de cada hoja con el último corte;
  - las 16 barras regionales con `mart.establecimientos_region`;
  - la curva de concentración en la comuna 35 con IND02.
- Capturas del estado final: `evidencia/demo/2_despues_etl/`.

## 8. Problemas posibles y soluciones

| Síntoma | Causa probable | Solución |
|---|---|---|
| `port is already allocated` (5434 u 8081) | Quedó otra demo o un programa usa el puerto | `demo.ps1 limpiar` y repetir. Revisar con `netstat -ano \| findstr 5434` |
| `preparar` se queda en «Esperando a Airflow» | Primera vez: Docker inicializa Airflow (1–2 min) | Esperar. Si pasan 5 min: `docker compose -p farmacias_demo logs airflow-init` |
| La recarga de Qlik falla con un error de conexión | Falta la conexión `farmacias_bi_demo` o la base de la demo está apagada | Repetir `demo.ps1 preparar` (es idempotente) |
| `etl` termina con «Hay ejecuciones fallidas» | Sin internet o la API de MINSAL o DPA no responde | Ver el log en Airflow (8081) → tarea en rojo. Reintentar con *Clear* en la tarea. Si la API sigue caída: mostrar el ensayo (`evidencia/fase5_demostracion.txt`, capturas `evidencia/demo/`) y la app de producción con 5 cortes, explicando la causa (la E2 audita el fallo en `audit.etl_audit`) |
| Tras la recarga, Qlik sigue vacío | Se recargó antes de que terminara `calcular_indicadores` | `demo.ps1 estado`: si `bi.v_kpi_valor` = 5, recargar de nuevo |
| La app abierta muestra una versión vieja | La sesión de Qlik se abrió antes de una reconstrucción por script | Volver al centro de control y abrir la app de nuevo, **sin** pulsar Guardar |
| Equipo lento | Producción y demo corriendo a la vez (≈ 3 GB) | Se puede detener temporalmente la producción con `docker compose stop` (no borra nada) y luego `docker compose start` |

## 9. Recuperación y limpieza (después de la presentación)

```powershell
powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 limpiar
```

- **Qué se borra:** **solo** el proyecto `farmacias_demo` (contenedores, red y volumen
  `farmacias_demo_postgres-db-volume`).
- **Qué queda:**
  - al final, el comando lista los contenedores de producción, que deben seguir *healthy*;
  - la app `Farmacias Chile DAR - DEMO` queda con los datos de la demostración. El próximo `preparar` la vuelve a dejar vacía.
- **Si se detuvo la producción:** `docker compose start` desde la raíz.

**Nunca** usar `docker compose down -v` sin `-p farmacias_demo`: borraría el volumen de producción.
