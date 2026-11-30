# Pilotos

El modelo **predice**; solo un piloto puede decir si **intervenir** ayuda.

## Piloto A · priorización

¿Ordenar con PULSE capta más casos que el procedimiento actual con la misma capacidad?

**Estado: en espera de información de Millennium.** Hace falta saber cómo priorizan hoy. No está implementado.

## Piloto B · intervención (implementado, sin resultados)

| Elemento | Definición |
|---|---|
| Unidad | Contrato de la semana |
| Grupos | **PULSE** (escenario, guion, propuestas, contacto anticipado) y **Proceso actual** (recordatorio el día anterior) |
| Asignación | Al azar, estratificada por tipo y nivel, con semilla guardada; persistente |
| Registro | Fecha de inicio, corte, modo del reloj, versión del modelo, regla y políticas |
| Ventana | Las cuotas que vencen en los 14 días siguientes al corte en que entró cada contrato |
| Juicio | Solo cuando toda la ventana pudo llegar a 7 días; antes, "en seguimiento" |
| Sin datos | Si falta alguna cuota de la ventana, no se declara "sin mora" |
| Métrica principal | Contratos con 7 o más días de atraso, con intervalo de la diferencia |
| Secundarias | Pagos **confirmados**, promesas (no son dinero) y cumplidas, contactos por contrato, costo conocido y horas |
| Análisis | Intención de tratar: cuentan todos los asignados |
| Preliminar | Mientras algún grupo tenga menos de 100 casos evaluables |

Lo inicia y termina gerencia. El control no recibe escenario, guion ni propuestas (filtrado en el servidor). Medir
requiere importar semanas siguientes **con el Excel**.

## Amenazas a la validez

- Una misma persona puede atender ambos grupos (contaminación).
- Pagos y promesas dependen del registro, que debe ser igual en ambos.
- El tamaño de muestra (100 por grupo) es un umbral de prudencia, no un cálculo de potencia: falta hacerlo con la
  mora base que confirme Millennium.

## Aprender de las intervenciones

Cada gestión conserva riesgo previo, tipo, canal, momento, responsable, política, resultado, pago confirmado,
promesa cumplida y estado siguiente (**Impacto → Qué intervenciones se hicieron y qué pasó**). Es descriptivo: no
hay modelos causales ni de *uplift*.
