// Pantalla de inicio: avance de la semana y el siguiente caso a un toque.
import { tarjetaCaso } from "./caso.js";
import * as cola from "./cola.js";
import { filtros } from "./bandeja.js";
import { icono } from "./iconos.js";
import { MAYOR_RIESGO, anillo, api, aviso, el, preferencia, segmentos, vacio } from "./ui.js";

const saludo = () => {
  const h = new Date().getHours();
  return h < 12 ? "Buenos días" : h < 19 ? "Buenas tardes" : "Buenas noches";
};

function atajo(numero, texto, nombreIcono, tono, filtro) {
  return el("a", {
    class: `cifra atajo ${numero ? tono : ""}`.trim(), href: "#/bandeja",
    onclick: () => Object.assign(filtros, { nivel: "", estado: "", caida: false, buscar: "" }, filtro),
  }, el("i", { class: "sello" }, icono(nombreIcono)), el("b", {}, String(numero)), el("span", {}, texto));
}

export async function mostrar(lienzo, contexto) {
  const elegido = preferencia.leer("ejecutivo", "");
  const h = await api(`/api/hoy${elegido ? `?ejecutivo=${elegido}` : ""}`);
  const empezar = () => { cola.fijar(h.cola, "hoy"); location.hash = `#/ficha/${h.cola[0]}`; };
  const parte = h.total ? h.gestionados / h.total : 0;

  const portada = el("section", { class: "portada" },
    el("div", { class: "portada-texto" },
      el("p", { class: "sobre" }, `${saludo()} · semana del ${h.inicio}`),
      el("h1", {}, h.pendientes ? `${h.pendientes} personas por acompañar` : "Semana al día"),
      el("p", {}, h.pendientes ? "Llega antes de que el atraso crezca. Empieza por quien más lo necesita."
        : "No quedan casos pendientes. ¡Buen trabajo!"),
      h.pendientes ? el("button", { type: "button", class: "grande claro", onclick: empezar },
        el("span", {}, "Atender el siguiente caso"), icono("adelante")) : null),
    anillo(parte, String(h.gestionados), `de ${h.total} listos`, "sobre-color"));

  const quien = h.ejecutivos > 1 ? segmentos("Mi lista",
    [["", "Todo el equipo"], ...Array.from({ length: Math.min(h.ejecutivos, 6) }, (_, i) => [String(i + 1), `Ejecutivo ${i + 1}`])],
    h.ejecutivo ? String(h.ejecutivo) : "", (v) => { preferencia.guardar("ejecutivo", v); mostrar(lienzo, contexto); }, "fichas") : null;

  lienzo.replaceChildren(
    portada, quien || "",
    el("div", { class: "cifras tres" },
      atajo(h.promesas_vencidas, "promesas vencidas", "reloj", "peligro", { pestana: "atrasados", estado: "promesa_vencida" }),
      atajo(h.caidas_pendientes, "con caída sostenida", "bajada", "alerta", { pestana: "atrasados", caida: true }),
      atajo(h.sorpresas_pendientes, "preventivos por contactar", "chispa", "marca-tono", { pestana: "sorpresas" })),
    el("section", {},
      el("div", { class: "encabezado" }, el("h2", {}, "Siguen en tu lista"),
        el("a", { class: "enlace", href: "#/plan" }, "Ver el plan", icono("adelante"))),
      h.siguientes.length
        ? el("ul", { class: "lista" }, h.siguientes.map((c) => tarjetaCaso(c, { refs: h.cola, desde: "hoy", detallada: false })))
        : vacio("Nada pendiente", "Cuando llegue un nuevo corte, los casos aparecerán aquí.")),
    h.en_espera ? aviso(`${h.en_espera} contrato(s) esperan la fecha de su promesa.`, "info", "reloj") : "",
    aviso(MAYOR_RIESGO, "atencion", "alerta"),
    aviso(`${h.capacidad}. Cada decisión la toma una persona.`),
  );
}
