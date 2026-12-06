"""Captura de pantalla de las hojas de la app Qlik "Farmacias Chile DAR" (evidencia visual de la Evaluación 3).

Abre Qlik Sense Desktop en un navegador sin ventana (Chrome o Edge instalados, vía Playwright) y guarda una
imagen por hoja; las hojas extendidas se capturan en varias partes desplazando la cuadrícula.

Requisitos: Qlik Sense Desktop abierto y con la sesión iniciada; Python con `playwright` (no necesita descargar
navegadores: usa el Chrome/Edge del equipo).

    python entregables/evaluacion_3/scripts/capturar_hojas.py --salida entregables/evaluacion_3/evidencia/capturas
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import sync_playwright

APP = Path(os.environ.get("USERPROFILE", "~")) / "Documents" / "Qlik" / "Sense" / "Apps" / "Farmacias Chile DAR.qvf"
HOJAS = [("e3-hoja-dashboard", "1_dashboard"), ("e3-hoja-analysis", "2_analysis"),
         ("e3-hoja-reporting", "3_reporting"), ("e3-hoja-fichas", "4_fichas")]


def url_hoja(app: Path, hoja: str, base: str, identidad: str = "captura") -> str:
    """URL de la hoja en modo análisis. La 'identidad' abre una sesión propia (sin las selecciones del usuario
    ni sus cambios sin guardar): la captura muestra la app tal como quedó guardada."""
    return f"{base}/sense/app/{quote(str(app), safe='')}/sheet/{hoja}/state/analysis/identity/{identidad}"


def esperar_render(pagina, segundos: float) -> None:
    """Espera a que la hoja dibuje sus objetos (Qlik carga por WebSocket: no hay un evento 'listo' fiable)."""
    pagina.wait_for_selector(".qv-object, .qv-gridcell", timeout=60_000)
    time.sleep(segundos)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--app", type=Path, default=APP)
    ap.add_argument("--salida", type=Path, default=Path("capturas"))
    ap.add_argument("--base", default="http://localhost:4848")
    ap.add_argument("--ancho", type=int, default=1920)
    ap.add_argument("--alto", type=int, default=1080)
    ap.add_argument("--espera", type=float, default=6.0, help="segundos extra para que terminen de dibujarse")
    ap.add_argument("--hojas", nargs="*", help="ids de hoja (por defecto, las 4)")
    ap.add_argument("--navegador", default="chrome", choices=["chrome", "msedge"])
    args = ap.parse_args()

    args.salida.mkdir(parents=True, exist_ok=True)
    hojas = [(h, n) for h, n in HOJAS if not args.hojas or h in args.hojas]
    with sync_playwright() as pw:
        nav = pw.chromium.launch(channel=args.navegador, headless=True)
        ctx = nav.new_context(viewport={"width": args.ancho, "height": args.alto}, locale="es-CL",
                              device_scale_factor=1)
        pagina = ctx.new_page()
        for hoja, nombre in hojas:
            pagina.goto(url_hoja(args.app, hoja, args.base), wait_until="domcontentloaded")
            esperar_render(pagina, args.espera)
            archivo = args.salida / f"{nombre}.png"
            pagina.screenshot(path=str(archivo))
            print("captura:", archivo)
            # Hojas extendidas: se busca el contenedor que se desplaza y se captura cada tramo.
            buscar = """() => { let mejor = null, sobra = 20;
                for (const el of document.querySelectorAll('div')) {
                    const s = getComputedStyle(el).overflowY;
                    // solo el contenedor de la HOJA (contiene las celdas de la cuadrícula), no el scroll de una tabla
                    if ((s === 'auto' || s === 'scroll') && el.scrollHeight - el.clientHeight > sobra
                        && el.clientHeight > 300 && el.querySelector('.qv-gridcell') && !el.closest('.qv-gridcell'))
                        { mejor = el; sobra = el.scrollHeight - el.clientHeight; } }
                if (mejor) mejor.setAttribute('data-captura-scroll', '1');
                return !!mejor; }"""
            if pagina.evaluate(buscar):
                parte = 2
                while parte <= 6 and pagina.evaluate("""() => { const g = document.querySelector('[data-captura-scroll]');
                        const antes = g.scrollTop; g.scrollTop = antes + g.clientHeight - 40; return g.scrollTop > antes; }"""):
                    time.sleep(args.espera / 2)
                    archivo = args.salida / f"{nombre}_parte{parte}.png"
                    pagina.screenshot(path=str(archivo))
                    print("captura:", archivo)
                    parte += 1
        nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
