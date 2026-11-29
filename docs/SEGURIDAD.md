# Seguridad y roles

## Lo que hay hoy

- El servidor escucha solo en `127.0.0.1`, valida el encabezado `Host` y exige JSON y mismo origen para escribir.
- Usuarios **ficticios** definidos en `config.yaml`, elegidos en un selector y enviados en la cabecera
  `X-Usuario`. El servidor valida lo que cada rol puede hacer:

| Acción | Ejecutivo | Supervisión |
|---|---|---|
| Analizar, proponer, enviar, registrar gestiones | Sí | Sí |
| Aprobar o rechazar acciones normales | Sí | Sí |
| Aprobar o rechazar acciones especiales | No | Sí, si no la envió esa misma persona |
| Confirmar pagos | No | Sí |

- Ninguna propuesta se ejecuta sin aprobación registrada. Cada paso guarda responsable, rol, fecha y comentario;
  la propuesta guarda la política aplicada y las herramientas consultadas.

## Lo que NO hay (los roles no son seguridad)

Cualquiera con acceso al equipo puede elegir cualquier usuario o escribir la cabecera a mano. Antes de usarlo en
producción falta:

1. Autenticación real (el proveedor de identidad de la empresa) con sesiones firmadas; eliminar `X-Usuario`.
2. Autorización por usuario y cartera: que cada ejecutivo vea solo sus contratos.
3. HTTPS y despliegue en un servidor autorizado; hoy no debe exponerse en red.
4. Registro de auditoría inalterable (hoy es una tabla SQLite editable por quien tenga el archivo).
5. Autenticación del conector del ERP: hoy un pago importado del ERP se da por confirmado.
6. Cifrado del disco o de la base, copias de seguridad y política de retención y borrado.
7. Registro del banco de datos personales y revisión legal (Ley 29733).

## Datos

Los datos reales solo viven en `datos_locales/` (fuera de git) en equipos autorizados. De
`oof_validacion.csv` se guardan agregados por corte, nunca resultados por cliente. Del comentario del Excel solo
se guarda si dice «Refinanciada». Al cierre: `python cleanup.py`.
