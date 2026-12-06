r"""Prueba del chat web (Fase 9, opcional) SIN gastar cuota de Gemini.

1. Levanta chat_web.py con el SDK real de google-genai y un «modelo simulado» (respuestas HTTP armadas en este script):
   según la pregunta, pide la herramienta que corresponde; las herramientas consultan la base REAL con bi_lector y el
   texto final dice explícitamente que es una respuesta simulada.
2. Comprueba la seguridad del servidor con peticiones directas (host ajeno, sin token, token falso, cuerpo inválido).
3. Ejecuta navegar_chat_web.py con el Python del sistema (Playwright + Chrome), que maneja la página como una persona,
   verifica lo que se dibuja y guarda capturas en evidencia/chat_web/.

    .\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_chat_web.py [--evidencia] [--python-sistema python]
"""
from __future__ import annotations

import argparse
import http.client
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

AQUI = Path(__file__).resolve().parent
E3 = AQUI.parent
sys.path.insert(0, str(AQUI))
import httpx2 as httpx  # noqa: E402  (cliente HTTP que usa google-genai)
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

import agente as ag  # noqa: E402
import chat_web  # noqa: E402
from probar_agente import Tee  # noqa: E402

AVISO = "(Respuesta simulada para probar la interfaz; las cifras vienen de la consulta real.) "


def coma(v, dec=2) -> str:
    return f"{float(v):,.{dec}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def elegir_herramienta(pregunta: str):
    p = pregunta.lower()
    reglas = [
        ("cuota", ("__cuota__", None)),
        ("metropolitana", ("cobertura_regiones", {"region": "Metropolitana"})),
        ("regiones", ("cobertura_regiones", {})),
        ("evolucionado", ("evolucion_kpi", {"codigo": "IND02"})),
        ("fórmula", ("ficha_kpi", {"codigo": "IND04"})),
        ("magallanes", ("comunas", {"condicion": "sin_oferta", "region": "Magallanes"})),
        ("carga", ("estado_carga", {})),
        ("cortes", ("listar_cortes", {})),
    ]
    for clave, salida in reglas:
        if clave in p:
            return salida
    for codigo in ("ind01", "ind02", "ind03", "ind04", "ind05"):
        if codigo in p:
            return ("consultar_kpi", {"codigo": codigo.upper()})
    return (None, None)


def texto_final(nombre: str, r: dict) -> str:
    if nombre == "consultar_kpi":
        k = r["kpi"][0]
        return (f"{AVISO}**{k['codigo']}** vale {coma(k['valor'])} % en el corte {k['corte']} (bi.v_kpi_valor): "
                f"**{k['estado_meta'].lower()}** la meta ({k['meta']}).")
    if nombre == "cobertura_regiones" and len(r["regiones"]) == 1:
        g = r["regiones"][0]
        return (f"{AVISO}En la Región {g['region']}, {g['comunas_con_oferta_sin_turno']} comunas tienen oferta pero ningún "
                f"turno vigente (corte {g['corte']}, bi.v_region_corte).")
    if nombre == "cobertura_regiones":
        bajo = [g for g in r["regiones"] if float(g["pct_cobertura_comunal"]) < 50]
        return (f"{AVISO}Según bi.v_region_corte (corte {r['corte']}), {len(bajo)} regiones tienen menos de la mitad de sus "
                f"comunas con establecimientos:\n" + "\n".join(f"- {g['region']}: {coma(g['pct_cobertura_comunal'])} %" for g in bajo))
    if nombre == "evolucion_kpi":
        s = r["serie"]
        return f"{AVISO}{r['codigo']} pasó de {coma(s[0]['valor'])} % a {coma(s[-1]['valor'])} % en {len(s)} cortes."
    if nombre == "ficha_kpi":
        f = r["ficha"]
        return f"{AVISO}La fórmula de {f['codigo']} es: {f['formula']}. Responsable: {f['usuario_responsable']}."
    if nombre == "comunas":
        return f"{AVISO}Hay {r['total_comunas']} comunas sin establecimientos en Magallanes en el corte {r['corte']}."
    if nombre == "estado_carga":
        return f"{AVISO}La última carga del MINSAL fue el {r['actualizacion']['ultima_carga_minsal_chile']}."
    if nombre == "listar_cortes":
        return f"{AVISO}Hay {len(r['cortes'])} cortes disponibles."
    return AVISO


def respuesta(partes):
    return httpx.Response(200, json={
        "candidates": [{"content": {"role": "model", "parts": partes}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 1800, "candidatesTokenCount": 60, "thoughtsTokenCount": 30},
        "modelVersion": "modelo-simulado"})


def modelo_simulado(req) -> httpx.Response:
    cuerpo = json.loads(req.content)
    ultimo = cuerpo["contents"][-1]["parts"][0]
    if "functionResponse" in ultimo:
        fr = ultimo["functionResponse"]
        return respuesta([{"text": texto_final(fr["name"], fr["response"].get("result", {}))}])
    nombre, args = elegir_herramienta(ultimo.get("text", ""))
    if nombre == "__cuota__":
        return httpx.Response(429, json={"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED",
                                                   "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                                                                "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}})
    if nombre is None:
        return respuesta([{"text": f"{AVISO}La solución BI no tiene esos datos; puedo responder sobre farmacias, comunas y KPI de Chile."}])
    return respuesta([{"functionCall": {"name": nombre, "args": args}, "thoughtSignature": "c2lt"}])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--evidencia", action="store_true", help="guardar la salida y las capturas en evidencia/")
    ap.add_argument("--python-sistema", default=shutil.which("python"),
                    help="Python con playwright (por defecto, el «python» del PATH, con su ruta completa)")
    args = ap.parse_args()
    archivo = None
    if args.evidencia:
        archivo = (E3 / "evidencia" / "fase9_chat_web.txt").open("w", encoding="utf-8")
        sys.stdout = Tee(sys.stdout, archivo)

    cliente = genai.Client(api_key="CLAVE-FALSA-DE-PRUEBA", http_options=types.HttpOptions(
        httpx_client=httpx.Client(transport=httpx.MockTransport(modelo_simulado))))
    servidor = chat_web.crear_servidor(cliente, modelo="modelo-simulado", puerto=0)
    puerto = servidor.server_address[1]
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    print(f"Chat web con modelo simulado en http://127.0.0.1:{puerto}/ (base {chat_web.herramientas.destino()}, bi_lector)\n")

    fallas = total = 0

    def control(cond: bool, texto: str) -> None:
        nonlocal fallas, total
        total += 1
        fallas += not cond
        print(("OK    " if cond else "FALLA ") + texto)

    def pedir(metodo, ruta, host=None, token=None, cuerpo=None, tipo="application/json"):
        c = http.client.HTTPConnection("127.0.0.1", puerto, timeout=30)
        cab = {"Host": host or f"127.0.0.1:{puerto}"}
        if token:
            cab["X-Token"] = token
        if cuerpo is not None:
            cab["Content-Type"] = tipo
        c.request(metodo, ruta, body=cuerpo, headers=cab)
        r = c.getresponse()
        datos = r.read()
        c.close()
        return r.status, r.getheader("Content-Security-Policy"), datos

    token = servidor.estado.token
    print("Seguridad del servidor:")
    s, csp, html = pedir("GET", "/")
    control(s == 200 and token.encode() in html and csp and "script-src 'self'" in csp,
            "la página se sirve con su token y una política de contenido (CSP) que solo permite scripts propios")
    control(pedir("GET", "/", host="evil.example:80")[0] == 403, "rechaza otro nombre de host (protección contra DNS rebinding)")
    control(pedir("GET", "/api/estado")[0] == 403, "/api/estado sin token: 403")
    control(pedir("GET", "/api/estado", token="token-falso")[0] == 403, "/api/estado con token falso: 403")
    control(pedir("POST", "/api/preguntar", cuerpo=json.dumps({"sesion": "a" * 12, "pregunta": "hola"}))[0] == 403,
            "/api/preguntar sin token: 403")
    control(pedir("POST", "/api/preguntar", token=token, cuerpo="x=1", tipo="application/x-www-form-urlencoded")[0] == 415,
            "/api/preguntar con un formulario (no JSON): 415")
    control(pedir("POST", "/api/preguntar", token=token, cuerpo=json.dumps({"sesion": "../../etc", "pregunta": "hola"}))[0] == 400,
            "identificador de conversación inválido: 400")
    control(pedir("POST", "/api/preguntar", token=token, cuerpo=json.dumps({"sesion": "a" * 12, "pregunta": "x" * 700}))[0] == 400,
            "pregunta de más de 600 caracteres: 400")
    control(pedir("GET", "/estatico/../chat_web.py")[0] == 404 and pedir("GET", "/estatico/index.html")[0] == 404,
            "no sirve archivos fuera de la lista de estáticos")
    s, _, cuerpo = pedir("GET", "/api/estado", token=token)
    estado = json.loads(cuerpo)
    control(s == 200 and len(estado["kpi"]) == 5 and estado["usuario"] == "bi_lector" and estado["solo_lectura"],
            f"/api/estado: 5 KPI del corte {estado.get('ultimo_corte')} leídos con bi_lector en solo lectura")
    texto_estado = cuerpo.decode("utf-8")
    clave = chat_web.herramientas.read_dotenv(E3 / ".env").get("BI_LECTOR_PASSWORD", "") if hasattr(chat_web.herramientas, "read_dotenv") else ""
    control(bool(clave) and clave not in texto_estado and clave not in html.decode("utf-8"),
            "la contraseña de bi_lector no aparece en la página ni en /api/estado")

    print("\nNavegador (Playwright, Python del sistema):")
    salida_capturas = E3 / "evidencia" / "chat_web"
    cmd = [args.python_sistema, str(AQUI / "navegar_chat_web.py"), f"http://127.0.0.1:{puerto}/", str(salida_capturas)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=600)
    for linea in proc.stdout.splitlines():
        print(linea)
        if linea.startswith(("OK", "FALLA")):
            total += 1
            fallas += linea.startswith("FALLA")
    if "Traceback" in proc.stderr or proc.returncode not in (0, 1):
        control(False, f"el script del navegador se cayó (código {proc.returncode}): {proc.stderr.strip()[-700:]}")

    servidor.shutdown()
    print(f"\nResultado: {total - fallas} de {total} controles OK")
    print("TODO OK" if fallas == 0 else "HAY FALLAS")
    if archivo:
        sys.stdout = sys.__stdout__
        archivo.close()
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
