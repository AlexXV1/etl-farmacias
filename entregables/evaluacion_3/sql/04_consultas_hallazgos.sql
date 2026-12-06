-- =====================================================================================================
-- Evaluación 3 · INF-522 — Consultas que respaldan HALLAZGOS.md
-- Solo lectura, sobre las vistas del esquema bi (las mismas que lee Qlik Sense).
-- Ejecutar con el usuario de Qlik:
--   .\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\consultar_bi.py entregables\evaluacion_3\sql\04_consultas_hallazgos.sql
-- Cada bloque empieza con "-- @H<n>.<letra> descripción" (lo usa consultar_bi.py para rotular la salida).
-- =====================================================================================================

-- @H0 Cortes disponibles: tamaño del listado y hora de la foto
SELECT etiqueta_corte, tipo_dia, n_establecimientos,
       to_char(extraido_locales_chile, 'DD-MM-YYYY HH24:MI') AS foto_locales,
       to_char(extraido_turnos_chile,  'DD-MM-YYYY HH24:MI') AS foto_turnos
FROM bi.v_corte
ORDER BY fecha_id;

-- @H0 Los 5 KPI oficiales por corte (mart.indicador_valor)
SELECT c.etiqueta_corte, k.codigo, k.numerador, k.denominador, k.valor, k.meta_texto, k.estado_meta, k.region_minima
FROM bi.v_kpi_valor k
JOIN bi.v_corte c USING (fecha_id)
ORDER BY k.codigo, k.fecha_id;

-- @H1.a Cobertura comunal por región en cada corte (* = bajo el umbral de IND03, 50 %)
SELECT r.region_corta AS region,
       string_agg(to_char(rc.pct_cobertura_comunal, 'FM990.0') || CASE WHEN rc.cumple_umbral_ind03 = 1 THEN '' ELSE '*' END,
                  '  ' ORDER BY rc.fecha_id) AS cobertura_por_corte,
       count(*) FILTER (WHERE rc.cumple_umbral_ind03 = 0) AS cortes_bajo_umbral
FROM bi.v_region_corte rc
JOIN bi.v_region r USING (cut_reg)
GROUP BY r.region_corta, r.orden_norte_sur
ORDER BY r.orden_norte_sur;

-- @H1.b Comunas sin ningún establecimiento publicado en los 5 cortes, por región
WITH nunca AS (
    SELECT cut_com
    FROM bi.v_comuna_corte
    WHERE es_comuna = 1
    GROUP BY cut_com
    HAVING max(n_establecimientos) = 0 AND count(*) = (SELECT count(*) FROM bi.v_corte)
)
SELECT t.region_corta AS region,
       count(*) AS comunas_sin_establecimientos_en_todos_los_cortes,
       (SELECT count(*) FROM bi.v_territorio x WHERE x.cut_reg = t.cut_reg AND x.comuna_vigente = 'Sí') AS comunas_de_la_region,
       string_agg(t.comuna, ', ' ORDER BY t.comuna) AS comunas
FROM nunca n
JOIN bi.v_territorio t USING (cut_com)
GROUP BY t.region_corta, t.cut_reg, t.orden_norte_sur
ORDER BY t.orden_norte_sur;

-- @H1.c Total nacional de comunas sin establecimiento publicado en ningún corte
SELECT count(*) AS comunas
FROM (SELECT cut_com FROM bi.v_comuna_corte WHERE es_comuna = 1
      GROUP BY cut_com HAVING max(n_establecimientos) = 0) s;

-- @H2.a Comunas con establecimientos y sin turno vigente en el último corte, por región
SELECT r.region_corta AS region, rc.comunas_con_establecimiento, rc.comunas_con_turno_vigente,
       rc.comunas_con_oferta_sin_turno
FROM bi.v_region_corte rc
JOIN bi.v_region r USING (cut_reg)
JOIN bi.v_corte c USING (fecha_id)
WHERE c.es_ultimo_corte = 1 AND rc.comunas_con_oferta_sin_turno > 0
ORDER BY rc.comunas_con_oferta_sin_turno DESC, r.orden_norte_sur;

-- @H2.b Comunas con más establecimientos que tienen oferta y ningún turno vigente en los 5 cortes
--        (turnos publicados / vigentes en cada corte)
SELECT t.region_corta AS region, t.comuna,
       max(c.n_establecimientos) FILTER (WHERE v.es_ultimo_corte = 1) AS establecimientos_ultimo_corte,
       sum(c.con_oferta_sin_turno) AS cortes_con_oferta_sin_turno,
       string_agg(c.n_turno_publicado || '/' || c.n_turno_vigente, '  ' ORDER BY c.fecha_id) AS turnos_publicados_vigentes
FROM bi.v_comuna_corte c
JOIN bi.v_territorio t USING (cut_com)
JOIN bi.v_corte v USING (fecha_id)
WHERE c.es_comuna = 1
GROUP BY t.region_corta, t.comuna
HAVING sum(c.con_oferta_sin_turno) = (SELECT count(*) FROM bi.v_corte)
ORDER BY establecimientos_ultimo_corte DESC
LIMIT 15;

-- @H2.c Turnos publicados con fecha distinta a la del corte: ¿son siempre los mismos establecimientos?
SELECT count(*) AS filas, count(DISTINCT local_id) AS establecimientos_distintos,
       count(DISTINCT fecha_id) AS cortes,
       count(DISTINCT local_id) FILTER (WHERE t.region_corta = 'Metropolitana') AS de_la_region_metropolitana
FROM bi.v_establecimiento_corte e
JOIN bi.v_territorio t USING (cut_com)
WHERE e.estado_turno = 'Turno con fecha antigua';

-- @H2.d Último corte: de las comunas con oferta y sin turno vigente, cuántas tienen al menos un turno publicado con fecha antigua
SELECT count(*) AS comunas_con_oferta_sin_turno,
       count(*) FILTER (WHERE c.n_turno_fecha_antigua > 0) AS con_turno_publicado_con_fecha_antigua,
       count(*) FILTER (WHERE c.n_turno_publicado = 0) AS sin_ningun_turno_publicado
FROM bi.v_comuna_corte c
JOIN bi.v_corte v USING (fecha_id)
WHERE v.es_ultimo_corte = 1 AND c.es_comuna = 1 AND c.con_oferta_sin_turno = 1;

-- @H3.a Tamaño del listado y KPI sensibles al tamaño, por corte
SELECT c.etiqueta_corte, c.tipo_dia, c.n_establecimientos,
       max(k.valor) FILTER (WHERE k.codigo = 'IND01') AS ind01,
       max(k.valor) FILTER (WHERE k.codigo = 'IND02') AS ind02,
       max(k.valor) FILTER (WHERE k.codigo = 'IND04') AS ind04,
       max(k.valor) FILTER (WHERE k.codigo = 'IND05') AS ind05
FROM bi.v_corte c
JOIN bi.v_kpi_valor k USING (fecha_id)
GROUP BY c.fecha_id, c.etiqueta_corte, c.tipo_dia, c.n_establecimientos
ORDER BY c.fecha_id;

-- @H3.b Comunas en 0 establecimientos por corte (tramo "0" del gráfico de tramos)
SELECT c.etiqueta_corte, count(*) FILTER (WHERE cc.n_establecimientos = 0) AS comunas_en_0,
       count(*) AS comunas_dpa
FROM bi.v_comuna_corte cc
JOIN bi.v_corte c USING (fecha_id)
WHERE cc.es_comuna = 1
GROUP BY c.fecha_id, c.etiqueta_corte
ORDER BY c.fecha_id;
