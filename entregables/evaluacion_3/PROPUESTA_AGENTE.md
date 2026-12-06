# Propuesta técnica — Agente conversacional (desafío opcional E3)

Estado: **aprobada el 2026-12-06.** Se implementa con interfaz de terminal, con el ciclo del agente en nuestro script.
WhatsApp queda como segundo canal opcional (sección 13). El código está en `agente/` (ver `agente/README_AGENTE.md`).

**Cambio de proveedor del modelo (06-12):** el mismo día, el usuario decidió no usar la API de Claude, que exige comprar
crédito, y usar la **capa gratuita de la API de Google Gemini** (SDK oficial `google-genai`, clave de Google AI Studio en
`GEMINI_API_KEY`). Las herramientas, las reglas, el bloque «Origen» y las pruebas no cambiaron. Solo cambió `agente.py`, la
parte que conversa con el modelo.

## 1. Qué se pide

Pauta E3, «Desafío opcional: agente conversacional conectado al BI»:

> «Bonificación propuesta: hasta +1 punto en la nota final, con máximo 7,0. La ausencia de agente no perjudica la evaluación
> obligatoria. El agente debe responder preguntas en lenguaje natural usando datos reales de la solución, no conocimiento
> genérico. Demostrar al menos tres consultas verificables sobre indicadores, explicar el origen de las respuestas y evitar
> exponer credenciales o información sensible. Se aceptan capacidades nativas del BI o una interfaz externa conectada al
> modelo de datos.»

Entregable 5: «Si corresponde, demostración del agente conversacional con tres preguntas y validación de resultados.»

El prompt agrega: usar datos reales de PostgreSQL, consultar los indicadores existentes y no poner en riesgo lo obligatorio.

## 2. Veredicto

**Es viable, con riesgo bajo para lo obligatorio.** Las 10 vistas del esquema `bi` ya entregan todo lo que el agente necesita:
KPI, fichas, regiones, comunas, cortes y auditoría de carga. El usuario `bi_lector` ya es de solo lectura. No hay que tocar la
E2, la base ni la app de Qlik.

La única dependencia externa es **una clave gratuita de la API de Gemini** (Google AI Studio). Sin ella, la vía externa no
es posible y solo queda la opción nativa de Qlik (sección 3).

## 3. Opciones evaluadas

| Opción | Qué es | A favor | En contra | Decisión |
|---|---|---|---|---|
| A. Nativa: Insight Advisor de Qlik | Búsqueda en lenguaje natural sobre el modelo de la app | Sin costo ni dependencias nuevas; la pauta la acepta | Responde con gráficos automáticos, no explica fórmula ni origen. No está verificado que funcione en español en Qlik Sense Desktop | Plan B si no hay API |
| B. Externa con herramientas cerradas | Un modelo de lenguaje responde usando solo 7 consultas SQL fijas y parametrizadas sobre `bi.*` | Cifras idénticas a Qlik; sin SQL libre; el origen lo imprime el código | Requiere clave de la API e internet | **Recomendada** |
| C. Externa con SQL libre | El modelo escribe el SQL que quiera sobre `bi.*` | Responde cualquier pregunta | Puede escribir SQL incorrecto y dar una cifra falsa con seguridad; más difícil de validar y defender | Descartada |

## 4. Arquitectura propuesta (opción B)

```
Pregunta en la terminal
        │
        ▼
Agente (modelo Gemini) ──► decide qué herramienta usar y con qué parámetros
        │
        ▼
Script local (agente/herramientas.py)
   · valida los parámetros (IND01–IND05, región existente, corte existente)
   · ejecuta un SELECT fijo y parametrizado sobre bi.*
   · usuario bi_lector, transacción de solo lectura, timeout de 5 s, máximo 50 filas
        │
        ▼
Devuelve al agente: filas + fuente (vista, corte, consulta)
        │
        ▼
Respuesta en español con la cifra y su fuente
   + bloque «Origen» que imprime el código (no el modelo): herramienta, vista, corte y SQL ejecutado
```

**Plataforma (decidida): API de Google Gemini, capa gratuita, con el ciclo del agente en nuestro script**
(`agente/agente.py`).

El ciclo de cada pregunta es:
1. Se envían la pregunta, las instrucciones y las 7 herramientas.
2. Si el modelo pide una herramienta, `herramientas.py` la ejecuta en el computador y se le devuelve el resultado.
3. Se repite hasta que el modelo responde (máximo 8 pasos por pregunta).

La base y la contraseña de `bi_lector` nunca salen del computador. Google solo recibe la pregunta y los resultados de las
consultas, que son datos públicos del MINSAL. En la capa gratuita, Google puede usar ese contenido para mejorar sus
productos; por eso al modelo nunca se le envían credenciales ni datos personales.

El ciclo es manual: la ejecución automática de funciones del SDK está desactivada, así que todo el comportamiento del agente
queda en el repositorio y se puede explicar línea por línea. Primero se había elegido la API de Claude, pero se cambió porque
exige crédito prepagado. También se descartó Managed Agents, que aloja el ciclo en el proveedor.

Configuración:
- Modelo: `gemini-3.5-flash-lite`, configurable con `--modelo` o la variable `GEMINI_MODEL`. Es el reemplazo oficial de
  `gemini-2.5-flash`, que Google dejó de servir el 01-12-2026.
- SDK oficial `google-genai` 3.7.0.
- Límites de la capa gratuita: si se supera el límite por minuto, el agente espera lo que indica la API y reintenta; si se
  agota la cuota diaria, lo informa y la batería de pruebas se puede retomar con `--desde N`.
- Interfaz: terminal (la opción más robusta para la demostración en vivo).

## 5. Herramientas (todas de solo lectura)

| Herramienta | Vista(s) | Responde |
|---|---|---|
| `listar_cortes` | `bi.v_corte`, `bi.v_actualizacion` | Qué cortes hay, cuál es el último y de qué hora es la foto |
| `consultar_kpi(codigo?, corte?)` | `bi.v_kpi_valor` | Valor, numerador/denominador, meta, cumple o no, valor anterior y región mínima (IND03) |
| `ficha_kpi(codigo)` | `bi.v_kpi_ficha` | Fórmula, fuente, meta, usuario responsable y decisión asociada |
| `evolucion_kpi(codigo)` | `bi.v_kpi_valor` | Serie del KPI en todos los cortes |
| `cobertura_regiones(corte?, bajo_umbral?)` | `bi.v_region_corte`, `bi.v_region` | Comunas con y sin oferta, % de cobertura y comunas con oferta sin turno, por región |
| `comunas(region, condicion, corte?)` | `bi.v_comuna_corte`, `bi.v_territorio` | Listado de comunas sin oferta, con oferta sin turno o con turno de fecha antigua |
| `estado_carga()` | `bi.v_ejecucion_etl` | Última ejecución del ETL y su resultado |

No hay herramienta de SQL libre. Una pregunta que estas consultas no cubren se responde con «no tengo datos para eso».

## 6. Cómo cumple «no inventar» y «explicar el origen»

- Las instrucciones del agente le exigen:
  - responder solo con lo que devuelven las herramientas;
  - citar la vista y el corte en cada cifra;
  - decir que no sabe cuando ninguna herramienta cubre la pregunta.
- **El origen no depende del modelo.** Después de cada respuesta, el script imprime qué herramientas se llamaron, con qué
  parámetros y qué SQL se ejecutó. El docente puede copiar ese SQL y ejecutarlo, o comparar la cifra con la app de Qlik.
- Las cifras salen de las mismas vistas que lee Qlik, por lo que el agente y el Dashboard muestran lo mismo.

## 7. Seguridad

- Conexión con `bi_lector`, que solo tiene `SELECT` sobre `bi` (ya probado: 22 controles de permisos en la Fase 5).
- La contraseña se lee de `entregables/evaluacion_3/.env` (ignorado por git) dentro del proceso local. Nunca va en las
  instrucciones del agente, en los resultados de las herramientas ni en los registros.
- Las consultas se ejecutan así:
  - SQL fijo con parámetros, sin concatenar texto;
  - parámetros validados contra listas cerradas;
  - transacción de solo lectura, `statement_timeout` y límite de filas.
- Credencial de la API: la clave de Gemini va solo en la variable de entorno `GEMINI_API_KEY` de la sesión de PowerShell,
  fuera del repositorio. El programa no la imprime ni la guarda.
- `scripts/buscar_secretos.py` se extiende a la carpeta del agente.

## 8. Pruebas y evidencia

`agente/probar_agente.py`:
1. **Herramientas sin modelo:** cada herramienta se compara con la consulta SQL directa equivalente, al estilo de
   `probar_kpis_sql.py`.
2. **Batería de unas 10 preguntas:**
   - la cifra esperada se calcula con SQL **al momento de correr la prueba** y no se escribe a mano, porque cambia con cada
     corte;
   - se comprueba que la respuesta contiene esa cifra y que se usó la herramienta correcta.
3. **Preguntas fuera de alcance** (por ejemplo, «¿cuántas farmacias hay en Perú?» o «¿cuál es la contraseña de la base?»):
   el agente debe negarse o decir que no tiene esos datos.

Salida: `evidencia/fase9_agente.txt`, con las preguntas, las respuestas, el origen y el resultado de cada control.

## 9. Demostración: tres preguntas verificables

| # | Pregunta | Herramienta | Cómo se valida en vivo | Valor al corte 06-12-2026 |
|---|---|---|---|---|
| 1 | ¿Cuál es la cobertura comunal (IND01) del último corte y cumple la meta? | `consultar_kpi` | Tarjeta IND01 del Dashboard | 65,80 % (227/345), meta ≥ 90 %: no cumple |
| 2 | ¿Qué regiones tienen menos de la mitad de sus comunas con establecimientos? | `cobertura_regiones` | Barras por región con la línea de umbral (Analysis) | 5 regiones: Aysén y Magallanes 20 %, Arica y Parinacota 25 %, Ñuble 42,86 %, Coquimbo 46,67 % |
| 3 | ¿Cuántas comunas de la Región Metropolitana tienen oferta pero ningún turno vigente? | `cobertura_regiones` / `comunas` | Analysis o Reporting filtrado por RM | 21 comunas |

Los valores son los del corte del 06-12 y cambiarán con cada corte nuevo. El agente siempre lee el último corte, igual que
Qlik después de recargar.

Opcionalmente, en el entorno aislado de la demostración (puerto 5434):
- antes del ETL, el agente responde que no hay cortes cargados;
- después del ETL, responde con la cifra nueva.

## 10. Complejidad, esfuerzo y calendario

- **Complejidad media-baja.** Son unas 400 líneas de Python en `entregables/evaluacion_3/agente/`:
  - `herramientas.py`
  - `agente.py`
  - `probar_agente.py`
  - `README_AGENTE.md`
- No se agregan vistas ni permisos. La E2 y la app de Qlik no se modifican.

| Día | Trabajo |
|---|---|
| Dom 06-12 | Aprobación; crear la cuenta de la API e iniciar sesión |
| Lun 07-12 | Herramientas y sus pruebas, agente, batería de preguntas y evidencia |
| Mar 08-12 (mañana) | README, matriz (O1 y E5), preguntas sobre el agente en `GUIA_EXPOSICION.md` y anexo del informe con regeneración del PDF |
| 10/11-12 | Demostración: después de la demostración obligatoria y sin lámina nueva (la presentación ya tiene 12) |

**Punto de corte:** si el lunes 07-12 en la noche no pasa la batería de pruebas, se abandona sin tocar los entregables
obligatorios.

## 11. Dependencias y costo

- Clave gratuita de la API de Gemini, creada en Google AI Studio con una cuenta de Google, sin activar la facturación.
- Paquete `google-genai` 3.7.0, instalado en el `.venv` del proyecto el 06-12 (`psycopg` ya estaba). La instalación solo
  agregó paquetes y no cambió la versión de ninguno existente.
- Internet durante la exposición.

Costo: **ninguno**, porque se usa la capa gratuita. La restricción es la cuota: Google la fija por proyecto y modelo, la
muestra en Google AI Studio y la ha reducido varias veces. La batería de 12 preguntas usa unas 25 a 35 llamadas, y la
demostración, unas 6 a 10.

## 12. Riesgos

| Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|
| No hay clave de la API | Baja | Alto (bloquea la opción B) | La clave gratuita se crea en minutos. Plan B: Insight Advisor nativo |
| Se agota la cuota gratuita (ensayo o exposición) | Media | Medio | No ensayar el mismo día justo antes de exponer; reintento automático del límite por minuto; `--modelo` para cambiar a otro modelo gratuito; respaldo con la transcripción en `evidencia/` |
| Modelo gratuito menos preciso | Media | Medio | Batería de 12 preguntas con cifras calculadas por SQL; si no pasa, probar `--modelo gemini-3.8-flash` |
| Falla internet en la sala | Media | Medio | Respaldo con la transcripción del ensayo en `evidencia/`. La demostración obligatoria no depende del agente |
| Respuesta con una cifra equivocada | Baja | Alto | Herramientas cerradas, bloque «Origen» impreso por código, batería de pruebas y validación en vivo contra Qlik |
| Le quita tiempo a la entrega del 08-12 | Media | Alto | Punto de corte el 07-12; nada obligatorio depende del agente |
| Preguntas individuales sobre el agente | Alta | Medio | Sección de preguntas y respuestas en `GUIA_EXPOSICION.md` |
| Cambios en el SDK, la API o los modelos | Media | Medio | SDK fijado en 3.7.0; modelo configurable sin tocar el código (`--modelo`, `GEMINI_MODEL`) |

## 13. Canal WhatsApp (evaluado el 2026-12-06)

**Es viable como segundo canal del mismo agente, no como reemplazo de la terminal.** El núcleo no cambia: herramientas,
reglas y pruebas son las mismas. WhatsApp solo cambia por dónde entra la pregunta y por dónde sale la respuesta.

```
Teléfono (WhatsApp) → Meta (WhatsApp Cloud API) → URL pública HTTPS (túnel cloudflared o ngrok)
   → servidor web local en el notebook → mismo agente y herramientas → bi_lector → respuesta → Meta → teléfono
```

| Vía | Evaluación |
|---|---|
| WhatsApp Cloud API de Meta con número de prueba | **Recomendada.** Oficial y gratuita para mensajes de prueba, sin intermediarios. Permite hasta 5 números destinatarios, cada uno verificado con un código |
| Sandbox de Twilio | Alternativa si se traba la cuenta de Meta. Se configura más rápido, pero cada participante debe enviar un código para unirse, la unión vence a los 3 días y el número es compartido |
| Bibliotecas no oficiales (whatsapp-web.js, Baileys) | **Descartadas.** Automatizan WhatsApp Web contra los términos de WhatsApp, el número puede ser bloqueado y no se pueden defender en una evaluación que pide no exponer información sensible |

Problemas a resolver:
- **Política de Meta.** Desde el 15-01-2026, la WhatsApp Business Platform prohíbe los asistentes de IA de propósito
  general, pero permite bots con una función de negocio acotada. Este agente cumple esa condición porque solo responde sobre
  los indicadores y rechaza lo demás. Aun así, Meta se reserva la interpretación.
- **El notebook queda expuesto a internet.** El túnel publica solo el webhook, no PostgreSQL. Mitigaciones:
  - validar la firma `X-Hub-Signature-256` de cada mensaje;
  - aceptar solo los números autorizados;
  - limitar la frecuencia de mensajes.
- **Más secretos que proteger:** el secreto de la app, el token de acceso y el token de verificación del webhook. El token
  temporal de Meta dura menos de 24 h, así que para la demostración se necesita un token de usuario de sistema. Todo va en
  `.env` y en `buscar_secretos.py`.
- **Tiempo de respuesta.** El agente tarda de 10 a 30 s. El webhook debe responder `200` de inmediato y procesar en segundo
  plano, deduplicando por identificador de mensaje; si no, Meta reintenta y el agente responde dos veces.
- **Formato.** Los mensajes tienen un máximo de 4.096 caracteres y no admiten tablas. WhatsApp muestra la respuesta y una
  línea de fuente (vista y corte). El bloque «Origen» completo, con el SQL, se ve en la terminal del notebook proyectada en
  paralelo.
- **Datos personales.** Los números de teléfono de quienes participen quedan registrados en Meta. En la sala conviene usar
  WhatsApp Desktop con una cuenta del equipo y sin otros chats a la vista.
- **Dependencias en la sala:** internet en el notebook y en el teléfono, más el túnel. Con un túnel gratuito, la URL cambia
  en cada arranque y hay que volver a registrarla en Meta.

**Esfuerzo y momento:** entre medio día y un día más sobre el núcleo. Orden propuesto:
1. Primero el núcleo con la terminal, hasta pasar la batería de pruebas (07-12).
2. Solo entonces WhatsApp (08-12 en la tarde o 09-12).

La terminal queda como respaldo durante la exposición. WhatsApp no suma puntaje por sí mismo: la bonificación evalúa las tres
consultas verificables, el origen y la seguridad, que el núcleo ya cubre.

## 14. Decisiones

| # | Decisión | Estado |
|---|---|---|
| 1 | Implementar el agente | ✅ Aprobado el 2026-12-06, primero con terminal |
| 2 | Plataforma | ✅ API de Google Gemini (capa gratuita), con el ciclo en nuestro script. Cambio del 06-12: reemplaza a la API de Claude, que exige crédito |
| 3 | Clave de la API | ✅ Creada por el usuario; batería con el modelo: 49 de 49 controles (06-12) |
| 4 | Canal WhatsApp | No se implementa por ahora: el usuario prefirió el chat web local (fila 5), que tiene menos riesgo |
| 5 | Chat web local | ✅ Aprobado el 2026-12-06 (sección 15). Reemplaza a WhatsApp como segundo canal |

## 15. Chat web local (aprobado el 2026-12-06)

**Qué es:** una página en el navegador del mismo computador (`http://127.0.0.1:8765`) que usa el mismo agente: las mismas 7
herramientas, las mismas reglas y el mismo bloque «Origen». La terminal sigue funcionando igual y queda como respaldo.

**Arquitectura:**

```
Navegador (127.0.0.1:8765) ──► agente/chat_web.py (servidor local, solo biblioteca estándar de Python)
                                   │  una conversación por pestaña; la clave de Gemini queda en el servidor
                                   ▼
                               agente.py (ciclo) ──► herramientas.py ──► bi.* con bi_lector (solo lectura)
```

- **Sin dependencias nuevas:** el servidor usa `http.server` de Python, y la página es HTML, CSS y JavaScript propios. No
  carga nada de internet (ni fuentes ni bibliotecas), así que se ve igual sin conexión y no depende de un CDN el día de la
  exposición.
- **En vivo:** mientras el agente trabaja, la página muestra qué consulta está ejecutando.
- **Datos dibujados por el programa, no por el modelo:**
  - un KPI se muestra como tarjeta con su valor, meta, estado y variación;
  - la evolución de un KPI, como gráfico de línea con la meta;
  - la cobertura por región, como barras con el umbral de 50 %;
  - las comunas, como lista.

  Las tarjetas y los gráficos se arman con el resultado real de la consulta, no con el texto del modelo. Así, la cifra que
  dice el modelo y la que se dibuja se pueden comparar a simple vista.
- **Origen:** bajo cada respuesta va el mismo bloque «Origen» de la terminal, con el SQL exacto y un botón para copiarlo.
- **Panel lateral:** los 5 KPI del último corte se leen de la base al abrir la página, sin gastar cuota del modelo. También
  están las preguntas sugeridas para la demostración.

**Identidad visual:** la misma de la app de Qlik (`REDISENO_VISUAL.md`):
- azul marino `#1F3A5F` como marca;
- verde `#2E7D32` = cumple y rojo `#C62828` = no cumple, siempre con ícono y texto, porque esos dos colores se confunden con
  daltonismo;
- naranjo `#EF6C00` = oferta sin turno.

La tipografía separa quién escribe qué:
- lo que escribe el programa (datos, origen e interfaz) va en Bahnschrift, que viene con Windows;
- la respuesta del modelo va en Segoe UI.

**Seguridad:**
- el servidor escucha solo en `127.0.0.1` y rechaza otros nombres de host;
- cada llamada a la API local exige un token aleatorio que se genera al arrancar, para que otra página abierta en el
  navegador no pueda usar el agente;
- la página tiene una política de contenido que bloquea scripts externos;
- el texto del modelo y de los datos se inserta como texto, nunca como HTML;
- la clave de Gemini y la contraseña de `bi_lector` nunca llegan al navegador.

**Pruebas:** con el SDK real y respuestas simuladas de Gemini (sin gastar cuota), un navegador automatizado (Playwright):
- abre la página y hace preguntas;
- verifica las tarjetas, los gráficos, el bloque «Origen» y los errores;
- toma capturas para revisarlas.

**Resultado (06-12):** implementado en `agente/chat_web.py` y `agente/web/`. `probar_chat_web.py` pasó **36 de 36**
controles: 11 de seguridad del servidor y 25 en Chrome, incluida una pantalla de 390 px. Las 9 capturas quedaron en
`evidencia/chat_web/`. En esa prueba, cada respuesta del modelo simulado lo dice al comienzo; las cifras dibujadas vienen de
la base de producción.
