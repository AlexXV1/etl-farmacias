-- 03_permisos_bi.sql — Evaluación 3: permisos del rol de lectura de Qlik (bi_lector).
--
-- Se ejecuta como DUEÑO de la base 'farmacias', después de 02_vistas_bi.sql y con el rol ya creado
-- (lo crea el superusuario en scripts/preparar_bi.py, porque el dueño de la base no puede crear roles).
-- Idempotente.
--
-- Principio de mínimo privilegio: bi_lector puede conectarse a la base y leer las vistas del esquema bi.
-- Nada más: ni raw, ni staging, ni dw, ni mart, ni audit; ni crear objetos, ni tablas temporales.
-- La E2 ya ejecutó REVOKE ALL ON DATABASE ... FROM PUBLIC: por eso hace falta el GRANT CONNECT explícito.

DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO bi_lector', current_database());
END
$$;

-- Nadie más que el dueño y bi_lector usa el esquema bi.
REVOKE ALL ON SCHEMA bi FROM PUBLIC;
GRANT USAGE ON SCHEMA bi TO bi_lector;

-- Lectura de las vistas actuales...
REVOKE ALL ON ALL TABLES IN SCHEMA bi FROM PUBLIC;
GRANT SELECT ON ALL TABLES IN SCHEMA bi TO bi_lector;

-- ...y de las que se creen después en bi (02_vistas_bi.sql las borra y vuelve a crear).
ALTER DEFAULT PRIVILEGES IN SCHEMA bi GRANT SELECT ON TABLES TO bi_lector;
