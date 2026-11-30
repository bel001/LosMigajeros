// Plan de la semana: lo asignado a cada persona y día, tal como quedó guardado en el servidor.
import * as cola from "./cola.js";
import { icono } from "./iconos.js";
import { SECCIONES, api, aviso, chipNivel, claseNivel, codigo, el, etiqueta, segmentos, sesion, subnav, titulo, vacio } from "./ui.js";

const TIPO = { cobranza: "Ya atrasado", preventivo: "Prevención", seguimiento: "Compromiso" };
const ESTADO = { hecho: ["Atendido", "exito", "listo"], no_atendido: ["No atendido", "alerta", "alerta"] };
const vista = { dia: null };

const lista = (casos, refs) => el("ul", { class: "lista" }, casos.map((c) => el("li", {}, el("a", {
  class: `caso compacto borde-${claseNivel(c.nivel)}`, href: `#/ficha/${c.ref}`, onclick: () => cola.fijar(refs, "plan"),
},
el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(c.id)), chipNivel(c.nivel)),
c.contactar ? el("p", { class: "dato" }, icono("reloj"), el("span", {}, `${TIPO[c.tipo]} · ${c.tipo === "seguimiento" ? c.contactar : `contactar ${c.contactar}`}`)) : null,
el("div", { class: "etiquetas" },
  ESTADO[c.estado] ? etiqueta(...ESTADO[c.estado]) : null,
  c.caida_sostenida ? etiqueta("Caída sostenida", "peligro", "bajada") : null,
  c.promesa_vencida ? etiqueta("Promesa vencida", "alerta", "reloj") : null,
  c.tarde ? etiqueta("Fuera de su ventana", "alerta", "alerta") : null),
el("i", { class: "flecha" }, icono("adelante"))))));

function aparte(titulo_, casos) {
  if (!casos.length) return "";
  return el("details", { class: "panel" }, el("summary", {}, `${titulo_} (${casos.length})`), lista(casos, casos.map((x) => x.ref)));
}

export async function mostrar(lienzo, contexto) {
  const plan = await api("/api/plan");
  const encabezado = [subnav("Cartera", SECCIONES.cartera, "plan"),
    titulo("Plan de la semana", `Hasta ${plan.por_dia} clientes por persona y día, contando lo ya atendido. Hasta ${plan.reserva_prevencion} % del día se reserva para prevención.`)];
  if (plan.terminado || !plan.dias.length) {
    lienzo.replaceChildren(...encabezado, vacio("El plan de este corte terminó", "No se asigna trabajo en fechas pasadas."));
    return;
  }
  if (!plan.dias.some((d) => d.fecha_iso === vista.dia)) vista.dia = (plan.dias.find((d) => d.hoy) || plan.dias[0]).fecha_iso;
  const dia = plan.dias.find((d) => d.fecha_iso === vista.dia);
  const refs = dia.ejecutivos.flatMap((g) => g.casos.map((c) => c.ref));
  lienzo.replaceChildren(...[
    ...encabezado,
    sesion.rol() === "ejecutivo" ? null : aviso(`${plan.capacidad}. ${plan.ejecutivos.length} ejecutivo(s) activos.`, "marca-tono", "visita"),
    plan.sin_cupo ? aviso(`${plan.sin_cupo} contrato(s) no tienen cupo esta semana.`, "atencion", "alerta") : null,
    aparte("Sin cupo esta semana", plan.sin_cupo_casos),
    aparte("En espera de su promesa (la fecha cae fuera de la semana)", plan.en_espera),
    segmentos("Día", plan.dias.map((d) => [d.fecha_iso, d.hoy ? `Hoy · ${d.fecha}` : d.fecha, d.total]), vista.dia,
      (v) => { vista.dia = v; mostrar(lienzo, contexto); }, "fichas dias"),
    el("p", {}, el("b", {}, `${dia.hechos} de ${dia.total} atendidos`),
      dia.seguimientos ? ` · ${dia.seguimientos} compromiso(s)` : "", dia.preventivos ? ` · ${dia.preventivos} preventivo(s)` : "",
      dia.tarde ? ` · ${dia.tarde} fuera de su ventana` : ""),
    ...(dia.total ? dia.ejecutivos.map((g) => el("section", {},
      el("h2", { class: "grupo" }, `${g.nombre} · ${g.casos.length} de ${plan.por_dia}`), lista(g.casos, refs)))
      : [vacio("Sin contactos programados", "Este día no tiene casos asignados.")]),
  ].filter(Boolean));
}
