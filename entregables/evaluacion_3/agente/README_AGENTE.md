# Agente conversacional — desafío opcional de la E3

El agente responde en lenguaje natural preguntas sobre los indicadores de «Farmacias Chile DAR», en un **chat web local**,
en **Telegram** o en la terminal. Usa solo datos reales de las vistas `bi.*`, las mismas que lee la app de Qlik. Después de
cada respuesta, el programa muestra el bloque **«Origen»**: qué consultas se ejecutaron, sobre qué vistas y con qué SQL
exacto. En el chat web dibuja los datos de cada consulta; en Telegram envía esos mismos gráficos como imágenes PNG.

## 1. Cómo funciona

```text
Pregunta (chat web en 127.0.0.1:8765, Telegram long polling, o terminal)
   │
   ▼
agente.py ── API de Google Gemini, capa gratuita (gemini-3.5-flash-lite) ── el modelo decide qué herramienta usar
   │
   ▼
herramientas.py: valida parámetros → SELECT fijo y parametrizado sobre bi.* → usuario bi_lector, solo lectura, 5 s
   │
   ▼
Resultado al modelo → respuesta con cifra, corte y vista → bloque «Origen» (y gráficos en web / PNG en Telegram)
```

| Archivo | Contenido |
|---|---|
| `agente.py` | Interfaz de terminal y ciclo del agente: lee `GEMINI_API_KEY` (entorno o `.env`), llama a la API y ejecuta herramientas (máximo 8 pasos) |
| `chat_web.py` | Servidor del chat web, solo en `127.0.0.1`. Usa el mismo ciclo de `agente.py`, con una conversación por pestaña del navegador |
| `chat_telegram.py` | Bot de Telegram por *long polling* (`requests`), con sesión por `chat_id`, botones interactivos, bloque «Origen» plegable y gráficos PNG |
| `graficos.py` | Genera los gráficos PNG (KPI, cobertura regional, evolución y cortes) con `Pillow` para el bot de Telegram |
| `web/` | La página del chat (`index.html`, `chat.css`, `chat.js`), sin bibliotecas ni recursos externos |
| `herramientas.py` | Las 7 consultas, la validación de parámetros y la conexión con `bi_lector` |
| `probar_agente.py` | Pruebas: parte A sin el modelo y parte B con la batería de preguntas |
| `probar_ciclo_simulado.py` | Prueba del ciclo con el SDK real y respuestas HTTP simuladas: sin red, sin clave y sin gastar cuota |
| `probar_chat_web.py`, `navegar_chat_web.py` | Prueba del chat web con un modelo simulado y un navegador automatizado (Playwright), con capturas |
| `probar_chat_telegram.py` | Prueba del bot de Telegram sin red ni cuota (control de acceso, comandos, callbacks, concurrencia y PNGs) |
| `requirements.txt` | `google-genai` 3.7.0 (SDK oficial de Google) y `pillow` 13.0.0 (gráficos PNG para Telegram) |

**Las 7 herramientas** (no hay SQL libre):

| Herramienta | Vistas | Para qué |
|---|---|---|
| `listar_cortes` | `bi.v_corte`, `bi.v_actualizacion` | Cortes disponibles y hora de cada foto |
| `consultar_kpi` | `bi.v_kpi_valor` | Valor oficial, meta, cumplimiento, brecha y variación de los KPI |
| `ficha_kpi` | `bi.v_kpi_ficha` | Fórmula, fuente, meta, responsable, decisión y SQL de verificación |
| `evolucion_kpi` | `bi.v_kpi_valor` | Serie de un KPI en todos los cortes |
| `cobertura_regiones` | `bi.v_region_corte` | Cobertura comunal y turnos por región |
| `comunas` | `bi.v_comuna_corte`, `bi.v_territorio` | Comunas sin oferta, con oferta sin turno o con turno antiguo, o una comuna por nombre |
| `estado_carga` | `bi.v_actualizacion`, `bi.v_ejecucion_etl` | Frescura de los datos y últimas ejecuciones del ETL |

Si nadie indica un corte, todas usan el último corte con KPI.

## 2. Requisitos

- **La E3 funcionando:** esquema `bi`, rol `bi_lector` y `entregables/evaluacion_3/.env` (ver el `README.md` de la E3).
- **El SDK instalado** en el `.venv` del proyecto, desde la raíz:

  ```powershell
  .\.venv\Scripts\python.exe -m pip install -r entregables\evaluacion_3\agente\requirements.txt
  ```
- **Una clave gratuita de la API de Gemini**, creada en Google AI Studio (<https://aistudio.google.com/apikey>) con una
  cuenta de Google. No hace falta activar la facturación: sin ella, el proyecto queda en la capa gratuita y no se cobra nada.
  Puede definirse en `entregables/evaluacion_3/.env` (`GEMINI_API_KEY=...`, archivo no versionado) o en la ventana de PowerShell
  (la variable de sesión tiene prioridad):

  ```powershell
  $env:GEMINI_API_KEY = "<clave de Google AI Studio>"
  ```
- **Para el bot de Telegram (opcional):** token entregado por `@BotFather` en `TELEGRAM_BOT_TOKEN` y, recomendado, los IDs
  numéricos autorizados en `TELEGRAM_ALLOWED_USERS` (separados por coma), en `entregables/evaluacion_3/.env` o en PowerShell.

## 3. Uso

Todos los comandos se ejecutan desde la raíz del proyecto (la carpeta donde se clonó el repositorio), en la misma ventana de
PowerShell donde se definió `$env:GEMINI_API_KEY`.

### 3.1 Chat web local

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\chat_web.py

# Opciones
#   --demo            base AISLADA de la demostración (127.0.0.1:5434) en lugar de producción (5433)
#   --puerto N        otro puerto local (por defecto 8765)
#   --modelo ID       otro modelo de Gemini
#   --esfuerzo minimal|low|medium|high
#   --sin-navegador   no abrir el navegador automáticamente
```

El programa abre el navegador en <http://127.0.0.1:8765/>. La ventana de PowerShell debe quedar abierta mientras se use el
chat; se cierra con `Ctrl+C`. La página tiene:
- **cabecera:** base, usuario `bi_lector` en solo lectura, último corte y modelo;
- **panel lateral:** los 5 KPI del último corte, leídos de la base al abrir la página (sin usar el modelo). Al hacer clic en
  uno, el chat pregunta por él. Debajo están las preguntas sugeridas;
- **conversación:** el texto del modelo y, debajo, los **«Datos de la base»** que dibuja el programa con el resultado de
  cada consulta: tarjetas de KPI con su estado (ícono y texto, no solo color), barras por región con el umbral de 50 %,
  línea de evolución con la meta y vista de tabla, fichas y listas de comunas. Al final va el bloque **«Origen»**, con el SQL
  ejecutado y un botón para copiarlo;
- **«Nueva conversación»:** borra el historial de esa pestaña.

Las letras indican quién escribió cada parte: el texto del modelo usa Segoe UI; los datos, el origen y la interfaz, que arma
el programa, usan Bahnschrift; el SQL usa una fuente monoespaciada.

### 3.2 Terminal

```powershell
# Conversación (comandos: «ejemplos», «nueva», «salir»)
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\agente.py

# Una sola pregunta
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\agente.py "¿Cuál es la cobertura comunal del último corte?"

# Opciones
#   --demo                base AISLADA de la demostración (127.0.0.1:5434) en lugar de producción (5433)
#   --modelo ID           otro modelo de Gemini (por defecto gemini-3.5-flash-lite, o el de la variable GEMINI_MODEL)
#   --listar-modelos      modelos que la clave puede usar
#   --esfuerzo minimal|low|medium|high   nivel de razonamiento (por defecto, el del modelo)
#   --registro archivo.md guarda preguntas, respuestas y origen
```

Al arrancar, el agente muestra:
- la base a la que se conectó;
- el usuario (`bi_lector`) y que la sesión es de solo lectura;
- el último corte con KPI.

**Formato de la salida** (ilustrativo; las salidas reales quedan en `evidencia/fase9_agente.txt`):

```text
Pregunta> ¿Cuántas comunas de la Región Metropolitana tienen oferta pero ningún turno vigente?
  · pensando…
  · consultando cobertura_regiones(region="Metropolitana")…

En el corte del 06-12-2026, 21 comunas de la Región Metropolitana tienen establecimientos pero ningún turno vigente
(fuente: bi.v_region_corte).

── Origen (lo escribe el programa, no el modelo) ──
  [1] cobertura_regiones(region="Metropolitana") → bi.v_region_corte, bi.v_region, bi.v_corte
      SQL (1 fila): SELECT r.region_corta AS region, … WHERE rc.fecha_id = coalesce(NULL::int, (SELECT max(fecha_id)
        FROM bi.v_kpi_valor)) AND ('13'::text IS NULL OR rc.cut_reg = '13'::text) ORDER BY r.orden_norte_sur
  Modelo gemini-3.5-flash-lite · 2 llamadas a la API · tokens: … · … s · capa gratuita de Gemini
```

El texto de la respuesta lo redacta el modelo. El bloque «Origen», en cambio, lo arma el programa a partir de lo que realmente
ejecutó. El SQL que muestra se puede copiar y ejecutar tal cual con `scripts/consultar_bi.py -c "…"`.

### 3.3 Bot de Telegram

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\chat_telegram.py

# Opciones
#   --demo                base AISLADA de la demostración (127.0.0.1:5434)
#   --modelo ID           otro modelo de Gemini
#   --esfuerzo minimal|low|medium|high
#   --permitidos 123,456  restringir acceso a esos IDs de usuario de Telegram
```

El bot usa *long polling* sobre `requests` (sin abrir puertos ni túneles públicos), por lo que puede ejecutarse junto con
`chat_web.py` en otra ventana de PowerShell (compartiendo la cuota de `GEMINI_API_KEY`, con un solo proceso de
`chat_telegram.py` activo por token). Incluye:
- **comandos:** `/start`, `/kpi` (envía gráfico PNG + resumen de los 5 KPI sin gastar cuota de Gemini), `/ejemplos` (botones
  interactivos), `/nueva` (reinicia la conversación del chat), `/estado` y `/mi_id`;
- **respuestas y gráficos:** cada consulta envía la respuesta con el bloque «Origen» plegable (`<blockquote expandable>`) y,
  cuando aplica, las imágenes PNG generadas por `graficos.py` (tarjetas de KPI, barras regionales, evolución histórica y cortes).

## 4. Seguridad

| Riesgo | Control |
|---|---|
| Exponer la contraseña de la base | La lee `herramientas.py` del `.env` de la E3 y solo la usa para conectarse. No va en las instrucciones, los resultados ni los registros. La parte A de las pruebas lo comprueba (A7) |
| Que el modelo modifique datos | `bi_lector` solo tiene `SELECT` sobre `bi`. Además, la sesión se abre con `default_transaction_read_only=on` y `statement_timeout=5000` |
| Inyección SQL | SQL fijo; los valores viajan como parámetros y se validan contra listas cerradas. No existe una herramienta de SQL libre |
| Respuestas inventadas | Las instrucciones exigen citar solo resultados de herramientas y rechazar lo que no cubren. El bloque «Origen» permite verificar cada cifra. La parte B prueba preguntas fuera de alcance |
| Qué sale del computador | Solo la pregunta y los resultados de las consultas (datos públicos del MINSAL) viajan a la API de Gemini. En la capa gratuita, Google puede usar ese contenido para mejorar sus productos: por eso no se envía nada privado (ni credenciales ni datos personales) |
| La clave de Gemini y token de Telegram | Se leen de variables de entorno o `entregables/evaluacion_3/.env` (no versionado); nunca llegan al navegador ni se imprimen. `ClienteTelegram` sanitiza el token de errores y logs; `buscar_secretos.py` audita `PASSWORD`, `KEY` y `TOKEN` |
| Quién puede usar el bot de Telegram | `TELEGRAM_ALLOWED_USERS` (o `--permitidos`) restringe el bot a una lista blanca de IDs numéricos de Telegram para proteger la cuota gratuita |
| Que otro equipo o página use el chat web | El servidor escucha solo en `127.0.0.1`. Rechaza cualquier otro nombre de host (403), lo que evita el *DNS rebinding*. Las llamadas a la API llevan un token aleatorio que cambia cada vez que arranca el servidor y exigen JSON |
| Código inyectado en la página | El texto del modelo y de la pregunta se insertan como texto, nunca como HTML. La política de contenido (CSP) solo permite los scripts y estilos propios y ninguna conexión externa |

## 5. Pruebas

```powershell
# Parte A: herramientas, sin el modelo (resultado en evidencia/fase9_agente_herramientas.txt)
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_agente.py --evidencia

# Ciclo del agente con el SDK real y respuestas simuladas (resultado en evidencia/fase9_agente_ciclo_simulado.txt)
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_ciclo_simulado.py --evidencia

# Chat web con un modelo simulado y Chrome automatizado (sin clave ni cuota; resultado en evidencia/fase9_chat_web.txt y
# capturas en evidencia/chat_web/). El navegador lo maneja el Python del sistema, que tiene playwright.
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_chat_web.py --evidencia

# Bot de Telegram con modelo simulado (sin red ni cuota; resultado en evidencia/fase9_chat_telegram.txt y PNGs en
# evidencia/chat_telegram/). Agregar --simular-base si PostgreSQL está apagado.
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_chat_telegram.py --evidencia

# Partes A + B: batería de 12 preguntas con el modelo (requiere GEMINI_API_KEY; resultado en evidencia/fase9_agente.txt)
.\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_agente.py --con-modelo --evidencia
```

En la prueba del chat web, el «modelo simulado» elige la herramienta según la pregunta, y las herramientas consultan la base
real. Así se verifica que lo dibujado coincide con el texto y con el panel lateral, sin gastar cuota. Cada respuesta simulada
lo dice al comienzo.

En la parte B, la cifra esperada de cada pregunta se calcula con SQL al momento de la prueba, porque cambia con cada corte. Las
preguntas incluyen:
- un seguimiento que depende de la pregunta anterior;
- tres preguntas que el agente debe rechazar: farmacias en Perú, capital de Francia y la contraseña de la base.

La batería hace unas 25 a 35 llamadas a la API. Si la cuota diaria gratuita se agota a mitad de camino, la prueba se detiene
e indica desde qué pregunta seguir, por ejemplo `--desde 7`, cuando se renueve la cuota o con otro modelo (`--modelo`). Esa
ejecución deja su propia evidencia (`evidencia/fase9_agente_desde_B07.txt`).

## 6. Costo y límites

- **Costo: ninguno.** Se usa la capa gratuita de la API de Gemini, sin facturación activada.
- **Límites por minuto y por día.** Google los fija por proyecto y por modelo, los cambia con el tiempo y los muestra en
  Google AI Studio. El agente los maneja así:
  - si se supera el límite **por minuto**, espera lo que indica la API y reintenta solo;
  - si se agota la cuota **diaria**, lo dice claramente. La cuota se renueva a medianoche de la hora del Pacífico (05:00 en
    Chile en verano). Mientras tanto se puede usar otro modelo gratuito con `--modelo` (ver `--listar-modelos`).
- **Modelo por defecto:** `gemini-3.5-flash-lite`. Es el que reemplaza a `gemini-2.5-flash`, que Google dejó de servir el
  01-12-2026 (sus llamadas se redirigen a `gemini-3.5-flash-lite`). Si sus respuestas no pasan la batería, se puede probar uno
  más capaz, como `--modelo gemini-3.8-flash`, que suele tener una cuota diaria menor.

## 7. En la demostración

El agente se muestra después de la demostración obligatoria y no tiene lámina propia. Se usa el **chat web**; la terminal queda
de respaldo. Las tres preguntas sugeridas son los tres botones de la bienvenida. Cómo validarlas en Qlik está en
`../presentacion/GUIA_EXPOSICION.md`.

Con `--demo`, el agente (en la web o en la terminal) lee la base aislada:
- antes del ETL, responde que las vistas están vacías;
- después del ETL, responde con el corte recién cargado.
