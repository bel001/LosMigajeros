# Pruebas

```powershell
python -m pytest -q
```

Usan solo datos ficticios generados en carpetas temporales, no abren conexiones de red y no leen `.env`.

| Archivo | Cubre |
|---|---|
| `test_seguridad.py` | Sesiones, CSRF, límite de intentos, permisos por rol y recurso, aislamiento entre equipos |
| `test_operacion.py` | Reloj, plan persistente, capacidad, reasignación, continuidad, reglas centrales, ERP |
| `test_copiloto.py` | Herramientas, permisos del agente, estados de propuestas, modelo de lenguaje simulado y respaldo |
| `test_importador.py`, `test_v17.py`, `test_v18.py`, `test_millennium.py` | Importación y coherencia |
| `test_entrega.py` | CSV oficial |
| `test_dominio.py`, `test_endpoints.py`, `test_gestiones.py`, `test_panel.py`, `test_piloto.py` | Negocio y API |
| `test_pwa.py` | Manifiesto, caché sin `/api`, sin recursos externos ni `innerHTML` |
| `test_repositorio.py` | Git no versiona datos ni secretos |

## Lo que no cubren

- No hay pruebas automáticas de la interfaz en navegador (no se instaló Playwright). El recorrido por rol se revisó
  a mano en un navegador, en tamaño escritorio y teléfono.
- No se ha probado en un teléfono físico ni con un lector de pantalla.
- El modelo de lenguaje se prueba con un servidor simulado.
- No hay pruebas de carga.

La integración continua (`.github/workflows/pruebas.yml`) ejecuta las mismas pruebas en cada envío a GitHub.
