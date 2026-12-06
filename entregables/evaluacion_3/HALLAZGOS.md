# Fase 4 — Hallazgos y análisis de resultados (Evaluación 3, INF-522)

Datos: los **5 cortes cargados al 2026-12-05**: 01-11 (dom), 02-11 (lun), 03-11 (mar), 11-11 (mié) y 05-12 (sáb). Son
fotos de MINSAL Farmanet cruzadas con la DPA por el ETL de la E2. Ninguna cifra de este documento se calculó a mano:
- cada una sale de `sql/04_consultas_hallazgos.sql`, ejecutado con el usuario de Qlik (`bi_lector`, solo lectura);
- la salida completa está en `evidencia/fase4_consultas_hallazgos.txt`;
- cada hallazgo indica además cómo verlo en la app Qlik Sense.

> **Advertencia general.** «Sin establecimiento publicado» no equivale a «sin oferta real». Farmanet es un registro: una comuna
> puede tener un botiquín o un dispensario que no figure en él. Tampoco hay datos de población, así que ninguna cifra está
> ponderada por habitantes.
>
> Las metas de los KPI son **umbrales analíticos propuestos** en la E2, no normas oficiales.

## Resumen

| # | Hallazgo | KPI / vista | Decisión sugerida | Perfil |
|---|---|---|---|---|
| H1 | **4 regiones** (Arica y Parinacota, Ñuble, Magallanes, Aysén) tienen la cobertura comunal bajo el 50 % en 4 o 5 de los 5 cortes. **67 comunas** no tuvieron ningún establecimiento publicado en ningún corte | IND03, IND01 · Dashboard (barras por región), Analysis (región × corte y comunas sin establecimientos) | Priorizar la verificación en terreno de esas 67 comunas, empezando por Ñuble (12 de 21) y Magallanes (8 de 10) | P1 decide, P2 ejecuta |
| H2 | Las comunas con más farmacias de la **Región Metropolitana** (Santiago 195, Las Condes 97, Maipú 81…) **no tienen ningún turno vigente en los 5 cortes**. Sí tienen turnos publicados, pero **con una fecha distinta a la del día**: son siempre los mismos 69 establecimientos, 33 de ellos en la RM | IND04 · Analysis (situación por región, dispersión), Reporting (calidad del corte) | Pedir a la fuente (MINSAL/SEREMI RM) que revise la publicación de turnos de esos 69 establecimientos. Hasta entonces, leer IND04 de la RM con esa salvedad | P2 decide, P4 informa |
| H3 | El tamaño del listado publicado **cambia mucho entre cortes**: de 814 a 2.217 establecimientos. IND01 e IND04 se mueven con él, mientras IND02 (concentración) se mantiene entre 66,6 % y 69,9 % | IND01, IND02, IND04 · Dashboard (evolución), Analysis (tramos) | No leer una variación entre dos cortes como cambio real de oferta. Comparar cortes del mismo tipo de día y acumular cortes diarios | P1 y P4 |

---

## H1 — La brecha territorial se concentra en cuatro regiones y se repite en todos los cortes

**1. Qué se observó.** La cobertura comunal (comunas con ≥ 1 establecimiento publicado sobre comunas de la región) queda **bajo
el umbral de IND03 (50 %)** en estas regiones:

| Región | 01-11 | 02-11 | 03-11 | 11-11 | 05-12 | Cortes bajo 50 % |
|---|---:|---:|---:|---:|---:|---:|
| Arica y Parinacota | 25,0 | 25,0 | 25,0 | 25,0 | 25,0 | **5 de 5** |
| Ñuble | 9,5 | 42,9 | 42,9 | 9,5 | 42,9 | **5 de 5** |
| Magallanes | 10,0 | 20,0 | 20,0 | 20,0 | 20,0 | **5 de 5** |
| Aysén | 20,0 | 50,0 | 20,0 | 20,0 | 40,0 | **4 de 5** |
| Antofagasta, Atacama, Coquimbo | bajo 50 % solo el 01-11 | | | | | 1 de 5 |

- **Comunas sin oferta en ningún corte:** **67 comunas** no tuvieron ningún establecimiento publicado en ninguno de los 5 cortes.
  Proporcionalmente, las más afectadas son:
  - Magallanes: 8 de 10;
  - Arica y Parinacota: 3 de 4;
  - Ñuble: 12 de 21;
  - Aysén: 5 de 10.
- **IND03:** en el último corte vale **20,00 %** (Magallanes, 2 de 10 comunas) y **no cumplió la meta en ningún corte**.

**2. Qué lo demuestra.**
- **Dashboard:** tarjeta IND03 (la nota al pie indica la peor región) y «¿Qué regiones quedan bajo el umbral de cobertura?»
  (barras rojas).
- **Analysis:**
  - «¿La cobertura comunal de cada región se repite entre cortes?»: las filas rojas se mantienen en todas las columnas;
  - «¿Qué comunas no tienen establecimientos publicados y se repite?»: ordenada por recurrencia, las primeras tienen 5 de 5 cortes
    en 0.

**3. Datos que lo respaldan.**
- Consultas H1.a, H1.b y H1.c, sobre:
  - `bi.v_region_corte`, que es `mart.establecimientos_region`;
  - `bi.v_comuna_corte`, que es `mart.establecimientos_comuna`.
- **Comprobación en Qlik:** la tabla región × corte coincide con `pct_cobertura_comunal`; `construir_app_qlik.py` compara las 16
  barras regionales con SQL.

**4. Interpretación.**
- **Es estructural, no un día malo:** la brecha aparece igual en cortes con listados de 814 y de 2.217 establecimientos (ver H3).
- **Dónde está:** se concentra en comunas rurales, extremas o de baja densidad (p. ej. Cabo de Hornos, Ollagüe, General Lagos,
  Tortel).
- **Ñuble** es un caso particular: más de la mitad de sus comunas (12 de 21) no aparece nunca con establecimientos.

**5. Limitaciones.**
- **Registro, no oferta real:** la ausencia en Farmanet puede deberse a falta de registro y no a falta de oferta. Botiquines,
  postas y dispensación municipal pueden no estar en el listado.
- **Sin población:** no se sabe cuántas personas viven en esas comunas, así que no se puede priorizar por población afectada.
- **Pocos cortes:** son 5, no consecutivos. «Se repite» significa «se repite en los 5 cortes observados», no «es permanente».
- **No explica causas:** el hallazgo no identifica por qué falta la oferta, por ejemplo la rentabilidad o la distancia.

**6. Decisión sugerida.**
- **Quién:** la jefatura de nivel central (P1) prioriza la revisión de las **67 comunas sin oferta publicada en ningún corte**.
- **Por dónde empezar:** Ñuble (12) y Magallanes (8), las regiones con más comunas en esa situación.
- **Cómo:** el analista regional (P2) verifica en terreno si la comuna:
  - tiene oferta no registrada, y entonces se solicita su registro en Farmanet;
  - o carece realmente de oferta, y entonces se evalúa la habilitación de un botiquín o almacén farmacéutico.
- **Seguimiento:** el mismo tablero muestra si esas comunas salen del tramo 0 en los cortes siguientes.

**7. Perfil.**
- P1 (decide la priorización);
- P2 (ejecuta la verificación en su región; filtra su región en Analysis y exporta la lista desde Reporting);
- P3 (confirma la situación de su comuna).

---

## H2 — En la Región Metropolitana, las comunas con más farmacias no tienen ningún turno vigente

**1. Qué se observó.** En el último corte hay **52 comunas con establecimientos y sin ningún turno vigente**. **24 son de la Región
Metropolitana**, de 50 comunas de la RM con establecimientos. Las comunas con más establecimientos de ese grupo están en esa
situación **en los 5 cortes**:

| Comuna | Establecimientos (05-12) | Turnos publicados / vigentes en cada corte |
|---|---:|---|
| Santiago | 195 | 2/0 · 2/0 · 2/0 · 2/0 · 2/0 |
| Las Condes | 97 | 4/0 · 4/0 · 4/0 · 4/0 · 4/0 |
| Maipú | 81 | 2/0 · 2/0 · 2/0 · 2/0 · 2/0 |
| Ñuñoa | 69 | 1/0 · … |
| La Florida | 68 | 3/0 · … |
| Providencia | 67 | 3/0 · … |

Lo que hay detrás:
- **Turnos publicados, pero no vigentes:** esas comunas **sí aparecen en el listado de turnos**, pero con una fecha distinta a la
  del corte. La regla de la E2 cuenta como *vigente* solo el turno publicado con la fecha del día
  (`src/transformers/minsal_transformer.py`).
- **Siempre los mismos establecimientos:** los turnos con fecha antigua son **los mismos 69 establecimientos en los 5 cortes** (345
  filas = 69 × 5); **33 de ellos están en la RM**.
- **En el último corte:** de las 52 comunas con oferta y sin turno vigente, **23 tienen al menos un turno publicado con fecha
  antigua** y 29 no tienen ningún turno publicado.

**IND04** (comunas con oferta y turno vigente) no alcanza la meta del 80 % en ningún corte: 60,57 · 77,26 · 61,54 · 54,81 ·
79,37 %.

**2. Qué lo demuestra.**
- **Analysis:**
  - «¿Cuántas comunas tienen farmacias pero ningún turno vigente?»: la barra naranja más larga es la Metropolitana, con 24;
  - «¿Qué comunas con muchas farmacias no tienen turno vigente?»: Santiago, Las Condes y Providencia son puntos naranjos sobre el
    eje de 0 turnos, a la derecha.
- **Reporting:** «Calidad de los datos del corte» (estado del turno = *Turno con fecha antigua*) y «Detalle por comuna» (turnos
  publicados frente a turnos vigentes).

**3. Datos que lo respaldan.** Consultas H2.a a H2.d, sobre:
- `bi.v_region_corte`;
- `bi.v_comuna_corte` (`n_turno_publicado`, `n_turno_vigente`, `n_turno_fecha_antigua`);
- `bi.v_establecimiento_corte` (`estado_turno`).

**4. Interpretación.**
- **No es falta de farmacias:** las comunas tienen muchas.
- **Es un problema de la publicación de turnos:**
  - la fuente lista turnos con fechas pasadas, siempre para los mismos establecimientos;
  - en buena parte de la RM no aparece un turno con la fecha del día.
- **Efecto en el KPI:** buena parte de la brecha de IND04 es de **calidad o vigencia de la fuente** en la RM, no necesariamente de
  servicio.

**5. Limitaciones.**
- **Causa desconocida:** los datos no permiten saber si esas farmacias atienden de noche. Pueden operar con horario continuado o
  con un sistema de turnos que no se publica en ese listado. No se verificó contra otra fuente.
- **Regla estricta:** la regla «vigente = fecha del día» es deliberadamente estricta (E2). Con otra regla el valor cambiaría, pero
  **no se modificó** porque cambiaría la fórmula oficial de IND04.
- **Sin causalidad:** que la RM concentre los turnos con fecha antigua no prueba que la causa sea regional.

**6. Decisión sugerida.**
- **Ante la fuente:** el analista regional de la RM (P2) solicita a la fuente (MINSAL Farmanet / SEREMI RM) revisar y actualizar la
  publicación de turnos de los 69 establecimientos con fecha antigua (lista exportable desde Reporting, filtro
  *Estado del turno*).
- **Al informar IND04:** P1 lo hace con la nota «la RM concentra turnos publicados con fecha antigua» hasta que se corrija.
- **Seguimiento:** el equipo de datos (P4) vigila en cada corte el conteo de *Turno con fecha antigua* de la tabla de calidad.

**7. Perfil.**
- P2 (decide y gestiona con la fuente);
- P1 (informado al leer IND04);
- P3 (municipios de la RM, que difunden el turno);
- P4 (monitorea la calidad).

---

## H3 — El listado publicado cambia de tamaño entre cortes: las variaciones de IND01 e IND04 no son cambios de oferta

**1. Qué se observó.**

| Corte | Tipo de día | Establecimientos | IND01 | IND02 | IND04 | Comunas en 0 |
|---|---|---:|---:|---:|---:|---:|
| 01-11-2026 (dom) | Fin de semana | 814 | 50,72 | 68,80 | 60,57 | 170 |
| 02-11-2026 (lun) | Lunes a viernes | 2.217 | 80,29 | 66,58 | 77,26 | 68 |
| 03-11-2026 (mar) | Lunes a viernes | 2.113 | 71,59 | 69,24 | 61,54 | 98 |
| 11-11-2026 (mié) | Lunes a viernes | 2.085 | 69,28 | 69,93 | 54,81 | 106 |
| 05-12-2026 (sáb) | Fin de semana | 1.810 | 73,04 | 68,67 | 79,37 | 93 |

- **Tamaño del listado:** entre el domingo 01-11 y el lunes 02-11 se pasó de 814 a 2.217 establecimientos (+172 %).
- **IND01 sigue al tamaño:** subió de 50,72 % a 80,29 %; las comunas en 0 bajaron de 170 a 68.
- **IND02 es estable:** se mantiene entre **66,6 % y 69,9 %**. El 10 % de las comunas (35) concentra cerca de dos tercios de los
  establecimientos, con cualquier tamaño de listado.
- **IND05 no cambia:** vale 100 % en todos los cortes. Todos los establecimientos se asignaron a una comuna DPA, así que la
  variación no viene del cruce territorial.

**2. Qué lo demuestra.**
- **Dashboard:** «¿Cómo evolucionan los KPI entre cortes?». La línea de IND02 es casi plana; IND01 e IND04 suben y bajan.
- **Analysis:** «¿Cuántas comunas tienen pocos establecimientos?». El tramo «0» del 01-11 (170 comunas) es mucho mayor que el de
  los demás cortes.
- **Encabezado de cada hoja:** muestra la hora de la foto del corte. Con el filtro *Tipo de día* se comparan solo los días
  hábiles.

**3. Datos que lo respaldan.** Consultas H0, H3.a y H3.b (`bi.v_corte`, `bi.v_kpi_valor`, `bi.v_comuna_corte`).

**4. Interpretación.**
- **Qué mide cada KPI:** IND01 e IND04 dependen de **cuántos establecimientos publica la fuente ese día** (y a qué hora se tomó la
  foto). IND02 mide una **estructura** que no cambia con el tamaño del listado.
- **Lo que se puede afirmar con 5 cortes:** la oferta publicada está muy concentrada. **No se puede afirmar** que la cobertura
  comunal o la de turnos haya mejorado o empeorado entre noviembre y diciembre.

**5. Limitaciones.**
- **Pocos cortes:** son 5, no consecutivos, con 2 de fin de semana y 3 hábiles. No alcanza para separar el efecto del día de la
  semana de cambios en la fuente.
- **Sin referencia externa:** no hay una fuente para saber cuál de los tamaños de listado es el «real».
- **Sin explicación del 01-11:** el corte se tomó un domingo a las 23:32 y no se sabe por qué el listado fue tan pequeño ese día.
- **Meta no normativa:** la meta de IND02 (≤ 50 %) es un umbral propuesto. Sin datos de población, la concentración puede reflejar
  en parte dónde vive la gente.

**6. Decisión sugerida.**
- **Lectura de los KPI (P1):**
  - no tomar decisiones a partir de la variación entre dos cortes;
  - usar los hallazgos persistentes (H1, H2);
  - comparar cortes del mismo tipo de día (filtro *Tipo de día*).
- **Serie de datos (P4):** mantener la extracción diaria programada (DAG `etl_minsal`, 08:00) para formar una serie comparable y
  registrar la hora de la foto, como ya lo hace el encabezado.
- **Próxima iteración:** incorporar población comunal (INE) para medir oferta por habitante antes de usar IND02 para decidir
  medidas de distribución.

**7. Perfil.** P1 (lectura correcta de la tendencia); P4 (continuidad y calidad de la serie).

---

## Cómo reproducir

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\consultar_bi.py entregables\evaluacion_3\sql\04_consultas_hallazgos.sql
```

En Qlik Sense: **Dashboard** (tarjetas, barras por región y evolución) → **Analysis** (filtro *Región*, tabla región × corte,
apiladas, dispersión, comunas sin establecimientos) → **Reporting** (calidad del corte y detalle por comuna; *clic derecho →
Descargar como… → Datos* exporta lo filtrado).

Los valores cambiarán cuando se carguen nuevos cortes. Las consultas y la app se recalculan solas; este documento refleja los 5
cortes cargados al 2026-12-05.
