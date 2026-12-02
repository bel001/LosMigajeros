# Despliegue

## Hoy: un equipo

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt
```

```powershell
python -m app.importar --demo
```

```powershell
python -m app
```

La app escucha solo en `127.0.0.1` y no hay despliegue público.

En un Android conectado por cable, con depuración USB: `adb reverse tcp:8000 tcp:8000` y abrir
`http://localhost:8000`. No se probó en un teléfono físico.

## Entorno privado

1. Equipo autorizado, disco cifrado, datos en `datos_locales/`.
2. Respaldar `datos_locales/pulse.db` antes de actualizar o reimportar.
3. `python -m app.importar --desde <carpeta> --sin-valores`.
4. Crear el primer administrador (`python -m app.usuarios crear --rol admin …`) y desde la app las demás cuentas.
5. Gerencia configura la cuota de referencia y, si corresponde, la simulación histórica.

## Demostración pública (no realizada)

Solo con datos ficticios, y requiere antes: HTTPS con un proxy, `servidor.https: true`, agregar el dominio a
`hosts_permitidos`, cambiar el host fijo `127.0.0.1` de `app/__main__.py` (o publicar a través del proxy en el
mismo equipo), reiniciar los datos periódicamente porque las cuentas de demostración son públicas, y límite de
peticiones por origen. Publicarlo es una decisión del equipo.

## Producción

Ver los límites en [SEGURIDAD.md](SEGURIDAD.md) y [LIMITACIONES.md](LIMITACIONES.md).
