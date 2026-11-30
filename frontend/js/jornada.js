// Mi jornada: lista priorizada y ficha en el mismo espacio. En pantallas angostas, una a la vez.
import * as cola from "./cola.js";
import * as ficha from "./ficha.js";
import { icono } from "./iconos.js";
import { api, aviso, chipNivel, claseNivel, codigo, el, esqueleto, etiqueta, sesion, titulo, vacio } from "./ui.js";

const TIPO = { cobranza: "Ya atrasado", preventivo: "Prevención", seguimiento: "Compromiso", promesa_vencida: "Promesa vencida", hecho: "Atendido" };
const ancho = () => window.matchMedia("(min-width: 1180px)").matches;

function resumen(j) {
  const parte = (n, texto) => el("div", {}, el("b", {}, String(n)), el("span", {}, texto));
  return el("div", { class: "marcador" },
    parte(j.pendientes, "por atender"), parte(j.hechos, "atendidos"), parte(j.cupo_restante, `cupos libres de ${j.cupo_diario}`),
    parte(j.promesas_vencidas, "promesas vencidas"));
}

export async function mostrar(lienzo, contexto) {
  const j = await api("/api/jornada");
  const elegido = contexto.parametro ? Number(contexto.parametro) : ancho() ? (j.siguiente ?? j.lista[0]?.ref ?? null) : null;
  cola.fijar(j.cola, "jornada");
  const detalle = el("div", { class: "detalle", tabindex: "-1", "aria-label": "Ficha del contrato" });

  const fila = (c, i) => el("li", {}, el("a", {
    class: `fila-caso borde-${claseNivel(c.nivel)}${c.hecho ? " hecho" : ""}`, href: `#/jornada/${c.ref}`,
    "aria-current": c.ref === elegido ? "true" : null,
  },
  el("span", { class: "orden", "aria-hidden": "true" }, c.hecho ? icono("listo") : String(i + 1)),
  el("div", {},
    el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(c.id)), chipNivel(c.nivel)),
    el("p", { class: "motivo" }, c.motivo),
    el("p", { class: "nota" }, c.hecho ? "Atendido hoy" : `${TIPO[c.tipo] || c.tipo} · contactar ${c.contactar}`),
    el("div", { class: "etiquetas" },
      c.caida_sostenida ? etiqueta("Caída sostenida", "peligro", "bajada") : null,
      c.tipo === "promesa_vencida" && !c.hecho ? etiqueta("Promesa vencida", "alerta", "reloj") : null,
      c.propuesta ? etiqueta(c.propuesta, "marca-tono", "copiloto") : null))));

  const pendientes = [
    j.devueltas ? `${j.devueltas} propuesta(s) devuelta(s) para corregir` : null,
    j.por_ejecutar ? `${j.por_ejecutar} aprobada(s) por realizar` : null,
    j.esperando_aprobacion ? `${j.esperando_aprobacion} esperando aprobación` : null,
    j.sin_cupo ? `${j.sin_cupo} sin cupo esta semana` : null,
    j.en_espera ? `${j.en_espera} esperando la fecha de su promesa` : null,
  ].filter(Boolean);

  const abierta = elegido !== null && (ancho() || contexto.parametro);
  const lista = el("div", { class: "maestro" },
    // Con teclado: saltar la lista completa y llegar a la ficha abierta.
    abierta ? el("button", { type: "button", class: "saltar", onclick: () => detalle.focus() }, "Ir a la ficha abierta") : null,
    titulo(sesion.rol() === "ejecutivo" ? "Mi jornada" : "Jornada del equipo", `${j.fecha} · ${j.casos_en_cartera} contratos en cartera`),
    resumen(j),
    pendientes.length ? el("p", { class: "pendientes" }, pendientes.join(" · ")) : null,
    j.siguiente !== null ? el("a", { class: "boton principal grande ancho", href: `#/jornada/${j.siguiente}` }, "Atender el siguiente", icono("adelante")) : null,
    j.lista.length ? el("ol", { class: "cola" }, j.lista.map(fila))
      : vacio(j.plan_terminado ? "El plan de este corte terminó" : "Nada programado para hoy",
        j.plan_terminado ? "No se asigna trabajo en fechas pasadas. Importa un corte nuevo o usa el reloj de simulación."
          : j.proximo_dia ? `El próximo día con casos es ${j.proximo_dia}.` : "No hay contratos pendientes."),
    el("p", {}, el("a", { class: "enlace", href: "#/plan" }, "Ver el plan de la semana", icono("adelante"))));

  lienzo.replaceChildren(el("div", { class: `espacio${contexto.parametro ? " con-detalle" : ""}` }, lista, detalle));
  if (abierta) {
    detalle.replaceChildren(esqueleto());
    await ficha.mostrar(detalle, {
      parametro: String(elegido), embebida: true,
      alCambiar: () => mostrar(lienzo, { ...contexto, parametro: String(elegido) }),
    });
  } else {
    detalle.replaceChildren(aviso("Elige un contrato para ver su ficha.", "info", "bandeja"));
  }
}
