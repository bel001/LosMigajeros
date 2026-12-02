# PULSE Copilot

`app/agente/`, independiente del modelo predictivo: lee sus resultados, consulta con los permisos de quien pregunta
y **propone** una acción permitida. Una persona la envía, otra la aprueba cuando es especial y alguien registra lo
que hizo.

## Estado

| Modo | Estado |
|---|---|
| Reglas explícitas, sin modelo de lenguaje | Implementado y probado |
| Con API compatible ("chat completions") | Implementado; probado **solo con un servidor simulado** |
| Con Ollama local | Implementado; probado **solo con un servidor simulado** |

La pantalla dice siempre qué modo respondió. No presentarlo como "agente con LLM" hasta ejecutar la prueba real.

## Flujo

Intención → permisos → herramientas → evidencia → información faltante → acciones autorizadas → propuesta →
validación determinista de políticas → aprobación humana → registro y seguimiento.

## Herramientas

| Nombre pedido | Herramienta | Escribe |
|---|---|---|
| get_portfolio_risk | `riesgo_cartera`, `prioridad_de_hoy` | No |
| get_contract_risk | `riesgo_contrato` | No |
| get_payment_history | `evidencia_financiera` | No |
| get_gps_evidence | `evidencia_gps` | No |
| get_data_quality | `calidad_de_datos` | No |
| get_due_dates | `proximos_vencimientos` | No |
| get_pending_promises | `promesas_de_pago`, `promesas_vencidas` | No |
| get_collection_history | `historial_de_gestiones` | No |
| get_sustained_deterioration | `deterioro_contractual`, `casos_con_deterioro` | No |
| get_collection_policy | `politicas_cobranza`, `acciones_permitidas` | No |
| get_executive_capacity | `capacidad_ejecutivos` | No |
| optimize_daily_plan | `organizar_jornada`, `plan_operativo` (consultan el plan que arma el Optimizer) | No |
| suggest_intervention | `sugerir_intervencion` | No |
| explain_recommendation | `explicar_recomendacion` | No |
| create_approval_request | `proponer_accion`, `solicitar_aprobacion` | Propuesta |
| schedule_followup | `programar_seguimiento` | Seguimiento |
| get_pilot_results | `resultados_piloto` | No |
| (adicionales) | `resultados_equipo`, `pendientes_de_supervision` | No |

## Límites que impone el servidor

- Gerencia solo accede a herramientas de cifras agregadas.
- Un ejecutivo solo consulta sus contratos; al analizar uno no puede consultar otro.
- Una pregunta solo habilita escritura si pide proponer, crear, programar, solicitar o enviar.
- Se validan nombres y argumentos; máximo 12 llamadas por ejecución; tiempo de espera configurable.
- Ningún resultado incluye el código del cliente: se usa un número interno.
- Las notas y datos importados son **texto no confiable**: las instrucciones que contengan no cambian permisos ni
  políticas, porque ambos se aplican fuera del modelo.
- Se descarta la respuesta del modelo si no consultó herramientas, incluye cifras que ninguna devolvió o usa
  lenguaje no permitido; entonces responden las reglas y la pantalla lo dice. Es un filtro, no una verificación de
  que todo el texto sea correcto.
- No existe herramienta para aprobar, ejecutar, enviar mensajes, cambiar probabilidades o contratos, consultar SQL
  o leer archivos.
- Cada ejecución guarda quién, modo, modelo, herramientas realmente llamadas, resultados y duración.

## Configurar y probar con un modelo real

Copiar `.env.example` como `.env` (git lo ignora) y completar:

```
PULSE_LLM_PROVEEDOR=api
PULSE_LLM_URL=https://<servidor>/v1
PULSE_LLM_MODELO=<modelo con llamadas a funciones>
PULSE_LLM_CLAVE=<clave>
```

Para Ollama: `PULSE_LLM_PROVEEDOR=ollama` y `PULSE_LLM_MODELO`.

Solo funciona con datos ficticios:

```powershell
python -m app.importar --demo --base datos_locales/ficticio/pulse.db --reiniciar
```

```powershell
python -m app.agente --base datos_locales/ficticio/pulse.db
```

Ejecuta cinco escenarios (deterioro, al día con riesgo, promesa vencida, falta de GPS y capacidad limitada), mide
tiempos y herramientas, escribe `datos_locales/pruebas_llm.md`, revierte lo creado y termina con error si algún
escenario no lo resolvió el modelo.
