# Modelo predictivo (v18.1)

El cuaderno v18.1 vive ahora en este repositorio como el paquete `modelo/pulse/`, con la misma lógica. Se ejecuta
por lotes o desde la API local ([docs/API_MODELO.md](../docs/API_MODELO.md)). El cuaderno original no se versiona:
cada equipo autorizado guarda una copia saneada en `datos_locales/modelo/`.

## Instalar

```powershell
pip install -r requirements.txt -r modelo/requirements.txt
```

## Probar con datos ficticios

```powershell
python -m modelo.sintetico --carpeta datos_locales/sintetico
```

```powershell
python -m modelo.predecir --excel datos_locales/sintetico/ficticio_cuotas_pagos.xlsx --gps datos_locales/sintetico/gps_semanal_ficticio.csv --plantilla datos_locales/sintetico/plantilla_predicciones.csv --config config-ficticio.yaml
```

La segunda orden necesita que `reglas.contratos_esperados` coincida con los contratos generados.

## Módulos

| Módulo | Qué hace | Sección del cuaderno |
|---|---|---|
| `reglas.py` | Lee `config.yaml → reglas` y los ajustes técnicos de `modelo` | 1 |
| `datos.py` | Lee y valida el Excel de cuotas y pagos | 2 |
| `gps.py` | Resumen semanal desde la tabla procesada o los JSON crudos; descarga solo si se pide | 2.1, 4.1, 12 |
| `etiqueta.py` | Etiqueta del evento, también «como se conocía en t» | 3 |
| `variables.py` | Variables de pagos, deriva y GPS usando solo información anterior al corte | 4, 5, 10 |
| `entrenar.py` | Modelos, probabilidad del contrato y recall | 6 |
| `validacion.py` | Validación temporal, Signal Delta, incertidumbre, calibración, preventivos, equidad | 6, 7.2, 10 |
| `rescate.py` | Meta de rescate, bandeja y lista preventiva | 8, 9, 10 |
| `pruebas_fuga.py` | Inyección de futuro y control positivo | 11.0 |
| `salidas.py` | Archivos de salida y `entrega.csv` sobre la plantilla | 7, 11 |

Probabilidad del contrato: `0,03 + 0,92 × (1 − Π(1 − p de cada cuota))`.

## Diferencias con el cuaderno

| Diferencia | Efecto |
|---|---|
| Con plantilla, el cuaderno redondeaba a 6 decimales; el paquete escribe la precisión completa | Ninguno frente a la entrega de Kaggle, que se generó sin plantilla |
| CatBoost solo se usa si está instalado | Faltan sus filas en la comparación de `backtest.csv`; la entrega no lo usa |
| Con otras versiones de scikit-learn cambian ligeramente las filas `hgb` de la comparación | La entrega (regresión logística) se reproduce |
| No se portaron análisis que el cuaderno solo imprimía (comparación observacional de la meta, tamaño del piloto, resumen de calidad del GPS, ejemplos de alertas) | No generaban archivos |
| La descarga del GPS no reparte el trabajo entre varias máquinas | Solo afecta a la descarga |
| La validación omite los cortes sin datos suficientes para entrenar (el cuaderno usaba siempre los últimos tres) | Ninguno con la regla original; con reglas largas permite correr, con aviso |
| Sin GPS, `oof_validacion.csv` incluye la columna `top20_solo_pagos` | La app la necesita para importar |

## Comprobar la reproducción (solo en local, con los datos reales)

```powershell
python scripts/verificar_reproduccion.py
```

Exige una diferencia máxima menor que `1e-9` frente al `entrega.csv` v18.1 y las mismas alertas. Si no coincide,
termina con error; no se ajusta nada para forzar la igualdad.

## Qué se puede afirmar

La aplicación vuelve a comprobar la coherencia de las salidas y muestra las métricas **leídas de los archivos
importados**. Estado y límites en [docs/MODELO.md](../docs/MODELO.md).
