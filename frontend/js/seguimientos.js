// Compromisos y revisiones pendientes, por fecha.
import * as cola from "./cola.js";
import { icono } from "./iconos.js";
import { api, chipNivel, claseNivel, codigo, el, titulo, vacio } from "./ui.js";

export async function mostrar(lienzo) {
  const d = await api("/api/seguimientos");
  const refs = d.seguimientos.map((s) => s.ref);
  const grupos = [["Vencidos", (s) => s.vencido], ["Para hoy", (s) => s.hoy], ["Próximos", (s) => !s.vencido && !s.hoy]];
  lienzo.replaceChildren(...[
    titulo("Compromisos", "Promesas y revisiones que alguien debe confirmar."),
    ...grupos.map(([nombre, filtro]) => {
      const lista = d.seguimientos.filter(filtro);
      return lista.length ? el("section", {}, el("h2", { class: "grupo" }, `${nombre} · ${lista.length}`),
        el("ul", { class: "lista" }, lista.map((s) => el("li", {}, el("a", {
          class: `caso compacto borde-${claseNivel(s.nivel)}`, href: `#/ficha/${s.ref}`, onclick: () => cola.fijar(refs, "seguimientos"),
        }, el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(s.id)), chipNivel(s.nivel)),
        el("p", { class: "dato" }, icono("reloj"), el("span", {}, `${s.fecha} · ${s.motivo}`)),
        el("i", { class: "flecha" }, icono("adelante"))))))) : null;
    }),
    d.seguimientos.length ? null : vacio("Sin compromisos pendientes", "Las promesas que registres aparecerán aquí con su fecha de revisión."),
  ].filter(Boolean));
}
