r"""Herramientas del agente conversacional de la E3: 7 consultas FIJAS de solo lectura sobre el esquema `bi`.

Son lo único que el agente puede hacer con la base. Cada herramienta:
  1. valida sus parámetros contra listas cerradas (código de KPI, región, condición, corte existente);
  2. ejecuta un SELECT fijo y parametrizado (los valores viajan como parámetros, nunca concatenados al SQL) con el
     usuario `bi_lector`, en una sesión de SOLO LECTURA y con statement_timeout de 5 s;
  3. devuelve al modelo las filas y la fuente (vistas y corte), y deja en un registro el SQL exacto ejecutado, que
     agente.py imprime en el bloque «Origen».

No hay herramienta de SQL libre: lo que estas consultas no cubren, el agente no lo puede responder.
La contraseña de bi_lector se lee de entregables/evaluacion_3/.env (no versionado) y nunca se devuelve ni se imprime.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg import ClientCursor

E3_DIR = Path(__file__).resolve().parents[1]
RAIZ = E3_DIR.parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from src.config.settings import read_dotenv  # noqa: E402
from src.database.connection import params_from_env  # noqa: E402

PUERTO_DEMO = "5434"
MAX_FILAS = 60          # filas que se entregan al modelo por consulta (el total se informa aparte)
TIMEOUT_MS = 5000

CODIGOS_KPI = ("IND01", "IND02", "IND03", "IND04", "IND05")
CONDICIONES = ("todas", "sin_oferta", "con_oferta_sin_turno", "turno_fecha_antigua")

# Las 16 regiones con su nombre corto, igual que bi.v_region (sql/02_vistas_bi.sql). Fijas: no dependen de los datos,
# así la definición de las herramientas es la misma aunque la base esté vacía (demostración).
REGIONES = {
    "15": "Arica y Parinacota", "01": "Tarapacá", "02": "Antofagasta", "03": "Atacama", "04": "Coquimbo",
    "05": "Valparaíso", "13": "Metropolitana", "06": "O'Higgins", "07": "Maule", "16": "Ñuble", "08": "Biobío",
    "09": "La Araucanía", "14": "Los Ríos", "10": "Los Lagos", "11": "Aysén", "12": "Magallanes",
}
_ALIAS_REGION = {
    "rm": "13", "metropolitana de santiago": "13", "santiago": "13", "region metropolitana": "13",
    "libertador general bernardo o higgins": "06", "ohiggins": "06", "bio bio": "08", "biobio": "08",
    "araucania": "09", "aysen del general carlos ibanez del campo": "11", "aisen": "11",
    "magallanes y de la antartica chilena": "12", "magallanes y la antartica chilena": "12",
}


class ErrorParametro(ValueError):
    """Parámetro inválido: se devuelve al modelo como tool_result con is_error, para que corrija la llamada."""


# ----------------------------------------------------------------------------------------------------------------------
# Conexión
# ----------------------------------------------------------------------------------------------------------------------
def usar_base_demo() -> None:
    """Apunta a la base AISLADA de la demostración (127.0.0.1:5434), como demo/demo.ps1."""
    os.environ["FARMACIAS_DB_PORT"] = PUERTO_DEMO


def destino() -> str:
    """host:puerto/base, sin usuario ni contraseña (para mostrar en pantalla)."""
    p = params_from_env()
    return f"{p.host}:{p.port}/{p.dbname}"


def _conectar() -> psycopg.Connection:
    base = params_from_env()  # host, puerto y nombre de la base (del .env de la E2); NO se usa su usuario
    clave = read_dotenv(E3_DIR / ".env").get("BI_LECTOR_PASSWORD")
    if not clave:
        raise RuntimeError("Falta BI_LECTOR_PASSWORD en entregables/evaluacion_3/.env (ver .env.example y "
                           "scripts/preparar_bi.py).")
    conn = psycopg.connect(
        host=base.host, port=base.port, dbname=base.dbname, user="bi_lector", password=clave,
        connect_timeout=10, application_name="agente_bi",
        options=f"-c statement_timeout={TIMEOUT_MS} -c default_transaction_read_only=on",
    )
    conn.read_only = True
    return conn


# ----------------------------------------------------------------------------------------------------------------------
# Registro de lo ejecutado (bloque «Origen»)
# ----------------------------------------------------------------------------------------------------------------------
@dataclass
class Consulta:
    sql: str          # SQL exacto ejecutado, con los parámetros ya escritos (se puede copiar y ejecutar)
    filas: int


@dataclass
class Registro:
    herramienta: str
    parametros: dict
    vistas: list[str] = field(default_factory=list)
    consultas: list[Consulta] = field(default_factory=list)
    error: str | None = None


@dataclass
class Resultado:
    contenido: str     # JSON que recibe el modelo
    es_error: bool
    registro: Registro


def _consultar(conn: psycopg.Connection, registro: Registro, sql: str, params: dict | None = None) -> list[dict]:
    params = params or {}
    texto = ClientCursor(conn).mogrify(sql, params)            # solo para mostrar: no ejecuta nada
    cur = conn.execute(sql, params)                            # ejecución con parámetros del lado del servidor
    columnas = [d.name for d in cur.description]
    filas = [dict(zip(columnas, f)) for f in cur.fetchall()]
    registro.consultas.append(Consulta(sql=_una_linea(texto), filas=len(filas)))
    return filas


def _una_linea(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def _json(valor) -> str:
    def convertir(v):
        if isinstance(v, Decimal):
            return str(v)
        if isinstance(v, (dt.datetime, dt.date)):
            return v.isoformat(sep=" ", timespec="seconds") if isinstance(v, dt.datetime) else v.isoformat()
        raise TypeError(type(v).__name__)
    return json.dumps(valor, ensure_ascii=False, default=convertir)


# ----------------------------------------------------------------------------------------------------------------------
# Validación de parámetros
# ----------------------------------------------------------------------------------------------------------------------
def _normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    t = re.sub(r"^\s*(region|reg)\s+(de\s+la\s+|del\s+|de\s+)?", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _cut_region(region) -> str | None:
    if region is None:
        return None
    if not isinstance(region, str) or not region.strip():
        raise ErrorParametro("region debe ser un texto con el nombre de la región.")
    clave = _normalizar(region)
    for cut, nombre in REGIONES.items():
        if clave in (_normalizar(nombre), cut, str(int(cut))):
            return cut
    if clave in _ALIAS_REGION:
        return _ALIAS_REGION[clave]
    raise ErrorParametro(f"Región desconocida: {region!r}. Valores válidos: {', '.join(REGIONES.values())}.")


def _codigo_kpi(codigo, obligatorio: bool) -> str | None:
    if codigo is None:
        if obligatorio:
            raise ErrorParametro("codigo es obligatorio (IND01 a IND05).")
        return None
    c = str(codigo).strip().upper().replace(" ", "")
    if re.fullmatch(r"IND\d", c):
        c = "IND0" + c[-1]
    if c not in CODIGOS_KPI:
        raise ErrorParametro(f"Código de KPI desconocido: {codigo!r}. Valores válidos: {', '.join(CODIGOS_KPI)}.")
    return c


def _fecha_id(corte) -> int | None:
    """Acepta AAAA-MM-DD, DD-MM-AAAA o DD/MM/AAAA. None = último corte con KPI."""
    if corte is None or (isinstance(corte, str) and corte.strip().lower() in ("", "ultimo", "último")):
        return None
    if not isinstance(corte, str):
        raise ErrorParametro("corte debe ser un texto con formato AAAA-MM-DD.")
    s = corte.strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s) or None
    if m:
        a, me, d = m.groups()
    else:
        m = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", s)
        if not m:
            raise ErrorParametro(f"Fecha de corte inválida: {corte!r}. Use AAAA-MM-DD.")
        d, me, a = m.groups()
    try:
        fecha = dt.date(int(a), int(me), int(d))
    except ValueError:
        raise ErrorParametro(f"Fecha de corte inválida: {corte!r}.") from None
    return int(fecha.strftime("%Y%m%d"))


def _texto(valor, nombre: str, maximo: int = 60) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor.strip():
        raise ErrorParametro(f"{nombre} debe ser un texto no vacío.")
    if len(valor) > maximo:
        raise ErrorParametro(f"{nombre} es demasiado largo (máximo {maximo} caracteres).")
    return valor.strip()


def _sin_claves_extra(entrada: dict, permitidas: set[str]) -> None:
    extra = set(entrada) - permitidas
    if extra:
        raise ErrorParametro(f"Parámetros no reconocidos: {', '.join(sorted(extra))}. "
                             f"Parámetros válidos: {', '.join(sorted(permitidas)) or '(ninguno)'}.")


# Último corte con KPI: el mismo criterio para todas las herramientas (los agregados de mart y los KPI se calculan juntos).
_ULTIMO = "(SELECT max(fecha_id) FROM bi.v_kpi_valor)"


def _cortes_disponibles(conn, registro: Registro) -> list[str]:
    filas = _consultar(conn, registro, "SELECT fecha::text AS corte FROM bi.v_corte ORDER BY fecha_id")
    return [f["corte"] for f in filas]


def _sin_filas(conn, registro: Registro, fid: int | None) -> dict:
    """Respuesta cuando la consulta no trae filas: o la base está vacía, o el corte pedido no existe."""
    disponibles = _cortes_disponibles(conn, registro)
    if not disponibles:
        return {"sin_datos": True,
                "mensaje": "La base no tiene cortes cargados: las vistas BI están vacías. Hay que ejecutar el ETL."}
    if fid is not None:
        raise ErrorParametro(f"No hay datos para el corte {str(fid)[:4]}-{str(fid)[4:6]}-{str(fid)[6:]}. "
                             f"Cortes disponibles: {', '.join(disponibles)}.")
    return {"sin_datos": True, "mensaje": "Hay cortes cargados, pero todavía no se calculan sus KPI."}


# ----------------------------------------------------------------------------------------------------------------------
# Las 7 herramientas
# ----------------------------------------------------------------------------------------------------------------------
def listar_cortes(conn, registro: Registro) -> dict:
    registro.vistas = ["bi.v_corte", "bi.v_kpi_valor", "bi.v_actualizacion"]
    cortes = _consultar(conn, registro, """
        SELECT c.fecha::text AS corte, c.etiqueta_corte, c.tipo_dia, c.n_establecimientos,
               to_char(c.extraido_locales_chile, 'YYYY-MM-DD HH24:MI') AS foto_listado_general_chile,
               to_char(c.extraido_turnos_chile,  'YYYY-MM-DD HH24:MI') AS foto_turnos_chile,
               EXISTS (SELECT 1 FROM bi.v_kpi_valor k WHERE k.fecha_id = c.fecha_id) AS tiene_kpi
        FROM bi.v_corte c
        ORDER BY c.fecha_id""")
    if not cortes:
        return {"sin_datos": True,
                "mensaje": "La base no tiene cortes cargados: las vistas BI están vacías. Hay que ejecutar el ETL."}
    actualizacion = _consultar(conn, registro, """
        SELECT ultimo_corte::text, ultimo_corte_con_kpi::text, cortes_disponibles,
               to_char(ultima_carga_minsal_chile, 'YYYY-MM-DD HH24:MI') AS ultima_carga_minsal_chile,
               to_char(ultimo_calculo_kpi_chile,  'YYYY-MM-DD HH24:MI') AS ultimo_calculo_kpi_chile
        FROM bi.v_actualizacion""")
    return {"fuente": "bi.v_corte, bi.v_actualizacion", "cortes": cortes, "actualizacion": actualizacion[0]}


def consultar_kpi(conn, registro: Registro, codigo=None, corte=None) -> dict:
    cod, fid = _codigo_kpi(codigo, obligatorio=False), _fecha_id(corte)
    registro.vistas = ["bi.v_kpi_valor", "bi.v_corte"]
    filas = _consultar(conn, registro, f"""
        SELECT k.codigo, k.kpi_nombre, c.fecha::text AS corte, c.etiqueta_corte, k.valor, k.unidad,
               k.numerador, k.denominador, k.meta_texto AS meta, k.estado_meta, k.brecha_pp,
               k.valor_anterior, k.variacion_pp,
               to_char(to_date(k.fecha_id_anterior::text, 'YYYYMMDD'), 'YYYY-MM-DD') AS corte_anterior,
               k.region_minima
        FROM bi.v_kpi_valor k
        JOIN bi.v_corte c USING (fecha_id)
        WHERE k.fecha_id = coalesce(%(fid)s::int, {_ULTIMO})
          AND (%(codigo)s::text IS NULL OR k.codigo = %(codigo)s::text)
        ORDER BY k.codigo""", {"fid": fid, "codigo": cod})
    if not filas:
        return _sin_filas(conn, registro, fid)
    return {"fuente": "bi.v_kpi_valor (valores oficiales de mart.indicador_valor, E2)", "corte": filas[0]["corte"],
            "kpi": filas,
            "nota": "brecha_pp: distancia a la meta en puntos porcentuales (negativa = no cumple). "
                    "variacion_pp: cambio respecto del corte anterior."}


def ficha_kpi(conn, registro: Registro, codigo=None) -> dict:
    cod = _codigo_kpi(codigo, obligatorio=True)
    registro.vistas = ["bi.v_kpi_ficha"]
    filas = _consultar(conn, registro, """
        SELECT codigo, nombre, objetivo, descripcion, formula, meta, justificacion_meta, usuario_responsable,
               decision, limitaciones, fuentes, tablas_origen, procedimiento_oficial, sql_verificacion,
               periodicidad, unidad, visualizacion
        FROM bi.v_kpi_ficha
        WHERE codigo = %(codigo)s""", {"codigo": cod})
    if not filas:
        return {"sin_datos": True, "mensaje": f"No hay ficha para {cod}: la base no tiene el catálogo de KPI."}
    return {"fuente": "bi.v_kpi_ficha (mart.indicador de la E2 + campos de la E3)", "ficha": filas[0]}


def evolucion_kpi(conn, registro: Registro, codigo=None) -> dict:
    cod = _codigo_kpi(codigo, obligatorio=True)
    registro.vistas = ["bi.v_kpi_valor", "bi.v_corte"]
    filas = _consultar(conn, registro, """
        SELECT c.fecha::text AS corte, c.etiqueta_corte, k.kpi_nombre, k.meta_texto AS meta, k.valor,
               k.numerador, k.denominador, k.estado_meta, k.variacion_pp, k.region_minima
        FROM bi.v_kpi_valor k
        JOIN bi.v_corte c USING (fecha_id)
        WHERE k.codigo = %(codigo)s
        ORDER BY k.fecha_id""", {"codigo": cod})
    if not filas:
        return _sin_filas(conn, registro, None)
    nombre, meta = filas[0]["kpi_nombre"], filas[0]["meta"]
    serie = [{k: v for k, v in f.items() if k not in ("kpi_nombre", "meta")} for f in filas]
    return {"fuente": "bi.v_kpi_valor", "codigo": cod, "kpi_nombre": nombre, "meta": meta, "cortes": len(serie),
            "serie": serie,
            "nota": "Los cortes no son días consecutivos: son las fechas en que el ETL cargó datos."}


def cobertura_regiones(conn, registro: Registro, corte=None, region=None) -> dict:
    fid, cut = _fecha_id(corte), _cut_region(region)
    registro.vistas = ["bi.v_region_corte", "bi.v_region", "bi.v_corte"]
    filas = _consultar(conn, registro, f"""
        SELECT r.region_corta AS region, c.fecha::text AS corte, rc.comunas_total, rc.comunas_con_establecimiento,
               rc.comunas_sin_establecimiento, rc.pct_cobertura_comunal, rc.umbral_ind03,
               CASE WHEN rc.cumple_umbral_ind03 = 1 THEN 'Sí' ELSE 'No' END AS cumple_umbral_ind03,
               rc.n_establecimientos, rc.pct_del_total_nacional, rc.comunas_con_turno_vigente,
               rc.comunas_con_oferta_sin_turno
        FROM bi.v_region_corte rc
        JOIN bi.v_region r USING (cut_reg)
        JOIN bi.v_corte c USING (fecha_id)
        WHERE rc.fecha_id = coalesce(%(fid)s::int, {_ULTIMO})
          AND (%(cut_reg)s::text IS NULL OR rc.cut_reg = %(cut_reg)s::text)
        ORDER BY r.orden_norte_sur""", {"fid": fid, "cut_reg": cut})
    if not filas:
        return _sin_filas(conn, registro, fid)
    return {"fuente": "bi.v_region_corte (mart.establecimientos_region, E2)", "corte": filas[0]["corte"],
            "regiones": filas,
            "nota": "pct_cobertura_comunal = comunas con al menos un establecimiento / comunas de la región x 100. "
                    "umbral_ind03 es la meta de IND03 (50 %), aplicada a cada región. Regiones de norte a sur."}


def comunas(conn, registro: Registro, condicion="todas", region=None, comuna=None, corte=None) -> dict:
    if condicion not in CONDICIONES:
        raise ErrorParametro(f"condicion inválida: {condicion!r}. Valores válidos: {', '.join(CONDICIONES)}.")
    fid, cut, nombre = _fecha_id(corte), _cut_region(region), _texto(comuna, "comuna")
    registro.vistas = ["bi.v_comuna_corte", "bi.v_territorio", "bi.v_corte"]
    filas = _consultar(conn, registro, f"""
        SELECT t.comuna, t.region_corta AS region, c.fecha::text AS corte, cc.n_establecimientos,
               cc.n_listado_general, cc.n_turno_vigente, cc.n_turno_fecha_antigua, cc.ranking_nacional
        FROM bi.v_comuna_corte cc
        JOIN bi.v_territorio t USING (cut_com)
        JOIN bi.v_corte c USING (fecha_id)
        WHERE cc.fecha_id = coalesce(%(fid)s::int, {_ULTIMO})
          AND (%(cut_reg)s::text IS NULL OR cc.cut_reg = %(cut_reg)s::text)
          AND (%(comuna)s::text IS NULL
               OR translate(lower(t.comuna), 'áéíóúüñ', 'aeiouun') = translate(lower(%(comuna)s::text), 'áéíóúüñ', 'aeiouun'))
          AND CASE %(condicion)s::text
                   WHEN 'sin_oferta'           THEN cc.con_oferta = 0
                   WHEN 'con_oferta_sin_turno' THEN cc.con_oferta_sin_turno = 1
                   WHEN 'turno_fecha_antigua'  THEN cc.n_turno_fecha_antigua > 0
                   ELSE true END
        ORDER BY t.orden_norte_sur, t.comuna""",
        {"fid": fid, "cut_reg": cut, "comuna": nombre, "condicion": condicion})
    if not filas:
        if not _hay_kpi(conn, registro, fid):
            return _sin_filas(conn, registro, fid)     # base vacía o corte inexistente: antes que validar el nombre
        if nombre is not None:
            parecidas = _consultar(conn, registro, """
                SELECT DISTINCT comuna FROM bi.v_territorio
                WHERE translate(lower(comuna), 'áéíóúüñ', 'aeiouun')
                      LIKE left(translate(lower(%(comuna)s::text), 'áéíóúüñ', 'aeiouun'), 4) || '%%'
                ORDER BY comuna LIMIT 8""", {"comuna": nombre})
            if not any(_normalizar(p["comuna"]) == _normalizar(nombre) for p in parecidas):
                raise ErrorParametro(f"No existe la comuna {nombre!r} en el catálogo DPA. "
                                     f"Nombres parecidos: {', '.join(p['comuna'] for p in parecidas) or '(ninguno)'}.")
        return {"fuente": "bi.v_comuna_corte", "condicion": condicion, "total_comunas": 0, "comunas": [],
                "nota": "Ninguna comuna cumple la condición en este corte."}
    total = len(filas)
    return {"fuente": "bi.v_comuna_corte (mart.establecimientos_comuna, E2) + bi.v_territorio",
            "corte": filas[0]["corte"], "condicion": condicion, "total_comunas": total,
            "comunas": filas[:MAX_FILAS],
            "truncado": total > MAX_FILAS,
            "nota": "n_establecimientos cuenta listado general o turno; n_turno_vigente = turnos con fecha del corte; "
                    "n_turno_fecha_antigua = turnos publicados con fecha vencida."}


def _hay_kpi(conn, registro: Registro, fid: int | None) -> bool:
    filas = _consultar(conn, registro, f"SELECT count(*) AS n FROM bi.v_kpi_valor "
                                       f"WHERE fecha_id = coalesce(%(fid)s::int, {_ULTIMO})", {"fid": fid})
    return filas[0]["n"] > 0


def estado_carga(conn, registro: Registro) -> dict:
    registro.vistas = ["bi.v_actualizacion", "bi.v_ejecucion_etl"]
    actualizacion = _consultar(conn, registro, """
        SELECT ultimo_corte::text, ultimo_corte_con_kpi::text, cortes_disponibles, ultimo_catalogo_dpa::text,
               to_char(ultima_carga_minsal_chile, 'YYYY-MM-DD HH24:MI') AS ultima_carga_minsal_chile,
               to_char(ultimo_calculo_kpi_chile,  'YYYY-MM-DD HH24:MI') AS ultimo_calculo_kpi_chile
        FROM bi.v_actualizacion""")
    ejecuciones = _consultar(conn, registro, """
        SELECT dag_id, fecha_observacion::text, to_char(inicio_chile, 'YYYY-MM-DD HH24:MI') AS inicio_chile,
               to_char(fin_chile, 'YYYY-MM-DD HH24:MI') AS fin_chile, duracion_s, tareas, estado_final,
               intentos_fallidos
        FROM bi.v_ejecucion_etl
        ORDER BY inicio_chile DESC NULLS LAST
        LIMIT 6""")
    if actualizacion[0]["ultimo_corte"] is None and not ejecuciones:
        return {"sin_datos": True,
                "mensaje": "La base no tiene cargas registradas: las vistas BI están vacías. Hay que ejecutar el ETL."}
    return {"fuente": "bi.v_actualizacion, bi.v_ejecucion_etl (audit.etl_audit, E2)",
            "actualizacion": actualizacion[0], "ultimas_ejecuciones": ejecuciones}


# ----------------------------------------------------------------------------------------------------------------------
# Definición para la API (JSON Schema) y despacho
# ----------------------------------------------------------------------------------------------------------------------
_CORTE = {"type": "string",
          "description": "Fecha del corte, AAAA-MM-DD. Omitir para usar el último corte con KPI."}
_REGION = {"type": "string", "enum": list(REGIONES.values()),
           "description": "Nombre corto de la región (Región Metropolitana = «Metropolitana»)."}
_CODIGO = {"type": "string", "enum": list(CODIGOS_KPI),
           "description": "IND01 cobertura comunal; IND02 concentración en el 10 % de comunas con más "
                          "establecimientos; IND03 cobertura comunal mínima entre regiones; IND04 cobertura diaria de "
                          "turnos; IND05 correspondencia territorial válida."}

DEFINICIONES = [
    {"name": "listar_cortes",
     "description": "Lista los cortes (fechas con datos cargados) con su día, número de establecimientos, hora de la "
                    "foto de la API del MINSAL y si tienen KPI calculados. Úsala para saber qué fechas hay o cuál es "
                    "el último corte.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "consultar_kpi",
     "description": "Valor oficial de uno o de los cinco KPI en un corte: valor, numerador, denominador, meta, si "
                    "cumple, brecha a la meta, variación respecto del corte anterior y, en IND03, la región que "
                    "determina el mínimo.",
     "input_schema": {"type": "object", "properties": {
         "codigo": {**_CODIGO, "description": _CODIGO["description"] + " Omitir para traer los cinco."},
         "corte": _CORTE}, "additionalProperties": False}},
    {"name": "ficha_kpi",
     "description": "Ficha de un KPI: objetivo, fórmula, fuentes y tablas de origen, meta y su justificación, usuario "
                    "responsable, decisión asociada, limitaciones y la consulta SQL de verificación.",
     "input_schema": {"type": "object", "properties": {"codigo": _CODIGO}, "required": ["codigo"],
                      "additionalProperties": False}},
    {"name": "evolucion_kpi",
     "description": "Serie de un KPI en todos los cortes disponibles (valor, numerador, denominador, cumplimiento y "
                    "variación entre cortes).",
     "input_schema": {"type": "object", "properties": {"codigo": _CODIGO}, "required": ["codigo"],
                      "additionalProperties": False}},
    {"name": "cobertura_regiones",
     "description": "Por región y corte: comunas totales, con y sin establecimientos, % de cobertura comunal, si "
                    "alcanza el umbral de IND03 (50 %), establecimientos y % del total nacional, comunas con turno "
                    "vigente y comunas con oferta pero sin turno vigente. Sin región, trae las 16.",
     "input_schema": {"type": "object", "properties": {"corte": _CORTE, "region": _REGION},
                      "additionalProperties": False}},
    {"name": "comunas",
     "description": "Comunas de un corte con su número de establecimientos, turnos vigentes, turnos con fecha antigua "
                    "y ranking nacional. Filtra por condición, región y/o nombre de comuna. Devuelve el total de "
                    f"comunas y hasta {MAX_FILAS} filas.",
     "input_schema": {"type": "object", "properties": {
         "condicion": {"type": "string", "enum": list(CONDICIONES),
                       "description": "todas; sin_oferta (0 establecimientos); con_oferta_sin_turno (con "
                                      "establecimientos y sin turno vigente); turno_fecha_antigua (algún turno "
                                      "publicado con fecha vencida). Por defecto: todas."},
         "region": _REGION,
         "comuna": {"type": "string", "description": "Nombre de la comuna (catálogo DPA), por ejemplo «Talca»."},
         "corte": _CORTE}, "additionalProperties": False}},
    {"name": "estado_carga",
     "description": "Frescura de los datos y últimas ejecuciones del ETL (DAG, inicio, fin, duración y estado final). "
                    "Úsala para preguntas sobre cuándo se actualizaron los datos o si la carga terminó bien.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
]

_FUNCIONES = {
    "listar_cortes": listar_cortes, "consultar_kpi": consultar_kpi, "ficha_kpi": ficha_kpi,
    "evolucion_kpi": evolucion_kpi, "cobertura_regiones": cobertura_regiones, "comunas": comunas,
    "estado_carga": estado_carga,
}
_PARAMETROS = {d["name"]: set(d["input_schema"]["properties"]) for d in DEFINICIONES}


def ejecutar(nombre: str, entrada) -> Resultado:
    """Ejecuta una herramienta pedida por el modelo. Nunca lanza: los errores vuelven como Resultado(es_error=True)."""
    registro = Registro(herramienta=nombre, parametros=entrada if isinstance(entrada, dict) else {})
    try:
        if nombre not in _FUNCIONES:
            raise ErrorParametro(f"Herramienta desconocida: {nombre!r}.")
        if not isinstance(entrada, dict):
            raise ErrorParametro("La entrada debe ser un objeto JSON.")
        _sin_claves_extra(entrada, _PARAMETROS[nombre])
        with _conectar() as conn:
            datos = _FUNCIONES[nombre](conn, registro, **entrada)
        return Resultado(contenido=_json(datos), es_error=False, registro=registro)
    except ErrorParametro as e:
        registro.error = str(e)
        return Resultado(contenido=f"Error de parámetros: {e}", es_error=True, registro=registro)
    except psycopg.Error as e:
        # Mensaje del servidor sin la cadena de conexión (psycopg no incluye la contraseña en sus errores).
        registro.error = f"{type(e).__name__}: {str(e).strip().splitlines()[0] if str(e).strip() else ''}"
        return Resultado(contenido=f"Error al consultar la base: {registro.error}", es_error=True, registro=registro)
    except RuntimeError as e:
        registro.error = str(e)
        return Resultado(contenido=f"Error de configuración: {e}", es_error=True, registro=registro)


def verificar_conexion() -> dict:
    """Para el arranque: confirma que bi_lector se conecta y devuelve el último corte (o None si la base está vacía)."""
    with _conectar() as conn:
        fila = conn.execute("SELECT ultimo_corte::text, ultimo_corte_con_kpi::text, cortes_disponibles "
                            "FROM bi.v_actualizacion").fetchone()
        usuario, solo_lectura = conn.execute("SELECT current_user, current_setting('transaction_read_only')").fetchone()
    return {"usuario": usuario, "solo_lectura": solo_lectura == "on", "ultimo_corte": fila[0],
            "ultimo_corte_con_kpi": fila[1], "cortes": fila[2]}
