# El modelo: proceso por lotes y API REST

El mismo proceso se puede ejecutar de dos formas: un comando, o una API local para administración. Todo corre en
este equipo; no se envía ningún dato fuera.

## Instalar

```powershell
pip install -r requirements.txt -r modelo/requirements.txt
```

## Entradas

| Entrada | Contenido | ¿Obligatoria? |
|---|---|---|
| Excel de cobranzas | Hoja «Cuotas y pagos», 10 columnas en este orden: Código de cliente, Código de unidad (API), N° de cuota, Fecha esperada de pago, N° de pagos, Fecha del primer pago, Fecha en que se completó, Días hasta el primer pago, Días de atraso (hasta completar), Comentario | Sí |
| GPS | Tabla semanal `.csv` ya procesada, **o** carpeta `gps_raw/<unidad>/<lunes>.json(.gz)` con las respuestas de la API de recorridos | No: sin GPS el modelo usa solo pagos |
| Plantilla | `plantilla_predicciones.csv` con `codigo_cliente,fecha_corte,probabilidad` | No, pero si se usa debe traer exactamente los contratos elegibles |
| Reglas | `config.yaml → reglas`, más un preset opcional de `reglas/` ([CAMBIO_DE_REGLA.md](CAMBIO_DE_REGLA.md)) | Sí |

Columnas de la tabla semanal de GPS: `unidad, semana, puntos, km, odo_ini, odo_fin` (obligatorias) y `horas,
dias_activos, dias_senal, senal, bat_min, pct_exceso, pct_noche, n_desconexion, n_brusco, n_parado_largo`. No se
leen coordenadas ni direcciones.

Desde una tabla ya procesada el GPS queda como **no certificado** y las horas históricas se excluyen del modelo.

## Proceso por lotes

```powershell
python -m modelo.predecir --excel <excel> --gps <tabla_semanal.csv o carpeta gps_raw> --plantilla <plantilla_predicciones.csv> --config config.yaml --salida datos_locales/salidas/<id_regla>/
```

Sin argumentos (`python -m modelo.predecir` o `make predecir`) usa los archivos de `datos_locales/`: el Excel con
«cuotas» y «pagos» en el nombre, `gps/gps_semanal_cache.csv` y el archivo con «plantilla» en el nombre. Con
`--excel` no se toma ningún archivo por defecto, para no mezclar datos reales con otros.

| Opción | Efecto |
|---|---|
| `--regla reglas/<preset>.yaml` | Aplica un cambio de regla sobre `config.yaml` |
| `--sin-plantilla` | La entrega sale con los contratos elegibles, en orden propio |
| `--rapido` | Compara solo la regresión logística y usa menos remuestreos; la entrega no cambia |
| `--descargar` | Baja antes las semanas de GPS que falten en la carpeta indicada con `--gps` |

Al terminar imprime la regla activa, el recall de validación frente a la regla simple, filas, alertas, pruebas de
fuga y tiempo total. Ningún mensaje incluye códigos de clientes. Si una verificación crítica falla, **no se escribe
ninguna salida**. Después:

```powershell
python -m app.importar --desde datos_locales/salidas/<id_regla> --sin-valores
```

```powershell
python -m app.entrega
```

### Probarlo con datos ficticios

```powershell
python -m modelo.sintetico --carpeta datos_locales/sintetico --contratos 492
```

```powershell
python -m modelo.predecir --excel datos_locales/sintetico/ficticio_cuotas_pagos.xlsx --gps datos_locales/sintetico/gps_semanal_ficticio.csv --plantilla datos_locales/sintetico/plantilla_predicciones.csv --salida datos_locales/salidas/ficticio
```

### Descarga del GPS

No se descarga nada salvo con `--descargar`. La clave y la dirección de la API se leen de las variables de entorno
`MILLENNIUM_API_KEY` y `PULSE_API_BASE`; no se escriben en archivos ni en pantalla. La descarga es reanudable y
guarda un formato compacto sin coordenadas. **No volver a descargar toda la API sin autorización.**

## Salidas

| Archivo | Contenido |
|---|---|
| `entrega.csv` | `codigo_cliente,fecha_corte,probabilidad`. Con plantilla conserva su orden, separador, codificación, BOM y fin de línea. Sin redondear |
| `prediccion_por_cuota.csv` | Probabilidad de cada cuota de la ventana |
| `bandeja_cobranzas.csv`, `sorpresas.csv` | Alertas oficiales y lista preventiva, con motivos y acción sugerida |
| `backtest.csv`, `backtest_sorpresas.csv`, `oof_validacion.csv`, `incertidumbre_gps.csv` | Validación temporal |
| `calibracion.csv`, `equidad.csv`, `equidad_noche.csv`, `importancia.csv`, `ajuste_probabilidades.csv` | Revisiones |
| `pruebas_fuga.csv`, `auditoria_final.json` | Pruebas de fuga y estado declarado (candidata no certificada) |

Ninguna salida es una sanción ni una acción automática: las acciones son sugerencias que decide una persona.

## API REST local

El servidor (`python -m app`) escucha solo en `127.0.0.1`. Las tres rutas exigen sesión de **administración** y
quedan en la auditoría.

| Ruta | Qué hace |
|---|---|
| `POST /api/modelo/ejecutar` | Corre el proceso y devuelve el resumen (1–3 minutos; una corrida a la vez) |
| `GET /api/modelo/ultima` | `{"ultima": resumen o null, "en_curso": true/false}` |
| `GET /api/modelo/entrega` | Descarga `entrega.csv` de la última corrida |

Cuerpo de `ejecutar` (todo opcional):

```json
{"regla": "reto-original", "rapido": false, "sin_plantilla": false,
 "excel": {"contenido_base64": "…"}, "gps": {"contenido_base64": "…"}, "plantilla": {"contenido_base64": "…"}}
```

De dónde salen los archivos:

| Situación | Archivos | `origen_archivos` |
|---|---|---|
| Se sube un Excel | Solo los subidos (el GPS y la plantilla, si se suben) | `subidos` |
| Base de demostración | Datos ficticios generados en el momento; nunca los de `datos_locales/` | `ficticios` |
| Base real | Los de `datos_locales/` | `locales` |

Resumen (sin datos de contratos): `regla`, `modelo`, `gps_origen`, `recall_validacion`,
`recall_medio_regla_simple`, `tasa_eventos`, `filas`, `alertas`, `preventivos`, `pruebas_fuga`, `avisos`,
`segundos`, `salida`, `descarga`, `creado`.

| Código | Motivo |
|---|---|
| 401 / 403 | Sin sesión, o rol distinto de administración |
| 404 | Aún no hay entrega |
| 409 | Ya hay una corrida en marcha |
| 422 | Archivo, plantilla o regla no válidos (el mensaje dice cuál) |
| 501 | Faltan las dependencias del modelo |

### Ejemplos con `curl` (datos de demostración)

En Git Bash o Linux (en PowerShell usa `curl.exe` y comillas escapadas). Primero, con la base ficticia:

```bash
python -m app.importar --demo --base datos_locales/ficticio/pulse.db
python -m app --base datos_locales/ficticio/pulse.db --puerto 8001
```

En otra terminal. La clave es la pública de demostración (`config.yaml → demo.clave`):

```bash
CLAVE="$(python -c "from app import cargar_config; print(cargar_config()['demo']['clave'])")"
CSRF="$(curl -s -c cookies.txt -H 'Content-Type: application/json' \
  -d "{\"correo\":\"admin@demo.pulse\",\"clave\":\"$CLAVE\"}" http://127.0.0.1:8001/api/entrar \
  | python -c "import json,sys; print(json.load(sys.stdin)['csrf'])")"

# Ejecutar con datos ficticios
curl -s -b cookies.txt -H 'Content-Type: application/json' -H "X-CSRF: $CSRF" \
  -d '{"rapido": true}' http://127.0.0.1:8001/api/modelo/ejecutar

# Última corrida y descarga de la entrega
curl -s -b cookies.txt http://127.0.0.1:8001/api/modelo/ultima
curl -s -b cookies.txt -o entrega_ficticia.csv http://127.0.0.1:8001/api/modelo/entrega
```

Subiendo archivos (los ficticios generados arriba):

```bash
python - <<'FIN' > corrida.json
import base64, json
carpeta = "datos_locales/sintetico/"
archivos = {"excel": "ficticio_cuotas_pagos.xlsx", "gps": "gps_semanal_ficticio.csv",
            "plantilla": "plantilla_predicciones.csv"}
print(json.dumps({"rapido": True, **{k: {"contenido_base64": base64.b64encode(open(carpeta + v, "rb").read()).decode()}
                                     for k, v in archivos.items()}}))
FIN
curl -s -b cookies.txt -H 'Content-Type: application/json' -H "X-CSRF: $CSRF" \
  --data-binary @corrida.json http://127.0.0.1:8001/api/modelo/ejecutar
```

Para que los archivos subidos pasen la verificación del número de contratos, deben ser 492 (el de la regla) o la
regla debe tener `contratos_esperados: null`.

Borra `cookies.txt`, `corrida.json` y la entrega descargada al terminar.

## Reproducibilidad

`python scripts/verificar_reproduccion.py` (solo en local, con los datos reales) compara el resultado del paquete
con el `entrega.csv` v18.1 de Kaggle: diferencia máxima menor que `1e-9` y las mismas alertas. Versiones usadas:
[modelo/requirements.txt](../modelo/requirements.txt). Diferencias con el cuaderno:
[modelo/README.md](../modelo/README.md).
