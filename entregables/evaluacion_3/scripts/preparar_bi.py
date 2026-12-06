"""Prepara la capa BI de la Evaluación 3 (esquema bi + rol bi_lector) y la verifica.

Pasos (todos idempotentes: se puede ejecutar las veces que haga falta):
  1. Crea entregables/evaluacion_3/.env desde .env.example con una contraseña aleatoria (solo si no existe).
  2. Como SUPERUSUARIO de PostgreSQL: crea o actualiza el rol bi_lector (LOGIN, sin privilegios especiales,
     transacciones de solo lectura por defecto, máximo 5 conexiones). La contraseña se cifra (SCRAM-SHA-256)
     en este equipo antes de enviarla: el texto plano no viaja al servidor ni puede quedar en sus registros.
  3. Como DUEÑO de la base (el rol de aplicación de la E2): crea el esquema bi, sus vistas y los permisos,
     en UNA transacción (si algo falla no queda nada a medias).
  4. Verifica (a) como bi_lector: lee cada vista y comprueba que NO puede leer la E2, escribir ni crear objetos;
     (b) como dueño: compara las vistas con las tablas de la E2 (mismos KPIs, mismas filas).

No imprime contraseñas. No modifica objetos de la E2 (raw, staging, dw, mart, audit).
Las credenciales de administración se leen del .env de la E2 (raíz del proyecto), igual que el ETL.

Uso, desde la raíz del proyecto y con PostgreSQL encendido:
    .\\.venv\\Scripts\\python.exe entregables\\evaluacion_3\\scripts\\preparar_bi.py
    .\\.venv\\Scripts\\python.exe entregables\\evaluacion_3\\scripts\\preparar_bi.py --solo-verificar
Código de salida: 0 si todas las verificaciones pasan; 1 si alguna falla.
"""
from __future__ import annotations

import argparse
import os
import re
import secrets
import sys
from pathlib import Path

E3_DIR = Path(__file__).resolve().parents[1]
ROOT = E3_DIR.parents[1]
sys.path.insert(0, str(ROOT))  # para importar src/ de la E2

import psycopg  # noqa: E402
from psycopg import errors, sql  # noqa: E402

from src.config.settings import read_dotenv  # noqa: E402
from src.database.connection import params_from_env  # noqa: E402

ROL = "bi_lector"
SQL_E3 = ("01_esquema_bi.sql", "02_vistas_bi.sql", "03_permisos_bi.sql")
VISTAS = ("v_corte", "v_region", "v_territorio", "v_kpi_valor", "v_kpi_ficha", "v_comuna_corte",
          "v_region_corte", "v_establecimiento_corte", "v_ejecucion_etl", "v_actualizacion")
# Atributos del rol: lo que NO puede hacer queda explícito (aunque sean los valores por defecto).
ATRIBUTOS_ROL = "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT CONNECTION LIMIT 5"
AJUSTES_ROL = (("default_transaction_read_only", "on"), ("statement_timeout", "120s"), ("search_path", "bi"))


# ------------------------------------------------------------------------------------------------ credenciales
def asegurar_env_e3(crear: bool) -> str:
    """Devuelve la contraseña de bi_lector; si crear=True y el .env de la E3 no existe, lo crea. No la imprime."""
    destino = E3_DIR / ".env"
    if crear and not destino.exists():
        texto = (E3_DIR / ".env.example").read_text(encoding="utf-8")
        # hex: sin caracteres que haya que escapar al escribirla en el diálogo de conexión de Qlik.
        texto = texto.replace("cambiar_password_bi", secrets.token_hex(16))
        if re.search(r"cambiar_\w+", texto):
            raise SystemExit("Quedaron valores 'cambiar_' sin reemplazar en .env.example de la E3")
        destino.write_text(texto, encoding="utf-8", newline="\n")
        print(f"Creado {destino.relative_to(ROOT)} con una contraseña aleatoria (no se muestra).")
    password = read_dotenv(destino).get("BI_LECTOR_PASSWORD", "")
    if not password or password.startswith("cambiar_"):
        raise SystemExit(f"BI_LECTOR_PASSWORD no está definida en {destino.relative_to(ROOT)}")
    return password


def conectar(user: str, password: str, autocommit: bool = False) -> psycopg.Connection:
    """Conexión a la base 'farmacias' con el host y puerto de la E2, y el usuario indicado."""
    base = params_from_env()
    return psycopg.connect(host=base.host, port=base.port, dbname=base.dbname, user=user, password=password,
                           connect_timeout=15, autocommit=autocommit, application_name="preparar_bi_e3")


# ------------------------------------------------------------------------------------------------ preparación
def preparar_rol(password: str) -> None:
    env = {**read_dotenv(), **os.environ}
    with conectar(env["POSTGRES_USER"], env["POSTGRES_PASSWORD"]) as su:
        if su.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROL,)).fetchone() is None:
            su.execute(sql.SQL("CREATE ROLE {}").format(sql.Identifier(ROL)))
            print(f"Rol {ROL} creado.")
        verificador = su.pgconn.encrypt_password(password.encode(), ROL.encode(), b"scram-sha-256").decode()
        su.execute(sql.SQL("ALTER ROLE {} WITH " + ATRIBUTOS_ROL + " PASSWORD {}")
                   .format(sql.Identifier(ROL), sql.Literal(verificador)))
        for parametro, valor in AJUSTES_ROL:
            su.execute(sql.SQL("ALTER ROLE {} SET {} = {}")
                       .format(sql.Identifier(ROL), sql.Identifier(parametro), sql.Literal(valor)))
        su.commit()
    print(f"Rol {ROL}: atributos, contraseña y ajustes de sesión actualizados.")


def preparar_esquema() -> None:
    with params_from_env().connect() as conn:
        for nombre in SQL_E3:
            conn.execute((E3_DIR / "sql" / nombre).read_text(encoding="utf-8"))
        conn.commit()
    print("Esquema bi, vistas y permisos aplicados (una transacción):", ", ".join(SQL_E3))


# ------------------------------------------------------------------------------------------------ verificación
class Resultado:
    def __init__(self) -> None:
        self.fallas = 0

    def check(self, nombre: str, ok: bool, detalle: str = "") -> None:
        self.fallas += not ok
        print(f"  [{'OK' if ok else 'FALLA'}] {nombre}" + (f" — {detalle}" if detalle else ""))


def verificar_lector(password: str, r: Resultado) -> None:
    print(f"\n(a) Conectado como {ROL}")
    with conectar(ROL, password) as lec:
        usuario, superu, ro, ruta = lec.execute(
            "SELECT current_user, current_setting('is_superuser'), current_setting('transaction_read_only'),"
            " current_setting('search_path')").fetchone()
        lec.rollback()
        r.check("sesión de bi_lector", usuario == ROL and superu == "off",
                f"usuario={usuario}, superusuario={superu}")
        r.check("solo lectura por defecto", ro == "on", f"transaction_read_only={ro}, search_path={ruta}")

        for vista in VISTAS:
            try:
                n = lec.execute(sql.SQL("SELECT count(*) FROM bi.{}").format(sql.Identifier(vista))).fetchone()[0]
                r.check(f"lee bi.{vista}", True, f"{n} filas")
            except psycopg.Error as e:
                r.check(f"lee bi.{vista}", False, type(e).__name__)
            lec.rollback()

        negativos = (
            ("NO lee mart.indicador_valor", "SELECT 1 FROM mart.indicador_valor LIMIT 1", errors.InsufficientPrivilege),
            ("NO lee dw.fact_establecimiento_diario", "SELECT 1 FROM dw.fact_establecimiento_diario LIMIT 1",
             errors.InsufficientPrivilege),
            ("NO lee staging.minsal_establecimiento", "SELECT 1 FROM staging.minsal_establecimiento LIMIT 1",
             errors.InsufficientPrivilege),
            ("NO lee raw.api_respuesta", "SELECT 1 FROM raw.api_respuesta LIMIT 1", errors.InsufficientPrivilege),
            ("NO lee audit.etl_audit", "SELECT 1 FROM audit.etl_audit LIMIT 1", errors.InsufficientPrivilege),
            ("NO ejecuta mart.calcular_indicadores", "SELECT mart.calcular_indicadores(current_date)",
             errors.InsufficientPrivilege),
            ("NO escribe con la sesión por defecto", "CREATE TEMP TABLE _prueba (i int)",
             errors.ReadOnlySqlTransaction),
            ("NO crea tablas en bi (aun pidiendo READ WRITE)",
             "SET TRANSACTION READ WRITE; CREATE TABLE bi._prueba (i int)", errors.InsufficientPrivilege),
            ("NO crea tablas en public (aun pidiendo READ WRITE)",
             "SET TRANSACTION READ WRITE; CREATE TABLE public._prueba (i int)", errors.InsufficientPrivilege),
            ("NO crea tablas temporales (aun pidiendo READ WRITE)",
             "SET TRANSACTION READ WRITE; CREATE TEMP TABLE _prueba (i int)", errors.InsufficientPrivilege),
        )
        for nombre, consulta, esperado in negativos:
            try:
                lec.execute(consulta)
                r.check(nombre, False, "se permitió")
            except psycopg.Error as e:
                r.check(nombre, isinstance(e, esperado), f"rechazado: {type(e).__name__}")
            lec.rollback()


# Consultas de consistencia (como dueño, solo lectura). Cada una devuelve (esperado, obtenido).
CONSISTENCIA = (
    ("v_kpi_valor tiene todas las filas de mart.indicador_valor",
     "SELECT (SELECT count(*) FROM mart.indicador_valor), (SELECT count(*) FROM bi.v_kpi_valor)"),
    ("v_kpi_valor copia valor, numerador, denominador y cumple_meta sin cambios",
     """SELECT (SELECT count(*) FROM mart.indicador_valor),
               (SELECT count(*) FROM bi.v_kpi_valor b JOIN mart.indicador_valor m USING (fecha_id, codigo)
                WHERE b.valor = m.valor AND b.numerador = m.numerador AND b.denominador = m.denominador
                  AND b.cumple_meta = m.cumple_meta::int)"""),
    ("brecha_pp >= 0 exactamente cuando cumple la meta",
     "SELECT 0, (SELECT count(*) FROM bi.v_kpi_valor WHERE (brecha_pp >= 0) <> (cumple_meta = 1))"),
    ("region_minima de IND03 es la región cuyo % es el valor de IND03",
     """SELECT (SELECT count(*) FROM bi.v_kpi_valor WHERE codigo = 'IND03'),
               (SELECT count(*) FROM bi.v_kpi_valor k
                JOIN bi.v_region_corte r ON r.fecha_id = k.fecha_id AND r.pct_cobertura_comunal = k.valor
                JOIN bi.v_region g ON g.cut_reg = r.cut_reg AND g.region_corta = k.region_minima
                WHERE k.codigo = 'IND03')"""),
    ("IND01 recalculado desde v_comuna_corte = valor oficial (lo que hará Qlik)",
     """SELECT (SELECT count(*) FROM bi.v_kpi_valor WHERE codigo = 'IND01'),
               (SELECT count(*) FROM bi.v_kpi_valor k
                JOIN (SELECT fecha_id, sum(con_oferta) AS num, count(*) AS den FROM bi.v_comuna_corte GROUP BY 1) c
                  USING (fecha_id)
                WHERE k.codigo = 'IND01' AND k.numerador = c.num AND k.denominador = c.den)"""),
    ("IND04 recalculado desde v_comuna_corte = valor oficial",
     """SELECT (SELECT count(*) FROM bi.v_kpi_valor WHERE codigo = 'IND04'),
               (SELECT count(*) FROM bi.v_kpi_valor k
                JOIN (SELECT fecha_id, sum(con_turno_vigente) AS num, sum(con_oferta) AS den
                      FROM bi.v_comuna_corte GROUP BY 1) c USING (fecha_id)
                WHERE k.codigo = 'IND04' AND k.numerador = c.num AND k.denominador = c.den)"""),
    ("IND05 recalculado desde v_establecimiento_corte = valor oficial",
     """SELECT (SELECT count(*) FROM bi.v_kpi_valor WHERE codigo = 'IND05'),
               (SELECT count(*) FROM bi.v_kpi_valor k
                JOIN (SELECT fecha_id, count(*) FILTER (WHERE cut_com <> '00000') AS num, count(*) AS den
                      FROM bi.v_establecimiento_corte GROUP BY 1) e USING (fecha_id)
                WHERE k.codigo = 'IND05' AND k.numerador = e.num AND k.denominador = e.den)"""),
    ("v_comuna_corte = mart.establecimientos_comuna (filas)",
     "SELECT (SELECT count(*) FROM mart.establecimientos_comuna), (SELECT count(*) FROM bi.v_comuna_corte)"),
    ("v_region_corte = mart.establecimientos_region (filas)",
     "SELECT (SELECT count(*) FROM mart.establecimientos_region), (SELECT count(*) FROM bi.v_region_corte)"),
    ("v_establecimiento_corte = dw.fact_establecimiento_diario (filas)",
     "SELECT (SELECT count(*) FROM dw.fact_establecimiento_diario), (SELECT count(*) FROM bi.v_establecimiento_corte)"),
    ("cada hecho encuentra sus atributos del mismo día en staging",
     "SELECT 0, (SELECT count(*) FROM bi.v_establecimiento_corte WHERE comuna_segun_minsal IS NULL)"),
    ("v_corte tiene un corte por fecha con hechos",
     "SELECT (SELECT count(DISTINCT fecha_id) FROM dw.fact_establecimiento_diario), (SELECT count(*) FROM bi.v_corte)"),
    ("cada corte tiene la hora de su foto de locales y de turnos",
     "SELECT 0, (SELECT count(*) FROM bi.v_corte WHERE extraido_locales_chile IS NULL OR extraido_turnos_chile IS NULL)"),
    ("todas las regiones tienen nombre corto y orden norte-sur",
     "SELECT 0, (SELECT count(*) FROM bi.v_region WHERE orden_norte_sur = 98)"),
    ("v_territorio = dw.dim_territorio (filas)",
     "SELECT (SELECT count(*) FROM dw.dim_territorio), (SELECT count(*) FROM bi.v_territorio)"),
    ("v_kpi_ficha: una ficha completa por KPI (ningún campo vacío)",
     """SELECT (SELECT count(*) FROM mart.indicador),
               (SELECT count(*) FROM bi.v_kpi_ficha f WHERE num_nulls(f.codigo, f.nombre, f.objetivo, f.descripcion,
                f.formula, f.procedimiento_oficial, f.sql_verificacion, f.tablas_origen, f.fuentes, f.periodicidad,
                f.meta, f.justificacion_meta, f.usuario_responsable, f.decision, f.limitaciones, f.unidad,
                f.visualizacion) = 0)"""),
    ("v_actualizacion: último corte = última fecha con hechos",
     """SELECT (SELECT max(d.fecha)::text FROM dw.fact_establecimiento_diario JOIN dw.dim_fecha d USING (fecha_id)),
               (SELECT ultimo_corte::text FROM bi.v_actualizacion)"""),
)


def verificar_consistencia(r: Resultado) -> None:
    print("\n(b) Consistencia de las vistas con las tablas de la E2 (como dueño, solo lectura)")
    with params_from_env().connect() as conn:
        conn.read_only = True
        for nombre, consulta in CONSISTENCIA:
            esperado, obtenido = conn.execute(consulta).fetchone()
            r.check(nombre, esperado == obtenido, f"esperado={esperado}, obtenido={obtenido}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--solo-verificar", action="store_true", help="no crea ni modifica nada; solo verifica")
    args = parser.parse_args()

    password = asegurar_env_e3(crear=not args.solo_verificar)
    if not args.solo_verificar:
        preparar_rol(password)
        preparar_esquema()

    r = Resultado()
    verificar_lector(password, r)
    verificar_consistencia(r)
    print(f"\nResultado: {'TODO OK' if r.fallas == 0 else f'{r.fallas} verificación(es) con FALLA'}")
    return 0 if r.fallas == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
