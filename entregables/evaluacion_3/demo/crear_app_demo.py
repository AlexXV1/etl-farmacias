r"""Crea (o actualiza) la app de Qlik de la demostración, conectada a la base AISLADA (127.0.0.1:5434).

1. Si no existe, copia la app «Farmacias Chile DAR.qvf» como «Farmacias Chile DAR - DEMO.qvf» (misma definición: hojas,
   objetos y medidas). La app de producción no se modifica.
2. Crea en Qlik Sense Desktop la conexión «farmacias_bi_demo» (PostgreSQL 127.0.0.1:5434, usuario bi_lector), copiando
   los parámetros de la conexión «farmacias_bi» salvo el puerto. La contraseña se lee de entregables/evaluacion_3/.env
   y se entrega solo a Qlik (que la guarda cifrada); no se imprime.
3. Construye la app con scripts/construir_app_qlik.py --app <demo> --conexion farmacias_bi_demo: recarga desde la base de
   la demostración y verifica Qlik = SQL (con la base vacía, verifica que todo quede en 0 sin errores).

Requisitos: Qlik Sense Desktop abierto con la sesión iniciada; base de la demostración preparada (preparar_base_demo.py).

    .\.venv\Scripts\python.exe entregables\evaluacion_3\demo\crear_app_demo.py [--solo-recargar]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ["FARMACIAS_DB_PORT"] = "5434"  # la verificación Qlik = SQL debe leer la base de la demostración

DEMO_DIR = Path(__file__).resolve().parent
E3_DIR = DEMO_DIR.parent
RAIZ = E3_DIR.parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(E3_DIR / "scripts"))

from qlik_engine import QlikEngine  # noqa: E402
from src.config.settings import read_dotenv  # noqa: E402

APPS = Path(os.environ.get("USERPROFILE", "~")) / "Documents" / "Qlik" / "Sense" / "Apps"
APP_PRODUCCION = APPS / "Farmacias Chile DAR.qvf"
APP_DEMO = APPS / "Farmacias Chile DAR - DEMO.qvf"
CONEXION_BASE, CONEXION_DEMO = "farmacias_bi", "farmacias_bi_demo"


def asegurar_conexion() -> None:
    with QlikEngine() as e:
        doc = e.call("OpenDoc", params={"qDocName": str(APP_DEMO)})["qReturn"]["qHandle"]
        conexiones = {c["qName"]: c for c in e.call("GetConnections", doc)["qConnections"]}
        if CONEXION_BASE not in conexiones:
            raise SystemExit(f"No existe la conexión «{CONEXION_BASE}» (README_CONEXION_BI.md §3).")
        cadena = conexiones[CONEXION_BASE]["qConnectionString"]
        if ";port=5433;" not in cadena:
            raise SystemExit("La conexión farmacias_bi no apunta al puerto 5433: revísela antes de crear la de la demo.")
        definicion = {"qName": CONEXION_DEMO, "qType": conexiones[CONEXION_BASE]["qType"],
                      "qConnectionString": cadena.replace(";port=5433;", ";port=5434;"),
                      "qUserName": "bi_lector", "qPassword": read_dotenv(E3_DIR / ".env")["BI_LECTOR_PASSWORD"]}
        if CONEXION_DEMO in conexiones:
            e.call("ModifyConnection", doc, {"qConnectionId": conexiones[CONEXION_DEMO]["qId"],
                                             "qConnection": definicion, "qOverrideCredentials": True})
            print(f"Conexión «{CONEXION_DEMO}» actualizada (127.0.0.1:5434, bi_lector).")
        else:
            e.call("CreateConnection", doc, {"qConnection": definicion})
            print(f"Conexión «{CONEXION_DEMO}» creada (127.0.0.1:5434, bi_lector).")
        # Título visible en Qlik: que nadie confunda la app de la demostración con la de producción.
        propiedades = e.call("GetAppProperties", doc)["qProp"]
        if propiedades.get("qTitle") != "Farmacias Chile DAR - DEMO":
            propiedades["qTitle"] = "Farmacias Chile DAR - DEMO"
            e.call("SetAppProperties", doc, {"qProp": propiedades})
        e.call("DoSave", doc, {})


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--solo-recargar", action="store_true", help="solo recarga la app de la demo y verifica (etapa carga)")
    args = ap.parse_args()

    if not args.solo_recargar:
        if not APP_DEMO.exists():
            shutil.copy2(APP_PRODUCCION, APP_DEMO)
            print("App copiada:", APP_DEMO)
        else:
            print("App de la demostración ya existe:", APP_DEMO)
        asegurar_conexion()

    # «hojas» no cambia nada (actualiza en su lugar) pero compara las tarjetas, el encabezado y las barras con SQL.
    etapas = ["carga", "hojas"] if args.solo_recargar else ["carga", "maestros", "hojas"]
    r = subprocess.run([sys.executable, str(E3_DIR / "scripts" / "construir_app_qlik.py"), "--app", str(APP_DEMO),
                        "--conexion", CONEXION_DEMO, "--etapas", *etapas], env=os.environ.copy())
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
