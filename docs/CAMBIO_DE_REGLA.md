# Cuando Millennium anuncie el cambio de regla

El cambio **todavía no está incorporado** (`cambio_anunciado_incorporado: false`) y no se ha supuesto cuál será.

## Pasos

1. Guardar una copia de la base: `datos_locales/pulse.db`.
2. Editar **solo** la sección `reglas` de `config.yaml`: nuevos valores, `id` y `descripcion` nuevos y, cuando todo
   esté verificado, `cambio_anunciado_incorporado: true`.
3. Volver a ejecutar el cuaderno **con la misma regla** y descargar sus salidas.
4. Importar: `python -m app.importar --desde <carpeta> --sin-valores`. Si las salidas no corresponden a la regla,
   se rechazan sin tocar la base.
5. Generar y validar la entrega: `python -m app.entrega`.
6. Ejecutar las pruebas: `python -m pytest -q`.
7. Reiniciar la app y revisar **Reglas** (gerencia) o **Modelo** (supervisión y administración).

## Qué se puede cambiar solo con la configuración

| Parámetro | Efecto en la aplicación |
|---|---|
| `fecha_corte` | Entrega, plan, ventana de contacto, demo y aviso si los datos importados usan otro corte |
| `horizonte_dias` | Cuotas consideradas, fin del plan y ventana del piloto |
| `umbral_evento_dias` | Eventos, caída sostenida, colores del historial y evaluación del piloto |
| `mora_operativa_desde_dia` | Textos de contacto e historial |
| `fraccion_alertas`, `redondeo_top` | Número de alertas oficiales y verificación de la bandeja |
| `cuotas_por_contrato` | Verificación de cuotas por contrato (`null` = sin exigir) |
| `contratos_esperados` | Verificación de la importación y de la entrega |
| `transformacion` | Verificación de la probabilidad del contrato |
| `version_modelo` | Compatibilidad entre las salidas importadas y la regla |
| `fecha_limite_observacion` | Informativo: define la etiqueta en el cuaderno; la app la muestra, no la calcula |

Capacidad diaria, preventivos, políticas, sesión y guiones se cambian en sus propias secciones de `config.yaml`.

## Qué necesitaría cambios de código

- Una **forma** distinta del evento (por ejemplo, exigir todas las cuotas, o medir montos en vez de días):
  `app/eventos.py` y el cuaderno.
- Columnas distintas en el CSV oficial: `app/entrega.py` (`COLUMNAS`).
- Archivos o columnas nuevas del cuaderno: `app/esquema.py` y `app/importar.py`.
- Una transformación con otra fórmula: `app/auditoria.py`.
- Capacidad distinta por persona o prioridades nuevas en el plan: `app/plan.py`.
- Una restricción nueva sobre acciones: `app/agente/politicas.py`.

Anotar la decisión en [DECISIONES.md](../DECISIONES.md).
