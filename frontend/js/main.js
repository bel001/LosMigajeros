import { icono } from "./iconos.js";
import { api, el, esqueleto, presentacion, usuario } from "./ui.js";
import * as cola from "./cola.js";
import * as hoy from "./hoy.js";
import * as bandeja from "./bandeja.js";
import * as ficha from "./ficha.js";
import * as panel from "./panel.js";
import * as ajustes from "./ajustes.js";
import * as piloto from "./piloto.js";
import * as plan from "./plan.js";
import * as copiloto from "./copiloto.js";
import * as continuidad from "./continuidad.js";
import * as integraciones from "./integraciones.js";

const VISTAS = { hoy, bandeja, plan, copiloto, continuidad, ficha, impacto: panel, panel, piloto, integraciones,
  modelo: integraciones, ajustes };
const MENU = [["hoy", "Hoy"], ["bandeja", "Cartera"], ["copiloto", "Copilot"], ["continuidad", "Continuidad"],
  ["impacto", "Impacto"], ["integraciones", "Integraciones"]];
// Pantallas que viven dentro de otra sección del menú.
const SECCION = { plan: "bandeja", panel: "impacto", piloto: "impacto", modelo: "integraciones", ajustes: "integraciones" };
const vista = document.getElementById("vista");
const menu = document.querySelector(".menu");
const posiciones = new Map(); // para volver a una lista en el mismo punto
let turno = 0;

menu.append(
  el("div", { class: "marca-lateral", "aria-hidden": "true" },
    el("img", { src: "/iconos/icono-192.png", alt: "", width: "40", height: "40" }),
    el("div", {}, el("b", {}, "PULSE AI"), el("small", {}, "Acompañar antes del atraso"))),
  ...MENU.map(([clave, texto]) => el("a", { href: `#/${clave}`, "data-seccion": clave },
    icono(clave === "bandeja" || clave === "hoy" ? clave : clave === "impacto" ? "panel" : clave), el("span", {}, texto))),
);

async function mostrar({ volver = false } = {}) {
  const [, pedida = "hoy", parametro] = location.hash.split("/");
  const seccion = VISTAS[pedida] ? pedida : "hoy";
  const mio = ++turno;
  const origen = seccion === "ficha" ? cola.origen() : seccion;
  const marcada = SECCION[origen] || origen;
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
    await VISTAS[seccion].mostrar(lienzo, { parametro, estado, seccion });
    if (mio === turno && volver && posiciones.has(location.hash)) window.scrollTo(0, posiciones.get(location.hash));
  } catch (error) {
    if (mio !== turno) return;
    lienzo.replaceChildren(el("div", { class: "panel error", role: "alert" },
      el("i", { class: "sello grande" }, icono("alerta")),
      el("h2", {}, "No se pudo mostrar"), el("p", {}, error.message),
      el("button", { type: "button", class: "principal", onclick: () => mostrar() }, "Reintentar")));
  }
}

const selector = document.getElementById("usuario");
api("/api/usuarios").then(({ usuarios }) => {
  selector.replaceChildren(...usuarios.map((u) => el("option", { value: u.id }, u.nombre.replace(" (demo)", ""))));
  selector.value = usuarios.some((u) => u.id === usuario.actual()) ? usuario.actual() : usuarios[0].id;
  usuario.cambiar(selector.value);
  selector.hidden = false;
}).catch(() => { /* sin datos todavía: la vista ya lo explica */ });
selector.addEventListener("change", () => { usuario.cambiar(selector.value); mostrar(); });
document.getElementById("ir-integraciones").append(icono("integraciones"));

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
