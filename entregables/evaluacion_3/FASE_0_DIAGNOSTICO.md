# Fase 0 — Diagnóstico técnico del proyecto (Evaluación 3, INF-522)

**Fecha:** 2026-12-05 (sábado). **Entrega E3:** martes 8 de diciembre, 23:59. **Presentación:** 10 y 11 de diciembre.
**Base inspeccionada:** rama `main`, commit `c776f30`, más los archivos sin versionar (`entregables/`, `evidence/2026-11-03/`, `evidence/2026-11-11/`).
**Alcance:** solo inspección. No se instaló nada ni se modificó código, configuración, datos ni infraestructura.
Los únicos archivos creados son este diagnóstico y `MATRIZ_CUMPLIMIENTO_E3.md`.

---

## 0. Cómo se hizo la inspección

| Qué se revisó | Detalle |
|---|---|
| Pauta E3 | `PAUTA_E3_INF-522_Dashboard_DAR.pdf` completa (4 páginas, con la rúbrica). Es la fuente principal de requisitos |
| Infraestructura | `docker-compose.yaml`, `.env.example` (de `.env` se leyeron **solo los nombres** de las variables, no los valores), `docker/postgres/init/01_crear_bd_farmacias.sh`, `config/variables.json` |
| Base de datos | `sql/01` a `sql/08` (DDL por capas, función de indicadores, vistas y consultas de control) |
| Orquestación | `dags/` (4 DAGs) y `src/orquestacion/airflow_utils.py` |
| ETL | `src/pipelines`, `src/loaders`, `src/transformers`, `src/database`, `src/config` y la lista de `src/extractors` |
| Calidad | `tests/` (6 archivos), `pytest.ini`, `scripts/` (11 scripts) |
| Documentación | `README.md`, `docs/INSTALACION.md`, `BITACORA.md`, `evidence/README.md` |
| Evidencia real | `evidence/2026-11-01`, `-02`, `-03`, `-11` (CSV exportados desde PostgreSQL), `consultas_control_20261103_231804.txt` y los `run_id` de `logs/` de Airflow |
| Entregables E2 | Informe PDF (índice y capítulos 5 y 6), `MATRIZ_CUMPLIMIENTO_INFORME.md`, guía y estructura de la presentación |
| Equipo local | Programas instalados, drivers ODBC, CPU, RAM y disco |
| Qlik Sense | Documentación oficial de help.qlik.com (versión de noviembre de 2026) y páginas oficiales de qlik.com (fuentes en la §8) |

> **Limitación de esta inspección: no se consultó la base de datos en vivo.** Docker Desktop estaba detenido y no lo
> encendí a propósito. Los contenedores tienen `restart: unless-stopped`: al iniciar Docker, el scheduler de Airflow
> crearía la última ejecución programada de `etl_minsal`, que consultaría las APIs y cargaría la fecha de hoy.
> Eso modificaría la base. El estado de la base se reconstruyó con el DDL, la evidencia exportada, la auditoría y los
> logs. **La primera tarea de la Fase 2 es verificar en vivo, con consultas de solo lectura** (ver §17).

---

## 1. Resumen del proyecto existente

La E2 implementó un ETL que responde a esta **pregunta de gestión**: *¿cómo se distribuyen entre las comunas de Chile
los establecimientos farmacéuticos publicados en Farmanet (MINSAL), qué comunas no tienen ninguno y cuántas tienen una
farmacia de turno publicada cada día?*

- **Dos fuentes por API, sin descargas manuales:** MINSAL Farmanet (locales y turnos) y la División Político-Administrativa
  (DPA), con los códigos CUT definidos por SUBDERE y publicados por el servicio ArcGIS del MOP (con Subpesca como respaldo).
- **Python 3.12 en los contenedores** (3.13 en el `.venv` local), **Apache Airflow 3.3.2** y **PostgreSQL 16** en Docker Compose.
- **Capas** `raw → staging → dw → mart`, más `audit`. Modelo estrella con un hecho diario y tres dimensiones.
- **Cinco indicadores calculados en SQL** (IND01–IND05) por la función `mart.calcular_indicadores(fecha)`, con
  numerador, denominador, meta y cumplimiento guardados por fecha.
- **Cuatro DAGs:** `etl_minsal` (diario a las 08:00), `etl_comunas` (mensual), `calcular_indicadores` (se dispara solo
  por Assets) y `verificar_entorno` (manual).
- **77 pruebas** (pytest), auditoría por tarea e intento, demostración de falla ensayada y evidencia exportada por fecha.

**Estado de los datos (según evidencia y logs):** hay **4 fechas observadas**, no consecutivas: 2026-11-01 (domingo),
11-02 (lunes), 11-03 (martes) y 11-11 (miércoles). No hay cargas posteriores al 11-11 (ver §6.4).

---

## 2. Arquitectura actual

```text
                         Docker Compose — proyecto "etl_farmacias_final"
 ┌───────────────┐    ┌────────────────────────────────────────────────────────────────────┐
 │ APIs públicas │    │ airflow-apiserver (UI 127.0.0.1:8080)   airflow-dag-processor      │
 │ MINSAL (2)    │───►│ airflow-scheduler (LocalExecutor) ── ejecuta src/ (ETL Python)     │
 │ DPA MOP       │    │ airflow-init (una vez)                  airflow-cli (perfil debug) │
 │ DPA Subpesca  │    │                          │                                         │
 └───────────────┘    │                          ▼                                         │
                      │ postgres:16 (127.0.0.1:5433 → 5432)                                │
                      │   base "airflow"   → metadatos de Airflow (superusuario)           │
                      │   base "farmacias" → raw · staging · dw · mart · audit (etl_farmacias) │
                      └────────────────────────────────────────────────────────────────────┘
```

### 2.1 Servicios, puertos, redes y volúmenes

| Servicio | Imagen | Puerto publicado | Función |
|---|---|---|---|
| `postgres` | `postgres:16` | `127.0.0.1:${FARMACIAS_DB_PORT:-5433}` → 5432 | Dos bases: `airflow` (metadatos) y `farmacias` (proyecto) |
| `airflow-apiserver` | `apache/airflow:3.3.2-python3.12` | `127.0.0.1:8080` | UI y API de Airflow |
| `airflow-scheduler` | ídem | — | Planifica y ejecuta las tareas (LocalExecutor) |
| `airflow-dag-processor` | ídem | — | Lee los DAGs cada 30 s |
| `airflow-init` | ídem | — | Migra la base de Airflow, crea el usuario admin e importa las 6 Variables |
| `airflow-cli` | ídem | — | Solo con el perfil `debug` |

- **Puertos publicados solo en `127.0.0.1`.** Desde Windows, la base se alcanza en `127.0.0.1:5433`.
- **Red:** no se declaran redes, así que Compose usa la red por defecto del proyecto. Los contenedores ven la base
  como `postgres:5432`.
- **Volúmenes:** uno con nombre, `postgres-db-volume` (datos de PostgreSQL), y montajes del host: `dags/`, `logs/`,
  `config/`, `src/`, `sql/` y `evidence/`. El DAG de indicadores escribe en `evidence/` del host.
- **Reinicio automático:** postgres, apiserver, scheduler y dag-processor tienen `restart: unless-stopped`.

### 2.2 Variables de entorno (`.env`, no versionado; plantilla en `.env.example`)

| Grupo | Variables |
|---|---|
| Docker / Airflow | `AIRFLOW_UID`, `FERNET_KEY`, `AIRFLOW_JWT_SECRET`, `AIRFLOW_ADMIN_USER`, `AIRFLOW_ADMIN_PASSWORD` |
| Superusuario de PostgreSQL | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` |
| Base del proyecto (rol sin superusuario) | `FARMACIAS_DB_NAME`, `FARMACIAS_DB_USER`, `FARMACIAS_DB_PASSWORD` |
| Connection de Airflow | `AIRFLOW_CONN_FARMACIAS_PG` (URI hacia `postgres:5432/farmacias`) |
| Acceso desde el host | `FARMACIAS_DB_HOST` (127.0.0.1), `FARMACIAS_DB_PORT` (5433) |

`scripts/generar_env.py` crea `.env` con secretos aleatorios. `scripts/empaquetar.ps1` arma el zip con `git archive` y
comprueba que ningún secreto de `.env` quede dentro.

### 2.3 Configuración de PostgreSQL

- `postgres:16`, zona horaria `America/Santiago`, healthcheck con `pg_isready`.
- El script de inicio (`docker/postgres/init/01_crear_bd_farmacias.sh`) corre **solo con un volumen vacío**. Crea el rol
  `etl_farmacias` (LOGIN, sin superusuario) y la base `farmacias` con ese rol como dueño, y ejecuta
  `REVOKE ALL ON DATABASE farmacias FROM PUBLIC`. **Consecuencia para la E3:** un rol nuevo no puede ni conectarse a la base
  si no recibe `GRANT CONNECT` explícito.
- El DDL lo aplica el propio ETL (`aplicar_ddl`, tarea `asegurar_esquema`). Es idempotente, usa un bloqueo consultivo y
  guarda una huella SHA-256 de los archivos en `audit.ddl_version`. Solo vuelve a ejecutarse si cambia algún archivo de
  `DDL_FILES` (`sql/01` a `sql/07`).
- La configuración de autenticación (`pg_hba.conf`) es la de la imagen oficial. No se modificó en la E2.

### 2.4 Configuración de Airflow

- Airflow 3.3.2, `LocalExecutor`, `FabAuthManager`, sin ejemplos, DAGs en pausa al crearse, zona `America/Santiago`.
- Connection `farmacias_pg` (variable de entorno) y 6 Variables con las URLs de las APIs, el tamaño de página y el timeout.
- `src/orquestacion/airflow_utils.py` es el único módulo que importa Airflow. El ETL (`src/pipelines`) también corre sin
  Airflow (`scripts/ejecutar_local.py`).

---

## 3. Fuentes de datos

| Fuente | Endpoint | Qué entrega | Volumen observado | DAG |
|---|---|---|---|---|
| MINSAL Farmanet — locales | `midas.minsal.cl/farmacia_v2/WS/getLocales.php` | JSON con local, nombre, dirección, teléfono, comuna, `fk_region` y `fk_comuna` (códigos **internos** de MINSAL), lat/lng y fecha. Solo el estado del momento, **sin historial** | 656 (domingo) a ~1.925–1.928 (días hábiles) | `etl_minsal` |
| MINSAL Farmanet — turnos | `.../getLocalesTurnos.php` | Mismos campos para farmacias de turno. Incluye turnos con fecha antigua (p. ej. 2026-07-01) | 148 a 333; cambia durante el día | `etl_minsal` |
| DPA (CUT SUBDERE) — servicio MOP | `rest-sit.mop.gob.cl/.../INTEROP/SERVICIO_DPA/MapServer/1` | Comuna, provincia y región con sus códigos CUT. ArcGIS REST, paginado por OBJECTID en lotes de 100 | 345 comunas, 56 provincias, 16 regiones (4 páginas) | `etl_comunas` |
| DPA 2020 — respaldo Subpesca | `geoportal.subpesca.cl/.../COMUNA/FeatureServer/0` | Igual que la anterior; se usa solo si el MOP falla | 345 comunas | `etl_comunas` |

**Cruce entre fuentes:** el nombre de la comuna normalizado (sin tildes y en mayúsculas) más 10 alias verificados a mano.
La región se controla con un mapa `fk_region → CUT_REG` inferido de los propios datos. No se usan coincidencias
aproximadas: un nombre nuevo queda `sin_correspondencia` hasta verificarlo.

---

## 4. Esquemas y tablas disponibles

**Existencia:** los 5 esquemas (`raw`, `staging`, `dw`, `mart` y `audit`) están en el DDL. `verificar_entorno` los listó
el 2026-11-01 (bitácora, paso 15), y la evidencia del 2026-11-11 se exportó con consultas a `raw`, `staging`, `dw`,
`mart` y `audit`. Falta confirmarlo en vivo (§17).

### 4.1 Objetos por esquema

| Esquema | Objeto | Tipo | Grano / clave | Columnas relevantes para BI |
|---|---|---|---|---|
| `raw` | `api_respuesta` | tabla | 1 fila por página HTTP; PK `respuesta_id`; único `(fuente, fecha_observacion, extraccion_sha256, pagina)` | `fuente`, `extraido_en` (timestamptz), `fecha_observacion`, `http_status`, `n_registros`, `dag_id`, `run_id`, `contenido` (JSONB) |
| `staging` | `dpa_comuna` | tabla | PK `cut_com` | `cut_prov`, `cut_reg`, `comuna`, `provincia`, `region`, `vigente`, `fecha_observacion` |
| `staging` | `minsal_establecimiento` | tabla | PK `(fecha_observacion, local_id)` | `nombre`, `tipo_establecimiento` (inferido), `direccion`, `telefono`, `localidad`, `comuna_origen`, `latitud`, `longitud`, `estado_coordenada`, `fecha_fuente`, `en_listado_general`, `en_turno`, `turno_vigente`, `cut_com`, `estado_correspondencia`, `extraccion_ids` (trazabilidad hacia raw) |
| `staging` | `rechazo` | tabla | PK `rechazo_id` | `fuente`, `fecha_observacion`, `motivo`, `registro` (JSONB). 0 rechazos en las fechas observadas |
| `dw` | `dim_fecha` | tabla | PK `fecha_id` (AAAAMMDD) | `fecha`, `anio`, `trimestre`, `mes`, `nombre_mes`, `dia_semana_iso`, `nombre_dia`, `es_fin_de_semana` (2026-01-01 a 2030-12-31) |
| `dw` | `dim_territorio` | tabla | PK `territorio_sk`; único `cut_com` | `comuna`, `provincia`, `region` y sus CUT, `vigente`. Miembro 0 = "Sin correspondencia" |
| `dw` | `dim_establecimiento` | tabla | PK `establecimiento_sk`; único `local_id` (SCD 1) | `nombre`, `tipo_establecimiento`, `direccion`, `telefono`, `localidad`, `latitud`, `longitud`, `primera_observacion`, `ultima_observacion` |
| `dw` | `fact_establecimiento_diario` | tabla de hechos | PK `(fecha_id, establecimiento_sk)`; FK a las 3 dimensiones | `en_listado_general`, `en_turno`, `turno_vigente`, `coordenada_valida`, `estado_correspondencia`. Medida implícita: conteo |
| `mart` | `establecimientos_comuna` | tabla | PK `(fecha_id, territorio_sk)`. **Incluye las 345 comunas, también las que tienen 0** | `cut_com`, `comuna`, `cut_reg`, `region`, `n_establecimientos`, `n_listado_general`, `n_turno`, `n_turno_vigente`, `ranking_nacional` |
| `mart` | `establecimientos_region` | tabla | PK `(fecha_id, cut_reg)` | `n_establecimientos`, `pct_del_total_nacional`, `comunas_total`, `comunas_con_establecimiento`, `pct_cobertura_comunal`, `comunas_con_turno`, `comunas_con_turno_vigente` |
| `mart` | `indicador` | tabla (ficha) | PK `codigo` | `nombre`, `objetivo`, `formula`, `fuentes`, `periodicidad`, `unidad`, `meta_valor`, `sentido_meta`, `meta_fundamento` |
| `mart` | `indicador_valor` | tabla | PK `(fecha_id, codigo)`; FK a `indicador` y `dim_fecha` | `numerador`, `denominador`, `valor`, `cumple_meta`, `calculado_en` |
| `mart` | `v_indicadores` | vista | fecha × indicador | `fecha`, `codigo`, `nombre`, `numerador`, `denominador`, `valor`, `unidad`, `meta` (texto), `cumple_meta`, `calculado_en` |
| `mart` | `v_estado_indicadores` | vista | 1 fila | última fecha con hechos, con indicadores y del catálogo DPA |
| `mart` | `calcular_indicadores(date)` | función PL/pgSQL | — | Reemplaza la fecha en las 3 tablas de mart y devuelve los 5 KPIs |
| `audit` | `etl_audit` | tabla | 1 fila por (DAG, run, tarea, intento) | `estado`, `inicio`, `fin`, `duracion_s` (generada), `filas_leidas`, `filas_cargadas`, `filas_rechazadas`, `pct_nulos`, `detalle_calidad`, `mensaje` |
| `audit` | `ddl_version` | tabla (la crea el código) | PK `huella` | Versión del DDL aplicada |

### 4.2 Relaciones

```text
dw.dim_fecha (fecha_id) ─┐
dw.dim_territorio (territorio_sk) ─┼─► dw.fact_establecimiento_diario ◄── dw.dim_establecimiento (establecimiento_sk)
                                   │
mart.establecimientos_comuna ──► dim_fecha, dim_territorio (FK)      mart.indicador_valor ──► dim_fecha, mart.indicador (FK)
mart.establecimientos_region ──► dim_fecha (FK)
staging.minsal_establecimiento.extraccion_ids ──(trazabilidad, sin FK)──► raw.api_respuesta.extraccion_id
```

### 4.3 Fechas y volúmenes disponibles (evidencia exportada)

| Fecha | Día | Hora de la extracción (Chile) | Establecimientos | Turnos vigentes | Comunas con oferta | Comunas en 0 |
|---|---|---|---|---|---|---|
| 2026-11-01 | domingo | 23:32 | 814 | 107 | 175 | 170 |
| 2026-11-02 | lunes | 00:05 (locales) / 12:30 (turnos) | 2.217 | 264 | 277 | 68 |
| 2026-11-03 | martes | 21:08 | 2.113 | 156 | 247 | 98 |
| 2026-11-11 | miércoles | 22:17 (turnos de nuevo a las 22:37) | 2.085 | 135 | 239 | 106 |

Calidad del 2026-11-11: coordenadas 1.948 válidas, 10 corregidas, 120 vacías, 6 fuera de rango y 1 con formato inválido.
Correspondencia: 2.067 exactas y 18 por alias. Tipos: 1.915 farmacias, 117 botiquines, 33 vacunatorios y 20 almacenes farmacéuticos.

---

## 5. KPIs existentes

Definidos en `mart.indicador` (`sql/05_mart.sql`) y calculados en `mart.calcular_indicadores` (`sql/06_indicadores.sql`).
Las metas son **umbrales analíticos propuestos por el equipo** antes de cargar datos, con su fundamento guardado en
`meta_fundamento`. No existe una norma oficial que las fije.

| Código | Indicador | Fórmula (resumen) | Meta | 01-11 (dom) | 02-11 (lun) | 03-11 (mar) | 11-11 (mié) |
|---|---|---|---|---|---|---|---|
| IND01 | Cobertura comunal | comunas con ≥ 1 establecimiento / 345 comunas vigentes × 100 | ≥ 90 % | 50,72 % (175/345) | 80,29 % (277/345) | 71,59 % (247/345) | 69,28 % (239/345) |
| IND02 | Concentración en el 10 % de comunas con más establecimientos | establecimientos en las ⌈10 %⌉ comunas con más / establecimientos con comuna × 100 | ≤ 50 % | 68,80 % | 66,58 % | 69,24 % | 69,93 % |
| IND03 | Cobertura comunal mínima entre regiones | mínimo por región de (comunas con ≥ 1 / comunas de la región) × 100 | ≥ 50 % | 9,52 % (Ñuble 2/21) | 20,00 % (Magallanes 2/10) | 20,00 % (Aysén 2/10) | 9,52 % (Ñuble 2/21) |
| IND04 | Cobertura diaria de turnos | comunas con ≥ 1 turno vigente / comunas con ≥ 1 establecimiento × 100 | ≥ 80 % | 60,57 % (106/175) | 77,26 % (214/277) | 61,54 % (152/247) | 54,81 % (131/239) |
| IND05 | Correspondencia territorial válida | establecimientos con CUT asignado / establecimientos observados × 100 | ≥ 98 % | 100 % | 100 % | 100 % | 100 % |

Fuente: `evidence/<fecha>/indicadores.csv` y `establecimientos_region.csv`, exportados por el DAG desde `mart.v_indicadores`
y `mart.establecimientos_region`. En las 4 fechas solo IND05 cumple su meta.

**Lo que ya cumple la ficha E2** (en `mart.indicador`): nombre, objetivo, fórmula, fuentes, periodicidad, unidad, meta,
sentido de la meta y fundamento. **Lo que falta para la ficha E3:** usuario responsable, decisión que apoya (hoy está
mezclada con el objetivo), limitaciones, consulta SQL de referencia y visualización recomendada.

**Controles existentes:** `validar_resultados` comprueba 5 invariantes después de cada cálculo (suma por comuna + sin
correspondencia = hechos, hechos = staging, suma de comunas por región = 345, 5 indicadores calculados y porcentajes
entre 0 y 100). Estos controles sirven también para validar el BI.

---

## 6. DAGs y procesos ETL

### 6.1 DAGs

| DAG | Programación | Tareas | Disparo y dependencias |
|---|---|---|---|
| `etl_minsal` | `0 8 * * *` (08:00 Chile), `catchup=False`, `max_active_runs=1`, timeout de 45 min | `asegurar_esquema → validar_api → [extraer_locales_raw ‖ extraer_turnos_raw] → transformar_staging → cargar_dw` | Emite el Asset `farmacias_dw_establecimientos` con la fecha cargada. Parámetro `fecha_reproceso` para reconstruir desde raw sin llamar a la API |
| `etl_comunas` | `0 6 1 * *` (día 1, 06:00), timeout de 30 min | `asegurar_esquema → validar_api → extraer_raw → transformar_staging → cargar_dim_territorio` | Emite el Asset `farmacias_dw_territorio`. Respaldo automático MOP → Subpesca |
| `calcular_indicadores` | Assets: `MINSAL OR TERRITORIO` | `verificar_dependencias → calcular_kpis → validar_resultados → exportar_evidencia` | Se dispara solo. Exige catálogo DPA de ≤ 45 días. Si MINSAL se cargó sin catálogo, lo reprocesa antes de calcular |
| `verificar_entorno` | Manual | `verificar_postgres`, `verificar_variables` | Diagnóstico de la Connection y las Variables |

### 6.2 Extracción, transformación y carga

- **Extracción:** `http_client` con reintentos exponenciales para 429/5xx/red/timeout, respeta `Retry-After` (tope de 60 s),
  detecta HTML o errores ArcGIS con HTTP 200 y valida el esquema (umbral del 90 %). Guarda cada página en `raw` con SHA-256.
- **Transformación MINSAL:** une locales y turnos por `local_id`, limpia coordenadas (`valida`, `corregida`, `vacia`,
  `formato_invalido`, `fuera_de_rango`), unifica formatos de fecha, infiere el tipo de establecimiento a partir del nombre,
  marca `turno_vigente` (fecha del turno = fecha de observación) y asigna el CUT por nombre exacto o alias, con control de región.
- **Carga:** `raw` con `ON CONFLICT DO NOTHING`; staging y hechos se reemplazan por fecha (DELETE + COPY/INSERT) en una
  transacción; dimensiones por UPSERT (SCD 1 con guarda temporal). Controles: hechos = staging, y CUT sin fila en
  `dim_territorio` hace fallar la carga.

### 6.3 Errores y auditoría

- Dos niveles de reintento: HTTP (dentro de la tarea) y Airflow (3 reintentos a los 20, 40 y 80 s, con timeout de 10 min por tarea).
- `on_failure_callback` y `on_retry_callback` registran cada intento fallido en `audit.etl_audit`.
- Cada etapa queda auditada con estado (`en_ejecucion`, `exito`, `fallido`, `omitido`), filas, % de nulos y duración.
- Duraciones observadas: `etl_minsal` 9–12 s; `calcular_indicadores` 2–4 s; `etl_comunas` 4–6 s (102 s cuando el MOP tuvo
  un timeout real).

### 6.4 Mecanismo de actualización y un hallazgo que afecta a la E3

La actualización depende de que el equipo esté **encendido y con Docker abierto** a la hora programada. Los logs muestran
un comportamiento que la documentación de la E2 no describe:

- Si una ejecución programada corre **un día después** de su fecha lógica (equipo apagado o suspendido), `es_reproceso()`
  la trata como reproceso de una fecha pasada. No consulta la API y, como no hay raw de esa fecha, se omite.
- Evidencia: `scheduled__2026-11-04T11:00` corrió el 11-11 a las 22:17 (Chile) y `scheduled__2026-11-28T11:00` corrió el
  11-29 a las 00:21. En ambos, `validar_api` y `transformar_staging` terminaron en *Skipping task*. Esas fechas no tienen datos.
- **Impacto en la E3:** la serie tiene solo 4 cortes, irregulares y a horas distintas. El diseño es coherente con una API
  sin historial (no se puede recuperar un día perdido), así que **no es un error que haya que corregir**, pero limita el
  análisis temporal. Se documenta y no se modifica.

---

## 7. Herramientas y versiones

| Herramienta | Versión | Dónde |
|---|---|---|
| Sistema operativo | Windows 11 Pro 10.0.26300 | Equipo local |
| CPU / RAM / disco | Intel Core i7-11800H (8 núcleos, con AVX) / 15,6 GB / C: 81,6 GB libres, D: 259,4 GB libres | Equipo local |
| Docker Desktop | 4.88.1 (instalado; **detenido** durante la inspección) | Equipo local |
| PostgreSQL | 16 (imagen `postgres:16`; la bitácora registra 16.15) | Contenedor |
| Apache Airflow | 3.3.2 (imagen `apache/airflow:3.3.2-python3.12`) | Contenedores |
| Python | 3.12 en los contenedores; 3.13.14 en el `.venv` local | — |
| Librerías del ETL | `requests 2.34.2`, `psycopg[binary] 3.3.5`, `pytest 8.4.2` | `requirements*.txt` y `.venv` |
| Cliente SQL | DBeaver 26.1.5 | Equipo local |
| Driver ODBC | psqlODBC 13.02 (ANSI y UNICODE, 64 bits) | Equipo local |
| Qlik Sense | **No instalado** | — |
| Power BI | No se usa: no hay archivos `.pbix` ni dependencias | — |

---

## 8. Viabilidad de Qlik Sense

### 8.1 Hechos comprobados en la documentación oficial

| Tema | Hecho | Fuente |
|---|---|---|
| Qlik Sense Desktop requiere una cuenta | Antes de usar Desktop hay que autenticarse contra Qlik Cloud o un servidor Qlik Sense Enterprise. Desde Qlik Cloud: *Perfil → Herramientas → Descargar* y luego *Autenticar*. Después de la primera autenticación no necesita internet | [Starting Qlik Sense Desktop (nov. 2026)](https://help.qlik.com/en-US/sense/November2026/Subsystems/Hub/Content/Sense_Hub/UserInterface/start-dt.htm), [Qlik Sense Desktop en Qlik Cloud](https://help.qlik.com/en-US/cloud-services/Subsystems/Hub/Content/Sense_Hub/Desktop/qsd-setup.htm) |
| Reautenticación | Cada 30 días, o si se cierra sesión o se revoca el acceso | [Starting Qlik Sense Desktop](https://help.qlik.com/en-US/sense/November2026/Subsystems/Hub/Content/Sense_Hub/UserInterface/start-dt.htm) |
| Requisitos de Desktop | Windows 10 (64 bits) o Windows 11; 4 GB de RAM mínimo; CPU con AVX; .NET Framework 4.8.1; 5 GB de disco; permisos de administrador local; puerto 4848 | [Installing Qlik Sense Desktop](https://help.qlik.com/en-US/sense/November2026/Subsystems/Hub/Content/Sense_Hub/Introduction/install-desktop.htm) |
| Formato del proyecto | Cada app es un archivo `<App>.qvf` en `C:\Users\<usuario>\Documents\Qlik\Sense`. Las apps de Desktop se pueden exportar y abrir en Qlik Cloud, Enterprise u otra instalación de Desktop | [Installing…](https://help.qlik.com/en-US/sense/November2026/Subsystems/Hub/Content/Sense_Hub/Introduction/install-desktop.htm), [Qlik Sense Desktop](https://help.qlik.com/en-US/cloud-services/Subsystems/Hub/Content/Sense_Hub/Desktop/qlik-sense-desktop.htm) |
| Limitaciones de Desktop | Solo corre en el Windows local; no publica apps ni tiene seguridad; no hay autoguardado (la app se guarda al recargar) | [Comparing versions](https://help.qlik.com/en-US/sense/November2026/Subsystems/Hub/Content/Sense_Hub/Introduction/compare-desktop-enterprise.htm) |
| Conector PostgreSQL | El *ODBC Connector Package* viene integrado en Qlik Sense. El conector PostgreSQL pide host, puerto, base, usuario y contraseña, y admite modos SSL (de `disable` a `verify-full`). Por defecto, las credenciales pertenecen a la conexión | [ODBC Connector Package](https://help.qlik.com/en-US/connectors/Subsystems/ODBC_connector_help/Content/Connectors_ODBC/Introduction/ODBC-connector.htm), [Create a PostgreSQL connection](https://help.qlik.com/en-US/connectors/Subsystems/ODBC_connector_help/Content/Connectors_ODBC/PostgresSQL/Create-PostgreSQL-connection.htm) |
| Exportación | Los datos de una visualización se descargan como archivo de Excel. Límites: 1.048.566 filas, 16.384 columnas y 100 MB | [Downloading data from a visualization (Qlik Cloud)](https://help.qlik.com/en-US/cloud-services/Subsystems/Hub/Content/Sense_Hub/Download/downloading-visualization.htm) |
| Prueba de Qlik Cloud | Prueba gratuita de 30 días, versión completa, sin tarjeta de crédito | [Qlik Cloud Analytics trial](https://www.qlik.com/us/trial/qlik-cloud-analytics) |
| Qlik Cloud con una base local | Requiere el *Qlik Data Gateway – Direct Access*: en Windows Server 2016–2025, o en contenedor (desde la versión 1.8.0; Linux, macOS o Windows con Docker Engine ≥ 20.9 y Compose v2; mínimo 4 núcleos y 8 GB). Soporta PostgreSQL. Para `localhost` hay que agregarlo a `ALLOW_SOURCES`. Requiere permisos de administrador del tenant. Qlik recomienda no instalarlo junto a Qlik Sense Desktop | [Setting up Direct Access](https://help.qlik.com/en-US/cloud-services/Subsystems/Hub/Content/Sense_Hub/Gateways/direct-access-gateway-setting-up.htm), [Windows server](https://help.qlik.com/en-US/cloud-services/Subsystems/Hub/Content/Sense_Hub/Gateways/direct-access-gateway-setup-win.htm), [Contenedor](https://help.qlik.com/en-US/cloud-services/Subsystems/Hub/Content/Sense_Hub/Gateways/direct-access-gateway-setup-container.htm) |
| Programa académico | Qlik entrega productos gratis a estudiantes universitarios calificados. La página no indica qué producto exacto ni cuánto demora la aprobación | [Qlik Academic Program](https://www.qlik.com/us/company/academic-program) |

### 8.2 Lo que la documentación NO confirma (se comprueba en la prueba de concepto de la Fase 2)

1. Que un **tenant de prueba** de Qlik Cloud pueda generar el enlace de autenticación de Desktop. Ninguna página oficial lo
   dice; hay reportes de usuarios en la comunidad de Qlik, pero no son una fuente oficial.
2. Que Desktop incluya el conector PostgreSQL. La documentación dice "integrado en Qlik Sense", sin nombrar Desktop. Si no
   estuviera, existe un plan B: el driver **psqlODBC 13.02 de 64 bits ya está instalado**, y se usaría el conector ODBC genérico.
3. Que **Descargar → Datos** (Excel) funcione en Desktop. La documentación encontrada es la de Qlik Cloud.
4. Si el `.qvf` guarda la conexión con su contraseña. Hay que revisarlo antes de entregar el archivo (§11, R5).

### 8.3 Alternativas evaluadas

| Ruta | Descripción | A favor | En contra | Evaluación |
|---|---|---|---|---|
| **A. Qlik Sense Desktop + cuenta de prueba de Qlik Cloud (solo para autenticar)** | Desktop corre en este equipo y se conecta directo a `127.0.0.1:5433` con un rol de solo lectura | Conexión directa, sin exponer PostgreSQL a internet ni instalar un gateway. Recarga en segundos. Archivo `.qvf` entregable. Pocas piezas que puedan fallar en la demo | Depende de una cuenta Qlik válida (prueba de 30 días, reautenticación cada 30 días). La recarga es **manual** (botón *Cargar datos*), no programada. Quien revise necesita su propia cuenta Qlik para abrir el `.qvf` | **Recomendada** si se confirma el punto 1 de la §8.2 |
| B. Qlik Cloud + Direct Access gateway en contenedor | La app vive en la nube y recarga desde la base local a través del gateway | Recargas programables en la nube ("actualización automatizada") | Más piezas: tenant, administración, gateway y su consumo de memoria (≥ 8 GB, además de Airflow). En la demo dependería de internet y del tenant. Configuración más larga | Plan B si falla la ruta A |
| C. Programa académico de Qlik | Licencia gratuita para estudiantes | Sin costo y sin plazo de 30 días | Tiempo de aprobación desconocido; incompatible con la entrega del 8-12 | Se puede solicitar en paralelo, sin depender de ella |
| D. Cambiar de herramienta (Metabase o Superset) | Contenedor en el mismo Docker Compose | Sin licencia, 100 % reproducible con `docker compose`, permitida por la pauta | **El plan exige Qlik Sense**: cambiar requiere tu autorización expresa | Solo contingencia; no se usa sin tu aprobación |

**Conclusión:** Qlik Sense es viable con la **ruta A**. Primero hay que pasar una **prueba de concepto de unos 45 minutos**:
crear la cuenta de prueba, instalar y autenticar Desktop, conectar a PostgreSQL con el rol de solo lectura, cargar una vista
y exportar una tabla a Excel. Si cualquiera de esos pasos falla, se evalúa la ruta B y te consulto antes de cambiar nada.

---

## 9. Limitaciones detectadas

**De los datos**

1. **Serie temporal corta e irregular:** 4 cortes (01, 02, 03 y 11 de noviembre), uno en domingo y con horas de extracción
   distintas (de 00:05 a 23:32). Los turnos cambian durante el día. Se puede **comparar cortes**, pero no afirmar tendencias.
   Esto condiciona la exigencia de "tendencias" del Dashboard y de "análisis temporal" del Analysis.
2. **El listado general depende del día:** 656 locales el domingo contra ~1.925 en días hábiles. IND01 e IND02 solo son
   comparables entre días equivalentes (la E2 ya lo advierte).
3. **Brecha desde el 11-11:** no hay datos de los días 12 al 30 de noviembre ni de diciembre (§6.4).
4. **Turnos con fecha antigua:** el endpoint publica turnos vencidos. La E2 los separa con `turno_vigente`.
5. **Coordenadas incompletas:** el 11-11 había 127 establecimientos sin coordenada utilizable (120 vacías, 6 fuera de rango
   y 1 con formato inválido). Un mapa mostraría solo ~94 %.
6. **Tipo de establecimiento inferido** del nombre comercial; la API no lo informa.
7. **Denominador territorial:** el servicio DPA entrega 345 comunas (Magallanes con 10). IND01 e IND03 dependen de ese catálogo.
8. **Metas sin norma oficial:** son umbrales analíticos propuestos (documentados así desde la E2).

**Del proyecto y del entorno**

9. **Una sola máquina:** las cargas solo ocurren con el equipo encendido y Docker abierto.
10. **Desktop no programa recargas:** la actualización del BI es manual o por script, no automática.
11. **No se verificó la base en vivo** durante esta fase.

---

## 10. Requisitos de la E3 (extraídos de la pauta)

| ID | Requisito | Tipo |
|---|---|---|
| G1 | Dar continuidad a la E2 usando los datos procesados en PostgreSQL | Técnico |
| G2 | Grupos de hasta 3 integrantes | Administrativo |
| G3 | Desarrollar y demostrar una solución BI funcional | Funcional |
| G4 | Presentación obligatoria para todos; preguntas individuales; la inasistencia implica nota 1,0 | Presentación |
| G5 | No se aceptan dashboards construidos solo sobre archivos exportados manualmente | Técnico (restricción) |
| G6 | No se aceptan credenciales incluidas en el código entregado | Técnico (restricción) |
| G7 | No se permite Power BI | Restricción |
| U1 | Al menos 3 perfiles de usuario con rol organizacional y forma de consumo (ejecutivo, Power User, visualizador, operativo o pasivo) | Funcional / documental |
| U2 | Por perfil: decisiones, preguntas, frecuencia y nivel de detalle | Documental |
| K1 | Entre 4 y 6 KPIs sustentados en los datos de la E2 | Funcional |
| K2 | Por KPI: nombre, objetivo, fórmula, fuentes, periodicidad, meta o umbral, usuario responsable y decisión que apoya | Documental |
| K3 | No incorporar indicadores sin justificación | Restricción |
| D1 | Dashboard: KPIs principales, metas, tendencias y señales visuales de desviación | Funcional |
| D2 | Dashboard comprensible sin análisis técnico complejo | UX |
| A1 | Analysis: filtros, segmentaciones, comparaciones y análisis temporal para investigar causas | Funcional |
| A2 | Navegación comprensible desde el Dashboard | UX |
| R1 | Reporting: tablas o registros que respalden los indicadores | Funcional |
| R2 | Al menos una opción de exportación o descarga | Funcional |
| P1 | Elegir y justificar la herramienta BI | Documental |
| P2 | Consumir datos de PostgreSQL con conexión directa o actualización automatizada y reproducible | Técnico |
| P3 | Documentar las consultas y transformaciones adicionales | Documental |
| P4 | Si la herramienta no está en la lista sugerida, pedir visto bueno por correo (Qlik Sense sí está en la lista) | Administrativo |
| X1 | Filtros relevantes, navegación consistente y visualizaciones adecuadas | UX |
| X2 | Al menos un hallazgo real, con sus limitaciones y una decisión o acción sugerida | Funcional / documental |
| O1 | (Opcional) Agente conversacional con datos reales: 3 consultas verificables, origen explicado, sin exponer credenciales. Hasta +1 punto, máximo 7,0 | Opcional |
| E1 | Informe PDF: problema, usuarios, fichas de KPIs, herramienta, arquitectura, diseño DAR, hallazgos, limitaciones y conclusiones | Entregable |
| E2 | Solución BI funcional y archivos de reproducción: proyecto, consultas, README y configuración sin secretos | Entregable |
| E3 | Presentación de apoyo de 8 a 12 láminas (PowerPoint o PDF) | Entregable |
| E4 | Exposición de 8–10 minutos con demostración funcional y preguntas | Presentación |
| E5 | Demostración del agente con 3 preguntas, si se hace | Opcional |
| DM1 | Ejecutar el ETL en vivo y que los KPIs se refresquen; **todas las vistas del BI deben estar vacías al comenzar** | Demostración |
| DM2 | Ante un KPI elegido por el docente: decisión asociada, usuario, fórmula y fuente, navegación Dashboard → Analysis → Reporting, y hallazgo con acción | Demostración |
| F1 | Fecha de entrega: 8 de diciembre, 23:59 | Administrativo |

Rúbrica (escala 5/4/3/1): Usuarios y decisiones 5 %, KPIs 10 %, Estructura DAR 15 %, Interactividad y UX 5 %,
Integración de datos 5 %, Presentación grupal 25 %, Preguntas individuales 35 %. **El 60 % de la nota depende de la
exposición y de las respuestas individuales.** El estado de cada requisito está en `MATRIZ_CUMPLIMIENTO_E3.md`.

---

## 11. Riesgos técnicos

| ID | Riesgo | Probabilidad | Impacto | Mitigación propuesta |
|---|---|---|---|---|
| R1 | El tenant de prueba no permite autenticar Desktop | Media | Alto | Prueba de concepto el primer día. Plan B: ruta B (Qlik Cloud + gateway). Solicitar en paralelo el programa académico |
| R2 | La API de MINSAL falla durante la demostración en vivo | Baja-media | Alto | La E2 ya reintenta y valida. Plan de contingencia en la guía de demostración: reproceso desde raw (`fecha_reproceso`) en el entorno con datos, que no depende de la API |
| R3 | El MOP tarda (timeout real de 60 s ya observado) | Media | Medio | Respaldo Subpesca y reintentos ya implementados. Ejecutar `etl_comunas` primero |
| R4 | Las "vistas vacías" al inicio de la demo obligan a borrar datos | — | Alto | **No se borra nada:** se usa un entorno de demostración aislado con un volumen nuevo (§14.4) |
| R5 | El `.qvf` entregado contiene la contraseña de la conexión | Media | Alto (incumple G6) | Rol de solo lectura con permisos mínimos. Revisar el `.qvf` antes de entregar, buscando los secretos como lo hace `empaquetar.ps1`. Documentar cómo recrear la conexión |
| R6 | Serie temporal pobre para "tendencias" | Alta | Medio | Presentarlo como comparación de cortes, con la limitación declarada. Si apruebas encender Docker, acumular cargas diarias hasta el 10-12 |
| R7 | Plazo: 3,5 días para diseño, BI, informe y presentación | Alta | Alto | Fases cortas. Reutilizar el informe E2. El agente opcional queda fuera del camino crítico |
| R8 | La app Qlik se construye en una interfaz gráfica | Alta | Medio | Yo preparo el script de carga, las vistas SQL y las medidas maestras, y, si es viable, creo hojas y objetos por la Engine API de Desktop (puerto 4848). El ajuste visual fino y las capturas reales los haces tú en Qlik |
| R9 | Memoria: Airflow + PostgreSQL + Qlik Desktop en 15,6 GB | Baja | Medio | Suficiente para la ruta A. La ruta B (gateway, ≥ 8 GB) dejaría el equipo justo |
| R10 | El catálogo DPA queda viejo (> 45 días) y los indicadores se omiten | Baja antes del 11-12 | Medio | Última DPA: 11-11 (29 días al 10-12). `etl_comunas` se ejecuta igual en la demo |
| R11 | El equipo se suspende y se pierden cargas | Media | Bajo-medio | Configuración de energía documentada en `INSTALACION.md`. Ejecutar a mano si hace falta |

---

## 12. Elementos que pueden reutilizarse sin cambios

- **Todo el ETL de la E2:** extractores, transformaciones, cargas, auditoría y los 4 DAGs. Son la parte "ETL en vivo" de la demostración.
- **Modelo `dw` y capa `mart`:** `establecimientos_comuna` (incluye las comunas en 0), `establecimientos_region`,
  `indicador` (ficha), `indicador_valor` (valor, numerador, denominador y cumplimiento) y `v_indicadores`.
- **Los 5 KPIs y su cálculo SQL**, con metas ya fundamentadas: el BI los **lee**, no los recalcula.
- **Controles de consistencia** (`validar_resultados`) y la prueba sintética de `test_indicadores.py`, como referencia para validar Qlik.
- **Trazabilidad:** `extraccion_ids` (staging → raw), `audit.etl_audit` (qué ejecución produjo cada dato) y `raw.extraido_en`
  (hora real de la foto). Sirve para el Reporting y para defender el linaje en la presentación.
- **Seguridad de la E2:** `.env` fuera de Git, puertos en `127.0.0.1`, rol sin superusuario y `empaquetar.ps1` (verificación de secretos).
- **Procedimiento de instalación desde cero** (bitácora, paso 19): ya probado en ~4 min con un proyecto Docker separado. Es la base del entorno de demostración.
- **Contenido del informe E2:** problemática, fuentes, arquitectura, fichas (§5) y la propuesta de usuarios (§6.1: autoridad
  sanitaria regional, municipios y equipos de análisis de políticas).
- **psqlODBC 13.02** ya instalado (plan B de conexión) y **DBeaver** para verificar consultas.

---

## 13. Elementos que necesitan desarrollarse

| Elemento | Fase | Ubicación propuesta |
|---|---|---|
| Perfiles de usuario completos y matriz de necesidades | 1 | `entregables/evaluacion_3/DISENO_BI.md` |
| Fichas E3 completas (responsable, decisión, limitaciones, SQL de referencia, visualización) | 1 | `DISENO_BI.md` y vista `bi.v_ficha_kpi` |
| Esquema `bi` con vistas de lectura para Qlik (no duplica cálculos de mart) | 2 | `entregables/evaluacion_3/sql/` |
| Rol `bi_lector` de solo lectura, `GRANT CONNECT`, permisos mínimos y script de creación | 2 | `entregables/evaluacion_3/sql/` + script |
| `.env.example` propio de la E3 y `README_CONEXION_BI.md` | 2 | `entregables/evaluacion_3/` |
| App Qlik Sense con Dashboard, Analysis y Reporting (`.qvf`) y su script de carga como texto | 3 | `entregables/evaluacion_3/bi/` |
| Hallazgos reproducibles por SQL | 4 | `HALLAZGOS.md` |
| Pruebas: KPI en Qlik = KPI en SQL, filtros, exportación y recarga | 5 | `entregables/evaluacion_3/pruebas/` |
| Entorno y guía de demostración (vistas vacías → ETL → recarga) | 5 | `GUIA_DEMOSTRACION.md` |
| Informe (`.docx` + `.pdf`) con capturas reales | 7 | `entregables/evaluacion_3/informe/` |
| Presentación (`.pptx` + `.pdf`, 8–12 láminas), guía de exposición y estructura | 8 | `entregables/evaluacion_3/presentacion/` |
| README de la E3 y matriz final de cumplimiento | 7 | `entregables/evaluacion_3/` |
| (Opcional) Agente conversacional | Después | Solo con tu aprobación |

---

## 14. Propuesta de arquitectura para la E3

### 14.1 Flujo

```text
APIs públicas ──► ETL Python ──► Airflow ──► PostgreSQL "farmacias"                 ──► Qlik Sense Desktop
(MINSAL, DPA)     (E2, sin       (E2, sin     raw · staging · dw · mart · audit (E2)      app .qvf (E3)
                   cambios)       cambios)              │                                   ├─ Dashboard
                                                        ▼                                   ├─ Analysis
                                                  esquema "bi" (E3, nuevo):  ── rol ──►     └─ Reporting ─► Excel
                                                  vistas de solo lectura   bi_lector        (Descargar → Datos)
                                                                          127.0.0.1:5433
```

### 14.2 Decisiones y justificación

1. **No se modifica la E2.** Lo nuevo vive en `entregables/evaluacion_3/` y en un esquema nuevo, `bi`. `aplicar_ddl` de
   la E2 no conoce `bi`, así que no lo toca, y las vistas no alteran ninguna tabla.
2. **Esquema `bi` con vistas en vez de dar acceso directo a `mart`/`dw`:** el rol de Qlik solo ve lo necesario (mínimo
   privilegio), Qlik lee un contrato estable y la lógica de los KPIs **sigue en `mart`**: las vistas solo seleccionan y
   unen, no recalculan. Vistas previstas (se definen en la Fase 1):
   - `bi.v_kpi_valor`: valor, numerador, denominador, meta, sentido y cumplimiento por fecha (sobre `mart.indicador_valor` + `mart.indicador`).
   - `bi.v_ficha_kpi`: ficha E2 más los campos E3 (responsable, decisión), para mostrar fórmula y fuente **dentro** de Qlik (lo pide DM2).
   - `bi.v_comuna_dia` y `bi.v_region_dia`: agregados de `mart` por fecha.
   - `bi.v_establecimiento_dia`: detalle trazable (hecho + dimensiones + estados de calidad + hora de extracción en raw) para el Reporting.
   - `bi.v_actualizacion`: última carga, última fecha de indicadores y última ejecución por DAG (desde `audit`), para mostrar la frescura de los datos.
3. **Rol `bi_lector`:** LOGIN, sin superusuario, con `CONNECT` en `farmacias`, `USAGE` en `bi` y `SELECT` solo en sus vistas.
   Las vistas pertenecen a `etl_farmacias`, así que el rol no necesita permisos sobre `mart`, `dw`, `staging` ni `raw`.
   Para crear el rol hace falta el superusuario (`POSTGRES_USER`), una sola vez. La contraseña sale de un `.env` local, nunca del código.
4. **Conexión:** conector PostgreSQL integrado en Qlik → `127.0.0.1:5433`, base `farmacias`, usuario `bi_lector`. En el
   script, `LIB CONNECT TO '<nombre de la conexión>'` (sin credenciales en el texto). Plan B: DSN de psqlODBC.
5. **Recarga:** botón *Cargar datos* de Qlik, que queda documentado como acción manual. Opcional: un script que use la
   Engine API (`DoReload` + `DoSave`) para recargar con un comando después del ETL. Nunca se dirá que es automática si no lo es.
6. **KPIs en Qlik:** se muestran los valores calculados en PostgreSQL. Las medidas propias de Qlik (p. ej. la cobertura de
   una región filtrada) se documentan con su equivalencia SQL y se verifican en la Fase 5.

### 14.3 Seguridad

- Ninguna contraseña en el script de Qlik, el SQL, la documentación ni el `.qvf` entregado (se verifica).
- `.env.example` de la E3 solo con valores de ejemplo. El `.env` real queda fuera de Git (la regla `.env` del `.gitignore` aplica en cualquier carpeta).
- PostgreSQL sigue publicado solo en `127.0.0.1`.

### 14.4 Demostración "con vistas vacías" sin destruir datos (propuesta para la Fase 5)

- **Entorno de producción** (el actual, con las 4+ fechas): se usa para construir la app, sacar los hallazgos y tomar las capturas. **No se borra nada.**
- **Entorno de demostración aislado:** un clon del repositorio en otra carpeta, con un proyecto Docker distinto
  (`docker compose -p <otro_nombre>`) y **su propio volumen vacío**, y los mismos puertos (la producción se detiene con
  `docker compose stop`, que no borra datos). Es el mismo procedimiento de instalación desde cero que la E2 ya probó.
  Antes de presentar se deja listo: Airflow inicializado, DDL de la E2 y vistas `bi` aplicados, **tablas sin filas** y
  DAGs en pausa. Qlik recarga y las tres vistas quedan vacías.
- **En vivo:** activar y disparar `etl_comunas`, luego `etl_minsal` → `calcular_indicadores` se dispara solo → recargar Qlik →
  KPIs, Analysis y Reporting con datos del día. Se demuestra la trazabilidad con `extraido_en` y `run_id`.
- **Plan de contingencia** si la API cae: volver a producción y mostrar un reproceso desde raw con `fecha_reproceso`.
- Al usar una carpeta clonada, la demostración **no escribe en `evidence/` ni en `logs/` del proyecto real**.

---

## 15. Perfiles de usuario propuestos (preliminar; se detallan en la Fase 1)

Son **perfiles hipotéticos propuestos para la solución BI**. Se basan en la §6.1 del informe E2, que ya los declaraba
como propuesta y no como requisitos levantados con esos actores.

| Perfil | Forma de consumo | Rol organizacional (propuesto) | Decisiones | Vista DAR principal | Frecuencia |
|---|---|---|---|---|---|
| P1. Directivo/a de política de acceso a medicamentos | Ejecutivo | Jefatura de nivel central de la autoridad sanitaria | Priorizar regiones y comunas sin oferta; revisar la concentración territorial | Dashboard | Semanal o mensual |
| P2. Analista de la Secretaría Regional Ministerial de Salud | Power User | Equipo regional de fiscalización y planificación de turnos | Qué comunas investigar; si la publicación de turnos cubre las comunas con oferta | Analysis | Diaria o semanal |
| P3. Encargado/a de salud municipal | Usuario operativo / visualizador | Municipio | Verificar los establecimientos y turnos de su comuna; exportar el listado para revisión en terreno | Reporting | Según necesidad |
| P4 (complementario). Equipo de datos del proyecto | Operativo técnico | Responsables del ETL | Revisar la calidad (IND05, coordenadas, comunas sin correspondencia) antes de publicar | Reporting | Tras cada carga |

## 16. Estructura DAR recomendada (preliminar)

| Hoja | Contenido | Interacción |
|---|---|---|
| **Dashboard** — "Cobertura farmacéutica: estado del día" | 5 tarjetas de KPI (valor, unidad, meta "umbral propuesto" y estado verde/rojo **solo según `cumple_meta`**, que es una regla objetiva). Evolución de los KPIs por corte, rotulada "4 cortes no consecutivos". Cobertura comunal por región con la línea del 50 %. Fecha de los datos y hora de extracción. Ficha del KPI a un clic | Selector de fecha de corte (por defecto, la última). Botones hacia Analysis y Reporting |
| **Analysis** — "¿Dónde y por qué?" | Ranking de comunas; distribución de comunas por tramo de establecimientos (0, 1, 2–5, 6–20, >20); comunas con oferta y sin turno vigente, por región; comparación de cortes por región; relación establecimientos vs. turnos vigentes por comuna; mapa de establecimientos con coordenada válida (indicando cuántos quedan fuera) | Filtros reales: fecha, día de la semana, región, provincia, comuna, tipo de establecimiento, estado del turno (vigente / fecha antigua / sin turno), estado de la coordenada. Navegación de vuelta y hacia Reporting |
| **Reporting** — "Respaldo y descarga" | Tabla de establecimientos por fecha (local, nombre, tipo, dirección, comuna, región, en listado, en turno, turno vigente, fecha de la fuente, correspondencia, coordenada, hora de extracción y `run_id`). Tabla de numerador y denominador de cada KPI. Tabla por comuna | Búsqueda en columnas, mismos filtros que Analysis y **Descargar → Datos (Excel)** |

**Hallazgos candidatos** (se verificarán en vivo en la Fase 4; aún no son conclusiones):
- IND02 entre 66,6 % y 69,9 % en los 4 cortes: el 10 % de las comunas concentra unos dos tercios de los establecimientos.
- Comunas con oferta y sin turno vigente: entre 25 y 36 de las 48–50 comunas con oferta de la Región Metropolitana, y
  7 u 8 de las 10 comunas con más establecimientos, en los 4 cortes. Hay que interpretarlo con cuidado: puede reflejar cómo
  se publica la información de turnos y no la ausencia real de atención.
- La región con menor cobertura (IND03) alterna entre Ñuble, Aysén y Magallanes.

---

## 17. Plan de fases propuesto

| Fase | Contenido | Cuándo | Quién |
|---|---|---|---|
| 0 | Este diagnóstico y la matriz | sáb 5 | Yo |
| **Prueba de concepto de Qlik** | Crear la cuenta de prueba de Qlik Cloud, instalar y autenticar Desktop (unos 45 min) | sáb 5 – dom 6 | **Tú** (requiere tu correo e instalar con permisos de administrador) |
| 1 | `DISENO_BI.md`: perfiles, matriz de necesidades, fichas completas, diseño de las hojas | sáb 5 – dom 6 | Yo |
| 2 | Verificar la base en vivo (solo lectura), vistas `bi`, rol `bi_lector`, `.env.example`, `README_CONEXION_BI.md` y conexión desde Qlik | dom 6 | Yo; tú creas la conexión en Qlik |
| 3 | App DAR en Qlik: script de carga, medidas maestras, hojas y navegación | dom 6 – lun 7 | Yo (script, objetos por API); tú (ajuste visual y capturas) |
| 4–5 | Hallazgos, pruebas (Qlik = SQL), entorno de demostración y ensayo de la demo | lun 7 | Yo + ensayo conjunto |
| 6–8 | Informe `.docx`/`.pdf`, presentación `.pptx`/`.pdf`, guía de exposición, README E3 y matriz final | lun 7 – mar 8 | Yo; tú revisas |
| — | **Entrega** | **mar 8, 23:59** | Grupo |
| — | Ensayo general; agente opcional solo si todo lo obligatorio está cerrado | mié 9 | A decidir |

## 18. Decisiones que necesito antes de seguir

1. **Ruta Qlik A** (Desktop + cuenta de prueba de Qlik Cloud para autenticar) y la prueba de concepto como paso bloqueante.
2. **Cambios aditivos en PostgreSQL:** crear el esquema `bi` (solo vistas) y el rol `bi_lector`. No se modifica ningún objeto de la E2.
3. **Encender Docker** para verificar la base en vivo y, si quieres, dejar que `etl_minsal` cargue un corte diario hasta la
   presentación, para tener más fechas. Esto ejecuta el ETL de la E2 tal como está y agrega fechas nuevas; no borra nada.
4. **Estrategia de demostración** con un entorno aislado de volumen vacío (§14.4).
5. **KPIs:** mantener los 5 de la E2 (recomendado) o agregar un sexto.
6. **Integrantes y nombre del ramo** para la portada: el informe E2 lista 5 integrantes y la pauta E3 dice "hasta tres";
   el informe E2 dice "Gestión Informática" y el plan dice "Ingeniería de Datos".
7. **Agente conversacional:** recomiendo dejarlo fuera del camino crítico.

---

## Anexo — Diferencias entre la documentación y lo comprobado

| Documento | Dice | Lo comprobado | Impacto |
|---|---|---|---|
| `MATRIZ_CUMPLIMIENTO_INFORME.md` (E2) y el informe E2 | "Solo existen 2 fechas" | La evidencia muestra 4 fechas (se sumaron el 11-03 y el 11-11 después de la entrega) | La E3 debe usar la situación actual |
| Informe E2, figura 20 | — | El PDF entregado conserva un recuadro "[ESPACIO RESERVADO PARA EVIDENCIA]" sin captura | No afecta al sistema. En el informe E3, no dejar marcadores sin completar |
| `README.md` / `INSTALACION.md` | Cargas diarias a las 08:00; si el equipo estaba suspendido, se ejecuta la carga pendiente al despertar | Es cierto si despierta **el mismo día**. Si despierta otro día, la ejecución se trata como reproceso y se omite (logs del 11-04 y 11-28) | Explica la brecha de fechas (§6.4) |
| `INSTALACION.md` | "Docker Desktop 29.7.2" | Docker Desktop instalado: 4.88.1. El 29.7.2 probablemente es la versión del Docker Engine | Menor (redacción) |
| Git | — | `entregables/` (informe y presentación E2), `evidence/2026-11-03`, `evidence/2026-11-11` y las pautas no están versionados | Conviene decidir si se versionan antes de la entrega |
