# HACK[CIS] UNI 2026 · Millennium · Del volante a la cuota

Revisión: 1 de diciembre de 2026, hora de Lima. Esta guía documenta la integración
en `pulse_cite_pr`; no acredita haber enviado el proyecto al concurso.

## Fuentes y precedencia

- [Bases oficiales](https://hackcis.lat/bases), consultadas el 1/12/2026.
- [Track Fintech y reto público](https://hackcis.lat/tracks/fintech), consultado el 1/12/2026.
- Consultas privadas del equipo, proporcionadas por el usuario: formato de 492
  contratos, top 98, desempate por código ascendente y aclaración de Kaggle privado.
  No se publica la transcripción de estas consultas privadas en el repositorio.
- Anuncio y complemento de Millennium proporcionados por el usuario el 1/12:
  cambio del Entregable 2 a 702 cuotas. La sección «Data del reto» y las consultas
  requieren sesión; su contenido privado no se pudo verificar desde la web pública.

El anuncio más reciente cambia el Entregable 2. No cambia retroactivamente el
Entregable 1 ni permite usar GPS posterior al corte de este último.

## Lo que se debe entregar

Plazo: **miércoles 2 de diciembre de 2026, 16:00, America/Lima**. La página
«Mi equipo» recibe repositorio, video demo de máximo **1 minuto** y láminas PDF
de máximo **7 páginas**. El despliegue es opcional y no suma ni resta puntos.
Los CSV de predicciones son obligatorios en Fintech y deben seguir las plantillas
de «Data del reto». No publicar datos reales en el repositorio para entregarlos.

El código debe ser open source con licencia **MIT**, manteniendo la autoría del
equipo. Los datos de Millennium no adquieren esa licencia: son confidenciales.

La rúbrica para seleccionar finalistas suma 100: problema y reto 20, prototipo 25,
uso de agentes de IA 20, viabilidad técnica y de negocio 20 y presentación 15.
En la Gran Final: impacto de negocio 50%, viabilidad y prototipo 20%, creatividad
20%, agentes 5% y pitch 5%. El pitch final admite hasta 4 minutos más 2 de preguntas.

El agente de IA puede participar como quinto miembro en la construcción. Explicar
qué herramientas usó, qué trabajo realizó y cómo el equipo verificó sus resultados;
no inventar un agente de producto ni atribuirle funciones que no existen.

## Dos entregables, dos unidades de evaluación

| Regla | Entregable 1 | Entregable 2 actualizado |
|---|---|---|
| Unidad | Contrato | Cuota |
| Universo | 492 contratos de la plantilla original | 702 cuotas de la plantilla nueva, dos por cliente |
| Cuotas consideradas | Las dos con vencimiento del 2 al 15/11 | Ambas cuotas de cada cliente de la plantilla, del 2 al 15/11 |
| Datos disponibles | Hasta el 1/11 | Se permite GPS hasta el 8/11, respetando el vencimiento de cada cuota |
| Mora previa | Se conservan todos los contratos de la plantilla original | La plantilla nueva ya excluye contratos en mora al corte |
| Evento | Alguna de sus dos cuotas es evento | La cuota es evento |
| Cuota evento | Pago completo con atraso >= 7 días o impaga al 30/11 | Igual |
| Métrica | Recall@20%, top 98; empate por código ascendente | Recall@20% sobre las 702 cuotas |
| CSV | `codigo_cliente,fecha_corte,probabilidad`, corte `2026-11-01` | Conservar exactamente columnas, filas y orden de la plantilla nueva |

El anuncio no especifica el redondeo de 140,4 ni el desempate entre cuotas. No se
presenta un top 140 o 141 como regla confirmada. La exportación de probabilidades
no necesita resolver ese detalle; el evaluador local por cuota se bloquea hasta
configurar `top_k` y confirmar el desempate con Millennium. La implementación
disponible ordena empates por código y clave de cuota ascendente; confirmar que
ese es el criterio antes de habilitarlo.

No excluir otras cuotas por «poca historia», «sin GPS» o filtros del prototipo.
No sustituir las 702 cuotas por 702 contratos, 351 probabilidades por cliente,
el top de cobranzas ni una selección arbitraria de las 984 predicciones existentes.

## Qué cambia en la lógica y qué contar en la presentación

Se separaron las reglas de entrega de las reglas del backtest semanal histórico.
La clave pasa de cliente a **cliente + cuota** (o cliente + vencimiento). El CSV
se completa desde la predicción de esa cuota y conserva el universo prefiltrado
oficial. Una probabilidad por contrato no se copia a sus dos cuotas. No se vuelve
a entrenar automáticamente al importar resultados.

El modelo antiguo ya produce 984 probabilidades por cuota; si la plantilla nueva
es un subconjunto compatible, se pueden reutilizar sus scores del 1/11 como
predicción conservadora. Usar la semana GPS nueva es opcional. Esto no demuestra
que el modelo esté validado bajo el nuevo objetivo: la comparación pagos vs
pagos+GPS debe hacerse sobre el mismo universo por cuota, con etiquetas conocidas
y respetando los cortes temporales de entrenamiento.

La disponibilidad de GPS al 8/11 no autoriza usarlo para una cuota que venció el
2/11. Toda feature debe ser anterior al vencimiento y estar dentro del corte
autorizado. `fecha_max_datos`, si se incluye por cuota, se valida contra ambos
límites. Si no está presente, el informe deja pendiente la trazabilidad; no
certifica ausencia de fuga a partir de una probabilidad o de una fecha declarada.

Texto sugerido para explicar el ajuste: «Adaptamos la unidad de evaluación de
contrato a cuota y usamos exactamente el universo de la plantilla nueva. El
modelo exportaba probabilidades individuales, por lo que el adaptador puede
reutilizarlas sin copiar el score del contrato. Conservamos el corte del primer
entregable y comprobamos por cuota qué datos estaban disponibles antes de vencer».
No afirmar que se usó la semana nueva hasta haberlo hecho y documentado.

## Ejecutar la integración

Desde el entorno virtual, con las dependencias del repositorio instaladas:

```powershell
python -m pipeline.entregas
python run_pipeline.py
uvicorn backend.main:app --host 127.0.0.1
```

El primer comando usa `datos.carpeta_resultados` y la plantilla original indicada
en `reto.entregable_1.plantilla`. Escribe en `outputs/entregas/` el CSV 1 y
`validacion.json`. Sin plantilla nueva informa `pendiente_plantilla` y no inventa
el CSV 2. Para exigir ambos archivos en una comprobación automática:

```powershell
python -m pipeline.entregas --exigir-completos
```

Devuelve código 2 si falta la plantilla nueva; código 1 si falla la validación.

Cuando se descargue la plantilla nueva en la máquina del equipo:

```powershell
python -m pipeline.entregas --plantilla-e2 datos_locales/plantilla_nueva.csv
```

Para elegir resultados nuevos por cuota:

```powershell
python -m pipeline.entregas --plantilla-e2 datos_locales/plantilla_nueva.csv --predicciones-e2 datos_locales/predicciones_cuota_nuevas.csv
```

Se admiten los nombres exportados `cli,n_cuota,vence,p` y sus equivalentes
`codigo_cliente,n_cuota,fecha_vencimiento,probabilidad`; también `numero_cuota` y
`fecha_esperada`. Se requiere identificador de cuota o vencimiento en la plantilla
y vencimiento en las predicciones. Un formato distinto debe mapearse explícitamente;
no se adivinan columnas ni se rellenan predicciones ausentes con cero.

Las predicciones pueden declarar `fecha_max_datos` por cuota para validar el
límite temporal; debe representar la última observación realmente usada, no una
fecha escrita después del entrenamiento. Códigos y números de cuota se conservan
como texto, incluidas sus cifras iniciales en cero.

El proceso por lotes mantiene separadas las salidas de Kaggle y las entregas.
Las API locales `/api/reto` y `/api/entregas` muestran reglas y estados;
`/api/entregas/1.csv` y `/api/entregas/2.csv` descargan archivos preparados. El
segundo devuelve conflicto si está pendiente. No se expone el directorio de datos.
Al preparar el E2 se guarda además `outputs/entregas/auditoria_temporal_2.csv`,
una fila por cuota con el vencimiento, el límite exclusivo y el estado de la fecha
máxima declarada. El archivo de entrega conserva solo las columnas de la plantilla.

Con un E2 listo, `/api/gestion-cuotas` agrupa sus 702 scores en 351 tareas por
cliente. La prioridad de gestión usa el máximo score de sus dos cuotas, pero no
altera el ranking ni las probabilidades del CSV. `/api/gestion-cuotas/{codigo}/borrador`
prepara un mensaje genérico; no lo envía y requiere revisión humana.

## Semana GPS nueva

Solo se debe consultar el intervalo **2–8/11**, guardando y reutilizando la caché
anterior de septiembre y octubre. La ventana y el nombre de la variable de entorno
`MILLENNIUM_GPS_TOKEN` se configuran en `reto.gps_nuevo`. El token nuevo no se escribe
en código, URL de ejemplo, logs, informes ni commits.

La documentación de la API facilitada posteriormente por el equipo permite
implementar `pipeline.gps_millennium`: `GET /api/integrations/v1/code/{code}` con
`X-API-Key`. El código se lee de «Código de unidad (API)» del Excel. Los parámetros
`from` y `to` llevan zona `-05:00`; se consulta desde el 2/11 a las 00:00 hasta el
8/11 a las 23:59:59. Las horas `t` de los puntos son de Lima; los eventos vienen
en UTC. No se usa el parámetro de clave en la URL ni se siguen redirecciones.

```powershell
python -m pipeline.gps_millennium
python -m pipeline.gps_millennium --descargar
python -m pipeline.gps_millennium --estado
```

El primer comando solo muestra cuántas unidades faltan. El segundo lee la clave
del entorno o la solicita oculta. La tasa por defecto es 60/minuto, con margen
frente al límite compartido de 240/minuto. Maneja `Retry-After`, errores transitorios
y páginas adicionales de eventos sin volver a incorporar los mismos puntos.
Una respuesta recortada o una página fallida no se guarda como semana completa.
`--estado` permite revisar los archivos disponibles mientras la descarga sigue
activa sin volver a consultar la API ni solicitar la clave.

Se guardan puntos mínimos comprimidos (hora, velocidad, odómetro, señal y batería)
y categorías de eventos, sin coordenadas, direcciones, mensajes libres ni
credenciales. Sirven para volver a aplicar cortes por cuota antes del vencimiento.
No se guardan las respuestas crudas completas. Los datos de septiembre y octubre
no se vuelven a consultar ni se sobrescriben.

Los archivos nuevos quedan en `datos_locales/gps_nuevo/`:

- `compactos/`: caché mínima reanudable por unidad.
- `gps_semana_nueva.csv`: resumen del 2–8/11 compatible en columnas con la caché anterior.
- `gps_semanal_combinado.csv`: copia combinada; conserva el archivo histórico original.
- `descarga.json`: conteos, errores y huellas para comprobar integridad.

La fórmula de horas mantiene el tope de 10 minutos entre reportes del cuaderno
original. Kilómetros se obtienen del odómetro; un reinicio los deja desconocidos.
Sin reportes, kilómetros, horas y actividad quedan desconocidos, no en cero.
Estos resúmenes semanales no deben usarse completos para una cuota que venció
dentro de esa misma semana: recortar los puntos mínimos antes de calcular features.
La función `resumen_para_cuota` recalcula desde los puntos y eventos anteriores a
`min(inicio del vencimiento, fin del día de corte)`; las pruebas modifican el
futuro y comprueban que las features anteriores no cambien.

La descarga nueva no certifica retroactivamente la caché histórica ni actualiza
los CSV de predicciones del 1/11. Integrar nuevas features y volver a puntuar
requiere ejecutar el modelo con los cortes correctos y la plantilla nueva.

El GPS se resume desde recorridos; no hay endpoint de resumen semanal según la
consulta privada. Sin señal no equivale a vehículo detenido ni cero km. El perfil
es del vehículo/contrato; no se reconstruyen ubicaciones personales o rutinas.

## Alcance declarado del Entregable 2

Texto para la presentación y el repositorio: «Para el Entregable 2 usamos exactamente las 702 cuotas de la
plantilla nueva y reutilizamos las probabilidades por cuota calculadas con datos hasta el 1/11, anteriores a todos
los vencimientos (2 al 15/11). La semana nueva de GPS (2 al 8/11), que el reto permitía, quedó descargada solo en
parte (16 de 498 unidades) y no se incorporó al modelo. No afirmamos que el modelo esté validado para el objetivo
por cuota ni que el GPS mejore la predicción: el intervalo de la comparación incluye cero. La trazabilidad temporal
por cuota (`fecha_max_datos`) queda pendiente y se declara así».

Estado de ese entregable al 2/12: plantilla de 702 filas incorporada (`datos_locales/plantilla_entregable_2.csv`),
CSV generado en `outputs/entregas/entregable_2.csv` con formato validado y 702 filas en el orden de la plantilla.
El número de cuota se compara como texto sin el sufijo decimal («50.0» equivale a «50»).

## Estado encontrado y límites

- Hay salidas v18.1.2: 492 probabilidades por contrato, 984 por cuota y 98 alertas.
- Se encontró la plantilla original de 492 filas. No apareció la nueva de 702 en
  los CSV del proyecto ni en `kaggle_v18_1_2.zip` o `results (5).zip`.
- La metadata local `datos_locales/gps_nuevo/descarga.json` informa una sola
  unidad completada. La semana nueva aún no cubre todo el universo ni está
  integrada en los scores existentes.
- La auditoría declara `cache_legacy_no_certificada`: verificar procedencia y
  disponibilidad temporal del GPS antes de presentar validez analítica.
- Los backtests históricos importados son por contrato. Su recall no representa
  el resultado oficial de noviembre ni el de 702 cuotas. El intervalo exportado
  incluye cero; no afirmar que el GPS mejora de forma concluyente.
- Se eliminaron coordenadas por hash, kilómetros y atrasos inferidos del texto,
  interpolaciones de historial, porcentajes descriptivos fijos e intervalos
  inventados. Los campos no medidos quedan vacíos. HGB conserva su nombre, sin
  etiquetarlo como LightGBM. Una media de PR-AUC no se muestra como PR-AUC global.
- Ya no se escriben CSV/JSON reales en el directorio público del frontend ni se
  usa un respaldo estático que ignore los filtros de la API.
- El agente de construcción y los límites de lo que hizo se registran en
  `AGENTE_IA.md`; el bosquejo de láminas y demo está en
  `ENTREGA_HACKCIS_BORRADOR.md`.

## Negocio y uso responsable

Las consultas privadas confirman cuota semanal de **S/ 500–570**, unos **40 clientes
activos por ejecutivo al día**, mayoría de conductores de taxi por aplicativo y
cobranza por WhatsApp, llamadas y visitas. Operativamente hay mora desde el primer
día; el objetivo analítico usa 7 días. No confundir esas dos definiciones.

No se proporcionó una pérdida media por terminación anticipada. Toda estimación
debe declarar sus supuestos; no convertir un score en soles recuperados ni
confundir cuotas en riesgo con recuperaciones causadas por la solución. Existe
historial interno de terminaciones, fuera del dataset; sirve como próximo paso.

Millennium usa ERP propio. No exige conector real: basta una API o proceso por
lotes documentado. Un piloto de 4 semanas puede comparar mora nueva por cuota,
pagos confirmados y tiempo de gestión entre grupos con y sin priorización,
manteniendo recursos comparables y registrando las acciones realizadas.

Cada alerta debe explicar motivo y acción en lenguaje de cobranzas. No bloquear
vehículos ni aplicar sanciones automáticas. La decisión es humana.

Kaggle y asistentes están permitidos según la corrección privada posterior, con
notebook y dataset privados y sin compartir datos fuera del equipo. Al cierre se
eliminan las copias. No se realiza esa eliminación automáticamente en esta tarea.

## Guion de la entrega

Sugerencia para las 7 láminas: (1) problema y usuario, (2) datos y cortes sin fuga,
(3) señales y ejemplo ficticio de motivo/acción, (4) comparación honesta con solo
pagos y sus límites, (5) cambio a 702 cuotas y adaptación, (6) operación, capacidad,
supuestos económicos y piloto, (7) demostración, arquitectura y trabajo del agente.

Video de 60 segundos: 0–10 problema; 10–25 tablero y alerta con datos ficticios;
25–40 comparación pagos/GPS y límites; 40–50 dos entregables y cambio por cuota;
50–60 decisión humana y siguiente paso. El PDF y el video finales aún deben
producirse y enviarse; esta guía es su preparación, no esos artefactos.
