# Modelo predictivo (v18.1)

El modelo se entrena en un cuaderno de Kaggle. **El cuaderno no está en este repositorio**: por decisión del equipo
no se versiona nada que pueda contener información privada del reto. Cada equipo autorizado guarda una copia
saneada (sin salidas, metadatos ni direcciones privadas) en `datos_locales/modelo/PULSE_AI_v18_1.ipynb`.

## Qué hace el cuaderno

| Sección | Contenido |
|---|---|
| 1–2 | Configuración, carga del Excel y, opcionalmente, descarga y resumen del GPS |
| 3 | Etiqueta del evento: alguna cuota de la ventana pagada con 7 o más días de atraso, o impaga a la fecha límite |
| 4–5 | Variables construidas solo con información anterior al corte; una fila por cuota y corte |
| 6 | Validación temporal, comparación de modelos, Signal Delta del GPS y su incertidumbre |
| 7 | Modelo final (regresión logística), `entrega.csv`, importancia, calibración |
| 8–10 | Meta de rescate, bandeja de cobranzas, contratos al día con riesgo, caída sostenida y equidad |
| 11 | Verificaciones finales y pruebas de fuga por inyección de información futura |
| 12 | Resumen semanal del GPS para reutilizarlo sin volver a descargar |

Probabilidad del contrato: `0,03 + 0,92 × (1 − Π(1 − p de cada cuota))`.

## Ejecutarlo

1. En Kaggle (o en un equipo autorizado), cargar la copia saneada y los datos del reto como archivos privados.
2. Instalar [requirements.txt](requirements.txt) (en Kaggle ya vienen casi todos).
3. La descarga del GPS necesita la dirección y la clave de la API como variables de entorno o *secrets*; nunca se
   escriben en el cuaderno. **No volver a descargar toda la API sin autorización**: usar el resumen ya guardado.
4. Descargar el *Output* a `datos_locales/` e importarlo: `python -m app.importar --desde <carpeta> --sin-valores`.

Si cambia la regla del reto, ver [docs/CAMBIO_DE_REGLA.md](../docs/CAMBIO_DE_REGLA.md).

## Archivos que la aplicación espera

El contrato exacto está en `app/esquema.py` y se resume en el [README](../README.md#importar-las-salidas-reales).

## Qué se puede afirmar

La aplicación vuelve a comprobar la coherencia de las salidas y muestra las métricas **leídas de los archivos
importados**, nunca escritas a mano. Estado y límites en [docs/MODELO.md](../docs/MODELO.md).
