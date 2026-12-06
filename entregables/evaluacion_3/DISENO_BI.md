# Fase 1 — Diseño de la solución BI (Evaluación 3, INF-522)

**Fecha:** 2026-12-05. **Estado:** diseño para revisar antes de la Fase 2. No implementa nada.
**Base de datos verificada en vivo** el 2026-12-05 a las 17:35 (solo lectura): PostgreSQL 16.15, 5 esquemas, 16 objetos y la
función `mart.calcular_indicadores`. Pruebas de la E2: **77 passed**.

Decisiones aprobadas en la Fase 0: Qlik Sense Desktop autenticado con la prueba de Qlik Cloud, esquema `bi` de solo vistas,
rol `bi_lector` de solo lectura, demostración en un entorno aislado y los 5 KPIs de la E2. El agente conversacional se
evalúa al final.

---

## 1. Datos disponibles (comprobados en la base)

| Corte | Día | Hora de la foto (Chile) | Establecimientos | Turnos publicados / vigentes | Comunas con oferta |
|---|---|---|---|---|---|
| 2026-11-01 | domingo | 23:32 | 814 | 176 / 107 | 175 |
| 2026-11-02 | lunes | locales 00:05 · turnos 12:30 | 2.217 | 333 / 264 | 277 |
| 2026-11-03 | martes | 21:08 | 2.113 | 225 / 156 | 247 |
| 2026-11-11 | miércoles | 22:17 (turnos 22:37) | 2.085 | 204 / 135 | 239 |
| 2026-12-05 | sábado | 17:39 | 1.810 | 304 / 235 | 252 |

- El 2026-12-05 se cargó al encender Airflow (aprobado): `etl_comunas` + `etl_minsal` y luego `calcular_indicadores`, que se disparó
  solo. Todo terminó en `exito` entre las 17:38 y las 17:39.
- Si el equipo está encendido a las 08:00, cada día hasta la presentación agregará un corte.
- Calidad: 0 establecimientos sin comuna en los 5 cortes. Hay 127 sin coordenada utilizable en los cortes hábiles y
  **los mismos 69 turnos con fecha antigua se repiten en todos los cortes**.

> **Regla de lectura que el BI debe mostrar:** son **cortes**, no una serie diaria. Tienen días de la semana y horas
> distintas, y el listado general cambia mucho según el día (656 el domingo, 1.546 el sábado y ~1.925 en días hábiles).
> Se comparan cortes; no se afirman tendencias.

---

## 2. Arquitectura propuesta

```text
 ┌─────────────── E2 (no se modifica) ───────────────┐   ┌──────────────── E3 (nuevo) ─────────────────┐
 APIs MINSAL + DPA ─► ETL Python ─► Airflow 3.3.2 ─► PostgreSQL 16 "farmacias"
                                                      raw · staging · dw · mart · audit
                                                                    │ (solo lectura, vía vistas)
                                                                    ▼
                                                      esquema bi: 10 vistas ─ rol bi_lector ──► Qlik Sense Desktop
                                                                              127.0.0.1:5433     app "Farmacias Chile — DAR" (.qvf)
                                                                                                  Dashboard · Analysis · Reporting
                                                                                                  └─► Descargar → Datos (Excel)
```

| Capa | Componente | Responsabilidad | Origen |
|---|---|---|---|
| Fuentes | MINSAL Farmanet, DPA (MOP / Subpesca) | Datos públicos por API | E2 |
| Integración | ETL Python + Airflow | Extraer, transformar, cargar y calcular KPIs | E2 |
| Almacenamiento | `raw`, `staging`, `dw`, `mart`, `audit` | Modelo estrella, KPIs y auditoría | E2 |
| **Contrato BI** | Esquema `bi` (solo vistas) | Exponer a Qlik lo necesario, con nombres claros y sin recalcular KPIs | **E3** |
| **Seguridad** | Rol `bi_lector` | Lectura de `bi` y nada más | **E3** |
| **Presentación** | App Qlik Sense (`.qvf`) + script de carga versionado (`.qvs`) | Dashboard, Analysis y Reporting; exportación | **E3** |

**Principios:**
1. Los KPIs se calculan **solo** en `mart.calcular_indicadores`. Qlik muestra `valor`, `numerador`, `denominador` y `cumple_meta`.
   Si Qlik calcula algo propio (p. ej. la cobertura de una región), se documenta su equivalencia SQL y se prueba en la Fase 5.
2. Qlik lee **siempre desde PostgreSQL**, nunca desde los CSV de `evidence/`.
3. Las vistas `bi` son de solo lectura y dependen de `mart`/`dw`/`staging`/`raw`, sin modificarlos. `aplicar_ddl` de la E2 no
   las toca, porque no están en `DDL_FILES`.
4. Ninguna credencial en el SQL, el script de Qlik ni la documentación.

---

## 3. Justificación de Qlik Sense

| Criterio | Cómo lo cumple Qlik Sense (edición Desktop) |
|---|---|
| Permitido por la pauta | Está en la lista sugerida (ítem 6), así que no requiere correo al docente |
| Conexión directa a PostgreSQL | Conector PostgreSQL del ODBC Connector Package integrado; plan B: psqlODBC 13.02, ya instalado |
| Reproducible | Script de carga como texto versionado + vistas SQL + README. Cualquier persona con Qlik Sense recrea la conexión y recarga |
| Estructura DAR | Hojas separadas, botones de navegación y selecciones globales que se mantienen al pasar de una hoja a otra (motor asociativo): los filtros son coherentes en las tres vistas |
| Exploración (Analysis) | El motor asociativo muestra lo seleccionado, lo asociado y lo excluido; sirve para "investigar causas" |
| Exportación (Reporting) | *Descargar → Datos* de cualquier tabla, a Excel |
| Seguridad de los datos | Desktop corre localmente: los datos no salen del equipo y PostgreSQL sigue publicado solo en `127.0.0.1` |
| Costo | Sin costo durante la prueba de 30 días, que cubre el período de entrega y presentación |

**Limitaciones aceptadas** (se declaran en el informe): requiere una cuenta Qlik, con reautenticación cada 30 días. La recarga
es **manual** (*Cargar datos* en el editor de carga, o el script `construir_app_qlik.py --etapas carga`). Desktop no programa recargas ni publica
apps. Quien revise necesita su propia instalación de Qlik Sense para abrir el `.qvf`.

---

## 4. Contexto y problema de gestión

**Problema:** el acceso a medicamentos depende de que exista oferta farmacéutica en el territorio y de que haya farmacias de
turno publicadas. Farmanet publica, sin historial, los establecimientos y turnos del momento. La E2 convirtió esas fotos en
cortes comparables por comuna y región. **La E3 los vuelve un producto de consulta** para quienes deben priorizar territorios,
revisar la publicación de turnos y asegurar la calidad de la información.

**Pregunta de gestión (heredada de la E2):** *¿cómo se distribuyen entre las comunas de Chile los establecimientos
farmacéuticos publicados en Farmanet, qué comunas no tienen ninguno y cuántas tienen una farmacia de turno publicada para el día?*

---

## 5. Perfiles de usuario

> **Son perfiles propuestos para la solución BI, no requisitos levantados con esas instituciones.** Se basan en los usuarios
> que el informe E2 (§6.1) ya identificaba como propuesta: autoridad sanitaria, municipios y equipos de análisis.

### P1 — Jefatura de política de acceso a medicamentos (nivel central) · *Ejecutivo*

| Atributo | Descripción |
|---|---|
| Rol organizacional | Jefatura de un área de nivel central de la autoridad sanitaria encargada del acceso a medicamentos |
| Objetivo | Conocer en minutos el estado nacional de la cobertura farmacéutica publicada y decidir dónde focalizar |
| Decisiones | (1) Qué regiones priorizar para revisión o intervención. (2) Si la concentración territorial justifica medidas de distribución. (3) Si una desviación se escala a la región respectiva |
| Preguntas | ¿Qué % de comunas tiene al menos un establecimiento publicado? ¿Cuánto se concentra la oferta? ¿Qué región está peor? ¿Cambió respecto del corte anterior? ¿Son confiables los datos de hoy? |
| Información | Los 5 KPIs con meta, estado y brecha; cobertura por región; fecha y hora de los datos |
| Frecuencia | Semanal, o ante una alerta |
| Nivel de detalle | Agregado nacional y regional |
| Vistas DAR | **Dashboard** (principal); Analysis (ocasional) |

### P2 — Analista regional de salud (Secretaría Regional Ministerial) · *Power User*

| Atributo | Descripción |
|---|---|
| Rol organizacional | Analista de un equipo regional que revisa la oferta y la publicación de turnos de su región |
| Objetivo | Investigar las causas de las desviaciones y preparar la información para P1 |
| Decisiones | (1) Qué comunas revisar (¿falta registro o falta oferta?). (2) En qué comunas pedir que se verifique o corrija la publicación de turnos. (3) Si un problema es puntual o se repite en varios cortes |
| Preguntas | ¿Qué comunas de mi región no tienen establecimientos publicados? ¿Cuáles tienen oferta pero ningún turno vigente? ¿Se repite en varios cortes? ¿Cómo se compara mi región con las demás? ¿Qué comunas concentran la oferta? |
| Información | Agregados por comuna y región por corte; estado del turno; tipo de establecimiento; día de la semana |
| Frecuencia | Diaria o semanal |
| Nivel de detalle | Comuna, con acceso al establecimiento |
| Vistas DAR | **Analysis** (principal); Dashboard; Reporting |

### P3 — Encargado/a de salud municipal · *Usuario operativo / visualizador*

| Atributo | Descripción |
|---|---|
| Rol organizacional | Funcionario/a municipal que atiende consultas sobre farmacias y turnos de su comuna |
| Objetivo | Verificar qué información aparece publicada para su comuna y disponer de un listado utilizable |
| Decisiones | (1) Reportar errores u omisiones de la publicación (dirección, turno, establecimiento ausente). (2) Coordinar con las farmacias locales. (3) Difundir el turno vigente |
| Preguntas | ¿Qué establecimientos de mi comuna aparecen en el corte? ¿Cuál está de turno? ¿Hay turnos con fecha vencida? ¿Faltan datos (coordenada, teléfono)? |
| Información | Listado de establecimientos con dirección, teléfono, tipo, estado del turno y fecha de la fuente |
| Frecuencia | Según necesidad (diaria en temporada de alta demanda) |
| Nivel de detalle | Registro individual |
| Vistas DAR | **Reporting** (principal, con exportación a Excel) |

### P4 — Equipo de datos del proyecto · *Usuario operativo técnico* (complementario)

| Atributo | Descripción |
|---|---|
| Rol organizacional | Responsables del ETL (el equipo del proyecto) |
| Objetivo | Asegurar que los indicadores se publiquen con datos confiables y actualizados |
| Decisiones | (1) Si los indicadores del corte se pueden publicar. (2) Agregar un alias de comuna verificado y reprocesar desde raw. (3) Investigar una carga atrasada o fallida |
| Preguntas | ¿IND05 cumple? ¿Hay establecimientos sin comuna? ¿De qué hora es la foto y qué ejecución la cargó? ¿Cuántos registros no tienen coordenada? |
| Información | IND05, estados de calidad y auditoría de la carga |
| Frecuencia | Después de cada carga |
| Nivel de detalle | Registro y ejecución |
| Vistas DAR | Reporting (sección de calidad y trazabilidad); Dashboard (frescura de los datos) |

---

## 6. Matriz de necesidades

| # | Pregunta | Perfil | Indicador / dato | Visualización | Vista |
|---|---|---|---|---|---|
| N1 | ¿Qué proporción de comunas tiene oferta publicada? | P1 | IND01 | Tarjeta KPI con meta y brecha | Dashboard |
| N2 | ¿La oferta está concentrada en pocas comunas? | P1, P2 | IND02 | Tarjeta KPI; curva de concentración (Pareto) | Dashboard, Analysis |
| N3 | ¿Qué región tiene la menor cobertura comunal? | P1, P2 | IND03 + cobertura por región | Barras por región con línea de umbral | Dashboard, Analysis |
| N4 | ¿Las comunas con oferta tienen un turno publicado para el día? | P1, P2 | IND04 | Tarjeta KPI; barras apiladas por región | Dashboard, Analysis |
| N5 | ¿Puedo confiar en los datos territoriales de hoy? | P1, P4 | IND05 | Tarjeta KPI (control de calidad) | Dashboard |
| N6 | ¿Cambió el indicador respecto de los otros cortes? | P1, P2 | Los 5 KPIs por corte | Líneas por corte, rotuladas con el día | Dashboard, Analysis |
| N7 | ¿Qué comunas de mi región no tienen establecimientos y desde cuándo? | P2 | `n_establecimientos = 0` por corte | Tabla con el número de cortes en 0 | Analysis |
| N8 | ¿Qué comunas tienen oferta pero ningún turno vigente? | P2, P3 | `n_establecimientos > 0` y `n_turno_vigente = 0` | Barras por región + tabla de comunas | Analysis |
| N9 | ¿Qué establecimientos hay en mi comuna y cuál está de turno? | P3 | Detalle por establecimiento | Tabla con búsqueda y descarga | Reporting |
| N10 | ¿De dónde sale el número del KPI? | P1–P4 (y el docente) | Numerador, denominador, fórmula y fuente | Tabla de cálculo + ficha del KPI | Reporting, Fichas |
| N11 | ¿De cuándo son los datos y qué ejecución los cargó? | P4 | `raw.extraido_en`, `audit.etl_audit` | Texto de frescura + tabla de ejecuciones | Dashboard, Reporting |
| N12 | ¿Cuántos registros tienen problemas de calidad? | P4 | Estado de coordenada, correspondencia, turno con fecha antigua | Tabla resumen de calidad | Reporting |

---

## 7. Catálogo de KPIs

Se mantienen los **5 indicadores de la E2**: están calculados en SQL, tienen numerador y denominador auditables, se definieron
antes de cargar los datos y responden a decisiones distintas.

| Código | Nombre | Qué mide | Unidad | Meta (umbral propuesto) | Responsable |
|---|---|---|---|---|---|
| IND01 | Cobertura comunal | Extensión territorial de la oferta | % de comunas | ≥ 90 % | P1 |
| IND02 | Concentración en el 10 % de comunas | Distribución de la oferta | % de establecimientos | ≤ 50 % | P1 |
| IND03 | Cobertura comunal mínima entre regiones | Brecha de la región más rezagada | % de comunas de la región | ≥ 50 % | P1 (con P2) |
| IND04 | Cobertura diaria de turnos | Disponibilidad publicada de turnos | % de comunas con oferta | ≥ 80 % | P2 |
| IND05 | Correspondencia territorial válida | Calidad del cruce MINSAL–DPA | % de establecimientos | ≥ 98 % | P4 |

**No son redundantes.** IND01 es nacional e IND03 es el peor caso regional: un IND01 alto puede convivir con una región
rezagada. IND02 mide la distribución, no la presencia. IND04 mide turnos y no establecimientos. IND05 no es de gestión sanitaria:
es la **condición de validez** de IND01–IND04.

**No se agregan KPIs nuevos.** Se evaluó uno sobre turnos publicados con fecha vencida (69 en cada corte), pero no hay una base
para fijarle una meta responsable. Ese dato se muestra como **información de calidad** en el Reporting, no como KPI.

---

## 8. Fichas completas de los KPIs

**Elementos comunes a las 5 fichas**
- **Fuente de datos:** MINSAL Farmanet (`getLocales.php`, `getLocalesTurnos.php`) y la DPA con códigos CUT de SUBDERE, publicada por
  el servicio ArcGIS del MOP (respaldo: Subpesca). Se obtiene por API con el ETL de la E2.
- **Cálculo oficial:** `mart.calcular_indicadores(fecha)` (`sql/06_indicadores.sql`), que guarda el resultado en `mart.indicador_valor`.
  Qlik lo lee desde `bi.v_kpi_valor`.
- **Periodicidad:** se recalcula **en cada carga**. `etl_minsal` está programado a diario a las 08:00 y `calcular_indicadores` se
  dispara solo por Assets. La frecuencia real depende de que el equipo esté encendido (5 cortes a la fecha).
- **Meta:** **umbral analítico propuesto por el equipo** antes de cargar datos (`mart.indicador.meta_fundamento`). No hay una norma oficial.
- **Unidad:** porcentaje (%), con 2 decimales.
- Las **consultas de verificación** recalculan cada KPI desde las tablas de `mart`/`dw` con `:fid` = `AAAAMMDD`. Sirven para
  comprobar a mano que el valor coincide con el oficial (Fase 5); no reemplazan a la función.

### IND01 — Cobertura comunal de establecimientos registrados

| Campo | Contenido |
|---|---|
| 1. Nombre | Cobertura comunal de establecimientos registrados |
| 2. Objetivo | Identificar las comunas sin ningún establecimiento farmacéutico publicado, para priorizar su revisión |
| 3. Descripción | Porcentaje de las comunas vigentes de la DPA que tienen al menos un establecimiento observado en el corte (listado general o turno) |
| 4. Fórmula | IND01 = (comunas vigentes con n_establecimientos ≥ 1 / comunas vigentes) × 100 |
| 5. SQL de verificación | `SELECT count(*) FILTER (WHERE n_establecimientos > 0) AS num, count(*) AS den, round(100.0 * count(*) FILTER (WHERE n_establecimientos > 0) / count(*), 2) AS valor FROM mart.establecimientos_comuna WHERE fecha_id = :fid;` |
| 6. Tablas y columnas | `mart.establecimientos_comuna` (`n_establecimientos`, `cut_com`), construida con LEFT JOIN desde `dw.dim_territorio` (`vigente`) hacia `dw.fact_establecimiento_diario` |
| 7. Fuente | MINSAL (locales + turnos) + DPA |
| 8. Periodicidad | En cada carga (diaria programada) |
| 9. Meta | ≥ 90 % |
| 10. Justificación | Lo ideal es 100 %. El 90 % deja un margen de ~35 comunas para comunas rurales o insulares de baja población; bajo ese margen la falta de registro se trata como alerta territorial |
| 11. Responsable | P1 (consulta: P2) |
| 12. Decisión | Qué comunas sin oferta publicada se derivan a revisión regional, para distinguir registro incompleto de ausencia real de oferta |
| 13. Limitaciones | Depende del día: el listado general varía entre 656 (domingo) y ~1.925 (días hábiles), así que solo se comparan días equivalentes. "Sin establecimiento publicado" no prueba que falte oferta. El denominador depende del catálogo DPA consumido (345 comunas) |
| 14. Unidad | % de comunas |
| 15. Visualización | Tarjeta KPI (valor, meta, brecha en puntos porcentuales y estado) + barras de cobertura por región + tabla de comunas en 0 |

Valores: 50,72 % (01-11 dom) · 80,29 % (02-11 lun) · 71,59 % (03-11 mar) · 69,28 % (11-11 mié) · 73,04 % (05-12 sáb). No cumple en ningún corte.

### IND02 — Concentración en el 10 % de comunas con más establecimientos

| Campo | Contenido |
|---|---|
| 1. Nombre | Concentración en el 10 % de comunas con más establecimientos |
| 2. Objetivo | Medir si la oferta publicada se concentra en pocas comunas |
| 3. Descripción | Porcentaje de los establecimientos con comuna asignada que está en el decil superior de comunas (⌈10 % de 345⌉ = 35 comunas) |
| 4. Fórmula | IND02 = (Σ establecimientos de las ⌈0,10 × comunas vigentes⌉ comunas con más establecimientos / Σ establecimientos con comuna) × 100 |
| 5. SQL de verificación | `WITH c AS (SELECT n_establecimientos FROM mart.establecimientos_comuna WHERE fecha_id = :fid), top AS (SELECT n_establecimientos FROM c ORDER BY 1 DESC LIMIT (SELECT ceil(0.10 * count(*))::int FROM c)) SELECT (SELECT sum(n_establecimientos) FROM top) AS num, (SELECT sum(n_establecimientos) FROM c) AS den;` |
| 6. Tablas y columnas | `mart.establecimientos_comuna` (`n_establecimientos`, `ranking_nacional`) |
| 7. Fuente | MINSAL + DPA |
| 8. Periodicidad | En cada carga |
| 9. Meta | ≤ 50 % |
| 10. Justificación | Que un décimo de las comunas reúna más de la mitad de los establecimientos se interpreta como concentración alta |
| 11. Responsable | P1 |
| 12. Decisión | Si la distribución territorial amerita medidas de focalización o incentivo fuera de las comunas concentradas |
| 13. Limitaciones | El proyecto no tiene población por comuna, así que mide la concentración de establecimientos y no el acceso por habitante. Sensible al volumen del día. Los empates en el límite del decil no cambian la suma |
| 14. Unidad | % de establecimientos |
| 15. Visualización | Tarjeta KPI + curva de concentración (barras por comuna ordenadas con línea acumulada) |

Valores: 68,80 · 66,58 · 69,24 · 69,93 · 68,67 %. No cumple en ningún corte.

### IND03 — Cobertura comunal mínima entre regiones

| Campo | Contenido |
|---|---|
| 1. Nombre | Cobertura comunal mínima entre regiones |
| 2. Objetivo | Detectar la región con menor proporción de comunas con oferta |
| 3. Descripción | De las 16 regiones, el menor porcentaje de comunas con al menos un establecimiento (desempate por código de región) |
| 4. Fórmula | IND03 = min_r (comunas de r con ≥ 1 establecimiento / comunas de r) × 100 |
| 5. SQL de verificación | `SELECT region, comunas_con_establecimiento AS num, comunas_total AS den, pct_cobertura_comunal FROM mart.establecimientos_region WHERE fecha_id = :fid ORDER BY pct_cobertura_comunal, cut_reg LIMIT 1;` |
| 6. Tablas y columnas | `mart.establecimientos_region` (`comunas_con_establecimiento`, `comunas_total`, `pct_cobertura_comunal`) |
| 7. Fuente | MINSAL + DPA |
| 8. Periodicidad | En cada carga |
| 9. Meta | ≥ 50 % |
| 10. Justificación | Ninguna región debería tener más de la mitad de sus comunas sin establecimientos publicados |
| 11. Responsable | P1 (ejecución regional: P2) |
| 12. Decisión | Qué región se prioriza para revisión del registro o intervención |
| 13. Limitaciones | En regiones con pocas comunas, una comuna mueve el valor 10 puntos (Aysén y Magallanes tienen 10 comunas en el catálogo). Solo informa la peor región: el detalle está en Analysis |
| 14. Unidad | % de comunas de la región |
| 15. Visualización | Tarjeta KPI con el nombre de la región + barras de las 16 regiones ordenadas con línea en 50 % |

Valores: 9,52 % (Ñuble 2/21) · 20,00 % (Magallanes 2/10) · 20,00 % (Aysén 2/10) · 9,52 % (Ñuble 2/21) · 20,00 % (2/10). No cumple en ningún corte.

### IND04 — Cobertura diaria de turnos

| Campo | Contenido |
|---|---|
| 1. Nombre | Cobertura diaria de turnos |
| 2. Objetivo | Verificar en cuántas comunas con oferta hay al menos una farmacia de turno publicada para el día |
| 3. Descripción | Porcentaje de las comunas con al menos un establecimiento que tiene al menos un turno vigente (fecha del turno = fecha del corte) |
| 4. Fórmula | IND04 = (comunas con n_turno_vigente ≥ 1 / comunas con n_establecimientos ≥ 1) × 100 |
| 5. SQL de verificación | `SELECT count(*) FILTER (WHERE n_turno_vigente > 0) AS num, count(*) FILTER (WHERE n_establecimientos > 0) AS den FROM mart.establecimientos_comuna WHERE fecha_id = :fid;` |
| 6. Tablas y columnas | `mart.establecimientos_comuna` (`n_turno_vigente`, `n_establecimientos`); `turno_vigente` se origina en `staging.minsal_establecimiento` |
| 7. Fuente | MINSAL (`getLocalesTurnos`) + DPA |
| 8. Periodicidad | En cada carga (la hora de la foto importa) |
| 9. Meta | ≥ 80 % |
| 10. Justificación | Los turnos rotan entre comunas cercanas, así que no se exige 100 %. Bajo 80 % se considera baja disponibilidad publicada |
| 11. Responsable | P2 |
| 12. Decisión | En qué comunas solicitar la verificación o corrección de la publicación de turnos |
| 13. Limitaciones | Depende de la hora de extracción: una carga a las 00:05 dio 1,33 %, porque los turnos del día aún no estaban publicados. Excluye turnos con fecha vencida (69 por corte). No captura farmacias abiertas las 24 horas ni turnos compartidos entre comunas |
| 14. Unidad | % de comunas con oferta |
| 15. Visualización | Tarjeta KPI + barras apiladas por región (comunas con oferta con y sin turno vigente) + tabla de comunas sin turno |

Valores: 60,57 · 77,26 · 61,54 · 54,81 · 79,37 %. No cumple en ningún corte.

### IND05 — Correspondencia territorial válida

| Campo | Contenido |
|---|---|
| 1. Nombre | Correspondencia territorial válida |
| 2. Objetivo | Asegurar que IND01–IND04 se calculen sobre establecimientos correctamente asignados a su comuna |
| 3. Descripción | Porcentaje de los establecimientos observados con código CUT asignado (cruce exacto o por alias verificado) |
| 4. Fórmula | IND05 = (establecimientos con territorio_sk ≠ 0 / establecimientos observados) × 100 |
| 5. SQL de verificación | `SELECT count(*) FILTER (WHERE territorio_sk <> 0) AS num, count(*) AS den FROM dw.fact_establecimiento_diario WHERE fecha_id = :fid;` |
| 6. Tablas y columnas | `dw.fact_establecimiento_diario` (`territorio_sk`, `estado_correspondencia`) |
| 7. Fuente | MINSAL + DPA |
| 8. Periodicidad | En cada carga |
| 9. Meta | ≥ 98 % |
| 10. Justificación | Hasta un 2 % de registros sin comuna confiable no altera materialmente los conteos comunales |
| 11. Responsable | P4 |
| 12. Decisión | Si los indicadores del corte se pueden publicar, o si antes hay que verificar un alias nuevo y reprocesar desde raw |
| 13. Limitaciones | Mide la coincidencia de nombres y regiones, no la precisión geográfica de la dirección. Un nombre nuevo de comuna baja el valor hasta que se verifica (caso MARCHIGUE) |
| 14. Unidad | % de establecimientos |
| 15. Visualización | Tarjeta KPI como "control de calidad" + tabla de establecimientos sin correspondencia en el Reporting |

Valores: 100 % en los 5 cortes.

---

## 9. Relación entre usuarios, indicadores y decisiones

R = responsable de la decisión; C = consultado o usa el dato para investigar; I = informado.

| KPI | P1 Ejecutivo | P2 Analista regional | P3 Municipal | P4 Equipo de datos | Decisión principal |
|---|---|---|---|---|---|
| IND01 | R | C | I | I | Derivar a revisión las comunas sin oferta publicada |
| IND02 | R | C | — | — | Evaluar medidas de distribución territorial |
| IND03 | R | C (ejecuta en su región) | — | — | Priorizar la región rezagada |
| IND04 | I | R | C (difunde el turno) | — | Pedir verificación o corrección de turnos |
| IND05 | I | I | — | R | Publicar o retener los indicadores del corte |

---

## 10. Diseño DAR en Qlik Sense

### 10.1 Reglas de diseño comunes

- **Navegación:** barra superior en las tres hojas con botones *Dashboard · Analysis · Reporting · Fichas*. La hoja activa se
  marca con otro color.
- **Selecciones globales:** las del Analysis se mantienen en el Reporting (motor asociativo). Cada hoja tiene un botón *Limpiar filtros*.
- **Fecha de corte:** si no hay una seleccionada, los KPIs muestran **el último corte**. Si hay varias, el más reciente de la selección.
  El título indica siempre el corte usado: "Datos del sábado 05-12-2026, foto de las 17:39".
- **Los KPIs son nacionales:** las tarjetas ignoran los filtros territoriales y lo dicen en una nota. Así se evita leer el KPI nacional
  como si fuera regional.
- **Colores con significado fijo:** verde = cumple la meta; rojo = no cumple (según `cumple_meta` de PostgreSQL, que es la regla
  objetiva); gris = sin datos. Siempre acompañados de texto ("Cumple" / "No cumple"), no solo color. El azul neutro se reserva para
  datos sin meta.
- **Formato:** porcentajes con 2 decimales y coma decimal (`73,04 %`); brechas en puntos porcentuales (`−16,96 pp`); miles con punto
  (`1.810`); fechas `DD-MM-AAAA` con el día de la semana.
- **Textos:** títulos que formulan la pregunta que responde el gráfico; subtítulo con la unidad y la fuente.
- **Vacío controlado:** sin datos (base vacía en la demostración), cada objeto muestra "Sin datos cargados" en vez de un error.

### 10.2 Hoja 1 — Dashboard: "Cobertura farmacéutica: estado del último corte"

| # | Objeto Qlik | Contenido | Necesidad |
|---|---|---|---|
| D1 | Texto | Título; corte usado; hora de la foto; "Metas = umbrales analíticos propuestos"; fuente | N11 |
| D2 | 5 × KPI | Valor (%), meta, brecha en pp, estado con color + texto, variación respecto del corte anterior y su día. IND03 muestra el nombre de la región | N1–N5 |
| D3 | Gráfico de líneas | Evolución de los 5 KPIs por corte (eje 0–100 %), con etiqueta de fecha y día. Nota: "cortes no consecutivos" | N6 |
| D4 | Barras horizontales | Cobertura comunal por región en el corte, ordenada de menor a mayor, con línea de referencia del umbral de IND03 (50 %); color según cumpla | N3 |
| D5 | Botones | "Investigar en Analysis →", "Ver respaldo en Reporting →", "Ver fichas" y "Recargar datos" (si la acción de botón funciona en Desktop; si no, se usa el menú de Qlik) | Navegación, demo |

### 10.3 Hoja 2 — Analysis: "¿Dónde están las brechas y se repiten?"

| # | Objeto Qlik | Contenido | Necesidad |
|---|---|---|---|
| A1 | Panel de filtros | Corte (fecha y día), día de la semana, región, provincia, comuna, tipo de establecimiento, estado del turno (vigente / fecha antigua / sin turno), estado de la coordenada | Filtros reales |
| A2 | Barras + línea acumulada | Concentración: comunas ordenadas por número de establecimientos, con el % acumulado; marca de las 35 comunas del decil | N2 |
| A3 | Barras | Distribución de comunas por tramo de establecimientos (0, 1, 2–5, 6–20, más de 20) por corte | N7 |
| A4 | Barras apiladas | Por región: comunas con oferta **con** y **sin** turno vigente | N8 |
| A5 | Tabla con colores (región × corte) | % de cobertura comunal de cada región en cada corte (análisis temporal) | N6, N3 |
| A6 | Dispersión | Una burbuja por comuna: establecimientos (x) vs. turnos vigentes (y); resalta las comunas grandes sin turno | N8 |
| A7 | Tabla | Comunas sin establecimiento en el corte y **en cuántos de los cortes** estuvieron en 0 | N7 |
| A8 | Mapa (opcional) | Establecimientos con coordenada válida, coloreados por estado del turno. Indica cuántos quedan fuera. Requiere internet para el mapa base | N8, N9 |

### 10.4 Hoja 3 — Reporting: "Respaldo de los indicadores y descarga"

| # | Objeto Qlik | Contenido | Necesidad |
|---|---|---|---|
| R1 | Panel de filtros | Los mismos del Analysis (coherencia) | — |
| R2 | Tabla | **Establecimientos por corte:** fecha, día, `local_id`, nombre, tipo, dirección, teléfono, localidad, comuna (DPA), comuna según MINSAL, región, en listado general, en turnos, estado del turno, fecha de la fuente, correspondencia, estado de la coordenada, latitud, longitud, hora de extracción y `run_id` | N9, N10 |
| R3 | Tabla | **Cálculo de los KPIs:** corte, código, nombre, numerador, denominador, valor, meta, cumple y hora del cálculo | N10 |
| R4 | Tabla | **Detalle por comuna:** establecimientos, listado general, turnos publicados, turnos vigentes y ranking | N10 |
| R5 | Tabla | **Calidad del corte:** conteos por estado de coordenada, correspondencia y turno (incluye los turnos con fecha antigua) | N12 |
| R6 | Tabla | **Actualización:** última ejecución de cada DAG (run_id, inicio, fin, estado) y últimas fechas con hechos, indicadores y catálogo | N11 |

**Exportación:** clic derecho (o menú "…") en R2–R6 → *Descargar → Datos* → Excel. Exporta **lo filtrado**. Se documentará en el
README qué se exporta (columnas) y en qué formato.

### 10.5 Hoja auxiliar — Fichas de indicadores

Tabla con las 15 características de cada KPI (desde `bi.v_kpi_ficha`). Durante la demostración (DM2) permite mostrar la fórmula,
la fuente, el responsable y la decisión **dentro de la herramienta**. No es un nivel DAR adicional: es documentación accesible desde las tres hojas.

---

## 11. Contrato de datos: vistas del esquema `bi` (implementado en la Fase 2)

Implementación: `sql/01_esquema_bi.sql`, `sql/02_vistas_bi.sql` y `sql/03_permisos_bi.sql`, aplicados por
`scripts/preparar_bi.py` (rutas relativas a `entregables/evaluacion_3/`). Las filas corresponden al 2026-12-05 (5 cortes).

| Vista | Grano | Origen (E2) | Columnas principales | Filas | Uso |
|---|---|---|---|---|---|
| `bi.v_corte` | 1 fila por fecha con hechos | `dw.dim_fecha`, `dw.fact_establecimiento_diario`, `staging.minsal_establecimiento.extraccion_ids` → `raw.api_respuesta` | `fecha_id`, `fecha`, `nombre_dia`, `tipo_dia`, `etiqueta_corte`, `extraido_locales_chile`, `extraido_turnos_chile`, `run_id_extraccion_*`, `n_establecimientos`, `es_ultimo_corte` | 5 | Calendario **solo de los cortes observados**, con la hora real de la foto usada |
| `bi.v_region` | 1 fila por región | `dw.dim_territorio` + orden fijo | `cut_reg`, `region`, `region_corta`, `orden_norte_sur` | 17 | Ordenar las regiones de norte a sur (el código CUT no es geográfico) |
| `bi.v_territorio` | 1 fila por comuna | `dw.dim_territorio`, `bi.v_region` | `cut_com`, `comuna`, `provincia`, `region`, `region_corta`, `orden_norte_sur`, `comuna_vigente` | 346 | Dimensión territorial única de la app (incluye el miembro 0) |
| `bi.v_kpi_valor` | fecha × KPI | `mart.indicador_valor`, `mart.indicador` | `numerador`, `denominador`, `valor`, `meta_valor`, `meta_texto`, `cumple_meta`, `estado_meta`, `brecha_pp`, `valor_anterior`, `variacion_pp`, `region_minima` (IND03), `calculado_en_chile` | 25 | Tarjetas KPI, evolución y respaldo del cálculo |
| `bi.v_kpi_ficha` | 1 fila por KPI | `mart.indicador` + campos E3 escritos en la vista | Los 15 campos de la ficha + `procedimiento_oficial` y `sql_verificacion` | 5 | Hoja de fichas |
| `bi.v_comuna_corte` | fecha × comuna vigente | `mart.establecimientos_comuna` | Conteos, `n_turno_fecha_antigua`, `ranking_nacional`, `tramo_establecimientos`, `con_oferta`, `con_turno_vigente`, `con_oferta_sin_turno` (0/1) | 1.725 | Analysis y Reporting |
| `bi.v_region_corte` | fecha × región | `mart.establecimientos_region`, `mart.indicador` | Columnas de mart + `comunas_sin_establecimiento`, `comunas_con_oferta_sin_turno`, `umbral_ind03`, `cumple_umbral_ind03` | 80 | Dashboard y Analysis |
| `bi.v_establecimiento_corte` | fecha × establecimiento (= hecho del DW) | `dw.fact_establecimiento_diario`, `dw.dim_establecimiento`, `dw.dim_territorio`, `staging.minsal_establecimiento` del mismo día | Columnas de R2; `estado_turno` (vigente / fecha antigua / sin turno), `correspondencia_territorial`, `estado_coordenada` en español | 9.039 | Reporting y mapa |
| `bi.v_ejecucion_etl` | 1 fila por ejecución de DAG | `audit.etl_audit` (último intento de cada tarea) | `dag_id`, `run_id`, `inicio_chile`, `fin_chile`, `duracion_s`, `estado_final`, `intentos_fallidos` | 49 | Trazabilidad (R6) |
| `bi.v_actualizacion` | 1 fila | `dw`, `mart`, `staging.dpa_comuna`, `audit.etl_audit` | `ultimo_corte`, `cortes_disponibles`, `ultima_carga_minsal_chile`, `ultimo_calculo_kpi_chile`, `consultado_en_chile` (= hora de la recarga de Qlik) | 1 | Frescura (D1, N11) |

Cambios respecto del borrador de la Fase 1: se agregan `v_region` y `v_territorio`, para tener una sola dimensión territorial
y ordenarla de norte a sur, y `v_ejecucion_etl`, para la trazabilidad por ejecución. `v_actualizacion` queda en una fila. Las vistas
leen solo **tablas** de la E2, no sus vistas `mart.v_*`, para no depender de cambios en ellas.

**Reglas:**
- Las vistas **no recalculan** IND01–IND05. `brecha_pp` es `valor − meta` (o `meta − valor` si la meta es "≤"), una resta de presentación
  que se documenta. `tramo` y los indicadores 0/1 son clasificaciones deterministas de columnas de `mart`.
- Los establecimientos sin comuna (miembro 0, `cut_com = '00000'`) se conservan en `v_establecimiento_corte`; hoy son 0.
- `variacion_pp` compara con el **corte anterior disponible**, no con el día anterior (los cortes no son consecutivos).
- Todas las vistas pertenecen al dueño de la base (el rol de aplicación de la E2). `bi_lector` solo tiene `SELECT` sobre ellas.
- **Verificación automática** (`preparar_bi.py`): las vistas copian los KPIs sin cambios, IND01, IND04 e IND05 recalculados desde
  las vistas coinciden con el valor oficial y los conteos de filas coinciden con las tablas de la E2 (17 controles de consistencia).

### 11.1 Modelo de datos en Qlik (sin claves sintéticas ni bucles)

```text
 KPI_Ficha ──codigo── KPI_Valor ──fecha_id── Corte ──fecha_id── Enlace ──cut_com── Territorio
                                                                  │  (%fecha_comuna, %fecha_region)
                                         ┌────────────────────────┼─────────────────────────┐
                                    Comuna_Corte            Establecimiento_Corte      Region_Corte
                                  (%fecha_comuna)             (%fecha_comuna)         (%fecha_region)
```

- `Enlace` se construye en el script con las combinaciones de fecha y comuna presentes en `Comuna_Corte` y `Establecimiento_Corte`.
  Así un establecimiento sin comuna sigue respondiendo al filtro de fecha.
- Los nombres territoriales viven solo en `Territorio`. Las tablas de hechos no los repiten, para evitar asociaciones duplicadas.
- Medidas maestras implementadas (7, definidas una vez y reutilizadas): `Comunas`, `Comunas con establecimientos`,
  `Cobertura comunal (%)`, `Comunas con oferta sin turno vigente`, `Cobertura de turnos (%)`, `Establecimientos` y `Turnos vigentes`.
  Cada una documenta su equivalente SQL. Los valores de los KPI no son medidas propias: se leen de `KPI_Valor`.

---

## 12. Seguridad y conexión (implementado en la Fase 2; ver `README_CONEXION_BI.md`)

- Rol `bi_lector`: `LOGIN`, sin superusuario, `CONNECT` en `farmacias` (hace falta porque la E2 revocó el acceso público), `USAGE`
  en `bi`, `SELECT` en sus vistas, `default_transaction_read_only = on` y un límite de conexiones bajo.
- Lo crea el superusuario una sola vez, con un script de la E3. La contraseña sale de un `.env` de la E3 que no se versiona; la plantilla
  `.env.example` no lleva valores reales.
- Conexión en Qlik: conector PostgreSQL → `127.0.0.1:5433`, base `farmacias`, usuario `bi_lector`. En el script,
  `LIB CONNECT TO 'farmacias_bi';` sin credenciales.
- Antes de entregar el `.qvf` se busca en el archivo cualquier secreto de los `.env`.

## 13. Actualización y demostración (detalle en la Fase 5)

- **Mecanismo de actualización:** ETL de Airflow (programado o manual) → `mart` actualizado → **recarga manual de Qlik** → las vistas
  muestran el nuevo corte. No se presentará como automático.
- **Demostración:** entorno aislado (proyecto Docker `farmacias_demo` con volumen vacío y la app «Farmacias Chile DAR - DEMO»). Qlik recarga primero (vistas vacías), luego se ejecuta
  el ETL en vivo, se recarga Qlik y se recorre Dashboard → Analysis → Reporting. La producción no se borra.

## 14. Limitaciones del diseño

1. 5 cortes irregulares: la "evolución" se presenta como comparación entre cortes.
2. Sin datos de población: no hay indicadores por habitante.
3. "Sin establecimiento publicado" no equivale a "sin oferta real".
4. Recarga manual en Desktop; el acceso depende de la cuenta Qlik.
5. Coordenadas faltantes en ~6 % de los registros de días hábiles: el mapa es parcial (por eso es opcional).
6. Los perfiles son propuestos y no fueron validados con los usuarios reales.

## 15. Trazabilidad con la pauta

| Requisito | Dónde se resuelve en este diseño |
|---|---|
| U1, U2 (perfiles) | §5 y §6 |
| K1, K2, K3 (KPIs y fichas) | §7 y §8 |
| D1, D2 (Dashboard) | §10.2 |
| A1, A2 (Analysis y navegación) | §10.1 y §10.3 |
| R1, R2 (Reporting y exportación) | §10.4 |
| P1 (justificación de la herramienta) | §3 |
| P2, P3 (conexión y consultas) | §2, §11 y §12 |
| X1 (UX) | §10.1 |
| X2 (hallazgo) | Fase 4, sobre los objetos A4, A6 y A7 |
| DM1, DM2 (demostración) | §10.5 y §13 |
