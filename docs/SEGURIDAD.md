# Seguridad

## Controles implementados

| Área | Control |
|---|---|
| Red | Escucha solo en `127.0.0.1`; valida `Host`; sin páginas de documentación de la API |
| Contraseñas | Argon2id; mínimo 10 caracteres; nunca se pasan como argumento ni se devuelven |
| Sesiones | Token aleatorio en cookie `HttpOnly`, `SameSite=Strict`; en la base solo su huella; vencen, expiran por inactividad y se revocan al salir o al cambiar rol, equipo o contraseña. `Secure` con `servidor.https: true` |
| Fuerza bruta | Límite de intentos fallidos por correo y ventana de tiempo; mismo tiempo de respuesta si el correo no existe |
| CSRF | Toda escritura exige JSON, mismo origen y cabecera `X-CSRF` de la sesión |
| Autorización | Denegación por defecto; cada ruta declara su acción y se filtra por contratos propios o del equipo ([ROLES.md](ROLES.md)) |
| Agente | Sus herramientas vuelven a comprobar los permisos; solo tres escriben y ninguna aprueba ni ejecuta |
| Entradas | Validación de tipos y tamaños; consultas SQL con parámetros; CSV exportado sin fórmulas |
| Interfaz | Sin `innerHTML`; `Content-Security-Policy: default-src 'self'`; sin recursos externos |
| Errores | Mensajes sin detalle interno ni eco de lo enviado |
| Caché | La API responde `no-store`; el service worker guarda solo la interfaz |
| Auditoría | Accesos, cambios de usuarios, propuestas, reasignaciones, continuidad, ERP y reloj |
| Demostración | Cuentas ficticias y acceso rápido solo si los datos son ficticios |

Las pruebas están en `tests/test_seguridad.py`.

## Cuentas

Entorno privado (datos reales): no existe ninguna cuenta hasta crearla en la consola.

```powershell
python -m app.usuarios crear --correo persona@empresa.pe --nombre "Nombre" --rol admin
```

La contraseña se escribe en la consola y no se muestra. El resto de cuentas se crea desde **Usuarios**.

Entorno de demostración: la importación `--demo` crea cuentas `@demo.pulse` con una contraseña **pública a
propósito** (`config.yaml`, sección `demo`). No sirven con datos reales.

## Límites antes de producción

1. Proveedor de identidad de la empresa y segundo factor.
2. HTTPS detrás de un proxy y despliegue en un servidor autorizado. Hoy no debe exponerse en red.
3. Auditoría inalterable: es una tabla SQLite editable por quien tenga el archivo.
4. Cifrado del disco o de la base, copias de seguridad y política de retención.
5. El conector del ERP usa una sola credencial compartida, sin rotación; un pago importado se da por confirmado.
6. El límite de intentos es por correo: no hay límite por origen ni bloqueo distribuido.
7. No se hizo una prueba de intrusión independiente ni un análisis automático de dependencias.
8. Registro del banco de datos personales y revisión legal (Ley 29733).
