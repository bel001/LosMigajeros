// Arranque, sesión y navegación. Cada rol ve su propio espacio de trabajo; el servidor es quien autoriza.
import { icono } from "./iconos.js";
import { api, el, esqueleto, presentacion, sesion } from "./ui.js";
import * as cola from "./cola.js";
import * as login from "./login.js";
import * as jornada from "./jornada.js";
import * as bandeja from "./bandeja.js";
import * as plan from "./plan.js";
import * as ficha from "./ficha.js";
import * as seguimientos from "./seguimientos.js";
import * as continuidad from "./continuidad.js";
import * as copiloto from "./copiloto.js";
import * as operaciones from "./operaciones.js";
import * as gerencia from "./gerencia.js";
import * as panel from "./panel.js";
import * as piloto from "./piloto.js";
import * as reglas from "./reglas.js";
import * as admin from "./admin.js";
import * as integraciones from "./integraciones.js";
import * as reto from "./reto.js";

const VISTAS = {
  jornada, bandeja, plan, ficha, seguimientos, continuidad, copiloto, aprobaciones: copiloto, operaciones,
  gerencia, impacto: panel, piloto, reglas, usuarios: admin, permisos: admin, sistema: admin, auditoria: admin,
  modelo: integraciones, integraciones, reto,
};
// Por rol: [ruta, texto, icono]. En el teléfono se muestran las cinco primeras; el resto, en el botón «Más».
const MENUS = {
  ejecutivo: [["jornada", "Mi jornada", "hoy"], ["bandeja", "Cartera", "bandeja"], ["seguimientos", "Compromisos", "reloj"],
    ["continuidad", "Continuidad", "continuidad"], ["copiloto", "Copilot", "copiloto"]],
  supervisor: [["operaciones", "Operaciones", "hoy"], ["aprobaciones", "Aprobaciones", "escudo"], ["bandeja", "Cartera", "bandeja"],
    ["continuidad", "Continuidad", "continuidad"], ["copiloto", "Copilot", "copiloto"], ["seguimientos", "Compromisos", "reloj"],
    ["impacto", "Impacto", "panel"], ["integraciones", "Integraciones", "integraciones"], ["reto", "Reto", "meta"]],
  gerente: [["gerencia", "Cartera", "hoy"], ["impacto", "Impacto", "panel"], ["piloto", "Piloto", "piloto"],
    ["reglas", "Reglas", "ajustes"], ["copiloto", "Copilot", "copiloto"], ["modelo", "Modelo", "meta"], ["reto", "Reto", "meta"]],
  admin: [["usuarios", "Usuarios", "visita"], ["permisos", "Permisos", "escudo"], ["sistema", "Sistema", "integraciones"],
    ["auditoria", "Auditoría", "plan"], ["reglas", "Reglas", "ajustes"], ["modelo", "Modelo", "meta"], ["reto", "Reto", "meta"]],
};
const SECCION = { plan: "bandeja" }; // pantallas que viven dentro de otra sección del menú

const vista = document.getElementById("vista");
const menu = document.querySelector(".menu");
const cuenta = document.getElementById("cuenta");
const posiciones = new Map();
let turno = 0;

const inicio = () => MENUS[sesion.rol()][0][0];

function armarMenu() {
  const entradas = MENUS[sesion.rol()];
  const enlace = ([clave, texto, nombre], i) => el("a", { href: `#/${clave}`, "data-seccion": clave, class: i > 4 ? "secundario" : null },
    icono(nombre), el("span", {}, texto));
  const extra = entradas.slice(5);
  menu.replaceChildren(...[
    el("div", { class: "marca-lateral" },
      el("img", { src: "/iconos/icono-192.png", alt: "", width: "36", height: "36" }),
      el("div", {}, el("b", {}, "PULSE AI"), el("small", {}, sesion.datos.usuario.rol_nombre))),
    ...entradas.map(enlace),
    extra.length ? el("button", { type: "button", class: "mas", "aria-expanded": "false", onclick: (e) => {
      const abierto = menu.classList.toggle("abierto");
      e.currentTarget.setAttribute("aria-expanded", String(abierto));
    } }, icono("mas"), el("span", {}, "Más")) : null,
  ].filter(Boolean));
}

function armarCabecera() {
  const u = sesion.datos.usuario;
  const reloj = sesion.datos.reloj;
  const marca = document.getElementById("reloj");
  marca.textContent = reloj.simulada ? `${reloj.nombre} · ${reloj.fecha}` : `Hoy ${reloj.fecha} · corte ${sesion.datos.fecha_corte}`;
  marca.classList.toggle("simulado", reloj.simulada);
  marca.hidden = false;
  cuenta.replaceChildren(
    el("div", { class: "quien" }, el("b", {}, u.nombre), el("small", {}, u.equipo ? `${u.rol_nombre} · ${u.equipo}` : u.rol_nombre)),
    el("button", { type: "button", class: "redondo", "aria-label": "Cerrar sesión", title: "Cerrar sesión", onclick: salir }, icono("salir")));
  cuenta.hidden = false;
}

async function salir() {
  try { await api("/api/salir", { metodo: "POST" }); } catch { /* la sesión ya no existe */ }
  cerrarVista();
  await arrancar();
}

function cerrarVista() {
  sesion.datos = null;
  cola.vaciar();
  document.querySelectorAll("dialog").forEach((d) => { d.close(); d.remove(); });
  cuenta.hidden = true;
  document.getElementById("reloj").hidden = true;
  menu.replaceChildren();
  menu.classList.remove("abierto");
}

async function mostrar({ volver = false } = {}) {
  if (!sesion.datos) return;
  const [, pedida = "", parametro] = location.hash.split("/");
  const permitidas = new Set([...MENUS[sesion.rol()].map(([c]) => c), ...(sesion.puede("cartera.ver") ? ["ficha", "plan", "jornada"] : [])]);
  const seccion = permitidas.has(pedida) ? pedida : inicio();
  const mio = ++turno;
  const origen = seccion === "ficha" ? cola.origen() : seccion;
  const marcada = SECCION[origen] || origen;
  for (const a of menu.querySelectorAll("a")) {
    if (a.dataset.seccion === marcada) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  menu.classList.remove("abierto");
  document.querySelectorAll("dialog").forEach((d) => { d.close(); d.remove(); });
  document.body.dataset.seccion = seccion;
  const lienzo = el("div", { class: "lienzo" }, esqueleto());
  vista.replaceChildren(lienzo);
  try {
    const datos = await api("/api/sesion"); // reloj y permisos al día
    if (mio !== turno) return;
    if (!datos.autenticado) { sesion.alPerderla(); return; }
    sesion.datos = datos;
    armarCabecera();
    await VISTAS[seccion].mostrar(lienzo, { parametro, seccion });
    if (mio === turno && volver && posiciones.has(location.hash)) window.scrollTo(0, posiciones.get(location.hash));
  } catch (error) {
    if (mio !== turno || !sesion.datos) return;
    lienzo.replaceChildren(el("div", { class: "panel error", role: "alert" },
      el("i", { class: "sello grande" }, icono("alerta")),
      el("h2", {}, "No se pudo mostrar"), el("p", {}, error.message),
      el("button", { type: "button", class: "principal", onclick: () => mostrar() }, "Reintentar")));
  }
}

async function arrancar() {
  let datos;
  try {
    datos = await api("/api/sesion");
  } catch (error) {
    vista.replaceChildren(el("div", { class: "lienzo" }, el("div", { class: "panel error", role: "alert" },
      el("h2", {}, "PULSE no está listo"), el("p", {}, error.message),
      el("button", { type: "button", class: "principal", onclick: arrancar }, "Reintentar"))));
    return;
  }
  document.getElementById("franja").hidden = !datos.demo;
  document.body.classList.toggle("sin-sesion", !datos.autenticado);
  if (!datos.autenticado) {
    login.mostrar(vista, datos, async (nueva) => {
      sesion.datos = nueva;
      document.body.classList.remove("sin-sesion");
      armarMenu();
      armarCabecera();
      if (location.hash === `#/${inicio()}`) await mostrar();
      else location.hash = `#/${inicio()}`;
    });
    return;
  }
  sesion.datos = datos;
  armarMenu();
  armarCabecera();
  await mostrar();
}

sesion.alPerderla = () => { if (sesion.datos) { cerrarVista(); arrancar(); } };
sesion.alCambiarReloj = armarCabecera;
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
arrancar();
