# Decisiones y pendientes

## Punto de partida: qué se conservó y qué se borró

| Pieza anterior | Decisión | Por qué |
|---|---|---|
| FastAPI + SQLite sin ORM + HTML/JS sin build | **Se conserva** | Es el esqueleto pedido |
| Cabeceras de seguridad, hosts permitidos, `textContent` en la web | **Se conserva** | Siguen siendo válidas |
| `cleanup.py`, `.gitignore`, `config.yaml` | **Se reescriben** | Ahora giran en torno a `datos_locales/` |
| `backend/` | Pasa a `app/` | Se pide `python -m app` |
| `pipeline/` (generador, limpieza, corte temporal, features, modelos) y `run_pipeline.py` | **Se borran** | El modelo ya se hace en Kaggle y el código suponía columnas que no existen (zona, producto, `estados_semanales`) |
| `tests/test_no_leakage.py` | Se borra | Probaba ese pipeline. La anti-fuga se verifica en el notebook |

El código anterior sigue disponible en la rama `main` (commit `ddb6202`).

## Fase 1 · Importador y modo demo

**Hecho**
- Contrato de datos en `app/esquema.py`: columnas, tipos, claves únicas y errores con archivo y fila.
- Se valida todo antes de escribir; la escritura es una sola transacción.
- Reimportar no duplica y conserva gestiones, ajustes y piloto.
- `--demo` genera archivos ficticios y pasa por el mismo importador. La carpeta lleva una marca `.ficticio`,
  así que se rotulan como ficticios aunque se importen con `--desde`.
- La demo no puede pisar datos reales sin `--reiniciar`. Pasar de demo a real borra lo ficticio
  (gestiones, piloto y montos escritos en Ajustes).

**Decisiones**
- Obligatorios: `entrega`, `prediccion_por_cuota`, `backtest`, `backtest_sorpresas`, `importancia`.
- Se rechaza cualquier archivo con columnas de ubicación o identidad (lat, lon, dirección, teléfono, nombre, DNI…).
- La columna `Comentario` del Excel **no se lee**: texto libre puede traer datos personales.
- El nivel lo calcula la app con los cortes de `config.yaml`; si el archivo trae otro, se avisa.
- Acciones con lenguaje de sanción se reemplazan por "revisar con un supervisor" y se avisa.
- Se reemplazó pandas y scikit-learn por la librería estándar y `openpyxl`.

**SUPUESTOS que hay que verificar con los archivos reales**
1. `cli` (predicción por cuota) es el `id_contrato`, o un código de cliente del Excel con un solo contrato.
2. `id_contrato` se construye con código de cliente, de unidad o ambos (la app prueba las combinaciones y avisa cuál usó).
3. ~~Separador de motivos~~ Verificado: es ` · ` (también se aceptan `;` y `|`).
4. `proxima_cuota` puede ser fecha o número; se muestra según lo que traiga.
5. `backtest_sorpresas.modelo_principal` es un número (lo que captó el modelo) o el nombre de una columna.
6. Las columnas de `gps_semanal_resumen.csv` usan el mismo código de unidad que el Excel.

**Pendiente**: probar con los archivos reales de Kaggle.

## Fase 2 · Bandeja del gestor

**Hecho**: dos pestañas con conteo, filtro por nivel, orden por riesgo o pérdida esperada, modo presentación.

**Decisiones**
- Un contrato aparece una sola vez. Si es "Ya atrasado" se queda ahí; si está en `sorpresas.csv` y también como
  alerta "al día", se conserva la alerta y se suman las señales.
- La API de la bandeja no envía probabilidades; los textos importados se muestran sin porcentajes.
- Las URL usan un número interno (`ref`), no el código del cliente, para que no quede en historiales ni registros.
- El modo presentación enmascara en pantalla (preferencia del navegador). No cambia los datos ni las exportaciones.
- El filtro por estado de gestión llega con la fase 4.

## Fase 3 · Ficha del cliente

**Hecho**: riesgo del contrato y de la próxima cuota, escalera de rescate con meta resaltada, motivos,
historial de 9 cuotas con línea de mora, termómetro de trabajo, guion y WhatsApp para copiar.

**Decisiones**
- Todos los porcentajes pasan por un formateador con tope ("más de 95 %"); las barras se topan en 95 %.
- La meta es el paso cuyo texto coincide con `meta_de_rescate`; si no, el de riesgo más cercano a `riesgo_con_meta`.
- Una cuota sin completar se dibuja con los días transcurridos hasta la fecha de corte y se rotula así.
- Los guiones viven en `config.yaml` y se eligen por la acción sugerida o por la pestaña. Sin nombres ni teléfonos.
- Si falta `riesgo_proxima` se toma la primera cuota futura de `prediccion_por_cuota.csv`.
- El botón "Registrar gestión" se entrega con la fase 4.

## Importación de los archivos reales

**Hecho**: los archivos de Kaggle se ordenaron en `datos_locales/` (`kaggle/`, `gps/`) y se importan sin error.

**Cambios que hizo falta**
- `importancia.csv` no usa el nombre de columna previsto: se reconoce por nombres equivalentes o por su contenido.
- GPS aparte: `--gps <ruta>` o automático desde `datos_locales/gps/gps_semanal_cache.csv` (nunca para la demo).
  Solo se cargan `unidad, semana, km, horas`; **cualquier otra columna se descarta sin guardarse** (en este
  archivo no se rechaza, para no perder el termómetro).
- `--sin-valores`: los mensajes no citan contenido, para poder compartir la salida.
- `--base`: la demo puede vivir en `datos_locales/ficticio/pulse.db` sin tocar los datos reales.

**Pendiente**: copiar el Excel de cuotas y pagos a `datos_locales/` y reimportar. Sin él no hay historial de
pagos y las unidades del GPS no se pueden unir con los contratos.

## Fase 4 · Registro de gestiones

**Hecho**: formulario de 3 toques, línea de tiempo, promesas vencidas resaltadas, filtro por estado y exportación.

**Decisiones**
- "Gestionado" = tiene una gestión en el corte actual. "Promesa vencida" = la última promesa pasó su fecha (más
  1 día de gracia) sin un "Pagó" registrado; pesa más que los otros estados.
- Una promesa se marca cumplida solo si alguien registra "Pagó" a tiempo: la app no ve los pagos reales.
- La nota rechaza secuencias de 7 o más dígitos y correos, para no acumular datos personales.
- La exportación se escribe en la carpeta de datos (no se descarga al navegador) y neutraliza fórmulas.
- La demo incluye gestiones de ejemplo, marcadas como tales; reimportarla solo reemplaza esas.

## Fase 5 · Dinero y panel del gerente

**Hecho**: ajustes editables, pérdida esperada, indicadores, evidencia (de cada 100, moras extra, calibración,
recall por corte, sorpresas vs. azar, importancia) y calculadora de retorno.

**Decisiones**
- Lo editado en pantalla se guarda en la base local, no en `config.yaml`: así ningún monto llega a git.
- Ordenar por pérdida esperada funciona sin cuota (ordena por riesgo × cuotas); los soles solo se ven con cuota.
- Los montos que el gestor escribe en una gestión se muestran siempre; toda cifra calculada en soles exige la cuota.
- "Costo del sistema" se agregó como ajuste porque la calculadora lo necesita para el plazo de pago.
- Calculadora: cada gestión atiende un caso y protege como máximo **una cuota por semana** (conservador:
  no suma toda la ventana cada semana).
- Roles de modelo detectados por nombre; se pueden fijar en `config.yaml`, sección `evidencia`.

**SUPUESTOS a verificar**
- `backtest.csv` no trae cuántas alertas hubo por corte: "de cada 100" usa el 20 % de los contratos actuales
  (`evidencia.alertas_por_corte` para fijarlo). "Moras captadas" = recall × moras.
- Valores de `backtest_sorpresas`: si todos son ≤ 1 se leen como proporciones; si no, como conteos.

## Fase 6 · Piloto A/B

**Hecho**: reparto al azar con semilla guardada, ocultamiento para el control, panel con diferencias e intervalos.

**Decisiones**
- Reparto estratificado por pestaña y nivel. Cada contrato conserva su grupo en semanas siguientes; los casos
  nuevos se suman al importar.
- La meta, la ruta y el guion se ocultan en el servidor, no solo en pantalla.
- Mora = alguna cuota posterior a la asignación con 7+ días (o sin completar), juzgada solo cuando ya pasaron
  7 días. Necesita importar semanas siguientes **con el Excel**.
- Intervalos: Agresti–Caffo para proporciones y aproximación normal para soles. "Preliminar" mientras algún grupo
  tenga menos de 100 casos evaluables.

**Límites**: un mismo gestor ve ambos grupos (posible contaminación) y las promesas y pagos dependen del registro.

## Fase 7 · PWA y pulido

**Hecho**: manifiesto, iconos, service worker, instalación, tema claro y oscuro, objetivos táctiles de 44 px.

**Decisiones**
- El service worker usa primero la red y solo guarda la interfaz; `/api` nunca se cachea.
- Teléfono: como el servidor escucha solo en `127.0.0.1`, en Android se usa `adb reverse tcp:8000 tcp:8000`
  (por cable). Así el teléfono abre `http://localhost:8000`, que además permite instalar la PWA.

**Pendiente**: en iPhone no hay un equivalente sin publicar la app con HTTPS, lo que contradice "solo local".

## Fase 8 · Calidad y entrega

**Hecho**: tests de importador, niveles, ruta de rescate, pérdida esperada, asignación A/B, endpoints, PWA,
limpieza y guardián de git; `cleanup.py` borra `datos_locales/`; README, capturas ficticias y guion.

## Pendientes

1. ~~Copiar el Excel~~ Hecho: se une por código de cliente y cubre historial y termómetro. Los días de atraso
   negativos del Excel se muestran como 0 ("completada antes").
2. Revisar con ojos humanos la bandeja y varias fichas con datos reales (la app no se abrió con ellos durante
   el desarrollo; solo se comprobó que todo carga).
3. Confirmar los supuestos de la fase 5 (alertas por corte, valores de sorpresas) y el significado de
   "de cada 100" con quien hizo el notebook.
4. Probar la instalación en un Android real; iPhone queda sin camino local.
5. Usuarios, permisos y HTTPS antes de cualquier uso fuera de un equipo.

## Respuestas de Millennium

**Hecho**
- `entrega.csv`, bandeja y sorpresas aceptan `codigo_cliente` o `id_contrato`. La demo replica 492 contratos y 99 alertas.
- Pérdida esperada = probabilidad × 2 cuotas × cuota (`montos.cuotas_ventana`). Antes se contaban las filas de predicción.
- Mora desde el día 1 (`mora.dias`) separada del evento de 7+ días (`evento.dias`): historial en tres colores,
  piloto y panel hablan de "7+ días".
- 40 clientes por día por ejecutivo; nueva pantalla **Plan del lunes**; "99 alertas = 2,5 días de un ejecutivo".
- Sorpresas: contacto 2 a 3 días antes; el grupo "proceso actual" del piloto mantiene 1 día antes.
- Motivos que mencionan manejo nocturno se quitan al importar.
- ERP: importación y exportación CSV, REST local y pantalla en Ajustes.
- Piloto: métrica principal 7+ días entre alertados; secundarias soles recuperados y horas.

**Decisiones**
- La cuota informada por Millennium y su rango están en `datos_locales/negocio.yaml`, **no** en `config.yaml`,
  porque el repositorio es público. Es el valor por defecto en ese equipo; en otro hay que crear el archivo.
- Con la misma cuota y las mismas 2 cuotas para todos, ordenar por pérdida esperada da el mismo orden que por riesgo.
- Plan: días seguidos desde el lunes del corte; primero lo que vence antes. Si la ventana de 2 a 3 días ya se cerró,
  se marca "fuera de su ventana" y se pide contactar lo antes posible.
- Horas de gestión **estimadas**: jornada de 8 h (supuesto) ÷ 40 clientes = 12 minutos por gestión.
- "Soles recuperados": pagos registrados; un pago sin monto vale lo prometido en la promesa que cumplió.
- No existe en este repositorio un agente con LLM: la app funciona siempre en modo sin LLM.

**Pendiente / por confirmar**
0. Llenar la plantilla oficial con `python -m app.entrega` (la plantilla aún no está en `datos_locales/`).
1. Si el corte cae en domingo, las sorpresas que vencen lunes o martes ya no pueden contactarse 2 días antes:
   generar el plan el viernes anterior, o aceptar el contacto tardío.
2. Cuántos ejecutivos hay (se asume 3) y qué valores usa el ERP en canal y resultado.
3. Autenticación y HTTPS para que el ERP se conecte por red.

## Ajustes v17

El archivo de indicaciones mencionado no está en el repositorio: se aplicaron los puntos recibidos en el pedido.

**Hecho**
- `caida_sostenida` (columna opcional): primero en el Plan, etiqueta, guion de reprogramar o pagar en partes y
  aviso de revisión de supervisor en bandeja, plan, ficha y mensaje de WhatsApp.
- Panel: tarjeta "IA que incluya" calculada con `equidad.csv` y `equidad_noche.csv`.
- GPS tomado de `<carpeta>/data/`. Plantilla oficial: solo archivos con «plantilla» en el nombre.
- Sin sanciones: el filtro de textos importados cubre acción, meta, ruta y motivos; hay una prueba.

**Decisiones**
- La revisión del supervisor es un aviso en pantalla y un paso del guion; la app no tiene usuarios, así que no
  puede exigirla.
- El grupo "proceso actual" del piloto no recibe la etiqueta ni la prioridad, para no contaminar la comparación.
- Las caídas sostenidas se programan desde el lunes aunque estén al día.
- Los mensajes de equidad no son texto fijo: "no se castiga" solo aparece si riesgo y mora real difieren 5 puntos
  o menos (`equidad.tolerancia_riesgo_vs_mora`, supuesto); "menos cobertura" solo si el recall de nuevos es el menor.
- En las métricas del modelo se muestra el porcentaje real (hasta "más de 99 %"); el tope de 95 % es para el riesgo
  de cada cliente.
- `ajuste_probabilidades.csv` no se usa.

**Por confirmar**
- "No se castiga" significa que el modelo no asigna más riesgo del que muestra la mora real; no que el riesgo sea
  igual para quien maneja más de noche. Revisar la tabla por manejo nocturno antes de presentarlo.

## Rediseño y flujo

**Hecho**
- Identidad propia (índigo y verde azulado, línea de pulso), iconos SVG propios, tema claro y oscuro.
- Pantalla **Hoy** (`/api/hoy`) como inicio, con cola de trabajo y botón al siguiente caso.
- Ficha en pestañas con acción siempre visible, anterior/siguiente y registro en una hoja inferior.
- Bandeja con buscador y filtros de un toque; al volver se conserva la posición.
- Plan por día y ejecutivo con avance; panel con índice, 100 puntos y comparación de modelos.
- Corregido un error 500 con peticiones simultáneas (la conexión SQLite cambiaba de hilo).

**Decisiones**
- Sin fuentes ni librerías externas: todo sigue funcionando sin internet.
- La cola de "Hoy" sigue el orden del plan y adelanta las promesas vencidas.
- La cola y el ejecutivo elegido se guardan en el navegador (solo números internos, nunca códigos).
- La barra inferior del móvil tiene 5 secciones; Piloto se abre desde Panel o Ajustes.
- Los pasos del guion se pueden marcar, pero esa marca no se guarda.

**Pendiente**: probar en un teléfono real.

## Evolución v18.1: cobranza preventiva y continuidad

Esta sección reemplaza lo que arriba se dice sobre pérdida esperada, "ruta de rescate", usuarios y piloto.

**Hecho**
- Importador v18.1 con verificaciones de coherencia (`app/auditoria.py`); con las salidas reales pasan todas, y los
  eventos y la caída sostenida que calcula la app coinciden con los del cuaderno.
- Reglas de eventos iguales a las del cuaderno (`app/eventos.py`), con refinanciadas.
- Escenario predictivo simulado sobre la próxima cuota; importe esperado en mora por cuota.
- Piloto con ventana por contrato, pagos confirmados y definición visible de la intervención.
- PULSE Copilot, propuestas con aprobación y roles de demostración, PULSE Protect, planificador con capacidad
  acumulada, interfaz reorganizada.

**Decisiones**
- Verificaciones estrictas solo si la auditoría declara v18; las salidas anteriores se importan como "versión no
  declarada".
- Del comentario del Excel se guarda únicamente si es «Refinanciada». Sin esa columna se infiere (sin pago y la
  siguiente pagada), que es una aproximación.
- Un evento se juzga si vence + 7 ≤ día siguiente al corte, igual que el cuaderno.
- GPS "certificado" solo con origen `raw_reprocesado` y sin horas excluidas; si no, no se muestran horas.
- La probabilidad por cuota se usa sin el ajuste 0,03 + 0,92·p, que el cuaderno aplica solo al contrato.
- "Importe esperado en mora" sustituye a "probabilidad × 2 cuotas × cuota".
- Un pago registrado a mano es un reporte hasta que supervisión lo confirma; uno del ERP cuenta como confirmado.
- Piloto: se juzga cuando toda la ventana de 14 días del contrato pudo llegar a 7 días; cuentan todos los
  asignados. El grupo de control no recibe propuestas.
- "Ejecutar" una propuesta es registrar la gestión hecha. Las acciones normales las puede aprobar quien las envía;
  las especiales, supervisión distinta de quien envió.
- Urgencia de Protect (supuestos en `config.yaml`): inmediata si vence en los 2 primeros días del plan o hay una
  cuota sin completar hace 21 días o más.
- Reserva de prevención del 20 % de cada día (supuesto); se libera si no se usa.
- LLM: solo datos ficticios; Ollama local o API https. No se instaló Ollama.

**Pendiente**
- Probar el Copilot con un modelo real (`python -m app.agente`).
- Certificar el GPS desde datos crudos y verificar la plantilla oficial (ambos en el cuaderno).
- Etiqueta de terminación de contratos para medir continuidad.
- Autenticación de producción (`docs/SEGURIDAD.md`).
- Prueba en un teléfono físico.

## Versión Enterprise

Esta sección reemplaza lo que arriba se dice sobre usuarios de demostración, selector de usuario, pantalla «Hoy»,
calculadora de retorno, plantilla obligatoria, plan recalculado y estados de propuesta.

**Hecho**
- Autenticación real (Argon2id, sesiones revocables, CSRF, límite de intentos), cuatro roles y matriz de permisos
  aplicada en el servidor. El Copilot usa los mismos permisos.
- Reglas del reto en una sola sección y reloj operativo (real, simulación histórica, demostración).
- Plan persistente por fecha, contrato y ejecutivo; reasignación auditada.
- Nueve estados de propuesta; supervisión distinta para lo especial; editar anula la aprobación.
- Continuidad con etapas y evolución; seguimientos; ERP idempotente; simulador económico.
- Entrega oficial sin plantilla, con informe.
- Interfaz por rol con identidad grafito, marfil y verde.

**Decisiones**
- Millennium confirmó que el CSV puede generarse sin plantilla; la plantilla queda como verificación adicional.
- Nada privado en el repositorio: las respuestas privadas y la copia saneada del cuaderno viven en `datos_locales/`.
- Sin Playwright ni descargas nuevas aparte de `argon2-cffi`: la interfaz se revisa a mano en el navegador.
- El modelo de lenguaje es opcional y solo con datos ficticios; sin él, reglas explícitas rotuladas.
- Cada registro de trabajo guarda el modo del reloj para no mezclar simulación y operación.
- No se desplegó ninguna versión pública.

**Pendiente**
- Probar el Copilot con un modelo real: falta el archivo `.env`.
- Cambio de regla anunciado, procedimiento actual de priorización, API del ERP y etiqueta de terminación.
- GPS desde datos crudos y comparación v18.2.
- Pruebas con usuarios, teléfono físico, narración del video.

## Modelo en el repositorio y reglas por parámetros (29-11-2026)

Respuestas de Millennium del 29-11: la solución consume su Excel y su API de recorridos; suma exponer el modelo como
API REST o proceso por lotes; el ERP queda fuera del alcance; se anunciará un cambio de regla; su proceso actual
(nivel de riesgo propio, recordatorio el día anterior, mora desde el día 1) es la comparación del piloto.

**Hecho**
- Cuaderno v18.1 convertido en `modelo/pulse/` sin cambiar la lógica; proceso por lotes y API para administración.
- Verificado en local: la entrega del paquete coincide con la de Kaggle v18.1 (diferencia menor que 1e-9) y las
  alertas son las mismas.
- `config.yaml → reglas` es la única fuente; presets en `reglas/`; prueba de cambios en la pantalla Reglas.

**Decisiones**
- La probabilidad se escribe sin redondear aunque haya plantilla (el cuaderno redondeaba a 6 decimales solo en ese
  caso; la entrega de Kaggle no estaba redondeada).
- Con filtro de elegibilidad se entrena con todas las cuotas y se evalúa y predice solo con las elegibles.
- La ponderación cambia la métrica, no las probabilidades.
- Fecha límite de observación: una cuota que a esa fecha no cumplía el umbral cuenta como evento si seguía impaga.
  Se aplica a la ventana oficial y a la validación; el piloto sigue cada ventana hasta que madura. **Confirmar esta
  lectura cuando se anuncie la regla.**
- `contratos_esperados: null`: el número se calcula; si se fija, solo verifica.
- Administración puede descargar la entrega que genera (antes no veía datos por contrato); queda auditado.
- CatBoost es opcional: solo participa en la comparación de modelos.

**Pendiente**
- Escribir `reglas/regla-anunciada.yaml` cuando Millennium anuncie la regla, validar con la plantilla y marcar
  `cambio_anunciado_incorporado: true`.
- Cuaderno saneado en el repositorio (opcional, no hecho): la copia vive en `datos_locales/modelo/`.
- GPS desde datos crudos (el resumen usado sigue sin certificar).

## Correcciones para el día del cambio de regla (29-11-2026)

- Las pruebas fijan la regla original (`reglas/reto-original.yaml`); una prueba aparte recorre la regla que tenga
  `config.yaml`, para que incorporar la anunciada no las rompa y quede comprobada.
- `python -m app.entrega --sin-plantilla` para cuando la plantilla anterior ya no corresponde.
- Con más de un Excel o más de una plantilla en `datos_locales/` ningún comando elige por su cuenta: se detiene y
  los nombra.
- La validación usa los últimos cortes que tengan al menos `modelo.minimo_casos_por_clase` casos con y sin evento
  para entrenar; si quedan menos de los pedidos avisa, y si no queda ninguno se detiene. Con la regla original son
  los mismos tres cortes y la entrega no cambia.

## Integración del producto con los entregables del reto (1 y 2-12-2026)

**Hecho**
- La rama `pulse-integrado` (hoy `main`) une el producto de `pulse-producto` (login, cuatro roles, Copilot,
  modelo) con el proceso por lotes del reto de `pulse_cite_pr` (`pipeline/`, Entregable 2 por cuota y GPS de la
  semana nueva). El proceso por lotes se configura en `config_reto.yaml`; `config.yaml` sigue siendo del producto.
- Nueva pantalla **Reto** y ruta `/api/reto/estado` (permiso `reto.ver`: supervisión, gerencia y administración).
  Solo agregados; con la base de demostración responde que es una demostración y no lee datos reales.
- Entregable 2 generado con la plantilla oficial de 702 cuotas. El número de cuota se compara sin el sufijo
  decimal («50.0» equivale a «50»); los ceros iniciales se conservan.
- Demostración pública en Render (`Dockerfile`, `render.yaml`) con datos ficticios regenerados en cada arranque.

**Decisiones**
- El Entregable 2 reutiliza las probabilidades por cuota del corte del 1/11 (anteriores a todos los
  vencimientos). La semana nueva de GPS no se incorpora: quedó descargada en parte (16 de 498) y volver a puntuar
  con cortes por cuota no cabía en el plazo. Se declara así en la entrega.
- Excepción a «servidor solo en 127.0.0.1»: únicamente con `PULSE_DEMO_PUBLICA=1`, que exige una base de datos
  ficticios (con la real se niega a arrancar), dominio declarado, cookie Secure y límite de 300 llamadas a `/api`
  por minuto y visitante. Sin esa variable la app sigue escuchando solo en local.
- Las cifras reales del modelo no van al repositorio ni al README; se consultan en las pantallas privadas.

**Pendiente**
- Trazabilidad temporal por cuota (`fecha_max_datos`) del Entregable 2 y certificación del GPS del Entregable 1.
- Agenda por cliente del Entregable 2 en la interfaz (existe en `pipeline/gestion.py`): requiere asignar clientes
  a equipos.
