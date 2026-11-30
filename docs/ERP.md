# Intercambio con el ERP

**No hay un ERP real conectado**: es la integración preparada para cuando exista una API documentada. El ERP es
donde Millennium registra gestiones y promesas; PULSE puede recibirlas y devolverlas en CSV (pantalla
**Integraciones**, supervisión) o por REST en el mismo equipo.

## Formato de gestiones

| Campo | Obligatorio | Valores |
|---|---|---|
| `codigo_cliente` | Sí | Debe existir entre los contratos importados |
| `fecha` | Sí | `AAAA-MM-DD` o `dd/mm/aaaa`, con hora opcional (sin hora: 12:00) |
| `canal` | Sí | `llamada`, `whatsapp`, `visita`, `otro` (también `telefono`, `wsp`, `sms`, `correo`, `recordatorio`) |
| `resultado` | Sí | `no_contesta`, `contactado`, `promesa`, `pago`, `reprogramar`, `numero_equivocado` |
| `monto_prometido` | No | Número. En `pago` es el monto pagado; vacío = desconocido |
| `fecha_promesa` | Solo en `promesa` | Fecha |
| `nota` | No | Hasta 280 caracteres; con 7 o más dígitos seguidos o un correo, se omite |
| `evento_id` | No | Identificador del ERP (letras, números, `. _ : -`, máximo 64) para no duplicar |

Separador `,` o `;`, UTF-8. Ejemplo con códigos **ficticios**:

```
codigo_cliente,fecha,canal,resultado,monto_prometido,fecha_promesa,nota,evento_id
CLI0001,2026-11-03 10:15:00,llamada,promesa,200,2026-11-06,Prefiere la tarde,erp-000123
CLI0002,03/11/2026,whatsapp,contactado,,,,
```

Por consola:

```powershell
python -m app.erp --importar datos_locales/erp.csv
```

## Reglas

- **Idempotente**: se descarta un `evento_id` ya visto o una fila idéntica.
- Cada fila rechazada se informa con número y motivo; las demás entran. El registro queda en la pantalla.
- Un `pago` del ERP cuenta como **confirmado** (es el sistema contable). Una promesa nunca es dinero recuperado.
- Supervisión solo escribe y lee contratos de su equipo.
- Máximo 20 000 filas por envío.

## Exportación

En `datos_locales/exportaciones/`: `erp_gestiones_*.csv` (con `evento_id`, `confirmado`, `monto_confirmado`),
`erp_aprobaciones_*.csv` y `erp_seguimientos_*.csv`.

## REST

El conector se identifica con `Authorization: Bearer <PULSE_ERP_TOKEN>`; la variable de entorno se define en el
proceso de la app (vacía = conector desactivado) y solo da acceso a `/api/erp/`.

| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/erp/gestiones?desde=2026-11-02` | Leer gestiones del modo actual |
| POST | `/api/erp/gestiones` | Enviar `{"gestiones": [ … ]}` (JSON) |

Respuesta del envío:

```json
{"recibidas": 1, "nuevas": 1, "repetidas": 0, "notas_omitidas": 0, "rechazadas": []}
```

Errores: `401` credencial o sesión, `403` tipo de contenido u origen, `422` formato, `503` sin datos importados.

**Pendiente**: API real del ERP, HTTPS, credencial rotativa y conciliación contable.
