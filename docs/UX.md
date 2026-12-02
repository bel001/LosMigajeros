# Experiencia de usuario

## Revisión heurística (29-11-2026, con datos ficticios)

Revisión hecha por el equipo de desarrollo en un navegador, en tamaño escritorio y teléfono. **No son pruebas con
usuarios.** Severidad: 1 leve · 2 molesta · 3 impide o confunde.

| Heurística | Lo que funciona | Problema abierto | Sev. |
|---|---|---|---|
| Estado visible | Fecha operativa y simulación en la cabecera; franja de datos ficticios; pasos de cada propuesta | La lista de la jornada no indica cuándo se actualizó | 1 |
| Lenguaje del usuario | Niveles con texto y forma; acciones en lenguaje de cobranza | "Preventivo", "alerta oficial" y "caída sostenida" requieren inducción | 2 |
| Control y deshacer | Propuestas editables; cerrar hojas | Una gestión registrada no se puede corregir ni anular | 3 |
| Consistencia | Mismas tarjetas, niveles y botones en todos los roles | "Cartera" nombra pantallas distintas para ejecutivo y gerencia | 1 |
| Prevención de errores | Una promesa exige fecha y monto; no se admiten duplicados; el piloto se confirma dos veces | Reasignar no pide una segunda confirmación | 1 |
| Reconocer antes que recordar | Preguntas sugeridas; evidencia junto a la propuesta | — | — |
| Eficiencia | «Atender el siguiente»; anterior y siguiente | Sin atajos de teclado; la jornada de 40 casos no tiene buscador propio | 2 |
| Diseño sobrio | Sin adornos; rojo y ámbar solo para riesgo y avisos | La ficha es densa y la barra de acciones tapa contenido en pantallas bajas | 2 |
| Recuperación de errores | Mensajes en español con el motivo | — | — |
| Ayuda | Notas junto a cada cálculo | No hay guía de primer uso | 2 |

## Accesibilidad

Hecho: enlace para saltar al contenido, botón para saltar de la lista a la ficha, foco visible, objetivos táctiles
de 44 px, etiquetas en formularios, estado de avisos anunciado, niveles que no dependen solo del color, tema claro
y oscuro, menos movimiento si el sistema lo pide.

Pendiente: probar con lector de pantalla, medir contraste de forma automática y probar en un teléfono físico.

## Protocolo de prueba con usuarios (sin ejecutar)

**Participantes:** idealmente 3 ejecutivos, 1 supervisor y 1 gerente. **Datos:** solo ficticios. Pedir pensar en
voz alta, sin ayudar. Reiniciar la demo entre participantes.

| # | Rol | Tarea (se lee tal cual) | Se logra si |
|---|---|---|---|
| 1 | Ejecutivo | "Encuentra a quién debes contactar ahora." | Abre el primer caso de la jornada |
| 2 | Ejecutivo | "Explica por qué ese contrato está en riesgo." | Nombra al menos un motivo y distingue contrato de próxima cuota |
| 3 | Ejecutivo | "Pregúntale al Copilot qué información falta." | Obtiene la respuesta y ubica las herramientas usadas |
| 4 | Ejecutivo y supervisor | "Pide aprobación para una opción especial." / "Decídela." | La propuesta queda enviada y luego decidida |
| 5 | Ejecutivo | "Registra que llamaste y prometió pagar el jueves." | Gestión con fecha y monto |
| 6 | Ejecutivo | "¿Cuándo debes revisar ese compromiso?" | Dice la fecha correcta |
| 7 | Gerente | "¿Qué impacto está comprobado y qué es simulación?" | Distingue observado, estimado y simulado |

**Registrar por tarea:** tiempo, logrado sin ayuda (sí / con ayuda / no), errores, y una pregunta de comprensión.
**Al final:** "¿Qué te generó dudas?" y facilidad de 1 a 5.

| Participante | Tarea | Tiempo (s) | Resultado | Errores | Comentario |
|---|---|---|---|---|---|
| | | | | | |
