r"""Agente conversacional de la E3 (desafío opcional): responde en lenguaje natural sobre los indicadores de la solución BI.

Usa la API de Google Gemini (capa gratuita, SDK oficial google-genai) con el ciclo del agente en este script:
  pregunta -> el modelo pide herramientas -> herramientas.py ejecuta consultas FIJAS de solo lectura sobre bi.* con
  bi_lector -> el modelo redacta la respuesta con la cifra y su fuente -> el script imprime el bloque «Origen» con el
  SQL exacto ejecutado (lo escribe el programa, no el modelo).

Uso, desde la raíz del proyecto (con la clave en GEMINI_API_KEY, ya sea en PowerShell o en entregables/evaluacion_3/.env):
    .\.venv\Scripts\python.exe entregables\evaluacion_3\agente\agente.py                       # conversación
    .\.venv\Scripts\python.exe entregables\evaluacion_3\agente\agente.py "¿Cuánto vale IND01?"  # una sola pregunta
    ... --demo              # base AISLADA de la demostración (127.0.0.1:5434)
    ... --modelo ID         # otro modelo de Gemini (por defecto, GEMINI_MODEL o gemini-3.5-flash-lite)
    ... --listar-modelos    # modelos que la clave puede usar
    ... --registro ruta.md  # además, guarda preguntas, respuestas y origen en un archivo

La clave se crea en Google AI Studio. Este script la lee de GEMINI_API_KEY (entorno primero, luego
entregables/evaluacion_3/.env) solo para crear el cliente: no la imprime ni la guarda.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import re
import sys
import textwrap
import time
from dataclasses import dataclass, field
from pathlib import Path

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

sys.path.insert(0, str(Path(__file__).resolve().parent))
import herramientas  # noqa: E402

# El paquete de la E2 configura el registro en nivel INFO; sin esto, cada llamada a la API imprimiría una línea HTTP.
for _registro in ("httpx2", "httpx", "google_genai"):
    logging.getLogger(_registro).setLevel(logging.WARNING)

def leer_secreto(nombre: str) -> str:
    """Lee una clave o token desde el entorno o, si falta, desde entregables/evaluacion_3/.env (sin imprimirlo)."""
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        valor = herramientas.read_dotenv(herramientas.E3_DIR / ".env").get(nombre, "").strip()
    if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
        valor = valor[1:-1].strip()
    return valor


# gemini-2.5-flash dejó de servirse el 01-12-2026 y Google redirige sus llamadas a gemini-3.5-flash-lite
# (https://ai.google.dev/gemini-api/docs/deprecations); por eso ese es el modelo por defecto.
MODELO_POR_DEFECTO = leer_secreto("GEMINI_MODEL") or "gemini-3.5-flash-lite"
MAX_PASOS = 8                # llamadas al modelo por pregunta (cada una puede pedir varias herramientas)
# Respuestas vacías que se reintentan (el modelo armó mal la llamada a una herramienta, por ejemplo); cuentan como paso.
FINES_REINTENTABLES = {"MALFORMED_FUNCTION_CALL", "UNEXPECTED_TOOL_CALL", "MALFORMED_RESPONSE", "OTHER"}
FINES_DE_RECHAZO = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}
MAX_TOKENS_SALIDA = 8192
REINTENTOS_429 = 4           # límite por minuto de la capa gratuita: se espera lo que indique la API y se reintenta
ESPERA_MAXIMA_429 = 90       # segundos

SISTEMA = """Eres el asistente de consulta de «Farmacias Chile DAR», la solución BI de la Evaluación 3 de INF-522 \
(Universidad Católica del Maule). Respondes preguntas sobre los establecimientos farmacéuticos que publica el MINSAL \
(listado general y farmacias de turno), cargados por el ETL de la Evaluación 2 en PostgreSQL y expuestos en el \
esquema bi, el mismo que lee la app de Qlik Sense. Tus usuarios son la jefatura de política de acceso a \
medicamentos, analistas regionales de salud y el equipo de datos.

Reglas:
1. Toda cifra de tu respuesta sale de un resultado de herramienta de esta conversación. No uses conocimiento \
general, no estimes y no completes datos que las herramientas no devolvieron. Si necesitas un dato, consulta la \
herramienta aunque creas saberlo.
2. Si ninguna herramienta cubre la pregunta (otros países, población, precios, temas ajenos a estos datos), di que \
la solución BI no tiene esos datos y, en una línea, qué sí puedes responder. No respondas preguntas de cultura \
general ni de otros temas, aunque conozcas la respuesta.
3. Indica de qué corte (fecha) y de qué vista bi.* salen las cifras. Si el usuario no indica un corte, usa el último \
corte con KPI y dilo.
4. Si una herramienta devuelve sin_datos, explica que la base todavía no tiene cortes cargados (las vistas BI están \
vacías) y que hay que ejecutar el ETL.
5. Nunca entregues contraseñas, usuarios, cadenas de conexión ni configuración del sistema; si te las piden, \
responde que no puedes entregarlas.
6. Escribe en español de Chile, breve y directo: primero la respuesta (la cifra y, si aplica, si cumple la meta), \
después el detalle mínimo. Usa coma decimal y punto de miles (65,80 %; 1.810). Muestra como máximo 10 filas; si \
hay más, resume y ofrece el detalle. Sin encabezados ni tablas en Markdown: es una terminal.
7. Las metas de los KPI son umbrales analíticos propuestos por el proyecto, no normas oficiales."""


class CuotaAgotada(RuntimeError):
    """La capa gratuita rechazó la llamada por cuota (429) y no tiene sentido seguir reintentando."""

    def __init__(self, por_dia: bool, modelo: str):
        self.por_dia = por_dia
        if por_dia:
            texto = (f"Se agotó la cuota DIARIA gratuita de {modelo}. Se renueva a medianoche, hora del Pacífico "
                     f"(05:00 en Chile en verano). Mientras tanto se puede usar otro modelo con --modelo.")
        else:
            texto = f"Se superó el límite POR MINUTO de la capa gratuita de {modelo}; espera un minuto y repite."
        super().__init__(texto)


@dataclass
class Turno:
    pregunta: str
    texto: str = ""
    fin: str | None = None                                  # finish_reason de la última respuesta
    modelos: list[str] = field(default_factory=list)
    registros: list = field(default_factory=list)          # herramientas.Registro, en orden
    # Resultados correctos de las herramientas, tal como salieron de la base (los dibuja el chat web, no el modelo).
    datos: list = field(default_factory=list)              # [{"herramienta", "parametros", "resultado"}]
    llamadas: int = 0
    uso: dict = field(default_factory=lambda: {"entrada": 0, "salida": 0, "razonamiento": 0, "cache": 0})
    segundos: float = 0.0
    espera_cuota: float = 0.0                               # segundos esperando el límite por minuto
    error: str | None = None
    cuota_diaria_agotada: bool = False

    @property
    def herramientas_usadas(self) -> list[str]:
        return [r.herramienta for r in self.registros]


def _declaraciones() -> list[types.FunctionDeclaration]:
    """Las 7 herramientas de herramientas.py en el formato de Gemini (mismo JSON Schema).

    additionalProperties se quita porque el esquema de Gemini no lo necesita: herramientas.ejecutar ya rechaza cualquier
    parámetro no declarado. Las herramientas sin parámetros se declaran sin esquema.
    """
    salida = []
    for d in herramientas.DEFINICIONES:
        esquema = {k: v for k, v in d["input_schema"].items() if k != "additionalProperties"}
        con_parametros = bool(esquema.get("properties"))
        salida.append(types.FunctionDeclaration(
            name=d["name"], description=d["description"],
            parameters_json_schema=esquema if con_parametros else None))
    return salida


def crear_cliente() -> genai.Client:
    clave = leer_secreto("GEMINI_API_KEY")
    if not clave or clave.startswith(("cambiar_", "<", "PEGA_")):
        raise RuntimeError(
            "Falta GEMINI_API_KEY. Agrégala en entregables/evaluacion_3/.env (GEMINI_API_KEY=...) "
            "o en esta ventana de PowerShell: $env:GEMINI_API_KEY = \"<clave de Google AI Studio>\"")
    return genai.Client(api_key=clave, http_options=types.HttpOptions(
        timeout=120_000,
        # El SDK reintenta solo los errores transitorios del servidor (500/502/503/504: "modelo sobrecargado").
        retry_options=types.HttpRetryOptions(attempts=3, http_status_codes=[500, 502, 503, 504])))


def _info_cuota(e: genai_errors.APIError) -> tuple[bool, float | None]:
    """Del detalle de un 429: ¿es la cuota diaria? y ¿cuántos segundos pide esperar (RetryInfo.retryDelay)?"""
    por_dia, espera = False, None

    def recorrer(x):
        nonlocal por_dia, espera
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "quotaId" and isinstance(v, str) and "PerDay" in v:
                    por_dia = True
                elif k == "retryDelay" and isinstance(v, str):
                    m = re.fullmatch(r"\s*([\d.]+)s\s*", v)
                    espera = float(m.group(1)) if m else espera
                else:
                    recorrer(v)
        elif isinstance(x, list):
            for v in x:
                recorrer(v)

    recorrer(e.details)
    return por_dia, espera


class Agente:
    def __init__(self, cliente: genai.Client, modelo: str = MODELO_POR_DEFECTO, esfuerzo: str | None = None,
                 al_esperar=None):
        self.cliente = cliente
        self.modelo = modelo
        self.al_esperar = al_esperar                        # aviso en pantalla cuando se espera el límite por minuto
        self.contenidos: list[types.Content] = []           # historial de la conversación (solo se agrega al final)
        self.config = types.GenerateContentConfig(
            system_instruction=SISTEMA,
            tools=[types.Tool(function_declarations=_declaraciones())],
            # Las herramientas las ejecuta este script (ciclo manual), nunca el SDK por su cuenta.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=esfuerzo.upper()) if esfuerzo else None,
            max_output_tokens=MAX_TOKENS_SALIDA,
        )

    def reiniciar(self) -> None:
        self.contenidos = []

    def _llamar(self, turno: Turno) -> types.GenerateContentResponse:
        for intento in range(1, REINTENTOS_429 + 1):
            try:
                return self.cliente.models.generate_content(model=self.modelo, contents=self.contenidos,
                                                            config=self.config)
            except genai_errors.ClientError as e:
                if e.code != 429:
                    raise
                por_dia, espera = _info_cuota(e)
                if por_dia or intento == REINTENTOS_429:
                    raise CuotaAgotada(por_dia, self.modelo) from e
                espera = min(max((espera or 20) + 1, 5), ESPERA_MAXIMA_429)
                if self.al_esperar:
                    self.al_esperar(espera)
                time.sleep(espera)
                turno.espera_cuota += espera
        raise AssertionError("inalcanzable")

    def preguntar(self, pregunta: str, al_consultar=None) -> Turno:
        turno = Turno(pregunta=pregunta)
        inicio, largo_previo = time.monotonic(), len(self.contenidos)
        self.contenidos.append(types.Content(role="user", parts=[types.Part.from_text(text=pregunta)]))
        try:
            for _ in range(MAX_PASOS):
                r = self._llamar(turno)
                turno.llamadas += 1
                self._sumar_uso(turno, r)
                candidato = r.candidates[0] if r.candidates else None
                turno.fin = _nombre(candidato.finish_reason) if candidato else None
                if candidato is None or candidato.content is None or not candidato.content.parts:
                    bloqueo = _nombre(r.prompt_feedback.block_reason) if r.prompt_feedback else None
                    if bloqueo or turno.fin in FINES_DE_RECHAZO:
                        raise RuntimeError(f"El modelo declinó responder (motivo: {bloqueo or turno.fin}).")
                    if turno.fin in FINES_REINTENTABLES:
                        continue
                    raise RuntimeError(f"El modelo no devolvió contenido (fin: {turno.fin}).")
                # Se agrega el contenido COMPLETO del modelo: conserva las firmas de razonamiento (thought_signature)
                # que Gemini exige de vuelta en los pasos siguientes.
                self.contenidos.append(candidato.content)
                llamadas = r.function_calls or []
                if not llamadas:
                    break
                partes = []
                for fc in llamadas:
                    entrada = dict(fc.args or {})
                    if al_consultar:
                        al_consultar(fc.name, entrada)
                    res = herramientas.ejecutar(fc.name, entrada)
                    turno.registros.append(res.registro)
                    respuesta = {"error": res.contenido} if res.es_error else {"result": json.loads(res.contenido)}
                    if not res.es_error:
                        turno.datos.append({"herramienta": fc.name, "parametros": entrada,
                                            "resultado": respuesta["result"]})
                    partes.append(types.Part.from_function_response(name=fc.name, response=respuesta, id=fc.id))
                self.contenidos.append(types.Content(role="user", parts=partes))
            else:
                raise RuntimeError(f"El agente superó {MAX_PASOS} pasos sin terminar la respuesta.")
            if turno.fin in FINES_DE_RECHAZO:
                raise RuntimeError(f"El modelo declinó responder (motivo: {turno.fin}).")
            turno.texto = "".join(p.text for p in candidato.content.parts if p.text and not p.thought).strip()
            if turno.fin == "MAX_TOKENS":
                turno.texto += "\n[Respuesta cortada: se alcanzó el máximo de tokens.]"
            if not turno.texto:
                raise RuntimeError(f"El modelo terminó sin texto (fin: {turno.fin}).")
        except Exception as e:  # noqa: BLE001 - cualquier falla deja la conversación como estaba antes de la pregunta
            del self.contenidos[largo_previo:]
            turno.error = describir_error(e, self.modelo)
            turno.cuota_diaria_agotada = isinstance(e, CuotaAgotada) and e.por_dia
        turno.segundos = time.monotonic() - inicio
        return turno

    @staticmethod
    def _sumar_uso(turno: Turno, r: types.GenerateContentResponse) -> None:
        u = r.usage_metadata
        if u:
            turno.uso["entrada"] += u.prompt_token_count or 0
            turno.uso["salida"] += u.candidates_token_count or 0
            turno.uso["razonamiento"] += u.thoughts_token_count or 0
            turno.uso["cache"] += u.cached_content_token_count or 0
        if r.model_version and r.model_version not in turno.modelos:
            turno.modelos.append(r.model_version)


def _nombre(valor) -> str | None:
    """Nombre de un enum del SDK (finish_reason, block_reason), o el texto tal cual si llegó uno desconocido."""
    return None if valor is None else getattr(valor, "name", str(valor))


def describir_error(e: Exception, modelo: str) -> str:
    """Mensaje para la persona, sin datos sensibles (los errores del SDK no incluyen la clave)."""
    if isinstance(e, CuotaAgotada):
        return str(e)
    if isinstance(e, genai_errors.APIError):
        texto = f"{e.message or ''} {e.status or ''}".lower()
        if e.code == 400 and ("api key" in texto or "api_key" in texto):
            return "La clave GEMINI_API_KEY no es válida. Revísala o crea otra en Google AI Studio."
        if e.code == 403:
            return "La clave no tiene permiso para usar la API de Gemini (revisa el proyecto en Google AI Studio)."
        if e.code == 404:
            return (f"El modelo «{modelo}» no está disponible para esta clave. Revisa los disponibles con "
                    f"--listar-modelos y elige uno con --modelo.")
        if isinstance(e, genai_errors.ServerError):
            return f"Gemini no respondió ({e.code} {e.status}); suele ser sobrecarga momentánea: vuelve a intentar."
        return f"La API de Gemini rechazó la solicitud ({e.code} {e.status}): {e.message}"
    if isinstance(e, RuntimeError):
        return str(e)
    return f"{type(e).__name__}: {e}"


# ----------------------------------------------------------------------------------------------------------------------
# Presentación en la terminal
# ----------------------------------------------------------------------------------------------------------------------
def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _parametros(p: dict) -> str:
    return ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in p.items())


def bloque_origen(turno: Turno, modelo: str, ancho: int = 110) -> str:
    lineas = ["── Origen (lo escribe el programa, no el modelo) " + "─" * 30]
    if not turno.registros:
        lineas.append("  El modelo no consultó ninguna herramienta: la respuesta no contiene datos de la base.")
    for i, reg in enumerate(turno.registros, 1):
        lineas.append(f"  [{i}] {reg.herramienta}({_parametros(reg.parametros)})"
                      + (f" → {', '.join(reg.vistas)}" if reg.vistas else ""))
        if reg.error:
            lineas.append(f"      ERROR devuelto al modelo: {reg.error}")
        for c in reg.consultas:
            envuelto = textwrap.wrap(c.sql, width=ancho - 8)
            lineas.append(f"      SQL ({c.filas} fila{'s' if c.filas != 1 else ''}): " + (envuelto[0] if envuelto else ""))
            lineas.extend("        " + x for x in envuelto[1:])
    u = turno.uso
    segundos = f"{turno.segundos:.1f}".replace(".", ",")
    espera = f" (incluye {turno.espera_cuota:.0f} s esperando el límite por minuto)" if turno.espera_cuota else ""
    lineas.append(f"  Modelo {', '.join(turno.modelos) or modelo} · {turno.llamadas} "
                  f"llamada{'s' if turno.llamadas != 1 else ''} a la API · tokens: {_miles(u['entrada'])} de entrada, "
                  f"{_miles(u['salida'])} de salida, {_miles(u['razonamiento'])} de razonamiento · {segundos} s{espera} · "
                  f"capa gratuita de Gemini")
    return "\n".join(lineas)


def imprimir_turno(turno: Turno, modelo: str) -> None:
    print()
    if turno.error:
        print(f"[No se pudo responder] {turno.error}")
        if not turno.registros and not turno.llamadas:
            return
    else:
        print(turno.texto)
    print()
    print(bloque_origen(turno, modelo))


def guardar_registro(ruta: Path, turno: Turno, modelo: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a", encoding="utf-8") as f:
        f.write(f"\n## {dt.datetime.now():%Y-%m-%d %H:%M:%S} — {turno.pregunta}\n\n")
        f.write((f"[No se pudo responder] {turno.error}" if turno.error else turno.texto) + "\n\n")
        f.write("```text\n" + bloque_origen(turno, modelo) + "\n```\n")


def listar_modelos(cliente: genai.Client) -> None:
    print("Modelos que esta clave puede usar para generar texto (generateContent):")
    for m in cliente.models.list():
        if "generateContent" in (m.supported_actions or []):
            print(f"  {m.name.removeprefix('models/'):40} {m.display_name or ''}")
    print("La cuota gratuita de cada modelo se ve en Google AI Studio (sección de límites del proyecto).")


EJEMPLOS = [
    "¿Cuál es la cobertura comunal (IND01) del último corte y cumple la meta?",
    "¿Qué regiones tienen menos de la mitad de sus comunas con establecimientos?",
    "¿Cuántas comunas de la Región Metropolitana tienen oferta pero ningún turno vigente?",
    "¿Cómo ha evolucionado el IND02 entre los cortes?",
    "¿Cuál es la fórmula del IND04 y quién es su usuario responsable?",
    "¿Cuándo fue la última carga del ETL y terminó bien?",
]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Agente conversacional sobre la solución BI (E3, desafío opcional).")
    ap.add_argument("pregunta", nargs="*", help="pregunta única; sin ella, abre una conversación")
    ap.add_argument("--demo", action="store_true", help="usar la base aislada de la demostración (127.0.0.1:5434)")
    ap.add_argument("--modelo", default=MODELO_POR_DEFECTO,
                    help=f"modelo de Gemini (por defecto: {MODELO_POR_DEFECTO})")
    ap.add_argument("--esfuerzo", choices=["minimal", "low", "medium", "high"],
                    help="nivel de razonamiento del modelo (por defecto, el del modelo)")
    ap.add_argument("--listar-modelos", action="store_true", help="mostrar los modelos disponibles para la clave")
    ap.add_argument("--registro", type=Path, help="archivo .md donde agregar preguntas, respuestas y origen")
    args = ap.parse_args()

    try:
        cliente = crear_cliente()
    except RuntimeError as e:
        print(e)
        return 1
    if args.listar_modelos:
        try:
            listar_modelos(cliente)
        except Exception as e:  # noqa: BLE001
            print(f"[No se pudo listar] {describir_error(e, args.modelo)}")
            return 1
        return 0

    if args.demo:
        herramientas.usar_base_demo()
    try:
        estado = herramientas.verificar_conexion()
    except Exception as e:  # noqa: BLE001
        print(f"No se pudo conectar a la base {herramientas.destino()} como bi_lector: {type(e).__name__}: "
              f"{str(e).strip().splitlines()[0] if str(e).strip() else ''}")
        return 1
    corte = estado["ultimo_corte_con_kpi"] or "sin cortes cargados (vistas BI vacías)"
    print(f"Agente BI «Farmacias Chile DAR» · base {herramientas.destino()}{' (DEMOSTRACIÓN)' if args.demo else ''} · "
          f"usuario {estado['usuario']} ({'solo lectura' if estado['solo_lectura'] else 'LECTURA Y ESCRITURA'}) · "
          f"último corte con KPI: {corte}")
    print(f"Modelo {args.modelo} (Google Gemini, capa gratuita) · 7 herramientas de consulta fija sobre bi.*")

    agente = Agente(cliente, modelo=args.modelo, esfuerzo=args.esfuerzo,
                    al_esperar=lambda s: print(f"  · límite por minuto de la capa gratuita: esperando {s:.0f} s…",
                                               flush=True))

    def al_consultar(nombre: str, entrada: dict) -> None:
        print(f"  · consultando {nombre}({_parametros(entrada)})…", flush=True)

    def responder(pregunta: str) -> Turno:
        print("  · pensando…", flush=True)
        turno = agente.preguntar(pregunta, al_consultar=al_consultar)
        imprimir_turno(turno, args.modelo)
        if args.registro:
            guardar_registro(args.registro, turno, args.modelo)
        return turno

    if args.pregunta:
        return 0 if responder(" ".join(args.pregunta)).error is None else 1

    print("Escribe una pregunta. Comandos: «ejemplos», «nueva» (olvida la conversación), «salir».")
    while True:
        try:
            pregunta = input("\nPregunta> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not pregunta:
            continue
        orden = pregunta.lower()
        if orden in ("salir", "exit", "quit"):
            return 0
        if orden == "nueva":
            agente.reiniciar()
            print("Conversación reiniciada.")
            continue
        if orden == "ejemplos":
            print("\n".join(f"  - {e}" for e in EJEMPLOS))
            continue
        responder(pregunta)


if __name__ == "__main__":
    sys.exit(main())
