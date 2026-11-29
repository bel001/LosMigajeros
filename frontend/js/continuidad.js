// PULSE Protect: contratos con deterioro sostenido, por urgencia. No es una probabilidad.
import * as cola from "./cola.js";
import { icono } from "./iconos.js";
import { api, aviso, chipNivel, claseNivel, codigo, dato, el, etiqueta, segmentos, titulo, vacio } from "./ui.js";

const TONO = { Inmediata: "peligro", Alta: "alerta", Seguimiento: "marca-tono" };
const ESTADO = { propuesta: "Propuesta sin enviar", pendiente_aprobacion: "Esperando aprobación", aprobada: "Aprobada" };
let filtro = "";

export async function mostrar(lienzo, contexto) {
  const d = await api("/api/continuidad");
  const visibles = d.casos.filter((c) => !filtro || c.urgencia === filtro);
  const refs = visibles.map((c) => c.ref);

  const tarjeta = (c) => el("li", {}, el("a", {
    class: `caso borde-${claseNivel(c.nivel)}`, href: `#/ficha/${c.ref}`, onclick: () => cola.fijar(refs, "continuidad"),
  },
  el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(c.id)), chipNivel(c.nivel)),
  el("div", { class: "etiquetas" }, etiqueta(`Urgencia ${c.urgencia.toLowerCase()}`, TONO[c.urgencia], "alerta"),
    c.gestionado ? etiqueta("Atendido esta semana", "exito", "listo") : null,
    c.propuesta ? etiqueta(ESTADO[c.propuesta.estado], "marca-tono", "copiloto") : null),
  el("p", { class: "nota" }, `Porque ${c.porque}.`),
  el("ul", { class: "senales" }, c.senales.map((s) => el("li", {}, s))),
  dato("reloj", "Próximo vencimiento", c.proximo_vencimiento || "sin fecha"),
  dato("buscar", "Calidad de la información", `${c.calidad.historial} · GPS: ${c.calidad.gps}`),
  dato("escudo", "Acción recomendada", `${c.accion} (requiere supervisión)`),
  el("i", { class: "flecha" }, icono("adelante"))));

  lienzo.replaceChildren(
    titulo("Continuidad", "Deterioro sostenido: acompañar antes de que el contrato se pierda."),
    aviso(d.nota, "atencion", "alerta"),
    segmentos("Urgencia", [["", "Todas", d.total], ...Object.entries(d.por_urgencia).map(([u, n]) => [u, u, n])], filtro,
      (v) => { filtro = v; mostrar(lienzo, contexto); }, "fichas"),
    visibles.length ? el("ul", { class: "lista" }, visibles.map(tarjeta))
      : vacio("Sin casos aquí", "No hay contratos con deterioro sostenido en este filtro."),
  );
}
