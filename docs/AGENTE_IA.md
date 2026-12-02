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

## Iteración del 1 y 2 de diciembre: integración, Entregable 2 y demo pública

Agente: Claude Code (Anthropic), usado desde la aplicación de escritorio con acceso al repositorio local, a una
terminal y a un navegador local para revisar la interfaz con datos ficticios.

**Qué hizo**
- Fusionó `pulse-producto` (login, roles, Copilot, modelo) con el trabajo del reto de `pulse_cite_pr` en una rama
  nueva, resolvió los conflictos y separó la configuración del reto en `config_reto.yaml`.
- Añadió la pantalla **Reto** y su ruta con permiso propio, sin datos individuales y sin leer datos reales en la demo.
- Diagnosticó por qué el Entregable 2 no se generaba (número de cuota «50.0» frente a «50»), lo corrigió con una
  prueba y generó el CSV de 702 filas con la plantilla oficial.
- Preparó la demo pública (Dockerfile, `render.yaml`, cookie Secure, dominio permitido, límite por minuto) y
  corrigió el límite cuando bloqueó la carga de la página en Render.
- Reescribió el README y esta documentación.

**Cómo lo verificó el equipo**
- Pruebas automáticas (`python -m pytest -q`), incluidas las nuevas de despliegue y de la pantalla Reto.
- Revisión de cada pantalla en el navegador con la base ficticia, y del CSV del Entregable 2 contra la plantilla
  (702 filas, mismas columnas y orden, probabilidades entre 0 y 1).
- Antes de cada commit se comprobó que no entrara ningún CSV, Excel, base de datos ni `datos_locales/`.

**Lo que no hizo**
- No entrenó ni recalibró el modelo, no completó la descarga del GPS de la semana nueva y no certificó la
  trazabilidad temporal. No envió datos de clientes a servicios externos; la demo pública usa solo datos ficticios.
