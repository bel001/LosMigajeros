import { api, avisar, el } from "./ui.js";
import { conectarERP } from "./erp.js";

const CAMPOS = [
  ["cuota_semanal_promedio", "Cuota semanal promedio (S/)", "Sin este dato la app no muestra soles.", 0.01, 1],
  ["tasa_recuperacion_gestion", "Tasa de recuperación por gestión (%)", "Qué parte del monto en riesgo se recupera al gestionar. Es un supuesto suyo.", 0.1, 100],
  ["costo_por_gestion", "Costo por gestión (S/)", "Lo que cuesta una llamada, mensaje o visita en promedio.", 0.01, 1],
  ["costo_sistema", "Costo del sistema (S/)", "Inversión a recuperar, para la calculadora.", 0.01, 1],
  ["gestores", "Ejecutivos de cobranza", "", 1, 1],
  ["llamadas_por_dia", "Clientes por día por ejecutivo", "Lo usa el Plan del lunes y la calculadora.", 1, 1],
  ["dias_por_semana", "Días de gestión por semana", "", 1, 1],
];

export async function mostrar(lienzo, { estado }) {
  const valores = await api("/api/ajustes");
  const entradas = CAMPOS.map(([clave, , , paso, escala]) => {
    const entrada = el("input", { type: "number", step: String(paso), min: "0", inputmode: "decimal", name: clave });
    entrada.value = valores[clave] === null ? "" : Math.round(valores[clave] * escala * 100) / 100;
    return entrada;
  });
  const error = el("p", { class: "etiqueta alerta", role: "alert", hidden: true });
  lienzo.replaceChildren(
    el("h1", {}, "Ajustes"),
    el("p", { class: "nota" }, "La app no inventa cifras. Lo que escriba aquí se guarda solo en la carpeta local de datos."),
    el("form", { class: "panel", onsubmit: async (ev) => {
      ev.preventDefault();
      error.hidden = true;
      const cuerpo = Object.fromEntries(CAMPOS.map(([clave, , , , escala], i) => [clave,
        entradas[i].value === "" ? null : Number(entradas[i].value) / escala]));
      try {
        await api("/api/ajustes", { metodo: "PUT", cuerpo });
        avisar("Ajustes guardados.");
      } catch (e) { error.textContent = e.message; error.hidden = false; }
    } },
    CAMPOS.map(([clave, texto, ayuda], i) => el("p", {}, el("label", { class: "campo" }, texto, entradas[i], ayuda ? el("span", {}, ayuda) : null,
      clave === "cuota_semanal_promedio" && valores.cuota_rango
        ? el("span", {}, `Rango habitual: S/ ${valores.cuota_rango[0]} a ${valores.cuota_rango[1]}.`) : null))),
    error, el("button", { type: "submit", class: "principal ancho" }, "Guardar")),
    conectarERP(),
    el("section", { class: "panel" }, el("h2", {}, "Datos cargados"),
      el("p", {}, `Corte ${estado.fecha_corte} · importado el ${estado.importado_en.replace("T", " ")} · ${estado.origen === "demo" ? "datos ficticios" : "datos reales"}`),
      estado.faltantes.length ? el("p", {}, `No disponible: ${estado.faltantes.join(", ")}.`) : el("p", {}, "Están todos los archivos."),
      estado.avisos.length ? el("ul", {}, estado.avisos.map((a) => el("li", {}, a))) : null),
    el("section", { class: "panel" }, el("h2", {}, "Privacidad"),
      el("p", {}, el("b", {}, "Modo sin LLM. "), "PULSE no envía datos a ningún modelo de lenguaje."),
      el("p", { class: "nota" }, estado.llm.permitido_con_estos_datos
        ? "Estos datos son ficticios: un agente con LLM externo podría usarlos."
        : "Estos datos son reales: no se usan con un agente con LLM, salvo con los códigos enmascarados.")),
  );
}
