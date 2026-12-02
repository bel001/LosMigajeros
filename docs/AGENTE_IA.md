# Agente de IA del equipo: registro de construcción

Este documento registra el uso de Codex como agente de construcción del equipo.
**No describe un agente desplegado en la aplicación ni decisiones automatizadas de
cobranza.** La aplicación solo prepara un borrador para revisión humana.

## Rol y herramientas

- Recorrió la rama `pulse_cite_pr`, el pipeline, la API, el tablero y las reglas
  de Millennium para mapear el cambio de contrato a cuota.
- Usó búsquedas locales, PowerShell, Python/Pandas, edición del repositorio y un
  navegador Chromium local para revisar los flujos.
- La consulta web se limitó a las páginas públicas de HACK[CIS]. No se enviaron
  tokens ni datos de clientes a un servicio externo durante este trabajo.

## Trabajo realizado en esta iteración

- Añadió una agenda que agrupa las dos cuotas en una tarea por cliente cuando
  existe un Entregable 2 válido de 702 filas.
- Conservó los scores separados por cuota y aisló la prioridad operativa para que
  no cambie el CSV evaluado.
- Añadió un borrador genérico sin envío y un registro local por cuota para revisar
  fechas declaradas frente al límite temporal permitido.
- Dejó el flujo bloqueado y explicable cuando falta la plantilla oficial; no
  genera una plantilla ni inventa probabilidades.

## Por qué se usó y cómo revisar su resultado

El agente ayudó a mantener alineados el formato del reto, la validación local, la
API y la interfaz durante un cambio de unidad de evaluación. El equipo debe
revisar el diff, ejecutar la preparación con la plantilla oficial, confirmar las
702 correspondencias y revisar `auditoria_temporal_2.csv` antes de presentar el
archivo. Una fecha declarada compatible no demuestra qué datos incorporó el
entrenamiento.

No se debe afirmar que Codex entrenó el modelo, validó el Recall oficial o
completó la descarga GPS: esas tareas no ocurrieron en esta iteración.
