# Reloj operativo y simulación histórica

Una sola fecha gobierna planificación, vencimientos, compromisos, seguimientos, Copilot, continuidad y piloto
(`app/reloj.py`). La cambian **gerencia** y **administración** (Reglas o Sistema); la cabecera la muestra siempre.

| Modo | Fecha | Disponible con |
|---|---|---|
| Operación real | La del equipo | Datos reales |
| Simulación histórica | Elegida: del día siguiente al corte hasta 60 días después | Reales o ficticios |
| Demostración sintética | Elegida, mismo rango | Solo ficticios |

Ejemplo para presentar el corte vigente: simulación histórica con fecha `2026-11-02`.

## Reglas

- Lo registrado en un modo (gestiones, propuestas, seguimientos, plan, continuidad, piloto) **no aparece** en otro.
- No se programa trabajo en fechas pasadas; si el horizonte del corte terminó, no hay asignaciones nuevas.
- El reloj no cambia datos importados ni probabilidades, y no muestra resultados posteriores al corte que no se
  hayan importado.
- Sesiones y auditoría usan la hora real.
