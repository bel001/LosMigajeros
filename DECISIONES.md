# Decisiones y pendientes

## Punto de partida: qué se conservó y qué se borró

| Pieza anterior | Decisión | Por qué |
|---|---|---|
| FastAPI + SQLite sin ORM + HTML/JS sin build | **Se conserva** | Es el esqueleto pedido |
| Cabeceras de seguridad, hosts permitidos, `textContent` en la web | **Se conserva** | Siguen siendo válidas |
| `cleanup.py`, `.gitignore`, `config.yaml` | **Se reescriben** | Ahora giran en torno a `datos_locales/` |
| `backend/` | Pasa a `app/` | Se pide `python -m app` |
| `pipeline/` (generador, limpieza, corte temporal, features, modelos) y `run_pipeline.py` | **Se borran** | El modelo ya se hace en Kaggle y el código suponía columnas que no existen (zona, producto, `estados_semanales`) |
| `tests/test_no_leakage.py` | Se borra | Probaba ese pipeline. La anti-fuga se verifica en el notebook |

El código anterior sigue disponible en la rama `main` (commit `ddb6202`).

## Fase 1 · Importador y modo demo

**Hecho**
- Contrato de datos en `app/esquema.py`: columnas, tipos, claves únicas y errores con archivo y fila.
- Se valida todo antes de escribir; la escritura es una sola transacción.
- Reimportar no duplica y conserva gestiones, ajustes y piloto.
- `--demo` genera archivos ficticios y pasa por el mismo importador. La carpeta lleva una marca `.ficticio`,
  así que se rotulan como ficticios aunque se importen con `--desde`.
- La demo no puede pisar datos reales sin `--reiniciar`. Pasar de demo a real borra lo ficticio.

**Decisiones**
- Obligatorios: `entrega`, `prediccion_por_cuota`, `backtest`, `backtest_sorpresas`, `importancia`.
- Se rechaza cualquier archivo con columnas de ubicación o identidad (lat, lon, dirección, teléfono, nombre, DNI…).
- La columna `Comentario` del Excel **no se lee**: texto libre puede traer datos personales.
- El nivel lo calcula la app con los cortes de `config.yaml`; si el archivo trae otro, se avisa.
- Acciones con lenguaje de sanción se reemplazan por "revisar con un supervisor" y se avisa.
- Se reemplazó pandas y scikit-learn por la librería estándar y `openpyxl`.

**SUPUESTOS que hay que verificar con los archivos reales**
1. `cli` (predicción por cuota) es el `id_contrato`, o un código de cliente del Excel con un solo contrato.
2. `id_contrato` se construye con código de cliente, de unidad o ambos (la app prueba las combinaciones y avisa cuál usó).
3. `otros_motivos` y `otras_senales` separan con `;` o `|`.
4. `proxima_cuota` puede ser fecha o número; se muestra según lo que traiga.
5. `backtest_sorpresas.modelo_principal` es un número (lo que captó el modelo) o el nombre de una columna.
6. Las columnas de `gps_semanal_resumen.csv` usan el mismo código de unidad que el Excel.

**Pendiente**: probar con los archivos reales de Kaggle.

## Fase 2 · Bandeja del gestor

**Hecho**: dos pestañas con conteo, filtro por nivel, orden por riesgo o pérdida esperada, modo presentación.

**Decisiones**
- Un contrato aparece una sola vez. Si es "Ya atrasado" se queda ahí; si está en `sorpresas.csv` y también como
  alerta "al día", se conserva la alerta y se suman las señales.
- La API de la bandeja no envía probabilidades; los textos importados se muestran sin porcentajes.
- Las URL usan un número interno (`ref`), no el código del cliente, para que no quede en historiales ni registros.
- El modo presentación enmascara en pantalla (preferencia del navegador). No cambia los datos ni las exportaciones.
- El filtro por estado de gestión llega con la fase 4.
