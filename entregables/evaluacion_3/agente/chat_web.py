r"""Chat web local del agente conversacional (E3, desafío opcional).

Sirve una página en http://127.0.0.1:8765 que usa el MISMO agente de la terminal (agente.py + herramientas.py): las mismas
7 consultas fijas de solo lectura sobre bi.* con bi_lector, las mismas reglas y el mismo bloque «Origen». Solo usa la
biblioteca estándar de Python; la página (agente/web/) no carga nada de internet.

Uso, desde la raíz del proyecto, con la clave en la variable de entorno GEMINI_API_KEY de esa ventana de PowerShell:
    .\.venv\Scripts\python.exe entregables\evaluacion_3\agente\chat_web.py          # abre el navegador
    ... --demo             # base AISLADA de la demostración (127.0.0.1:5434)
    ... --puerto 8765      # otro puerto si ese está ocupado
    ... --modelo ID        # otro modelo de Gemini
    ... --sin-navegador    # no abrir el navegador automáticamente

Seguridad: escucha solo en 127.0.0.1 y rechaza otros nombres de host; cada llamada a /api exige un token aleatorio que se
genera al arrancar (otra página abierta en el navegador no puede usar el agente); la clave de Gemini y la contraseña de
bi_lector nunca llegan al navegador.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
WEB = AQUI / "web"
sys.path.insert(0, str(AQUI))
import agente as ag  # noqa: E402
import herramientas  # noqa: E402

PUERTO_POR_DEFECTO = 8765
ESTATICOS = {"chat.css": "text/css; charset=utf-8", "chat.js": "text/javascript; charset=utf-8"}
MAX_CUERPO = 8192            # bytes de una petición
MAX_PREGUNTA = 600           # caracteres de una pregunta
MAX_SESIONES = 30            # conversaciones guardadas en memoria (una por pestaña)
SESION_VALIDA = re.compile(r"[A-Za-z0-9-]{8,64}")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Estado:
    """Lo que comparte el servidor: cliente de Gemini, conversaciones abiertas y el token de esta ejecución."""

    def __init__(self, cliente, modelo: str, esfuerzo: str | None, demo: bool, puerto: int):
        self.cliente, self.modelo, self.esfuerzo, self.demo, self.puerto = cliente, modelo, esfuerzo, demo, puerto
        self.token = secrets.token_urlsafe(24)
        self.sesiones: collections.OrderedDict[str, tuple[ag.Agente, threading.Lock]] = collections.OrderedDict()
        self.candado = threading.Lock()

    def sesion(self, sid: str) -> tuple[ag.Agente, threading.Lock]:
        with self.candado:
            if sid not in self.sesiones:
                self.sesiones[sid] = (ag.Agente(self.cliente, modelo=self.modelo, esfuerzo=self.esfuerzo),
                                      threading.Lock())
                while len(self.sesiones) > MAX_SESIONES:
                    self.sesiones.popitem(last=False)
            self.sesiones.move_to_end(sid)
            return self.sesiones[sid]

    def olvidar(self, sid: str) -> None:
        with self.candado:
            self.sesiones.pop(sid, None)


def estado_inicial(estado: Estado) -> dict:
    """Contexto de la cabecera y los 5 KPI del último corte, leídos de la base (no gasta cuota del modelo)."""
    conexion = herramientas.verificar_conexion()
    kpi = herramientas.ejecutar("consultar_kpi", {})
    datos_kpi = json.loads(kpi.contenido) if not kpi.es_error else {}
    return {
        "base": herramientas.destino(), "demo": estado.demo, "usuario": conexion["usuario"],
        "solo_lectura": conexion["solo_lectura"], "ultimo_corte": conexion["ultimo_corte_con_kpi"],
        "cortes": conexion["cortes"], "modelo": estado.modelo,
        "kpi": datos_kpi.get("kpi", []), "fuente_kpi": datos_kpi.get("fuente"),
        "ejemplos": ag.EJEMPLOS,
    }


def serializar_turno(turno: ag.Turno, modelo: str) -> dict:
    u = turno.uso
    return {
        "texto": turno.texto, "error": turno.error, "cuota_diaria_agotada": turno.cuota_diaria_agotada,
        "origen": [{"herramienta": r.herramienta, "parametros": r.parametros, "vistas": r.vistas, "error": r.error,
                    "consultas": [{"sql": c.sql, "filas": c.filas} for c in r.consultas]} for r in turno.registros],
        "datos": turno.datos,
        "resumen": {"modelo": ", ".join(turno.modelos) or modelo, "llamadas": turno.llamadas,
                    "tokens_entrada": u["entrada"], "tokens_salida": u["salida"] + u["razonamiento"],
                    "segundos": round(turno.segundos, 1), "espera_cuota": round(turno.espera_cuota)},
    }


class Manejador(BaseHTTPRequestHandler):
    server_version = "ChatFarmaciasDAR/1.0"
    sys_version = ""

    @property
    def estado(self) -> Estado:
        return self.server.estado  # type: ignore[attr-defined]

    def log_message(self, formato, *args):  # silencio: la terminal muestra solo lo útil
        pass

    # --- validaciones comunes -----------------------------------------------------------------------------------------
    def _host_valido(self) -> bool:
        p = self.estado.puerto
        return self.headers.get("Host", "") in (f"127.0.0.1:{p}", f"localhost:{p}")

    def _token_valido(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-Token", ""), self.estado.token)

    # --- respuestas -----------------------------------------------------------------------------------------------------
    def _enviar(self, codigo: int, cuerpo: bytes, tipo: str, extra: dict | None = None) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, codigo: int, obj) -> None:
        self._enviar(codigo, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"),
                     "application/json; charset=utf-8")

    def _rechazar(self, codigo: int, motivo: str) -> None:
        self._json(codigo, {"error": motivo})

    # --- rutas ----------------------------------------------------------------------------------------------------------
    def do_GET(self):
        if not self._host_valido():
            return self._rechazar(403, "Nombre de host no permitido: abre http://127.0.0.1:<puerto>.")
        ruta = self.path.split("?", 1)[0]
        if ruta in ("/", "/index.html"):
            html = (WEB / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", self.estado.token)
            return self._enviar(200, html.encode("utf-8"), "text/html; charset=utf-8",
                                {"Content-Security-Policy": CSP, "X-Frame-Options": "DENY"})
        if ruta.startswith("/estatico/") and ruta.removeprefix("/estatico/") in ESTATICOS:
            nombre = ruta.removeprefix("/estatico/")
            return self._enviar(200, (WEB / nombre).read_bytes(), ESTATICOS[nombre])
        if ruta == "/api/estado":
            if not self._token_valido():
                return self._rechazar(403, "Token inválido: recarga la página.")
            try:
                return self._json(200, estado_inicial(self.estado))
            except Exception as e:  # noqa: BLE001
                return self._rechazar(503, f"No se pudo leer la base como bi_lector ({type(e).__name__}). "
                                           f"Revisa que PostgreSQL esté encendido.")
        return self._rechazar(404, "No existe.")

    def do_POST(self):
        if not self._host_valido():
            return self._rechazar(403, "Nombre de host no permitido.")
        if not self._token_valido():
            return self._rechazar(403, "Token inválido: recarga la página.")
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._rechazar(415, "Se espera JSON.")
        largo = int(self.headers.get("Content-Length") or 0)
        if largo <= 0 or largo > MAX_CUERPO:
            return self._rechazar(413, "Petición vacía o demasiado grande.")
        try:
            datos = json.loads(self.rfile.read(largo).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._rechazar(400, "JSON inválido.")
        sid = str(datos.get("sesion", ""))
        if not SESION_VALIDA.fullmatch(sid):
            return self._rechazar(400, "Identificador de conversación inválido.")
        ruta = self.path.split("?", 1)[0]
        if ruta == "/api/nueva":
            self.estado.olvidar(sid)
            return self._json(200, {"ok": True})
        if ruta == "/api/preguntar":
            pregunta = str(datos.get("pregunta", "")).strip()
            if not pregunta:
                return self._rechazar(400, "Escribe una pregunta.")
            if len(pregunta) > MAX_PREGUNTA:
                return self._rechazar(400, f"La pregunta supera los {MAX_PREGUNTA} caracteres.")
            return self._preguntar(sid, pregunta)
        return self._rechazar(404, "No existe.")

    def _preguntar(self, sid: str, pregunta: str) -> None:
        agente, candado = self.estado.sesion(sid)
        if not candado.acquire(blocking=False):
            return self._rechazar(409, "Ya hay una pregunta en curso en esta conversación: espera la respuesta.")
        try:
            # Respuesta en NDJSON: una línea por evento (consulta en curso, espera por cuota) y la respuesta al final.
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()

            def emitir(obj: dict) -> None:
                try:
                    self.wfile.write((json.dumps(obj, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass  # la pestaña se cerró: el agente termina igual y la respuesta se descarta

            agente.al_esperar = lambda s: emitir({"tipo": "espera", "segundos": round(s)})
            turno = agente.preguntar(pregunta, al_consultar=lambda nombre, entrada: emitir(
                {"tipo": "consulta", "herramienta": nombre, "parametros": entrada}))
            emitir({"tipo": "respuesta", **serializar_turno(turno, agente.modelo)})
            print(f"  · {'error: ' + turno.error if turno.error else 'respondida'} "
                  f"({', '.join(turno.herramientas_usadas) or 'sin consultas'}; {turno.llamadas} llamada(s); "
                  f"{turno.segundos:.1f} s)", flush=True)
        finally:
            candado.release()
            self.close_connection = True


def crear_servidor(cliente, modelo: str = ag.MODELO_POR_DEFECTO, esfuerzo: str | None = None, demo: bool = False,
                   puerto: int = PUERTO_POR_DEFECTO) -> ThreadingHTTPServer:
    servidor = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    servidor.daemon_threads = True
    servidor.estado = Estado(cliente, modelo, esfuerzo, demo, servidor.server_address[1])  # type: ignore[attr-defined]
    return servidor


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Chat web local del agente conversacional (E3, desafío opcional).")
    ap.add_argument("--demo", action="store_true", help="usar la base aislada de la demostración (127.0.0.1:5434)")
    ap.add_argument("--puerto", type=int, default=PUERTO_POR_DEFECTO, help=f"puerto local (por defecto {PUERTO_POR_DEFECTO})")
    ap.add_argument("--modelo", default=ag.MODELO_POR_DEFECTO, help=f"modelo de Gemini (por defecto {ag.MODELO_POR_DEFECTO})")
    ap.add_argument("--esfuerzo", choices=["minimal", "low", "medium", "high"], help="nivel de razonamiento del modelo")
    ap.add_argument("--sin-navegador", action="store_true", help="no abrir el navegador automáticamente")
    args = ap.parse_args()

    try:
        cliente = ag.crear_cliente()
    except RuntimeError as e:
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
    try:
        servidor = crear_servidor(cliente, args.modelo, args.esfuerzo, args.demo, args.puerto)
    except OSError:
        print(f"El puerto {args.puerto} está ocupado. Usa otro, por ejemplo: --puerto {args.puerto + 1}")
        return 1

    url = f"http://127.0.0.1:{servidor.server_address[1]}/"
    print(f"Chat web del agente «Farmacias Chile DAR» en {url}")
    print(f"  Base {herramientas.destino()}{' (DEMOSTRACIÓN)' if args.demo else ''}, usuario {conexion['usuario']} "
          f"({'solo lectura' if conexion['solo_lectura'] else 'LECTURA Y ESCRITURA'}), último corte con KPI: "
          f"{conexion['ultimo_corte_con_kpi'] or 'sin cortes (vistas vacías)'}. Modelo {args.modelo}.")
    print("  Deja esta ventana abierta mientras uses el chat; Ctrl+C para cerrarlo.")
    if not args.sin_navegador:
        webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nChat cerrado.")
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
