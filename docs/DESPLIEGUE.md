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

## Demostración pública en Render (gratis, solo datos ficticios)

El repositorio trae `Dockerfile`, `.dockerignore` y `render.yaml`. La imagen nunca incluye `datos_locales/` ni
`outputs/`. Al arrancar genera datos ficticios nuevos (la demo se reinicia sola en cada arranque) y la app:

- se niega a arrancar si la base no es de demostración (`origen` distinto de `demo`);
- marca la cookie de sesión como Secure (Render sirve HTTPS);
- solo acepta el dominio público (`RENDER_EXTERNAL_HOSTNAME`, que Render define, o `PULSE_HOSTS`);
- limita a `PULSE_LIMITE_POR_MINUTO` peticiones por minuto y origen (300 por defecto; solo cuentan las llamadas a /api).

Pasos: en Render, **New → Blueprint**, conectar GitHub, elegir el repositorio y la rama `main`. Render lee
`render.yaml` y construye la imagen. El plan gratuito duerme el servicio sin visitas: la primera carga tarda.

Sin `PULSE_DEMO_PUBLICA=1` nada cambia: la app sigue escuchando solo en `127.0.0.1`.

## Producción

Ver los límites en [SEGURIDAD.md](SEGURIDAD.md) y [LIMITACIONES.md](LIMITACIONES.md).
