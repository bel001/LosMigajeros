# PULSE AI

**Inteligencia de cobranza preventiva y continuidad contractual.** HACK[CIS] UNI 2026, Track Fintech Millennium,
reto «Del volante a la cuota». Equipo **El problema siempre fue el punto y coma**.

**Este repositorio contiene el modelo y el producto**: entrena y predice por lotes o por API local
([docs/API_MODELO.md](docs/API_MODELO.md)), importa las salidas, verifica que sean coherentes y los convierte en el trabajo diario de cuatro roles. Ninguna acción es automática: no hay
bloqueos de vehículos, sanciones ni envíos de mensajes. Decide una persona.

## Instalar y probar (datos ficticios)

Requiere Python 3.11 o superior (probado en 3.14).

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt
```

```powershell
python -m app.importar --demo
```

```powershell
python -m app
```

Abrir <http://127.0.0.1:8000> y entrar con un botón de **acceso rápido** (Ejecutivo, Supervisión, Gerencia o
Administración). La franja **DATOS FICTICIOS** indica que nada es real.

| Quiero… | Comando | `make` |
|---|---|---|
| Datos de demostración | `python -m app.importar --demo` | `make demo` |
| Iniciar | `python -m app` | `make run` |
| Pruebas | `python -m pytest -q` | `make test` |
| Importar predicciones | `python -m app.importar --desde <carpeta> --sin-valores` | |
| Entrenar y generar las salidas del modelo ([API y lotes](docs/API_MODELO.md)) | `python -m modelo.predecir` | `make predecir` |
| Validar y generar la entrega | `python -m app.entrega` | `make entrega` |
| Probar el Copilot con un modelo | `python -m app.agente --base datos_locales/ficticio/pulse.db` | `make copilot` |
| Reiniciar la demo | `python -m app.importar --demo --base datos_locales/ficticio/pulse.db --reiniciar` | `make reiniciar-demo` |
| Crear una cuenta | `python -m app.usuarios crear --correo … --nombre … --rol …` | |

> Si la base ya tiene datos reales, la demo no los pisa. Úsala aparte agregando
> `--base datos_locales/ficticio/pulse.db` a la importación y al arranque (`--puerto 8001`).

## Qué hace cada rol

| Rol | Inicio | Puede |
|---|---|---|
| Ejecutivo | **Mi jornada**: lista priorizada dentro de su cupo y ficha en la misma pantalla | Ver sus contratos, consultar al Copilot, proponer, registrar, programar seguimientos |
| Supervisor | **Control de operaciones** | Aprobar, devolver o rechazar, reasignar, ver continuidad, confirmar pagos, ERP |
| Gerente | **Inteligencia de cartera** (cifras sumadas) | Evidencia, economía, piloto, supuestos, reloj |
| Administrador | **Usuarios** | Cuentas, permisos, sistema, auditoría; ejecutar el modelo por la API y descargar su entrega |

Matriz completa: [docs/ROLES.md](docs/ROLES.md).

### Capturas (solo datos ficticios; montos de ejemplo)

| | |
|---|---|
| <img src="docs/capturas/01-jornada.jpg" width="400" alt="Mi jornada"> | <img src="docs/capturas/03-evidencia.jpg" width="400" alt="Evidencia de pagos y GPS"> |
| <img src="docs/capturas/04-escenario.jpg" width="400" alt="Escenario simulado y propuesta"> | <img src="docs/capturas/05-copilot.jpg" width="400" alt="PULSE Copilot"> |
| <img src="docs/capturas/06-aprobacion.jpg" width="400" alt="Aprobación de supervisión"> | <img src="docs/capturas/07-registro.jpg" width="400" alt="Gestión registrada"> |
| <img src="docs/capturas/08-operaciones.jpg" width="400" alt="Control de operaciones"> | <img src="docs/capturas/09-gerencia.jpg" width="400" alt="Inteligencia de cartera"> |
| <img src="docs/capturas/10-impacto.jpg" width="400" alt="Impacto"> | <img src="docs/capturas/11-permisos.jpg" width="400" alt="Permisos"> |

<img src="docs/capturas/12-telefono.jpg" width="260" alt="En el teléfono">

## Importar las salidas reales (solo en un equipo autorizado)

Antes, respalda `datos_locales/pulse.db`. Las salidas se generan con `python -m modelo.predecir` (quedan en
`datos_locales/salidas/<regla>/`) o se descargan del cuaderno dentro de `datos_locales/`:

```
datos_locales/
├── kaggle_v18_1/pulse_v18_1/            los archivos del cuaderno
├── gps/gps_semanal_cache.csv            opcional: termómetro de trabajo
└── millennium-cuotas-y-pagos-….xlsx     opcional: historial de pagos
```

```powershell
python -m app.importar --desde datos_locales/kaggle_v18_1 --sin-valores
```

La primera vez no hay cuentas: crea la del administrador y desde la app las demás.

```powershell
python -m app.usuarios crear --correo persona@empresa.pe --nombre "Nombre" --rol admin
```

| Archivo | Columnas | ¿Obligatorio? |
|---|---|---|
| `entrega.csv` | codigo_cliente (o id_contrato), fecha_corte, probabilidad | Sí |
| `prediccion_por_cuota.csv` | cli, n_cuota, vence, p | Sí |
| `backtest.csv` | corte, modelo, recall_top20, pr_auc, brier, moras | Sí |
| `backtest_sorpresas.csv` | corte, contratos_al_dia, moras, azar, modelo_principal | Sí |
| `importancia.csv` | variable, importancia (se reconocen nombres equivalentes) | Sí |
| `bandeja_cobranzas.csv` | id_contrato, riesgo_contrato, nivel, tipo_alerta, grupo, proxima_cuota, riesgo_proxima, motivos, meta y ruta, accion, caida_sostenida | No |
| `sorpresas.csv` | id_contrato, tipo_alerta, riesgo_contrato, nivel, proxima_cuota, señales, accion | No |
| `calibracion.csv`, `equidad.csv`, `equidad_noche.csv` | ver `app/esquema.py` | No |
| `auditoria_final.json` | versión, modelo, pruebas, estado, origen del GPS | v18 |
| `oof_validacion.csv` | solo se guardan agregados | v18 |
| `incertidumbre_gps.csv`, `pruebas_fuga.csv` | resultados de las auditorías | v18 |
| Excel, hoja "Cuotas y pagos" | códigos, cuota, fechas, pagos, atraso; del comentario solo «Refinanciada» | No |
| GPS semanal | unidad, semana, km, horas, puntos (lo demás se descarta) | No |

Con una auditoría v18, si algo no coincide con la regla vigente **no se importa nada** ([docs/MODELO.md](docs/MODELO.md)).

## Entrega oficial

```powershell
python -m app.entrega
```

Genera `datos_locales/ENTREGA_FINAL.csv` (`codigo_cliente,fecha_corte,probabilidad`) sin necesitar plantilla,
contrasta con el Excel oficial y, si existe, con la plantilla; copia las probabilidades sin redondear y escribe
`datos_locales/informe_entrega.md`. La validación es estructural. Con datos ficticios, el archivo y el informe
quedan dentro de la carpeta de la demo y nunca pisan una entrega real.

## Reglas del producto

- **Mora** desde el día 1; **evento** que predice el modelo y mide el piloto: 7 o más días.
- **Alertas oficiales**: 20 % superior del ranking. Los preventivos van aparte y comparten la capacidad.
- **Plan**: hasta 40 clientes por ejecutivo y día contando lo ya atendido; nunca en fechas pasadas.
- **Aprobación**: nada se ejecuta sin aprobación; lo especial lo aprueba un supervisor distinto.
- **Dinero**: sin cuota configurada no hay soles; las promesas nunca son pagos.
- **Continuidad**: indicador operativo, no probabilidad de terminación.
- **Fecha operativa** única, con simulación histórica ([docs/SIMULACION.md](docs/SIMULACION.md)).
- Todas las reglas del reto en un solo lugar ([docs/CAMBIO_DE_REGLA.md](docs/CAMBIO_DE_REGLA.md)).

## Estructura

```
app/        importación, reglas, acceso, operación, dirección, ERP y agente/
frontend/   PWA: index.html, styles.css, js/, manifest, sw.js
modelo/     el modelo (pulse/), proceso por lotes y datos ficticios
reglas/     presets de cambio de regla
tests/      python -m pytest -q
scripts/    video de la demo
docs/       documentación, presentación, capturas y borrador de video
config.yaml reglas, niveles, políticas, sesión, cuentas de demostración y guiones
```

## Documentación

[Arquitectura](docs/ARQUITECTURA.md) · [Modelo](docs/MODELO.md) · [Copilot](docs/AGENTE.md) ·
[Roles](docs/ROLES.md) · [Seguridad](docs/SEGURIDAD.md) · [Privacidad](docs/PRIVACIDAD.md) ·
[ERP](docs/ERP.md) · [Simulación](docs/SIMULACION.md) · [Piloto](docs/PILOTO.md) ·
[Cambio de regla](docs/CAMBIO_DE_REGLA.md) · [Pruebas](docs/PRUEBAS.md) · [Despliegue](docs/DESPLIEGUE.md) ·
[UX](docs/UX.md) · [Estado y limitaciones](docs/LIMITACIONES.md) · [Guion de demo](GUION_DEMO.md) ·
[Pitch](docs/PITCH.md) · [Presentación](docs/presentacion.html) · [Informe final](docs/INFORME_FINAL.md) · [Decisiones](DECISIONES.md)

## Límites principales

- El Copilot **no se ha probado con un modelo de lenguaje real**; hoy responde con reglas.
- El piloto no tiene resultados y no hay evidencia de que intervenir reduzca la mora.
- Es una aplicación local: sin identidad corporativa, HTTPS ni ERP real.
- No se probó en un teléfono físico ni con usuarios.

Licencia [MIT](LICENSE). La licencia cubre el código; no incluye datos de Millennium.

## Reto Millennium: entregables por contrato y por cuota

El producto (`app/`) es la interfaz con login y roles. El proceso por lotes del reto vive en `pipeline/` y se configura
en `config_reto.yaml` (el `config.yaml` es el del producto). Cubre el Entregable 1 (492 contratos), el cambio del
Entregable 2 a 702 cuotas, la descarga de la semana nueva de GPS y la agenda por cliente. Guía completa:
[docs/RETO_MILLENNIUM.md](docs/RETO_MILLENNIUM.md). Los datos de Millennium siguen en `datos_locales/` (fuera de git).
