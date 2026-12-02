# Estado por componente y limitaciones

Categorías: **Probado** (implementado y probado) · **Sin probar** (implementado, pendiente de prueba) · **Parcial** ·
**Bloqueado** (por información externa) · **No implementado**.

| Componente | Estado | Qué falta |
|---|---|---|
| Importación v18.1 y verificaciones | Probado | — |
| CSV oficial y su informe | Probado | Validación estructural, no metodológica |
| Sesiones, roles y permisos | Probado | Identidad corporativa, segundo factor, HTTPS |
| Mi jornada, ficha, operaciones, gerencia, administración | Probado (API automática; interfaz revisada a mano) | Pruebas con usuarios reales |
| Reloj operativo y simulación | Probado | — |
| Plan persistente y reasignación | Probado | Calendario de feriados y ausencias |
| Propuestas y aprobaciones | Probado | — |
| Copilot con reglas | Probado | — |
| Copilot con modelo de lenguaje | Sin probar con un modelo real | Configurar `.env` y ejecutar `python -m app.agente` |
| Continuidad (Protect) | Probado | Etiqueta de terminación para medir su valor |
| Preventivos (Prevent) | Probado | — |
| Escenarios de recuperación | Probado | Son simulaciones, sin efecto causal demostrado |
| Economía y simulador | Probado | Cifras reales solo con la cuota configurada; sin costo de terminación |
| Piloto B | Probado en código, sin resultados | Semanas de datos posteriores y cálculo de potencia |
| Piloto A | Bloqueado | Procedimiento actual de priorización |
| Aprendizaje de intervenciones | Parcial | Solo historial descriptivo |
| ERP | Parcial | CSV y REST listos; no hay un ERP real ni API documentada |
| GPS | Parcial | Certificar desde datos crudos; comparar v18.2 |
| Cambio de regla anunciado (702 cuotas) | Incorporado en `pipeline/` | Confirmar redondeo del top y desempate con Millennium |
| PWA en teléfono físico | Sin probar | — |
| Pruebas de usabilidad | No implementado | Protocolo listo en [UX.md](UX.md); sin participantes |
| Demostración pública (Render) | Desplegada con datos ficticios | Solo demo: el uso real sigue siendo local ([DESPLIEGUE.md](DESPLIEGUE.md)) |
| Entregable 2 (702 cuotas) | CSV generado; formato validado | Trazabilidad temporal por cuota; semana nueva de GPS no incorporada |

## Riesgos metodológicos

- La versión del modelo está declarada como candidata no certificada.
- El aporte del GPS no es concluyente.
- Las pruebas de fuga no equivalen a una certificación.
- El indicador de deterioro no está validado contra terminaciones.
- Ningún resultado demuestra que una intervención reduzca la mora.

## Otras limitaciones

- SQLite y un solo proceso: pensado para un equipo, no para muchos usuarios concurrentes.
- La auditoría se puede editar por quien tenga acceso al archivo.
- El filtro de lenguaje y de cifras del agente reduce errores, no los elimina: por eso aprueba una persona.
