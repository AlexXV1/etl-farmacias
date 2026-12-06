# Evaluación 3 — cómo reproducirla en otro computador

Esta guía deja funcionando, en un computador con Windows:
1. el ETL de la Evaluación 2, que carga los datos del MINSAL en PostgreSQL;
2. la **capa BI** de la Evaluación 3: el esquema `bi` y el usuario de solo lectura `bi_lector`;
3. la **app de Qlik Sense** «Farmacias Chile DAR» (Dashboard, Analysis, Reporting y Fichas de KPI);
4. el **chat web** del agente conversacional, que responde preguntas sobre los indicadores con datos reales.

Todo lo de la Evaluación 3 está en `entregables/evaluacion_3/`. El detalle de cada parte está en su `README.md`. El informe y la
presentación no están en el repositorio: se entregan por separado.

**Tiempo aproximado:** una hora la primera vez, casi todo de instalación.

## 0. Qué hay que instalar

| Programa | Para qué | Notas |
|---|---|---|
| Git | Clonar el repositorio | — |
| Docker Desktop | PostgreSQL 16 y Airflow 3.3.2 | Debe estar **abierto** antes de empezar. Puertos libres: `5433` y `8080` |
| Python 3.13 | Scripts de la E2 y la E3, y el chat web | Desde python.org; el instalador agrega el comando `py` |
| Qlik Sense Desktop | La app BI | Se descarga desde el sitio de Qlik con una cuenta gratuita. Al abrirlo pide iniciar sesión con una cuenta de Qlik Cloud (sirve la prueba gratuita); la sesión dura 30 días. Versión usada: 15.25.6 (noviembre de 2026) |
| Cuenta de Google | Clave gratuita de la API de Gemini, solo para el chat web | Cada uno crea **su propia** clave; no se comparte |
| Google Chrome | Abrir el chat web | Cualquier navegador moderno sirve |

Todos los comandos son para **PowerShell** y se ejecutan **desde la carpeta del repositorio**. Si PowerShell dice que
`.\.venv\Scripts\python.exe` no se reconoce, es porque no estás en esa carpeta: vuelve con `cd`.

## 1. Clonar el repositorio

```powershell
git clone https://github.com/AlexXV1/etl-farmacias.git
cd etl-farmacias
```

## 2. Levantar la E2 y cargar los datos

Es lo mismo que las secciones «Instalación» y «Ejecución» del [`README.md`](README.md). En resumen:

```powershell
# Entorno de Python y archivo .env con contraseñas aleatorias (se crean en tu computador; no se suben a Git)
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\generar_env.py

# PostgreSQL y Airflow
docker compose up -d postgres
docker compose up airflow-init          # esperar "exited with code 0"
docker compose up -d
docker compose ps                       # todos los servicios "healthy"

# Activar los DAGs y lanzar la primera carga
foreach ($d in "etl_comunas","etl_minsal","calcular_indicadores") { docker compose exec airflow-scheduler airflow dags unpause $d }
docker compose exec airflow-scheduler airflow dags trigger etl_comunas
docker compose exec airflow-scheduler airflow dags trigger etl_minsal
```

Abrir Airflow en <http://127.0.0.1:8080> (usuario y contraseña: `AIRFLOW_ADMIN_*` del `.env`) y esperar a que
`etl_comunas`, `etl_minsal` y `calcular_indicadores` terminen en verde. `calcular_indicadores` se lanza solo cuando terminan
los otros dos.

## 3. Crear la capa BI

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\preparar_bi.py
```

Debe terminar en **«Resultado: TODO OK»**. El script:
- crea el esquema `bi`, con 10 vistas que solo leen las tablas de la E2;
- crea el usuario `bi_lector`, que solo puede leer esas vistas;
- guarda la contraseña de `bi_lector` en `entregables\evaluacion_3\.env`, con un valor aleatorio distinto en cada computador.

No modifica nada de la E2. Detalle: `entregables/evaluacion_3/README_CONEXION_BI.md`.

## 4. Qlik Sense

**4.1 Crear la app y su conexión** (manual, una vez). En Qlik Sense Desktop las conexiones se guardan dentro de cada app:

1. Abrir Qlik Sense Desktop e iniciar sesión.
2. **Crear nueva app** → nombre exacto **`Farmacias Chile DAR`** → **Crear** → **Abrir app**.
3. Menú **Preparar → Editor de carga de datos** → **Crear nueva conexión** → **PostgreSQL**, con estos valores:

   | Campo | Valor |
   |---|---|
   | Host name | `127.0.0.1` |
   | Port | `5433` |
   | Database | `farmacias` |
   | User name | `bi_lector` |
   | Password | El valor de `BI_LECTOR_PASSWORD` en `entregables\evaluacion_3\.env` (abrirlo con el Bloc de notas) |
   | SSL Mode | **`disable`** (el PostgreSQL del proyecto no usa SSL y solo escucha en el propio computador) |
   | Name | **`farmacias_bi`** (el script de carga usa exactamente este nombre) |

4. **Probar conexión** → **Crear**. Volver al centro de control (hub) de Qlik, pero **dejar Qlik Sense Desktop abierto**.

**4.2 Construir la app por script.** Con Qlik Sense Desktop abierto:

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\construir_app_qlik.py
```

> **Si tu carpeta Documentos está en OneDrive:** `construir_app_qlik.py` busca por defecto
> `%USERPROFILE%\Documents\Qlik\Sense\Apps\Farmacias Chile DAR.qvf`, pero en equipos con OneDrive suele quedar en
> `OneDrive\Documents` (o `OneDrive\Documentos`). Verifica tu ruta real en PowerShell antes de correrlo:
>
> ```powershell
> $rutaQvf = Join-Path ([Environment]::GetFolderPath('MyDocuments')) "Qlik\Sense\Apps\Farmacias Chile DAR.qvf"
> Test-Path $rutaQvf; $rutaQvf
> ```
>
> Si la ruta incluye `OneDrive` (o difiere de la ruta por defecto), tienes dos opciones:
> 1. **Sin editar código (flag `--app`):**
>    ```powershell
>    .\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\construir_app_qlik.py --app "$rutaQvf"
>    ```
>    *(También puedes pasar la ruta explícita, p. ej. `"$env:USERPROFILE\OneDrive\Documents\Qlik\Sense\Apps\Farmacias Chile DAR.qvf"`.)*
> 2. **Editando la ruta por defecto una sola vez:** abre `entregables/evaluacion_3/scripts/construir_app_qlik.py` (línea 39) y ajusta `APP_POR_DEFECTO` agregando `"OneDrive"`:
>    ```python
>    APP_POR_DEFECTO = Path(os.environ.get("USERPROFILE", "~")) / "OneDrive" / "Documents" / "Qlik" / "Sense" / "Apps" / "Farmacias Chile DAR.qvf"
>    ```

El script copia el script de carga, recarga los datos, crea las medidas y las 4 hojas, y comprueba que lo que muestra Qlik es
igual a lo que da SQL. Debe terminar en **«Resultado: TODO OK»**. Después, abrir la app desde el hub de Qlik.

**4.3 Comprobar los KPI con SQL** (opcional):

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\probar_kpis_sql.py
```

**Para actualizar los datos más adelante:** mientras Docker esté encendido, el ETL corre solo todos los días a las 08:00. Qlik
Sense Desktop **no** recarga solo: en la app, menú de la barra superior → **Editor de carga de datos** → **Cargar datos**. O
por script: `construir_app_qlik.py --etapas carga`.

Uso de la app: `entregables/evaluacion_3/README.md` §5. Detalle de la construcción: `entregables/evaluacion_3/qlik/README_APP_QLIK.md`.

## 5. Chat web del agente

```powershell
# Una vez: el SDK de Google en el entorno de Python
.\.venv\Scripts\python.exe -m pip install -r entregables\evaluacion_3\agente\requirements.txt

# Cada vez: la clave en PowerShell (o guardada en entregables\evaluacion_3\.env) y el chat web o bot de Telegram
$env:GEMINI_API_KEY = "<tu clave de Google AI Studio>"
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\chat_web.py
# Alternativa en Telegram (requiere TELEGRAM_BOT_TOKEN en .env o en PowerShell):
# .\.venv\Scripts\python.exe entregables\evaluacion_3\agente\chat_telegram.py
```

- **La clave** se crea gratis en <https://aistudio.google.com/apikey>, sin activar la facturación, así que no se cobra
  nada. Puedes definirla en la variable de entorno de la ventana o en `entregables/evaluacion_3/.env` (archivo no versionado).
- El chat se abre solo en <http://127.0.0.1:8765/>. La ventana de PowerShell debe quedar abierta mientras se usa; `Ctrl+C`
  lo cierra.
- Para probar, usar los tres botones de la bienvenida o las preguntas sugeridas del panel izquierdo. Debajo de cada respuesta,
  el programa dibuja los datos que devolvió la base y, en «Origen», el SQL exacto que ejecutó.
- **Cuota gratuita:** unas 500 llamadas al día a la API, alrededor de 250 preguntas, porque cada pregunta usa unas 2. La cuota
  se renueva todos los días a las 05:00, hora de Chile en verano. Abrir la página y el panel de KPI no gastan cuota.
- **Versión de terminal** (respaldo): `.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\agente.py`.

Detalle, seguridad y pruebas: `entregables/evaluacion_3/agente/README_AGENTE.md`.

## 6. Qué resultados esperar

- **Las cifras no van a ser las del informe.** El informe usa el corte del 05-12-2026; tu base tendrá los cortes de los días
  en que corra tu ETL, con los datos que el MINSAL publique esos días. Para comparar Qlik con SQL o con el chat, usa siempre tu
  propia base.
- **Con un solo corte,** los gráficos de evolución muestran un único punto. Se completan a medida que el ETL corre día a día
  (con Docker encendido).
- Las carpetas `entregables/evaluacion_3/evidencia/` muestran las salidas y capturas obtenidas en el computador original.
  Sirven para comparar formatos, no cifras.

## 7. Opcional

| Qué | Cómo | Detalle |
|---|---|---|
| Demostración con las vistas vacías y el ETL en vivo, en un entorno aislado (puertos 5434 y 8081) que no toca tu base | `powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 preparar`, luego `etl` y, al terminar, `limpiar` | `entregables/evaluacion_3/GUIA_DEMOSTRACION.md` |
| Probar el chat web sin clave ni cuota (modelo simulado y Chrome automatizado) | Instalar Playwright en el Python del sistema (`python -m pip install playwright`) y ejecutar `.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_chat_web.py` | `README_AGENTE.md` §5 |
| Probar las herramientas del agente contra tu base | `.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_agente.py` | `README_AGENTE.md` §5 |

## 8. Problemas frecuentes

| Síntoma | Solución |
|---|---|
| `.\.venv\Scripts\python.exe` no se reconoce | No estás en la carpeta del repositorio: `cd` a ella |
| `connection refused` o «No se pudo conectar a la base» | Docker Desktop está cerrado o PostgreSQL detenido: abrir Docker y `docker compose up -d` |
| `preparar_bi.py` falla porque no existen tablas o esquemas de la E2 | La primera carga de la E2 (paso 2) aún no termina: esperar a que los DAGs queden en verde y repetir |
| `password authentication failed for user "bi_lector"` en Qlik | Volver a copiar la contraseña del `.env` de la E3. Si se cambió, ejecutar de nuevo `preparar_bi.py` |
| `construir_app_qlik.py` no encuentra la app | La app debe llamarse exactamente `Farmacias Chile DAR` y Qlik Sense Desktop debe estar abierto. Si tu carpeta Documentos está en OneDrive (`OneDrive\Documents` o `OneDrive\Documentos`), verifica la ruta real con `[Environment]::GetFolderPath('MyDocuments')` y pásala con `--app "<ruta>\Farmacias Chile DAR.qvf"` o edita `APP_POR_DEFECTO` en la línea 39 de `entregables/evaluacion_3/scripts/construir_app_qlik.py` (ver §4.2) |
| Qlik pide iniciar sesión otra vez | Pasaron 30 días: iniciar sesión con la cuenta de Qlik |
| El chat dice «Falta la variable de entorno GEMINI_API_KEY» | Definirla en la **misma** ventana de PowerShell donde se ejecuta el chat |
| «El puerto 8765 está ocupado» | Otro chat ya está abierto; o usar `--puerto 8766` |
| Aviso de «cuota DIARIA» agotada en el chat | Esperar a las 05:00, o abrir el chat con otro modelo gratuito: `--modelo <id>` (la lista sale con `agente.py --listar-modelos`) |

## 9. Seguridad

- Los `.env` (el de la raíz y el de la E3) tienen contraseñas generadas en cada computador y **nunca** se suben a Git: están en
  `.gitignore`.
- Qlik y el agente usan solo `bi_lector`, que no puede leer las tablas de la E2 ni modificar nada.
- La clave de Gemini vive solo en la variable de entorno de la ventana de PowerShell.
