// PULSE Copilot (preguntas) y bandeja de aprobaciones.
import * as cola from "./cola.js";
import { icono } from "./iconos.js";
import { consultaCopiloto, tarjetaPropuesta } from "./propuesta.js";
import { api, aviso, codigo, el, sesion, titulo, vacio } from "./ui.js";

const GRUPOS = [["pendiente_revision", "Pendientes de revisión"], ["devuelta", "Devueltas para corrección"],
  ["aprobada", "Aprobadas, por realizar"], ["propuesta", "Generadas, sin enviar"], ["borrador", "Borradores"],
  ["en_seguimiento", "En seguimiento"], ["ejecutada", "Ejecutadas"]];

async function aprobaciones(lienzo, contexto) {
  const datos = await api("/api/propuestas");
  const recargar = () => aprobaciones(lienzo, contexto);
  const vigentes = datos.propuestas.filter((p) => p.vigente);
  const cabeza = (p) => el("p", {}, el("a", { class: "enlace", href: `#/ficha/${p.ref}`,
    onclick: () => cola.fijar(vigentes.map((x) => x.ref), "aprobaciones") }, `Contrato ${codigo(p.contrato)}`, icono("adelante")),
  el("span", { class: "nota" }, ` · solicita ${p.solicitante}`));
  const grupos = GRUPOS.map(([clave, nombre]) => {
    const lista = vigentes.filter((p) => p.estado === clave);
    return lista.length ? el("section", {}, el("h2", { class: "grupo" }, `${nombre} · ${lista.length}`),
      el("div", { class: "rejilla" }, lista.map((p) => el("div", { class: "panel" }, tarjetaPropuesta(p, { alCambiar: recargar, extra: cabeza(p) }))))) : null;
  });
  const cerradas = datos.propuestas.filter((p) => !p.vigente || ["rechazada", "cerrada"].includes(p.estado));
  lienzo.replaceChildren(...[
    titulo("Aprobaciones", "Cada decisión queda con responsable, fecha, política y evidencia."),
    ...grupos,
    vigentes.some((p) => GRUPOS.some(([c]) => c === p.estado)) ? null : vacio("No hay propuestas abiertas", "Aparecerán cuando el equipo analice contratos."),
    cerradas.length ? el("details", { class: "panel" }, el("summary", {}, `Cerradas y rechazadas (${cerradas.length})`),
      cerradas.map((p) => tarjetaPropuesta(p, { alCambiar: recargar, extra: cabeza(p) }))) : null,
  ].filter(Boolean));
}

export async function mostrar(lienzo, contexto) {
  if (contexto.seccion === "aprobaciones") return aprobaciones(lienzo, contexto);
  const estado = await api("/api/agente/estado");
  const modo = estado.modo === "llm"
    ? aviso(`Con modelo de lenguaje (${estado.proveedor}: ${estado.modelo}), solo con datos ficticios.`, "marca-tono", "copiloto")
    : aviso(`Responde con reglas explícitas, sin modelo de lenguaje. ${estado.nota || ""}`, "info", "escudo");
  lienzo.replaceChildren(...[
    titulo("PULSE Copilot", sesion.rol() === "gerente" ? "Preguntas sobre cifras agregadas." : "Consulta tu cartera. Propone; una persona decide."),
    modo,
    el("section", { class: "panel" }, consultaCopiloto({ ejemplos: sesion.rol() === "gerente"
      ? ["Resumen de la cartera", "¿Qué resultados produjo el equipo?", "¿Cómo va el piloto?", "¿Qué capacidad tenemos?"] : estado.ejemplos })),
    el("details", { class: "panel" }, el("summary", {}, `Qué puede consultar con tu rol (${estado.herramientas.length})`),
      el("ul", {}, estado.herramientas.map((h) => el("li", {}, h.descripcion))),
      el("p", { class: "nota" }, "Solo consulta y propone: no aprueba, no envía mensajes, no cambia probabilidades ni modifica contratos.")),
    sesion.puede("propuesta.crear") ? el("p", {}, el("a", { class: "enlace", href: "#/aprobaciones" }, "Ver propuestas y aprobaciones", icono("adelante"))) : null,
  ].filter(Boolean));
  return null;
}
