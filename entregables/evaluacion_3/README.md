# Evaluación 3 · INF-522 — Solución BI DAR en Qlik Sense sobre el ETL de farmacias

Solución de Business Intelligence con estructura **DAR** (Dashboard, Analysis, Reporting) en **Qlik Sense**, conectada a la
base PostgreSQL que alimenta el ETL de la Evaluación 2 (MINSAL Farmanet + DPA, orquestado con Airflow).

```text
APIs MINSAL / DPA ─► Airflow (DAGs de la E2) ─► PostgreSQL farmacias: raw → staging → dw → mart ─► esquema bi (10 vistas, E3)
                                                                                                     │ usuario bi_lector (solo lectura)
                                                                                                     ▼
                                                                  Qlik Sense Desktop: app «Farmacias Chile DAR» (recarga manual)
                                                                  Dashboard · Analysis · Reporting · Fichas de KPI
```

**La E3 no modifica la E2:** su código, DAGs, DDL y datos quedan como estaban. La E3 agrega solo el esquema `bi` (vistas), el rol
`bi_lector` y los archivos de esta carpeta.

## 1. Requisitos y versiones usadas

| Herramienta | Versión | Para qué |
|---|---|---|
| Proyecto E2 instalado y funcionando | ver «Instalación» en el `README.md` de la raíz | Docker Desktop, PostgreSQL 16 (`127.0.0.1:5433`), Airflow 3.3.2 (`127.0.0.1:8080`), `.venv` con Python 3.13 y `psycopg` 3.3 |
| Qlik Sense Desktop | 15.25.6 (noviembre de 2026, Patch 1), con cuenta de Qlik Cloud (prueba gratuita) para iniciar sesión | Herramienta BI |
| Conector PostgreSQL de Qlik | Incluido en Qlik Sense Desktop | Conexión `farmacias_bi` |
| Python del sistema con `playwright` 1.65 + Google Chrome | Opcional | Capturas y prueba de interacción en el navegador |
| Node.js 22 | Opcional | Solo para regenerar `qlik/propiedades_base.json` si cambia la versión de Qlik |
| SDK `google-genai` 3.7.0 + clave gratuita de la API de Gemini (Google AI Studio) | Opcional | Solo para el agente conversacional (`agente/README_AGENTE.md`) |

## 2. Configuración: variables de entorno y permisos

| Archivo | Contenido | ¿Se versiona? |
|---|---|---|
| `.env` (raíz, de la E2) | Credenciales de PostgreSQL y Airflow, host y puerto de la base | **No** |
| `entregables/evaluacion_3/.env` | `BI_LECTOR_PASSWORD` (creada por `preparar_bi.py`) y, opcionalmente, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN` y `TELEGRAM_ALLOWED_USERS` para el agente | **No** |
| `entregables/evaluacion_3/.env.example` | Plantilla sin valores reales | Sí |

**Permisos de `bi_lector`:**
- **Qué tiene:** `LOGIN`, `CONNECT` en `farmacias`, `USAGE` en `bi` y `SELECT` en sus 10 vistas.
- **Restricciones:** transacciones de solo lectura por defecto y un máximo de 5 conexiones.
- **Qué no puede hacer:** no lee `raw`, `staging`, `dw`, `mart` ni `audit`; no escribe; no crea objetos.

Detalle y comprobación: `README_CONEXION_BI.md` §4 y `evidencia/fase5_seguridad_bi.txt`.

## 3. Puesta en marcha (una vez)

Todo se ejecuta desde la raíz del proyecto, en PowerShell.

1. **Levantar la E2 y cargar datos** («Instalación» y «Ejecución» en el `README.md` de la raíz): `docker compose up -d`,
   activar los DAGs y lanzar `etl_comunas` y `etl_minsal`.
2. **Crear la capa BI:** esquema `bi`, rol `bi_lector` y sus verificaciones.

   ```powershell
   .\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\preparar_bi.py
   ```

3. **Conectar Qlik Sense:** abrir Qlik Sense Desktop, iniciar sesión, crear una app vacía llamada **Farmacias Chile DAR** y en
   ella la conexión PostgreSQL **`farmacias_bi`**: `127.0.0.1`, puerto `5433`, base `farmacias`, usuario `bi_lector` y la
   contraseña del `.env` de la E3. Paso a paso: `README_CONEXION_BI.md` §3.
4. **Construir la app por script**, con Qlik Sense Desktop abierto. El script hace cuatro cosas:
   - copia el script de carga;
   - recarga los datos;
   - crea las medidas maestras y las 4 hojas (52 objetos);
   - verifica que Qlik coincide con SQL.

   ```powershell
   .\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\construir_app_qlik.py
   ```

   > **Nota sobre OneDrive:** por defecto busca `%USERPROFILE%\Documents\Qlik\Sense\Apps\Farmacias Chile DAR.qvf`. Si tu
   > carpeta Documentos está en OneDrive, verifica la ruta real en PowerShell con
   > `Join-Path ([Environment]::GetFolderPath('MyDocuments')) "Qlik\Sense\Apps\Farmacias Chile DAR.qvf"` y pásala con
   > `--app "<ruta>\Farmacias Chile DAR.qvf"` o edita `APP_POR_DEFECTO` en `entregables/evaluacion_3/scripts/construir_app_qlik.py` (línea 39).

   Debe terminar en **«Resultado: TODO OK»**. Luego, en Qlik, volver al centro de control y abrir la app. Detalle en
   `qlik/README_APP_QLIK.md`.

## 4. Actualizar la información

- **El ETL es automático:** mientras Docker esté encendido, `etl_minsal` corre todos los días a las 08:00 y
  `calcular_indicadores` se dispara al terminar.
- **La recarga de Qlik es manual:** Qlik Sense Desktop no programa recargas. Hay dos formas:
  - en la app: menú desplegable de la barra superior (dice «Hoja») → **Editor de carga de datos** → **Cargar datos**;
  - por script, que además verifica Qlik = SQL:
    `.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\construir_app_qlik.py --etapas carga`.
- **Frescura:** el encabezado de cada hoja muestra el corte, la hora de la foto de turnos, la hora de la recarga y el número de
  cortes.

## 5. Uso de la app

| Hoja | Para quién | Qué responde |
|---|---|---|
| **Dashboard** | Jefatura de nivel central (P1) | Estado de los 5 KPI del último corte, con meta, estado, brecha y variación. Regiones bajo el umbral. Evolución entre cortes |
| **Analysis** | Analista regional (P2) | Dónde están las brechas y si se repiten: turnos por región, región × corte, concentración (Pareto), tramos, establecimientos vs turnos, comunas sin establecimientos |
| **Reporting** | Municipios (P3) y equipo de datos (P4) | Registros que respaldan los KPI: cálculo de los KPI, establecimientos, comunas, calidad de los datos, frescura y ejecuciones del ETL |
| **Fichas de KPI** | Todos | Definición completa de cada indicador: fórmula, fuente, meta, responsable, decisión y SQL de verificación |

- **Navegación y filtros:** las pestañas del encabezado navegan entre hojas; **Limpiar filtros** borra las selecciones; el filtro
  **Corte** está en todas las hojas.
- **Barra de filtros** (Analysis y Reporting): Región, Provincia, Comuna, Situación, Tramo, Tipo de establecimiento, Estado del
  turno, Día de la semana y Tipo de día. Las selecciones se mantienen al cambiar de hoja.
- **Exportar registros:** en cualquier tabla, clic derecho (o el menú «…») → **Descargar como… → Datos**. Se genera un Excel
  (`.xlsx`) con **lo filtrado**.

## 6. Demostración (ETL en vivo con vistas vacías)

Entorno aislado (proyecto Docker `farmacias_demo`, puertos 5434/8081, volumen vacío) y app `Farmacias Chile DAR - DEMO`. La
producción no se toca.

```powershell
powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 preparar   # vistas vacías
powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 etl        # ETL de la E2 en Airflow (8081)
#   → en Qlik: Cargar datos (o demo.ps1 recargar, que además verifica Qlik = SQL)
powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 limpiar    # al terminar
```

Guía completa con lo que se ve y se dice en cada paso: **`GUIA_DEMOSTRACION.md`**.

## 6 b. Agente conversacional (desafío opcional)

El agente responde preguntas en lenguaje natural sobre los indicadores, en un chat web local, en Telegram o en la terminal:
- usa la capa gratuita de la API de Google Gemini y 7 consultas fijas de solo lectura sobre `bi.*` con `bi_lector`;
- muestra el SQL exacto de cada respuesta (bloque «Origen»); en el chat web dibuja los datos de cada consulta y en Telegram
  envía los gráficos como imágenes PNG.

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\chat_web.py        # chat web en http://127.0.0.1:8765/
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\chat_telegram.py   # bot de Telegram (long polling)
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\agente.py          # terminal
# en todos, --demo usa la base aislada
```

Requisitos (claves en `entregables/evaluacion_3/.env` o en variables de entorno), seguridad y pruebas:
**`agente/README_AGENTE.md`**.

## 7. Contenido de esta carpeta

| Ruta | Contenido |
|---|---|
| `README_CONEXION_BI.md` | Capa `bi`, rol `bi_lector` y conexión de Qlik (Fase 2) |
| `qlik/` | Copia de la app (`Farmacias Chile DAR.qvf`), script de carga (`carga_farmacias.qvs`), propiedades base y `README_APP_QLIK.md` (Fase 3) |
| `GUIA_DEMOSTRACION.md` · `demo/` | Demostración aislada (Fase 5) |
| `sql/` | `01`–`03`: capa BI. `04`: consultas de los hallazgos |
| `scripts/` | Construcción de la app, verificaciones, pruebas, capturas y consultas (ver el encabezado de cada script) |
| `evidencia/` | Salidas de cada script, capturas (`capturas/`, `capturas/antes/`, `demo/`) y descarga de prueba |
| `agente/` | Agente conversacional opcional: código, chat web, pruebas y `README_AGENTE.md` (Fase 9) |

El informe, la presentación y la documentación de diseño, hallazgos y pruebas se entregan por separado: no están en
este repositorio.

## 8. Problemas conocidos

- **El diseño nuevo no aparece:** si la app estaba abierta en Qlik mientras se reconstruía por script, la sesión abierta muestra
  la versión anterior. Hay que volver al centro de control y abrir la app de nuevo **sin pulsar Guardar** en la sesión vieja.
- **Conexión ligada a esta instalación:** las conexiones de Qlik Sense Desktop pertenecen al usuario de Windows. En otro equipo
  hay que crear `farmacias_bi` de nuevo; la contraseña nunca viaja en el `.qvf` (comprobado en `evidencia/fase5_secretos.txt`).
- **Iniciar sesión en Qlik:** Qlik Sense Desktop exige iniciar sesión con una cuenta de Qlik Cloud, que en este proyecto es una
  prueba gratuita.
- **Recarga manual:** la recarga de Qlik no es automática (ver §4).
- **Interpretación de los datos:**
  - «Sin establecimiento publicado» no equivale a «sin oferta real»;
  - los cortes no son consecutivos;
  - no hay datos de población.
- **La demostración necesita internet:** el ETL consulta las APIs de MINSAL y DPA. Plan alternativo en `GUIA_DEMOSTRACION.md`
  §8.
