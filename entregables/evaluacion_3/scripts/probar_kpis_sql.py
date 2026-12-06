"""Prueba B de la Fase 5: recalcula los 5 KPI con su consulta SQL de verificación y los compara con el valor oficial.

Para cada corte y cada KPI:
  1. Ejecuta la «Consulta SQL de verificación» de su ficha (bi.v_kpi_ficha.sql_verificacion, escrita en la E3 a partir
     de la fórmula documentada) directamente sobre las tablas de la E2 (mart / dw).
  2. Calcula numerador / denominador × 100 y lo compara con lo que lee Qlik en bi.v_kpi_valor (= mart.indicador_valor).
  3. Comprueba la regla de la meta (cumple_meta) y la unidad.

Como las consultas leen tablas de la E2, corren con el rol de aplicación de la E2 (el mismo del ETL), en una transacción
de SOLO LECTURA: no modifican nada. No imprime credenciales.

    .\\.venv\\Scripts\\python.exe entregables\\evaluacion_3\\scripts\\probar_kpis_sql.py
"""
from __future__ import annotations

import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

E3_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(E3_DIR.parents[1]))

from src.database.connection import params_from_env  # noqa: E402


def redondear(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    fallas = 0

    def check(ok: bool, texto: str) -> None:
        nonlocal fallas
        fallas += not ok
        print(("  [OK]    " if ok else "  [FALLA] ") + texto)

    db = params_from_env()
    print(f"Base: {db!r} (transacción de solo lectura)")
    with db.connect() as conn:
        conn.read_only = True
        fichas = dict(conn.execute("SELECT codigo, sql_verificacion FROM bi.v_kpi_ficha ORDER BY codigo").fetchall())
        oficiales = conn.execute(
            """SELECT k.fecha_id, c.etiqueta_corte, k.codigo, k.numerador, k.denominador, k.valor, k.meta_valor,
                      k.sentido_meta, k.cumple_meta, k.unidad, k.region_minima
               FROM bi.v_kpi_valor k JOIN bi.v_corte c USING (fecha_id) ORDER BY k.fecha_id, k.codigo""").fetchall()
        corta = dict(conn.execute("SELECT region, region_corta FROM bi.v_region").fetchall())  # mart usa el nombre largo
        check(len(fichas) == 5, f"las fichas traen {len(fichas)} consultas de verificación (IND01–IND05)")
        if not oficiales:
            print("  (sin KPI calculados: nada que comparar)")
        corte_previo = None
        for fecha_id, etiqueta, codigo, num, den, valor, meta, sentido, cumple, unidad, region_min in oficiales:
            if etiqueta != corte_previo:
                print(f"\nCorte {etiqueta}")
                corte_previo = etiqueta
            fila = conn.execute(fichas[codigo].rstrip().rstrip(";").replace(":fid", "%s"), (fecha_id,)).fetchone()
            if codigo == "IND03":
                region, n, d = fila
            else:
                region, (n, d) = None, fila
            recalculado = redondear(Decimal(n) * 100 / Decimal(d)) if d else None
            iguales = (int(n or 0), int(d or 0)) == (int(num or 0), int(den or 0)) and recalculado == valor
            detalle = f"SQL {n}/{d} = {recalculado} · oficial {num}/{den} = {valor}"
            if codigo == "IND03":
                iguales = iguales and corta.get(region, region) == region_min
                detalle += f" · región {region} / {region_min}"
            regla = (valor >= meta) if sentido == "≥" else (valor <= meta)
            check(iguales, f"{codigo}: fórmula de la ficha = valor oficial ({detalle})")
            check(int(cumple) == int(regla) and unidad == "%",
                  f"{codigo}: estado de la meta coherente (valor {valor} {sentido} {meta} → cumple={cumple}; unidad {unidad})")

    print(f"\nResultado: {'TODO OK' if fallas == 0 else f'{fallas} FALLA(S)'}")
    return 0 if fallas == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
