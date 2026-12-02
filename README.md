# PULSE AI

**Inteligencia de cobranza preventiva y continuidad contractual para leasing de vehículos.**
HACK[CIS] UNI 2026 · Track Fintech · Reto Millennium «Del volante a la cuota» ·
Equipo **El problema siempre fue el punto y coma** · Licencia [MIT](LICENSE)

> **Demo en línea (solo datos ficticios):** <https://pulseia.onrender.com>
> Entra con un botón de **acceso rápido**: Ejecutivo, Supervisión, Gerencia o Administración.
> El plan gratuito duerme el servicio sin visitas: la primera carga puede tardar casi un minuto.

<img src="docs/capturas/00-acceso.jpg" width="760" alt="Pantalla de acceso de PULSE AI con los accesos de demostración por rol">

## El contexto

Millennium financia vehículos a conductores de taxi por aplicativo. La cuota se paga cada semana con lo que el
conductor gana manejando, y la cobranza se hace por WhatsApp, llamadas y visitas: cada ejecutivo atiende unos
40 clientes al día. Cuando una cuota se atrasa y el atraso se repite, el riesgo mayor no es una cuota: es que el
contrato termine antes de tiempo.

El reto pide anticipar qué cuotas llegarán a **7 o más días de atraso** (o seguirán impagas al 30/11) usando el
historial de pagos y la telemetría GPS del vehículo, y entregar las probabilidades en dos archivos:

| Entregable | Unidad | Universo | Datos permitidos |
|---|---|---|---|
| 1 | Contrato | 492 contratos de la plantilla original | Hasta el 1/11 |
| 2 (cambio anunciado) | Cuota | 702 cuotas, dos por cliente, sin mora previa | GPS hasta el 8/11, antes del vencimiento de cada cuota |

## El problema que resolvemos

Un modelo que solo ordena riesgos no basta: cobranzas necesita saber **a quién acompañar hoy, por qué y qué
hacer**, dentro de su capacidad real, y después saber si sirvió. Y todo eso sin acciones automáticas contra el
cliente: nada de bloqueos de vehículos, sanciones ni mensajes enviados solos.

## La solución

PULSE AI convierte las probabilidades del modelo en el trabajo diario de cuatro roles:

| Rol | Qué ve al entrar | Para qué |
|---|---|---|
| **Ejecutivo de cobranzas** | **Mi jornada**: la lista priorizada dentro de su cupo, con el motivo en palabras simples | Abrir la ficha, preguntar al Copilot, proponer una acción y registrar la gestión |
| **Supervisión** | **Control de operaciones** | Aprobar o devolver propuestas, reasignar, confirmar pagos, ver continuidad |
| **Gerencia** | **Inteligencia de cartera** (solo cifras agregadas) | Evidencia del modelo, impacto, piloto y estado del reto |
| **Administración** | **Usuarios** | Cuentas, permisos, auditoría, estado del sistema y ejecución del modelo |

La pantalla **Reto** (supervisión, gerencia y administración) reúne el estado de los dos entregables, el avance del
GPS de la semana nueva, la comparación de modelos del backtest y los límites que se declaran. Solo muestra
agregados; con la demostración no lee ningún dato real.

## Cómo funciona

```mermaid
flowchart LR
    A[Excel de cuotas y pagos<br/>+ GPS semanal] --> B[Modelo por lotes<br/>modelo/ y pipeline/]
    B --> C[Probabilidad por cuota<br/>y por contrato]
    C --> D[Entregables CSV<br/>E1: 492 · E2: 702]
    C --> E[App PULSE AI<br/>app/ + frontend/]
    E --> F[Ejecutivo<br/>Mi jornada y ficha]
    F --> G[Copilot propone<br/>una acción permitida]
    G --> H[Supervisión aprueba]
    H --> I[Gestión registrada<br/>y seguimiento]
```

1. **Corte sin fuga.** Las variables solo usan información anterior al corte autorizado y al vencimiento de cada
   cuota. Sin señal GPS no significa vehículo detenido: queda como dato desconocido, no como cero.
2. **Ranking y motivo.** Cada caso trae su nivel de riesgo (Muy alto, Alto, Medio o Bajo, nunca «100 %») y las
   señales que lo explican: atrasos recientes, pagos en partes, caída de kilómetros respecto de su promedio.
3. **Acción permitida.** El Copilot solo propone acciones de un catálogo (`config.yaml → politicas`); las
   especiales las aprueba una persona de supervisión distinta de quien las creó.
4. **Registro y medición.** Cada gestión queda registrada para medir en un piloto si priorizar sirvió.

## Resultados

- **Métrica del reto:** Recall@20 %, es decir, qué parte de los atrasos reales cae dentro del 20 % de mayor riesgo.
  Elegir al azar daría un 20 %.
- En el backtest histórico (3 cortes, por contrato), **pagos + GPS** y **solo pagos** quedan claramente por
  encima del azar y de las reglas simples. La diferencia del GPS frente a solo pagos es pequeña y **su intervalo
  incluye cero**: no afirmamos que el GPS mejore la predicción.
- Las cifras exactas se consultan en las pantallas **Impacto** y **Reto** del entorno privado: por decisión del
  equipo no se publican en el repositorio ([docs/PITCH.md](docs/PITCH.md)).
- Ese backtest no es la evaluación oficial de noviembre ni la de las 702 cuotas: faltan las etiquetas finales.
- Línea base, valor en soles con tres escenarios, acciones alineadas al catálogo de Millennium y la palanca de la
  fecha de vencimiento: [docs/PROPUESTA_MILLENNIUM.md](docs/PROPUESTA_MILLENNIUM.md).

## Entregables del reto

| | Estado |
|---|---|
| Entregable 1 (492 contratos) | CSV generado; formato validado. Trazabilidad temporal del GPS por certificar. |
| Entregable 2 (702 cuotas) | CSV generado con la plantilla oficial; formato validado, mismo orden que la plantilla. Reutiliza las probabilidades por cuota del corte del 1/11. |
| Semana nueva de GPS (2–8/11) | Descargada en parte (16 de 498 unidades); **no se incorporó** al modelo. |

Los CSV contienen predicciones por cliente: se generan en `outputs/entregas/` y nunca se suben a git. Guía
completa, alcance declarado y comandos: [docs/RETO_MILLENNIUM.md](docs/RETO_MILLENNIUM.md).

## Agentes de IA

- **En el producto: PULSE Copilot** ([docs/AGENTE.md](docs/AGENTE.md)). Responde con los permisos de quien
  pregunta, usa herramientas que vuelven a comprobarlos, propone una acción del catálogo y una persona la aprueba.
  Hoy responde con reglas; la conexión a un modelo de lenguaje está implementada pero no se probó con uno real.
- **En la construcción:** el equipo usó agentes de programación para integrar, probar y documentar. Qué hicieron,
  con qué herramientas y cómo se verificó: [docs/AGENTE_IA.md](docs/AGENTE_IA.md). Toda salida la revisó el equipo.

## Uso responsable

- **Datos personales (Ley 29733):** los datos de Millennium viven solo en `datos_locales/`, fuera de git. Capturas,
  pruebas y la demo en línea usan exclusivamente datos ficticios.
- **Sin ubicaciones:** del GPS no se guardan coordenadas ni direcciones; el perfil es del vehículo, no de la persona.
- **Decisión humana:** ninguna acción automática contra el cliente. WhatsApp solo como plantilla para copiar.
- **Montos:** solo aparecen soles si alguien configura la cuota de referencia. No se inventan cifras.

## Instalar y probar en tu equipo (datos ficticios)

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

## Capturas

Solo datos ficticios; los montos son de ejemplo. Matriz completa de permisos: [docs/ROLES.md](docs/ROLES.md).


| | |
|---|---|
| <img src="docs/capturas/01-jornada.jpg" width="420" alt="Mi jornada: lista priorizada y ficha"> | <img src="docs/capturas/02-ficha.jpg" width="420" alt="Ficha: por qué aparece y escenario de recuperación"> |
| <img src="docs/capturas/03-evidencia.jpg" width="420" alt="Evidencia: historial de pagos y uso del vehículo"> | <img src="docs/capturas/04-guion.jpg" width="420" alt="Guion de llamada y plantilla para copiar"> |
| <img src="docs/capturas/05-copilot.jpg" width="420" alt="PULSE Copilot"> | <img src="docs/capturas/06-cartera.jpg" width="420" alt="Cartera de la semana"> |
| <img src="docs/capturas/07-continuidad.jpg" width="420" alt="Continuidad: deterioro sostenido"> | <img src="docs/capturas/08-operaciones.jpg" width="420" alt="Supervisión: control de operaciones"> |
| <img src="docs/capturas/09-gerencia.jpg" width="420" alt="Gerencia: inteligencia de cartera"> | <img src="docs/capturas/10-impacto.jpg" width="420" alt="Impacto: evidencia, piloto y simulación"> |
| <img src="docs/capturas/11-permisos.jpg" width="420" alt="Matriz de permisos"> | <img src="docs/capturas/13-modelo.jpg" width="420" alt="Modelo y datos: validación interna y pendientes"> |
| <img src="docs/capturas/12-telefono.jpg" width="220" alt="Mi jornada en el teléfono"> | |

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
pipeline/   proceso por lotes del reto: entregables E1/E2 y GPS de la semana nueva (config_reto.yaml)
tests/      python -m pytest -q
scripts/    video de la demo
docs/       documentación, presentación, capturas y borrador de video
config.yaml reglas, niveles, políticas, sesión, cuentas de demostración y guiones
Dockerfile, render.yaml  demostración pública en Render con datos ficticios
```

## Documentación

[Arquitectura](docs/ARQUITECTURA.md) · [Modelo](docs/MODELO.md) · [Copilot](docs/AGENTE.md) ·
[Roles](docs/ROLES.md) · [Seguridad](docs/SEGURIDAD.md) · [Privacidad](docs/PRIVACIDAD.md) ·
[ERP](docs/ERP.md) · [Simulación](docs/SIMULACION.md) · [Piloto](docs/PILOTO.md) ·
[Cambio de regla](docs/CAMBIO_DE_REGLA.md) · [Pruebas](docs/PRUEBAS.md) · [Despliegue](docs/DESPLIEGUE.md) ·
[UX](docs/UX.md) · [Reto Millennium](docs/RETO_MILLENNIUM.md) · [Propuesta a Millennium](docs/PROPUESTA_MILLENNIUM.md) · [Estado y limitaciones](docs/LIMITACIONES.md) · [Guion de demo](GUION_DEMO.md) ·
[Pitch](docs/PITCH.md) · [Presentación](docs/presentacion.html) · [Informe final](docs/INFORME_FINAL.md) · [Decisiones](DECISIONES.md)

## Límites principales

- El Copilot **no se ha probado con un modelo de lenguaje real**; hoy responde con reglas.
- El piloto no tiene resultados y no hay evidencia de que intervenir reduzca la mora.
- La demo en línea es solo de datos ficticios; el uso real es local, sin identidad corporativa ni ERP real.
- No se probó en un teléfono físico ni con usuarios.

Licencia [MIT](LICENSE). La licencia cubre el código; no incluye datos de Millennium.
