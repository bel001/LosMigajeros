import { api, el, presentacion } from "./ui.js";
import * as bandeja from "./bandeja.js";
import * as ficha from "./ficha.js";
import * as panel from "./panel.js";
import * as ajustes from "./ajustes.js";
import * as piloto from "./piloto.js";
import * as plan from "./plan.js";

const VISTAS = { bandeja, plan, ficha, panel, piloto, ajustes };
const vista = document.getElementById("vista");
let turno = 0;

async function mostrar() {
  const [, seccion = "bandeja", parametro] = location.hash.split("/");
  const modulo = VISTAS[seccion] || bandeja;
  const mio = ++turno;
  for (const enlace of document.querySelectorAll(".menu a")) {
    const activa = enlace.dataset.seccion === (seccion === "ficha" ? "bandeja" : seccion);
    if (activa) enlace.setAttribute("aria-current", "page");
    else enlace.removeAttribute("aria-current");
  }
  const lienzo = el("div", {}, el("p", { class: "cargando" }, "Cargando…"));
  vista.replaceChildren(lienzo);
  try {
    const estado = await api("/api/estado");
    if (mio !== turno) return;
    document.getElementById("franja").hidden = estado.origen !== "demo";
    await modulo.mostrar(lienzo, { parametro, estado });
  } catch (error) {
    if (mio !== turno) return;
    lienzo.replaceChildren(el("div", { class: "panel error", role: "alert" },
      el("h2", {}, "No se pudo mostrar"), el("p", {}, error.message),
      el("button", { type: "button", onclick: mostrar }, "Reintentar")));
  }
}

const interruptor = document.getElementById("presentacion");
interruptor.checked = presentacion.activa();
interruptor.addEventListener("change", () => { presentacion.cambiar(interruptor.checked); mostrar(); });
window.addEventListener("hashchange", () => {
  window.scrollTo(0, 0);
  vista.focus({ preventScroll: true }); // los lectores de pantalla anuncian la nueva vista
  mostrar();
});
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
mostrar();
