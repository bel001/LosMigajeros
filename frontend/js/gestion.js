// Formulario de 3 toques (canal, resultado, guardar) y línea de tiempo del cliente.
import { icono } from "./iconos.js";
import { api, el, etiqueta, soles } from "./ui.js";

export const CANALES = [["llamada", "Llamada"], ["whatsapp", "WhatsApp"], ["visita", "Visita"]];
export const RESULTADOS = [["no_contesta", "No contesta"], ["contactado", "Contactado"], ["promesa", "Promesa de pago"],
  ["pago", "Pagó"], ["reprogramar", "Pidió reprogramar"], ["numero_equivocado", "Número equivocado"]];
const PROMESAS = {
  cumplida: ["Promesa cumplida", "exito"], vigente: ["Promesa vigente", "marca-tono"],
  vencida: ["Promesa vencida", "peligro"], reemplazada: ["Reemplazada", ""],
};

function opciones(encabezado, lista, alElegir, conIcono = false) {
  const botones = lista.map(([valor, texto]) => el("button", {
    type: "button", "aria-pressed": "false",
    onclick: (e) => {
      botones.forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget)));
      alElegir(valor);
    },
  }, conIcono ? icono(valor) : null, texto));
  return el("fieldset", {}, el("legend", {}, encabezado), el("div", { class: conIcono ? "opciones tres" : "opciones" }, botones));
}

export function formulario(ref, alGuardar) {
  const estado = { canal: null, resultado: null };
  const hoy = new Date();
  const local = new Date(hoy - hoy.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const fecha = el("input", { type: "date", min: local });
  const monto = el("input", { type: "number", min: "1", step: "0.01", inputmode: "decimal" });
  const nota = el("textarea", { maxlength: "280", placeholder: "Opcional. Sin nombres, teléfonos ni direcciones." });
  const campoFecha = el("label", { class: "campo", hidden: true }, "Fecha prometida", fecha);
  const campoMonto = el("label", { class: "campo", hidden: true }, "Monto (S/)", monto);
  const error = el("p", { class: "aviso atencion", role: "alert", hidden: true });
  const guardar = el("button", { type: "submit", class: "principal grande ancho", disabled: true }, "Guardar gestión");

  const actualizar = () => {
    campoFecha.hidden = estado.resultado !== "promesa";
    campoMonto.hidden = !["promesa", "pago"].includes(estado.resultado);
    guardar.disabled = !(estado.canal && estado.resultado);
  };
  const elegir = (campo) => (valor) => { estado[campo] = valor; actualizar(); };

  return el("form", {
    onsubmit: async (evento) => {
      evento.preventDefault();
      guardar.disabled = true;
      error.hidden = true;
      try {
        await api(`/api/clientes/${ref}/gestiones`, {
          metodo: "POST",
          cuerpo: {
            ...estado, nota: nota.value || null,
            promesa_fecha: campoFecha.hidden ? null : fecha.value || null,
            monto: campoMonto.hidden || !monto.value ? null : Number(monto.value),
          },
        });
        alGuardar();
      } catch (e) {
        error.textContent = e.message;
        error.hidden = false;
        guardar.disabled = false;
      }
    },
  },
  opciones("1. Canal", CANALES, elegir("canal"), true),
  opciones("2. Resultado", RESULTADOS, elegir("resultado")),
  el("div", { class: "campos" }, campoFecha, campoMonto),
  el("label", { class: "campo" }, "Nota", nota),
  error, el("p", {}, guardar),
  el("p", { class: "nota" }, "Cada gestión registrada es lo que en el futuro le enseñará al modelo qué acción funciona con qué cliente."));
}

export function lineaDeTiempo(gestiones) {
  if (!gestiones.length) return el("p", { class: "nota" }, "Todavía no hay gestiones para este contrato.");
  return el("ol", { class: "linea-tiempo" }, gestiones.map((g) => {
    const [textoPromesa, tono] = PROMESAS[g.estado_promesa] || [];
    return el("li", { class: g.estado_promesa === "vencida" ? "vencida" : null },
      el("p", {}, el("b", {}, g.resultado), ` · ${g.canal}`),
      el("p", { class: "nota" }, g.cuando, g.ejemplo ? " · ejemplo ficticio" : "", g.desde_erp ? " · desde el ERP" : ""),
      g.promesa_fecha ? el("p", {}, `Para el ${g.promesa_fecha}: ${soles(g.monto)}`) : null,
      !g.promesa_fecha && g.monto ? el("p", {}, `Monto: ${soles(g.monto)}`) : null,
      textoPromesa ? etiqueta(textoPromesa, tono) : null,
      g.nota ? el("p", {}, g.nota) : null);
  }));
}
