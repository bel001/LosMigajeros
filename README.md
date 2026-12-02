# Alerta temprana de atrasos (leasing de vehículos)

## Millennium: resultados entrenados y cambio a evaluación por cuota

Esta rama importa los resultados de Kaggle v18.1.2 configurados en
`datos.carpeta_resultados`, sin volver a entrenar. Las reglas oficiales viven en
`reto` dentro de `config.yaml`, separadas del backtest semanal del prototipo.

```powershell
python -m pipeline.entregas
python run_pipeline.py
uvicorn backend.main:app --host 127.0.0.1
```

`outputs/entregas/` contiene el Entregable 1 validado contra la plantilla y un
informe. El Entregable 2 queda pendiente hasta disponer de la plantilla nueva de
702 cuotas. Para prepararlo sin alterar los archivos de Kaggle:

```powershell
python -m pipeline.entregas --plantilla-e2 datos_locales/plantilla_nueva.csv
```

El estado y las descargas se muestran en el tablero y en `/api/entregas`.
El formato válido no certifica el corte temporal del entrenamiento. La auditoría
local v18.1.2 declara GPS de caché no certificada: verificar su trazabilidad.

Cuando el Entregable 2 está preparado, `/api/gestion-cuotas` crea una agenda con
una gestión por cliente y conserva los dos scores por cuota. El borrador de
contacto es genérico y no se envía. La auditoría por cuota queda en
`outputs/entregas/auditoria_temporal_2.csv`; no se publica en el frontend.
Estado del concurso y alcance en [docs/RETO_MILLENNIUM.md](docs/RETO_MILLENNIUM.md).
La participación del agente de construcción y el guion de demo están en
[docs/AGENTE_IA.md](docs/AGENTE_IA.md) y [docs/ENTREGA_HACKCIS_BORRADOR.md](docs/ENTREGA_HACKCIS_BORRADOR.md).

Requisitos completos, fuentes, cambio de lógica, comandos y pendientes:
[docs/RETO_MILLENNIUM.md](docs/RETO_MILLENNIUM.md).

La semana GPS nueva se descarga de forma incremental. Primero revisar el plan y
después descargar; la clave se toma de `MILLENNIUM_GPS_TOKEN` o se pide de forma
oculta en el terminal, sin guardarla en el comando ni en archivos:

```powershell
python -m pipeline.gps_millennium
python -m pipeline.gps_millennium --descargar
```

La descarga conserva el GPS anterior y genera resúmenes nuevos en
`datos_locales/gps_nuevo/`. Repetir el comando reutiliza las unidades completas.
Descargar GPS no vuelve a entrenar ni modifica las predicciones existentes.

## Prototipo original con datos sintéticos

¿Se puede anticipar, con telemetría GPS y el historial de pagos, qué contratos pasarán a tener
**7 o más días de atraso en las próximas 2 semanas**, y qué debe hacer cobranzas con cada caso?

> **Los datos incluidos son sintéticos.** La relación entre uso y atraso está puesta a propósito en el
> generador, así que los números sirven para probar la solución, **no** como evidencia.

```
Navegador (HTML/CSS/JS) ↔ FastAPI ↔ SQLite ← Pipeline de ML (Python)
```

## Cómo correr

Requiere Python 3.11 o superior (probado en 3.14). Para generar el prototipo sintético,
cambiar primero `datos.origen` a `sintetico` en `config.yaml`. Desde PowerShell:

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt
```

```powershell
python run_pipeline.py
```

```powershell
uvicorn backend.main:app
```

Abrir <http://127.0.0.1:8000> (resumen) y <http://127.0.0.1:8000/dashboard.html> (tablero).
En Linux o macOS se activa con `source .venv/bin/activate`.

- El pipeline tarda unos 2 minutos. Los datos sintéticos se reutilizan si su configuración no cambió
  (`--regenerar` los fuerza).
- Tras cambiar `config.yaml`, ejecuta el pipeline **y reinicia el servidor** (lee la configuración al arrancar).
- Tests: `python -m pytest -q`

## Qué probar en cada parte

| Parte | Prueba |
|---|---|
| Pipeline | `python run_pipeline.py` imprime la tabla de modelos y el veredicto. `python -m pytest -q` debe pasar completo. |
| Control sin señal | Pon `sintetico.fuerza_senal_gps: 0`, ejecuta: el veredicto **no** debería favorecer al GPS. Vuelve a 1.0. |
| Backend | `/api/resumen`, `/api/metricas`, `/api/alertas?riesgo=alto&segmento=caida_uso`, `/api/contrato/C0009` |
| Frontend | Filtros por riesgo y segmento, detalle por contrato, semanas "s/d" (sin dato), vista en el móvil. |

## Cómo cambiar una regla de negocio

Editar `config.yaml` → `python run_pipeline.py` → reiniciar el servidor.

| Cambio anunciado | Clave |
|---|---|
| Umbral de días de atraso | `reglas_negocio.umbral_dias_atraso` |
| Horizonte | `reglas_negocio.horizonte_semanas` |
| "Atraso nuevo" también exige N semanas previas limpias | `reglas_negocio.atraso_nuevo.semanas_sin_atraso_previo` |
| % marcado como riesgo alto / medio | `reglas_negocio.pct_top`, `pct_medio` |
| Tolerancia para considerar "al día" | `reglas_negocio.tolerancia_dias_puntual` |
| Historia mínima y vigencia | `semanas_historia_minima`, `max_dias_desde_ultimo_estado` |
| Día en que se puntúa | `cortes.dia_semana` |
| Features (máx. 12) | `features.pagos`, `features.gps` |
| Reglas simples (línea base) | `reglas_baseline` (revisar sus umbrales si cambia la regla) |
| Segmentos y acciones | `acciones.segmentos` |

Si cambias el umbral o el horizonte, revisa también `reglas_baseline` y `explicacion.adverso`: no se
ajustan solos. Una definición de "atraso nuevo" distinta de las parametrizadas se implementa en un solo
lugar: `pipeline/labels.py`.

## Cómo importar datos reales ya entrenados (solo en máquinas autorizadas)

1. Conserva las salidas de Kaggle en `datos_locales/` y configura `datos.carpeta_resultados`.
2. Mantén `datos.origen: real` y ejecuta `python run_pipeline.py`.
3. Si eliges otra carpeta: `python run_pipeline.py --desde datos_locales/otra_version`.
4. Ejecuta `python -m pipeline.entregas` y revisa los estados; no se inventan cuotas ausentes.
5. Datos, notebooks, tokens y resultados son privados; no entran en Git ni en `frontend/`.
6. Al cierre elimina las copias locales y privadas de Kaggle conforme a las bases. El script
   de limpieza heredado no conoce necesariamente todas las carpetas nuevas: revisa su alcance.

## Cómo funciona el backtest sintético original

- **Corte** (`pipeline/cutoff.py`): para cada contrato y corte solo se ve lo estrictamente anterior a
  `min(fecha de corte, vencimiento de la cuota)`. Las features rechazan datos sin cortar.
- **Sin señal**: un día sin reportes queda como `sin_senal`, con km vacío y marcado. Los promedios usan solo
  días con cobertura suficiente; la falta de señal es una feature aparte.
- **Etiqueta**: solo desde `estados_semanales`. Los ya atrasados al corte quedan fuera.
- **Validación**: rolling origin; se entrena solo con resultados ya conocidos en el corte y el contrato
  evaluado nunca está en su entrenamiento (pliegues por contrato).
- **Métrica**: Recall@20 % por corte (los empates cuentan en promedio), media y desviación; PR-AUC de apoyo.
- **Comparación**: bootstrap por contrato de la diferencia (pagos+GPS − solo pagos). Si el intervalo cruza
  cero se informa "evidencia insuficiente".
- **Algoritmo principal**: se fija en config antes de ver resultados; no se elige el ganador a posteriori.

Estas reglas históricas (exclusión de mora previa y empates promediados) no deben
usarse como las reglas de ambos entregables. El Entregable 1 mantiene toda la
plantilla de 492 contratos; el Entregable 2 usa exactamente las 702 cuotas prefiltradas.

## Checklist del prototipo sintético

- [x] Toda feature pasa por el corte central; tests que alteran el futuro y comprueban que nada cambia.
- [x] Sin señal distinto de inactividad (con tests).
- [x] `ignition`, `totaldistance` y `se_cobro_mora` no se leen.
- [x] Deduplicación y normalización de dos rastreadores; odómetro de metros a km.
- [x] Zona solo como cambio o diversidad de patrón; no llega a la base de datos ni a la web.
- [x] Reglas de negocio en `config.yaml`; un comando re-ejecuta todo.
- [x] Acciones = gestiones, con "requiere revisión humana"; se rechaza lenguaje de sanción.
- [x] Máximo 12 features, modelos regularizados, sin mezclar contratos entre entrenamiento y prueba.
- [x] Datos, base, salidas y modelos en `.gitignore`; `cleanup.py`.
- [x] Todo local: sin CDN ni llamadas externas; servidor solo en 127.0.0.1.
- [ ] Pendiente del equipo: validar supuestos con datos reales y acordar acciones con cobranzas.

## Puntos a revisar con datos reales

1. **Estados semanales**: ¿qué día representa `fecha_medicion` y cuándo está disponible el dato? ¿Se corrige
   hacia atrás? ¿`dias_atraso` es el de esa fecha?
2. **Vencimiento**: ¿existe la columna? ¿Qué día vence la cuota respecto del día de puntuación?
3. **GPS ↔ contrato**: el esqueleto asume GPS ya unido por `contrato_id`. Si viene por equipo o vehículo, unir
   con vigencias (reasignaciones, cambios de equipo).
4. **Unidades por rastreador**: velocidad, `distancia` (¿incremento o acumulado?), odómetro (reinicios, saltos),
   zona horaria y codificación de movimiento.
5. **Frecuencia de reporte** estacionado: define `hueco_sin_senal_horas`, `bloque_cobertura_horas` y
   `cobertura_minima_dia`. Si el equipo no envía latidos, un auto estacionado parecerá "sin señal".
6. **Duplicados** con el mismo instante y valores distintos: confirmar cuál conservar.
7. **Positivos**: contar atrasos nuevos reales. Con muy pocos, el intervalo será ancho.
8. **Contratos terminados, refinanciados o con vehículo devuelto**: hoy quedan sin etiqueta si faltan
   mediciones; eso puede sesgar el resultado.
9. **Zonas**: granularidad de los códigos y si el umbral de "cambio brusco" tiene sentido.
10. **Equidad**: revisar alertas y falsas alarmas por producto y por modelo de rastreador.
11. **Operación**: capacidad de cobranzas frente al 20 % semanal, y registro del resultado de cada gestión.
12. Base legal, finalidad, acceso y plazo de conservación conforme a la Ley 29733 (consultar al responsable
    legal). El tablero **no tiene autenticación**: no exponerlo fuera de la máquina local.

## Riesgos de fuga que todavía hay que vigilar

Los tests cubren las fechas del **evento**. No pueden detectar esto:

1. **Reportes GPS que llegan tarde** (equipo que descarga su memoria al recuperar señal): en el histórico
   figuran antes del corte, pero no estaban disponibles. Si hay fecha de recepción, cortar también por ella.
2. **Estados reescritos o publicados con retraso** respecto de `fecha_medicion`.
3. **Columnas "de estado actual"** en la tabla de contratos (solo se leen `producto` y `fecha_inicio`; confirmar
   que el producto no cambia al refinanciar).
4. **Selección sobre los cortes de prueba**: cada ajuste de features, umbrales o reglas mirando el Recall los
   vuelve optimistas. Reservar las últimas semanas y evaluarlas una sola vez.
5. **Muestra sobreviviente**: contratos borrados del extracto después de una recuperación o baja.
6. **Cambios manuales** en datos después del hecho (correcciones de odómetro, reasignación de equipos).
7. **Cualquier feature nueva** debe vivir en `features_*.py`, recibir `DatosCortados` y aparecer en el catálogo
   `COLUMNAS` para que la cubran los tests.
8. Los cortes consecutivos comparten eventos: el bootstrap por contrato no captura toda la dependencia temporal.
