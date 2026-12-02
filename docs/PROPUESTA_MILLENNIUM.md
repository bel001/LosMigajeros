# Propuesta para Millennium: línea base, valor, acciones y fecha de vencimiento

Responde a las cuatro aclaraciones de Millennium del 1/12/2026. Las cifras de la cartera real no van en este
archivo (va a git): se calculan en local y se muestran en las láminas como agregados.

## 1. Línea base de comparación

Millennium pidió compararnos contra un modelo construido **solo con el historial de pagos**, no contra su criterio
interno. El backtest ya lo hace en los mismos cortes y con la misma definición de evento:

| Referencia | Qué usa | Dónde está |
|---|---|---|
| **Regla simple** | Ordena por cuotas abiertas, atraso de la última cuota y fracción de cuotas con 7+ días | `config.yaml → modelo.regla_simple` |
| **Solo pagos** | El mismo algoritmo con variables de pagos únicamente | `modelo/pulse/` (M1_pagos) |
| **Pagos + GPS** | El modelo elegido | `modelo/pulse/` (M3_pagos_gps) |

El valor que agrega PULSE es la diferencia frente a esas referencias en **Recall@20 %** (la métrica del reto). La
**precisión** se reporta solo como complemento y con su definición: de las alertas del 20 % de mayor riesgo, qué
parte terminó en 7+ días de atraso, en promedio de los cortes del backtest histórico por contrato. No es la
evaluación oficial de noviembre ni la de las 702 cuotas.

## 2. Valor en soles: supuestos explícitos y tres escenarios

Millennium no comparte terminaciones ni recuperación: son datos sensibles. El cálculo usa supuestos propios.

**Fórmula por periodo de alertas**

```
valor protegido = alertas correctas × P(salida | 7+ días) × saldo en riesgo × (1 − recuperación) × salidas evitadas
```

| Parámetro | Fuente | Conservador | Medio | Optimista |
|---|---|---|---|---|
| Alertas correctas | Precisión del backtest × alertas del periodo | dato del modelo | dato del modelo | dato del modelo |
| P(salida \| 7+ días) | **Supuesto del equipo** | 5 % | 10 % | 20 % |
| Saldo en riesgo por salida | Cuota semanal S/ 500–570 (dato de Millennium) × semanas de saldo (**supuesto**) | 26 semanas | 52 semanas | 78 semanas |
| Recuperación del saldo tras la salida | **Supuesto del equipo** | 70 % | 50 % | 30 % |
| Salidas evitadas por gestionar a tiempo | **Supuesto del equipo** | 5 % | 15 % | 25 % |

Reglas del cálculo:
- Se presentan los tres escenarios, nunca una cifra única.
- Ningún escenario es un resultado observado: el efecto de intervenir solo lo mide un piloto con grupo de control
  ([PILOTO.md](PILOTO.md)).
- El costo de gestionar (horas de ejecutivo) se resta aparte; en la app se configura en **Reglas**.

## 3. Acciones: el catálogo real de Millennium y lo nuevo

**Catálogo actual de Millennium** y cómo lo usa PULSE (`config.yaml → politicas`):

| Herramienta de Millennium | En PULSE | Aprobación |
|---|---|---|
| Recordatorio el día anterior al vencimiento | Proceso actual (grupo de control del piloto) | — |
| WhatsApp, llamadas y visitas según el riesgo | Guiones de llamada y plantillas de WhatsApp para copiar; orden según el riesgo | — |
| Acuerdo de pago: fraccionamiento de la cuota | **Acordar fraccionamiento de la cuota** (POL-06) | Supervisión |
| Refinanciamiento (se aprueba 5 a 7 días después del vencimiento) | **Proponer refinanciamiento** (POL-05) | Supervisión |

**Mecanismos nuevos que propone PULSE**, en el formato que pidió Millennium:

| Mecanismo | En qué caso aplica | Costo para la operación | Efecto esperado (por medir en el piloto) |
|---|---|---|---|
| **Contacto preventivo 2 a 3 días antes** (POL-01) | Contratos al día con riesgo alto o deterioro reciente; no a toda la cartera | Un contacto adicional por caso, dentro del cupo de 40 clientes por ejecutivo y día (reserva del 20 % del plan) | Detectar la dificultad antes del vencimiento y llegar al fraccionamiento sin atraso |
| **Plan de continuidad** (POL-07) | Deterioro sostenido: dos o más cuotas seguidas con 7+ días | Revisión conjunta con supervisión (tiempo por caso: supuesto a medir en el piloto) | Ordenar refinanciamiento o fraccionamiento antes de que la mora lleve a la salida |
| **Revisión del rastreador** (POL-04) | Varias semanas sin señal GPS | Una solicitud técnica; no es una gestión de cobranza | Evitar interpretar falta de señal como falta de trabajo |
| **Mover la fecha de vencimiento** (punto 4) | Ver abajo | Cambio administrativo por contrato | Menos atraso temprano si el cobro coincide con el ingreso |

Ninguna acción es automática ni sancionadora; las especiales las aprueba una persona de supervisión distinta de
quien las propone.

## 4. Fecha de vencimiento alineada con el ingreso del conductor

**Qué miramos.** Con el Excel de cuotas y pagos, para las cuotas observables hasta el corte (sin las refinanciadas):
la tasa de 7+ días de atraso y el pago a tiempo según el **día de la semana del vencimiento**, y en qué días se
completan los pagos. Script: `scripts/analisis_dia_vencimiento.py`; el resultado queda en
`datos_locales/analisis_dia_vencimiento.txt` (fuera de git).

**Qué encontramos (descriptivo).** Las cuotas que vencen en lunes muestran menos atraso de 7+ días y más pago a
tiempo que las que vencen de martes a sábado. La diferencia, con un intervalo calculado remuestreando contratos,
**incluye cero**: es un indicio, no una prueba. El grupo de vencimiento en domingo es demasiado pequeño para
concluir. La asociación puede deberse a otras características de esos contratos.

**Cómo identificar a los clientes.** Contratos con dos o más cuotas recientes en 7+ días cuyo pago se completa,
de forma repetida, unos días después del vencimiento y en un mismo día de la semana: ese día sugiere su ciclo de
liquidación.

**Cómo implementarlo.** Ofrecerlo dentro del refinanciamiento que ya existe: el ejecutivo propone el nuevo día,
supervisión lo aprueba y el cambio se registra en el ERP. PULSE solo sugiere el caso y el día candidato.

**Cómo medirlo.** En el piloto, comparar la mora nueva por cuota entre clientes con fecha ajustada y un grupo de
control comparable, durante al menos cuatro semanas.
