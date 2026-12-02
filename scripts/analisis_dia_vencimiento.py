"""Atraso por día de la semana del vencimiento (punto 4 de Millennium). Solo agregados; grupos de 10 o más cuotas.

    python scripts/analisis_dia_vencimiento.py datos_locales/<excel de cuotas y pagos>.xlsx > datos_locales/analisis_dia_vencimiento.txt

El resultado contiene cifras de la cartera real: se guarda en datos_locales/ (fuera de git), nunca en el repositorio.
"""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path.cwd()))
from modelo.pulse.datos import leer_excel

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
d = leer_excel(Path(sys.argv[1]))
corte = pd.Timestamp("2026-11-01")
obs = d[(d.vence + pd.Timedelta(days=7) <= corte) & d.coment.ne("Refinanciada")].copy()
obs["atraso_d"] = (obs.f_completa - obs.vence).dt.days
obs["evento"] = obs.f_completa.isna() | (obs.atraso_d >= 7)
obs["a_tiempo"] = obs.atraso_d.le(0) & obs.f_completa.notna()
obs["dia"] = obs.vence.dt.day_of_week
t = obs.groupby("dia").agg(cuotas=("evento", "size"), contratos=("cli", "nunique"), pct_7mas=("evento", "mean"),
                           pct_a_tiempo=("a_tiempo", "mean"), atraso_mediano=("atraso_d", "median")).reset_index()
t = t[t.cuotas >= 10]
t["dia"] = t.dia.map(dict(enumerate(DIAS)))
pagos = d[d.f_completa.notna()].f_completa.dt.day_of_week.value_counts(normalize=True).sort_index()
pagos.index = [DIAS[i] for i in pagos.index]
# Contratos cuyo vencimiento cae en días con más atraso y que ya tuvieron atrasos: candidatos a mover la fecha.
por_cli = obs.groupby("cli").agg(dia=("dia", lambda s: s.mode().iat[0]), eventos=("evento", "sum"), n=("evento", "size"))
print("Cuotas observables:", len(obs), "| contratos:", obs.cli.nunique(), "| periodo:", obs.vence.min().date(), "a", obs.vence.max().date())
print("Tasa general 7+ días:", round(100 * obs.evento.mean(), 1), "%\n")
print(t.assign(pct_7mas=(100 * t.pct_7mas).round(1), pct_a_tiempo=(100 * t.pct_a_tiempo).round(1)).to_string(index=False))
print("\nDía de la semana en que se completan los pagos (% del total):")
print((100 * pagos).round(1).to_string())
print("\nContratos con 2 o más cuotas en 7+ días:", int((por_cli.eventos >= 2).sum()), "de", len(por_cli))

import numpy as np
rng = np.random.default_rng(42)
g = obs[obs.dia.between(0, 5)].assign(lunes=lambda x: x.dia.eq(0))
clis_l = g[g.lunes].cli.unique(); clis_r = g[~g.lunes].cli.unique()
por = g.groupby(["cli", "lunes"]).evento.agg(["sum", "size"])
def tasa(clis, flag):
    s = por.loc[[(c, flag) for c in clis]]
    return s["sum"].sum() / s["size"].sum()
dif = []
for _ in range(2000):
    dif.append(tasa(rng.choice(clis_r, len(clis_r)), False) - tasa(rng.choice(clis_l, len(clis_l)), True))
lo, hi = np.percentile(dif, [2.5, 97.5])
print(f"\nMartes-sábado menos lunes: {100*(tasa(clis_r, False)-tasa(clis_l, True)):.1f} pp; IC 95 % por contratos: {100*lo:.1f} a {100*hi:.1f} pp")
