# Roles y permisos

La matriz vive en `app/permisos.py` y el servidor la aplica en cada petición. Lo que no aparece se deniega. La
pantalla **Administración → Permisos** la muestra tal como se aplica.

| Acción | Ejecutivo de cobranzas | Supervisor de cobranzas | Gerente de riesgo y cobranzas | Administrador |
|---|---|---|---|---|
| Ver la cartera y el plan | Propios | Su equipo | — | — |
| Abrir la ficha de un contrato | Propios | Su equipo | — | — |
| Registrar gestiones y seguimientos | Propios | Su equipo | — | — |
| Crear, editar y enviar propuestas | Propios | Su equipo | — | — |
| Aprobar, rechazar o devolver (las especiales, solo supervisión) | Propios | Su equipo | — | — |
| Gestionar casos de continuidad | Propios | Su equipo | — | — |
| Confirmar pagos reportados | — | Su equipo | — | — |
| Reasignar contratos | — | Su equipo | — | — |
| Control de operaciones del equipo | — | Su equipo | — | — |
| Exportar gestiones | — | Su equipo | — | — |
| Importar y exportar con el ERP | — | Su equipo | — | — |
| Resultados e indicadores agregados | — | Su equipo | Agregado | — |
| Iniciar y terminar el piloto | — | — | Agregado | — |
| Cambiar montos y supuestos del negocio | — | — | Agregado | — |
| Consultar a PULSE Copilot | Propios | Su equipo | Agregado | — |
| Ver la versión del modelo y sus verificaciones | — | Sí | Sí | Sí |
| Ver entregables del reto, avance del GPS y métricas del backtest (sin datos individuales) | — | Sí | Sí | Sí |
| Ejecutar el modelo y descargar su entrega ([API](API_MODELO.md)) | — | — | — | Sí |
| Probar un cambio de regla con datos ficticios (pantalla Reglas) | — | — | Agregado | Sí |
| Cambiar la fecha operativa | — | — | Sí | Sí |
| Administrar usuarios y equipos | — | — | — | Sí |
| Consultar la auditoría | — | — | — | Sí |
| Estado de servicios, integraciones y calidad de datos | — | — | — | Sí |

**Propios**: contratos asignados a la persona. **Su equipo**: contratos del equipo. **Agregado**: solo cifras
sumadas, sin contratos individuales. **Sí**: configuración, sin datos financieros. Única excepción: quien ejecuta el
modelo descarga su `entrega.csv` (código y probabilidad por contrato); cada ejecución y descarga queda auditada.

## Reglas adicionales

- Una acción especial (reprogramar, pago en partes, plan de continuidad) la aprueba un supervisor distinto de
  quien la creó y de quien la envió.
- Cambiar la acción o la razón después de aprobar anula la aprobación.
- No se ejecuta ninguna propuesta pendiente, devuelta o rechazada.
- Reasignar no puede superar la capacidad diaria y no mueve casos ya atendidos; queda auditado con su motivo.
- Nadie puede cambiar su propio rol ni desactivarse; cambiar rol, equipo o contraseña cierra las sesiones.
- Pedir por número un contrato ajeno responde como si no existiera.
- El Copilot usa exactamente estos permisos: sus herramientas vuelven a comprobarlos.
- El conector del ERP (con `PULSE_ERP_TOKEN`) solo accede a las rutas `/api/erp/`.

## Pantallas por rol

| Rol | Inicio | Otras |
|---|---|---|
| Ejecutivo | Mi jornada | Cartera y plan, compromisos, continuidad, Copilot |
| Supervisor | Control de operaciones | Aprobaciones, cartera, continuidad, Copilot, compromisos, impacto, integraciones, reto |
| Gerente | Inteligencia de cartera | Impacto, piloto, reglas y supuestos, Copilot, modelo, reto |
| Administrador | Usuarios | Permisos, sistema, auditoría, reglas (prueba de cambios), modelo, reto |
