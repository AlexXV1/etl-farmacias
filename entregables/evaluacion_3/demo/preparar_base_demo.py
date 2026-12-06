r"""Deja la base AISLADA de la demostración (127.0.0.1:5434) con las tablas de la E2 y la capa BI, **sin datos**.

1. Aplica el DDL de la E2 con la misma función que usan los DAGs (src.database.connection.aplicar_ddl): crea raw, staging,
   dw, mart y audit vacíos. Cuando el DAG corra, verá la misma huella del DDL y no lo volverá a aplicar.
2. Ejecuta la preparación de la capa BI de la E3 (scripts/preparar_bi.py): esquema bi, vistas y rol bi_lector.

Así las vistas bi existen pero devuelven 0 filas: es el «estado vacío» con el que empieza la demostración.
Solo trabaja contra el puerto 5434; se niega a correr contra la base de producción (5433).

    .\.venv\Scripts\python.exe entregables\evaluacion_3\demo\preparar_base_demo.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

PUERTO_DEMO = "5434"
os.environ["FARMACIAS_DB_PORT"] = PUERTO_DEMO  # antes de leer la configuración: params_from_env da prioridad al entorno

DEMO_DIR = Path(__file__).resolve().parent
E3_DIR = DEMO_DIR.parent
RAIZ = E3_DIR.parents[1]
sys.path.insert(0, str(RAIZ))

import psycopg  # noqa: E402

from src.database.connection import aplicar_ddl, params_from_env  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    db = params_from_env()
    if str(db.port) != PUERTO_DEMO:
        print(f"Puerto {db.port}: esta preparación solo se ejecuta contra la base de la demostración ({PUERTO_DEMO}).")
        return 1
    print(f"Base de la demostración: {db!r}")
    # Con un volumen nuevo, PostgreSQL se reinicia una vez tras crear la base: se reintenta la conexión hasta 3 minutos.
    for intento in range(60):
        try:
            db.connect().close()
            break
        except psycopg.OperationalError:
            time.sleep(3)
    else:
        print("La base de la demostración no responde en 127.0.0.1:5434.")
        return 1
    with db.connect() as conn:
        aplicados = aplicar_ddl(conn)
        conn.commit()
        hechos = conn.execute("SELECT count(*) FROM dw.fact_establecimiento_diario").fetchone()[0]
    print("DDL de la E2 aplicado:", ", ".join(aplicados) if aplicados else "ya estaba al día")
    print("Hechos en dw.fact_establecimiento_diario:", hechos, "(debe ser 0 antes de ejecutar el ETL)")

    print("\nCapa BI (esquema bi + rol bi_lector):")
    r = subprocess.run([sys.executable, str(E3_DIR / "scripts" / "preparar_bi.py")], env=os.environ.copy())
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
