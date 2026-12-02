// Control de operaciones del supervisor: decidir y redistribuir desde los mismos indicadores.
import * as cola from "./cola.js";
import { tabla } from "./graficos.js";
import { icono } from "./iconos.js";
import { tarjetaPropuesta } from "./propuesta.js";
import { api, aviso, avisar, boton, campo, chipNivel, cifra, codigo, el, selector, titulo, vacio } from "./ui.js";

function casos(lista, equipo, recargar, vacioTexto) {
  if (!lista.length) return el("p", { class: "nota" }, vacioTexto);
  const refs = lista.map((c) => c.ref);
  return el("ul", { class: "filas" }, lista.map((c) => {
    const destino = selector("Pasar a", equipo.map((e) => [String(e.id), `${e.nombre} (${e.libre_hoy} libres)`]));
    const motivo = el("input", { type: "text", maxlength: "200", placeholder: "Motivo de la reasignación" });
    return el("li", {},
      el("div", { class: "cabeza" },
        el("a", { class: "codigo", href: `#/ficha/${c.ref}`, onclick: () => cola.fijar(refs, "operaciones") }, codigo(c.id)),
        chipNivel(c.nivel), el("span", { class: "nota" }, c.responsable || "Sin responsable")),
      el("details", {}, el("summary", {}, "Reasignar"), campo("Nueva persona", destino), campo("Motivo", motivo),
        boton("Reasignar", async () => {
          const r = await api("/api/asignaciones", { metodo: "POST", cuerpo: { ref: c.ref, ejecutivo_id: Number(destino.value), motivo: motivo.value } });
          avisar(`Reasignado a ${r.ejecutivo}.`);
          recargar();
        }, { clase: "ancho" })));
  }));
}

export async function mostrar(lienzo, contexto) {
  const o = await api("/api/operaciones");
  const recargar = () => mostrar(lienzo, contexto);
  const i = o.indicadores;
  const ir = (id) => (ev) => { ev.preventDefault(); lienzo.querySelector(`#${id}`)?.scrollIntoView({ block: "start" }); };
  const indicador = (valor, texto, destino, tono = "") => {
    const c = cifra(String(valor), texto, { tono, href: `#/operaciones` });
    c.addEventListener("click", destino);
    return c;
  };
  const barra = (e) => {
    const usado = el("i");
    usado.style.width = `${Math.min(100, (100 * (e.cupo - e.libre_hoy)) / e.cupo)}%`;
    return el("div", { class: "carga" }, el("div", { class: "pista" }, usado), el("span", {}, `${e.cupo - e.libre_hoy}/${e.cupo}`));
  };

  lienzo.replaceChildren(
    titulo("Control de operaciones", `Equipo ${o.equipo_nombre} · ${o.fecha}`),
    o.plan_terminado ? aviso("El plan de este corte terminó: no hay asignaciones nuevas.", "atencion", "reloj") : "",
    el("div", { class: "cifras" },
      indicador(i.por_aprobar, "por aprobar", ir("aprobaciones"), i.por_aprobar ? "alerta" : ""),
      indicador(i.promesas_vencidas, "promesas vencidas", ir("promesas"), i.promesas_vencidas ? "peligro" : ""),
      indicador(o.criticos.length, "urgentes sin plan", ir("criticos")),
      indicador(o.sin_cupo, "sin cupo esta semana", ir("sincupo")),
      indicador(`${i.atendidos_hoy}/${i.planificados_hoy}`, "atendidos hoy", ir("equipo"))),
    el("section", { class: "panel", id: "equipo" }, el("h2", {}, "Equipo"),
      o.equipo.length ? tabla(["Persona", "Cartera", "Carga de hoy", "Atendidos", "Promesas vencidas", "Devueltas"],
        o.equipo.map((e) => [e.nombre, e.cartera, barra(e), e.atendidos_hoy, e.promesas_vencidas, e.devueltas]))
        : vacio("Sin ejecutivos activos", "Administración puede crearlos."),
      el("a", { class: "enlace", href: "#/plan" }, "Ver el plan de la semana", icono("adelante"))),
    el("section", { id: "aprobaciones" }, el("h2", { class: "grupo" }, `Aprobaciones pendientes · ${o.aprobaciones.length}`),
      o.aprobaciones.length ? el("div", { class: "rejilla" }, o.aprobaciones.slice(0, 12).map((p) => el("div", { class: "panel" },
        tarjetaPropuesta(p, { alCambiar: recargar, extra: el("p", {}, el("a", { class: "enlace", href: `#/ficha/${p.ref}` }, `Contrato ${codigo(p.contrato)}`)) }))))
        : el("p", { class: "nota" }, "No hay propuestas esperando decisión.")),
    el("section", { class: "panel", id: "criticos" }, el("h2", {}, "Deterioro urgente sin plan"),
      casos(o.criticos, o.equipo, recargar, "Todos los casos urgentes tienen una propuesta o ya se resolvieron.")),
    el("section", { class: "panel", id: "promesas" }, el("h2", {}, "Promesas vencidas"),
      casos(o.promesas_vencidas, o.equipo, recargar, "No hay promesas vencidas.")),
    el("section", { class: "panel", id: "sincupo" }, el("h2", {}, "Sin cupo esta semana"),
      casos(o.sin_cupo_casos, o.equipo, recargar, "Todo entra en la semana.")),
  );
}
