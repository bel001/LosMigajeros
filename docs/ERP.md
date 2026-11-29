# Intercambio de gestiones con el ERP

El ERP de Millennium es donde se registran las gestiones y promesas. PULSE puede recibirlas y devolverlas
en CSV (pantalla **Integraciones**) o por REST.

> **Alcance actual:** la app escucha solo en `127.0.0.1` y no tiene contraseña. El ERP, o un conector, debe
> ejecutarse en el mismo equipo o intercambiar archivos. Conectarlo por red requiere antes HTTPS y
> autenticación (pendiente).

## Formato

| Campo | Obligatorio | Valores |
|---|---|---|
| `codigo_cliente` | Sí | Debe existir entre los contratos importados |
| `fecha` | Sí | `AAAA-MM-DD`, `dd/mm/aaaa`, con hora opcional. Sin hora se asume las 12:00 |
| `canal` | Sí | `llamada`, `whatsapp`, `visita`, `otro` (también `telefono`, `wsp`, `sms`, `correo`, `recordatorio`) |
| `resultado` | Sí | `no_contesta`, `contactado`, `promesa`, `pago`, `reprogramar`, `numero_equivocado` (o sus nombres en español) |
| `monto_prometido` | No | Número. En `pago` es el monto pagado; vacío = monto desconocido |
| `fecha_promesa` | Solo en `promesa` | Fecha |
| `nota` | No | Hasta 280 caracteres. Si contiene 7 o más dígitos seguidos o un correo, se omite la nota |

Los ejemplos usan códigos **ficticios**.

## CSV

```
codigo_cliente,fecha,canal,resultado,monto_prometido,fecha_promesa,nota
CLI0001,2026-11-24 10:15:00,llamada,promesa,200,2026-11-27,Prefiere la tarde
CLI0002,24/11/2026,whatsapp,contactado,,,
```

Un `pago` que llega del ERP se considera **confirmado** (el ERP es el sistema contable). Una promesa nunca
cuenta como dinero recuperado. Antes de producción, esta conexión necesita autenticación.

Separador `,` o `;`. UTF-8. También por consola:

```powershell
python -m app.erp --importar datos_locales/erp.csv
```

La exportación se guarda en `datos_locales/exportaciones/erp_gestiones_*.csv`.

## REST

### Leer gestiones

```
GET http://127.0.0.1:8000/api/erp/gestiones?desde=2026-11-23
```

```json
{"total": 1, "gestiones": [{"codigo_cliente": "CLI0001", "fecha": "2026-11-24 10:15:00", "canal": "llamada",
  "resultado": "promesa", "monto_prometido": 200.0, "fecha_promesa": "2026-11-27", "nota": "Prefiere la tarde"}]}
```

`desde` es opcional.

### Enviar gestiones

```
POST http://127.0.0.1:8000/api/erp/gestiones
Content-Type: application/json
```

```json
{"gestiones": [{"codigo_cliente": "CLI0001", "fecha": "2026-11-24 10:15:00", "canal": "llamada",
  "resultado": "promesa", "monto_prometido": 200, "fecha_promesa": "2026-11-27", "nota": ""}]}
```

Respuesta:

```json
{"recibidas": 1, "nuevas": 1, "repetidas": 0, "notas_omitidas": 0, "rechazadas": []}
```

- Máximo 20 000 filas por envío.
- Reenviar lo mismo no duplica: se compara código, fecha y hora, canal, resultado, montos, fecha de promesa y nota.
- Cada fila rechazada indica su número y el motivo; las demás se registran.
- Errores generales: `403` (falta `Content-Type: application/json` u origen no permitido), `422` (cuerpo o CSV
  mal formado), `503` (aún no se importaron datos).
