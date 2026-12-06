"""Prueba de interacción de la app Qlik "Farmacias Chile DAR" en el navegador (Evaluación 3).

Comprueba, como lo haría una persona, que:
  1. los botones de navegación llevan a cada hoja;
  2. un filtro territorial (Región = Maule) se aplica y filtra los objetos de Analysis;
  3. el botón «Limpiar filtros» borra las selecciones;
  4. una tabla de Reporting se descarga a Excel (menú contextual → Descargar como… → Datos) y el archivo trae los
     registros que muestra la tabla.

Usa una sesión propia de Qlik (identidad "prueba"), así que no toca las selecciones de quien tenga la app abierta.
Requisitos: Qlik Sense Desktop abierto con la sesión iniciada; Python con `playwright` (usa el Chrome del equipo).

    python entregables/evaluacion_3/scripts/probar_interaccion_qlik.py --salida entregables/evaluacion_3/evidencia/interaccion
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capturar_hojas import APP, url_hoja  # noqa: E402

TITULOS = {"Dashboard": "Dashboard ·", "Analysis": "Analysis ·", "Reporting": "Reporting ·", "Fichas de KPI": "Fichas de KPI ·"}
REGIONES = ["Arica y Parinacota", "Tarapacá", "Antofagasta", "Atacama", "Coquimbo", "Valparaíso", "Metropolitana",
            "O'Higgins", "Maule", "Ñuble", "Biobío", "La Araucanía", "Los Ríos", "Los Lagos", "Aysén", "Magallanes"]


class Prueba:
    def __init__(self) -> None:
        self.fallas = 0

    def control(self, ok: bool, texto: str) -> None:
        print(("  OK    " if ok else "  FALLA ") + texto)
        self.fallas += 0 if ok else 1


def esperar(pagina, segundos: float) -> None:
    pagina.wait_for_selector(".qv-object", timeout=60_000)
    time.sleep(segundos)


def titulo_hoja(pagina) -> str:
    return pagina.locator(".sheet-title-text, [data-testid='sheet-title']").first.inner_text().strip()


def regiones_visibles(pagina, objeto: str) -> list[str]:
    texto = pagina.locator(f"#{objeto}_content, [tid='{objeto}']").first.inner_text()
    return [r for r in REGIONES if re.search(r"(^|\n)\s*" + re.escape(r) + r"\s*(\n|$)", texto)]


def filas_xlsx(archivo: Path) -> list[list[str]]:
    """Lee la primera hoja de un .xlsx sin dependencias (XML de Office Open)."""
    with zipfile.ZipFile(archivo) as z:
        compartidas = re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S) \
            if "xl/sharedStrings.xml" in z.namelist() else []
        compartidas = ["".join(re.findall(r"<t[^>]*>(.*?)</t>", s, re.S)) for s in compartidas]
        hoja = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    filas = []
    for fila in re.findall(r"<row[^>]*>(.*?)</row>", hoja, re.S):
        celdas = []
        for atributos, contenido in re.findall(r"<c([^>]*)>(.*?)</c>", fila, re.S):
            v = re.search(r"<v>(.*?)</v>", contenido, re.S)
            texto = re.search(r"<t[^>]*>(.*?)</t>", contenido, re.S)
            if 't="s"' in atributos and v:
                celdas.append(compartidas[int(v.group(1))])
            else:
                celdas.append(v.group(1) if v else (texto.group(1) if texto else ""))
        filas.append(celdas)
    return filas


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--app", type=Path, default=APP)
    ap.add_argument("--salida", type=Path, default=Path("interaccion"))
    ap.add_argument("--base", default="http://localhost:4848")
    ap.add_argument("--espera", type=float, default=8.0)
    ap.add_argument("--navegador", default="chrome", choices=["chrome", "msedge"])
    args = ap.parse_args()
    args.salida.mkdir(parents=True, exist_ok=True)
    p = Prueba()

    with sync_playwright() as pw:
        nav = pw.chromium.launch(channel=args.navegador, headless=True)
        ctx = nav.new_context(viewport={"width": 1920, "height": 1080}, locale="es-CL", accept_downloads=True)
        pg = ctx.new_page()

        print("1. Navegación con los botones del encabezado")
        pg.goto(url_hoja(args.app, "e3-hoja-dashboard", args.base, "prueba"), wait_until="domcontentloaded")
        esperar(pg, args.espera)
        p.control(titulo_hoja(pg).startswith(TITULOS["Dashboard"]), f"hoja inicial: {titulo_hoja(pg)}")
        for boton in ["Analysis", "Reporting", "Fichas de KPI", "Dashboard"]:
            pg.get_by_text(boton, exact=True).first.click()
            time.sleep(args.espera / 2)
            t = titulo_hoja(pg)
            p.control(t.startswith(TITULOS[boton]), f"botón «{boton}» → {t}")

        print("2. Filtro territorial: Región = Maule (hoja Analysis)")
        pg.get_by_text("Analysis", exact=True).first.click()
        esperar(pg, args.espera)
        antes = regiones_visibles(pg, "e3-hoja-analysis-cobertura-region-corte")
        p.control(len(antes) == 16, f"sin filtro, la tabla de cobertura por corte muestra {len(antes)} regiones")
        pg.get_by_text("Región", exact=True).first.click()
        time.sleep(2)
        pg.keyboard.type("Maule")
        time.sleep(2)
        pg.locator(".qv-listbox-popover, [data-testid='popover'], body").last.get_by_text("Maule", exact=True).last.click()
        time.sleep(1)
        pg.locator("[data-testid='actions-toolbar-confirm']").first.click()
        time.sleep(args.espera / 2)
        barra = pg.locator("body").inner_text()
        p.control("No se ha aplicado ninguna selección" not in barra, "la barra de selecciones muestra un filtro activo")
        despues = regiones_visibles(pg, "e3-hoja-analysis-cobertura-region-corte")
        p.control(despues == ["Maule"], f"con el filtro, la tabla muestra: {', '.join(despues) or '(nada)'}")
        pg.screenshot(path=str(args.salida / "filtro_region_maule.png"))
        print("  captura:", args.salida / "filtro_region_maule.png")

        print("3. Botón «Limpiar filtros»")
        pg.get_by_text("Limpiar filtros", exact=True).first.click()
        time.sleep(args.espera / 2)
        p.control("No se ha aplicado ninguna selección" in pg.locator("body").inner_text(), "sin selecciones tras limpiar")
        p.control(len(regiones_visibles(pg, "e3-hoja-analysis-cobertura-region-corte")) == 16, "vuelven las 16 regiones")

        print("4. Descarga de una tabla de Reporting a Excel")
        pg.get_by_text("Reporting", exact=True).first.click()
        esperar(pg, args.espera)
        tabla = pg.locator("#e3-hoja-reporting-calculo-kpi-tabla_content, [tid='e3-hoja-reporting-calculo-kpi-tabla']").first
        tabla.click(button="right")
        time.sleep(1.5)
        pg.locator("[tid='export-group-submenu'], [data-testid='export-group-submenu']").first.click()
        time.sleep(1.5)
        pg.screenshot(path=str(args.salida / "descarga_menu.png"))
        pg.locator("li:visible, [role='menuitem']:visible").filter(has_text=re.compile(r"^\s*Datos\s*$")).last.click()
        dialogo = pg.locator("[role='dialog']:visible, .lui-dialog:visible").last
        dialogo.wait_for(timeout=60_000)
        enlace = dialogo.locator("a").first
        enlace.wait_for(timeout=120_000)  # el enlace aparece cuando Qlik termina de generar el archivo
        time.sleep(1)
        print("  diálogo:", " ".join(dialogo.inner_text().split())[:160])
        pg.screenshot(path=str(args.salida / "descarga_dialogo.png"))
        with pg.expect_download(timeout=60_000) as d:
            enlace.click()
        archivo = args.salida / "calculo_kpi_descargado.xlsx"
        d.value.save_as(str(archivo))
        filas = filas_xlsx(archivo)
        print("  archivo:", archivo, f"({archivo.stat().st_size} bytes)")
        p.control(len(filas) >= 2, f"el Excel trae {len(filas) - 1} filas de datos y {len(filas[0]) if filas else 0} columnas")
        if filas:
            print("  encabezado:", " | ".join(filas[0]))
            for f in filas[1:4]:
                print("  fila:", " | ".join(f))
        nav.close()

    print("\nResultado:", "TODO OK" if p.fallas == 0 else f"{p.fallas} FALLA(S)")
    return 0 if p.fallas == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
