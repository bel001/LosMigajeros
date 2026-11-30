// Tarjeta de un caso, compartida por Hoy y la Bandeja.
import * as cola from "./cola.js";
import { icono } from "./iconos.js";
import { ESTADOS, GRUPOS, chipNivel, claseNivel, codigo, dato, el, etiqueta, sesion, soles } from "./ui.js";

export function etiquetasDeCaso(c) {
  const estado = c.estado === "promesa_vencida" ? etiqueta(ESTADOS[c.estado], "peligro", "reloj")
    : c.estado === "gestionado" ? etiqueta(ESTADOS[c.estado], "exito", "listo") : etiqueta(ESTADOS[c.estado] || "Pendiente");
  return [
    c.caida_sostenida ? etiqueta("Caída sostenida", "peligro", "bajada") : null,
    estado,
    c.grupo_piloto ? etiqueta(GRUPOS[c.grupo_piloto], "", "piloto") : null,
  ];
}

/** `refs` y `desde` definen la cola que se recorre al abrir la ficha. */
export function tarjetaCaso(c, { refs, desde, detallada = true } = {}) {
  return el("li", {}, el("a", {
    class: `caso borde-${claseNivel(c.nivel)}`, href: `#/ficha/${c.ref}`, onclick: () => cola.fijar(refs, desde),
  },
  el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(c.id)), chipNivel(c.nivel)),
  el("p", { class: "motivo" }, c.motivo),
  dato("reloj", "Contactar", c.contactar),
  detallada ? dato("plan", "Próxima cuota", c.proxima_cuota) : null,
  detallada ? dato("meta", "Paso simulado", c.meta) : null,
  detallada ? dato("chispa", "Acción", c.accion) : null,
  c.caida_sostenida ? dato("escudo", "Revisión", "requiere un supervisor") : null,
  sesion.rol() === "supervisor" ? dato("visita", "Responsable", c.responsable) : null,
  el("div", { class: "pie" }, el("div", { class: "etiquetas" }, etiquetasDeCaso(c)),
    c.importe_mora === null || c.importe_mora === undefined ? null
      : el("span", { class: "monto" }, el("small", {}, "Esperado en mora"), soles(c.importe_mora))),
  el("i", { class: "flecha" }, icono("adelante"))));
}
