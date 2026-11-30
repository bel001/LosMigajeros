// Formulario de 3 toques (canal, resultado, guardar) y línea de tiempo del cliente.
import { icono } from "./iconos.js";
import { api, avisar, el, etiqueta, sesion, soles } from "./ui.js";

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

export function formulario(ref, alGuardar, { destino = `/api/clientes/${ref}/gestiones` } = {}) {
  const estado = { canal: null, resultado: null };
  const hoy = new Date();
  const local = new Date(hoy - hoy.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const fecha = el("input", { type: "date", min: sesion.datos?.reloj.fecha || local });
  const monto = el("input", { type: "number", min: "1", step: "0.01", inputmode: "decimal" });
  const nota = el("textarea", { maxlength: "280", placeholder: "Opcional. Sin nombres, teléfonos ni direcciones." });
  const duracion = el("input", { type: "number", min: "1", max: "480", step: "1", inputmode: "numeric" });
  const proximo = el("input", { type: "date", min: sesion.datos?.reloj.fecha || local });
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
        const respuesta = await api(destino, {
          metodo: "POST",
          cuerpo: {
            ...estado, nota: nota.value || null,
            promesa_fecha: campoFecha.hidden ? null : fecha.value || null,
            monto: campoMonto.hidden || !monto.value ? null : Number(monto.value),
            duracion_min: duracion.value ? Number(duracion.value) : null,
            seguimiento: proximo.value || null,
          },
        });
        alGuardar(respuesta);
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
  el("div", { class: "campos" }, el("label", { class: "campo" }, "Próximo seguimiento (opcional)", proximo),
    el("label", { class: "campo" }, "Minutos que tomó (opcional)", duracion)),
  el("label", { class: "campo" }, "Nota", nota),
  error, el("p", {}, guardar),
  el("p", { class: "nota" }, "Queda en el historial de intervenciones para revisar qué se hizo y qué pasó. Por sí solo no demuestra que la acción haya causado el resultado."));
}

function pago(g, alCambiar) {
  if (!g.es_pago) return null;
  if (g.confirmado) {
    return etiqueta(`Pago confirmado${g.monto_confirmado ? `: ${soles(g.monto_confirmado)}` : " (monto desconocido)"}`, "exito", "listo");
  }
  if (!sesion.puede("pago.confirmar") || !alCambiar) return etiqueta("Pago por confirmar", "alerta", "reloj");
  const monto = el("input", { type: "number", min: "1", step: "0.01", inputmode: "decimal", "aria-label": "Monto confirmado (vacío si no se conoce)" });
  monto.value = g.monto ?? "";
  return el("div", { class: "confirmacion" }, el("label", { class: "campo" }, "Monto verificado (vacío si no se conoce)", monto),
    el("button", { type: "button", onclick: async () => {
      try {
        await api(`/api/gestiones/${g.id}/confirmar-pago`, { metodo: "POST", cuerpo: { monto: monto.value ? Number(monto.value) : null } });
        avisar("Pago confirmado.");
        alCambiar();
      } catch (e) { avisar(e.message); }
    } }, icono("listo"), "Confirmar pago"));
}

export function lineaDeTiempo(gestiones, alCambiar = null) {
  if (!gestiones.length) return el("p", { class: "nota" }, "Todavía no hay gestiones para este contrato.");
  return el("ol", { class: "linea-tiempo" }, gestiones.map((g) => {
    const [textoPromesa, tono] = PROMESAS[g.estado_promesa] || [];
    return el("li", { class: g.estado_promesa === "vencida" ? "vencida" : null },
      el("p", {}, el("b", {}, g.resultado), ` · ${g.canal}`),
      el("p", { class: "nota" }, g.cuando, g.ejemplo ? " · ejemplo ficticio" : "", g.desde_erp ? " · desde el ERP" : ""),
      g.registrado_por ? el("p", { class: "nota" }, `Registró: ${g.registrado_por}${g.duracion_min ? ` · ${g.duracion_min} min` : ""}`) : null,
      g.promesa_fecha ? el("p", {}, `Prometió para el ${g.promesa_fecha}: ${soles(g.monto)}`) : null,
      !g.promesa_fecha && g.monto ? el("p", {}, `Monto: ${soles(g.monto)}`) : null,
      textoPromesa ? etiqueta(textoPromesa, tono) : null,
      pago(g, alCambiar),
      g.nota ? el("p", {}, g.nota) : null);
  }));
}
