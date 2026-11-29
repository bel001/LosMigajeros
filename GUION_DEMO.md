# Guion de la demo (3 minutos)

## Antes de subir (2 minutos)

```powershell
python -m app.importar --demo --base datos_locales/ficticio/pulse.db --reiniciar
```

```powershell
python -m app --base datos_locales/ficticio/pulse.db --puerto 8001
```

- En **Ajustes** (con `--reiniciar` quedan vacíos) escribe montos de ejemplo y dilo en voz alta: "son supuestos, no cifras de Millennium".
- Verifica la franja **DATOS FICTICIOS** y activa **Modo presentación**.
- Teléfono (opcional): `adb reverse tcp:8001 tcp:8001` y abre `http://localhost:8001`.

Si se mostraran datos reales: solo si las reglas del reto lo permiten, siempre en modo presentación (que
enmascara códigos, pero deja ver motivos y cifras).

## Recorrido

| Tiempo | Pantalla | Qué hacer | Qué decir |
|---|---|---|---|
| 0:00 – 0:30 | Plan y bandeja | Abrir **Plan** y luego las dos pestañas | "99 alertas son 2,5 días de un ejecutivo. Cada lunes cada uno sabe a quién acompañar y cuándo." |
| 0:30 – 0:50 | Sorpresas | Tocar la primera tarjeta | "Hoy está al día, pero las señales cambiaron. Hoy se recuerda el día anterior; nosotros llamamos 2 a 3 días antes." |
| 0:50 – 1:30 | Ficha | Escalera, historial, termómetro y guion; tocar **Copiar** | "No decimos solo que hay riesgo: mostramos el paso que lo baja. La persona decide; no enviamos ni bloqueamos nada." |
| 1:30 – 1:55 | Registrar gestión | Llamada → Promesa de pago → fecha y monto → Guardar | "Tres toques. Esto le enseñará al modelo qué acción funciona con qué cliente." |
| 1:55 – 2:35 | Panel | Evidencia, calibración y calculadora (cambiar gestores) | "El mayor riesgo es la terminación anticipada. De cada 100 alertas, estas llegaron a 7+ días; el retorno depende de supuestos que pone Millennium." |
| 2:35 – 3:00 | Piloto | **Iniciar piloto** (dos toques) y mostrar los grupos | "No pedimos que nos crean: se mide al azar contra el proceso actual. Hoy los resultados son preliminares." |

## Preguntas probables

- **¿Y si el modelo se equivoca?** Es una sugerencia revisada por una persona; no hay sanciones.
- **¿Usan la ubicación?** No. Solo resúmenes semanales de kilómetros y horas.
- **¿Los números de la demo son reales?** No. Son inventados; la evidencia real sale del backtest importado.
- **¿Qué falta para producción?** Usuarios y permisos, HTTPS, y semanas de piloto.
