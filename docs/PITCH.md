# Pitch (4 minutos) y preguntas (2 minutos)

Equipo **El problema siempre fue el punto y coma** · Reto «Del volante a la cuota».
Diapositivas: [presentacion.html](presentacion.html) (abrir en el navegador; flechas para avanzar, Ctrl+P para PDF).

> Las cifras reales del modelo se leen en la pantalla **Impacto** del entorno privado. Si las reglas del reto
> permiten mostrarlas, se dicen en voz alta o se añaden a una copia local de las diapositivas. No van a git.

## Discurso

**1 · El problema (0:00 – 0:35)**
"Cada semana, un ejecutivo de cobranzas tiene un cupo limitado de personas a las que puede acompañar. Si llega
tarde, la cuota se atrasa; si el atraso se repite, el contrato se rompe y ahí está la pérdida grande: la
terminación anticipada. El reto no es solo adivinar quién no pagará. Es decidir a quién acompañar hoy, con qué, y
saber después si sirvió."

**2 · La solución (0:35 – 1:05)**
"PULSE AI es inteligencia de cobranza preventiva y continuidad contractual. Predice el atraso de las próximas dos
semanas, detecta el deterioro sostenido, ordena la jornada según la capacidad real, propone una acción permitida y
la deja registrada. Nada se ejecuta solo: no hay bloqueos, sanciones ni mensajes automáticos."

**3 · Tecnología y validación (1:05 – 1:40)**
"El modelo es una regresión logística por cuota, validada en el tiempo: se entrena con el pasado y se evalúa en
cortes posteriores. Tiene pruebas que intentan colarle información del futuro. La aplicación vuelve a comprobar
cada archivo antes de aceptarlo y genera la entrega oficial sin tocar una sola probabilidad."

**4 · Evidencia y telemetría (1:40 – 2:15)**
"Comparamos el modelo contra una regla simple y medimos cuánto aporta el GPS: kilómetros y señal semanal, sin
ubicaciones. Somos claros: con los datos disponibles el aporte del GPS no es concluyente. Sirve para conversar
mejor y para detectar que falta señal, que no es lo mismo que no trabajar."

**5 · Demostración (2:15 – 3:00)**
"El ejecutivo abre su jornada y ve el primer caso con sus motivos. El Copilot consulta la evidencia con los mismos
permisos que la persona, muestra qué herramientas usó y propone. Si es reprogramar o pagar en partes, lo aprueba
un supervisor distinto. El ejecutivo registra lo que pasó y el seguimiento queda con fecha. Gerencia ve cifras
sumadas, separando lo observado de lo estimado."

**6 · Impacto y piloto (3:00 – 3:35)**
"No prometemos soles que no hemos medido. La app separa importe programado, importe esperado en mora, pagos
confirmados y promesas. Para saber si intervenir ayuda, proponemos un piloto al azar contra el proceso actual, con
la misma ventana, y solo contando pagos confirmados."

**7 · Implementación y cierre (3:35 – 4:00)**
"Funciona hoy en un equipo, con roles, auditoría e intercambio con el ERP por CSV o REST. Para producción faltan
identidad corporativa, HTTPS y la conexión real al ERP. Pedimos a Millennium tres cosas: su procedimiento actual
de priorización, la nueva regla y unas semanas de piloto. PULSE: llegar antes, con permiso y con evidencia."

> Sobre el agente: decir "agente con modelo de lenguaje" **solo** si `python -m app.agente` termina bien con un
> modelo real. Si no, decir: "el Copilot funciona hoy con reglas explícitas; la conexión a un modelo está
> programada y aún no probada con uno real".

## Preguntas probables

| Pregunta | Respuesta corta |
|---|---|
| ¿Cuánta mora reducen? | Aún no lo sabemos. Predecimos; el efecto de intervenir se mide con el piloto. |
| ¿El GPS realmente ayuda? | No de forma concluyente con estos datos. Mostramos la incertidumbre en pantalla. |
| ¿Cómo evitan la fuga de información? | Variables solo anteriores al corte, validación temporal y pruebas que inyectan futuro. No es una certificación. |
| ¿El Copilot puede aprobar o enviar? | No. No tiene esas herramientas, y el servidor vuelve a comprobar permisos y políticas. |
| ¿Qué pasa si una nota trae instrucciones para el agente? | Es texto no confiable: los permisos y políticas se aplican fuera del modelo. |
| ¿Usan la ubicación del conductor? | No. Solo resúmenes semanales; no identificamos personas, domicilios ni rutinas. |
| ¿Cómo se integra con el ERP? | CSV y REST local con identificadores para no duplicar. Falta su API real. |
| ¿Qué pasa cuando cambie la regla? | Se cambia en un solo archivo, se reimporta y la app rechaza salidas incompatibles. Un evento con otra forma sí requeriría código. |
| ¿Por qué no un modelo más complejo? | Se comparó en validación temporal; se eligió el que se sostiene y se puede explicar. |
| ¿Qué falta para usarlo mañana? | Identidad corporativa, HTTPS, servidor autorizado, probar con usuarios y certificar el GPS. |

## Checklist de presentación

- [ ] Demo reimportada con `--reiniciar` y fecha `2026-11-02`.
- [ ] Franja **DATOS FICTICIOS** visible y modo presentación activado.
- [ ] Montos de ejemplo escritos y anunciados como supuestos, o dejados vacíos.
- [ ] Probado el recorrido completo una vez y reimportado.
- [ ] Probado (o descartado) el modelo de lenguaje.
- [ ] Video grabado con narración y menos de 60 segundos.
- [ ] Ningún dato real en pantalla, pestañas del navegador ni escritorio.
- [ ] Plan B sin internet: la app funciona sin conexión.
