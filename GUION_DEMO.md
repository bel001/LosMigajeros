# Guion de la demo (3 minutos y medio)

## Antes de subir (3 minutos)

```powershell
python -m app.importar --demo --base datos_locales/ficticio/pulse.db --reiniciar
```

```powershell
python -m app --base datos_locales/ficticio/pulse.db --puerto 8001
```

- En **Integraciones → Ajustes** escribe montos de ejemplo y dilo en voz alta: "son supuestos, no cifras de
  Millennium".
- Verifica la franja **DATOS FICTICIOS**, activa **Modo presentación** y deja el usuario en **Ejecutivo A**.
- Ensaya una vez y vuelve a importar con `--reiniciar`.
- Teléfono (opcional, no probado en un equipo físico): `adb reverse tcp:8001 tcp:8001` y `http://localhost:8001`.

Si se mostraran datos reales: solo si las reglas del reto lo permiten y siempre en modo presentación (enmascara
códigos, pero deja ver motivos y cifras).

## Recorrido

| Tiempo | Pantalla | Qué hacer | Qué decir |
|---|---|---|---|
| 0:00 – 0:20 | Hoy | Mostrar avance y atajos | "Cada ejecutivo sabe a cuántas personas acompañar y por quién empezar." |
| 0:20 – 0:55 | Ficha | **Atender el siguiente caso**; escenario simulado, pestaña Historial | "Base y pasos son de la próxima cuota. Es una simulación, no una promesa." |
| 0:55 – 1:30 | Copilot (en la ficha) | **Analizar**; abrir **Herramientas ejecutadas**; **Enviar a aprobación** | "Consulta datos reales de la app y solo propone acciones permitidas. Aquí se ve qué consultó." |
| 1:30 – 1:50 | Aprobación | Cambiar a **Supervisión**, aprobar | "Reprogramar o pagar en partes nunca lo decide una sola persona." |
| 1:50 – 2:15 | Registrar | Llamada → Promesa de pago → fecha y monto; ver el seguimiento | "La promesa queda con fecha de revisión. Todavía no es dinero recuperado." |
| 2:15 – 2:35 | Continuidad | Urgencias y señales | "No decimos la probabilidad de que el contrato termine: no la hemos validado." |
| 2:35 – 3:10 | Impacto | Signal Delta con su intervalo; IA que incluya; simulación | "Separamos lo observado de lo simulado, y decimos cuándo el GPS no está demostrado." |
| 3:10 – 3:30 | Piloto | **Iniciar piloto** (dos toques) y "Qué se compara" | "Se mide al azar contra el proceso actual, con pagos confirmados." |

Nota: los contratos del grupo de control no admiten propuestas; inicia el piloto al final.

## Preguntas probables

- **¿El agente usa un modelo de lenguaje?** En esta demo no: reglas explícitas. La conexión a un modelo está
  programada y probada con un servidor simulado, no con un modelo real. (Actualizar si se prueba antes.)
- **¿Y si el modelo se equivoca?** Es una sugerencia que una persona aprueba; no hay sanciones.
- **¿Usan la ubicación?** No. Solo resúmenes semanales, y las horas sin certificar no se muestran.
- **¿Los números de la demo son reales?** No, son inventados.
- **¿Qué falta para producción?** Autenticación, HTTPS, permisos por cartera, certificar el GPS y semanas de piloto.
