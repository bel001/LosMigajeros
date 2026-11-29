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
├── kaggle_v17/                     los CSV del notebook
│   └── data/gps_semanal_cache.csv  opcional: termómetro de trabajo
└── millennium-cuotas-y-pagos-….xlsx  opcional: historial de pagos
```

```powershell
python -m app.importar --desde datos_locales/kaggle_v17 --excel datos_locales/<excel de cuotas>.xlsx
```

El Excel (nombre con "cuotas" y "pagos") y el GPS también se toman solos desde esas rutas; también valen
`--excel <ruta>` y `--gps <ruta>`. Con `--sin-valores` los mensajes no citan contenido de los archivos.
Importar de nuevo no duplica nada y conserva gestiones, ajustes y piloto.

| Archivo | Columnas | ¿Obligatorio? |
|---|---|---|
| `entrega.csv` | codigo_cliente (o id_contrato), fecha_corte, probabilidad | Sí |
| `prediccion_por_cuota.csv` | cli, n_cuota, vence, p | Sí |
| `backtest.csv` | corte, modelo, recall_top20, pr_auc, brier, moras | Sí |
| `backtest_sorpresas.csv` | corte, contratos_al_dia, moras, azar, modelo_principal, columnas por modelo | Sí |
| `importancia.csv` | variable, importancia (se reconocen nombres equivalentes) | Sí |
| `bandeja_cobranzas.csv` | id_contrato, riesgo_contrato, nivel, grupo, proxima_cuota, riesgo_proxima, motivo_principal, otros_motivos, meta_de_rescate, riesgo_con_meta, ruta_de_rescate, accion, caida_sostenida (Sí/No, opcional) | No |
| `sorpresas.csv` | id_contrato, riesgo_contrato, nivel, proxima_cuota, senal_principal, otras_senales, accion | No |
| `calibracion.csv` | nivel, contratos, riesgo_predicho, mora_real | No |
| `equidad.csv` | grupo, n, mora_real, alertados, recall, precision | No |
| `equidad_noche.csv` | pct_noche_ult, mora_real, alertados, riesgo_medio | No |
| Excel, hoja "Cuotas y pagos" | códigos de cliente y unidad, cuota, fechas, pagos y días de atraso (no se lee *Comentario*) | No |
| GPS semanal | unidad, semana, km, horas (otras columnas se descartan) | No |

Para unir el GPS con los contratos suele hacer falta el Excel (relaciona unidad y contrato).

## Entrega oficial

Copia la plantilla de Millennium (CSV o .xlsx, con «plantilla» en el nombre) a `datos_locales/` y ejecuta:

```powershell
python -m app.entrega
```

Crea `datos_locales/ENTREGA_FINAL.csv` cambiando solo la columna de probabilidad, y verifica filas (492),
códigos, celdas vacías y rango. **Sácalo de ahí antes de ejecutar `cleanup.py`.**

## Reglas del negocio

- **Mora** desde el día 1; **evento** que predice el modelo y mide el piloto: 7 o más días.
- **Pérdida esperada** = probabilidad × 2 cuotas × cuota semanal. La cuota se escribe en Ajustes, o en un archivo
  local `datos_locales/negocio.yaml` que no va a git:
  ```yaml
  montos:
    cuota_semanal_promedio: 100   # ejemplo ficticio
  cuota_rango: [90, 110]
  ```
- **Sorpresas**: contacto 2 a 3 días antes del vencimiento (hoy se recuerda el día anterior).
- Manejar de noche es normal en este rubro: nunca aparece como motivo.
- **Caída sostenida**: va primero en el Plan del lunes; reprogramar o pagar en partes solo con revisión de un
  supervisor.
- Ninguna pantalla propone sanciones; los textos importados que lo hagan se reemplazan.

## Qué hace

El recorrido del gestor: **Hoy → siguiente caso → guion → registrar (3 toques) → siguiente**.

| Pantalla | Para quién | Qué muestra |
|---|---|---|
| Hoy | Gestor | Avance de la semana, siguiente caso a un toque y atajos a lo urgente |
| Plan del lunes | Gestor | Reparto por día y ejecutivo (40 clientes por día), sorpresas 2 a 3 días antes de vencer |
| Bandeja | Gestor | "Ya atrasados" y "Sorpresas", nivel, motivo, meta y acción; filtros, orden y modo presentación |
| Ficha | Gestor | Riesgo, ruta de rescate, motivos, historial, trabajo, guion, WhatsApp para copiar, gestiones |
| Panel | Gerente | Indicadores, evidencia del modelo y calculadora de retorno |
| Piloto | Gerente | A/B: PULSE frente al proceso actual |
| Ajustes | Ambos | Montos, capacidad y **Conectar con ERP** ([docs/ERP.md](docs/ERP.md)); sin cuota no se muestran soles |

### Capturas (solo datos ficticios; montos de ejemplo)

| | | |
|---|---|---|
| <img src="docs/capturas/1-hoy.jpg" width="220" alt="Pantalla Hoy"> | <img src="docs/capturas/2-ficha.jpg" width="220" alt="Ficha del cliente"> | <img src="docs/capturas/3-ruta-de-rescate.jpg" width="220" alt="Ruta de rescate"> |
| <img src="docs/capturas/4-registrar.jpg" width="220" alt="Registrar una gestión"> | <img src="docs/capturas/5-bandeja.jpg" width="220" alt="Bandeja"> | <img src="docs/capturas/6-plan.jpg" width="220" alt="Plan del lunes"> |
| <img src="docs/capturas/7-evidencia.jpg" width="220" alt="Evidencia del modelo"> | | |

<img src="docs/capturas/8-escritorio.jpg" width="680" alt="Escritorio en tema oscuro">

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
app/          importar, esquema, excel, demo, bandeja, ficha, gestiones, plan, panel, piloto, erp, ajustes, api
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
- **Modo sin LLM**: la app no llama a ningún modelo de lenguaje. Un agente con LLM externo solo puede usarse con
  datos ficticios o con códigos enmascarados.
- Sin bloqueo de vehículos ni sanciones. El riesgo es una estimación y decide una persona.
- **La app no tiene usuarios ni contraseñas**: no la expongas en red.
- Al cierre del reto: detén la app y ejecuta `python cleanup.py` (`--simular` para revisar antes). Borra
  también a mano la descarga de Kaggle y el Excel original.

Antes de cada commit: `git status`. Decisiones y pendientes en [DECISIONES.md](DECISIONES.md);
recorrido para la final en [GUION_DEMO.md](GUION_DEMO.md).
