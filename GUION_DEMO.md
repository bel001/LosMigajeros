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
| 0:00 – 0:25 | Hoy | Mostrar el avance y los tres atajos | "Cada ejecutivo abre la app y sabe a cuántas personas acompañar y por quién empezar." |
| 0:25 – 0:35 | Hoy | **Atender el siguiente caso** | "Un toque y ya está en el caso más urgente." |
| 0:35 – 1:20 | Ficha | Riesgo, acción, ruta de rescate, pestañas **Guion** e **Historial**; tocar **Copiar** | "No decimos solo que hay riesgo: mostramos el paso que lo baja. La persona decide; no enviamos ni bloqueamos nada." |
| 1:20 – 1:45 | Registrar | WhatsApp → Promesa de pago → fecha y monto → Guardar → **Siguiente caso** | "Tres toques y pasa al siguiente. Esto le enseñará al modelo qué acción funciona." |
| 1:45 – 2:05 | Plan | Cambiar ejecutivos con − y + | "99 alertas son 2,5 días de un ejecutivo. Las sorpresas se contactan 2 a 3 días antes." |
| 2:05 – 2:40 | Panel | Evidencia (100 puntos), **IA que incluya** y calculadora | "El mayor riesgo es la terminación anticipada. Esto es lo que el modelo acierta y a quién cubre menos. El retorno depende de supuestos que pone Millennium." |
| 2:40 – 3:00 | Piloto | **Iniciar piloto** (dos toques) y mostrar los grupos | "No pedimos que nos crean: se mide al azar contra el proceso actual. Hoy los resultados son preliminares." |

## Preguntas probables

- **¿Y si el modelo se equivoca?** Es una sugerencia revisada por una persona; no hay sanciones.
- **¿Usan la ubicación?** No. Solo resúmenes semanales de kilómetros y horas.
- **¿Los números de la demo son reales?** No. Son inventados; la evidencia real sale del backtest importado.
- **¿Qué falta para producción?** Usuarios y permisos, HTTPS, y semanas de piloto.
