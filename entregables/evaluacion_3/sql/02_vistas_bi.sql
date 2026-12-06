-- 02_vistas_bi.sql — Evaluación 3: vistas de lectura para Qlik Sense (esquema bi).
--
-- Se ejecuta como DUEÑO de la base 'farmacias', dentro de UNA transacción (scripts/preparar_bi.py).
-- Idempotente: borra y vuelve a crear SOLO las vistas del esquema bi. No toca objetos de la E2.
-- Los permisos de bi_lector sobre las vistas nuevas los pone ALTER DEFAULT PRIVILEGES (03_rol_bi_lector.sql).
--
-- Reglas del contrato BI:
--   1. Ningún KPI se recalcula: valor, numerador, denominador y cumple_meta vienen de mart.indicador_valor.
--   2. Lo que se agrega es presentación documentada: etiquetas en español, clasificaciones deterministas
--      (tramos, indicadores 0/1), la brecha frente a la meta y la variación respecto del corte anterior.
--   3. Las fechas y horas se entregan en hora de Chile (America/Santiago), igual que en la E2.
--   4. Las vistas dependen solo de TABLAS de la E2 (no de las vistas mart.v_*), para no acoplarse a ellas.

DROP VIEW IF EXISTS bi.v_actualizacion;
DROP VIEW IF EXISTS bi.v_ejecucion_etl;
DROP VIEW IF EXISTS bi.v_establecimiento_corte;
DROP VIEW IF EXISTS bi.v_region_corte;
DROP VIEW IF EXISTS bi.v_comuna_corte;
DROP VIEW IF EXISTS bi.v_kpi_ficha;
DROP VIEW IF EXISTS bi.v_kpi_valor;
DROP VIEW IF EXISTS bi.v_territorio;
DROP VIEW IF EXISTS bi.v_region;
DROP VIEW IF EXISTS bi.v_corte;


-- =====================================================================================================
-- 1. bi.v_corte — un corte = una fecha con hechos cargados. Calendario de los cortes OBSERVADOS
--    (no los 1.826 días de dw.dim_fecha). Incluye la hora real de la foto y la ejecución que la extrajo,
--    tomadas de las extracciones que staging usó (extraccion_ids), no de la última que haya en raw.
-- =====================================================================================================
CREATE VIEW bi.v_corte AS
WITH hechos AS (
    SELECT fecha_id, count(*) AS n_establecimientos
    FROM dw.fact_establecimiento_diario
    GROUP BY fecha_id
),
extracciones_usadas AS (
    SELECT DISTINCT fecha_observacion, unnest(extraccion_ids) AS extraccion_id
    FROM staging.minsal_establecimiento
),
fotos AS (
    SELECT e.fecha_observacion,
           max(r.extraido_en) FILTER (WHERE r.fuente = 'minsal_locales') AS extraido_locales,
           max(r.extraido_en) FILTER (WHERE r.fuente = 'minsal_turnos')  AS extraido_turnos,
           max(r.run_id)      FILTER (WHERE r.fuente = 'minsal_locales') AS run_id_locales,
           max(r.run_id)      FILTER (WHERE r.fuente = 'minsal_turnos')  AS run_id_turnos
    FROM extracciones_usadas e
    JOIN raw.api_respuesta r ON r.extraccion_id = e.extraccion_id
    GROUP BY e.fecha_observacion
)
SELECT d.fecha_id,
       d.fecha,
       d.nombre_dia,
       d.dia_semana_iso,
       CASE WHEN d.es_fin_de_semana THEN 'Fin de semana' ELSE 'Lunes a viernes' END        AS tipo_dia,
       to_char(d.fecha, 'DD-MM-YYYY') || ' (' || left(d.nombre_dia, 3) || ')'              AS etiqueta_corte,
       f.extraido_locales AT TIME ZONE 'America/Santiago'                                  AS extraido_locales_chile,
       f.extraido_turnos  AT TIME ZONE 'America/Santiago'                                  AS extraido_turnos_chile,
       f.run_id_locales                                                                    AS run_id_extraccion_locales,
       f.run_id_turnos                                                                     AS run_id_extraccion_turnos,
       h.n_establecimientos,
       (d.fecha_id = max(d.fecha_id) OVER ())::int                                         AS es_ultimo_corte
FROM hechos h
JOIN dw.dim_fecha d USING (fecha_id)
LEFT JOIN fotos f ON f.fecha_observacion = d.fecha;

COMMENT ON VIEW bi.v_corte IS 'E3: una fila por corte (fecha con hechos), con hora de la foto y run_id de la extracción usada';


-- =====================================================================================================
-- 2. bi.v_region — catálogo de regiones con nombre corto y orden geográfico de norte a sur.
--    El orden por código CUT no es geográfico (15 Arica está al norte, 13 RM entre 05 y 06, 16 Ñuble entre 07 y 08).
-- =====================================================================================================
CREATE VIEW bi.v_region AS
WITH orden (cut_reg, orden_norte_sur, region_corta) AS (
    VALUES ('15',  1, 'Arica y Parinacota'), ('01',  2, 'Tarapacá'),     ('02',  3, 'Antofagasta'),
           ('03',  4, 'Atacama'),            ('04',  5, 'Coquimbo'),     ('05',  6, 'Valparaíso'),
           ('13',  7, 'Metropolitana'),      ('06',  8, 'O''Higgins'),   ('07',  9, 'Maule'),
           ('16', 10, 'Ñuble'),              ('08', 11, 'Biobío'),       ('09', 12, 'La Araucanía'),
           ('14', 13, 'Los Ríos'),           ('10', 14, 'Los Lagos'),    ('11', 15, 'Aysén'),
           ('12', 16, 'Magallanes'),         ('00', 99, 'Sin correspondencia')
),
regiones AS (
    SELECT DISTINCT cut_reg::text AS cut_reg, region FROM dw.dim_territorio
)
SELECT r.cut_reg,
       r.region,
       coalesce(o.region_corta, r.region) AS region_corta,
       coalesce(o.orden_norte_sur, 98)    AS orden_norte_sur
FROM regiones r
LEFT JOIN orden o USING (cut_reg);

COMMENT ON VIEW bi.v_region IS 'E3: regiones con nombre corto y orden norte-sur (presentación)';


-- =====================================================================================================
-- 3. bi.v_territorio — comunas (incluye el miembro 0 "Sin correspondencia" para no perder establecimientos).
-- =====================================================================================================
CREATE VIEW bi.v_territorio AS
SELECT t.cut_com::text  AS cut_com,
       t.comuna,
       t.cut_prov::text AS cut_prov,
       t.provincia,
       t.cut_reg::text  AS cut_reg,
       r.region,
       r.region_corta,
       r.orden_norte_sur,
       CASE WHEN t.vigente THEN 'Sí' ELSE 'No' END AS comuna_vigente
FROM dw.dim_territorio t
JOIN bi.v_region r ON r.cut_reg = t.cut_reg::text;

COMMENT ON VIEW bi.v_territorio IS 'E3: comunas DPA (CUT) con provincia y región; incluye el miembro 0';


-- =====================================================================================================
-- 4. bi.v_kpi_valor — valores OFICIALES de los KPIs (mart.indicador_valor), con meta y señales de desviación.
--    brecha_pp: distancia a la meta en el sentido favorable (positiva = cumple con holgura; negativa = no cumple).
--    variacion_pp: valor del corte - valor del corte anterior del mismo KPI (los cortes NO son consecutivos).
-- =====================================================================================================
CREATE VIEW bi.v_kpi_valor AS
WITH base AS (
    SELECT v.fecha_id, v.codigo, v.numerador, v.denominador, v.valor, v.cumple_meta, v.calculado_en,
           i.nombre, i.unidad, i.meta_valor, i.sentido_meta,
           lag(v.valor)    OVER (PARTITION BY v.codigo ORDER BY v.fecha_id) AS valor_anterior,
           lag(v.fecha_id) OVER (PARTITION BY v.codigo ORDER BY v.fecha_id) AS fecha_id_anterior
    FROM mart.indicador_valor v
    JOIN mart.indicador i USING (codigo)
)
SELECT b.fecha_id,
       b.codigo,
       b.nombre                                                                      AS kpi_nombre,
       b.unidad,
       b.numerador,
       b.denominador,
       b.valor,
       b.meta_valor,
       CASE b.sentido_meta WHEN 'mayor_o_igual' THEN '≥' ELSE '≤' END               AS sentido_meta,
       CASE b.sentido_meta WHEN 'mayor_o_igual' THEN '≥ ' ELSE '≤ ' END
           || trim_scale(b.meta_valor)::text || ' %'                                AS meta_texto,
       b.cumple_meta::int                                                            AS cumple_meta,
       CASE WHEN b.cumple_meta THEN 'Cumple' ELSE 'No cumple' END                    AS estado_meta,
       round(CASE b.sentido_meta WHEN 'mayor_o_igual' THEN b.valor - b.meta_valor
                                 ELSE b.meta_valor - b.valor END, 2)                 AS brecha_pp,
       b.valor_anterior,
       round(b.valor - b.valor_anterior, 2)                                          AS variacion_pp,
       b.fecha_id_anterior,
       -- Solo IND03: la región que determina el mínimo (mismo orden que mart.calcular_indicadores).
       (SELECT rg.region_corta
        FROM mart.establecimientos_region er
        JOIN bi.v_region rg ON rg.cut_reg = er.cut_reg::text
        WHERE b.codigo = 'IND03' AND er.fecha_id = b.fecha_id
        ORDER BY er.pct_cobertura_comunal, er.cut_reg
        LIMIT 1)                                                                     AS region_minima,
       b.calculado_en AT TIME ZONE 'America/Santiago'                                AS calculado_en_chile
FROM base b;

COMMENT ON VIEW bi.v_kpi_valor IS 'E3: valores oficiales de IND01–IND05 (mart.indicador_valor) con meta, brecha y variación';


-- =====================================================================================================
-- 5. bi.v_kpi_ficha — ficha completa (15 campos) de cada KPI: lo que ya está en mart.indicador (E2)
--    más los campos que pide la E3 (responsable, decisión, limitaciones, visualización, SQL de verificación).
--    LEFT JOIN: si la E2 agregara un KPI, aparece igual (con los campos E3 vacíos).
-- =====================================================================================================
CREATE VIEW bi.v_kpi_ficha AS
WITH e3 (codigo, descripcion, tablas_origen, usuario_responsable, decision, limitaciones, visualizacion, sql_verificacion) AS (
    VALUES
    ('IND01',
     'Porcentaje de las comunas vigentes de la DPA que tienen al menos un establecimiento observado en el corte (listado general o turno).',
     'mart.establecimientos_comuna (n_establecimientos), construida con LEFT JOIN desde dw.dim_territorio hacia dw.fact_establecimiento_diario',
     'P1 Jefatura de política de acceso a medicamentos (consulta: P2 Analista regional)',
     'Qué comunas sin oferta publicada se derivan a revisión regional (registro incompleto o ausencia real de oferta).',
     'Depende del día: el listado general varía entre 656 (domingo) y ~1.925 (lunes a viernes). Sin establecimiento publicado no prueba ausencia de oferta. El denominador depende del catálogo DPA (345 comunas).',
     'Tarjeta KPI con meta y brecha; barras de cobertura por región; tabla de comunas en 0.',
     'SELECT count(*) FILTER (WHERE n_establecimientos > 0) AS num, count(*) AS den FROM mart.establecimientos_comuna WHERE fecha_id = :fid;'),
    ('IND02',
     'Porcentaje de los establecimientos con comuna asignada que se ubica en el 10 % de comunas con más establecimientos (ceil(0,10 x 345) = 35 comunas).',
     'mart.establecimientos_comuna (n_establecimientos)',
     'P1 Jefatura de política de acceso a medicamentos',
     'Si la distribución territorial amerita medidas de focalización o incentivo fuera de las comunas concentradas.',
     'Sin datos de población: mide concentración de establecimientos, no acceso por habitante. Sensible al volumen del día.',
     'Tarjeta KPI; curva de concentración (barras ordenadas con acumulado).',
     'WITH c AS (SELECT n_establecimientos FROM mart.establecimientos_comuna WHERE fecha_id = :fid), top AS (SELECT n_establecimientos FROM c ORDER BY 1 DESC LIMIT (SELECT ceil(0.10 * count(*))::int FROM c)) SELECT (SELECT sum(n_establecimientos) FROM top) AS num, (SELECT sum(n_establecimientos) FROM c) AS den;'),
    ('IND03',
     'Menor porcentaje de comunas con al menos un establecimiento entre las 16 regiones (empate: menor código de región).',
     'mart.establecimientos_region (comunas_con_establecimiento, comunas_total, pct_cobertura_comunal)',
     'P1 Jefatura de política de acceso a medicamentos (ejecución regional: P2)',
     'Qué región se prioriza para revisión del registro o intervención.',
     'En regiones con pocas comunas una comuna mueve el valor 10 puntos (Aysén y Magallanes tienen 10 comunas en el catálogo). Solo informa la peor región.',
     'Tarjeta KPI con la región; barras de las 16 regiones con línea en 50 %.',
     'SELECT region, comunas_con_establecimiento AS num, comunas_total AS den FROM mart.establecimientos_region WHERE fecha_id = :fid ORDER BY pct_cobertura_comunal, cut_reg LIMIT 1;'),
    ('IND04',
     'Porcentaje de las comunas con al menos un establecimiento que tienen al menos un turno vigente (fecha del turno = fecha del corte).',
     'mart.establecimientos_comuna (n_turno_vigente, n_establecimientos); turno_vigente se origina en staging.minsal_establecimiento',
     'P2 Analista regional de salud',
     'En qué comunas solicitar verificación o corrección de la publicación de turnos.',
     'Depende de la hora de extracción (una carga a las 00:05 dio 1,33 %). Excluye turnos con fecha vencida. No captura farmacias 24 horas ni turnos compartidos entre comunas.',
     'Tarjeta KPI; barras apiladas por región (con y sin turno vigente); tabla de comunas sin turno.',
     'SELECT count(*) FILTER (WHERE n_turno_vigente > 0) AS num, count(*) FILTER (WHERE n_establecimientos > 0) AS den FROM mart.establecimientos_comuna WHERE fecha_id = :fid;'),
    ('IND05',
     'Porcentaje de los establecimientos observados con código CUT asignado (cruce por nombre exacto o alias verificado).',
     'dw.fact_establecimiento_diario (territorio_sk, estado_correspondencia)',
     'P4 Equipo de datos del proyecto',
     'Si los indicadores del corte se pueden publicar o si antes hay que verificar un alias nuevo y reprocesar desde raw.',
     'Mide coincidencia de nombre y región, no precisión geográfica. Un nombre nuevo de comuna lo baja hasta verificarlo (caso MARCHIGUE).',
     'Tarjeta KPI de control de calidad; tabla de establecimientos sin correspondencia.',
     'SELECT count(*) FILTER (WHERE territorio_sk <> 0) AS num, count(*) AS den FROM dw.fact_establecimiento_diario WHERE fecha_id = :fid;')
)
SELECT i.codigo,
       i.nombre,
       i.objetivo,
       e.descripcion,
       i.formula,
       'mart.calcular_indicadores(fecha) -> mart.indicador_valor (sql/06_indicadores.sql, E2)' AS procedimiento_oficial,
       e.sql_verificacion,
       e.tablas_origen,
       i.fuentes,
       i.periodicidad || ' (se recalcula en cada carga; disparo automático por Assets de Airflow)' AS periodicidad,
       CASE i.sentido_meta WHEN 'mayor_o_igual' THEN '≥ ' ELSE '≤ ' END || trim_scale(i.meta_valor)::text || ' %'
           || ' (umbral analítico propuesto)'                                                  AS meta,
       i.meta_fundamento                                                                       AS justificacion_meta,
       e.usuario_responsable,
       e.decision,
       e.limitaciones,
       i.unidad,
       e.visualizacion
FROM mart.indicador i
LEFT JOIN e3 e USING (codigo);

COMMENT ON VIEW bi.v_kpi_ficha IS 'E3: ficha de 15 campos por KPI (mart.indicador de la E2 + campos E3)';


-- =====================================================================================================
-- 6. bi.v_comuna_corte — agregado por comuna y corte (mart.establecimientos_comuna, E2), con clasificaciones.
--    Incluye las comunas con 0 establecimientos (así lo construye la E2 con LEFT JOIN desde dim_territorio).
-- =====================================================================================================
CREATE VIEW bi.v_comuna_corte AS
SELECT c.fecha_id,
       c.cut_com::text                                          AS cut_com,
       c.cut_reg::text                                          AS cut_reg,
       c.n_establecimientos,
       c.n_listado_general,
       c.n_turno                                                AS n_turno_publicado,
       c.n_turno_vigente,
       c.n_turno - c.n_turno_vigente                            AS n_turno_fecha_antigua,
       c.ranking_nacional,
       CASE WHEN c.n_establecimientos = 0  THEN '0'
            WHEN c.n_establecimientos = 1  THEN '1'
            WHEN c.n_establecimientos <= 5 THEN '2 a 5'
            WHEN c.n_establecimientos <= 20 THEN '6 a 20'
            ELSE 'Más de 20' END                                 AS tramo_establecimientos,
       CASE WHEN c.n_establecimientos = 0  THEN 1
            WHEN c.n_establecimientos = 1  THEN 2
            WHEN c.n_establecimientos <= 5 THEN 3
            WHEN c.n_establecimientos <= 20 THEN 4
            ELSE 5 END                                           AS tramo_orden,
       1                                                        AS es_comuna,
       (c.n_establecimientos > 0)::int                          AS con_oferta,
       (c.n_turno_vigente > 0)::int                             AS con_turno_vigente,
       (c.n_establecimientos > 0 AND c.n_turno_vigente = 0)::int AS con_oferta_sin_turno
FROM mart.establecimientos_comuna c;

COMMENT ON VIEW bi.v_comuna_corte IS 'E3: comunas por corte (mart.establecimientos_comuna) con tramos e indicadores 0/1';


-- =====================================================================================================
-- 7. bi.v_region_corte — agregado por región y corte (mart.establecimientos_region, E2).
--    cumple_umbral_ind03 compara cada región con la meta de IND03 leída de mart.indicador (no se escribe a mano).
-- =====================================================================================================
CREATE VIEW bi.v_region_corte AS
SELECT r.fecha_id,
       r.cut_reg::text                                                AS cut_reg,
       r.n_establecimientos,
       r.pct_del_total_nacional,
       r.comunas_total,
       r.comunas_con_establecimiento,
       r.comunas_total - r.comunas_con_establecimiento                AS comunas_sin_establecimiento,
       r.pct_cobertura_comunal,
       r.comunas_con_turno_vigente,
       r.comunas_con_establecimiento - r.comunas_con_turno_vigente    AS comunas_con_oferta_sin_turno,
       m.meta_valor                                                   AS umbral_ind03,
       (r.pct_cobertura_comunal >= m.meta_valor)::int                 AS cumple_umbral_ind03
FROM mart.establecimientos_region r
CROSS JOIN (SELECT meta_valor FROM mart.indicador WHERE codigo = 'IND03') m;

COMMENT ON VIEW bi.v_region_corte IS 'E3: regiones por corte (mart.establecimientos_region) y comparación con el umbral de IND03';


-- =====================================================================================================
-- 8. bi.v_establecimiento_corte — detalle trazable: una fila por HECHO (dw.fact_establecimiento_diario),
--    que es la base de IND05 y de los agregados de mart. Los atributos descriptivos se toman de staging
--    del MISMO día (dim_establecimiento es SCD 1 y guarda solo la versión más reciente).
-- =====================================================================================================
CREATE VIEW bi.v_establecimiento_corte AS
SELECT f.fecha_id,
       e.local_id,
       coalesce(s.nombre, e.nombre)                                   AS nombre,
       CASE coalesce(s.tipo_establecimiento, e.tipo_establecimiento)
            WHEN 'farmacia'             THEN 'Farmacia'
            WHEN 'botiquin'             THEN 'Botiquín'
            WHEN 'almacen_farmaceutico' THEN 'Almacén farmacéutico'
            WHEN 'vacunatorio'          THEN 'Vacunatorio'
            ELSE coalesce(s.tipo_establecimiento, e.tipo_establecimiento) END AS tipo_establecimiento,
       coalesce(s.direccion, e.direccion)                             AS direccion,
       coalesce(s.telefono, e.telefono)                               AS telefono,
       coalesce(s.localidad, e.localidad)                             AS localidad,
       t.cut_com::text                                                AS cut_com,
       s.comuna_origen                                                AS comuna_segun_minsal,
       CASE WHEN f.en_listado_general THEN 'Sí' ELSE 'No' END         AS en_listado_general,
       CASE WHEN f.en_turno THEN 'Sí' ELSE 'No' END                   AS en_turnos,
       CASE WHEN f.turno_vigente THEN 'Turno vigente'
            WHEN f.en_turno      THEN 'Turno con fecha antigua'
            ELSE 'Sin turno publicado' END                            AS estado_turno,
       f.turno_vigente::int                                           AS turno_vigente,
       s.fecha_fuente,
       CASE f.estado_correspondencia
            WHEN 'exacto'                 THEN 'Nombre exacto'
            WHEN 'alias'                  THEN 'Alias verificado'
            WHEN 'sin_correspondencia'    THEN 'Sin correspondencia'
            WHEN 'region_inconsistente'   THEN 'Región inconsistente'
            WHEN 'catalogo_no_disponible' THEN 'Catálogo no disponible'
            ELSE f.estado_correspondencia END                         AS correspondencia_territorial,
       CASE s.estado_coordenada
            WHEN 'valida'           THEN 'Válida'
            WHEN 'corregida'        THEN 'Corregida'
            WHEN 'vacia'            THEN 'Vacía'
            WHEN 'formato_invalido' THEN 'Formato inválido'
            WHEN 'fuera_de_rango'   THEN 'Fuera de rango'
            ELSE s.estado_coordenada END                              AS estado_coordenada,
       f.coordenada_valida::int                                       AS coordenada_valida,
       s.latitud,
       s.longitud,
       f.cargado_en AT TIME ZONE 'America/Santiago'                   AS cargado_en_dw_chile
FROM dw.fact_establecimiento_diario f
JOIN dw.dim_fecha d           ON d.fecha_id = f.fecha_id
JOIN dw.dim_establecimiento e ON e.establecimiento_sk = f.establecimiento_sk
JOIN dw.dim_territorio t      ON t.territorio_sk = f.territorio_sk
LEFT JOIN staging.minsal_establecimiento s
       ON s.fecha_observacion = d.fecha AND s.local_id = e.local_id;

COMMENT ON VIEW bi.v_establecimiento_corte IS 'E3: un establecimiento por corte (hecho del dw) con atributos del día y estados de calidad';


-- =====================================================================================================
-- 9. bi.v_ejecucion_etl — una fila por ejecución de DAG (audit.etl_audit, E2), con el estado FINAL de cada
--    tarea (último intento). Permite mostrar qué ejecución produjo los datos y cuánto demoró.
-- =====================================================================================================
CREATE VIEW bi.v_ejecucion_etl AS
WITH ultimo_intento AS (
    SELECT DISTINCT ON (dag_id, run_id, task_id)
           dag_id, run_id, task_id, estado, inicio, fin, fecha_observacion
    FROM audit.etl_audit
    ORDER BY dag_id, run_id, task_id, intento DESC, inicio DESC
),
intentos AS (
    SELECT dag_id, run_id, count(*) FILTER (WHERE estado = 'fallido') AS intentos_fallidos
    FROM audit.etl_audit
    GROUP BY dag_id, run_id
)
SELECT u.dag_id,
       u.run_id,
       max(u.fecha_observacion)                                         AS fecha_observacion,
       min(u.inicio) AT TIME ZONE 'America/Santiago'                    AS inicio_chile,
       max(u.fin)    AT TIME ZONE 'America/Santiago'                    AS fin_chile,
       round(extract(epoch FROM max(u.fin) - min(u.inicio))::numeric, 1) AS duracion_s,
       count(*)                                                         AS tareas,
       CASE WHEN bool_or(u.estado = 'fallido')                          THEN 'Fallido'
            WHEN bool_or(u.estado = 'en_ejecucion' AND u.inicio < now() - interval '1 hour') THEN 'Interrumpido'
            WHEN bool_or(u.estado = 'en_ejecucion')                     THEN 'En ejecución'
            WHEN bool_and(u.estado = 'omitido')                         THEN 'Omitido'
            WHEN bool_or(u.estado = 'omitido')                          THEN 'Éxito con tareas omitidas'
            ELSE 'Éxito' END                                            AS estado_final,
       i.intentos_fallidos
FROM ultimo_intento u
JOIN intentos i USING (dag_id, run_id)
GROUP BY u.dag_id, u.run_id, i.intentos_fallidos;

COMMENT ON VIEW bi.v_ejecucion_etl IS 'E3: ejecuciones de los DAGs (audit.etl_audit) con estado final y duración';


-- =====================================================================================================
-- 10. bi.v_actualizacion — una fila: frescura de los datos. consultado_en_chile = momento en que Qlik
--     leyó la vista, es decir, la hora de la última RECARGA de la app.
-- =====================================================================================================
CREATE VIEW bi.v_actualizacion AS
SELECT (SELECT max(d.fecha) FROM dw.fact_establecimiento_diario f JOIN dw.dim_fecha d USING (fecha_id)) AS ultimo_corte,
       (SELECT max(d.fecha) FROM mart.indicador_valor v JOIN dw.dim_fecha d USING (fecha_id))          AS ultimo_corte_con_kpi,
       (SELECT count(DISTINCT fecha_id) FROM dw.fact_establecimiento_diario)                           AS cortes_disponibles,
       (SELECT max(fecha_observacion) FROM staging.dpa_comuna WHERE vigente)                            AS ultimo_catalogo_dpa,
       (SELECT max(fin) FROM audit.etl_audit
         WHERE dag_id = 'etl_minsal' AND etapa = 'carga_dw' AND estado = 'exito')
           AT TIME ZONE 'America/Santiago'                                                              AS ultima_carga_minsal_chile,
       (SELECT max(fin) FROM audit.etl_audit
         WHERE dag_id = 'calcular_indicadores' AND etapa = 'calculo_kpi' AND estado = 'exito')
           AT TIME ZONE 'America/Santiago'                                                              AS ultimo_calculo_kpi_chile,
       now() AT TIME ZONE 'America/Santiago'                                                            AS consultado_en_chile;

COMMENT ON VIEW bi.v_actualizacion IS 'E3: frescura de los datos y hora de la consulta (= hora de la recarga de Qlik)';
