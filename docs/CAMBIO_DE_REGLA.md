# Cambio de regla: guía de 15 minutos

La regla anunciada por Millennium **todavía no está incorporada** (`cambio_anunciado_incorporado: false`) y no se ha
supuesto cuál será. Todo lo que define el reto está en `config.yaml → reglas`; un cambio se escribe como un
**preset** en `reglas/` que sobrescribe solo lo que cambia. El modelo, la importación, la app y la entrega leen los
mismos parámetros.

## Plan de los 15 minutos

| Minutos | Paso |
|---|---|
| 0–3 | Leer el anuncio y escribir `reglas/regla-anunciada.yaml` (tabla de abajo) |
| 3–6 | Correr el modelo con los datos reales y leer el resumen |
| 6–8 | Importar y validar la entrega |
| 8–12 | Revisar (lista de abajo) |
| 12–15 | Fijar la regla en `config.yaml`, anotar la decisión y hacer commit (sin datos) |

## Tipo de cambio → parámetro → ejemplo

Todos bajo `reglas:`. Hay un preset de ejemplo para casi cada caso en [reglas/](../reglas).

| Cambia… | Parámetro | Ejemplo | Preset de ejemplo |
|---|---|---|---|
| Los días de atraso que definen el evento | `umbral_evento_dias` | `10` | `umbral-10-dias` |
| La ventana de cuotas a predecir | `horizonte_dias` (y `cuotas_por_contrato: null`) | `21` | `horizonte-21-dias` |
| La fecha de corte | `fecha_corte` | `"2026-11-08"` | — |
| Hasta cuándo se observa | `fecha_limite_observacion` | `"2026-12-07"` | — |
| Cuántas cuotas deben fallar | `evento.agregacion` (`alguna`, `todas`, `al_menos_k`) y `evento.k` | `{agregacion: al_menos_k, k: 2}` | `todas-las-cuotas`, `al-menos-2-cuotas` |
| Si una refinanciada cuenta | `evento.refinanciada_es_evento` | `true` | `refinanciada-es-evento` |
| Cómo se mide un pago en partes | `evento.fraccionada_se_mide_hasta` | `primer_pago` | `primer-pago` |
| Que unos eventos pesen más | `evento.ponderacion` (`dias_atraso`, `monto`) | `dias_atraso` | `ponderado-por-atraso` |
| Qué contratos o cuotas entran | `filtro_elegibilidad` | ver abajo | `solo-contratos-antiguos`, `sin-refinanciados` |
| La capacidad de alertas | `fraccion_alertas`, `redondeo_top` | `0.10` | `alertas-10`, `alertas-30` |
| La lista preventiva | `top_preventivos` | `40` | — |
| Los cortes de validación | `cortes_validacion` | `4` | — |
| Los niveles de riesgo | `niveles` | `{muy_alto: 0.9, alto: 0.7, medio: 0.4}` | — |
| Un número de contratos que se quiera verificar | `contratos_esperados` | `500` | — |
| La fórmula `base + factor × p` | `transformacion` | `[0.02, 0.95]` | — |

### Filtro de elegibilidad

Una lista de condiciones que deben cumplirse todas:

```yaml
  filtro_elegibilidad:
    - {columna: n_cuota, op: ">=", valor: 10}
    - {columna: comentario, op: no_contiene, valor: Refinanciada, ambito: historial}
```

- Columnas: `codigo_cliente`, `unidad`, `n_cuota`, `vence`, `comentario` (solo datos conocidos al corte).
- Operadores: `== != > >= < <= en no_en contiene no_contiene`. Las comparaciones no distinguen mayúsculas ni tildes.
- `ambito: ventana` (por defecto): cada cuota a predecir debe cumplirla. `ambito: historial`: todas las cuotas
  anteriores al corte deben cumplirla.
- Se entrena con todas las cuotas; se evalúa y predice solo con las elegibles. Un filtro por `comentario` en cortes
  pasados usa el comentario tal como figura hoy.

### Cómo se interpretan

- **Evento**: la cuota se cumple con N o más días de atraso, o sigue impaga N días después de vencer. Si la fecha
  límite llega antes, cuenta como evento si seguía impaga ese día.
- **Ponderación**: cambia la métrica (recall ponderado), no las probabilidades.
- **Caída sostenida** (continuidad) sigue midiéndose en días de atraso; sus parámetros están en `protect`.

## Comandos exactos (datos reales, en el equipo autorizado)

1. Copiar `datos_locales/pulse.db` como respaldo.
2. Crear `reglas/regla-anunciada.yaml`:

```yaml
reglas:
  id: regla-anunciada
  descripcion: "Regla anunciada el <fecha>: <texto breve>."
  cambio_anunciado_incorporado: true
  umbral_evento_dias: 10
```

3. Correr el modelo (usa el Excel, el GPS y la plantilla de `datos_locales/`):

```powershell
python -m modelo.predecir --regla reglas/regla-anunciada.yaml
```

   - Si hay **más de un Excel o más de una plantilla** en `datos_locales/`, se detiene y los nombra: elegir con
     `--excel <ruta>` y `--plantilla <ruta>` (y usar el mismo `--excel` en el paso 4).
   - Si la regla cambia **qué contratos** entran, la plantilla anterior no coincidirá: usar la nueva con
     `--plantilla <ruta>` o, si no la hay, `--sin-plantilla` (lo mismo en `app.entrega`).

4. Importar y validar la entrega:

```powershell
python -m app.importar --desde datos_locales/salidas/regla-anunciada --sin-valores --regla reglas/regla-anunciada.yaml
```

```powershell
python -m app.entrega --regla reglas/regla-anunciada.yaml
```

5. Cuando todo esté revisado: copiar los mismos valores a `config.yaml → reglas` (con
   `cambio_anunciado_incorporado: true`), ejecutar `python -m pytest -q`, anotar la decisión en
   [DECISIONES.md](../DECISIONES.md) y reiniciar la app. Las pruebas usan la regla original por su cuenta, y
   `tests/test_dia_del_cambio.py` recorre además la que quede en `config.yaml`; para probar solo eso:

```powershell
python -m pytest -q tests/test_dia_del_cambio.py
```

## Qué revisar en la salida

| Dónde | Qué mirar |
|---|---|
| Resumen del modelo: «Regla activa» y «Evento» | Que el texto diga lo mismo que el anuncio |
| «Archivos» | Que sean el Excel, el GPS y la plantilla nuevos |
| «Filas en la entrega» | Coincide con los contratos que esperan (y con la plantilla, si hay) |
| «Recall de validación» | Si aparece **⚠️ ATENCIÓN** (la regla simple iguala o supera al modelo), decidirlo antes de enviar |
| «Pruebas de fuga» | Todas aprobadas |
| «Aviso» | Fecha límite que recorta la ventana, ponderación, GPS no certificado, menos cortes de validación |
| Importación: `verificaciones N/N` | Todas, incluida «Los eventos calculados por la app coinciden con los del modelo» |
| `python -m app.entrega` | Todas las líneas en `OK` y el aviso de estado del modelo |

## Tiempo medido

Con los datos reales y la regla original, en el equipo de desarrollo (29-11-2026):

| Corrida | Tiempo |
|---|---|
| `python -m modelo.predecir` completa | 2 min 3 s |
| Con `--rapido` (misma entrega, comparación reducida) | 1 min 35 s |

Importar y validar la entrega toma menos de un minuto más. Si el tiempo apremia: `--rapido` para revisar y la
corrida completa mientras se revisa.

## Hasta dónde llega la historia disponible

Con umbrales u horizontes largos, los cortes más antiguos aún no tienen casos con qué entrenar. El modelo valida
solo en los que sí tienen (al menos `modelo.minimo_casos_por_clase` casos con evento y otros tantos sin él) y avisa
cuando quedan menos de los pedidos.

| Probado con el Excel actual | Resultado |
|---|---|
| Umbral de 14 días, horizonte 14 | Corre con 2 cortes |
| Umbral de 15 días, horizonte 14 | Corre con 1 corte |
| Umbral de 10 días, horizonte 21 | Corre con 2 cortes |
| Umbral de 21 días o 30, horizonte 14 | **No corre**: ningún corte tiene datos suficientes |

Con 1 o 2 cortes el recall de validación es poco fiable: decirlo al presentar el resultado y mirar si aparece
**⚠️ ATENCIÓN**. Para un umbral de 21 días o más hace falta un Excel con más historia.

## Ensayar sin datos reales

```powershell
python -m pytest -q tests/test_cambio_de_regla.py
```

En la app con datos ficticios, **Reglas** (gerencia o administración) → *Probar un cambio de regla* muestra cuántas
alertas entran, cuántas salen y la nueva tasa de eventos.

## Qué necesitaría cambios de código

Solo una regla que no se pueda expresar con la tabla: por ejemplo, un evento definido sobre un dato que el Excel de
cuotas no trae, o un filtro sobre una columna nueva. En ese caso se amplía `app/reglas.py` (compartido por modelo y
app) y `modelo/pulse/etiqueta.py`. Un horizonte mayor que las cuotas futuras que trae el Excel no necesita código,
pero sí un Excel con esas cuotas.
