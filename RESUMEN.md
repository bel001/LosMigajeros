# Resumen del proyecto — Alerta temprana de atrasos (leasing de vehículos)

> Los números sintéticos de este documento describen el prototipo original.
> Para la integración actual de Kaggle, los dos entregables de Millennium y el
> cambio a 702 cuotas, ver [docs/RETO_MILLENNIUM.md](docs/RETO_MILLENNIUM.md).

## ¿Qué hace?

Anticipa, usando telemetría GPS e historial de pagos, qué contratos pasarán a tener **7 o más días de atraso en las próximas 2 semanas**, y qué debe hacer cobranzas con cada caso.

Los datos incluidos son **sintéticos** (no son evidencia real).

## Arquitectura

```
Navegador (HTML/CSS/JS) ↔ FastAPI ↔ SQLite ← Pipeline de ML (Python)
```

- **Pipeline de ML** (`pipeline/`, `run_pipeline.py`): genera datos sintéticos, construye features con corte temporal, etiqueta, valida con rolling origin y puntuación del corte actual.
- **Backend** (`backend/`, FastAPI): expone `/api/resumen`, `/api/metricas`, `/api/alertas`, `/api/contrato/{id}`.
- **Frontend** (`frontend/`, HTML/CSS/JS): resumen en `/`, tablero en `/dashboard.html` con filtros por riesgo y segmento, detalle por contrato y semanas "s/d".

## Resultados principales (datos sintéticos)

Recall@20% en 16 cortes, 55 positivos evaluados (azar ≈ 20%):

| Modelo | Algoritmo | Recall media | ± desv | Global | PR-AUC |
|---|---|---|---|---|---|
| Pagos + GPS | lightgbm | 60.8% | 29.6 | 67.3% | 0.214 |
| Solo pagos | lightgbm | 54.4% | 29.9 | 56.4% | 0.093 |
| Solo GPS | lightgbm | 43.1% | 33.2 | 49.1% | 0.202 |
| Pagos + GPS | logística | 69.1% | 29.0 | 72.7% | 0.265 |
| Solo pagos | logística | 55.7% | 26.6 | 58.2% | 0.091 |
| Solo GPS | logística | 44.1% | 37.9 | 50.9% | 0.251 |
| Reglas simples | reglas | 54.3% | 25.7 | 53.9% | 0.108 |

Comparación Pagos+GPS vs solo pagos (logística, principal): +13.3 pp, IC 95% [-1.9, +29.3] → evidencia insuficiente (intervalo cruza cero).

Corte actual 2026-11-16: 143 contratos evaluados, 29 alertas para revisión humana.

## Cómo correr

```bash
python -m venv .venv
source .venv/bin/activate   # Linux/macOS
pip install -r requirements.txt
python run_pipeline.py
uvicorn backend.main:app
```

Abrir http://127.0.0.1:8000 (resumen) y http://127.0.0.1:8000/dashboard.html (tablero).
Tests: `python -m pytest -q`.
