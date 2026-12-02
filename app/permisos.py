"""Matriz de permisos: qué puede hacer cada rol y sobre qué recursos. Todo lo que no está aquí se deniega.

Alcances: propios = contratos asignados a la persona · equipo = contratos de su equipo ·
agregado = solo cifras sumadas, sin contratos individuales · sistema = configuración sin datos financieros.
"""
from __future__ import annotations

ROLES = {"ejecutivo": "Ejecutivo de cobranzas", "supervisor": "Supervisor de cobranzas",
         "gerente": "Gerente de riesgo y cobranzas", "admin": "Administrador"}

E, S, G, A = "ejecutivo", "supervisor", "gerente", "admin"

# acción: (descripción, {rol: alcance})
MATRIZ: dict[str, tuple[str, dict[str, str]]] = {
    "cartera.ver": ("Ver la cartera y el plan", {E: "propios", S: "equipo"}),
    "ficha.ver": ("Abrir la ficha de un contrato", {E: "propios", S: "equipo"}),
    "gestion.registrar": ("Registrar gestiones y seguimientos", {E: "propios", S: "equipo"}),
    "propuesta.crear": ("Crear, editar y enviar propuestas", {E: "propios", S: "equipo"}),
    "propuesta.aprobar": ("Aprobar, rechazar o devolver (las especiales, solo supervisión)",
                          {E: "propios", S: "equipo"}),
    "continuidad.gestionar": ("Gestionar casos de continuidad", {E: "propios", S: "equipo"}),
    "pago.confirmar": ("Confirmar pagos reportados", {S: "equipo"}),
    "asignacion.cambiar": ("Reasignar contratos", {S: "equipo"}),
    "operaciones.ver": ("Control de operaciones del equipo", {S: "equipo"}),
    "datos.exportar": ("Exportar gestiones", {S: "equipo"}),
    "erp.sincronizar": ("Importar y exportar con el ERP", {S: "equipo"}),
    "impacto.ver": ("Resultados e indicadores agregados", {S: "equipo", G: "agregado"}),
    "piloto.gestionar": ("Iniciar y terminar el piloto", {G: "agregado"}),
    "negocio.editar": ("Cambiar montos y supuestos del negocio", {G: "agregado"}),
    "agente.consultar": ("Consultar a PULSE Copilot", {E: "propios", S: "equipo", G: "agregado"}),
    "modelo.ver": ("Ver la versión del modelo y sus verificaciones", {S: "sistema", G: "sistema", A: "sistema"}),
    "modelo.ejecutar": ("Ejecutar el modelo y descargar su entrega", {A: "sistema"}),
    "reto.ver": ("Ver entregables del reto, avance del GPS y métricas del backtest", {S: "sistema", G: "sistema", A: "sistema"}),
    "reglas.simular": ("Probar un cambio de regla con datos ficticios", {G: "agregado", A: "sistema"}),
    "reloj.cambiar": ("Cambiar la fecha operativa", {G: "sistema", A: "sistema"}),
    "usuarios.administrar": ("Administrar usuarios y equipos", {A: "sistema"}),
    "auditoria.ver": ("Consultar la auditoría", {A: "sistema"}),
    "sistema.ver": ("Estado de servicios, integraciones y calidad de datos", {A: "sistema"}),
}


def alcance(rol: str, accion: str) -> str | None:
    return MATRIZ.get(accion, ("", {}))[1].get(rol)


def de_rol(rol: str) -> dict[str, str]:
    return {accion: roles[rol] for accion, (_, roles) in MATRIZ.items() if rol in roles}


def tabla() -> list[dict]:
    return [{"accion": a, "descripcion": d, **{r: roles.get(r) for r in ROLES}} for a, (d, roles) in MATRIZ.items()]
