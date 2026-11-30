# Modelo predictivo: qué entrega y qué no demuestra

## Entrega

La tabla describe la regla vigente (`config.yaml → reglas`); todo ello se cambia con parámetros
([CAMBIO_DE_REGLA.md](CAMBIO_DE_REGLA.md)). El modelo se ejecuta desde este repositorio ([API_MODELO.md](API_MODELO.md)).

| Elemento | Definición |
|---|---|
| Corte | La fecha de corte de la regla vigente (`config.yaml`, `reglas.fecha_corte`) |
| Evento | Alguna cuota de la ventana pagada con 7 o más días de atraso, o impaga a la fecha límite |
| Modelo final | Regresión logística por cuota, v18.1 |
| Probabilidad del contrato | `0,03 + 0,92 × (1 − Π(1 − p de cada cuota))` |
| Alertas oficiales | El 20 % superior del ranking (redondeo hacia arriba) |
| Preventivos | Contratos al día con señales, **fuera** del ranking oficial; comparten la misma capacidad |
| Riesgo en pantalla | Niveles (Muy alto ≥ 0,85 · Alto ≥ 0,60 · Medio ≥ 0,30 · Bajo). Nunca "100 %" |

La aplicación **no modifica probabilidades**: las copia de `entrega.csv`, también en el CSV oficial.

## Qué comprueba la importación

Con una auditoría que declare v18, si algo no coincide no se importa nada: número de contratos y fecha de corte de
la regla, cuotas por contrato, alertas = fracción del ranking, preventivos separados, transformación del contrato,
cuotas dentro del horizonte, backtest y recall iguales a los de las predicciones fuera de muestra, incertidumbre
del GPS de la misma corrida y pruebas de la corrida aprobadas. Las métricas de la pantalla **Impacto** salen de
esos archivos.

## Estado declarado

- La auditoría de la corrida marca la versión como **candidata no certificada**; la app lo muestra.
- La validación de la entrega (`python -m app.entrega`) es **estructural**: formato y coherencia, no calidad
  predictiva.

## GPS

- La app usa un resumen semanal por unidad (kilómetros, horas, señal). Se descarta cualquier otra columna.
- El origen del resumen no está certificado desde los datos crudos, así que **las horas históricas no se muestran
  como evidencia**.
- Falta de señal no es inactividad; trabajar de noche no es negativo.
- No se reprocesaron datos crudos para comparar una v18.2: requiere esos archivos y autorización.

## Afirmaciones que **no** se deben hacer

- Que el GPS aporta una mejora estadísticamente concluyente (el intervalo de la mejora debe mirarse en pantalla).
- Que el modelo ya redujo la mora.
- Que el indicador de deterioro predice terminaciones anticipadas.
- Que el piloto ya recuperó dinero.
- Que el modelo está certificado libre de fuga de información: hay pruebas automáticas, no una certificación.
- Que el escenario de recuperación demuestra el efecto de una acción: es una simulación del modelo.

## Pendientes metodológicos

1. Certificar el GPS desde datos crudos (reprocesamiento causal) y comparar con v18.1.
2. Verificar la plantilla oficial dentro del cuaderno (la app ya la contrasta al generar la entrega).
3. Registrar las versiones de las librerías del entorno de entrenamiento.
4. Conseguir una etiqueta de terminación de contratos.
5. Medir con el piloto el efecto de intervenir; el modelo predice, no estima el efecto.
