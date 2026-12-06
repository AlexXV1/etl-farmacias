r"""Bot de Telegram del agente conversacional «Farmacias Chile DAR» (E3, desafío opcional).

Usa el MISMO agente de la terminal y del chat web (agente.py + herramientas.py):
  - las mismas 7 consultas fijas de solo lectura sobre bi.* con el usuario bi_lector;
  - memoria de conversación por chat_id (con candado para evitar consultas simultáneas en el mismo chat);
  - bloque «Origen» plegable (<blockquote expandable>) con el SQL exacto ejecutado;
  - gráficos PNG generados localmente con Pillow (graficos.py) y enviados como imagen.

Transporte: long polling HTTP con `requests` (sin dependencias async, sin túneles ni puertos públicos).
Credenciales (entorno primero, luego entregables/evaluacion_3/.env):
  - GEMINI_API_KEY
  - TELEGRAM_BOT_TOKEN
  - TELEGRAM_ALLOWED_USERS (opcional: IDs numéricos separados por coma)

Uso, desde la raíz del proyecto:
    .\.venv\Scripts\python.exe entregables\evaluacion_3\agente\chat_telegram.py
    ... --demo                  # base AISLADA de la demostración (127.0.0.1:5434)
    ... --modelo ID             # otro modelo de Gemini
    ... --permitidos 123,456    # restringir a esos IDs de usuario de Telegram
"""
from __future__ import annotations

import argparse
import collections
import html
import json
import logging
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import agente as ag  # noqa: E402
import graficos  # noqa: E402
import herramientas  # noqa: E402

for _reg in ("urllib3", "requests"):
    logging.getLogger(_reg).setLevel(logging.WARNING)

MAX_PREGUNTA = 600
MAX_SESIONES = 50
MAX_MENSAJE = 3900   # margen bajo el límite de 4.096 caracteres de Telegram
MAX_CAPTION = 1024   # límite de Telegram para el pie de foto

COMANDOS_BOT = [
    {"command": "start", "description": "Bienvenida y preguntas sugeridas"},
    {"command": "kpi", "description": "Resumen gráfico de los 5 KPI (sin gastar cuota)"},
    {"command": "ejemplos", "description": "Ver preguntas sugeridas"},
    {"command": "nueva", "description": "Reiniciar la conversación"},
    {"command": "estado", "description": "Ver base conectada, último corte y modelo"},
    {"command": "mi_id", "description": "Ver tu ID numérico de Telegram"},
]

NOMBRES_HERRAMIENTAS = {
    "consultar_kpi": "valor de los KPI",
    "ficha_kpi": "ficha del KPI",
    "evolucion_kpi": "evolución del KPI",
    "cobertura_regiones": "cobertura por región",
    "comunas": "comunas",
    "estado_carga": "estado de la carga",
    "listar_cortes": "cortes disponibles",
}


class ErrorTelegram(RuntimeError):
    """Error al invocar la Bot API de Telegram (con el token ya sanitizado)."""


class ConflictoPolling(ErrorTelegram):
    """HTTP 409: hay otra instancia del bot haciendo getUpdates con el mismo token."""


# ----------------------------------------------------------------------------------------------------------------------
# Utilidades de formato y seguridad
# ----------------------------------------------------------------------------------------------------------------------
def parsear_permitidos(valor: str | None) -> set[int] | None:
    """Convierte '123, 456' en {123, 456}. Vacío o None -> None (sin restricción)."""
    if not valor or not valor.strip():
        return None
    salida: set[int] = set()
    for parte in re.split(r"[\s,;]+", valor.strip()):
        if not parte:
            continue
        try:
            salida.add(int(parte))
        except ValueError as e:
            raise ValueError(f"ID de Telegram inválido en TELEGRAM_ALLOWED_USERS: {parte!r}") from e
    return salida or None


def markdown_a_html(texto: str) -> str:
    """Convierte Markdown mínimo (**negrita**, `código`) a HTML seguro para Telegram."""
    escapado = html.escape(str(texto), quote=False)
    codigos: list[str] = []

    def guardar_codigo(m: re.Match) -> str:
        codigos.append(f"<code>{m.group(1)}</code>")
        return f"\x00CODE{len(codigos) - 1}\x00"

    escapado = re.sub(r"`([^`\n]+)`", guardar_codigo, escapado)
    escapado = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", escapado)
    for idx, bloque in enumerate(codigos):
        escapado = escapado.replace(f"\x00CODE{idx}\x00", bloque)
    return escapado


def partir_mensaje(texto: str, limite: int = MAX_MENSAJE) -> list[str]:
    """Divide un texto en trozos de como máximo `limite` caracteres, respetando saltos de línea."""
    s = str(texto).strip()
    if not s:
        return []
    if len(s) <= limite:
        return [s]
    trozos: list[str] = []
    actual = ""
    for linea in s.split("\n"):
        if len(linea) > limite:
            if actual:
                trozos.append(actual)
                actual = ""
            for i in range(0, len(linea), limite):
                trozos.append(linea[i:i + limite])
            continue
        candidato = f"{actual}\n{linea}" if actual else linea
        if len(candidato) <= limite:
            actual = candidato
        else:
            trozos.append(actual)
            actual = linea
    if actual:
        trozos.append(actual)
    return trozos


def _parametros(p: dict) -> str:
    return ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in p.items())


def formatear_origen_html(turno: ag.Turno, modelo: str) -> str:
    """Arma el bloque «Origen» plegable (<blockquote expandable>) en HTML seguro."""
    vistas = sorted({v for r in turno.registros for v in (r.vistas or [])})
    n_sql = sum(len(r.consultas) for r in turno.registros)
    if turno.registros:
        cabecera = f"<b>Origen</b>: {n_sql} consulta{'s' if n_sql != 1 else ''} SQL sobre {html.escape(', '.join(vistas) or 'bi')}"
    else:
        cabecera = "<b>Origen</b>: el modelo no consultó la base; la respuesta no contiene datos"

    lineas = ["<i>Escrito por el programa con lo realmente ejecutado (no por el modelo).</i>"]
    for i, reg in enumerate(turno.registros, 1):
        params = _parametros(reg.parametros)
        lineas.append(f"[{i}] <code>{html.escape(reg.herramienta)}({html.escape(params)})</code>")
        if reg.error:
            lineas.append(f"Error devuelto al modelo: {html.escape(reg.error)}")
        for c in reg.consultas:
            sql_rec = c.sql if len(c.sql) <= 650 else c.sql[:647] + "..."
            lineas.append(f"SQL ({c.filas} fila{'s' if c.filas != 1 else ''}): <code>{html.escape(sql_rec)}</code>")

    u = turno.uso
    segundos = f"{turno.segundos:.1f}".replace(".", ",")
    modelo_usado = ", ".join(turno.modelos) or modelo
    espera = f" (espera cuota: {turno.espera_cuota:.0f} s)" if turno.espera_cuota else ""
    resumen = (f"Modelo {html.escape(modelo_usado)} · {turno.llamadas} llamada(s) · "
               f"{u['entrada']:,}→{u['salida'] + u['razonamiento']:,} tokens · {segundos} s{espera}").replace(",", ".")
    lineas.append(resumen)

    cuerpo = "\n".join(lineas)
    if len(cuerpo) > MAX_MENSAJE - len(cabecera) - 60:
        cuerpo = cuerpo[:MAX_MENSAJE - len(cabecera) - 70] + "\n..."
    return f"{cabecera}\n<blockquote expandable>{cuerpo}</blockquote>"


def formatear_resumen_kpi_html(r: dict) -> str:
    """Resumen textual breve de los KPI para /kpi (leído de bi.v_kpi_valor, sin gastar cuota)."""
    corte = graficos._fecha(r.get("corte"))
    lineas = [f"<b>Indicadores al {html.escape(corte)}</b> (<code>bi.v_kpi_valor</code>)"]
    for k in r.get("kpi") or []:
        valor = graficos._pct(k.get("valor")) if k.get("unidad") == "%" else f"{graficos._entero(k.get('valor'))} {k.get('unidad') or ''}".strip()
        icono = "✅" if k.get("estado_meta") == "Cumple" else "❌"
        lineas.append(f"{icono} <b>{html.escape(str(k.get('codigo', '')))}</b>: {html.escape(valor)} "
                      f"(meta {html.escape(str(k.get('meta', '—')))})")
    lineas.append("\nPulsa un indicador para preguntarle al agente por su detalle.")
    return "\n".join(lineas)


# ----------------------------------------------------------------------------------------------------------------------
# Cliente HTTP para Bot API de Telegram (requests + sanitización del token)
# ----------------------------------------------------------------------------------------------------------------------
class ClienteTelegram:
    def __init__(self, token: str, timeout_http: float = 40.0):
        self._token = token
        self._base = f"https://api.telegram.org/bot{token}"
        self._sesion = requests.Session()
        self._timeout = timeout_http

    def _sanitizar(self, texto: str) -> str:
        return str(texto).replace(self._token, "[REDACTED]") if self._token else str(texto)

    def _llamar(self, metodo: str, payload: dict | None = None, archivos: dict | None = None,
                timeout: float | None = None) -> dict:
        url = f"{self._base}/{metodo}"
        try:
            if archivos:
                r = self._sesion.post(url, data=payload or {}, files=archivos, timeout=timeout or self._timeout)
            else:
                r = self._sesion.post(url, json=payload or {}, timeout=timeout or self._timeout)
        except requests.RequestException as e:
            raise ErrorTelegram(self._sanitizar(f"Error de red al llamar {metodo}: {e}")) from None

        try:
            datos = r.json()
        except ValueError:
            datos = {"ok": False, "description": r.text[:200]}

        if r.status_code == 409:
            raise ConflictoPolling("Conflicto 409: ya hay otro proceso ejecutando getUpdates con este bot.")
        if not r.ok or not datos.get("ok"):
            desc = self._sanitizar(datos.get("description") or f"HTTP {r.status_code}")
            raise ErrorTelegram(f"Telegram rechazó {metodo} ({r.status_code}): {desc}")
        return datos.get("result")

    def get_me(self) -> dict:
        return self._llamar("getMe")

    def set_my_commands(self, comandos: list[dict]) -> None:
        self._llamar("setMyCommands", {"commands": comandos})

    def get_updates(self, offset: int | None, timeout: int = 30) -> list[dict]:
        payload: dict = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            payload["offset"] = offset
        return self._llamar("getUpdates", payload, timeout=timeout + 10)

    def send_chat_action(self, chat_id: int, action: str = "typing") -> None:
        try:
            self._llamar("sendChatAction", {"chat_id": chat_id, "action": action}, timeout=10)
        except ErrorTelegram:
            pass

    def send_message(self, chat_id: int, text: str, parse_mode: str | None = "HTML",
                     reply_markup: dict | None = None) -> dict:
        payload: dict = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            return self._llamar("sendMessage", payload)
        except ErrorTelegram:
            if parse_mode is None:
                raise
            # Fallback a texto plano si Telegram rechazó alguna etiqueta HTML
            payload.pop("parse_mode", None)
            payload["text"] = re.sub(r"<[^>]+>", "", text)
            return self._llamar("sendMessage", payload)

    def edit_message_text(self, chat_id: int, message_id: int, text: str, parse_mode: str | None = None) -> None:
        payload: dict = {"chat_id": chat_id, "message_id": message_id, "text": text}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        try:
            self._llamar("editMessageText", payload)
        except ErrorTelegram as e:
            if "message is not modified" not in str(e).lower():
                pass

    def delete_message(self, chat_id: int, message_id: int) -> None:
        try:
            self._llamar("deleteMessage", {"chat_id": chat_id, "message_id": message_id}, timeout=10)
        except ErrorTelegram:
            pass

    def send_photo(self, chat_id: int, png: bytes, caption: str = "", nombre: str = "grafico.png",
                   reply_markup: dict | None = None) -> dict:
        payload: dict = {"chat_id": str(chat_id)}
        if caption:
            payload["caption"] = caption[:MAX_CAPTION]
        if reply_markup:
            payload["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
        return self._llamar("sendPhoto", payload, archivos={"photo": (nombre, png, "image/png")}, timeout=30)

    def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> None:
        payload: dict = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text[:200]
        try:
            self._llamar("answerCallbackQuery", payload, timeout=10)
        except ErrorTelegram:
            pass


# ----------------------------------------------------------------------------------------------------------------------
# Estado de conversaciones por chat_id
# ----------------------------------------------------------------------------------------------------------------------
class EstadoTelegram:
    def __init__(self, cliente, modelo: str, esfuerzo: str | None = None, demo: bool = False):
        self.cliente = cliente
        self.modelo = modelo
        self.esfuerzo = esfuerzo
        self.demo = demo
        self.sesiones: collections.OrderedDict[int, tuple[ag.Agente, threading.Lock]] = collections.OrderedDict()
        self.candado = threading.Lock()

    def sesion(self, chat_id: int) -> tuple[ag.Agente, threading.Lock]:
        with self.candado:
            if chat_id not in self.sesiones:
                self.sesiones[chat_id] = (ag.Agente(self.cliente, modelo=self.modelo, esfuerzo=self.esfuerzo),
                                          threading.Lock())
                while len(self.sesiones) > MAX_SESIONES:
                    self.sesiones.popitem(last=False)
            self.sesiones.move_to_end(chat_id)
            return self.sesiones[chat_id]

    def olvidar(self, chat_id: int) -> None:
        with self.candado:
            self.sesiones.pop(chat_id, None)


# ----------------------------------------------------------------------------------------------------------------------
# Lógica del bot
# ----------------------------------------------------------------------------------------------------------------------
def _teclado_ejemplos(cantidad: int = 6) -> dict:
    filas = [[{"text": ej if len(ej) <= 52 else ej[:49] + "...", "callback_data": f"ej:{i}"}]
             for i, ej in enumerate(ag.EJEMPLOS[:cantidad])]
    return {"inline_keyboard": filas}


def _teclado_kpi() -> dict:
    return {"inline_keyboard": [[
        {"text": cod, "callback_data": f"kpi:{cod}"} for cod in herramientas.CODIGOS_KPI
    ]]}


class BotTelegram:
    def __init__(self, api: ClienteTelegram, estado: EstadoTelegram,
                 permitidos: set[int] | None = None, imprimir=print):
        self.api = api
        self.estado = estado
        self.permitidos = permitidos
        self.imprimir = imprimir

    def _autorizado(self, user_id: int | None) -> bool:
        return self.permitidos is None or (user_id is not None and user_id in self.permitidos)

    def _rechazar_no_autorizado(self, chat_id: int, user_id: int | None) -> None:
        self.api.send_message(
            chat_id,
            f"Acceso restringido. Tu ID de Telegram es <code>{user_id}</code>; agrégalo a "
            f"<code>TELEGRAM_ALLOWED_USERS</code> si corresponde.",
        )

    def procesar_actualizacion(self, update: dict) -> None:
        if "callback_query" in update:
            self._procesar_callback(update["callback_query"])
            return
        msg = update.get("message")
        if not msg:
            return
        chat_id = msg["chat"]["id"]
        user_id = (msg.get("from") or {}).get("id")
        if not self._autorizado(user_id):
            self._rechazar_no_autorizado(chat_id, user_id)
            return

        texto = (msg.get("text") or "").strip()
        if not texto:
            self.api.send_message(chat_id, "Por ahora solo respondo mensajes de texto o comandos (/kpi, /ejemplos, /nueva).")
            return

        if texto.startswith("/"):
            cmd = texto.split()[0].split("@")[0].lower()
            self._procesar_comando(chat_id, user_id, cmd)
            return

        self._responder_pregunta(chat_id, texto)

    def _procesar_callback(self, cb: dict) -> None:
        cb_id = cb["id"]
        msg = cb.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        user_id = (cb.get("from") or {}).get("id")
        if chat_id is None:
            self.api.answer_callback_query(cb_id)
            return
        if not self._autorizado(user_id):
            self.api.answer_callback_query(cb_id, "Acceso restringido.")
            return

        data = cb.get("data", "")
        self.api.answer_callback_query(cb_id)
        if data == "cmd:kpi":
            self._comando_kpi(chat_id)
        elif data.startswith("ej:"):
            try:
                idx = int(data.split(":", 1)[1])
                pregunta = ag.EJEMPLOS[idx]
            except (ValueError, IndexError):
                return
            self.api.send_message(chat_id, f"<i>Pregunta seleccionada:</i> {html.escape(pregunta)}")
            self._responder_pregunta(chat_id, pregunta)
        elif data.startswith("kpi:"):
            cod = data.split(":", 1)[1].upper()
            if cod in herramientas.CODIGOS_KPI:
                pregunta = f"¿Cuánto vale {cod} en el último corte y cumple la meta?"
                self.api.send_message(chat_id, f"<i>Pregunta seleccionada:</i> {html.escape(pregunta)}")
                self._responder_pregunta(chat_id, pregunta)

    def _procesar_comando(self, chat_id: int, user_id: int | None, cmd: str) -> None:
        if cmd in ("/start", "/ayuda", "/help"):
            try:
                c = herramientas.verificar_conexion()
                corte = c["ultimo_corte_con_kpi"] or "sin cortes cargados"
                linea_base = f"Último corte con KPI: <b>{html.escape(str(corte))}</b>"
            except Exception as e:  # noqa: BLE001
                linea_base = f"Sin conexión a la base ({html.escape(type(e).__name__)})"
            teclado = {
                "inline_keyboard": [
                    *_teclado_ejemplos(3)["inline_keyboard"],
                    [{"text": "📊 Ver los 5 KPI (sin cuota)", "callback_data": "cmd:kpi"}],
                ]
            }
            self.api.send_message(
                chat_id,
                "<b>Asistente BI «Farmacias Chile DAR»</b>\n"
                "Respondo consultas sobre los establecimientos farmacéuticos del MINSAL usando las 7 consultas fijas "
                f"de solo lectura sobre <code>bi.*</code>.\n{linea_base} · Modelo <code>{html.escape(self.estado.modelo)}</code>\n\n"
                "Comandos: /kpi · /ejemplos · /nueva · /estado · /mi_id",
                reply_markup=teclado,
            )
        elif cmd == "/kpi":
            self._comando_kpi(chat_id)
        elif cmd == "/ejemplos":
            self.api.send_message(chat_id, "<b>Preguntas sugeridas:</b>", reply_markup=_teclado_ejemplos(6))
        elif cmd == "/nueva":
            self.estado.olvidar(chat_id)
            self.api.send_message(chat_id, "Conversación reiniciada. Puedes hacer una nueva pregunta.")
        elif cmd == "/estado":
            try:
                c = herramientas.verificar_conexion()
                modo = "Demostración (aislada)" if self.estado.demo else "Producción"
                msg = (f"<b>Estado del agente</b>\n"
                       f"• Base: <code>{html.escape(herramientas.destino())}</code> ({modo})\n"
                       f"• Usuario BD: <code>{html.escape(c['usuario'])}</code> "
                       f"({'solo lectura' if c['solo_lectura'] else 'lectura/escritura'})\n"
                       f"• Último corte con KPI: <b>{html.escape(str(c['ultimo_corte_con_kpi'] or 'sin datos'))}</b>\n"
                       f"• Cortes disponibles: {c['cortes']}\n"
                       f"• Modelo: <code>{html.escape(self.estado.modelo)}</code>\n"
                       f"• Tu ID de Telegram: <code>{user_id}</code>")
            except Exception as e:  # noqa: BLE001
                msg = f"No se pudo consultar la base como <code>bi_lector</code>: {html.escape(type(e).__name__)}."
            self.api.send_message(chat_id, msg)
        elif cmd == "/mi_id":
            self.api.send_message(chat_id, f"Tu ID de usuario: <code>{user_id}</code>\nID de este chat: <code>{chat_id}</code>")
        else:
            self.api.send_message(chat_id, "Comando no reconocido. Usa /kpi, /ejemplos, /nueva, /estado o /mi_id.")

    def _comando_kpi(self, chat_id: int) -> None:
        self.api.send_chat_action(chat_id, "upload_photo")
        res = herramientas.ejecutar("consultar_kpi", {})
        if res.es_error:
            self.api.send_message(chat_id, f"No se pudieron consultar los KPI: {html.escape(res.contenido)}")
            return
        datos = json.loads(res.contenido)
        if datos.get("sin_datos"):
            self.api.send_message(chat_id, html.escape(datos.get("mensaje", "Las vistas BI están vacías.")))
            return
        g = graficos.graficar_kpi(datos)
        if g:
            self.api.send_photo(chat_id, g.png, caption=g.caption, nombre="kpi_resumen.png")
        self.api.send_message(chat_id, formatear_resumen_kpi_html(datos), reply_markup=_teclado_kpi())

    def _responder_pregunta(self, chat_id: int, pregunta: str) -> None:
        if len(pregunta) > MAX_PREGUNTA:
            self.api.send_message(chat_id, f"La pregunta supera los {MAX_PREGUNTA} caracteres. Resúmela un poco.")
            return
        agente, candado = self.estado.sesion(chat_id)
        if not candado.acquire(blocking=False):
            self.api.send_message(chat_id, "Ya hay una pregunta en curso en este chat; espera la respuesta.")
            return
        progreso_id: int | None = None
        try:
            self.api.send_chat_action(chat_id, "typing")
            try:
                enviado = self.api.send_message(chat_id, "Interpretando la pregunta…", parse_mode=None)
                progreso_id = enviado.get("message_id")
            except ErrorTelegram:
                progreso_id = None

            def al_consultar(nombre: str, _entrada: dict) -> None:
                self.api.send_chat_action(chat_id, "typing")
                if progreso_id is not None:
                    etiqueta = NOMBRES_HERRAMIENTAS.get(nombre, nombre)
                    self.api.edit_message_text(chat_id, progreso_id, f"Consultando {etiqueta} ({nombre})…")

            def al_esperar(seg: float) -> None:
                if progreso_id is not None:
                    self.api.edit_message_text(chat_id, progreso_id, f"Límite por minuto de Gemini: esperando {round(seg)} s…")

            agente.al_esperar = al_esperar
            turno = agente.preguntar(pregunta, al_consultar=al_consultar)
            if progreso_id is not None:
                self.api.delete_message(chat_id, progreso_id)
                progreso_id = None

            if turno.error:
                self.api.send_message(chat_id, f"⚠️ <b>No se pudo responder:</b> {html.escape(turno.error)}")
            else:
                cuerpo_html = markdown_a_html(turno.texto)
                origen_html = formatear_origen_html(turno, agente.modelo)
                combinado = f"{cuerpo_html}\n\n{origen_html}"
                if len(combinado) <= MAX_MENSAJE:
                    self.api.send_message(chat_id, combinado)
                else:
                    for trozo in partir_mensaje(turno.texto):
                        self.api.send_message(chat_id, markdown_a_html(trozo))
                    self.api.send_message(chat_id, origen_html)

                imagenes = graficos.generar_graficos(turno.datos)
                for idx, g in enumerate(imagenes, 1):
                    self.api.send_chat_action(chat_id, "upload_photo")
                    self.api.send_photo(chat_id, g.png, caption=g.caption, nombre=f"{g.herramienta}_{idx}.png")

            self.imprimir(
                f"  · chat {chat_id}: {'error: ' + turno.error if turno.error else 'respondida'} "
                f"({', '.join(turno.herramientas_usadas) or 'sin consultas'}; {turno.llamadas} llamada(s); "
                f"{turno.segundos:.1f} s)",
                flush=True,
            )
        finally:
            if progreso_id is not None:
                self.api.delete_message(chat_id, progreso_id)
            candado.release()


def ejecutar_polling(bot: BotTelegram, timeout: int = 30) -> None:
    """Bucle principal de long polling con manejo de errores transitorios y concurrencia por chat."""
    offset: int | None = None
    espera_red = 2
    with ThreadPoolExecutor(max_workers=8) as pool:
        while True:
            try:
                updates = bot.api.get_updates(offset=offset, timeout=timeout)
                espera_red = 2
                for up in updates:
                    offset = up["update_id"] + 1
                    pool.submit(bot.procesar_actualizacion, up)
            except ConflictoPolling:
                raise
            except ErrorTelegram as e:
                bot.imprimir(f"  [aviso] {e} — reintentando en {espera_red} s", flush=True)
                time.sleep(espera_red)
                espera_red = min(espera_red * 2, 30)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Bot de Telegram del agente conversacional (E3, desafío opcional).")
    ap.add_argument("--demo", action="store_true", help="usar la base aislada de la demostración (127.0.0.1:5434)")
    ap.add_argument("--modelo", default=ag.MODELO_POR_DEFECTO, help=f"modelo de Gemini (por defecto {ag.MODELO_POR_DEFECTO})")
    ap.add_argument("--esfuerzo", choices=["minimal", "low", "medium", "high"], help="nivel de razonamiento del modelo")
    ap.add_argument("--permitidos", help="IDs numéricos de Telegram autorizados, separados por coma")
    ap.add_argument("--timeout", type=int, default=30, help="segundos de espera en long polling (por defecto 30)")
    args = ap.parse_args()

    try:
        cliente_gemini = ag.crear_cliente()
    except RuntimeError as e:
        print(e)
        return 1

    token = ag.leer_secreto("TELEGRAM_BOT_TOKEN")
    if not token or token.startswith(("cambiar_", "<", "PEGA_")):
        print("Falta TELEGRAM_BOT_TOKEN. Agrégalo en entregables/evaluacion_3/.env (TELEGRAM_BOT_TOKEN=...) "
              "o en PowerShell: $env:TELEGRAM_BOT_TOKEN = \"<token de BotFather>\"")
        return 1

    try:
        permitidos = parsear_permitidos(args.permitidos or ag.leer_secreto("TELEGRAM_ALLOWED_USERS"))
    except ValueError as e:
        print(e)
        return 1

    if args.demo:
        herramientas.usar_base_demo()
    try:
        conexion = herramientas.verificar_conexion()
    except Exception as e:  # noqa: BLE001
        print(f"No se pudo conectar a la base {herramientas.destino()} como bi_lector: {type(e).__name__}. "
              f"Revisa que PostgreSQL (Docker) esté encendido.")
        return 1

    api = ClienteTelegram(token)
    try:
        me = api.get_me()
        try:
            api.set_my_commands(COMANDOS_BOT)
        except ErrorTelegram:
            pass
    except ErrorTelegram as e:
        print(f"No se pudo conectar con la Bot API de Telegram: {e}")
        return 1

    estado = EstadoTelegram(cliente_gemini, modelo=args.modelo, esfuerzo=args.esfuerzo, demo=args.demo)
    bot = BotTelegram(api, estado, permitidos=permitidos)

    print(f"Bot de Telegram @{me.get('username', '?')} iniciado (long polling).")
    print(f"  Base {herramientas.destino()}{' (DEMOSTRACIÓN)' if args.demo else ''}, usuario {conexion['usuario']} "
          f"({'solo lectura' if conexion['solo_lectura'] else 'LECTURA Y ESCRITURA'}), último corte con KPI: "
          f"{conexion['ultimo_corte_con_kpi'] or 'sin cortes (vistas vacías)'}. Modelo {args.modelo}.")
    if permitidos:
        print(f"  Acceso restringido a IDs: {', '.join(str(x) for x in sorted(permitidos))}")
    else:
        print("  [aviso] TELEGRAM_ALLOWED_USERS vacío: cualquier usuario de Telegram puede consultar el bot "
              "(usa /mi_id para obtener tu ID y restringirlo).")
    print("  Deja esta ventana abierta mientras uses el bot; Ctrl+C para cerrarlo.")

    try:
        ejecutar_polling(bot, timeout=args.timeout)
    except KeyboardInterrupt:
        print("\nBot de Telegram detenido.")
    except ConflictoPolling as e:
        print(f"\n[Error] {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
