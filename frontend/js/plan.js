// Plan del lunes: quién acompaña a quién y qué día, según la capacidad de cada ejecutivo.
import * as cola from "./cola.js";
import { etiquetasDeCaso } from "./caso.js";
import { icono } from "./iconos.js";
import { SECCIONES, api, aviso, chipNivel, claseNivel, codigo, el, etiqueta, preferencia, segmentos, subnav, titulo, vacio } from "./ui.js";

const TIPO = { cobranza: "Ya atrasado", preventivo: "Prevención", seguimiento: "Seguimiento de promesa", hecho: "Atendido" };
const vista = { dia: 0, ejecutivos: "" };

/** El servidor reparte por turnos entre ejecutivos: aquí se reconstruye el orden de prioridad. */
function enOrden(grupos) {
  const salida = [];
  for (let i = 0; grupos.some((g) => i < g.casos.length); i += 1) {
    for (const g of grupos) if (g.casos[i]) salida.push(g.casos[i]);
  }
  return salida;
}

function pendientesDeCupo(titulo_, casos) {
  if (!casos.length) return "";
  return el("details", { class: "panel" }, el("summary", {}, `${titulo_} (${casos.length})`),
    el("ul", { class: "lista" }, casos.map((c) => el("li", {}, el("a", {
      class: `caso compacto borde-${claseNivel(c.nivel)}`, href: `#/ficha/${c.ref}`, onclick: () => cola.fijar(casos.map((x) => x.ref), "plan"),
    }, el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(c.id)), chipNivel(c.nivel)))))));
}

export async function mostrar(lienzo, contexto) {
  const plan = await api(`/api/plan${vista.ejecutivos ? `?gestores=${vista.ejecutivos}` : ""}`);
  vista.dia = Math.min(vista.dia, plan.dias.length - 1);
  const dia = plan.dias[vista.dia];
  const quien = preferencia.leer("ejecutivo", "");
  const grupos = dia.ejecutivos.filter((g) => !quien || String(g.numero) === quien);
  const visibles = grupos.length ? grupos : dia.ejecutivos;
  const orden = enOrden(visibles);
  const refs = orden.map((c) => c.ref);
  const pendientes = orden.filter((c) => c.tipo !== "hecho");
  const recargar = () => mostrar(lienzo, contexto);

  const cambiar = (delta) => () => {
    vista.ejecutivos = String(Math.min(100, Math.max(1, plan.ejecutivos + delta)));
    recargar();
  };
  const contador = el("div", { class: "contador" },
    el("div", {}, el("b", {}, "Ejecutivos disponibles"), el("span", { class: "nota" }, `${plan.por_dia} clientes por día cada uno`)),
    el("button", { type: "button", class: "redondo", "aria-label": "Un ejecutivo menos", disabled: plan.ejecutivos <= 1, onclick: cambiar(-1) }, icono("menos")),
    el("output", { "aria-live": "polite" }, String(plan.ejecutivos)),
    el("button", { type: "button", class: "redondo", "aria-label": "Un ejecutivo más", onclick: cambiar(1) }, icono("mas")));

  const fila = (c) => el("li", {}, el("a", {
    class: `caso compacto borde-${claseNivel(c.nivel)}`, href: `#/ficha/${c.ref}`, onclick: () => cola.fijar(refs, "plan"),
  },
  el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(c.id)), chipNivel(c.nivel)),
  el("p", { class: "dato" }, icono("reloj"), el("span", {}, c.tipo === "hecho" ? TIPO.hecho : `${TIPO[c.tipo]} · ${c.tipo === "seguimiento" ? c.contactar : `contactar ${c.contactar}`}`)),
  c.caida_sostenida ? el("p", { class: "dato" }, icono("escudo"), el("span", {}, "Reprogramar o pagar en partes, con revisión de un supervisor.")) : null,
  el("div", { class: "pie" }, el("div", { class: "etiquetas" }, etiquetasDeCaso(c),
    c.tarde ? etiqueta("Fuera de su ventana", "alerta", "alerta") : null)),
  el("i", { class: "flecha" }, icono("adelante"))));

  lienzo.replaceChildren(
    subnav("Cartera", SECCIONES.cartera, "plan"),
    titulo("Plan de la semana", `${plan.casos} casos, ${plan.fuera_de_alertas} preventivo(s) además de las alertas. Hasta ${plan.reserva_prevencion} % de cada día se reserva para prevención.`),
    aviso(plan.capacidad, "marca-tono", "visita"),
    contador,
    plan.sin_cupo ? aviso(`${plan.sin_cupo} caso(s) no entran en la semana. Suma ejecutivos o días.`, "atencion", "alerta") : "",
    pendientesDeCupo("Sin cupo esta semana", plan.sin_cupo_casos),
    pendientesDeCupo("En espera de su promesa (la fecha cae fuera de la semana)", plan.en_espera),
    segmentos("Día", plan.dias.map((d, i) => [i, d.fecha, d.total]), vista.dia, (v) => { vista.dia = v; recargar(); }, "fichas dias"),
    dia.ejecutivos.length > 1 ? segmentos("Ejecutivo",
      [["", "Todos"], ...dia.ejecutivos.map((g) => [String(g.numero), `Ejecutivo ${g.numero}`, g.casos.length])],
      grupos.length === dia.ejecutivos.length ? "" : quien,
      (v) => { preferencia.guardar("ejecutivo", v); recargar(); }, "fichas") : "",
    orden.length ? el("div", { class: "avance" },
      el("p", {}, el("b", {}, `${orden.length - pendientes.length} de ${orden.length} listos`),
        dia.caidas ? ` · ${dia.caidas} con caída sostenida` : "",
        dia.seguimientos ? ` · ${dia.seguimientos} seguimiento(s)` : "",
        dia.tarde ? ` · ${dia.tarde} fuera de su ventana` : ""),
      el("progress", { max: String(orden.length), value: String(orden.length - pendientes.length) }),
      pendientes.length ? el("button", { type: "button", class: "principal grande ancho", onclick: () => {
        cola.fijar(pendientes.map((c) => c.ref), "plan");
        location.hash = `#/ficha/${pendientes[0].ref}`;
      } }, "Empezar este día", icono("adelante")) : null) : "",
    ...(orden.length ? visibles.map((g) => el("section", {},
      el("h2", { class: "grupo" }, `Ejecutivo ${g.numero} · ${g.casos.length}`),
      el("ul", { class: "lista" }, g.casos.map(fila))))
      : [vacio("Sin contactos programados", "Este día no tiene casos.")]),
  );
}
