# Guion de la demo y del video

Solo datos ficticios.

## Preparación

```powershell
python -m app.importar --demo --base datos_locales/ficticio/pulse.db --reiniciar
```

```powershell
python -m app --base datos_locales/ficticio/pulse.db --puerto 8001
```

Abrir <http://localhost:8001>. En la pantalla de acceso hay un botón por rol. Fecha de la demo: `2026-11-02`.
Elegir para la demostración un contrato de **Continuidad** del Ejecutivo 1: así la propuesta requiere supervisión.

## Recorrido en vivo (3 minutos)

| Tiempo | Rol | Qué hacer | Qué decir |
|---|---|---|---|
| 0:00 | Ejecutivo 1 | Mi jornada: marcador y primer caso | "Sé a cuántas personas puedo acompañar hoy y por quién empezar." |
| 0:25 | Ejecutivo 1 | Ficha: motivos, próxima cuota, pestaña Evidencia | "Riesgo del contrato y de la próxima cuota son cosas distintas." |
| 0:50 | Ejecutivo 1 | **Analizar este contrato**; abrir herramientas; **Enviar a revisión** | "Consulta con mis permisos y propone. No aprueba." |
| 1:20 | Supervisión Norte | Operaciones → Aprobaciones → **Aprobar** | "Las opciones especiales las decide otra persona." |
| 1:45 | Ejecutivo 1 | **Registrar lo realizado**: llamada, promesa, fecha y monto | "La promesa queda con fecha de revisión; no es un pago." |
| 2:10 | Gerencia | Cartera → Impacto → Piloto | "Observado, estimado y simulado, separados. El piloto aún no tiene resultados." |
| 2:45 | Administración | Permisos y auditoría | "Cada decisión queda registrada." |

Iniciar el piloto al final: los contratos del grupo de control no admiten propuestas.

## Video de 60 segundos

Capturas del producto en `docs/capturas/` y un borrador sin voz en `docs/video/pulse-borrador.mp4`
(se regenera con `python scripts/video.py`). Falta grabar la narración, de preferencia con voz humana.

| Segundos | Imagen | Narración |
|---|---|---|
| 0–8 | Jornada del ejecutivo | "Así empieza el día en PULSE: a quién acompañar primero, dentro de su cupo." |
| 8–17 | Ficha y evidencia | "Cada caso muestra por qué aparece: pagos observados y señal del vehículo, sin ubicaciones." |
| 17–28 | Copilot y herramientas | "El Copilot consulta con los permisos de la persona, muestra qué revisó y propone una acción permitida." |
| 28–36 | Aprobación | "Si es una opción especial, la aprueba un supervisor." |
| 36–45 | Registro y seguimiento | "El ejecutivo registra lo que pasó, y el compromiso queda con fecha." |
| 45–54 | Gerencia e impacto | "Gerencia ve la cartera separando lo observado de lo estimado." |
| 54–60 | Cierre | "PULSE AI: llegar antes, con permiso y con evidencia." |

Si el modelo de lenguaje no se probó, no mencionarlo como parte del video.
