# Arquitectura

```
 Cuaderno (fuera del repositorio)
        │  CSV + JSON + Excel + resumen GPS
        ▼
 datos_locales/ ──► app.importar ── valida y audita ──► SQLite (datos_locales/pulse.db)
                                                              ▲   │
 Navegador / PWA ◄── HTTP en 127.0.0.1 ──► FastAPI ───────────┘   ▼
 (HTML, CSS y módulos JS sin build)          │              app.agente: herramientas con permisos,
                                             │              políticas y reglas explícitas
                                             └─ ERP (CSV / REST)        └─► modelo de lenguaje opcional
                                                                            (solo datos ficticios)
```

## Principios

1. **El servidor decide.** Identidad, permisos, estados y políticas se comprueban en el backend; la interfaz solo
   muestra lo que el servidor permite.
2. **Denegación por defecto.** Todo `/api` exige sesión salvo tres rutas de acceso; cada ruta declara su acción.
3. **Una sola fuente para las reglas** (`config.yaml`, sección `reglas`).
4. **Una sola fecha operativa** (`app/reloj.py`).
5. **Lo predicho no se toca.** Las probabilidades se importan y se copian tal cual.
6. **Ninguna acción automática** contra clientes.

## Módulos (`app/`)

| Grupo | Módulos | Responsabilidad |
|---|---|---|
| Datos | `importar`, `excel`, `esquema`, `auditoria`, `eventos`, `demo`, `db` | Importar, validar, migrar |
| Reglas | `reglas`, `reloj`, `dominio` | Regla vigente, fecha operativa, formato y niveles |
| Acceso | `auth`, `permisos`, `dependencias`, `sesion`, `usuarios`, `administracion` | Sesiones, roles, auditoría |
| Operación | `bandeja`, `ficha`, `inicio`, `plan`, `asignacion`, `gestiones`, `propuestas`, `continuidad`, `operaciones` | Jornada del ejecutivo y del supervisor |
| Dirección | `panel`, `impacto`, `piloto`, `ajustes` | Evidencia, economía, piloto |
| Integración | `erp`, `entrega` | ERP y CSV oficial |
| Agente | `agente/herramientas`, `politicas`, `determinista`, `orquestador`, `llm`, `rutas` | PULSE Copilot |

`llm.py` es el único archivo que abre conexiones salientes.

## Capacidades de PULSE

| Capacidad | Dónde vive |
|---|---|
| Sense | Importación, historial de pagos y termómetro de trabajo |
| Risk | Niveles y motivos en cartera y ficha |
| Protect | Continuidad (`continuidad`) |
| Prevent | Contratos preventivos fuera del ranking oficial, misma capacidad |
| Copilot | `agente/` y propuestas |
| Optimizer | Plan persistente (`plan`, `asignacion`) |
| Connect | `erp` |
| Impact | `panel`, `impacto` |
| Learn | Historial de intervenciones y sus resultados (`/api/aprendizaje`); sin modelos causales |

## Persistencia

SQLite sin ORM. Los datos del modelo se reemplazan en una transacción al importar; el trabajo (gestiones,
propuestas, seguimientos, continuidad, asignaciones, piloto) se conserva y guarda el **contexto** del reloj en que
se creó (real, simulación o demostración). Pasar de datos ficticios a reales borra cuentas y trabajo ficticios.
