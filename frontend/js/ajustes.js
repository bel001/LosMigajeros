import { SECCIONES, api, avisar, el, subnav, tarjeta, titulo } from "./ui.js";

const GRUPOS = [
  ["Montos", [
    ["cuota_semanal_promedio", "Cuota semanal promedio (S/)", "Sin este dato la app no muestra soles.", 0.01, 1],
    ["tasa_recuperacion_gestion", "Tasa de recuperación por gestión (%)", "Qué parte del monto en riesgo se recupera al gestionar. Es un supuesto suyo.", 0.1, 100],
    ["costo_por_gestion", "Costo por gestión (S/)", "Lo que cuesta una llamada, mensaje o visita en promedio.", 0.01, 1],
    ["costo_sistema", "Costo del sistema (S/)", "Inversión a recuperar, para la calculadora.", 0.01, 1],
  ]],
  ["Capacidad del equipo", [
    ["gestores", "Ejecutivos de cobranza", "", 1, 1],
    ["llamadas_por_dia", "Clientes por día por ejecutivo", "Lo usan el plan de la semana y la simulación.", 1, 1],
    ["dias_por_semana", "Días de gestión por semana", "", 1, 1],
  ]],
];

export async function mostrar(lienzo) {
  const valores = await api("/api/ajustes");
  const campos = [];
  const grupos = GRUPOS.map(([nombre, lista]) => tarjeta(nombre, el("div", { class: "campos" },
    lista.map(([clave, texto, ayuda, paso, escala]) => {
      const entrada = el("input", { type: "number", step: String(paso), min: "0", inputmode: "decimal", name: clave });
      entrada.value = valores[clave] === null ? "" : Math.round(valores[clave] * escala * 100) / 100;
      campos.push([clave, escala, entrada]);
      return el("label", { class: "campo" }, texto, entrada, ayuda ? el("span", {}, ayuda) : null,
        clave === "cuota_semanal_promedio" && valores.cuota_rango
          ? el("span", {}, `Rango habitual: S/ ${valores.cuota_rango[0]} a ${valores.cuota_rango[1]}.`) : null);
    }))));
  const error = el("p", { class: "aviso atencion", role: "alert", hidden: true });

  lienzo.replaceChildren(
    subnav("Integraciones", SECCIONES.integraciones, "ajustes"),
    titulo("Ajustes", "La app no inventa cifras. Lo que se escriba aquí se guarda solo en la carpeta local de datos."),
    el("form", { onsubmit: async (ev) => {
      ev.preventDefault();
      error.hidden = true;
      const cuerpo = Object.fromEntries(campos.map(([clave, escala, entrada]) => [clave,
        entrada.value === "" ? null : Number(entrada.value) / escala]));
      try {
        await api("/api/ajustes", { metodo: "PUT", cuerpo });
        avisar("Ajustes guardados.");
      } catch (e) { error.textContent = e.message; error.hidden = false; }
    } }, grupos, error, el("button", { type: "submit", class: "principal grande ancho" }, "Guardar cambios")),
  );
}
