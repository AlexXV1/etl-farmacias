r"""Pruebas automatizadas del bot de Telegram (E3, desafío opcional) SIN red ni cuota de Gemini.

Comprueba:
  1. Plantilla .env.example compatible con scripts/preparar_bi.py y nuevas variables del agente/Telegram.
  2. Lectura de secretos (entorno -> entregables/evaluacion_3/.env), sanitización de tokens y buscar_secretos.py.
  3. Formateo HTML seguro, partición de mensajes largos y generación de gráficos PNG con Pillow.
  4. Flujo completo de BotTelegram con google-genai real + httpx.MockTransport + ClienteTelegramFalso:
     - control de acceso (TELEGRAM_ALLOWED_USERS) y /mi_id;
     - comandos /start, /kpi (0 llamadas a Gemini + foto PNG), /ejemplos, /estado, /nueva;
     - preguntas de texto, callbacks de botones inline, memoria por chat_id, aislamiento entre chats;
     - candado de concurrencia, límite de 600 caracteres, cuota diaria agotada (429) y mensajes no textuales;
     - ausencia total de fuga de secretos (clave Gemini, token Telegram, BI_LECTOR_PASSWORD).

Uso:
    .\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_chat_telegram.py [--evidencia] [--simular-base]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image

AQUI = Path(__file__).resolve().parent
E3 = AQUI.parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(E3 / "scripts"))

import httpx2 as httpx  # noqa: E402
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

import agente as ag  # noqa: E402
import buscar_secretos  # noqa: E402
import chat_telegram as tg  # noqa: E402
import graficos  # noqa: E402
import herramientas as h  # noqa: E402
from probar_agente import Tee  # noqa: E402

AVISO = "(Respuesta simulada para probar Telegram.) "
TOKEN_FALSO = "1234567890:AAFakeTokenParaPruebasOffline_XYZ"
CLAVE_FALSA = "AIzaFakeKeyParaPruebasOffline12345"


# ----------------------------------------------------------------------------------------------------------------------
# Datos simulados opcionales (--simular-base) para correr sin PostgreSQL
# ----------------------------------------------------------------------------------------------------------------------
def _datos_simulados():
    kpis = [
        {"codigo": "IND01", "kpi_nombre": "Cobertura comunal", "corte": "2026-12-06", "etiqueta_corte": "Dom 06-12",
         "valor": "65.80", "unidad": "%", "numerador": 227, "denominador": 345, "meta": ">= 70 %",
         "estado_meta": "No cumple", "brecha_pp": "-4.20", "valor_anterior": "65.51", "variacion_pp": "0.29",
         "corte_anterior": "2026-12-05", "region_minima": None},
        {"codigo": "IND02", "kpi_nombre": "Concentración territorial", "corte": "2026-12-06", "etiqueta_corte": "Dom 06-12",
         "valor": "48.10", "unidad": "%", "numerador": 1820, "denominador": 3784, "meta": "≤ 40 %",
         "estado_meta": "No cumple", "brecha_pp": "-8.10", "valor_anterior": "48.30", "variacion_pp": "-0.20",
         "corte_anterior": "2026-12-05", "region_minima": None},
        {"codigo": "IND03", "kpi_nombre": "Equidad regional mínima", "corte": "2026-12-06", "etiqueta_corte": "Dom 06-12",
         "valor": "25.00", "unidad": "%", "numerador": None, "denominador": None, "meta": ">= 50 %",
         "estado_meta": "No cumple", "brecha_pp": "-25.00", "valor_anterior": "25.00", "variacion_pp": "0.00",
         "corte_anterior": "2026-12-05", "region_minima": "Arica y Parinacota"},
        {"codigo": "IND04", "kpi_nombre": "Cobertura diaria de turnos", "corte": "2026-12-06", "etiqueta_corte": "Dom 06-12",
         "valor": "54.63", "unidad": "%", "numerador": 124, "denominador": 227, "meta": ">= 60 %",
         "estado_meta": "No cumple", "brecha_pp": "-5.37", "valor_anterior": "53.00", "variacion_pp": "1.63",
         "corte_anterior": "2026-12-05", "region_minima": None},
        {"codigo": "IND05", "kpi_nombre": "Calidad territorial DPA", "corte": "2026-12-06", "etiqueta_corte": "Dom 06-12",
         "valor": "99.45", "unidad": "%", "numerador": 3763, "denominador": 3784, "meta": ">= 98 %",
         "estado_meta": "Cumple", "brecha_pp": "1.45", "valor_anterior": "99.45", "variacion_pp": "0.00",
         "corte_anterior": "2026-12-05", "region_minima": None},
    ]
    regiones = [
        {"region": nombre, "corte": "2026-12-06", "comunas_total": 10 + (i % 5), "comunas_con_establecimiento": 3 + i,
         "comunas_sin_establecimiento": 2, "pct_cobertura_comunal": round(25.0 + i * 4.5, 2), "umbral_ind03": 50,
         "cumple_umbral_ind03": "Sí" if (25.0 + i * 4.5) >= 50 else "No", "n_establecimientos": 40 + i * 15,
         "pct_del_total_nacional": 5.0, "comunas_con_turno_vigente": 4, "comunas_con_oferta_sin_turno": 3}
        for i, nombre in enumerate(h.REGIONES.values())
    ]
    regiones[0]["pct_cobertura_comunal"] = 25.0
    regiones[0]["cumple_umbral_ind03"] = "No"
    regiones[0]["comunas_total"] = 4
    regiones[0]["comunas_con_establecimiento"] = 1

    serie = [
        {"corte": "2026-12-04", "etiqueta_corte": "Vie 04-12", "valor": "48.90", "numerador": 1840, "denominador": 3762,
         "estado_meta": "No cumple", "variacion_pp": None, "region_minima": None},
        {"corte": "2026-12-05", "etiqueta_corte": "Sáb 05-12", "valor": "48.30", "numerador": 1825, "denominador": 3778,
         "estado_meta": "No cumple", "variacion_pp": "-0.60", "region_minima": None},
        {"corte": "2026-12-06", "etiqueta_corte": "Dom 06-12", "valor": "48.10", "numerador": 1820, "denominador": 3784,
         "estado_meta": "No cumple", "variacion_pp": "-0.20", "region_minima": None},
    ]
    cortes = [
        {"corte": "2026-12-04", "etiqueta_corte": "Vie 04-12", "tipo_dia": "Hábil", "n_establecimientos": 3762, "tiene_kpi": True},
        {"corte": "2026-12-05", "etiqueta_corte": "Sáb 05-12", "tipo_dia": "Sábado", "n_establecimientos": 3778, "tiene_kpi": True},
        {"corte": "2026-12-06", "etiqueta_corte": "Dom 06-12", "tipo_dia": "Domingo", "n_establecimientos": 3784, "tiene_kpi": True},
    ]
    return kpis, regiones, serie, cortes


def activar_base_simulada():
    kpis, regiones, serie, cortes = _datos_simulados()

    def fake_verificar():
        return {"usuario": "bi_lector", "solo_lectura": True, "ultimo_corte": "2026-12-06",
                "ultimo_corte_con_kpi": "2026-12-06", "cortes": len(cortes)}

    def fake_ejecutar(nombre: str, entrada):
        reg = h.Registro(herramienta=nombre, parametros=entrada if isinstance(entrada, dict) else {})
        if nombre == "consultar_kpi":
            cod = entrada.get("codigo")
            sel = [k for k in kpis if cod is None or k["codigo"] == cod]
            reg.vistas = ["bi.v_kpi_valor", "bi.v_corte"]
            reg.consultas = [h.Consulta(sql=f"SELECT * FROM bi.v_kpi_valor WHERE codigo = '{cod or 'ALL'}'", filas=len(sel))]
            return h.Resultado(contenido=json.dumps({"fuente": "bi.v_kpi_valor", "corte": "2026-12-06", "kpi": sel}),
                               es_error=False, registro=reg)
        if nombre == "cobertura_regiones":
            reg_nom = entrada.get("region")
            sel = [r for r in regiones if reg_nom is None or r["region"] == reg_nom]
            reg.vistas = ["bi.v_region_corte", "bi.v_region", "bi.v_corte"]
            reg.consultas = [h.Consulta(sql="SELECT * FROM bi.v_region_corte ORDER BY orden_norte_sur", filas=len(sel))]
            return h.Resultado(contenido=json.dumps({"fuente": "bi.v_region_corte", "corte": "2026-12-06", "regiones": sel}),
                               es_error=False, registro=reg)
        if nombre == "evolucion_kpi":
            cod = entrada.get("codigo", "IND02")
            reg.vistas = ["bi.v_kpi_valor", "bi.v_corte"]
            reg.consultas = [h.Consulta(sql=f"SELECT * FROM bi.v_kpi_valor WHERE codigo = '{cod}' ORDER BY fecha_id", filas=len(serie))]
            return h.Resultado(contenido=json.dumps({"fuente": "bi.v_kpi_valor", "codigo": cod,
                                                     "kpi_nombre": "Concentración territorial", "meta": "≤ 40 %",
                                                     "cortes": len(serie), "serie": serie}),
                               es_error=False, registro=reg)
        if nombre == "listar_cortes":
            reg.vistas = ["bi.v_corte", "bi.v_actualizacion"]
            reg.consultas = [h.Consulta(sql="SELECT * FROM bi.v_corte ORDER BY fecha_id", filas=len(cortes))]
            return h.Resultado(contenido=json.dumps({"fuente": "bi.v_corte", "cortes": cortes,
                                                     "actualizacion": {"ultimo_corte": "2026-12-06"}}),
                               es_error=False, registro=reg)
        if nombre == "ficha_kpi":
            cod = entrada.get("codigo", "IND04")
            reg.vistas = ["bi.v_kpi_ficha"]
            reg.consultas = [h.Consulta(sql=f"SELECT * FROM bi.v_kpi_ficha WHERE codigo = '{cod}'", filas=1)]
            return h.Resultado(contenido=json.dumps({"fuente": "bi.v_kpi_ficha",
                                                     "ficha": {"codigo": cod, "nombre": "Cobertura diaria de turnos",
                                                               "formula": "comunas_turno / comunas_oferta * 100",
                                                               "usuario_responsable": "P2 Analista regional"}}),
                               es_error=False, registro=reg)
        reg.vistas = ["bi.v_actualizacion"]
        reg.consultas = [h.Consulta(sql="SELECT * FROM bi.v_actualizacion", filas=1)]
        return h.Resultado(contenido=json.dumps({"fuente": "bi.v_actualizacion",
                                                 "actualizacion": {"ultima_carga_minsal_chile": "2026-12-06 08:05"},
                                                 "ultimas_ejecuciones": []}),
                           es_error=False, registro=reg)

    h.verificar_conexion = fake_verificar
    h.ejecutar = fake_ejecutar


# ----------------------------------------------------------------------------------------------------------------------
# Modelo Gemini simulado y ClienteTelegram falso
# ----------------------------------------------------------------------------------------------------------------------
def elegir_herramienta(pregunta: str):
    p = pregunta.lower()
    if "cuota" in p:
        return ("__cuota__", None)
    if "lento" in p:
        return ("__lento__", None)
    if "metropolitana" in p:
        return ("cobertura_regiones", {"region": "Metropolitana"})
    if "regiones" in p or "mitad" in p:
        return ("cobertura_regiones", {})
    if "evolucionado" in p or "evolución" in p:
        return ("evolucion_kpi", {"codigo": "IND02"})
    if "fórmula" in p or "formula" in p:
        return ("ficha_kpi", {"codigo": "IND04"})
    if "cortes" in p:
        return ("listar_cortes", {})
    for cod in ("ind01", "ind02", "ind03", "ind04", "ind05"):
        if cod in p:
            return ("consultar_kpi", {"codigo": cod.upper()})
    if "anterior" in p:
        return ("consultar_kpi", {"codigo": "IND01"})
    return (None, None)


def texto_final(nombre: str, r: dict) -> str:
    if nombre == "consultar_kpi":
        k = r["kpi"][0]
        return f"{AVISO}**{k['codigo']}** vale {k['valor']} % en el corte {k['corte']} (`bi.v_kpi_valor`): **{k['estado_meta']}**."
    if nombre == "cobertura_regiones":
        regs = r.get("regiones", [])
        if len(regs) == 1:
            return f"{AVISO}En {regs[0]['region']} la cobertura es {regs[0]['pct_cobertura_comunal']} %."
        bajo = [g for g in regs if float(g["pct_cobertura_comunal"]) < 50]
        return f"{AVISO}{len(bajo)} regiones tienen < 50 % de cobertura comunal (`bi.v_region_corte`)."
    if nombre == "evolucion_kpi":
        s = r["serie"]
        return f"{AVISO}{r['codigo']} pasó de {s[0]['valor']} % a {s[-1]['valor']} % en {len(s)} cortes."
    if nombre == "ficha_kpi":
        f = r["ficha"]
        return f"{AVISO}Fórmula de {f['codigo']}: `{f['formula']}`. Responsable: {f['usuario_responsable']}."
    if nombre == "listar_cortes":
        return f"{AVISO}Hay {len(r['cortes'])} cortes disponibles."
    return AVISO + "Consulta completada."


def respuesta_gemini(partes):
    return httpx.Response(200, json={
        "candidates": [{"content": {"role": "model", "parts": partes}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 45, "thoughtsTokenCount": 15},
        "modelVersion": "modelo-simulado",
    })


def modelo_simulado(req: httpx.Request) -> httpx.Response:
    cuerpo = json.loads(req.content)
    ultimo = cuerpo["contents"][-1]["parts"][0]
    if "functionResponse" in ultimo:
        fr = ultimo["functionResponse"]
        return respuesta_gemini([{"text": texto_final(fr["name"], fr["response"].get("result", {}))}])
    nombre, args = elegir_herramienta(ultimo.get("text", ""))
    if nombre == "__cuota__":
        return httpx.Response(429, json={
            "error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED",
                      "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                                   "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}
        })
    if nombre == "__lento__":
        time.sleep(0.35)
        return respuesta_gemini([{"text": f"{AVISO}Respuesta tras pausa simulada."}])
    if nombre is None:
        return respuesta_gemini([{"text": f"{AVISO}La solución BI no tiene esos datos; puedo responder sobre indicadores de Chile."}])
    return respuesta_gemini([{"functionCall": {"name": nombre, "args": args}, "thoughtSignature": "c2lt"}])


class ClienteTelegramFalso:
    def __init__(self):
        self.eventos: list[dict] = []
        self._next_id = 100
        self.lock = threading.Lock()

    def clear(self):
        with self.lock:
            self.eventos.clear()

    def _sig_id(self) -> int:
        with self.lock:
            self._next_id += 1
            return self._next_id

    def send_chat_action(self, chat_id: int, action: str = "typing") -> None:
        with self.lock:
            self.eventos.append({"tipo": "action", "chat_id": chat_id, "action": action})

    def send_message(self, chat_id: int, text: str, parse_mode: str | None = "HTML",
                     reply_markup: dict | None = None) -> dict:
        mid = self._sig_id()
        with self.lock:
            self.eventos.append({"tipo": "message", "id": mid, "chat_id": chat_id, "text": text,
                                 "parse_mode": parse_mode, "reply_markup": reply_markup})
        return {"message_id": mid}

    def edit_message_text(self, chat_id: int, message_id: int, text: str, parse_mode: str | None = None) -> None:
        with self.lock:
            self.eventos.append({"tipo": "edit", "id": message_id, "chat_id": chat_id, "text": text})

    def delete_message(self, chat_id: int, message_id: int) -> None:
        with self.lock:
            self.eventos.append({"tipo": "delete", "id": message_id, "chat_id": chat_id})

    def send_photo(self, chat_id: int, png: bytes, caption: str = "", nombre: str = "grafico.png",
                   reply_markup: dict | None = None) -> dict:
        mid = self._sig_id()
        with self.lock:
            self.eventos.append({"tipo": "photo", "id": mid, "chat_id": chat_id, "png": png,
                                 "caption": caption, "nombre": nombre})
        return {"message_id": mid}

    def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> None:
        with self.lock:
            self.eventos.append({"tipo": "callback_ack", "id": callback_query_id, "text": text})


def validar_png(png: bytes) -> tuple[int, int]:
    im = Image.open(io.BytesIO(png))
    im.load()
    return im.size


# ----------------------------------------------------------------------------------------------------------------------
# Suite principal
# ----------------------------------------------------------------------------------------------------------------------
def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--evidencia", action="store_true", help="guardar log y PNGs de muestra en evidencia/")
    ap.add_argument("--simular-base", action="store_true", help="simular respuestas de la base sin conectar a PostgreSQL")
    args = ap.parse_args()

    archivo = None
    if args.evidencia:
        archivo = (E3 / "evidencia" / "fase9_chat_telegram.txt").open("w", encoding="utf-8")
        sys.stdout = Tee(sys.stdout, archivo)

    if args.simular_base:
        activar_base_simulada()

    fallas = total = 0

    def control(cond: bool, txt: str) -> bool:
        nonlocal fallas, total
        total += 1
        fallas += not cond
        print(("  [OK]    " if cond else "  [FALLA] ") + txt)
        return cond

    print(f"Pruebas del bot de Telegram ({'base simulada' if args.simular_base else h.destino()})\n")

    # 1. .env.example, preparar_bi y secretos
    print("1. Configuración .env.example y seguridad de secretos")
    ejemplo = (E3 / ".env.example").read_text(encoding="utf-8")
    control(all(k in ejemplo for k in ("BI_LECTOR_PASSWORD", "GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_USERS")),
            ".env.example declara las 4 variables esperadas")
    sim_env = ejemplo.replace("cambiar_password_bi", "abc123")
    control(re.search(r"cambiar_\w+", sim_env) is None, ".env.example pasa la validación de scripts/preparar_bi.py (sin 'cambiar_*' extra)")
    control("TOKEN" in buscar_secretos.SENSIBLES and "KEY" in buscar_secretos.SENSIBLES and "PASSWORD" in buscar_secretos.SENSIBLES,
            "buscar_secretos.py audita TOKEN, KEY y PASSWORD")

    # 2. leer_secreto (entorno > .env, comillas y fallback)
    print("\n2. Lectura de secretos (agente.leer_secreto)")
    env_orig = os.environ.get("GEMINI_API_KEY")
    e3_orig = h.E3_DIR
    try:
        with tempfile.TemporaryDirectory() as tmp:
            p_tmp = Path(tmp)
            (p_tmp / ".env").write_text('GEMINI_API_KEY="clave-desde-dotenv"\n', encoding="utf-8")
            h.E3_DIR = p_tmp
            os.environ.pop("GEMINI_API_KEY", None)
            control(ag.leer_secreto("GEMINI_API_KEY") == "clave-desde-dotenv", "lee GEMINI_API_KEY desde .env y limpia comillas")
            os.environ["GEMINI_API_KEY"] = "clave-desde-entorno"
            control(ag.leer_secreto("GEMINI_API_KEY") == "clave-desde-entorno", "la variable de entorno tiene prioridad sobre .env")
            os.environ.pop("GEMINI_API_KEY", None)
            (p_tmp / ".env").write_text("", encoding="utf-8")
            try:
                ag.crear_cliente()
                control(False, "crear_cliente falla cuando falta GEMINI_API_KEY")
            except RuntimeError as e:
                control("GEMINI_API_KEY" in str(e) and ".env" in str(e), "crear_cliente indica .env y PowerShell si falta la clave")
    finally:
        h.E3_DIR = e3_orig
        if env_orig is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = env_orig

    cli_real = tg.ClienteTelegram(TOKEN_FALSO)
    control(TOKEN_FALSO not in cli_real._sanitizar(f"https://api.telegram.org/bot{TOKEN_FALSO}/getMe"),
            "ClienteTelegram._sanitizar oculta el token de Telegram")

    # 3. Formato HTML y partición de mensajes
    print("\n3. Formato HTML y límite de 4.096 caracteres")
    html_out = tg.markdown_a_html("Regiones < 50 % con **negrita** y `bi.v_kpi_valor` & **otra**")
    control("&lt; 50 %" in html_out and "<b>negrita</b>" in html_out and "<code>bi.v_kpi_valor</code>" in html_out and "&amp;" in html_out,
            "markdown_a_html escapa < y & y convierte **negrita** y `código`")
    largo = "\n".join(f"Línea {i}: " + ("x" * 100) for i in range(60))
    trozos = tg.partir_mensaje(largo, limite=1000)
    control(len(trozos) >= 6 and all(len(t) <= 1000 for t in trozos) and "\n".join(trozos) == largo,
            f"partir_mensaje divide texto largo en {len(trozos)} trozos <= 1000 chars sin perder contenido")

    # 4. Gráficos PNG con Pillow
    print("\n4. Generación de gráficos PNG (graficos.py)")
    r_kpi = json.loads(h.ejecutar("consultar_kpi", {}).contenido)
    r_kpi_uno = json.loads(h.ejecutar("consultar_kpi", {"codigo": "IND01"}).contenido)
    r_reg = json.loads(h.ejecutar("cobertura_regiones", {}).contenido)
    r_reg_uno = json.loads(h.ejecutar("cobertura_regiones", {"region": "Metropolitana"}).contenido)
    r_evo = json.loads(h.ejecutar("evolucion_kpi", {"codigo": "IND02"}).contenido)
    r_cor = json.loads(h.ejecutar("listar_cortes", {}).contenido)
    r_evo_1 = {**r_evo, "serie": r_evo["serie"][:1]}

    muestras = [
        ("kpi_5.png", graficos.graficar_kpi(r_kpi)),
        ("kpi_1.png", graficos.graficar_kpi(r_kpi_uno)),
        ("regiones_16.png", graficos.graficar_regiones(r_reg)),
        ("region_1.png", graficos.graficar_regiones(r_reg_uno)),
        ("evolucion_ind02.png", graficos.graficar_evolucion(r_evo)),
        ("evolucion_1_corte.png", graficos.graficar_evolucion(r_evo_1)),
        ("cortes.png", graficos.graficar_cortes(r_cor)),
    ]
    carpeta_png = E3 / "evidencia" / "chat_telegram"
    if args.evidencia:
        carpeta_png.mkdir(parents=True, exist_ok=True)
    for nombre, g in muestras:
        ok_png = False
        detalle = "None"
        if g and g.png:
            w, h_px = validar_png(g.png)
            ok_png = w >= 800 and h_px >= 200
            detalle = f"{w}x{h_px} px, {len(g.png):,} bytes"
            if args.evidencia and ok_png:
                (carpeta_png / nombre).write_bytes(g.png)
        control(ok_png, f"PNG válido {nombre} ({detalle})")

    # 5. Flujo completo de BotTelegram
    print("\n5. Flujo completo de BotTelegram (SDK real + modelo simulado)")
    cliente_gemini = genai.Client(api_key=CLAVE_FALSA, http_options=types.HttpOptions(
        httpx_client=httpx.Client(transport=httpx.MockTransport(modelo_simulado))))
    estado = tg.EstadoTelegram(cliente_gemini, modelo="modelo-simulado", demo=False)
    api = ClienteTelegramFalso()
    logs: list[str] = []
    bot = tg.BotTelegram(api, estado, permitidos={101, 202}, imprimir=lambda *a, **kw: logs.append(" ".join(map(str, a))))

    # Control de acceso
    bot.procesar_actualizacion({"update_id": 1, "message": {"chat": {"id": 999}, "from": {"id": 999}, "text": "/start"}})
    control(any("Acceso restringido" in e["text"] and "999" in e["text"] for e in api.eventos if e["tipo"] == "message"),
            "usuario no autorizado (999) es bloqueado y recibe su ID")

    # /mi_id y /start autorizado
    api.clear()
    bot.procesar_actualizacion({"update_id": 2, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "/mi_id"}})
    bot.procesar_actualizacion({"update_id": 3, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "/start"}})
    msgs = [e for e in api.eventos if e["tipo"] == "message"]
    control(any("101" in m["text"] for m in msgs) and any(m.get("reply_markup") for m in msgs),
            "/mi_id y /start responden con ID y teclado inline")

    # /kpi sin gastar cuota de Gemini
    api.clear()
    bot.procesar_actualizacion({"update_id": 4, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "/kpi"}})
    fotos = [e for e in api.eventos if e["tipo"] == "photo"]
    msgs = [e for e in api.eventos if e["tipo"] == "message"]
    control(len(fotos) == 1 and len(msgs) == 1 and "IND01" in msgs[0]["text"] and msgs[0].get("reply_markup"),
            "/kpi envía gráfico PNG y resumen con botones sin llamar a Gemini")

    # Pregunta con herramienta gráfica + origen plegable
    api.clear()
    bot.procesar_actualizacion({"update_id": 5, "message": {"chat": {"id": 101}, "from": {"id": 101},
                                                           "text": "¿Qué regiones tienen menos de la mitad de sus comunas con establecimientos?"}})
    acciones = [e for e in api.eventos if e["tipo"] == "action"]
    ediciones = [e for e in api.eventos if e["tipo"] == "edit"]
    borrados = [e for e in api.eventos if e["tipo"] == "delete"]
    fotos = [e for e in api.eventos if e["tipo"] == "photo"]
    msgs = [e for e in api.eventos if e["tipo"] == "message"]
    final_msg = msgs[-1]["text"] if msgs else ""
    control(any(a["action"] == "typing" for a in acciones) and bool(ediciones) and bool(borrados),
            "muestra typing, actualiza progreso y borra mensaje temporal")
    control("<blockquote expandable>" in final_msg and "bi.v_region_corte" in final_msg and len(fotos) == 1,
            "responde con bloque «Origen» plegable + SQL real + gráfico PNG de regiones")

    # Seguimiento + aislamiento entre chats + /nueva
    bot.procesar_actualizacion({"update_id": 6, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "¿Y el corte anterior?"}})
    bot.procesar_actualizacion({"update_id": 7, "message": {"chat": {"id": 202}, "from": {"id": 202}, "text": "¿Cómo ha evolucionado IND02?"}})
    ag101, _ = estado.sesion(101)
    ag202, _ = estado.sesion(202)
    control(len(ag101.contenidos) > len(ag202.contenidos), "mantiene conversaciones separadas por chat_id")
    bot.procesar_actualizacion({"update_id": 8, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "/nueva"}})
    control(101 not in estado.sesiones, "/nueva reinicia la sesión del chat_id")

    # Callback de botón inline
    api.clear()
    bot.procesar_actualizacion({"update_id": 9, "callback_query": {
        "id": "cb-1", "from": {"id": 101}, "data": "kpi:IND03", "message": {"chat": {"id": 101}}}})
    control(any(e["tipo"] == "callback_ack" for e in api.eventos)
            and any(e["tipo"] == "photo" for e in api.eventos),
            "botón inline kpi:IND03 responde callback y envía respuesta + PNG")

    # Concurrencia en el mismo chat
    api.clear()
    hilo = threading.Thread(target=bot.procesar_actualizacion, args=(
        {"update_id": 10, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "consulta lento"}},))
    hilo.start()
    time.sleep(0.08)
    bot.procesar_actualizacion({"update_id": 11, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "otra pregunta"}})
    hilo.join()
    control(any("ya hay una pregunta en curso" in e["text"].lower() for e in api.eventos if e["tipo"] == "message"),
            "candado por chat_id rechaza pregunta simultánea")

    # Pregunta demasiado larga, sticker y cuota 429
    api.clear()
    bot.procesar_actualizacion({"update_id": 12, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "x" * 650}})
    bot.procesar_actualizacion({"update_id": 13, "message": {"chat": {"id": 101}, "from": {"id": 101}, "sticker": {"file_id": "s1"}}})
    bot.procesar_actualizacion({"update_id": 14, "message": {"chat": {"id": 101}, "from": {"id": 101}, "text": "probar cuota"}})
    textos_resp = " | ".join(e["text"] for e in api.eventos if e["tipo"] == "message")
    control("600 caracteres" in textos_resp and "solo respondo mensajes de texto" in textos_resp and "DIARIA" in textos_resp,
            "rechaza > 600 caracteres, maneja mensajes no textuales e informa cuota diaria")

    # Sin fuga de secretos en mensajes ni logs
    todo_texto = json.dumps([e.get("text", "") for e in api.eventos] + logs, ensure_ascii=False)
    clave_bd = h.read_dotenv(E3 / ".env").get("BI_LECTOR_PASSWORD", "") if not args.simular_base else ""
    sin_fuga = CLAVE_FALSA not in todo_texto and TOKEN_FALSO not in todo_texto and (not clave_bd or clave_bd not in todo_texto)
    control(sin_fuga, "ningún secreto (Gemini, Telegram ni bi_lector) aparece en respuestas ni logs")

    print(f"\nResultado: {total - fallas} de {total} controles OK")
    print("TODO OK" if fallas == 0 else "HAY FALLAS")
    if archivo:
        sys.stdout = sys.__stdout__
        archivo.close()
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
