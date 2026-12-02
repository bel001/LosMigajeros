# HACK[CIS] · borrador de láminas y demo

Material de preparación, no una entrega final. Completar los campos entre
corchetes solo con cifras ya verificadas por el equipo. No subir datos ni
capturas con códigos reales.

## Láminas (máximo 7)

1. **El problema.** Conductores que pagan la cuota con ingresos del vehículo;
   identificar a tiempo una cuota que puede pasar a mora, para ofrecer una
   gestión de apoyo antes de que ocurra.
2. **Datos y límites.** Pagos históricos y GPS; usar solo información disponible
   antes del corte autorizado y del vencimiento de cada cuota. GPS ausente no es
   cero uso. La semana 2–8/11 no se vuelve a descargar si ya está en caché.
3. **La solución.** Probabilidad por cuota, explicación verificable y agenda con
   una tarea por cliente. Las dos cuotas mantienen sus scores; la bandeja agrupa
   el contacto para evitar duplicarlo.
4. **Evidencia.** Comparación pagos vs. pagos+GPS en el mismo universo y con la
   misma definición de evento. Completar `[Recall@20%]` solo cuando esté calculado
   para la evaluación correcta. Separar el backtest histórico por contrato.
5. **Cambio de regla.** Entregable 1: 492 contratos y corte 1/11. Entregable 2:
   702 cuotas, dos por cliente, mora previa excluida por la plantilla y GPS
   permitido hasta 8/11 respetando el vencimiento de cada cuota. El evento es
   pagar con 7+ días de atraso o seguir impaga al 30/11. Mostrar el CSV final solo
   cuando las 702 filas pasen la validación.
6. **Viabilidad y operación.** Importación por lotes compatible con un ERP; una
   tarea de contacto por cliente, aprobación humana y resultado de gestión
   registrable. Piloto propuesto de cuatro semanas; medir mora nueva por cuota,
   pagos, tiempo de gestión y contactos duplicados. Es una propuesta, no un
   impacto ya observado.
7. **Prototipo y agente.** Recorrido del tablero; Codex apoyó la construcción y
   revisión del flujo, con el trabajo y límites registrados en
   `AGENTE_IA.md`. El equipo valida toda salida. Ninguna gestión se envía sola.

## Guion de video (60 segundos)

- **0–8 s:** “Una alerta solo sirve si cobranzas puede actuar a tiempo y con una
  razón clara.”
- **8–20 s:** abrir la agenda por cliente y mostrar las dos cuotas con scores
  independientes. Usar únicamente la plantilla oficial ya validada o datos
  ficticios señalados como tales.
- **20–33 s:** abrir “Preparar gestión”; mostrar el borrador genérico, las fechas
  y la confirmación de que no se envía automáticamente.
- **33–43 s:** señalar el límite temporal y explicar que falta de señal no se
  interpreta como vehículo detenido. No atribuir mejora al GPS sin evidencia.
- **43–53 s:** mostrar el estado del Entregable 2 y, si ya está completo, descargar
  el CSV y confirmar 702 filas y orden intacto.
- **53–60 s:** cerrar con la propuesta: “score por cuota, una gestión por cliente,
  decisión humana”.

## Bloqueos antes de grabar

- Entregable 2 preparado el 2/12 con la plantilla de 702 cuotas (formato validado,
  trazabilidad temporal pendiente). Revisar el CSV antes de subirlo.
- GPS de la semana nueva: 16 de 498 unidades. Declararlo como no incorporado:
  «reutilizamos las probabilidades por cuota del corte del 1/11». No presentar esa
  semana como cobertura completa ni como señal ya integrada en el modelo.
  Texto completo en `RETO_MILLENNIUM.md`, sección «Alcance declarado del Entregable 2».
- Reemplazar o quitar cualquier métrica entre corchetes que no tenga respaldo del
  mismo universo y corte del reto.
