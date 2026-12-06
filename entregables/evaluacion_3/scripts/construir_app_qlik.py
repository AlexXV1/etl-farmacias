"""Construye la app Qlik Sense "Farmacias Chile DAR" por la Engine API de Qlik Sense Desktop (Evaluación 3).

Etapas (idempotentes; se pueden repetir):
  1. carga    — copia qlik/carga_farmacias.qvs como script de la app, recarga y verifica el modelo:
                sin claves sintéticas ni tablas sueltas, y los mismos conteos que PostgreSQL (como bi_lector).
  2. maestros — medidas y dimensiones maestras (definidas una vez y reutilizadas).
  3. hojas    — hojas Dashboard, Analysis, Reporting y Fichas con sus objetos y la navegación.
  Al final guarda la app (DoSave).

Requisitos: Qlik Sense Desktop abierto (con la sesión iniciada) y la app creada con la conexión 'farmacias_bi'
(README_CONEXION_BI.md §3). No contiene credenciales: la de bi_lector se lee de entregables/evaluacion_3/.env
solo para la verificación de conteos.

Uso, desde la raíz del proyecto:
    .\\.venv\\Scripts\\python.exe entregables\\evaluacion_3\\scripts\\construir_app_qlik.py              (todo)
    .\\.venv\\Scripts\\python.exe entregables\\evaluacion_3\\scripts\\construir_app_qlik.py --etapas carga
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from pathlib import Path

E3_DIR = Path(__file__).resolve().parents[1]
ROOT = E3_DIR.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import psycopg  # noqa: E402

import qlik_app_definicion as D  # noqa: E402
from qlik_engine import EngineError, QlikEngine  # noqa: E402
from src.config.settings import read_dotenv  # noqa: E402
from src.database.connection import params_from_env  # noqa: E402

APP_POR_DEFECTO = Path(os.environ.get("USERPROFILE", "~")) / "Documents" / "Qlik" / "Sense" / "Apps" / "Farmacias Chile DAR.qvf"
# Propiedades por defecto de los objetos nativos (ver scripts/extraer_propiedades_base.js): sin ellas, un gráfico
# creado por la Engine API existe y calcula, pero no se dibuja.
PROPIEDADES_BASE = json.loads((E3_DIR / "qlik" / "propiedades_base.json").read_text(encoding="utf-8"))["tipos"]
SCRIPT_QVS = E3_DIR / "qlik" / "carga_farmacias.qvs"

# Tabla de Qlik -> consulta SQL con el número de filas que debe tener tras la recarga.
CONTEOS_ESPERADOS = {
    "Corte": "SELECT count(*) FROM bi.v_corte",
    "KPI_Valor": "SELECT count(*) FROM bi.v_kpi_valor",
    "KPI_Ficha": "SELECT count(*) FROM bi.v_kpi_ficha",
    "Ficha_Detalle": "SELECT 16 * count(*) FROM bi.v_kpi_ficha",  # 16 campos por KPI (formato vertical)
    "Territorio": "SELECT count(*) FROM bi.v_territorio",
    "Comuna_Corte": "SELECT count(*) FROM bi.v_comuna_corte",
    "Region_Corte": "SELECT count(*) FROM bi.v_region_corte",
    "Establecimiento_Corte": "SELECT count(*) FROM bi.v_establecimiento_corte",
    "Enlace": """SELECT count(*) FROM (SELECT fecha_id, cut_com FROM bi.v_comuna_corte
                                       UNION SELECT fecha_id, cut_com FROM bi.v_establecimiento_corte) u""",
    "Ejecucion_ETL": "SELECT count(*) FROM bi.v_ejecucion_etl",
    "Actualizacion": "SELECT count(*) FROM bi.v_actualizacion",
}


class Verificacion:
    def __init__(self) -> None:
        self.fallas = 0

    def check(self, nombre: str, ok: bool, detalle: str = "") -> None:
        self.fallas += not ok
        print(f"  [{'OK' if ok else 'FALLA'}] {nombre}" + (f" — {detalle}" if detalle else ""))


def conteos_postgres() -> dict[str, int]:
    """Conteos esperados, leídos con el mismo usuario que usa Qlik (bi_lector)."""
    base = params_from_env()
    password = read_dotenv(E3_DIR / ".env")["BI_LECTOR_PASSWORD"]
    with psycopg.connect(host=base.host, port=base.port, dbname=base.dbname, user="bi_lector", password=password,
                         connect_timeout=15, application_name="construir_app_qlik") as conn:
        return {tabla: conn.execute(sql).fetchone()[0] for tabla, sql in CONTEOS_ESPERADOS.items()}


def leer_log(ruta: str, ultimas: int = 25) -> str:
    try:
        datos = Path(ruta).read_bytes()
    except OSError:
        return f"(no se pudo leer el log {ruta})"
    texto = datos.decode("utf-16") if datos[:2] in (b"\xff\xfe", b"\xfe\xff") else datos.decode("utf-8-sig", "replace")
    return "\n".join(texto.splitlines()[-ultimas:])


# ------------------------------------------------------------------------------------------------ 1. carga
CONEXION = "farmacias_bi"  # se cambia con --conexion (la app de la demostración usa 'farmacias_bi_demo')


def etapa_carga(e: QlikEngine, doc: int, v: Verificacion) -> None:
    print("\n[1] Script de carga y recarga")
    script = SCRIPT_QVS.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
    if CONEXION != "farmacias_bi":
        if script.count("LIB CONNECT TO 'farmacias_bi';") != 1:
            raise SystemExit("el script de carga debe tener un único LIB CONNECT TO 'farmacias_bi';")
        script = script.replace("LIB CONNECT TO 'farmacias_bi';", f"LIB CONNECT TO '{CONEXION}';")
    e.call("SetScript", doc, {"qScript": script})
    resultado = e.call("DoReloadEx", doc, {"qParams": {"qMode": 0, "qPartial": False, "qDebug": False}})["qResult"]
    v.check(f"recarga desde PostgreSQL (conexión {CONEXION})", resultado["qSuccess"],
            f"log: {resultado.get('qScriptLogFile', '')}")
    if not resultado["qSuccess"]:
        print(leer_log(resultado.get("qScriptLogFile", "")))
        raise SystemExit(1)

    modelo = e.call("GetTablesAndKeys", doc, {"qWindowSize": {"qcx": 0, "qcy": 0}, "qNullSize": {"qcx": 0, "qcy": 0},
                                              "qCellHeight": 0, "qSyntheticMode": True, "qIncludeSysVars": False})
    tablas = {t["qName"]: t for t in modelo["qtr"]}
    sinteticas = [n for n in tablas if n.startswith("$Syn")]
    sueltas = [n for n, t in tablas.items() if t.get("qLoose")]
    v.check("sin claves sintéticas", not sinteticas, ", ".join(sinteticas))
    v.check("sin referencias circulares (tablas sueltas)", not sueltas, ", ".join(sueltas))

    esperados = conteos_postgres()
    for nombre, n_sql in esperados.items():
        n_qlik = tablas.get(nombre, {}).get("qNoOfRows")
        v.check(f"{nombre}: filas en Qlik = filas en PostgreSQL", n_qlik == n_sql, f"Qlik={n_qlik}, SQL={n_sql}")
    extra = sorted(set(tablas) - set(esperados))
    v.check("no hay tablas inesperadas en el modelo", not extra, ", ".join(extra))


# ------------------------------------------------------------------------------------------------ 2. maestros
def etapa_maestros(e: QlikEngine, doc: int, v: Verificacion) -> None:
    print("\n[2] Medidas maestras")
    for qid, titulo, expr, fmt, descripcion in D.MEDIDAS_MAESTRAS:
        props = D.propiedades_medida_maestra(qid, titulo, expr, fmt, descripcion)
        actual = e.call("GetMeasure", doc, {"qId": qid})["qReturn"]
        if actual.get("qHandle") is not None:  # se actualiza en el lugar (ver _crear_o_actualizar)
            e.call("SetProperties", actual["qHandle"], {"qProp": props})
        else:
            r = e.call("CreateMeasure", doc, {"qProp": props})["qReturn"]
            if r.get("qGenericId") != qid:
                raise EngineError(f"Qlik asignó el id {r.get('qGenericId')!r} en vez de {qid!r} a la medida maestra.")
        valor = e.call("EvaluateEx", doc, {"qExpression": expr})["qValue"]
        v.check(f"medida maestra «{titulo}»", valor.get("qIsNumeric", True) or valor.get("qNumber") is not None,
                f"valor sin filtros = {valor.get('qText')}")


# ------------------------------------------------------------------------------------------------ 3. hojas
def _props(obj: dict) -> dict:
    return obj["props"] if "props" in obj else obj


def _fusion(base, propio):
    """Combina en profundidad: los diccionarios se mezclan; cualquier otro valor propio reemplaza al de base."""
    if isinstance(base, dict) and isinstance(propio, dict):
        r = copy.deepcopy(base)
        for k, v in propio.items():
            r[k] = _fusion(base[k], v) if k in base else copy.deepcopy(v)
        return r
    return copy.deepcopy(propio)


def _crear_o_actualizar(e: QlikEngine, doc: int, padre: int | None, props: dict) -> int:
    """Actualiza el objeto si ya existe (SetProperties) o lo crea. Devuelve su handle.

    No se borra y recrea: si la app está abierta en Qlik Sense Desktop, el motor no libera el id de un objeto
    borrado y el nuevo quedaría con un id aleatorio (rompiendo la navegación y las verificaciones).
    """
    qid, tipo = props["qInfo"]["qId"], props["qInfo"]["qType"]
    props = _fusion(PROPIEDADES_BASE.get(tipo, {}), props)
    actual = e.call("GetObject", doc, {"qId": qid})["qReturn"]
    if actual.get("qHandle") is not None and actual.get("qGenericType") == tipo:
        e.call("SetProperties", actual["qHandle"], {"qProp": props})
        return actual["qHandle"]
    if actual.get("qHandle") is not None:  # mismo id con otro tipo de objeto: se reemplaza
        e.call("DestroyObject", doc, {"qId": qid})
    if padre is None:
        r = e.call("CreateObject", doc, {"qProp": props})["qReturn"]
    else:
        r = e.call("CreateChild", padre, {"qProp": props})["qReturn"]
    if r.get("qGenericId") != qid:
        raise EngineError(f"Qlik asignó el id {r.get('qGenericId')!r} en vez de {qid!r}. Cierra la app en Qlik Sense "
                          "Desktop (vuelve al centro de control) y repite; no se guardó nada.")
    return r["qHandle"]


def _quitar_hijos_sobrantes(e: QlikEngine, handle: int, ids_validos: set[str]) -> None:
    for info in e.call("GetChildInfos", handle)["qInfos"]:
        if info["qId"] not in ids_validos:
            e.call("DestroyChild", handle, {"qId": info["qId"]})


def crear_hoja(e: QlikEngine, doc: int, rank: int, hid: str, titulo: str, descripcion: str, alto: int,
               celdas: list[tuple]) -> list[str]:
    filas, columnas = D.FILAS_PANTALLA * alto // 100, D.COLUMNAS
    cells = []
    for obj, col, fila, ancho, largo in celdas:
        p = _props(obj)
        if col + ancho > columnas or fila + largo > filas:
            raise ValueError(f"{p['qInfo']['qId']} se sale de la hoja {hid} ({col}+{ancho} > {columnas} o {fila}+{largo} > {filas})")
        cells.append({"name": p["qInfo"]["qId"], "type": p["qInfo"]["qType"], "col": col, "row": fila,
                      "colspan": ancho, "rowspan": largo,
                      "bounds": {"x": col * 100 / columnas, "y": fila * 100 / filas,
                                 "width": ancho * 100 / columnas, "height": largo * 100 / filas}})
    hoja = {"qInfo": {"qId": hid, "qType": "sheet"}, "qMetaDef": {"title": titulo, "description": descripcion},
            "rank": rank, "thumbnail": {"qStaticContentUrlDef": None}, "columns": columnas, "rows": filas, "cells": cells,
            "gridResolution": "customrows", "customRowBase": D.FILAS_PANTALLA,
            "qChildListDef": {"qData": {"title": "/title"}},
            "layoutOptions": {"mobileLayout": "LIST", "extendable": alto > 100, "sheetMode": "RESPONSIVE"}}
    if alto > 100:
        hoja["height"] = alto
    h = _crear_o_actualizar(e, doc, None, hoja)
    creados = []
    for obj, *_ in celdas:
        props = _props(obj)
        hijo = _crear_o_actualizar(e, doc, h, props)
        creados.append(props["qInfo"]["qId"])
        nietos = obj.get("hijos", []) if "props" in obj else []
        for nieto in nietos:
            _crear_o_actualizar(e, doc, hijo, nieto)
        _quitar_hijos_sobrantes(e, hijo, {n["qInfo"]["qId"] for n in nietos})
    _quitar_hijos_sobrantes(e, h, set(creados))
    return creados


def etapa_hojas(e: QlikEngine, doc: int, v: Verificacion) -> None:
    print("\n[3] Hojas Dashboard, Analysis, Reporting y Fichas")
    for info in e.call("GetAllInfos", doc)["qInfos"]:
        if info["qType"] != "sheet" or info["qId"] in D.CONSTRUCTORES:
            continue
        # Hoja que no es de este script: solo se elimina si está vacía (p. ej. la que Qlik crea con la app).
        h = e.call("GetObject", doc, {"qId": info["qId"]})["qReturn"]["qHandle"]
        props = e.call("GetProperties", h)["qProp"]
        if not props.get("cells"):
            e.call("DestroyObject", doc, {"qId": info["qId"]})
            print(f"  (eliminada la hoja vacía «{props.get('qMetaDef', {}).get('title', '')}» creada por Qlik)")
        else:
            print(f"  (se conserva la hoja «{props.get('qMetaDef', {}).get('title', '')}», que no es de este script)")

    # Estilo de la app: barra de título de las hojas (propiedades de la app, objeto 'appprops').
    for info in e.call("GetAllInfos", doc)["qInfos"]:
        if info["qType"] == "appprops":
            h = e.call("GetObject", doc, {"qId": info["qId"]})["qReturn"]["qHandle"]
            props = e.call("GetProperties", h)["qProp"]
            props.update(D.ESTILO_APP)
            e.call("SetProperties", h, {"qProp": props})

    objetos = []
    for rank, (hid, _, titulo, descripcion, alto) in enumerate(D.HOJAS):
        creados = crear_hoja(e, doc, rank, hid, titulo, descripcion, alto, D.CONSTRUCTORES[hid]())
        objetos += creados
        print(f"  hoja «{titulo}»: {len(creados)} objetos")

    errores = []
    for qid in objetos:
        h = e.call("GetObject", doc, {"qId": qid})["qReturn"].get("qHandle")
        if h is None:
            errores.append(f"{qid}: no existe en la app")
            continue
        layout = e.call("GetLayout", h)["qLayout"]
        for clave in ("qHyperCube", "qListObject"):
            if layout.get(clave, {}).get("qError"):
                errores.append(f"{qid}: {layout[clave]['qError']}")
        if layout.get("qError"):
            errores.append(f"{qid}: {layout['qError']}")
    v.check(f"los {len(objetos)} objetos calculan sin error en el motor", not errores, "; ".join(errores[:5]))
    verificar_contra_sql(e, doc, v)


def _matriz(e: QlikEngine, doc: int, qid: str) -> list:
    h = e.call("GetObject", doc, {"qId": qid})["qReturn"]["qHandle"]
    paginas = e.call("GetLayout", h)["qLayout"]["qHyperCube"]["qDataPages"]
    return paginas[0]["qMatrix"] if paginas else []


def _es(numero: float) -> str:
    """73.04 -> '73,04' (formato chileno)."""
    return f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def verificar_contra_sql(e: QlikEngine, doc: int, v: Verificacion) -> None:
    """Lo que muestra Qlik = lo que dice PostgreSQL, en el corte más reciente (consultas como bi_lector)."""
    base = params_from_env()
    password = read_dotenv(E3_DIR / ".env")["BI_LECTOR_PASSWORD"]
    with psycopg.connect(host=base.host, port=base.port, dbname=base.dbname, user="bi_lector", password=password,
                         connect_timeout=15, application_name="construir_app_qlik") as conn:
        ultimo = conn.execute("SELECT max(fecha_id) FROM bi.v_kpi_valor").fetchone()[0]
        if ultimo is None:
            print("  (base sin KPI calculados: se omite la comparación con SQL)")
            return
        kpis = dict(((c, (val, cum)) for c, val, cum in conn.execute(
            "SELECT codigo, valor, cumple_meta FROM bi.v_kpi_valor WHERE fecha_id = %s", (ultimo,))))
        regiones = dict(conn.execute(
            """SELECT g.region_corta, r.pct_cobertura_comunal FROM bi.v_region_corte r
               JOIN bi.v_region g USING (cut_reg) WHERE r.fecha_id = %s""", (ultimo,)).fetchall())

    # Tarjetas KPI: lo que dibuja el objeto KPI. Con formato numérico propio muestra qText; el color sale del
    # límite de segmento, que el motor evalúa desde cumple_meta (-1 = cumple -> verde; 2 = no cumple -> rojo).
    for codigo, (valor, cumple) in sorted(kpis.items()):
        qid = f"e3-hoja-dashboard-{codigo.lower()}"
        h = e.call("GetObject", doc, {"qId": qid})["qReturn"]["qHandle"]
        hc = e.call("GetLayout", h)["qLayout"]["qHyperCube"]
        celda = hc["qDataPages"][0]["qMatrix"][0][0]
        info = hc["qMeasureInfo"][0]
        limite = info.get("conditionalColoring", {}).get("segments", {}).get("limits", [{}])[0].get("value")
        texto_ok = celda["qText"] == f"{_es(float(valor))} %" and abs(celda["qNum"] - float(valor) / 100) < 1e-9
        formato_ok = not info.get("qIsAutoFormat") and info["qNumFormat"]["qType"] != "U"
        color_ok = limite == (-1 if cumple else 2)
        v.check(f"tarjeta {codigo} = SQL (valor, formato y color)", texto_ok and formato_ok and color_ok,
                f"Qlik={celda['qText']!r}, límite de color={limite} ({'verde' if limite == -1 else 'rojo'}); "
                f"SQL={_es(float(valor))} % cumple={cumple}")

    # Encabezado (todas las hojas): debe mostrar el último corte cargado y la hora de la recarga de Qlik.
    with psycopg.connect(host=base.host, port=base.port, dbname=base.dbname, user="bi_lector", password=password,
                         connect_timeout=15, application_name="construir_app_qlik") as conn:
        etiqueta = conn.execute("SELECT etiqueta_corte FROM bi.v_corte WHERE es_ultimo_corte = 1").fetchone()[0]
    for hid, *_ in D.HOJAS:
        h = e.call("GetObject", doc, {"qId": f"{hid}-encabezado"})["qReturn"]["qHandle"]
        sub = e.call("GetLayout", h)["qLayout"].get("subtitle", "")
        v.check(f"encabezado de «{hid}» muestra el último corte", f"Corte mostrado: {etiqueta}" in sub and "recarga de Qlik" in sub,
                repr(sub[:110]))

    filas = _matriz(e, doc, "e3-hoja-dashboard-cobertura-region")
    sin_valor = [f[0]["qText"] for f in filas if not isinstance(f[1]["qNum"], (int, float))]
    v.check("ninguna región sin valor en el gráfico de cobertura", not sin_valor, ", ".join(sin_valor))
    barras = {f[0]["qText"]: round(f[1]["qNum"] * 100, 2) for f in filas if isinstance(f[1]["qNum"], (int, float))}
    distintas = {r: (barras.get(r), float(p)) for r, p in regiones.items() if barras.get(r) != float(p)}
    v.check("cobertura por región (16 barras) = mart.establecimientos_region", not distintas and len(barras) == 16,
            f"{len(barras)} regiones; diferencias: {distintas}" if distintas else f"{len(barras)} regiones iguales")

    pareto = _matriz(e, doc, "e3-hoja-analysis-concentracion")
    if len(pareto) >= 35:
        acumulado = round(pareto[34][2]["qNum"] * 100, 2)
        v.check("curva de concentración: % acumulado en la comuna 35 = IND02", acumulado == float(kpis["IND02"][0]),
                f"Qlik={acumulado}, IND02={kpis['IND02'][0]}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", type=Path, default=APP_POR_DEFECTO, help="ruta del .qvf (Qlik Sense Desktop)")
    parser.add_argument("--etapas", nargs="+", choices=["carga", "maestros", "hojas"],
                        default=["carga", "maestros", "hojas"])
    parser.add_argument("--no-guardar", action="store_true", help="no ejecutar DoSave al final")
    parser.add_argument("--conexion", default="farmacias_bi",
                        help="conexión de datos de Qlik del script de carga (la demostración usa farmacias_bi_demo)")
    args = parser.parse_args()
    global CONEXION
    CONEXION = args.conexion

    v = Verificacion()
    with QlikEngine() as e:
        doc = e.call("OpenDoc", params={"qDocName": str(args.app)})["qReturn"]["qHandle"]
        print("App abierta:", args.app)
        # Se guarda después de CADA etapa: el motor descarta los cambios sin guardar al cerrarse la sesión,
        # así que si una etapa posterior falla, lo anterior no se pierde.
        etapas = {"carga": etapa_carga, "maestros": etapa_maestros, "hojas": etapa_hojas}
        for nombre, etapa in etapas.items():
            if nombre in args.etapas:
                etapa(e, doc, v)
                if not args.no_guardar:
                    e.call("DoSave", doc, {})
                    print(f"  (app guardada tras la etapa «{nombre}»)")
    print(f"\nResultado: {'TODO OK' if v.fallas == 0 else f'{v.fallas} verificación(es) con FALLA'}")
    return 0 if v.fallas == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
