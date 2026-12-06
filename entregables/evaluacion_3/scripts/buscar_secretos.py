r"""Comprueba que ningún secreto de los .env aparezca en las apps de Qlik ni en los entregables de la E3.

Lee los VALORES de las variables sensibles del .env de la E2 (raíz) y del .env de la E3, y busca cada uno (como bytes
UTF-8 y UTF-16) en:
  - las apps .qvf de Qlik Sense Desktop (producción y demostración);
  - todos los archivos de entregables/evaluacion_3 (excepto el propio .env). Los .docx, .pptx y .xlsx están comprimidos:
    se busca dentro de cada parte descomprimida.
Nunca imprime un secreto: solo el NOMBRE de la variable y el archivo si hubiera coincidencia.

    .\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\buscar_secretos.py
"""
from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

E3_DIR = Path(__file__).resolve().parents[1]
RAIZ = E3_DIR.parents[1]
sys.path.insert(0, str(RAIZ))

from src.config.settings import read_dotenv  # noqa: E402

SENSIBLES = ("PASSWORD", "SECRET", "FERNET", "KEY", "TOKEN", "AIRFLOW_CONN")
APPS = Path(os.environ.get("USERPROFILE", "~")) / "Documents" / "Qlik" / "Sense" / "Apps"


OFFICE = {".docx", ".pptx", ".xlsx"}


def contenidos(archivo: Path):
    """Bytes del archivo y, si es de Office (un zip), los de cada parte descomprimida."""
    datos = archivo.read_bytes()
    yield "", datos
    if archivo.suffix.lower() in OFFICE:
        with zipfile.ZipFile(archivo) as z:
            for parte in z.namelist():
                yield parte, z.read(parte)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    secretos = {}
    for origen, ruta in (("E2", RAIZ / ".env"), ("E3", E3_DIR / ".env")):
        for k, v in read_dotenv(ruta).items():
            if any(s in k for s in SENSIBLES) and len(v) >= 8:
                secretos[f"{origen}:{k}"] = v
    apps = sorted(APPS.glob("Farmacias Chile DAR*.qvf"))
    entregables = sorted(p for p in E3_DIR.rglob("*") if "runtime" not in p.parts and p.name != ".env" and p.is_file())
    archivos = apps + entregables
    office = [a for a in entregables if a.suffix.lower() in OFFICE]
    print(f"{len(secretos)} secretos (de .env de la E2 y de la E3) buscados en {len(apps)} apps de Qlik Sense Desktop y "
          f"{len(entregables)} archivos de la E3 ({len(office)} de Office, revisados también descomprimidos)")
    hallazgos = 0
    for archivo in archivos:
        for parte, datos in contenidos(archivo):
            for nombre, valor in secretos.items():
                if valor.encode("utf-8") in datos or valor.encode("utf-16-le") in datos:
                    hallazgos += 1
                    print(f"  [FALLA] {nombre} aparece en {archivo}{' :: ' + parte if parte else ''}")
    for app in [a for a in archivos if a.suffix == ".qvf"]:
        print(f"  revisada: {app.name} ({app.stat().st_size:,} bytes)")
    print(f"\nResultado: {'TODO OK (ningún secreto en las apps ni en los entregables)' if hallazgos == 0 else f'{hallazgos} FALLA(S)'}")
    return 0 if hallazgos == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
