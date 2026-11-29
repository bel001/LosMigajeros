// Utilidades de interfaz. Todo texto entra con textContent (nunca innerHTML).
import { icono } from "./iconos.js";

export const MAYOR_RIESGO = "El mayor riesgo no es una cuota: es la terminación anticipada del contrato. Por eso importa prevenir.";
export const ESTADOS = { pendiente: "Pendiente", gestionado: "Gestionado", promesa_vencida: "Promesa vencida" };
export const GRUPOS = { pulse: "Piloto: PULSE", control: "Piloto: proceso actual" };

export function el(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [clave, valor] of Object.entries(atributos)) {
    if (valor === null || valor === undefined || valor === false) continue;
    if (clave.startsWith("on")) nodo.addEventListener(clave.slice(2), valor);
    else nodo.setAttribute(clave, valor === true ? "" : valor);
  }
  nodo.append(...hijos.flat(Infinity).filter((h) => h !== null && h !== undefined && h !== false && h !== ""));
  return nodo;
}

export function svg(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElementNS("http://www.w3.org/2000/svg", etiqueta);
  for (const [clave, valor] of Object.entries(atributos)) nodo.setAttribute(clave, valor);
  nodo.append(...hijos);
  return nodo;
}

// Usuario ficticio elegido en este navegador. El servidor valida qué puede hacer su rol.
export const usuario = {
  actual: () => preferencia.leer("usuario", "ejecutivo-a"),
  cambiar: (id) => preferencia.guardar("usuario", id),
  esSupervisor: () => usuario.actual() === "supervisor",
};

export async function api(ruta, { metodo = "GET", cuerpo } = {}) {
  let respuesta;
  try {
    respuesta = await fetch(ruta, {
      method: metodo,
      headers: { "X-Usuario": usuario.actual(), ...(metodo === "GET" ? {} : { "Content-Type": "application/json" }) },
      body: metodo === "GET" ? undefined : JSON.stringify(cuerpo ?? {}),
    });
  } catch {
    throw new Error("No hay conexión con PULSE. Revisa que la app esté encendida (python -m app).");
  }
  const datos = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok) {
    const detalle = Array.isArray(datos.detail)
      ? datos.detail.map((d) => d.msg.replace(/^Value error, /, "")).join(". ")
      : datos.detail;
    throw new Error(detalle || `Error ${respuesta.status}`);
  }
  return datos;
}

// ---- Preferencias de este navegador (si no hay almacenamiento, la app funciona igual) ----
export const preferencia = {
  leer(clave, inicial = null) {
    try { return localStorage.getItem(`pulse-${clave}`) ?? inicial; } catch { return inicial; }
  },
  guardar(clave, valor) {
    try { localStorage.setItem(`pulse-${clave}`, valor); } catch { /* sin almacenamiento */ }
  },
};
export const presentacion = {
  activa: () => preferencia.leer("presentacion") === "1",
  cambiar: (valor) => preferencia.guardar("presentacion", valor ? "1" : "0"),
};

export function codigo(id) {
  if (!presentacion.activa()) return id;
  const prefijo = (id.match(/^[A-Za-z]{0,3}/) || [""])[0];
  return `${prefijo}•••${id.slice(-2)}`;
}

// ---- Piezas ----
export const claseNivel = (nivel) => nivel.toLowerCase().replace(" ", "-");

export function chipNivel(nivel) {
  const forma = { "Muy alto": "▲▲", Alto: "▲", Medio: "■", Bajo: "●" }[nivel];
  return el("span", { class: `nivel nivel-${claseNivel(nivel)}` }, el("span", { "aria-hidden": "true" }, forma), nivel);
}

export const etiqueta = (texto, tono = "", nombreIcono = null) => el("span", { class: `etiqueta ${tono}`.trim() },
  nombreIcono ? icono(nombreIcono) : null, texto);

export const dato = (nombreIcono, nombre, valor) => (valor
  ? el("p", { class: "dato" }, icono(nombreIcono), el("span", {}, el("b", {}, `${nombre}: `), valor)) : null);

export const cifra = (valor, texto, { nombreIcono = null, tono = "", href = null } = {}) => el(href ? "a" : "div",
  { class: `cifra ${tono}`.trim(), href },
  nombreIcono ? el("i", { class: "sello" }, icono(nombreIcono)) : null,
  el("b", {}, valor), el("span", {}, texto));

export const titulo = (texto, detalle = null, extra = null) => el("div", { class: "encabezado" },
  el("div", {}, el("h1", {}, texto), detalle ? el("p", { class: "nota" }, detalle) : null), extra);

export const tarjeta = (encabezado, ...contenido) => el("section", { class: "panel" },
  encabezado ? el("h2", {}, encabezado) : null, contenido);

export const aviso = (texto, tono = "info", nombreIcono = "escudo") => el("div", { class: `aviso ${tono}` },
  icono(nombreIcono), el("p", {}, texto));

export const vacio = (encabezado, detalle, accion = null) => el("div", { class: "panel vacio" },
  el("i", { class: "sello grande" }, icono("listo")), el("h2", {}, encabezado), detalle ? el("p", {}, detalle) : null, accion);

export const soles = (v) => (v === null || v === undefined ? "—"
  : `S/ ${Number(v).toLocaleString("es-PE", { maximumFractionDigits: 0 })}`);

/** Anillo de avance. `parte` va de 0 a 1; el texto se pasa ya formateado. */
export function anillo(parte, grande, chico, clase = "") {
  const r = 52, largo = 2 * Math.PI * r;
  const arco = svg("circle", { cx: 60, cy: 60, r, class: "arco", "stroke-dasharray": `${largo * Math.max(parte, 0.012)} ${largo}` });
  return el("div", { class: `anillo ${clase}`.trim(), role: "img", "aria-label": `${grande} ${chico}` },
    svg("svg", { viewBox: "0 0 120 120", "aria-hidden": "true" }, svg("circle", { cx: 60, cy: 60, r, class: "riel" }), arco),
    el("div", { "aria-hidden": "true" }, el("b", {}, grande), el("span", {}, chico)));
}

/** Botones de opción excluyente. opciones: [[valor, texto, extra]] */
export function segmentos(nombre, opciones, valor, alElegir, clase = "segmentos") {
  return el("div", { class: clase, role: "group", "aria-label": nombre }, opciones.map(([v, texto, extra]) => el("button", {
    type: "button", "aria-pressed": String(v === valor), onclick: () => alElegir(v),
  }, el("span", {}, texto), extra === undefined ? null : el("b", {}, String(extra)))));
}

/** Pestañas entre pantallas de una misma sección. paginas: [[hash, texto]] */
export const subnav = (nombre, paginas, actual) => el("nav", { class: "segmentos subnav", "aria-label": nombre },
  paginas.map(([destino, texto]) => el("a", { href: `#/${destino}`, "aria-current": destino === actual ? "page" : null }, texto)));

export const SECCIONES = {
  cartera: [["bandeja", "Casos"], ["plan", "Plan de la semana"]],
  impacto: [["impacto", "Resumen"], ["piloto", "Piloto A/B"]],
  integraciones: [["integraciones", "Conexiones"], ["modelo", "Modelo"], ["ajustes", "Ajustes"]],
};

export const esqueleto = () => el("div", { class: "esqueletos", "aria-label": "Cargando" },
  el("i", { class: "alto" }), el("i"), el("i"), el("i"));

let reloj;
export function avisar(texto) {
  const caja = document.getElementById("aviso-flotante");
  caja.replaceChildren(icono("listo"), el("span", {}, texto));
  caja.hidden = false;
  clearTimeout(reloj);
  reloj = setTimeout(() => { caja.hidden = true; }, 3500);
}
