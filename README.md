# PULSE AI

Cobranzas preventivas para Millennium · HACK[CIS] UNI 2026, Track Fintech.

El modelo de machine learning se entrena en un notebook de Kaggle. **Este repositorio es el producto**:
importa sus resultados y los convierte en una herramienta para que un gestor acompañe a cada cliente antes
y durante el atraso, y para que un gerente decida con evidencia. Ninguna acción es automática.

## Probarlo con datos ficticios

Requiere Python 3.11 o superior (probado en 3.14). La primera vez:

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt
```

Después, dos comandos:

```powershell
python -m app.importar --demo
```

```powershell
python -m app
```

Abrir <http://127.0.0.1:8000>. La franja **DATOS FICTICIOS** indica que nada es real.
Con `make`: `make demo` y `make run`.

> Si la base ya tiene datos reales, la demo no los pisa. Úsala aparte, agregando
> `--base datos_locales/ficticio/pulse.db` a los dos comandos.

## Importar los datos reales (solo en un equipo autorizado)

Descarga el *Output* del notebook y ordénalo así (todo `datos_locales/` está fuera de git):

```
datos_locales/
├── kaggle/                         los CSV del notebook
├── gps/gps_semanal_cache.csv       opcional: termómetro de trabajo
└── millennium-cuotas-y-pagos-….xlsx  opcional: historial de pagos
```

```powershell
python -m app.importar --desde datos_locales/kaggle
```

El Excel (nombre con "cuotas" y "pagos") y el GPS se toman solos desde esas rutas; también valen
`--excel <ruta>` y `--gps <ruta>`. Con `--sin-valores` los mensajes no citan contenido de los archivos.
Importar de nuevo no duplica nada y conserva gestiones, ajustes y piloto.

| Archivo | Columnas | ¿Obligatorio? |
|---|---|---|
| `entrega.csv` | id_contrato, fecha_corte, probabilidad | Sí |
| `prediccion_por_cuota.csv` | cli, n_cuota, vence, p | Sí |
| `backtest.csv` | corte, modelo, recall_top20, pr_auc, brier, moras | Sí |
| `backtest_sorpresas.csv` | corte, contratos_al_dia, moras, azar, modelo_principal, columnas por modelo | Sí |
| `importancia.csv` | variable, importancia (se reconocen nombres equivalentes) | Sí |
| `bandeja_cobranzas.csv` | id_contrato, riesgo_contrato, nivel, grupo, proxima_cuota, riesgo_proxima, motivo_principal, otros_motivos, meta_de_rescate, riesgo_con_meta, ruta_de_rescate, accion | No |
| `sorpresas.csv` | id_contrato, riesgo_contrato, nivel, proxima_cuota, senal_principal, otras_senales, accion | No |
| `calibracion.csv` | nivel, contratos, riesgo_predicho, mora_real | No |
| Excel, hoja "Cuotas y pagos" | códigos de cliente y unidad, cuota, fechas, pagos y días de atraso (no se lee *Comentario*) | No |
| GPS semanal | unidad, semana, km, horas (otras columnas se descartan) | No |

Para unir el GPS con los contratos suele hacer falta el Excel (relaciona unidad y contrato).

## Qué hace

| Pantalla | Para quién | Qué muestra |
|---|---|---|
| Bandeja | Gestor | "Ya atrasados" y "Sorpresas", nivel, motivo, meta y acción; filtros, orden y modo presentación |
| Ficha | Gestor | Riesgo, ruta de rescate, motivos, historial, trabajo, guion, WhatsApp para copiar, gestiones |
| Panel | Gerente | Indicadores, evidencia del modelo y calculadora de retorno |
| Piloto | Gerente | A/B: PULSE frente al proceso actual |
| Ajustes | Ambos | Montos y supuestos; sin cuota configurada no se muestran soles |

### Capturas (solo datos ficticios; montos de ejemplo)

| | | |
|---|---|---|
| <img src="docs/capturas/1-bandeja-sorpresas.jpg" width="220" alt="Bandeja, pestaña Sorpresas"> | <img src="docs/capturas/2-modo-presentacion.jpg" width="220" alt="Modo presentación con códigos enmascarados"> | <img src="docs/capturas/3-ruta-de-rescate.jpg" width="220" alt="Escalera de la ruta de rescate"> |
| <img src="docs/capturas/4-historial-y-trabajo.jpg" width="220" alt="Historial de pagos y termómetro de trabajo"> | <img src="docs/capturas/5-registrar-gestion.jpg" width="220" alt="Registro de gestión"> | <img src="docs/capturas/6-evidencia.jpg" width="220" alt="Evidencia del modelo"> |
| <img src="docs/capturas/7-calculadora.jpg" width="220" alt="Calculadora de retorno"> | <img src="docs/capturas/8-piloto.jpg" width="220" alt="Piloto A/B"> | |

## En el teléfono

Es una PWA (no hay app nativa) y el servidor solo escucha en `127.0.0.1`. En **Android**, con el teléfono por
cable, depuración USB activada y `adb` instalado:

```powershell
adb reverse tcp:8000 tcp:8000
```

En el teléfono abre `http://localhost:8000` y elige "Instalar app" o "Agregar a pantalla principal".
En iPhone no hay un camino equivalente sin publicar la app, cosa que no hacemos. Al desconectar el cable
la interfaz abre, pero los datos no: nunca se guardan en el teléfono.

## Arquitectura

```
 Notebook de Kaggle (modelo, fuera del repo)
        │  CSV + Excel + GPS semanal
        ▼
 datos_locales/ ──► app.importar ──► SQLite (datos_locales/pulse.db)
                    valida esquema            ▲   │
                                    gestiones │   ▼
 Navegador / PWA  ◄──── HTTP 127.0.0.1 ────► FastAPI
 (HTML, CSS, JS sin build)
        gestiones exportadas (CSV) ──► futuro entrenamiento del modelo
```

```
app/          importar, esquema, excel, demo, bandeja, ficha, gestiones, panel, piloto, ajustes, api
frontend/     index.html, styles.css, js/, manifest.json, sw.js, iconos/
tests/        python -m pytest -q
config.yaml   niveles, guiones, plantillas, supuestos
```

## Privacidad (Ley 29733)

- Los datos viven solo en `datos_locales/`, excluida de git. Un test falla si git versiona `.csv`, `.xlsx`,
  `.db` o `.sqlite`.
- No se guardan coordenadas, nombres, teléfonos ni documentos; los archivos con esas columnas se rechazan
  (en el GPS semanal se descartan). No se lee la columna de comentarios del Excel.
- Las URL usan números internos y las respuestas de la API no se cachean, ni en el teléfono.
- Sin servicios externos: ni CDN, ni analítica, ni envíos de mensajes.
- Sin bloqueo de vehículos ni sanciones. El riesgo es una estimación y decide una persona.
- **La app no tiene usuarios ni contraseñas**: no la expongas en red.
- Al cierre del reto: detén la app y ejecuta `python cleanup.py` (`--simular` para revisar antes). Borra
  también a mano la descarga de Kaggle y el Excel original.

Antes de cada commit: `git status`. Decisiones y pendientes en [DECISIONES.md](DECISIONES.md);
recorrido para la final en [GUION_DEMO.md](GUION_DEMO.md).
