// Plan del lunes: quién llama a quién y qué día, según la capacidad de cada ejecutivo.
import { api, chipNivel, codigo, el, vacio } from "./ui.js";

const TIPO = { atrasados: "Ya atrasado", sorpresas: "Sorpresa" };
const ESTADO = { pendiente: "Pendiente", gestionado: "Gestionado", promesa_vencida: "Promesa vencida" };
let ejecutivos = "";

function caso(c) {
  return el("li", {}, el("a", { class: "tarjeta", href: `#/ficha/${c.ref}` },
    el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(c.id)), chipNivel(c.nivel)),
    el("p", {}, `${TIPO[c.pestana]} · contactar ${c.contactar}`),
    c.caida_sostenida ? el("p", { class: "nota" }, "Reprogramar o pagar en partes, con revisión de un supervisor.") : null,
    el("div", { class: "etiquetas" },
      c.caida_sostenida ? el("span", { class: "etiqueta alerta" }, "Caída sostenida") : null,
      el("span", { class: c.estado === "promesa_vencida" ? "etiqueta alerta" : "etiqueta" }, ESTADO[c.estado]),
      c.tarde ? el("span", { class: "etiqueta alerta" }, "Fuera de su ventana") : null)));
}

export async function mostrar(lienzo, contexto) {
  const plan = await api(`/api/plan${ejecutivos ? `?gestores=${ejecutivos}` : ""}`);
  const entrada = el("input", { type: "number", min: "1", max: "100", inputmode: "numeric", value: String(plan.ejecutivos) });
  const repartir = el("form", { class: "panel", onsubmit: (ev) => {
    ev.preventDefault();
    ejecutivos = entrada.value;
    mostrar(lienzo, contexto);
  } },
  el("div", { class: "campos" }, el("label", { class: "campo" }, "Ejecutivos disponibles", entrada)),
  el("button", { type: "submit", class: "principal ancho" }, "Repartir"));

  lienzo.replaceChildren(
    el("h1", {}, "Plan del lunes"),
    el("p", { class: "panel destacado" }, plan.capacidad),
    el("p", { class: "nota" }, `${plan.casos} casos en la semana (${plan.fuera_de_alertas} sorpresa(s) además de las alertas). `
      + `Cada ejecutivo atiende hasta ${plan.por_dia} clientes por día. Las sorpresas se contactan 2 a 3 días antes de vencer.`),
    repartir,
    plan.sin_cupo ? el("p", { class: "panel error" }, `${plan.sin_cupo} caso(s) no entran en la semana. Suma ejecutivos o días.`) : "",
    ...(plan.casos ? plan.dias.map((d, i) => el("details", { class: "panel", open: i === 0 },
      el("summary", {}, `${d.fecha}: ${d.total} cliente(s)${d.caidas ? ` · ${d.caidas} con caída sostenida` : ""}`),
      d.total ? d.ejecutivos.map((e) => el("section", {},
        el("h3", {}, `Ejecutivo ${e.numero} · ${e.casos.length}`),
        el("ul", { class: "lista" }, e.casos.map(caso))))
        : el("p", { class: "nota" }, "Sin contactos programados.")))
      : [vacio("No hay casos esta semana")]),
  );
}
