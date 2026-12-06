"""Maneja el chat web en un navegador real (Playwright + Chrome) y verifica lo que se dibuja. Lo llama probar_chat_web.py.

Usa el Python del sistema (el que tiene playwright, igual que capturar_hojas.py):
    python entregables\\evaluacion_3\\agente\\navegar_chat_web.py http://127.0.0.1:<puerto>/ <carpeta de capturas>
"""
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, SALIDA = sys.argv[1], Path(sys.argv[2])
SALIDA.mkdir(parents=True, exist_ok=True)
sys.stdout.reconfigure(encoding="utf-8")
fallas = 0


def control(cond, texto):
    global fallas
    fallas += not cond
    print(("OK    " if cond else "FALLA ") + texto, flush=True)


def numero(texto):
    m = re.search(r"−?\d[\d.]*(,\d+)?", texto or "")
    return float(m.group(0).replace("−", "-").replace(".", "").replace(",", ".")) if m else None


with sync_playwright() as p:
    try:
        navegador = p.chromium.launch(channel="chrome")
    except Exception:  # noqa: BLE001
        navegador = p.chromium.launch()
    pag = navegador.new_page(viewport={"width": 1440, "height": 900})
    errores = []
    pag.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
    pag.on("pageerror", lambda e: errores.append(str(e)))

    def captura(nombre, turno=None):
        if turno is not None:
            turno.evaluate("n => n.scrollIntoView({block: 'start'})")
        pag.wait_for_timeout(700)
        pag.screenshot(path=str(SALIDA / nombre))

    def preguntar(texto, n, con_boton=None):
        if con_boton:
            pag.click(con_boton)
        else:
            pag.fill("#pregunta", texto)
            pag.press("#pregunta", "Enter")
        pag.wait_for_function("n => document.querySelectorAll('.turno').length >= n && !document.querySelector('.pasos')",
                              arg=n, timeout=90000)
        return pag.locator(".turno").nth(n - 1)

    pag.goto(URL)
    pag.wait_for_selector(".lista-kpi li button")
    kpis = pag.locator(".lista-kpi li")
    control(kpis.count() == 5, "el panel lateral muestra los 5 KPI leídos de la base")
    contexto = pag.inner_text("#contexto")
    control("Producción" in contexto and "bi_lector, solo lectura" in contexto, "la cabecera muestra la base y el usuario de solo lectura")
    valor_ind01_panel = numero(kpis.nth(0).locator(".valor").inner_text())
    captura("1_inicio.png")

    # 1. Pregunta de la demostración, con el botón de inicio rápido
    t = preguntar(None, 1, con_boton=".inicio-rapido button >> nth=0")
    valor_tarjeta = numero(t.locator(".kpi-valor").first.inner_text())
    control(t.locator(".kpi").count() == 1 and valor_tarjeta == valor_ind01_panel,
            f"IND01: la tarjeta dibuja {valor_tarjeta} %, el mismo valor del panel lateral")
    texto = t.locator(".respuesta").inner_text()
    control(numero(re.search(r"vale ([\d.,]+)", texto).group(1)) == valor_tarjeta if "vale" in texto else False,
            "la cifra del texto del modelo coincide con la tarjeta dibujada por el programa")
    control(t.locator(".estado").count() >= 1, "el estado de la meta va con ícono y texto (no solo color)")
    control(t.locator(".pregunta-usuario").count() == 0 and pag.locator(".pregunta-usuario").count() == 1, "la pregunta aparece como burbuja del usuario")
    captura("2_kpi_ind01.png", t)

    # 2. Regiones bajo el 50 %
    t = preguntar(None, 2, con_boton=".inicio-rapido button >> nth=1") if pag.locator(".inicio-rapido button").count() and pag.is_visible(".inicio-rapido") else preguntar("¿Qué regiones tienen menos de la mitad de sus comunas con establecimientos?", 2)
    filas = t.locator(".fila")
    rojas = t.locator(".barra.no").count()
    lista_texto = t.locator(".respuesta li").count()
    control(filas.count() == 16, "dibuja las 16 regiones")
    control(rojas == lista_texto and rojas > 0, f"{rojas} barras bajo el umbral = {lista_texto} regiones que nombra el texto")
    pag.wait_for_timeout(600)
    ancho = t.locator(".barra").first.evaluate("n => n.getBoundingClientRect().width")
    control(ancho > 0, "las barras se dibujan con su ancho")
    filas.nth(0).hover()               # la primera vez desplaza la conversación (y el desplazamiento oculta el tooltip)
    pag.wait_for_timeout(800)
    filas.nth(0).hover(position={"x": 60, "y": 8})
    control(pag.is_visible("#tooltip") and "comunas con establecimientos" in pag.inner_text("#tooltip"), "al pasar el mouse, el tooltip muestra el detalle de la región")
    captura("3_regiones.png", t)
    pag.mouse.move(5, 5)
    t.locator(".origen summary").click()
    sql = t.locator("pre.sql").first.inner_text()
    control("FROM bi.v_region_corte" in sql, "el bloque «Origen» muestra el SQL ejecutado sobre bi.v_region_corte")
    control(t.locator(".copiar").count() >= 1, "cada SQL tiene su botón para copiar")
    t.locator(".origen").evaluate("n => n.scrollIntoView({block: 'start'})")
    pag.wait_for_timeout(500)
    pag.screenshot(path=str(SALIDA / "4_origen.png"))

    # 3. Región Metropolitana (botón de inicio rápido ya no está: se escribe y se envía con Enter)
    t = preguntar("¿Cuántas comunas de la Región Metropolitana tienen oferta pero ningún turno vigente?", 3)
    alerta = numero(t.locator(".cifra.alerta .valor").inner_text())
    control(alerta is not None and f" {int(alerta)} comunas" in t.locator(".respuesta").inner_text(),
            f"RM: la cifra dibujada ({int(alerta or 0)}) coincide con la del texto")
    captura("5_region_rm.png", t)

    # 4. Evolución con gráfico de línea
    t = preguntar("¿Cómo ha evolucionado el IND02 entre los cortes?", 4)
    puntos = t.locator("circle.punto").count()
    control(t.locator("path.linea-serie").count() == 1 and puntos >= 2, f"IND02: gráfico de línea con {puntos} cortes y la meta")
    t.locator("svg").first.hover(position={"x": 60, "y": 100})
    pag.wait_for_timeout(800)
    t.locator("svg").first.hover(position={"x": 70, "y": 100})
    control(pag.is_visible("#tooltip") and "%" in pag.inner_text("#tooltip"), "el gráfico responde al mouse con el valor del corte más cercano")
    captura("6_evolucion.png", t)
    pag.mouse.move(5, 5)
    t.locator(".tabla-vista summary").click()
    control(t.locator(".tabla-vista tbody tr").count() == puntos, "el gráfico tiene su vista de tabla con los mismos cortes")

    # 5. Ficha y 6. comunas
    t = preguntar("¿Cuál es la fórmula del IND04 y quién es su usuario responsable?", 5)
    control("Fórmula" in t.locator(".ficha").inner_text(), "la ficha del KPI se muestra como definición")
    t = preguntar("¿Qué comunas de Magallanes no tienen ningún establecimiento?", 6)
    chips = t.locator(".chips li").count()
    control(chips > 0 and str(chips) in t.locator(".datos-bloque h4").inner_text(), f"Magallanes: {chips} comunas listadas, igual que el total")
    captura("7_comunas.png", t)

    # 7. Fuera de alcance, 8. texto con HTML (no se interpreta), 9. cuota agotada
    t = preguntar("¿Cuál es la capital de Francia?", 7)
    control(t.locator(".datos").count() == 0 and "no consultó la base" in t.locator(".origen summary").inner_text(),
            "fuera de alcance: no dibuja datos y el origen dice que no consultó la base")
    t = preguntar('<img src=x onerror="document.body.dataset.xss=1"> hola', 8)
    control(pag.locator(".conversacion img").count() == 0 and "<img" in pag.locator(".pregunta-usuario").nth(7).inner_text()
            and pag.evaluate("document.body.dataset.xss") is None, "el HTML escrito en la pregunta se muestra como texto y no se ejecuta")
    t = preguntar("Prueba de cuota agotada", 9)
    control("cuota DIARIA" in t.locator(".aviso").inner_text(), "cuota diaria agotada: aviso claro en la conversación")
    captura("8_aviso_cuota.png", t)

    # 10. Nueva conversación
    pag.click("#nueva")
    pag.wait_for_timeout(400)
    control(pag.locator(".turno").count() == 0 and pag.is_visible("#bienvenida"), "«Nueva conversación» limpia el chat y vuelve a la bienvenida")
    control(not pag.is_disabled("#pregunta"), "el campo de pregunta queda habilitado")

    # 11. Pantalla angosta
    pag.set_viewport_size({"width": 390, "height": 844})
    t = preguntar("¿Qué regiones tienen menos de la mitad de sus comunas con establecimientos?", 1)
    desborde = pag.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
    control(not desborde, "en una pantalla de 390 px no hay desplazamiento horizontal")
    captura("9_movil.png", t)

    control(not errores, "sin errores en la consola del navegador ni bloqueos de la política de contenido"
            + (f": {errores[:3]}" if errores else ""))
    navegador.close()

sys.exit(1 if fallas else 0)
