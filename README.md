# PULSE AI

Plataforma de **cobranza preventiva y continuidad contractual** para Millennium · HACK[CIS] UNI 2026, Track
Fintech.

El modelo de machine learning se entrena en un cuaderno de Kaggle. **Este repositorio es el producto**: importa
sus resultados, verifica que sean coherentes y los convierte en una herramienta para acompañar a cada cliente
antes y durante el atraso. Ninguna acción es automática.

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

Abrir <http://127.0.0.1:8000>. La franja **DATOS FICTICIOS** indica que nada es real. Con `make`: `make demo` y
`make run`. Pruebas:

```powershell
python -m pytest -q
```

> Si la base ya tiene datos reales, la demo no los pisa. Úsala aparte, agregando
> `--base datos_locales/ficticio/pulse.db` a los dos comandos.

## El recorrido

**Siguiente caso → evidencia → propuesta → aprobación → gestión → seguimiento**, sin salir de la ficha.

| Sección | Qué hace |
|---|---|
| Hoy | Avance de la semana y siguiente caso a un toque |
| Cartera | Casos con su ranking oficial, filtros y **plan de la semana** (PULSE Optimizer) |
| Copilot | Propuestas por aprobar, aprobadas e historial ([docs/AGENTE.md](docs/AGENTE.md)) |
| Continuidad | PULSE Protect: contratos con deterioro sostenido, por urgencia |
| Impacto | Observado (piloto A/B), evidencia del modelo, Signal Delta y simulación económica |
| Integraciones | ERP ([docs/ERP.md](docs/ERP.md)), estado del modelo importado y ajustes |

### Capturas (solo datos ficticios; montos de ejemplo)

| | | |
|---|---|---|
| <img src="docs/capturas/1-hoy.jpg" width="220" alt="Pantalla Hoy"> | <img src="docs/capturas/2-ficha.jpg" width="220" alt="Ficha del cliente"> | <img src="docs/capturas/3-copilot.jpg" width="220" alt="Propuesta del Copilot"> |
| <img src="docs/capturas/4-escenario.jpg" width="220" alt="Escenario predictivo simulado"> | <img src="docs/capturas/5-seguimiento.jpg" width="220" alt="Seguimiento tras registrar"> | <img src="docs/capturas/6-continuidad.jpg" width="220" alt="Continuidad"> |
| <img src="docs/capturas/7-plan.jpg" width="220" alt="Plan de la semana"> | <img src="docs/capturas/8-signal-delta.jpg" width="220" alt="Aporte del GPS"> | |

<img src="docs/capturas/9-escritorio.jpg" width="680" alt="Escritorio">

## Importar las salidas reales (solo en un equipo autorizado)

Descomprime el *Output* del cuaderno v18.1 dentro de `datos_locales/` (fuera de git):

```
datos_locales/
├── kaggle_v18_1/pulse_v18_1/      los archivos del cuaderno
├── gps/gps_semanal_cache.csv      opcional: termómetro de trabajo
└── millennium-cuotas-y-pagos-….xlsx   opcional: historial de pagos
```

```powershell
python -m app.importar --desde datos_locales/kaggle_v18_1 --sin-valores
```

Se reconoce la subcarpeta y se toman solos el Excel (nombre con "cuotas" y "pagos") y el GPS; también valen
`--excel <ruta>` y `--gps <ruta>`. Reimportar no duplica y conserva gestiones, propuestas, ajustes y piloto.

| Archivo | Columnas | ¿Obligatorio? |
|---|---|---|
| `entrega.csv` | codigo_cliente (o id_contrato), fecha_corte, probabilidad | Sí |
| `prediccion_por_cuota.csv` | cli, n_cuota, vence, p | Sí |
| `backtest.csv` | corte, modelo, recall_top20, pr_auc, brier, moras | Sí |
| `backtest_sorpresas.csv` | corte, contratos_al_dia, moras, azar, modelo_principal | Sí |
| `importancia.csv` | variable, importancia (se reconocen nombres equivalentes) | Sí |
| `bandeja_cobranzas.csv` | id_contrato, riesgo_contrato, nivel, tipo_alerta, grupo, proxima_cuota, riesgo_proxima, motivos, meta y ruta de rescate, accion, caida_sostenida | No |
| `sorpresas.csv` | id_contrato, tipo_alerta, riesgo_contrato, nivel, proxima_cuota, señales, accion | No |
| `calibracion.csv`, `equidad.csv`, `equidad_noche.csv` | ver `app/esquema.py` | No |
| `auditoria_final.json` | versión, modelo, pruebas, estado, origen del GPS | v18 |
| `oof_validacion.csv` | cli, corte, y, probabilidades y marcas del top 20 % (solo se guardan agregados) | v18 |
| `incertidumbre_gps.csv`, `pruebas_fuga.csv` | resultados de las auditorías | v18 |
| Excel, hoja "Cuotas y pagos" | códigos, cuota, fechas, pagos, atraso; del comentario solo si es «Refinanciada» | No |
| GPS semanal | unidad, semana, km, horas, puntos (lo demás se descarta) | No |

### Qué se verifica en v18

Con `auditoria_final.json` que declare v18, si algo no coincide **no se importa nada**: 492 contratos y una sola
fecha de corte; bandeja = top 20 % del ranking oficial; preventivas separadas; probabilidad del contrato igual a
`0,03 + 0,92 × (1 − Π(1 − p de cada cuota))`; cuotas dentro de los 14 días; backtest y recall iguales a los de las
predicciones fuera de muestra; incertidumbre del GPS de la misma corrida; pruebas del cuaderno aprobadas. Con el
Excel, además se informa si la app calcula los mismos eventos que el cuaderno.

El estado `CANDIDATA_NO_CERTIFICADA`, la plantilla no verificada y el GPS sin certificar se muestran en pantalla.

## Entrega oficial

Copia la plantilla de Millennium (CSV o .xlsx, con «plantilla» en el nombre) a `datos_locales/` y ejecuta:

```powershell
python -m app.entrega
```

Crea `datos_locales/ENTREGA_FINAL.csv` cambiando solo la columna de probabilidad y verifica filas, códigos,
vacíos y rango. **Sácalo de ahí antes de ejecutar `cleanup.py`.**

## Reglas del producto

- **Mora** desde el día 1; **evento** que predice el modelo y mide el piloto: 7 o más días. Una cuota
  refinanciada no cuenta como impaga.
- **Importe esperado en mora** = suma de (probabilidad de cada cuota de la ventana × cuota semanal). No es una
  pérdida definitiva. Sin cuota configurada no se muestran soles. La cuota se escribe en Ajustes o en
  `datos_locales/negocio.yaml`:
  ```yaml
  montos:
    cuota_semanal_promedio: 100   # ejemplo ficticio
  ```
- **Escenario predictivo simulado**: base y pasos se refieren a la próxima cuota. No demuestra efecto causal.
- **Aprobación**: propuesta → pendiente → aprobada o rechazada → ejecutada (alguien registra lo hecho). Las
  acciones especiales las aprueba supervisión.
- **Plan**: máximo 40 clientes por ejecutivo y día contando lo ya atendido; promesas vencidas primero; hasta 20 %
  del día reservado a prevención; una promesa vigente no se llama antes de su fecha.
- **Continuidad**: indicador operativo, no probabilidad de terminación.
- **Piloto**: solo los pagos confirmados suman dinero; las promesas nunca.
- Sin bloqueo de vehículos ni sanciones. WhatsApp solo se copia.

## En el teléfono

Es una PWA y el servidor solo escucha en `127.0.0.1`. En **Android**, con cable, depuración USB y `adb`:

```powershell
adb reverse tcp:8000 tcp:8000
```

Abrir `http://localhost:8000` y elegir "Instalar app". En iPhone no hay un camino equivalente sin publicar la app.
La interfaz se revisó en un navegador con tamaño de teléfono; **no se ha probado en un teléfono físico**.

## Arquitectura

```
 Cuaderno de Kaggle (modelo, fuera del repo)
        │  CSV + JSON + Excel + GPS semanal
        ▼
 datos_locales/ ──► app.importar ──► SQLite (datos_locales/pulse.db)
                    valida y audita              ▲   │
                                                 │   ▼
 Navegador / PWA  ◄──── HTTP 127.0.0.1 ────► FastAPI ──► app.agente (herramientas y políticas)
 (HTML, CSS, JS sin build)                           └──► modelo de lenguaje opcional (solo datos ficticios)
```

```
app/        importar, auditoria, eventos, bandeja, ficha, gestiones, propuestas, continuidad, plan, panel,
            piloto, erp, usuarios, agente/
frontend/   index.html, styles.css, js/, manifest.json, sw.js, iconos/
tests/      python -m pytest -q
config.yaml niveles, políticas, usuarios de demo, guiones, supuestos
```

## Privacidad (Ley 29733)

- Los datos viven solo en `datos_locales/`, excluida de git. Un test falla si git versiona datos.
- No se guardan coordenadas, nombres, teléfonos ni documentos; los archivos con esas columnas se rechazan.
- Las URL usan números internos y las respuestas de la API no se cachean.
- Sin LLM por defecto. Si se configura uno, **solo funciona con datos ficticios** y no recibe códigos de cliente.
- **Sin autenticación real**: los usuarios son de demostración ([docs/SEGURIDAD.md](docs/SEGURIDAD.md)).
- Al cierre del reto: detén la app y ejecuta `python cleanup.py` (`--simular` para revisar). Borra también a mano
  las descargas del cuaderno y el Excel original.

## Límites conocidos

- El modo con modelo de lenguaje no se ha probado con un modelo real.
- El piloto aún no tiene resultados: necesita semanas de datos posteriores a la asignación.
- No hay etiqueta confiable de terminación de contratos: la continuidad no se mide.
- El aporte del GPS se muestra con su incertidumbre; revisarla antes de afirmar que mejora el modelo.

Decisiones en [DECISIONES.md](DECISIONES.md) · recorrido para la final en [GUION_DEMO.md](GUION_DEMO.md) ·
licencia [MIT](LICENSE).
