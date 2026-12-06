r"""Gráficos PNG para el bot de Telegram del agente «Farmacias Chile DAR».

Replica en imágenes nítidas (supersampling 2x con Pillow) la identidad visual de web/chat.css y la app de Qlik:
  - graficar_kpi: tarjeta detallada (1 KPI) o grilla (los 5 KPI) con cumplimiento, brecha y variación;
  - graficar_regiones: resumen regional (1 región) o barras horizontales norte-sur con umbral IND03 (50 %);
  - graficar_evolucion: serie histórica 0-100 % con línea de meta y etiquetas sin colisión;
  - graficar_cortes: barras horizontales de establecimientos por corte disponible.

Todas las funciones son puras y thread-safe (no comparten estado mutable ni usan GUI).
"""
from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Paleta idéntica a entregables/evaluacion_3/agente/web/chat.css
MARINO = "#1F3A5F"
AZUL = "#3E6A9E"
AZUL_SUAVE = "#E6EDF5"
FONDO = "#F2F5F8"
SUPERFICIE = "#FFFFFF"
TINTA = "#1F2933"
TINTA_2 = "#52606D"
TINTA_3 = "#66717E"
BORDE = "#D5DDE5"
BORDE_SUAVE = "#E4E9EF"
VERDE = "#2E7D32"
VERDE_SUAVE = "#DCEFDD"
ROJO = "#C62828"
ROJO_SUAVE = "#F9DADA"
NARANJO = "#EF6C00"
NARANJO_SUAVE = "#FFF3E0"
PISTA = "#E8EEF4"

ESCALA = 2  # supersampling 2x -> reescalado LANCZOS para bordes y tipografía nítidos
FUENTES_DIR = Path(r"C:\Windows\Fonts")
RUTAS_FUENTE = {
    "regular": ("segoeui.ttf", "arial.ttf"),
    "bold": ("segoeuib.ttf", "arialbd.ttf"),
    "titulo": ("bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf"),
}


@dataclass(frozen=True)
class Grafico:
    herramienta: str
    titulo: str
    caption: str
    png: bytes


@lru_cache(maxsize=64)
def _fuente(estilo: str, tamano: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    px = max(10, int(round(tamano * ESCALA)))
    for nombre in RUTAS_FUENTE.get(estilo, RUTAS_FUENTE["regular"]):
        ruta = FUENTES_DIR / nombre
        if ruta.exists():
            try:
                return ImageFont.truetype(str(ruta), px)
            except OSError:
                continue
    return ImageFont.load_default()


# ----------------------------------------------------------------------------------------------------------------------
# Formato numérico y de fechas (es-CL)
# ----------------------------------------------------------------------------------------------------------------------
def _num(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt(x: float, dec: int = 0) -> str:
    signo = "-" if x < 0 else ""
    texto = f"{abs(x):,.{dec}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return signo + texto


def _pct(v) -> str:
    n = _num(v)
    return "—" if n is None else f"{_fmt(n, 2)} %"


def _entero(v) -> str:
    n = _num(v)
    return "—" if n is None else _fmt(n, 0)


def _pp(v) -> str:
    n = _num(v)
    if n is None:
        return "—"
    prefijo = "+" if n > 0 else "-" if n < 0 else ""
    return f"{prefijo}{_fmt(abs(n), 2)} pp"


def _fecha(iso) -> str:
    if not iso:
        return "—"
    s = str(iso)[:10]
    partes = s.split("-")
    return "-".join(reversed(partes)) if len(partes) == 3 else s


def _corto(iso) -> str:
    f = _fecha(iso)
    return f[:5] if len(f) >= 5 else f


# ----------------------------------------------------------------------------------------------------------------------
# Primitivas de dibujo en coordenadas lógicas (multiplicadas por ESCALA)
# ----------------------------------------------------------------------------------------------------------------------
def _px(v: float) -> int:
    return int(round(v * ESCALA))


def _lienzo(ancho: int, alto: int, fondo: str = FONDO) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (_px(ancho), _px(alto)), fondo)
    return img, ImageDraw.Draw(img)


def _exportar(img: Image.Image, ancho_objetivo: int) -> bytes:
    alto_objetivo = max(1, int(round(img.height * (ancho_objetivo / img.width))))
    final = img.resize((ancho_objetivo, alto_objetivo), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    final.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _texto(draw: ImageDraw.ImageDraw, x: float, y: float, texto: str, fuente, color: str = TINTA,
           anchor: str = "la") -> None:
    draw.text((_px(x), _px(y)), str(texto), font=fuente, fill=color, anchor=anchor)


def _ancho_texto(draw: ImageDraw.ImageDraw, texto: str, fuente) -> float:
    box = draw.textbbox((0, 0), str(texto), font=fuente)
    return (box[2] - box[0]) / ESCALA


def _truncar(draw: ImageDraw.ImageDraw, texto: str, fuente, max_ancho: float) -> str:
    s = str(texto)
    if _ancho_texto(draw, s, fuente) <= max_ancho:
        return s
    while len(s) > 1 and _ancho_texto(draw, s + "…", fuente) > max_ancho:
        s = s[:-1]
    return s.rstrip() + "…"


def _envolver(draw: ImageDraw.ImageDraw, texto: str, fuente, max_ancho: float, max_lineas: int = 3) -> list[str]:
    palabras = str(texto).split()
    if not palabras:
        return [""]
    lineas: list[str] = []
    actual = palabras[0]
    for pal in palabras[1:]:
        candidato = f"{actual} {pal}"
        if _ancho_texto(draw, candidato, fuente) <= max_ancho:
            actual = candidato
        else:
            lineas.append(actual)
            actual = pal
            if len(lineas) == max_lineas - 1:
                resto = [actual, *palabras[palabras.index(pal) + 1:]] if False else None
                break
    else:
        lineas.append(actual)
        return lineas
    # Reconstrucción segura para la última línea cuando se alcanza max_lineas
    usadas = sum(len(l.split()) for l in lineas)
    restante = " ".join(palabras[usadas:])
    lineas.append(_truncar(draw, restante, fuente, max_ancho))
    return lineas


def _rect_redondeado(draw: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float, radio: float,
                     relleno: str, borde: str | None = None, grosor: float = 1.0) -> None:
    draw.rounded_rectangle(
        (_px(x0), _px(y0), _px(x1), _px(y1)),
        radius=_px(radio),
        fill=relleno,
        outline=borde,
        width=max(1, _px(grosor)) if borde else 0,
    )


def _linea(draw: ImageDraw.ImageDraw, puntos: list[tuple[float, float]], color: str, grosor: float = 2.0) -> None:
    draw.line([(_px(x), _px(y)) for x, y in puntos], fill=color, width=max(1, _px(grosor)))


def _linea_punteada_v(draw: ImageDraw.ImageDraw, x: float, y0: float, y1: float, color: str,
                      grosor: float = 1.5, trazo: float = 6, espacio: float = 4) -> None:
    y = y0
    while y < y1:
        fin = min(y + trazo, y1)
        _linea(draw, [(x, y), (x, fin)], color, grosor)
        y += trazo + espacio


def _linea_punteada_h(draw: ImageDraw.ImageDraw, x0: float, x1: float, y: float, color: str,
                      grosor: float = 1.5, trazo: float = 6, espacio: float = 4) -> None:
    x = x0
    while x < x1:
        fin = min(x + trazo, x1)
        _linea(draw, [(x, y), (fin, y)], color, grosor)
        x += trazo + espacio


def _pill_estado(draw: ImageDraw.ImageDraw, x: float, y: float, cumple: bool,
                 si: str = "Cumple", no: str = "No cumple") -> float:
    """Dibuja un chip de estado con ícono vectorial y devuelve su ancho lógico."""
    etiqueta = si if cumple else no
    f = _fuente("bold", 12)
    w = _ancho_texto(draw, etiqueta, f) + 32
    fondo = VERDE_SUAVE if cumple else ROJO_SUAVE
    tinta = VERDE if cumple else ROJO
    _rect_redondeado(draw, x, y, x + w, y + 24, 12, fondo)
    ix, iy = x + 13, y + 12
    if cumple:
        _linea(draw, [(ix - 4, iy), (ix - 1, iy + 3), (ix + 4, iy - 3)], tinta, 2.0)
    else:
        _linea(draw, [(ix - 3, iy - 3), (ix + 3, iy + 3)], tinta, 2.0)
        _linea(draw, [(ix + 3, iy - 3), (ix - 3, iy + 3)], tinta, 2.0)
    _texto(draw, x + 23, y + 12, etiqueta, f, tinta, anchor="lm")
    return w


def _cabecera_y_pie(draw: ImageDraw.ImageDraw, ancho: int, alto: int, titulo: str, subtitulo: str,
                    fuente_texto: str) -> None:
    _rect_redondeado(draw, 0, 0, ancho, 6, 0, MARINO)
    _texto(draw, 28, 24, titulo, _fuente("titulo", 22), MARINO)
    if subtitulo:
        _texto(draw, 28, 52, _truncar(draw, subtitulo, _fuente("regular", 13), ancho - 56),
               _fuente("regular", 13), TINTA_2)
    if fuente_texto:
        _texto(draw, 28, alto - 18, _truncar(draw, fuente_texto, _fuente("regular", 11), ancho - 56),
               _fuente("regular", 11), TINTA_3, anchor="ls")


# ----------------------------------------------------------------------------------------------------------------------
# Renderizadores por herramienta
# ----------------------------------------------------------------------------------------------------------------------
def graficar_kpi(r: dict) -> Grafico | None:
    lista = r.get("kpi") or []
    if not lista:
        return None
    corte = _fecha(r.get("corte") or lista[0].get("corte"))
    fuente_datos = f"Fuente: {str(r.get('fuente') or 'bi.v_kpi_valor').split(' (')[0]} · Farmacias Chile DAR"

    if len(lista) == 1:
        k = lista[0]
        ancho, alto = 760, 330
        img, draw = _lienzo(ancho, alto)
        _cabecera_y_pie(draw, ancho, alto, f"{k.get('codigo', '')} · {k.get('kpi_nombre', '')}",
                        f"Corte {corte}", fuente_datos)
        _rect_redondeado(draw, 28, 82, ancho - 28, alto - 38, 12, SUPERFICIE, BORDE, 1)

        cumple = k.get("estado_meta") == "Cumple"
        valor = _pct(k.get("valor")) if k.get("unidad") == "%" else f"{_entero(k.get('valor'))} {k.get('unidad') or ''}".strip()
        _texto(draw, 52, 108, valor, _fuente("bold", 44), MARINO)
        w_pill = _pill_estado(draw, 52, 166, cumple)
        _texto(draw, 52 + w_pill + 12, 178, f"Meta {k.get('meta', '—')}", _fuente("regular", 14), TINTA_2, anchor="lm")

        # Columna derecha con detalles
        dx_lbl, dx_val = 395, ancho - 52
        detalles = [
            ("Numerador / denominador", f"{_entero(k.get('numerador'))} / {_entero(k.get('denominador'))}", TINTA),
            ("Brecha a la meta", _pp(k.get("brecha_pp")), VERDE if (_num(k.get("brecha_pp")) or 0) >= 0 else ROJO),
        ]
        v = _num(k.get("variacion_pp"))
        if v is not None:
            menor_mejor = str(k.get("meta") or "").strip().startswith("≤")
            mejora = (v < 0) if menor_mejor else (v > 0)
            col_v = TINTA_2 if v == 0 else (VERDE if mejora else ROJO)
            flecha = "" if v == 0 else ("▲ " if v > 0 else "▼ ")
            desde = f" (vs {_fecha(k.get('corte_anterior'))})" if k.get("corte_anterior") else ""
            detalles.append(("Variación", "sin cambio" if v == 0 else f"{flecha}{_pp(v)}{desde}", col_v))
        if k.get("region_minima"):
            detalles.append(("Región que lo determina", str(k["region_minima"]), MARINO))

        y = 112
        for lbl, val, col in detalles:
            _texto(draw, dx_lbl, y, lbl, _fuente("regular", 13), TINTA_2)
            _texto(draw, dx_val, y, _truncar(draw, val, _fuente("bold", 14), 190), _fuente("bold", 14), col, anchor="ra")
            _linea(draw, [(dx_lbl, y + 24), (dx_val, y + 24)], BORDE_SUAVE, 1)
            y += 38

        titulo = f"{k.get('codigo', 'KPI')} al {corte}"
        return Grafico("consultar_kpi", titulo, f"{titulo}: {valor} ({k.get('estado_meta', '')})", _exportar(img, 1080))

    # Varios KPI (ej. los 5 indicadores) en grilla de 2 columnas
    cols = 2
    filas_n = (len(lista) + cols - 1) // cols
    card_w, card_h, gap = 410, 178, 16
    ancho = 28 * 2 + cols * card_w + (cols - 1) * gap
    alto = 86 + filas_n * card_h + (filas_n - 1) * gap + 42
    img, draw = _lienzo(ancho, alto)
    _cabecera_y_pie(draw, ancho, alto, f"Indicadores al {corte}",
                    f"{len(lista)} indicadores clave de desempeño", fuente_datos)

    for idx, k in enumerate(lista):
        col_i, row_i = idx % cols, idx // cols
        x0 = 28 + col_i * (card_w + gap)
        y0 = 84 + row_i * (card_h + gap)
        x1, y1 = x0 + card_w, y0 + card_h
        _rect_redondeado(draw, x0, y0, x1, y1, 10, SUPERFICIE, BORDE, 1)

        # Código y nombre
        _rect_redondeado(draw, x0 + 16, y0 + 14, x0 + 74, y0 + 36, 6, AZUL_SUAVE)
        _texto(draw, x0 + 45, y0 + 25, k.get("codigo", ""), _fuente("bold", 12), MARINO, anchor="mm")
        nombre = _truncar(draw, k.get("kpi_nombre", ""), _fuente("bold", 13), card_w - 102)
        _texto(draw, x0 + 84, y0 + 25, nombre, _fuente("bold", 13), TINTA, anchor="lm")

        cumple = k.get("estado_meta") == "Cumple"
        valor = _pct(k.get("valor")) if k.get("unidad") == "%" else f"{_entero(k.get('valor'))} {k.get('unidad') or ''}".strip()
        _texto(draw, x0 + 16, y0 + 50, valor, _fuente("bold", 30), MARINO)
        w_pill = _pill_estado(draw, x0 + 16, y0 + 92, cumple)
        _texto(draw, x0 + 16 + w_pill + 10, y0 + 104, f"Meta {k.get('meta', '—')}", _fuente("regular", 12), TINTA_2, anchor="lm")

        _linea(draw, [(x0 + 16, y0 + 126), (x1 - 16, y0 + 126)], BORDE_SUAVE, 1)
        pie_izq = f"Num/Den: {_entero(k.get('numerador'))} / {_entero(k.get('denominador'))}"
        _texto(draw, x0 + 16, y0 + 136, pie_izq, _fuente("regular", 12), TINTA_2)
        brecha = f"Brecha {_pp(k.get('brecha_pp'))}"
        _texto(draw, x1 - 16, y0 + 136, brecha, _fuente("bold", 12),
               VERDE if (_num(k.get("brecha_pp")) or 0) >= 0 else ROJO, anchor="ra")
        if k.get("region_minima"):
            _texto(draw, x0 + 16, y0 + 154, f"Mínimo: {k['region_minima']}", _fuente("regular", 11), MARINO)

    titulo = f"Indicadores al {corte}"
    return Grafico("consultar_kpi", titulo, f"Resumen de los {len(lista)} KPI al {corte}", _exportar(img, 1140))


def graficar_regiones(r: dict) -> Grafico | None:
    regiones = r.get("regiones") or []
    if not regiones:
        return None
    corte = _fecha(r.get("corte") or regiones[0].get("corte"))
    fuente_datos = f"Fuente: {str(r.get('fuente') or 'bi.v_region_corte').split(' (')[0]} · Farmacias Chile DAR"

    if len(regiones) == 1:
        g = regiones[0]
        cumple = g.get("cumple_umbral_ind03") == "Sí"
        ancho, alto = 760, 290
        img, draw = _lienzo(ancho, alto)
        _cabecera_y_pie(draw, ancho, alto, f"Región {g.get('region', '')}", f"Corte {corte}", fuente_datos)
        cajas = [
            ("Cobertura comunal", _pct(g.get("pct_cobertura_comunal")),
             "Sobre umbral IND03 (50 %)" if cumple else "Bajo umbral IND03 (50 %)", VERDE if cumple else ROJO, SUPERFICIE),
            ("Comunas con oferta", f"{_entero(g.get('comunas_con_establecimiento'))} / {_entero(g.get('comunas_total'))}",
             "con al menos un establecimiento", MARINO, SUPERFICIE),
            ("Con turno vigente", _entero(g.get("comunas_con_turno_vigente")),
             "comunas con turno al día", MARINO, SUPERFICIE),
            ("Con oferta y sin turno", _entero(g.get("comunas_con_oferta_sin_turno")),
             "requieren cobertura de turno", NARANJO, NARANJO_SUAVE),
            ("Establecimientos", _entero(g.get("n_establecimientos")),
             f"{_pct(g.get('pct_del_total_nacional'))} del país", MARINO, SUPERFICIE),
        ]
        # 3 cajas arriba, 2 abajo
        coords = [
            (28, 84, 260, 166), (274, 84, 506, 166), (520, 84, 732, 166),
            (28, 178, 374, 256), (388, 178, 732, 256),
        ]
        for (x0, y0, x1, y1), (lbl, val, sub, col, bg) in zip(coords, cajas):
            _rect_redondeado(draw, x0, y0, x1, y1, 10, bg, BORDE, 1)
            _texto(draw, x0 + 14, y0 + 12, lbl, _fuente("regular", 12), TINTA_2)
            _texto(draw, x0 + 14, y0 + 30, val, _fuente("bold", 22), col)
            _texto(draw, x0 + 14, y0 + 60, _truncar(draw, sub, _fuente("regular", 11), x1 - x0 - 24),
                   _fuente("regular", 11), TINTA_2)
        titulo = f"Región {g.get('region', '')} ({corte})"
        return Grafico("cobertura_regiones", titulo, f"{titulo}: cobertura {_pct(g.get('pct_cobertura_comunal'))}",
                       _exportar(img, 1080))

    umbral = _num(regiones[0].get("umbral_ind03")) or 50.0
    bajo = sum(1 for g in regiones if (_num(g.get("pct_cobertura_comunal")) or 0) < umbral)
    ancho = 920
    alto_fila = 34
    y_inicio = 122
    alto = y_inicio + len(regiones) * alto_fila + 66
    img, draw = _lienzo(ancho, alto)
    verbo = "región queda" if bajo == 1 else "regiones quedan"
    _cabecera_y_pie(draw, ancho, alto, f"Cobertura comunal por región ({corte})",
                    f"{bajo} {verbo} bajo el umbral de {_fmt(umbral)} % (meta de IND03). De norte a sur.", fuente_datos)

    # Leyenda
    ly = 84
    _rect_redondeado(draw, 28, ly, 42, ly + 14, 3, VERDE)
    _texto(draw, 48, ly + 7, f"{_fmt(umbral)} % o más", _fuente("regular", 12), TINTA, anchor="lm")
    _rect_redondeado(draw, 165, ly, 179, ly + 14, 3, ROJO)
    _texto(draw, 185, ly + 7, f"Menos de {_fmt(umbral)} %", _fuente("regular", 12), TINTA, anchor="lm")
    _linea_punteada_v(draw, 320, ly, ly + 14, MARINO, 2, 4, 2)
    _texto(draw, 330, ly + 7, f"Umbral IND03 ({_fmt(umbral)} %)", _fuente("regular", 12), MARINO, anchor="lm")

    x_barra0, x_barra1 = 225, 745
    ancho_barra = x_barra1 - x_barra0
    _rect_redondeado(draw, 20, y_inicio - 12, ancho - 20, alto - 34, 12, SUPERFICIE, BORDE, 1)

    for i, g in enumerate(regiones):
        yc = y_inicio + i * alto_fila + alto_fila / 2
        pct = max(0.0, min(100.0, _num(g.get("pct_cobertura_comunal")) or 0.0))
        ok = pct >= umbral
        nombre = _truncar(draw, g.get("region", ""), _fuente("bold" if not ok else "regular", 13), 182)
        _texto(draw, x_barra0 - 14, yc, nombre, _fuente("bold" if not ok else "regular", 13),
               ROJO if not ok else TINTA, anchor="rm")
        _rect_redondeado(draw, x_barra0, yc - 9, x_barra1, yc + 9, 5, PISTA)
        w = (pct / 100.0) * ancho_barra
        if w > 2:
            _rect_redondeado(draw, x_barra0, yc - 9, x_barra0 + w, yc + 9, 5, VERDE if ok else ROJO)
        etiqueta = f"{_pct(pct)}  ({_entero(g.get('comunas_con_establecimiento'))}/{_entero(g.get('comunas_total'))})"
        _texto(draw, x_barra1 + 14, yc, etiqueta, _fuente("bold" if not ok else "regular", 12),
               ROJO if not ok else TINTA, anchor="lm")

    # Línea de umbral sobre las barras y escala inferior
    x_umbral = x_barra0 + (umbral / 100.0) * ancho_barra
    y_fin_barras = y_inicio + len(regiones) * alto_fila - 4
    _linea_punteada_v(draw, x_umbral, y_inicio - 2, y_fin_barras, MARINO, 1.8, 5, 4)
    for tick in (0, 25, 50, 75, 100):
        xt = x_barra0 + (tick / 100.0) * ancho_barra
        _texto(draw, xt, y_fin_barras + 12, f"{tick} %", _fuente("regular", 11), TINTA_2, anchor="ma")

    titulo = f"Cobertura por región ({corte})"
    return Grafico("cobertura_regiones", titulo, f"Cobertura comunal por región al {corte} ({bajo} bajo { _fmt(umbral)} %)",
                   _exportar(img, 1180))


def graficar_evolucion(r: dict) -> Grafico | None:
    serie = [p for p in (r.get("serie") or []) if _num(p.get("valor")) is not None]
    if not serie:
        return None
    codigo = r.get("codigo", "KPI")
    meta_txt = str(r.get("meta") or "—")
    fuente_datos = f"Fuente: {str(r.get('fuente') or 'bi.v_kpi_valor').split(' (')[0]} · Farmacias Chile DAR"

    ancho, alto = 860, 420
    img, draw = _lienzo(ancho, alto)
    sub = f"{r.get('kpi_nombre', '')} · Meta {meta_txt}"
    titulo_sup = f"{codigo} en el único corte cargado" if len(serie) == 1 else f"{codigo} en los {len(serie)} cortes disponibles"
    _cabecera_y_pie(draw, ancho, alto, titulo_sup, sub, fuente_datos)

    _rect_redondeado(draw, 28, 82, ancho - 28, alto - 36, 12, SUPERFICIE, BORDE, 1)
    gx0, gy0, gx1, gy1 = 92, 114, ancho - 110, alto - 82
    gw, gh = gx1 - gx0, gy1 - gy0
    y_val = lambda v: gy0 + ((100.0 - max(0.0, min(100.0, v))) * gh) / 100.0
    x_idx = lambda i: gx0 + (gw / 2 if len(serie) == 1 else (i * gw) / (len(serie) - 1))

    # Grilla 0..100 %
    for t in (0, 25, 50, 75, 100):
        yt = y_val(t)
        _linea(draw, [(gx0, yt), (gx1, yt)], BORDE_SUAVE, 1)
        _texto(draw, gx0 - 10, yt, f"{t} %", _fuente("regular", 11), TINTA_2, anchor="rm")

    # Línea de meta si es porcentual
    m_meta = re.search(r"(\d+(?:[.,]\d+)?)", meta_txt)
    meta_num = float(m_meta.group(1).replace(",", ".")) if m_meta else None
    y_meta = None
    if meta_num is not None and 0 <= meta_num <= 100:
        y_meta = y_val(meta_num)
        _linea_punteada_h(draw, gx0, gx1, y_meta, NARANJO, 2.0, 6, 4)
        _texto(draw, gx1 + 8, y_meta, f"Meta {meta_txt}", _fuente("bold", 11), NARANJO, anchor="lm")

    # Serie y puntos
    puntos = [(x_idx(i), y_val(_num(p["valor"]) or 0.0)) for i, p in enumerate(serie)]
    if len(puntos) > 1:
        _linea(draw, puntos, MARINO, 3.0)
    paso_lbl = max(1, (len(serie) + 5) // 6)
    for i, (px, py) in enumerate(puntos):
        p = serie[i]
        draw.ellipse((_px(px - 6), _px(py - 6), _px(px + 6), _px(py + 6)), fill=MARINO, outline=SUPERFICIE, width=_px(2))
        if i % paso_lbl == 0 or i == len(serie) - 1:
            _texto(draw, px, gy1 + 14, _corto(p.get("corte")), _fuente("regular", 11), TINTA_2, anchor="ma")
        if i in (0, len(serie) - 1) or (len(serie) <= 6):
            dy = -14 if (y_meta is None or abs(py - y_meta) >= 18 or py <= y_meta) else 18
            _texto(draw, px, py + dy, _pct(p.get("valor")), _fuente("bold", 11), MARINO, anchor="mm")

    caption = f"Evolución de {codigo}: {_pct(serie[0].get('valor'))} → {_pct(serie[-1].get('valor'))} ({len(serie)} corte(s))"
    return Grafico("evolucion_kpi", f"Evolución {codigo}", caption, _exportar(img, 1140))


def graficar_cortes(r: dict) -> Grafico | None:
    cortes = r.get("cortes") or []
    if not cortes:
        return None
    fuente_datos = f"Fuente: {str(r.get('fuente') or 'bi.v_corte').split(' (')[0]} · Farmacias Chile DAR"
    maximo = max((_num(c.get("n_establecimientos")) or 0) for c in cortes) or 1.0
    ancho = 820
    alto_fila = 38
    y_inicio = 104
    alto = y_inicio + len(cortes) * alto_fila + 48
    img, draw = _lienzo(ancho, alto)
    _cabecera_y_pie(draw, ancho, alto, f"{len(cortes)} cortes disponibles",
                    "Establecimientos publicados en cada corte", fuente_datos)
    _rect_redondeado(draw, 24, y_inicio - 14, ancho - 24, alto - 34, 12, SUPERFICIE, BORDE, 1)

    x0, x1 = 230, 680
    for i, c in enumerate(cortes):
        yc = y_inicio + i * alto_fila + alto_fila / 2
        etiqueta = c.get("etiqueta_corte") or _fecha(c.get("corte"))
        _texto(draw, x0 - 14, yc, _truncar(draw, etiqueta, _fuente("regular", 13), 185), _fuente("regular", 13), TINTA, anchor="rm")
        _rect_redondeado(draw, x0, yc - 9, x1, yc + 9, 5, PISTA)
        val = _num(c.get("n_establecimientos")) or 0.0
        w = (val / maximo) * (x1 - x0)
        if w > 2:
            _rect_redondeado(draw, x0, yc - 9, x0 + w, yc + 9, 5, AZUL)
        estado_kpi = "KPI ✓" if c.get("tiene_kpi") else "sin KPI"
        _texto(draw, x1 + 12, yc, f"{_entero(val)} ({estado_kpi})", _fuente("bold", 12), TINTA, anchor="lm")

    return Grafico("listar_cortes", "Cortes disponibles", f"{len(cortes)} cortes disponibles en bi.v_corte", _exportar(img, 1080))


_RENDERERS = {
    "consultar_kpi": graficar_kpi,
    "cobertura_regiones": graficar_regiones,
    "evolucion_kpi": graficar_evolucion,
    "listar_cortes": graficar_cortes,
}


def generar_graficos(datos: list[dict], maximo: int = 4) -> list[Grafico]:
    """Genera los gráficos PNG correspondientes a los resultados de herramientas de un Turno."""
    salida: list[Grafico] = []
    vistos: set[tuple[str, str]] = set()
    for d in datos or []:
        if len(salida) >= maximo:
            break
        herr = d.get("herramienta", "")
        res = d.get("resultado") or {}
        if res.get("sin_datos") or herr not in _RENDERERS:
            continue
        clave = (herr, json.dumps(d.get("parametros") or {}, sort_keys=True, ensure_ascii=False))
        if clave in vistos:
            continue
        vistos.add(clave)
        try:
            g = _RENDERERS[herr](res)
        except Exception:  # noqa: BLE001 - un gráfico opcional nunca debe botar la respuesta textual
            g = None
        if g is not None:
            salida.append(g)
    return salida
