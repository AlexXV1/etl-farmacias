# Matriz de cumplimiento — Evaluación 3 INF-522

Relaciona cada requisito de `PAUTA_E3_INF-522_Dashboard_DAR.pdf` con lo **implementado** y su evidencia. Versión final,
al cierre de la Fase 8. Las rutas son relativas a `entregables/evaluacion_3/`, salvo que se indique otra cosa.

| Versión | Fecha | Cambio |
|---|---|---|
| Fase 0 | 2026-12-05 | Estado inicial, inferido del DDL, la evidencia y los logs (Docker detenido) |
| Fase 1 | 2026-12-05 | Base verificada en vivo (5 cortes, 77 pruebas en verde). Perfiles, fichas y diseño DAR en `DISENO_BI.md` |
| Fase 2 | 2026-12-05 | Esquema `bi` (10 vistas) y rol `bi_lector` creados y verificados (39 controles); Qlik Sense Desktop 15.25.6 autenticado |
| Fase 3 | 2026-12-05 | App Qlik DAR construida por script y verificada contra SQL (35 controles); rediseño visual; prueba de interacción y descarga |
| Fases 4–5 | 2026-12-05 | `HALLAZGOS.md` (3 hallazgos reproducibles); pruebas A–F; ensayo completo de la demostración en el entorno aislado |
| Fases 7–8 | 2026-12-05 | Informe (`.docx` + `.pdf`, 43 páginas), presentación (12 láminas, `.pptx` + `.pdf`), guía de exposición y búsqueda final de secretos |
| Fase 9 (opcional) | 2026-12-06 | Agente conversacional en `agente/` con la capa gratuita de Gemini: herramientas 31/31, ciclo simulado 20/20 y batería con el modelo 49/49. Chat web local probado con Chrome: 36/36. Informe regenerado con el Anexo B |

**Base:** commit `c776f30` + archivos sin versionar (nada se ha comprometido en Git).

**Estados**

| Estado | Significado |
|---|---|
| ✅ | Implementado y comprobado: hay evidencia verificable (código + ejecución, archivo o log) |
| 🟡 | Implementado, pero depende de una acción del equipo en la presentación |
| ❌ | No implementado |
| ⚪ | No aplicable o no depende del sistema |

---

## 1. Instrucciones generales

| ID | Requisito (pauta) | Implementación | Evidencia | Estado |
|---|---|---|---|---|
| G1 | Continuidad con la E2 usando los datos procesados en PostgreSQL | El esquema `bi` (10 vistas) expone las tablas de la E2 sin recalcular KPI. Hay 17 controles de consistencia y 25 de 25 KPI recalculados con la SQL de las fichas | `sql/01`–`03`, `evidencia/fase2_preparar_bi.txt`, `evidencia/fase5_kpis_sql.txt` | ✅ |
| G2 | Grupos de hasta 3 integrantes | La portada de la E2 y la de la E3 listan 5 integrantes | Portadas del informe y de la presentación | ⚪ Lo confirma el grupo (dato administrativo) |
| G3 | Solución BI funcional y demostrada | App «Farmacias Chile DAR»: 4 hojas, 52 objetos y 7 medidas maestras; recarga desde PostgreSQL; 35 controles en verde. La demostración se ensayó de punta a punta | `qlik/Farmacias Chile DAR.qvf`, `scripts/construir_app_qlik.py`, `evidencia/fase3_construir_app.txt`, `evidencia/fase5_demostracion.txt` | ✅ |
| G4 | Presentación obligatoria y preguntas individuales | Guía con guion por lámina, tiempos, justificación de Qlik, defensa del diseño y banco de preguntas por tema | `presentacion/GUIA_EXPOSICION.md` | 🟡 La exposición la hace el equipo |
| G5 | No usar dashboards construidos solo sobre archivos exportados a mano | Qlik lee solo PostgreSQL (`LIB CONNECT TO 'farmacias_bi'` → vistas `bi`); no hay CSV en el script de carga | `qlik/carga_farmacias.qvs`, `evidencia/fase3_construir_app.txt` [1] | ✅ |
| G6 | Sin credenciales en el código entregado | Las contraseñas están solo en `.env` no versionados y, cifradas, en la conexión de Qlik. Se buscaron los 7 secretos en las 2 apps y en 99 archivos de la E3 (los de Office también descomprimidos): ninguno | `scripts/buscar_secretos.py`, `evidencia/fase5_secretos.txt`, `.env.example` | ✅ |
| G7 | No usar Power BI | No hay archivos ni dependencias de Power BI; la herramienta es Qlik Sense | Inspección de archivos | ✅ |

## 2. Ítem 1 — Desarrollo del caso

### 2.1 Usuarios y necesidades (rúbrica: Usuarios y decisiones, 5 %)

| ID | Requisito | Implementación | Evidencia | Estado |
|---|---|---|---|---|
| U1 | Al menos 3 perfiles con rol organizacional y forma de consumo | 4 perfiles propuestos (P1 ejecutivo, P2 *power user*, P3 operativo, P4 técnico), declarados como propuesta | `DISENO_BI.md` §5; informe §4; lámina 3 | ✅ |
| U2 | Por perfil: decisiones, preguntas, frecuencia y nivel de detalle | Matriz de 12 necesidades y relación usuario–KPI–decisión | `DISENO_BI.md` §5–§6 y §9; informe §4.1–§4.2 | ✅ |

### 2.2 Definición de KPI (rúbrica: KPI, 10 %)

| ID | Requisito | Implementación | Evidencia | Estado |
|---|---|---|---|---|
| K1 | Entre 4 y 6 KPI sustentados en los datos de la E2 | 5 KPI (IND01–IND05) calculados en SQL, con valores en 5 cortes | `sql/06_indicadores.sql` (E2), `bi.v_kpi_valor`; informe §5.4 | ✅ |
| K2 | Ficha: nombre, objetivo, fórmula, fuentes, periodicidad, meta, responsable y decisión | Ficha de 16 campos por KPI, visible en la hoja «Fichas de KPI» (`bi.v_kpi_ficha`); las metas se declaran como umbrales propuestos | `DISENO_BI.md` §8; informe §5.3; hoja Fichas | ✅ |
| K3 | No incorporar indicadores sin justificación | Los 5 tienen objetivo y fundamento; se descartó un sexto KPI por no tener una meta defendible | `DISENO_BI.md` §7 | ✅ |
| K4 | KPI correctos y trazables | La SQL de verificación de cada ficha reproduce los 25 valores oficiales; las 5 tarjetas = SQL en valor, formato y color; 77 pruebas de la E2 en verde | `evidencia/fase5_kpis_sql.txt`, `evidencia/fase3_construir_app.txt` [3], `PRUEBAS_E3.md` | ✅ |

### 2.3 Diseño DAR (rúbrica: Estructura DAR, 15 %)

| ID | Requisito | Implementación | Evidencia | Estado |
|---|---|---|---|---|
| D1 | Dashboard: KPI, metas, tendencias y señales de desviación | 5 tarjetas (valor, meta, estado, brecha y variación respecto del corte anterior; color = `cumple_meta`), barras por región con el umbral de 50 % y evolución entre cortes | `evidencia/capturas/1_dashboard.png`; informe §9 | ✅ |
| D2 | Dashboard comprensible sin análisis técnico | Títulos en forma de pregunta, color acompañado de texto, corte y hora visibles, nota de umbrales propuestos | Captura; informe §9.1 | ✅ |
| A1 | Analysis: filtros, segmentaciones, comparaciones y análisis temporal | 9 filtros más el Corte; situación por región, región × corte, Pareto, tramos, establecimientos frente a turnos y comunas sin oferta. El filtro Región = Maule se probó | `evidencia/capturas/2_analysis.png`, `evidencia/fase3_interaccion.txt`; informe §10 | ✅ |
| A2 | Navegación comprensible desde el Dashboard | Pestañas idénticas en las 4 hojas (4 de 4 llevan a la hoja correcta), «Limpiar filtros» (2 de 2) y selecciones que se mantienen entre hojas | `evidencia/fase3_interaccion.txt`; informe §12.1 | ✅ |
| R1 | Reporting: tablas o registros que respalden los KPI | Cálculo de los KPI (numerador, denominador, meta y brecha), 9.039 registros de establecimiento, detalle por comuna, calidad del dato, frescura y 49 ejecuciones del ETL | `evidencia/capturas/3_reporting.png`; informe §11 | ✅ |
| R2 | Al menos una exportación o descarga | *Descargar como… → Datos* probado de punta a punta: `.xlsx` de 25 filas × 12 columnas | `evidencia/interaccion/calculo_kpi_descargado.xlsx`, `descarga_*.png`; informe §11.1 | ✅ |

### 2.4 Plataforma y conexión (rúbrica: Integración de datos, 5 %)

| ID | Requisito | Implementación | Evidencia | Estado |
|---|---|---|---|---|
| P1 | Elegir y justificar la herramienta BI (no Power BI) | Qlik Sense Desktop 15.25.6, con criterios y limitaciones aceptadas | `DISENO_BI.md` §3; informe §6; guía §3 | ✅ |
| P2 | Consumir PostgreSQL con conexión directa o actualización reproducible | Conexión directa `farmacias_bi` (conector PostgreSQL de Qlik, usuario `bi_lector` de solo lectura, 39 controles). 11 tablas cargadas con los mismos conteos que SQL | `README_CONEXION_BI.md`, `evidencia/fase5_seguridad_bi.txt`, `evidencia/fase3_construir_app.txt` [1] | ✅ |
| P3 | Documentar las consultas y transformaciones adicionales | SQL comentado (esquema, 10 vistas, permisos y hallazgos); contrato de datos; script de carga documentado | `sql/`, `DISENO_BI.md` §11, `qlik/README_APP_QLIK.md`; informe §8 | ✅ |
| P4 | Correo al docente si la herramienta no está en la lista sugerida | Qlik Sense está en la lista | Pauta, ítem 6 | ⚪ |

### 2.5 Experiencia de usuario y hallazgos (rúbrica: Interactividad y UX, 5 %)

| ID | Requisito | Implementación | Evidencia | Estado |
|---|---|---|---|---|
| X1 | Filtros relevantes, navegación consistente y visualizaciones adecuadas | Barra de filtros común, navegación uniforme, colores con significado fijo, formato chileno (73,04 %) y fichas dentro de la app | `REDISENO_VISUAL.md`, capturas; informe §12 | ✅ |
| X2 | Al menos 1 hallazgo real, con limitaciones y una decisión o acción | 3 hallazgos con datos reales, consulta SQL reproducible, objeto de Qlik equivalente, limitaciones, decisión y responsable | `HALLAZGOS.md`, `sql/04_consultas_hallazgos.sql`, `evidencia/fase4_consultas_hallazgos.txt`; informe §13; lámina 9 | ✅ |

## 3. Desafío opcional — Agente conversacional

| ID | Requisito | Situación | Estado |
|---|---|---|---|
| O1 | Agente con datos reales, 3 consultas verificables, origen explicado y sin credenciales | Aprobado el 06-12 e implementado en `agente/`. Usa la capa gratuita de la API de Google Gemini (`gemini-3.5-flash-lite`) y 7 consultas fijas de solo lectura sobre `bi.*` con `bi_lector`; el bloque «Origen» con el SQL exacto lo imprime el programa. Herramientas probadas sin el modelo: 31 de 31 en producción y el caso de vistas vacías en la base aislada (`evidencia/fase9_agente_herramientas.txt`). El ciclo del agente se probó con el SDK real y respuestas simuladas (herramientas, historial, cuota y errores). Batería de 12 preguntas con el modelo: **49 de 49 controles** (22 llamadas a la API), con las cifras adicionales revisadas también con SQL (`evidencia/fase9_agente.txt`). Descrito en el Anexo B del informe. Además tiene un chat web local (`agente/chat_web.py`, solo en `127.0.0.1`), donde el programa dibuja los datos de cada consulta bajo la respuesta. Se probó con Chrome automatizado y un modelo simulado: **36 de 36** (`evidencia/fase9_chat_web.txt`) | ✅ (opcional) |

## 4. Entregables

| ID | Entregable | Implementación | Ubicación | Estado |
|---|---|---|---|---|
| E1 | Informe PDF (problema, usuarios, fichas, herramienta, arquitectura, DAR, hallazgos, limitaciones y conclusiones) | 17 secciones, referencias y anexos A y B (agente); 47 páginas, 13 figuras y 31 tablas; capturas reales y diagramas | `informe/Informe_Evaluacion_3_INF522.docx` y `.pdf` | ✅ |
| E2 | Solución BI funcional + archivos de reproducción (proyecto, consultas, README, configuración sin secretos) | Copia de la app, script de carga, scripts de construcción y prueba, SQL, README, `.env.example` | `qlik/`, `sql/`, `scripts/`, `README.md`, `README_CONEXION_BI.md` | ✅ |
| E3 | Presentación de 8 a 12 láminas (PowerPoint o PDF) | 12 láminas con capturas reales y notas del orador | `presentacion/Presentacion_Evaluacion_3_INF522.pptx` y `.pdf`, `ESTRUCTURA_PRESENTACION.md` | ✅ |
| E4 | Exposición de 8–10 min con demostración y preguntas | Guion (≈ 9 min 30 s), guía de demostración y banco de preguntas | `presentacion/GUIA_EXPOSICION.md`, `GUIA_DEMOSTRACION.md` | 🟡 La realiza el equipo |
| E5 | Demostración del agente (si corresponde) | 3 preguntas verificables contra Qlik, mostradas después de la demostración obligatoria en el chat web (la terminal queda de respaldo) | `agente/README_AGENTE.md` §7; `presentacion/GUIA_EXPOSICION.md` | 🟡 (opcional) Listo; la muestra el equipo en la exposición |
| F1 | Entrega el 8 de diciembre a las 23:59 | Todo listo el 05-12 | — | ⚪ (plazo) |

## 5. Demostración obligatoria

| ID | Requisito | Implementación | Evidencia | Estado |
|---|---|---|---|---|
| DM1a | Ejecutar el ETL de la E2 en tiempo real | `demo.ps1 etl` lanza `etl_comunas` y `etl_minsal`; `calcular_indicadores` se dispara por Assets (64 s en el ensayo) | `evidencia/fase5_demostracion.txt` | ✅ |
| DM1b | Los KPI del BI se refrescan en el momento | La recarga de Qlik (4 s) muestra el corte nuevo; la verificación automática compara Qlik con SQL: TODO OK | `evidencia/fase5_demostracion.txt`, `evidencia/demo/2_despues_etl/` | ✅ |
| DM1c | Todas las vistas del BI vacías al comenzar | Entorno aislado (`farmacias_demo`, puertos 5434 y 8081) con base nueva: vistas de hechos en 0 filas y la app dice «Sin datos cargados». Producción intacta | `GUIA_DEMOSTRACION.md`, `evidencia/demo/1_antes_vacio/` | ✅ |
| DM2a | KPI elegido: decisión asociada y usuario | IND01: ficha con decisión, responsable (P1) y usuarios | Hoja Fichas; `GUIA_DEMOSTRACION.md` §5 | ✅ |
| DM2b | KPI elegido: fórmula y fuente | Fórmula, fuente y SQL de verificación en la ficha; trazabilidad de 216 / 345 = 62,61 % en el ensayo | `GUIA_DEMOSTRACION.md` §5 | ✅ |
| DM2c | Navegar Dashboard → Analysis → Reporting | Pestañas en las 4 hojas; la selección se mantiene | `evidencia/fase3_interaccion.txt` | ✅ |
| DM2d | Interpretar un hallazgo con acción recomendada | H2 (turnos de la RM) sobre los objetos de Analysis, con su decisión | `HALLAZGOS.md`; lámina 9; guía §2 | ✅ |

## 6. Resumen por criterio de la rúbrica

| Criterio | Peso | Estado | Respaldo principal |
|---|---:|---|---|
| Usuarios y decisiones | 5 % | ✅ | 4 perfiles con decisiones, frecuencia y vista (informe §4; lámina 3) |
| KPI | 10 % | ✅ | 5 KPI con ficha de 16 campos; 25 de 25 iguales a SQL (informe §5, §15) |
| Estructura DAR | 15 % | ✅ | Dashboard, Analysis y Reporting con capturas reales, más la hoja de fichas (informe §9–§11) |
| Interactividad y UX | 5 % | ✅ | Filtros, navegación y descarga probados en el navegador (informe §12) |
| Integración de datos | 5 % | ✅ | Conexión directa de solo lectura, 39 controles y demostración ensayada (informe §7, §8, §16) |
| Presentación grupal | 25 % | 🟡 | 12 láminas, guion y demostración ensayada; depende de la exposición |
| Preguntas individuales | 35 % | 🟡 | Banco de preguntas con respuestas basadas en la implementación; depende del dominio de cada integrante |
| **Total** | **100 %** | | |
| Agente (bonificación) | +1 punto | ✅ (opcional) | Implementado y probado: herramientas 31/31, ciclo 20/20, batería con el modelo 49/49 y chat web 36/36; falta mostrarlo en la exposición (`PROPUESTA_AGENTE.md`, `agente/`, Anexo B) |

## 7. Requisitos complementarios del plan de trabajo (`PROMPT_EVALUACION_3.md`, no de la pauta)

| Requisito | Estado | Ubicación |
|---|---|---|
| Usuario PostgreSQL de solo lectura para Qlik, con permisos limitados | ✅ `bi_lector` (39 controles) | `sql/03_permisos_bi.sql`, `evidencia/fase5_seguridad_bi.txt` |
| `.env.example` sin credenciales reales y conexión documentada | ✅ | `.env.example`, `README_CONEXION_BI.md` |
| `DISENO_BI.md`, `HALLAZGOS.md`, `GUIA_DEMOSTRACION.md`, `PRUEBAS_E3.md` | ✅ | Raíz de la E3 |
| Informe `.docx` + `.pdf`; presentación `.pptx` + `.pdf`; `GUIA_EXPOSICION.md`; `ESTRUCTURA_PRESENTACION.md` | ✅ | `informe/`, `presentacion/` |
| README específico de la E3 | ✅ | `README.md` |
| Separación E2 / E3 (sin mover ni modificar archivos de la E2) | ✅ Solo se crearon archivos nuevos en `entregables/evaluacion_3/`; las 77 pruebas de la E2 pasan con la capa `bi` instalada | `PRUEBAS_E3.md` |
| Demostración sin borrar producción | ✅ Proyecto Docker aparte; el entorno de la demo se elimina con `demo.ps1 limpiar` | `GUIA_DEMOSTRACION.md` §9 |
