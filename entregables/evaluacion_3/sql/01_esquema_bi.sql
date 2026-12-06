-- 01_esquema_bi.sql — Evaluación 3: esquema de la capa BI.
--
-- Se ejecuta como DUEÑO de la base 'farmacias' (el rol de aplicación de la E2), no como superusuario.
-- Idempotente. No modifica ningún objeto de la E2 (raw, staging, dw, mart, audit).
--
-- El esquema 'bi' contiene SOLO VISTAS de lectura para Qlik Sense:
--   - Los KPIs NO se recalculan aquí: se leen desde mart.indicador_valor (mart.calcular_indicadores, E2).
--   - El rol de Qlik (bi_lector) tiene permiso sobre este esquema y sobre nada más.
--   - Las vistas se ejecutan con los privilegios de su dueño, por eso bi_lector no necesita acceso a mart/dw/staging/raw.
CREATE SCHEMA IF NOT EXISTS bi;

COMMENT ON SCHEMA bi IS
    'E3 INF-522: vistas de solo lectura que alimentan Qlik Sense (Dashboard, Analysis, Reporting). No recalculan KPIs.';
