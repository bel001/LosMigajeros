// Utilidades de interfaz. Todo texto entra con textContent (nunca innerHTML).

export const MAYOR_RIESGO = "El mayor riesgo no es una cuota: es la terminación anticipada del contrato. Por eso importa prevenir.";

export function el(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [clave, valor] of Object.entries(atributos)) {
    if (valor === null || valor === undefined || valor === false) continue;
    if (clave.startsWith("on")) nodo.addEventListener(clave.slice(2), valor);
    else nodo.setAttribute(clave, valor === true ? "" : valor);
  }
  nodo.append(...hijos.flat().filter((h) => h !== null && h !== undefined && h !== false));
  return nodo;
}

export function svg(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElementNS("http://www.w3.org/2000/svg", etiqueta);
  for (const [clave, valor] of Object.entries(atributos)) nodo.setAttribute(clave, valor);
  nodo.append(...hijos);
  return nodo;
}

export async function api(ruta, { metodo = "GET", cuerpo } = {}) {
  let respuesta;
  try {
    respuesta = await fetch(ruta, {
      method: metodo,
      headers: metodo === "GET" ? {} : { "Content-Type": "application/json" },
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

// ---- Modo presentación: preferencia de este navegador ----
const CLAVE = "pulse-presentacion";
export const presentacion = {
  activa() {
    try { return localStorage.getItem(CLAVE) === "1"; } catch { return false; }
  },
  cambiar(valor) {
    try { localStorage.setItem(CLAVE, valor ? "1" : "0"); } catch { /* sin almacenamiento */ }
  },
};

export function codigo(id) {
  if (!presentacion.activa()) return id;
  const prefijo = (id.match(/^[A-Za-z]{0,3}/) || [""])[0];
  return `${prefijo}•••${id.slice(-2)}`;
}

export const chipNivel = (nivel) => {
  const forma = { "Muy alto": "▲▲", Alto: "▲", Medio: "■", Bajo: "●" }[nivel];
  return el("span", { class: `nivel nivel-${nivel.toLowerCase().replace(" ", "-")}` },
    el("span", { "aria-hidden": "true" }, forma), nivel);
};

export const dato = (nombre, valor) => (valor ? el("p", { class: "dato" }, el("b", {}, `${nombre}:`), el("span", {}, valor)) : null);
export const cifra = (valor, texto) => el("div", { class: "cifra" }, el("b", {}, valor), el("span", {}, texto));
export const vacio = (titulo, detalle) => el("div", { class: "panel vacio" }, el("h2", {}, titulo), detalle ? el("p", {}, detalle) : null);
export const soles = (v) => (v === null || v === undefined ? "—"
  : `S/ ${Number(v).toLocaleString("es-PE", { maximumFractionDigits: 0 })}`);

export function seleccion(nombre, opciones, valor, alCambiar) {
  const lista = el("select", { onchange: (e) => alCambiar(e.target.value) },
    opciones.map(([v, texto]) => el("option", { value: v }, texto)));
  lista.value = valor;
  return el("label", {}, nombre, lista);
}

let reloj;
export function avisar(texto) {
  const caja = document.getElementById("aviso-flotante");
  caja.textContent = texto;
  caja.hidden = false;
  clearTimeout(reloj);
  reloj = setTimeout(() => { caja.hidden = true; }, 3500);
}
