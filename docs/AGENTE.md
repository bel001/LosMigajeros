# PULSE Copilot

Módulo `app/agente/`, independiente del modelo de machine learning: lee sus resultados y **propone** una acción
permitida. Una persona la envía, la aprueba y registra lo que hizo.

## Estado

| Modo | Estado |
|---|---|
| Sin LLM (reglas explícitas) | Implementado y probado |
| LLM con Ollama local | Programado y probado **solo con un servidor simulado**. No probado con un modelo real |
| LLM con una API compatible ("chat completions") | Igual: **no probado con un modelo real** |

No presentarlo como "agente con LLM" hasta ejecutar la prueba de abajo con un modelo real.

## Herramientas

`riesgo_cartera`, `riesgo_contrato`, `evidencia_financiera`, `evidencia_gps`, `proximos_vencimientos`,
`promesas_de_pago`, `deterioro_contractual`, `politicas_cobranza`, `capacidad_ejecutivos`, `plan_operativo`,
`acciones_permitidas`, `proponer_accion`, `explicar_recomendacion`.

- Solo `proponer_accion` escribe, y solo una propuesta.
- Ningún resultado incluye el código del cliente: el contrato se nombra por un número interno.
- Al analizar un contrato no se puede consultar otro.
- La pantalla muestra las herramientas **realmente ejecutadas** y lo que devolvieron, también los intentos
  rechazados.

## Acciones permitidas

El catálogo está en `config.yaml` (`politicas`) y las condiciones en `app/agente/politicas.py`. El servidor
rechaza cualquier acción fuera del catálogo o que no corresponda a los hechos del contrato, venga de un modelo o
de una persona. Las marcadas con `supervisor: true` requieren supervisión.

No existe ninguna herramienta para enviar mensajes, cambiar probabilidades, modificar contratos ni actuar sobre
vehículos.

## Controles sobre el modelo de lenguaje

- **Solo con datos ficticios** (`--demo`). Con datos reales el orquestador no abre ninguna conexión.
- Ollama solo se acepta en este equipo; una API exige `https` y clave, y no se siguen redirecciones.
- Una razón con cifras que ninguna herramienta devolvió se rechaza. Es un filtro de números: no verifica que el
  resto del texto sea correcto, por eso la propuesta la revisa una persona.
- Si el modelo falla o no propone nada válido, se usan las reglas y la pantalla lo dice.

## Configurar y probar

Crear un archivo `.env` en la raíz (está en `.gitignore`).

Con una API compatible:

```
PULSE_LLM_PROVEEDOR=api
PULSE_LLM_URL=https://<servidor>/v1
PULSE_LLM_MODELO=<modelo con llamadas a funciones>
PULSE_LLM_CLAVE=<clave>
```

Con Ollama:

```
PULSE_LLM_PROVEEDOR=ollama
PULSE_LLM_MODELO=<modelo descargado>
```

Prueba con datos ficticios (usa la base aparte de la demo):

```powershell
python -m app.importar --demo --base datos_locales/ficticio/pulse.db --reiniciar
```

```powershell
python -m app.agente --base datos_locales/ficticio/pulse.db --casos 5
```

El segundo comando analiza contratos ficticios e informa el modo realmente usado en cada uno, las herramientas
llamadas y la acción propuesta. Termina con error si algún caso no usó el modelo.
