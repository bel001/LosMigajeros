// Reglas de negocio vigentes (solo lectura), montos y supuestos (gerencia) y reloj operativo.
import { reloj } from "./reloj.js";
import { tabla } from "./graficos.js";
import { api, aviso, avisar, campo, el, sesion, tarjeta, titulo } from "./ui.js";

const GRUPOS = [
  ["Montos", [
    ["cuota_semanal_promedio", "Cuota semanal de referencia (S/)", "Sin este dato la app no muestra soles.", 0.01, 1],
    ["tasa_recuperacion_gestion", "Tasa de recuperación supuesta (%)", "Supuesto propio, para escenarios.", 0.1, 100],
    ["costo_por_gestion", "Costo por gestión (S/)", "Solo si se conoce.", 0.01, 1],
    ["costo_sistema", "Costo del sistema (S/)", "Solo si se conoce.", 0.01, 1],
  ]],
  ["Capacidad", [
    ["llamadas_por_dia", "Clientes por día por ejecutivo", "Máximo operativo del plan.", 1, 1],
    ["dias_por_semana", "Días de gestión por semana", "", 1, 1],
    ["gestores", "Ejecutivos (para simulaciones sin cuentas)", "", 1, 1],
  ]],
];

export function tablaReglas(r) {
  const nivel = (v) => v.toFixed(2).replace(".", ",");
  const filas = [["Identificador", r.id], ["Fecha de corte", r.fecha_corte], ["Horizonte", `${r.horizonte_dias} días`],
    ["Evento", r.textos.evento], ["Filtro de elegibilidad", r.textos.filtro],
    ["Mora operativa", `desde el día ${r.mora_operativa_desde_dia}`],
    ["Alertas", `${r.textos.porcentaje_alertas} del ranking, redondeo ${r.redondeo_top}`],
    ["Lista preventiva", `${r.top_preventivos} contratos`], ["Métrica", r.textos.metrica],
    ["Niveles", `Muy alto ≥ ${nivel(r.niveles.muy_alto)} · Alto ≥ ${nivel(r.niveles.alto)} · Medio ≥ ${nivel(r.niveles.medio)}`],
    ["Cuotas por contrato", r.cuotas_por_contrato ?? "sin exigir"],
    ["Contratos esperados", r.contratos_esperados ?? "se calcula"], ["Cortes de validación", r.cortes_validacion],
    ["Modelo", r.version_modelo], ["Cambio de regla anunciado", r.cambio_anunciado_incorporado ? "incorporado" : "no incorporado"]];
  return tarjeta("Regla vigente", el("p", { class: "nota" }, r.descripcion), tabla(["Parámetro", "Valor"], filas),
    el("p", { class: "nota" }, "Se cambia en config.yaml → reglas, volviendo a ejecutar el modelo e importando sus salidas (docs/CAMBIO_DE_REGLA.md)."));
}

async function montos() {
  const valores = await api("/api/ajustes");
  const campos = [];
  const grupos = GRUPOS.map(([nombre, lista]) => el("fieldset", {}, el("legend", {}, nombre), el("div", { class: "campos" },
    lista.map(([clave, texto, ayuda, paso, escala]) => {
      const entrada = el("input", { type: "number", step: String(paso), min: "0", inputmode: "decimal", name: clave, disabled: !valores.editable });
      entrada.value = valores[clave] === null ? "" : Math.round(valores[clave] * escala * 100) / 100;
      campos.push([clave, escala, entrada]);
      const rango = clave === "cuota_semanal_promedio" && valores.cuota_rango ? ` Rango habitual: S/ ${valores.cuota_rango[0]} a ${valores.cuota_rango[1]}.` : "";
      return campo(texto, entrada, `${ayuda}${rango}`);
    }))));
  const error = el("p", { class: "aviso atencion", role: "alert", hidden: true });
  return tarjeta("Montos y supuestos",
    el("p", { class: "nota" }, "La app no inventa cifras. Se guardan solo en la base local."),
    el("form", { onsubmit: async (ev) => {
      ev.preventDefault();
      error.hidden = true;
      const cuerpo = Object.fromEntries(campos.map(([clave, escala, entrada]) => [clave,
        entrada.value === "" ? null : Number(entrada.value) / escala]));
      try {
        await api("/api/ajustes", { metodo: "PUT", cuerpo });
        avisar("Ajustes guardados.");
      } catch (e) { error.textContent = e.message; error.hidden = false; }
    } }, grupos, error, valores.editable ? el("button", { type: "submit", class: "principal grande ancho" }, "Guardar cambios")
      : aviso("Solo gerencia puede cambiarlos.", "info", "escudo")));
}

export async function mostrar(lienzo, contexto) {
  const politicas = await api("/api/gerencia");
  lienzo.replaceChildren(
    titulo("Reglas y supuestos", "Qué reglas rigen hoy y con qué supuestos se calculan los importes."),
    tablaReglas(sesion.datos.reglas),
    tarjeta("Políticas de cobranza", tabla(["Código", "Acción", "Supervisión", "Condición de uso"],
      politicas.politicas.map((p) => [p.politica, p.nombre, p.supervisor ? "Sí" : "No", p.texto]))),
    await montos(),
    reloj(() => mostrar(lienzo, contexto)),
  );
}
