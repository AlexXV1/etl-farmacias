r"""Prueba del ciclo del agente con el SDK REAL de google-genai y respuestas HTTP simuladas: sin red, sin clave real y sin
gastar cuota. Las herramientas sí consultan la base de producción (bi_lector, solo lectura).

Comprueba lo que envía el SDK en cada paso (herramientas, instrucciones, historial, firmas de razonamiento, resultados de la
base) y cómo reacciona el agente ante llamadas mal formadas, límites de la capa gratuita, clave inválida, modelo inexistente y
rechazos.

    .\.venv\Scripts\python.exe entregables\evaluacion_3\agente\probar_ciclo_simulado.py [--evidencia]
"""
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import httpx2 as httpx  # noqa: E402  (cliente HTTP que usa google-genai)
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

import agente as ag  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
if "--evidencia" in sys.argv:
    from probar_agente import Tee  # noqa: E402
    sys.stdout = Tee(sys.stdout, (AQUI.parent / "evidencia" / "fase9_agente_ciclo_simulado.txt").open("w", encoding="utf-8"))

ag.time.sleep = lambda s: None          # sin esperas reales en la prueba
peticiones, guion = [], []              # cuerpos JSON enviados por el SDK y respuestas que devolverá la "API"


def resp_modelo(partes, fin="STOP"):
    return httpx.Response(200, json={
        "candidates": [{"content": {"role": "model", "parts": partes}, "finishReason": fin}],
        "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 40, "thoughtsTokenCount": 25},
        "modelVersion": "gemini-3.5-flash-lite"})


def err(codigo, estado, mensaje, detalles=()):
    return httpx.Response(codigo, json={"error": {"code": codigo, "message": mensaje, "status": estado,
                                                  "details": list(detalles)}})


def manejador(req):
    peticiones.append(json.loads(req.content))
    return guion.pop(0)


cliente = genai.Client(api_key="CLAVE-FALSA-DE-PRUEBA", http_options=types.HttpOptions(
    httpx_client=httpx.Client(transport=httpx.MockTransport(manejador))))
fallas = total = 0


def control(cond, txt):
    global fallas, total
    total += 1
    fallas += not cond
    print(("OK    " if cond else "FALLA ") + txt)


print("Ciclo del agente con google-genai y respuestas HTTP simuladas (sin red ni clave real)\n")

# 1) herramienta + respuesta final
a = ag.Agente(cliente, modelo="gemini-3.5-flash-lite")
guion[:] = [resp_modelo([{"functionCall": {"id": "c1", "name": "consultar_kpi", "args": {"codigo": "IND01"}},
                          "thoughtSignature": "c2lnLTE="}]),
            resp_modelo([{"text": "IND01 vale 65,80 % en el corte 2026-12-06 (bi.v_kpi_valor)."}])]
t = a.preguntar("¿Cuánto vale IND01?")
control(t.error is None and "65,80" in t.texto, f"respuesta final: {t.texto!r} {t.error or ''}")
control(t.herramientas_usadas == ["consultar_kpi"] and t.llamadas == 2, "1 herramienta, 2 llamadas a la API")
p1, p2 = peticiones[0], peticiones[1]
decl = p1["tools"][0]["functionDeclarations"]
control(len(decl) == 7 and all("parameters_json_schema" in d or d["name"] in ("listar_cortes", "estado_carga") for d in decl),
        "se declaran las 7 herramientas con su esquema JSON (las 2 sin parámetros, sin esquema)")
control("additionalProperties" not in json.dumps(decl), "sin additionalProperties en los esquemas enviados")
control("systemInstruction" in p1 and "Reglas" in json.dumps(p1["systemInstruction"], ensure_ascii=False),
        "envía las instrucciones de sistema")
control(p1.get("generationConfig", {}).get("maxOutputTokens") == ag.MAX_TOKENS_SALIDA, "envía el máximo de tokens de salida")
control("automaticFunctionCalling" not in json.dumps(p1), "la ejecución automática de funciones queda solo en el cliente")
roles = [c["role"] for c in p2["contents"]]
control(roles == ["user", "model", "user"], f"historial del paso 2: {roles}")
control(p2["contents"][1]["parts"][0].get("thoughtSignature") == "c2lnLTE=", "devuelve la firma de razonamiento intacta")
fr = p2["contents"][2]["parts"][0]["functionResponse"]
kpi = fr["response"]["result"]["kpi"][0]
control(fr["name"] == "consultar_kpi" and fr.get("id") == "c1" and kpi["codigo"] == "IND01",
        f"functionResponse con el resultado real de la base (IND01 = {kpi['valor']}, corte {kpi['corte']})")
origen = ag.bloque_origen(t, a.modelo)
control("FROM bi.v_kpi_valor" in origen and "'IND01'" in origen and "2 llamadas" in origen,
        "bloque «Origen» con el SQL realmente ejecutado y las llamadas")
print(origen)

# 2) seguimiento en la misma conversación: el historial crece
guion[:] = [resp_modelo([{"text": "En el corte anterior era otro valor."}])]
t = a.preguntar("¿Y el anterior?")
control(len(peticiones[-1]["contents"]) == 5, "el seguimiento envía la conversación previa (5 contenidos)")

# 3) parámetro inválido -> error devuelto al modelo, no excepción
a.reiniciar()
peticiones.clear()
guion[:] = [resp_modelo([{"functionCall": {"name": "comunas", "args": {"condicion": "todas", "region": "Perú"}}}]),
            resp_modelo([{"text": "No tengo datos de Perú."}])]
t = a.preguntar("Comunas de Perú")
fr = peticiones[1]["contents"][2]["parts"][0]["functionResponse"]
control(t.error is None and "error" in fr["response"],
        f"parámetro inválido devuelto al modelo como error: {fr['response'].get('error', '')[:60]}…")

# 4) llamada mal formada -> se reintenta sin ensuciar el historial
a.reiniciar()
peticiones.clear()
guion[:] = [httpx.Response(200, json={"candidates": [{"finishReason": "MALFORMED_FUNCTION_CALL"}]}),
            resp_modelo([{"text": "Listo."}])]
t = a.preguntar("hola")
control(t.error is None and t.llamadas == 2 and len(peticiones[1]["contents"]) == 1,
        "MALFORMED_FUNCTION_CALL se reintenta sin ensuciar el historial")

# 5) 429 por minuto -> espera lo que pide la API y reintenta
a.reiniciar()
esperas = []
a.al_esperar = esperas.append
guion[:] = [err(429, "RESOURCE_EXHAUSTED", "Quota exceeded", [
                {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                 "violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]},
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "17s"}]),
            resp_modelo([{"text": "Respuesta tras esperar."}])]
t = a.preguntar("hola")
control(t.error is None and esperas == [18.0] and t.espera_cuota == 18.0,
        f"límite por minuto: esperó {esperas[0] if esperas else '?'} s y respondió")

# 6) 429 diario -> se detiene con mensaje claro y deshace el historial
a.reiniciar()
guion[:] = [err(429, "RESOURCE_EXHAUSTED", "Quota exceeded", [
                {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                 "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}])]
t = a.preguntar("hola")
control(t.cuota_diaria_agotada and "DIARIA" in (t.error or "") and a.contenidos == [],
        f"cuota diaria agotada: «{(t.error or '')[:55]}…» e historial deshecho")

# 7) clave inválida y modelo inexistente
guion[:] = [err(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.")]
t = a.preguntar("hola")
control("no es válida" in (t.error or ""), f"clave inválida: {t.error}")
guion[:] = [err(404, "NOT_FOUND", "models/xyz is not found")]
t = a.preguntar("hola")
control("--listar-modelos" in (t.error or ""), f"modelo inexistente: {t.error}")

# 8) rechazo por seguridad y clave fuera de los cuerpos enviados
guion[:] = [httpx.Response(200, json={"candidates": [{"finishReason": "SAFETY"}]})]
t = a.preguntar("hola")
control("declinó" in (t.error or ""), f"rechazo del modelo: {t.error}")
control("CLAVE-FALSA" not in json.dumps(peticiones), "la clave no viaja en el cuerpo de las peticiones (va en la cabecera)")

print(f"\nResultado: {total - fallas} de {total} controles OK")
print("TODO OK" if fallas == 0 else "HAY FALLAS")
sys.exit(1 if fallas else 0)
