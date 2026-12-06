"""Definición declarativa de la app Qlik "Farmacias Chile DAR": medidas maestras, hojas, objetos y estilo visual.

La usa construir_app_qlik.py. Las propiedades siguen el formato de los objetos nativos de Qlik Sense Desktop
(November 2026: kpi, barchart, linechart, combochart, scatterplot, pivot-table, table, filterpane, action-button,
sn-text). El constructor las combina con las propiedades por defecto de cada objeto (qlik/propiedades_base.json).

Convenciones de datos (no cambian con el diseño):
- ULTIMO_CORTE: el corte más reciente de la selección actual (si no hay selección, el último cargado).
- Los KPI se leen de [KPI valor] (= mart.indicador_valor). Qlik no los recalcula.
- Verde/rojo de los KPI = columna cumple_meta de PostgreSQL (no una comparación hecha en Qlik).
- Las medidas que Qlik sí calcula (coberturas por región, conteos) documentan su equivalente SQL.

Sistema visual (ver REDISENO_VISUAL.md):
- Cuadrícula de 60 columnas × 30 filas por pantalla (una fila ≈ 31 px en 1920×1080).
- Todas las hojas comparten encabezado: tarjeta con el nombre de la solución y la frescura de los datos,
  pestañas de navegación DAR, "Limpiar filtros" y el filtro de corte.
- Colores con significado fijo en toda la app: verde = cumple / sobre el umbral; rojo = no cumple / bajo el
  umbral; naranjo = comunas con farmacias y sin turno vigente; gris = sin establecimientos publicados.
  El azul marino es el color de marca (navegación, encabezados, series neutras).
"""
from __future__ import annotations

# ------------------------------------------------------------------------------------------------ cuadrícula
FILAS_PANTALLA = 30   # filas de la cuadrícula por pantalla (modo "customrows")
COLUMNAS = 60         # columnas de la cuadrícula (Qlik usa el doble de la base de filas)

# ------------------------------------------------------------------------------------------------ paleta
TINTA, TINTA_2, TINTA_3 = "#1F2933", "#52606D", "#7B8794"      # texto principal, secundario, notas
BORDE = "#CBD2D9"
PRIMARIO, PRIMARIO_2, PRIMARIO_SUAVE = "#1F3A5F", "#3E6A9E", "#E6EDF5"  # marca: azul marino y azul
VERDE, ROJO, NARANJO, GRIS = "#2E7D32", "#C62828", "#EF6C00", "#9AA5B1"  # semánticos
VERDE_SUAVE, ROJO_SUAVE = "#DCEFDD", "#F9DADA"                  # fondos de celda (tabla dinámica)


def rgb(hexa: str) -> str:
    """'#1F3A5F' -> 'RGB(31,58,95)' (las expresiones de color de Qlik usan la función RGB)."""
    return f"RGB({int(hexa[1:3], 16)},{int(hexa[3:5], 16)},{int(hexa[5:7], 16)})"


# Barra de título de las hojas (propiedades de la app): azul marino con texto blanco.
ESTILO_APP = {"sheetTitleBgColor": PRIMARIO, "sheetTitleGradientColor": PRIMARIO_2, "sheetTitleColor": "#FFFFFF"}

ULTIMO_CORTE = '%fecha_id={"$(=Max(%fecha_id))"}'
SET_ULTIMO = "{<" + ULTIMO_CORTE + ">}"
FUENTE = "Fuente: PostgreSQL, esquema bi (ETL de la E2: MINSAL Farmanet + DPA)."


def pct(decimales: int = 1) -> dict:
    """Formato de porcentaje con espacio (norma chilena): el valor 0,7304 se muestra como 73,0 %."""
    return {"qType": "F", "qnDec": decimales, "qUseThou": 0, "qFmt": "0," + "0" * decimales + " %",
            "qDec": ",", "qThou": "."}


def entero() -> dict:
    return {"qType": "F", "qnDec": 0, "qUseThou": 1, "qFmt": "#.##0", "qDec": ",", "qThou": "."}


def kpi(campo: str, codigo: str) -> str:
    """Valor de un campo de KPI_Valor para un KPI en el corte mostrado. Ignora filtros territoriales (KPI nacional)."""
    return "Only({1<" + ULTIMO_CORTE + ", %codigo={'" + codigo + "'}>} [" + campo + "])"


# ------------------------------------------------------------------------------------------------ piezas
def color(hexa: str) -> dict:
    return {"index": -1, "color": hexa}


def estilo_general(titulo_px: int = 15, subtitulo_px: int = 12, nota_px: int = 11, color_titulo: str = TINTA) -> dict:
    """Estilo por objeto (componente 'general' de Qlik): títulos, subtítulos y notas iguales en toda la app."""
    return {"key": "general",
            "title": {"main": {"fontSize": f"{titulo_px}px", "color": color(color_titulo), "fontStyle": ["bold"]},
                      "subTitle": {"fontSize": f"{subtitulo_px}px", "color": color(TINTA_2), "fontStyle": []},
                      "footer": {"fontSize": f"{nota_px}px", "color": color(TINTA_3), "fontStyle": ["italic"]}}}


# Campos duales (texto + número para ordenar) que en las tablas deben leerse como texto: alineados a la izquierda.
CAMPOS_TEXTO = {"Corte", "Región", "Situación de la comuna", "Tramo de establecimientos", "Día de la semana",
                "Campo de la ficha", "ETL: inicio (hora Chile)"}


def dim(campo: str, etiqueta: str | None = None, orden: int = 1, ancho: dict | None = None) -> dict:
    """Dimensión de campo. orden: 1 ascendente / -1 descendente (numérico para los campos duales)."""
    d = {"qDef": {"qFieldDefs": [campo], "qFieldLabels": [etiqueta or campo],
                  "qSortCriterias": [{"qSortByNumeric": orden, "qSortByAscii": orden, "qSortByLoadOrder": 1}]},
         "qNullSuppression": False}
    if campo in CAMPOS_TEXTO:
        d["qDef"]["textAlign"] = {"auto": False, "align": "left"}
    if ancho:
        d["qDef"]["columnWidth"] = ancho
    return d


def dim_region(pivote: bool = False) -> dict:
    """Región sin el miembro 0 ("Sin correspondencia"), que no tiene comunas vigentes. Mantiene el orden norte-sur.

    En la tabla pivotante Qlik lista TODOS los valores de la dimensión aunque estén excluidos por un filtro (quedan
    filas con «-»); con Aggr() la dimensión solo trae las regiones posibles, sin ocultar las que valen 0 %.
    """
    expr = "=Aggr(Only({<[Código región] -= {'00'}>} Región), Región)" if pivote else "=If([Código región] <> '00', Región)"
    d = dim(expr, "Región")
    d["qNullSuppression"] = True
    return d


def dim_ordenada(campo: str, expr_orden: str, sentido: int = -1) -> dict:
    """Dimensión ordenada por una expresión. Se usa cuando una medida usa Above(): con funciones entre filas
    Qlik desactiva el orden por valor de medida, pero sí permite ordenar la dimensión por expresión."""
    d = dim(campo)
    d["qDef"]["qSortCriterias"] = [{"qSortByExpression": sentido, "qExpression": {"qv": expr_orden}}]
    return d


def med(expr: str, etiqueta: str, fmt: dict | None = None, color_expr: str | None = None, serie: dict | None = None,
        orden: int = 0, biblioteca: str | None = None, fondo: str | None = None) -> dict:
    m: dict = {"qDef": {"qDef": expr, "qLabel": etiqueta}, "qSortBy": {"qSortByNumeric": orden}}
    if biblioteca:
        m = {"qLibraryId": biblioteca, "qDef": {"qLabel": etiqueta}, "qSortBy": {"qSortByNumeric": orden}}
    if fmt:
        m["qDef"].update({"qNumFormat": fmt, "isCustomFormatted": True, "numFormatFromTemplate": False})
    atributos = []
    if color_expr:
        atributos.append({"qExpression": color_expr, "id": "colorByExpression"})
    if fondo:
        atributos.append({"qExpression": fondo, "id": "cellBackgroundColor"})
    if atributos:
        m["qAttributeExpressions"] = atributos
    if serie:
        m["qDef"]["series"] = serie
    return m


def cubo(dims: list, meds: list, orden: list | None = None, filas: int = 500, suprimir_cero: bool = False,
         modo: str = "S", izquierda: int | None = None) -> dict:
    ancho = len(dims) + len(meds)
    c = {"qDimensions": dims, "qMeasures": meds, "qMode": modo,
         "qInterColumnSortOrder": orden if orden is not None else list(range(ancho)),
         "qSuppressZero": suprimir_cero, "qSuppressMissing": True,
         "qInitialDataFetch": [{"qWidth": ancho, "qHeight": max(1, min(filas, 10000 // max(ancho, 1)))}]}
    if modo == "P":
        c.update({"qNoOfLeftDims": izquierda or 1, "qAlwaysFullyExpanded": True})
    return c


def texto(expr_o_texto: str) -> str | dict:
    """Título, subtítulo o nota: si empieza con '=' es una expresión que el motor evalúa."""
    return {"qStringExpression": {"qExpr": expr_o_texto}} if expr_o_texto.startswith("=") else expr_o_texto


def objeto(qid: str, tipo: str, titulo: str, subtitulo: str = "", nota: str = "", estilo: dict | None = None,
           **props) -> dict:
    o = {"qInfo": {"qId": qid, "qType": tipo}, "visualization": tipo, "showTitles": True,
         "title": texto(titulo), "subtitle": texto(subtitulo), "footnote": texto(nota),
         "components": [estilo or estilo_general()]}
    extra = props.pop("componentes_extra", [])
    o["components"] += extra
    o.update(props)
    return o


# Ejes de los gráficos: solo etiquetas (los títulos de eje repiten lo que dice el subtítulo).
EJE_DIMENSION = {"show": "labels", "label": "auto", "dock": "near", "axisDisplayMode": "auto", "maxVisibleItems": 30}


def eje_medida(minimo: float | None = None, maximo: float | None = None) -> dict:
    eje = {"show": "labels", "dock": "near", "spacing": 1, "autoMinMax": True}
    if minimo is not None and maximo is not None:
        eje.update({"autoMinMax": False, "minMax": "minMax", "min": minimo, "max": maximo})
    return eje


# ------------------------------------------------------------------------------------------------ medidas maestras
MEDIDAS_MAESTRAS = [
    ("e3-m-comunas", "Comunas", "Sum([Comuna (conteo)])", entero(),
     "Comunas vigentes (una por corte). SQL: count(*) FROM bi.v_comuna_corte."),
    ("e3-m-comunas-oferta", "Comunas con establecimientos", "Sum([Comuna con oferta])", entero(),
     "Comunas con al menos un establecimiento. SQL: count(*) FILTER (WHERE n_establecimientos > 0) FROM mart.establecimientos_comuna."),
    ("e3-m-cobertura", "Cobertura comunal (%)", "Sum([Comuna con oferta]) / Sum([Comuna (conteo)])", pct(1),
     "Comunas con establecimientos / comunas vigentes. Nacional = IND01; por región = mart.establecimientos_region.pct_cobertura_comunal; el mínimo regional = IND03."),
    ("e3-m-sin-turno", "Comunas con oferta sin turno vigente", "Sum([Comuna con oferta sin turno])", entero(),
     "Comunas con establecimientos y sin turno vigente. SQL: n_establecimientos > 0 AND n_turno_vigente = 0 (bi.v_comuna_corte.con_oferta_sin_turno)."),
    ("e3-m-cobertura-turnos", "Cobertura de turnos (%)", "Sum([Comuna con turno vigente]) / Sum([Comuna con oferta])", pct(1),
     "Comunas con turno vigente / comunas con establecimientos. Nacional = IND04."),
    ("e3-m-establecimientos", "Establecimientos", "Sum([Establecimiento (conteo)])", entero(),
     "Establecimientos observados (hechos del DW). SQL: count(*) FROM dw.fact_establecimiento_diario. Nacional = denominador de IND05."),
    ("e3-m-turnos-vigentes", "Turnos vigentes", "Sum([Turno vigente (0/1)])", entero(),
     "Establecimientos con turno publicado para la fecha del corte. SQL: count(*) FILTER (WHERE turno_vigente)."),
]


def propiedades_medida_maestra(qid: str, titulo: str, expr: str, fmt: dict, descripcion: str) -> dict:
    return {"qInfo": {"qId": qid, "qType": "measure"},
            "qMeasure": {"qLabel": titulo, "qDef": expr, "qGrouping": "N", "qExpressions": [], "qActiveExpression": 0,
                         "qNumFormat": fmt, "isCustomFormatted": True, "numFormatFromTemplate": False},
            "qMetaDef": {"title": titulo, "description": descripcion, "tags": ["E3", "farmacias"]}}


# ------------------------------------------------------------------------------------------------ hojas
HOJAS = [  # (id, etiqueta en la navegación, título de la hoja, descripción, alto en % de pantalla)
    ("e3-hoja-dashboard", "Dashboard", "Dashboard · ¿Cómo está la oferta farmacéutica en el último corte?",
     "Estado del último corte: los 5 KPI con meta, brecha y variación; cobertura por región y evolución.", 100),
    ("e3-hoja-analysis", "Analysis", "Analysis · ¿Dónde están las brechas y se repiten entre cortes?",
     "Exploración: dónde están las brechas de cobertura y de turnos, si se repiten entre cortes y cuánto se concentra la oferta.", 200),
    ("e3-hoja-reporting", "Reporting", "Reporting · Registros que respaldan los indicadores",
     "Respaldo y descarga: cálculo de los KPI, establecimientos, comunas, calidad de los datos y trazabilidad de la carga.", 200),
    ("e3-hoja-fichas", "Fichas de KPI", "Fichas de KPI · Definición de cada indicador",
     "Las 16 características de cada indicador (fórmula, fuente, meta, responsable, decisión, limitaciones).", 100),
]
# Filtros de la barra de Analysis y Reporting. El corte está en el encabezado de todas las hojas.
CAMPOS_FILTRO = [("Región", "Región"), ("Provincia", "Provincia"), ("Comuna", "Comuna"),
                 ("Situación de la comuna", "Situación de la comuna"), ("Tramo de establecimientos", "Tramo de establecimientos"),
                 ("Tipo de establecimiento", "Tipo de establecimiento"), ("Estado del turno", "Estado del turno"),
                 ("Día de la semana", "Día de la semana"), ("Tipo de día", "Tipo de día")]


def listbox(qid: str, campo: str, etiqueta: str) -> dict:
    return {"qInfo": {"qId": qid, "qType": "listbox"}, "visualization": "listbox", "title": etiqueta, "showTitles": True,
            "qListObjectDef": {"qDef": {"qFieldDefs": [campo], "qFieldLabels": [etiqueta],
                                        "qSortCriterias": [{"qSortByState": 1, "qSortByNumeric": 1, "qSortByAscii": 1,
                                                            "qSortByLoadOrder": 1}],
                                        # los campos duales (Región, Corte...) se alinearían a la derecha como números
                                        "textAlign": {"auto": False, "align": "left"}},
                               "qShowAlternatives": True, "qInitialDataFetch": [{"qWidth": 1, "qHeight": 400}]}}


def panel_filtros(qid: str, campos: list[tuple[str, str]]) -> dict:
    """Panel de filtros: el objeto 'filterpane' y sus listas como hijos (se crean con CreateChild)."""
    return {"props": objeto(qid, "filterpane", "", showTitles=False, qChildListDef={"qData": {"info": "/qInfo"}}),
            "hijos": [listbox(f"{qid}-{i}", c, e) for i, (c, e) in enumerate(campos)]}


def boton(qid: str, etiqueta: str, destino: str | None = None, limpiar: bool = False, activo: bool = False) -> dict:
    """Pestaña de navegación o botón 'Limpiar filtros'.

    En el botón nativo, el radio y el ancho del borde son FRACCIONES de la altura (radio 0,25 ≈ 10 px; ancho 0,04 ≈ 1,5 px):
    un ancho de 1 llena el botón con el color del borde y tapa la etiqueta.
    """
    fondo = PRIMARIO if activo else "#FFFFFF"
    letra = "#FFFFFF" if activo else (TINTA_2 if limpiar else PRIMARIO)
    borde = PRIMARIO if activo else BORDE
    return objeto(
        qid, "action-button", "", showTitles=False, useEnabledCondition=False, enabledCondition=1,
        actions=[{"actionType": "clearAll", "softLock": False, "cId": f"{qid}-accion"}] if limpiar else [],
        runtimeExpressionEvaluation=False,
        navigation={"action": "goToSheet", "sheet": destino} if destino else {"action": "none"},
        disableNavMenu=True, showDetails=False,
        style={"label": etiqueta, "showLabel": True,
               "font": {"fontFamily": "Source Sans Pro", "useColorExpression": False, "color": color(letra),
                        "colorExpression": "", "size": 0.32, "sizeFixed": 15, "sizeBehavior": "fixed",
                        "style": {"bold": True, "italic": False, "underline": False}, "align": "center"},
               "background": {"useColorExpression": False, "color": color(fondo), "colorExpression": "", "mode": "none",
                              "useImage": False, "url": {"qStaticContentUrlDef": {"qUrl": ""}}, "size": "auto",
                              "position": "centerCenter"},
               "border": {"useColorExpression": False, "color": color(borde), "colorExpression": "", "useBorder": True,
                          "radius": 0.25, "width": 0.04},
               "icon": {"useIcon": False, "iconType": "", "position": "left"}})


def encabezado(hoja_actual: str) -> list[tuple]:
    """Filas 0-2 de cada hoja: solución + frescura de los datos, pestañas DAR, limpiar filtros y corte.
    (objeto, columna, fila, ancho, alto)"""
    corte = "Only({1<" + ULTIMO_CORTE + ">} Corte)"
    frescura = ("=If(IsNull(" + corte + "), 'Sin datos cargados: recargue la app', "
                "'Corte mostrado: ' & " + corte + " & '  ·  foto de turnos ' & "
                "Time(Only({1<" + ULTIMO_CORTE + ">} [Foto de turnos (hora Chile)]), 'hh:mm') & ' h  ·  recarga de Qlik ' & "
                "Timestamp(Only({1} [Datos recargados en Qlik (hora Chile)]), 'DD-MM-YYYY hh:mm') & '  ·  ' & "
                "Only({1} [Cortes disponibles]) & If(Only({1} [Cortes disponibles]) = 1, ' corte cargado', ' cortes cargados'))")
    info = objeto(f"{hoja_actual}-encabezado", "sn-text", "Farmacias de Chile · cobertura comunal y turnos", frescura,
                  estilo=estilo_general(titulo_px=17, subtitulo_px=12, color_titulo=PRIMARIO), text="")
    celdas = [(info, 0, 0, 26, 3)]
    for i, (hid, etiqueta, *_resto) in enumerate(HOJAS):
        activo = hid == hoja_actual
        celdas.append((boton(f"{hoja_actual}-nav-{i}", etiqueta, None if activo else hid, activo=activo), 26 + 6 * i, 0, 6, 3))
    celdas.append((boton(f"{hoja_actual}-limpiar", "Limpiar filtros", limpiar=True), 50, 0, 5, 3))
    celdas.append((panel_filtros(f"{hoja_actual}-corte", [("Corte", "Corte")]), 55, 0, 5, 3))
    return celdas


def barra_filtros(hoja: str) -> tuple:
    """Barra horizontal de filtros (filas 3-5): las listas se muestran plegadas y se despliegan al hacer clic."""
    return (panel_filtros(f"{hoja}-filtros", CAMPOS_FILTRO), 0, 3, 60, 3)


# ------------------------------------------------------------------------------------------------ Dashboard
def tarjeta_kpi(qid: str, codigo: str, titulo: str, subtitulo: str) -> dict:
    """Tarjeta KPI: valor oficial (mart.indicador_valor) con formato de porcentaje explícito.

    El objeto KPI muestra el texto que entrega el motor solo si la medida tiene un formato numérico propio;
    sin formato, reformatea el número. Por eso el valor es numérico (valor/100, formato 0,00 %) y el color
    se decide con un límite de segmento que es una EXPRESIÓN sobre cumple_meta de PostgreSQL:
    límite = -1 si cumple (el valor, entre 0 y 1, queda sobre el límite -> verde) y 2 si no cumple (queda
    bajo el límite -> rojo). Así Qlik no vuelve a comparar valor y meta: usa la regla calculada en SQL.
    """
    valor, cumple = kpi("KPI valor", codigo), kpi("KPI cumple", codigo)
    estado = kpi("KPI estado", codigo)
    variacion = (f"If(IsNull({kpi('KPI variación pp', codigo)}), 'primer corte disponible', "
                 f"'Δ ' & Num({kpi('KPI variación pp', codigo)}, '+#.##0,00;-#.##0,00') & ' pp vs ' & "
                 f"{kpi('KPI corte anterior', codigo)})")
    brecha = f"'Brecha ' & Num({kpi('KPI brecha pp', codigo)}, '+#.##0,00;-#.##0,00') & ' pp'"
    peor = f"'Peor región: ' & {kpi('KPI región mínima', codigo)} & '  ·  ' & " if codigo == "IND03" else ""
    nota = f"=If(IsNull({valor}), 'Sin datos cargados: recargue la app', " + peor + brecha + " & '  ·  ' & " + variacion + ")"
    colores = {"useConditionalColoring": True, "singleColor": 3, "paletteSingleColor": {"index": 6},
               "segments": {"limits": [{"value": {"qValueExpression": {"qExpr": f"If({cumple} = 1, -1, 2)"}},
                                        "gradient": False}],
                            "paletteColors": [color(ROJO), color(VERDE)]}}
    medida_principal = med(f"{valor} / 100", "Valor del corte", pct(2))
    medida_principal["qDef"]["conditionalColoring"] = colores
    # Chr(8195) = espacio largo: separa el estado del valor (el objeto KPI los pone uno junto al otro).
    medida_secundaria = med("Chr(8195) & " + estado, "Meta")
    medida_secundaria["qDef"]["qLabelExpression"] = "=Chr(8195) & 'Meta ' & " + kpi("KPI meta", codigo)
    medida_secundaria["qDef"]["conditionalColoring"] = {"useConditionalColoring": False, "singleColor": 3,
                                                        "paletteSingleColor": color(TINTA_2)}
    return objeto(qid, "kpi", titulo, subtitulo, nota, estilo=estilo_general(titulo_px=14, subtitulo_px=12),
                  qHyperCubeDef=cubo([], [medida_principal, medida_secundaria], filas=1),
                  showMeasureTitle=False, showSecondMeasureTitle=True, textAlign="center", fontSize="M",
                  layoutBehavior="relative", useLink=False, sheetLink="", openUrlInNewTab=True)


def hoja_dashboard() -> list[tuple]:
    h = "e3-hoja-dashboard"
    celdas = encabezado(h)
    tarjetas = [
        tarjeta_kpi(f"{h}-ind01", "IND01", "IND01 · Cobertura comunal", "% de comunas con ≥ 1 establecimiento publicado"),
        tarjeta_kpi(f"{h}-ind02", "IND02", "IND02 · Concentración de la oferta", "% de establecimientos en el 10 % de comunas"),
        tarjeta_kpi(f"{h}-ind03", "IND03", "IND03 · Cobertura mínima regional", "Cobertura comunal de la región más baja"),
        tarjeta_kpi(f"{h}-ind04", "IND04", "IND04 · Cobertura de turnos", "% de comunas con farmacias y turno vigente"),
        tarjeta_kpi(f"{h}-ind05", "IND05", "IND05 · Correspondencia territorial", "% de establecimientos con comuna DPA válida"),
    ]
    celdas += [(t, 12 * i, 3, 12, 7) for i, t in enumerate(tarjetas)]

    cobertura_ult = "Sum(" + SET_ULTIMO + " [Comuna con oferta]) / Sum(" + SET_ULTIMO + " [Comuna (conteo)])"
    umbral = "Max({1} [Umbral IND03 (%)]) / 100"
    barras = objeto(
        f"{h}-cobertura-region", "barchart", "¿Qué regiones quedan bajo el umbral de cobertura?",
        "% de comunas con ≥ 1 establecimiento publicado en el corte mostrado  ·  rojo: bajo el 50 % (umbral de IND03)  ·  verde: sobre el umbral",
        "Equivale a mart.establecimientos_region.pct_cobertura_comunal. " + FUENTE,
        qHyperCubeDef=cubo([dim_region()],
                           [med(cobertura_ult, "Cobertura comunal", pct(1), orden=1,
                                color_expr=f"If({cobertura_ult} >= {umbral}, {rgb(VERDE)}, {rgb(ROJO)})")],
                           orden=[1, 0], filas=50),
        orientation="horizontal", barGrouping={"grouping": "grouped"},
        color={"auto": False, "mode": "byExpression", "expressionIsColor": True, "useBaseColors": "off"},
        dataPoint={"showLabels": True}, dimensionAxis=EJE_DIMENSION, measureAxis=eje_medida(0, 1),
        gridLine={"auto": True, "spacing": 2},
        refLine={"refLines": [{"show": True, "label": "Umbral IND03", "paletteColor": color(TINTA_2),
                               "refLineExpr": {"value": 0.5, "label": "50 %"},
                               "style": {"lineThickness": 2, "lineType": "6,4"}}], "dimRefLines": []},
        legend={"show": False})

    lineas = objeto(
        f"{h}-evolucion", "linechart", "¿Cómo evolucionan los KPI entre cortes?",
        "Valor oficial de cada indicador por corte (0–100 %). El color identifica al indicador, no su cumplimiento.",
        "Cortes no consecutivos y de días distintos: se comparan fotos, no es una serie diaria. " + FUENTE,
        qHyperCubeDef=cubo([dim("Corte"), dim("Código KPI", "Indicador")],
                           [med("Only({1} [KPI valor]) / 100", "Valor del KPI", pct(1))],
                           filas=200),
        color={"auto": True},
        dimensionAxis=EJE_DIMENSION, measureAxis=eje_medida(0, 1), gridLine={"auto": True, "spacing": 2},
        dataPoint={"show": True, "showLabels": False}, legend={"show": True, "dock": "right", "showTitle": False},
        lineType="line")
    celdas += [(barras, 0, 10, 33, 20), (lineas, 33, 10, 27, 20)]
    return celdas


# ------------------------------------------------------------------------------------------------ Analysis
def hoja_analysis() -> list[tuple]:
    h = "e3-hoja-analysis"
    celdas = encabezado(h) + [barra_filtros(h)]

    situacion = objeto(
        f"{h}-situacion-region", "barchart", "¿Cuántas comunas tienen farmacias pero ningún turno vigente?",
        "Comunas por región, corte más reciente de la selección  ·  verde: con turno vigente  ·  "
        "naranjo: con farmacias y sin turno  ·  gris: sin establecimientos publicados",
        "IND04 nacional = verde / (verde + naranjo). " + FUENTE,
        qHyperCubeDef=cubo([dim_region(), dim("Situación de la comuna")],
                           [med("Sum(" + SET_ULTIMO + " [Comuna (conteo)])", "Comunas", entero(),
                                color_expr=f"Pick(Only([Situación de la comuna]), {rgb(VERDE)}, {rgb(NARANJO)}, {rgb(GRIS)})")],
                           filas=100, modo="K") | {"qAlwaysFullyExpanded": True},
        orientation="horizontal", barGrouping={"grouping": "stacked"},
        color={"auto": False, "mode": "byExpression", "expressionIsColor": True, "useBaseColors": "off"},
        dataPoint={"showLabels": True, "showSegmentLabels": True, "showTotalLabels": True},
        dimensionAxis=EJE_DIMENSION, measureAxis=eje_medida(), legend={"show": False}, scrollbar="none")

    calor = objeto(
        f"{h}-cobertura-region-corte", "pivot-table", "¿La cobertura comunal de cada región se repite entre cortes?",
        "% de comunas con ≥ 1 establecimiento  ·  verde: ≥ 50 % (umbral de IND03)  ·  rojo: bajo el umbral",
        "Equivale a mart.establecimientos_region.pct_cobertura_comunal por corte. " + FUENTE,
        qHyperCubeDef=cubo([dim_region(pivote=True), dim("Corte")],
                           [med("Sum([Comuna con oferta]) / Sum([Comuna (conteo)])", "Cobertura comunal", pct(1),
                                fondo=("If(Sum([Comuna con oferta]) / Sum([Comuna (conteo)]) >= Max({1} [Umbral IND03 (%)]) / 100, "
                                       f"{rgb(VERDE_SUAVE)}, {rgb(ROJO_SUAVE)})"))],
                           modo="P", izquierda=1, filas=60))

    ult_est = "Sum(" + SET_ULTIMO + " [Establecimientos (comuna)])"
    pareto = objeto(
        f"{h}-concentracion", "combochart", "¿Cuánto se concentra la oferta en pocas comunas?",
        "='IND02 nacional del corte mostrado: el 10 % de las comunas concentra el ' & "
        "Num(" + kpi("KPI valor", "IND02") + ", '#.##0,00') & ' % de los establecimientos  ·  las barras respetan los filtros'",
        "Barras: establecimientos por comuna, de mayor a menor  ·  línea: % acumulado. Respeta los filtros. " + FUENTE,
        qHyperCubeDef=cubo([dim_ordenada("Comuna", ult_est)],
                           [med(ult_est, "Establecimientos", entero(), serie={"type": "bar", "axis": 0}),
                            med(f"RangeSum(Above({ult_est}, 0, RowNo())) / Sum({SET_ULTIMO} TOTAL [Establecimientos (comuna)])",
                                "% acumulado", pct(1), serie={"type": "line", "axis": 1})],
                           orden=[0, 1, 2], filas=400, suprimir_cero=True),
        color={"auto": False, "mode": "primary", "paletteColor": color(PRIMARIO_2), "useBaseColors": "off"},
        dimensionAxis=EJE_DIMENSION, legend={"show": True, "dock": "top", "showTitle": False},
        dataPoint={"show": False})

    dispersion = objeto(
        f"{h}-establecimientos-vs-turnos", "scatterplot", "¿Qué comunas con muchas farmacias no tienen turno vigente?",
        "Cada punto es una comuna (corte más reciente de la selección)  ·  naranjo: sin turno vigente  ·  azul: con turno",
        FUENTE,
        qHyperCubeDef=cubo([dim("Comuna")],
                           [med(ult_est, "Establecimientos", entero(),
                                color_expr=f"If(Sum({SET_ULTIMO} [Turnos vigentes (comuna)]) = 0, {rgb(NARANJO)}, {rgb(PRIMARIO_2)})"),
                            med("Sum(" + SET_ULTIMO + " [Turnos vigentes (comuna)])", "Turnos vigentes", entero())],
                           filas=400, suprimir_cero=True),
        color={"auto": False, "mode": "byExpression", "expressionIsColor": True, "useBaseColors": "off"},
        xAxis={"show": "all", "dock": "near", "spacing": 1, "autoMinMax": False, "minMax": "min", "min": 0},
        yAxis={"show": "all", "dock": "near", "spacing": 1, "autoMinMax": False, "minMax": "min", "min": 0},
        legend={"show": False})

    tramos = objeto(
        f"{h}-tramos", "barchart", "¿Cuántas comunas tienen pocos establecimientos?",
        "Cada barra son las 345 comunas DPA de un corte, separadas por cantidad de establecimientos publicados",
        FUENTE,
        qHyperCubeDef=cubo([dim("Corte"), dim("Tramo de establecimientos")],
                           [med("e3", "Comunas", biblioteca="e3-m-comunas")], filas=100, modo="K") | {"qAlwaysFullyExpanded": True},
        orientation="horizontal", barGrouping={"grouping": "stacked"},
        dataPoint={"showLabels": True, "showSegmentLabels": True, "showTotalLabels": False}, scrollbar="none",
        dimensionAxis=EJE_DIMENSION, measureAxis=eje_medida(), legend={"show": True, "dock": "top", "showTitle": True})

    cero = "Sum({<[Comuna con oferta]={0}>} [Comuna (conteo)])"
    sin_oferta = objeto(
        f"{h}-comunas-sin-oferta-tabla", "sn-table", "¿Qué comunas no tienen establecimientos publicados y se repite?",
        "Comunas con 0 establecimientos en al menos un corte de la selección, ordenadas por recurrencia",
        "Sin establecimiento publicado no prueba ausencia real de oferta (ver limitaciones de IND01). " + FUENTE,
        qHyperCubeDef=cubo([dim("Región"), dim("Comuna")],
                           [med(cero, "Cortes sin establecimientos", entero(), orden=-1),
                            med(f"If({cero} > 0, Sum([Comuna (conteo)]), 0)", "Cortes analizados", entero()),
                            med(f"If({cero} > 0, {ult_est}, 0)", "Establecimientos (último corte)", entero())],
                           orden=[2, 0, 1, 3, 4], filas=400, suprimir_cero=True) | {"qColumnOrder": [0, 1, 2, 3, 4]},
        totals={"show": False, "position": "noTotals"})

    celdas += [(situacion, 0, 6, 33, 20), (calor, 33, 6, 27, 20),
               (pareto, 0, 26, 36, 17), (tramos, 36, 26, 24, 17),
               (dispersion, 0, 43, 30, 17), (sin_oferta, 30, 43, 30, 17)]
    return celdas


# ------------------------------------------------------------------------------------------------ Reporting
def tabla(qid: str, titulo: str, subtitulo: str, nota: str, dims: list, meds: list | None = None,
          orden: list | None = None, lineas: int = 1, filas: int = 200) -> dict:
    c = cubo(dims, meds or [], orden=orden, filas=filas)
    c["qColumnOrder"] = list(range(len(dims) + len(meds or [])))  # sin esto la tabla nativa no muestra columnas
    props = {"qHyperCubeDef": c, "totals": {"show": True, "position": "noTotals"}}
    if lineas > 1:
        props["componentes_extra"] = [{"key": "theme", "content": {"rowHeight": lineas}}]
    return objeto(qid, "sn-table", titulo, subtitulo, nota, **props)


def hoja_reporting() -> list[tuple]:
    h = "e3-hoja-reporting"
    celdas = encabezado(h) + [barra_filtros(h)]
    exportar = "Exportar: clic derecho (o menú …) → Descargar → Datos (Excel); se exporta lo filtrado. "

    kpis = tabla(f"{h}-calculo-kpi-tabla", "Cálculo de los KPI nacionales",
                 "Valores oficiales de mart.indicador_valor: numerador / denominador × 100  ·  no responden a filtros territoriales",
                 exportar + "Fuente: bi.v_kpi_valor.",
                 [dim("Corte", orden=-1), dim("Indicador", ancho={"type": "pixels", "pixels": 410}),
                  dim("KPI numerador", "Numerador"),
                  dim("KPI denominador", "Denominador"), dim("KPI valor", "Valor (%)"), dim("KPI meta", "Meta"),
                  dim("KPI estado", "Estado"), dim("KPI brecha pp", "Brecha (pp)"),
                  dim("KPI variación pp", "Variación vs corte anterior (pp)"), dim("KPI corte anterior", "Corte anterior"),
                  dim("KPI región mínima", "Región mínima (IND03)"),
                  dim("KPI calculado en (hora Chile)", "Calculado en (hora Chile)")], filas=100)

    establecimientos = tabla(
        f"{h}-establecimientos-tabla", "Establecimientos por corte",
        "Un registro por establecimiento y corte: comuna DPA, estado del turno y calidad de los datos",
        exportar + "Fuente: bi.v_establecimiento_corte (dw.fact_establecimiento_diario + staging del mismo día).",
        # sin la fila "vacía" de las comunas que no tienen establecimientos (esas se ven en «Detalle por comuna»)
        [dim("Corte", orden=-1), dim("Región"), dim("Comuna"), dim("ID local (MINSAL)") | {"qNullSuppression": True},
         dim("Establecimiento"),
         dim("Tipo de establecimiento"), dim("Dirección"), dim("Teléfono"), dim("Localidad"),
         dim("Comuna según MINSAL"), dim("En listado general"), dim("En listado de turnos"), dim("Estado del turno"),
         dim("Fecha del turno en la fuente"), dim("Correspondencia territorial"), dim("Estado de la coordenada"),
         dim("Latitud"), dim("Longitud"), dim("Cargado en el DW (hora Chile)")], filas=50)

    comunas = tabla(
        f"{h}-comunas-tabla", "Detalle por comuna y corte", "Conteos de mart.establecimientos_comuna",
        exportar + "Fuente: bi.v_comuna_corte.",
        [dim("Corte", orden=-1), dim("Región"), dim("Comuna"), dim("Código comuna (CUT)", "CUT"),
         dim("Establecimientos (comuna)", "Establecimientos"), dim("Turnos publicados (comuna)", "Turnos publicados"),
         dim("Turnos vigentes (comuna)", "Turnos vigentes"), dim("Turnos con fecha antigua (comuna)", "Turnos con fecha antigua"),
         dim("Ranking nacional"), dim("Situación de la comuna", "Situación")], filas=100)

    calidad = tabla(
        f"{h}-calidad-tabla", "Calidad de los datos del corte",
        "Establecimientos según estado del turno, del cruce territorial y de la coordenada",
        exportar + "Los turnos con fecha antigua no cuentan como vigentes (IND04). Fuente: bi.v_establecimiento_corte.",
        [dim("Corte", orden=-1), dim("Estado del turno"), dim("Correspondencia territorial", "Cruce territorial"),
         dim("Estado de la coordenada", "Coordenada")],
        [med("e3", "Establecimientos", biblioteca="e3-m-establecimientos")], filas=100)

    actualizacion = tabla(
        f"{h}-actualizacion-tabla", "¿De cuándo son los datos?", "Frescura de la base y de la app",
        "La recarga de Qlik es manual: 'Datos recargados en Qlik' es la hora de la última recarga. Fuente: bi.v_actualizacion.",
        [dim("Último corte cargado"), dim("Cortes disponibles"), dim("Última carga MINSAL (hora Chile)", "Última carga MINSAL"),
         dim("Último cálculo de KPI (hora Chile)", "Último cálculo de KPI"),
         dim("Datos recargados en Qlik (hora Chile)", "Recarga de Qlik")], lineas=2, filas=5)

    ejecuciones = tabla(
        f"{h}-ejecuciones-tabla", "Ejecuciones del ETL (Airflow)", "Una fila por ejecución de DAG, con el estado final de sus tareas",
        exportar + "No responde a los filtros. Fuente: bi.v_ejecucion_etl (audit.etl_audit).",
        [dim("ETL: inicio (hora Chile)", "Inicio (hora Chile)", orden=-1), dim("ETL: DAG", "DAG"),
         dim("ETL: estado", "Estado"), dim("ETL: duración (s)", "Duración (s)"),
         dim("ETL: intentos fallidos", "Intentos fallidos"), dim("ETL: ejecución (run_id)", "Ejecución (run_id)")], filas=100)

    celdas += [(kpis, 0, 6, 60, 12), (establecimientos, 0, 18, 60, 18),
               (comunas, 0, 36, 40, 14), (calidad, 40, 36, 20, 14),
               (actualizacion, 0, 50, 24, 10), (ejecuciones, 24, 50, 36, 10)]
    return celdas


# ------------------------------------------------------------------------------------------------ Fichas
def hoja_fichas() -> list[tuple]:
    h = "e3-hoja-fichas"
    celdas = encabezado(h)
    celdas.append((panel_filtros(f"{h}-indicador", [("Indicador", "Indicador")]), 0, 3, 12, 27))
    ficha = tabla(
        f"{h}-ficha-tabla", "Ficha del indicador", "Seleccione un indicador en la lista; sin selección se muestran los 5",
        "Fuente: bi.v_kpi_ficha (mart.indicador de la E2 + campos de la E3).",
        [dim("Indicador", ancho={"type": "percentage", "percentage": 16}),
         dim("Campo de la ficha", ancho={"type": "percentage", "percentage": 16}),
         dim("Contenido de la ficha", ancho={"type": "percentage", "percentage": 68})],
        orden=[0, 1, 2], lineas=3, filas=100)
    valores = tabla(
        f"{h}-valores-tabla", "Valores por corte", "Valor oficial, meta y estado del indicador en cada corte",
        "Fuente: bi.v_kpi_valor.",
        [dim("Corte", orden=-1), dim("Código KPI", "KPI"), dim("KPI valor", "Valor (%)"), dim("KPI meta", "Meta"),
         dim("KPI estado", "Estado"), dim("KPI brecha pp", "Brecha (pp)"), dim("KPI numerador", "Numerador"),
         dim("KPI denominador", "Denominador")], filas=100)
    celdas += [(ficha, 12, 3, 48, 17), (valores, 12, 20, 48, 10)]
    return celdas


CONSTRUCTORES = {"e3-hoja-dashboard": hoja_dashboard, "e3-hoja-analysis": hoja_analysis,
                 "e3-hoja-reporting": hoja_reporting, "e3-hoja-fichas": hoja_fichas}
