import { icono } from "./iconos.js";
import { api, el, esqueleto, presentacion } from "./ui.js";
import * as cola from "./cola.js";
import * as hoy from "./hoy.js";
import * as bandeja from "./bandeja.js";
import * as ficha from "./ficha.js";
import * as panel from "./panel.js";
import * as ajustes from "./ajustes.js";
import * as piloto from "./piloto.js";
import * as plan from "./plan.js";

const VISTAS = { hoy, bandeja, plan, ficha, panel, piloto, ajustes };
const MENU = [["hoy", "Hoy"], ["bandeja", "Bandeja"], ["plan", "Plan"], ["panel", "Panel"], ["piloto", "Piloto"], ["ajustes", "Ajustes"]];
const vista = document.getElementById("vista");
const menu = document.querySelector(".menu");
const posiciones = new Map(); // para volver a una lista en el mismo punto
let turno = 0;

menu.append(
  el("div", { class: "marca-lateral", "aria-hidden": "true" },
    el("img", { src: "/iconos/icono-192.png", alt: "", width: "40", height: "40" }),
    el("div", {}, el("b", {}, "PULSE AI"), el("small", {}, "Acompañar antes del atraso"))),
  ...MENU.map(([clave, texto]) => el("a", { href: `#/${clave}`, "data-seccion": clave }, icono(clave), el("span", {}, texto))),
);

async function mostrar({ volver = false } = {}) {
  const [, pedida = "hoy", parametro] = location.hash.split("/");
  const seccion = VISTAS[pedida] ? pedida : "hoy";
  const mio = ++turno;
  const marcada = seccion === "ficha" ? cola.origen() : seccion;
  for (const enlace of menu.querySelectorAll("a")) {
    if (enlace.dataset.seccion === marcada) enlace.setAttribute("aria-current", "page");
    else enlace.removeAttribute("aria-current");
  }
  document.querySelectorAll("dialog").forEach((d) => { d.close(); d.remove(); });
  document.body.dataset.seccion = seccion;
  const lienzo = el("div", { class: "lienzo" }, esqueleto());
  vista.replaceChildren(lienzo);
  try {
    const estado = await api("/api/estado");
    if (mio !== turno) return;
    document.getElementById("franja").hidden = estado.origen !== "demo";
    const corte = document.getElementById("corte");
    corte.textContent = `Corte ${estado.fecha_corte}`;
    corte.hidden = false;
    await VISTAS[seccion].mostrar(lienzo, { parametro, estado });
    if (mio === turno && volver && posiciones.has(location.hash)) window.scrollTo(0, posiciones.get(location.hash));
  } catch (error) {
    if (mio !== turno) return;
    lienzo.replaceChildren(el("div", { class: "panel error", role: "alert" },
      el("i", { class: "sello grande" }, icono("alerta")),
      el("h2", {}, "No se pudo mostrar"), el("p", {}, error.message),
      el("button", { type: "button", class: "principal", onclick: () => mostrar() }, "Reintentar")));
  }
}

const interruptor = document.getElementById("presentacion");
interruptor.checked = presentacion.activa();
interruptor.addEventListener("change", () => { presentacion.cambiar(interruptor.checked); mostrar(); });
window.addEventListener("hashchange", (evento) => {
  const anterior = new URL(evento.oldURL).hash;
  posiciones.set(anterior, window.scrollY);
  const volver = anterior.startsWith("#/ficha/") && !location.hash.startsWith("#/ficha/");
  window.scrollTo(0, 0);
  vista.focus({ preventScroll: true }); // los lectores de pantalla anuncian la nueva vista
  mostrar({ volver });
});
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
mostrar();
