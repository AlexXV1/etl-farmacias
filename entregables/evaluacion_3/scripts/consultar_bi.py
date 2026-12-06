r"""Ejecuta consultas SQL de SOLO LECTURA sobre el esquema `bi` con el usuario de Qlik (`bi_lector`).

Sirve para reproducir los hallazgos (`HALLAZGOS.md`) y las pruebas (`PRUEBAS_E3.md`) con la misma vista de datos que tiene
Qlik Sense. La contraseña se lee de `entregables/evaluacion_3/.env` (no versionado) y nunca se imprime.

    .\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\consultar_bi.py entregables\evaluacion_3\sql\04_consultas_hallazgos.sql
    .\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\consultar_bi.py -c "SELECT count(*) FROM bi.v_corte"

En el archivo, cada consulta va precedida de una línea `-- @nombre: descripción`.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

E3_DIR = Path(__file__).resolve().parents[1]
RAIZ = E3_DIR.parents[1]
sys.path.insert(0, str(RAIZ))

import psycopg  # noqa: E402

from src.config.settings import read_dotenv  # noqa: E402
from src.database.connection import params_from_env  # noqa: E402


def bloques(texto: str) -> list[tuple[str, str]]:
    """Separa el archivo en (encabezado, sql) usando las líneas `-- @...`."""
    partes = re.split(r"^-- @(.*)$", texto, flags=re.M)
    if len(partes) == 1:
        return [("consulta", texto.strip())]
    return [(partes[i].strip(), partes[i + 1].strip()) for i in range(1, len(partes), 2)]


def imprimir(cur) -> None:
    columnas = [d.name for d in cur.description]
    filas = cur.fetchall()
    anchos = [max(len(c), *(len(_fmt(f[i])) for f in filas)) if filas else len(c) for i, c in enumerate(columnas)]
    print("  " + " | ".join(c.ljust(a) for c, a in zip(columnas, anchos)))
    print("  " + "-+-".join("-" * a for a in anchos))
    for f in filas:
        print("  " + " | ".join(_fmt(v).ljust(a) for v, a in zip(f, anchos)))
    print(f"  ({len(filas)} filas)")


def _fmt(v) -> str:
    return "" if v is None else str(v)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("archivo", nargs="?", type=Path)
    ap.add_argument("-c", "--consulta")
    args = ap.parse_args()
    if not args.archivo and not args.consulta:
        ap.error("indique un archivo .sql o -c")
    texto = args.consulta if args.consulta else args.archivo.read_text(encoding="utf-8")

    base = params_from_env()
    password = read_dotenv(E3_DIR / ".env")["BI_LECTOR_PASSWORD"]
    with psycopg.connect(host=base.host, port=base.port, dbname=base.dbname, user="bi_lector", password=password,
                         connect_timeout=15, application_name="consultar_bi") as conn:
        conn.read_only = True
        for encabezado, sql in bloques(texto):
            print(f"\n## {encabezado}")
            imprimir(conn.execute(sql))
    return 0


if __name__ == "__main__":
    sys.exit(main())
