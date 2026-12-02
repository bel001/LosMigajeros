"use strict";
/* Recorrido guiado: 1) a quién revisar  2) qué tan confiable es  3) qué falta entregar.
   Todo viene de la API local; el texto se inserta con textContent (nunca innerHTML). */

const $ = (id) => document.getElementById(id);
const NIVELES = { alto: "Alta", medio: "Media", bajo: "Baja" };
const MODELOS = { pagos_gps: "Pagos + GPS", pagos: "Solo pagos", gps: "Solo GPS", reglas: "Reglas simples" };
const POR_PAGINA = 10;

let datos = null;
let vista = "hoy";
const estadoLista = { nivel: "alto", buscar: "", pagina: 1 };

const el = (tag, cls, ...hijos) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...hijos.filter((h) => h !== null && h !== undefined && h !== false));
  return e;
};
const pct = (v, d = 0) => (v == null ? "—" : `${(100 * v).toFixed(d)} %`);
const signo = (v, d = 1) => `${v > 0 ? "+" : ""}${Number(v).toFixed(d)}`;
async function api(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

async function cargar() {
  $("load-state").hidden = false;
  $("error-state").hidden = true;
  try {
    const [resumen, metricas, alertas, entregas, gps] = await Promise.all([
      api("/api/resumen"), api("/api/metricas"), api("/api/alertas"), api("/api/entregas"),
      api("/api/gps/estado").catch(() => ({ estado: "no_disponible" })),
    ]);
    datos = { resumen, metricas, alertas: alertas.alertas, entregas, gps };
    $("load-state").hidden = true;
    pintar();
  } catch (_) {
    $("load-state").hidden = true;
    $("error-state").hidden = false;
  }
}

/* ---------------------------------------------------------------- 1. A quién revisar */
function partesMotivo(a) {
  const partes = String(a.motivo || "").split(" · ").map((t) => t.trim()).filter(Boolean);
  return partes.length ? partes : (a.factores || []).map((f) => f.texto);
}

function tarjetaCaso(a) {
  const motivos = partesMotivo(a);
  return el("article", `caso ${a.nivel_riesgo}`,
    el("div", "pos", el("small", null, "PUESTO"), String(a.posicion)),
    el("div", null,
      el("h3", null, a.contrato_id, el("span", `pill ${a.nivel_riesgo}`, `Prioridad ${NIVELES[a.nivel_riesgo]}`)),
      el("ul", null, ...motivos.slice(0, 3).map((m) => el("li", null, m))),
      el("div", "accion", el("b", null, "Qué hacer"), a.accion || "Revisar el contexto del contrato antes de decidir."),
    ),
    (() => {
      const b = el("button", "ver", "Ver por qué");
      b.type = "button";
      b.setAttribute("aria-label", `Ver detalle del contrato ${a.contrato_id}`);
      b.addEventListener("click", () => abrirDetalle(a));
      return b;
    })(),
  );
}

function pintarLista(host) {
  const { nivel, buscar } = estadoLista;
  const q = buscar.trim().toLowerCase();
  const filtradas = datos.alertas.filter((a) => (!nivel || a.nivel_riesgo === nivel) && a.contrato_id.toLowerCase().includes(q));
  const paginas = Math.max(1, Math.ceil(filtradas.length / POR_PAGINA));
  estadoLista.pagina = Math.min(estadoLista.pagina, paginas);
  const ini = (estadoLista.pagina - 1) * POR_PAGINA;
  const visibles = filtradas.slice(ini, ini + POR_PAGINA);

  $("conteo").textContent = `${filtradas.length} ${filtradas.length === 1 ? "contrato" : "contratos"}`;
  host.replaceChildren(...(visibles.length ? visibles.map(tarjetaCaso)
    : [el("p", "vacio", q ? `Ningún contrato coincide con “${buscar}”.` : "No hay contratos en este grupo.")]));

  const pager = $("pager");
  pager.hidden = filtradas.length <= POR_PAGINA;
  pager.replaceChildren(
    (() => { const b = el("button", "boton", "← Anteriores"); b.type = "button"; b.disabled = estadoLista.pagina <= 1; b.addEventListener("click", () => { estadoLista.pagina -= 1; pintarLista(host); }); return b; })(),
    el("span", null, `${ini + 1}–${Math.min(ini + POR_PAGINA, filtradas.length)} de ${filtradas.length}`),
    (() => { const b = el("button", "boton", "Siguientes →"); b.type = "button"; b.disabled = estadoLista.pagina >= paginas; b.addEventListener("click", () => { estadoLista.pagina += 1; pintarLista(host); }); return b; })(),
  );
  document.querySelectorAll("[data-nivel]").forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.nivel === nivel)));
}

function vistaHoy() {
  const { resumen } = datos;
  const r = resumen.por_riesgo || {};
  const total = resumen.universo?.evaluados ?? datos.alertas.length;
  const meta = resumen.meta;
  const v = el("div", "vista");
  v.append(el("h1", null, `Revisa primero estos ${r.alto || 0} contratos`),
    el("p", "lead", `De ${total} contratos, el modelo marca el 20 % con más probabilidad de llegar a 7 o más días de atraso tras el corte del ${meta.fecha_corte}. Empieza por arriba de la lista y decide tú qué gestión hacer.`));

  v.append((() => { const ol = el("ol", "como",
    el("li", null, el("b", null, "El modelo lee las señales"), "Historial de pagos y uso del vehículo (GPS), hasta el corte."),
    el("li", null, el("b", null, "Ordena por riesgo"), "Los más probables de atrasarse quedan al inicio, con el motivo en palabras simples."),
    el("li", null, el("b", null, "Tú decides"), "Revisas el caso y eliges la gestión. Nada se envía ni se bloquea solo."));
    return ol; })());

  const cifras = el("div", "cifras");
  const tarjeta = (nivel, n, titulo, nota, clase) => {
    const b = el("button", `cifra ${clase}`, el("b", null, String(n)), el("span", "t", titulo), el("small", null, nota));
    b.type = "button";
    b.dataset.nivel = nivel;
    b.addEventListener("click", () => { estadoLista.nivel = nivel; estadoLista.pagina = 1; pintarLista($("lista")); });
    return b;
  };
  cifras.append(
    tarjeta("alto", r.alto || 0, "Prioridad alta", "Revisar primero", "alto"),
    tarjeta("medio", r.medio || 0, "Prioridad media", "Seguir de cerca", "medio"),
    tarjeta("bajo", r.bajo || 0, "Prioridad baja", "Sin alerta por ahora", "bajo"),
    tarjeta("", total, "Todos los contratos", "Lista completa", ""),
  );
  v.append(cifras);

  const sec = el("section", "seccion");
  sec.append(el("h2", null, "Lista de trabajo"), el("p", "muted", "Elige un grupo en las tarjetas de arriba y abre «Ver por qué» para entender cada caso."));
  const filtros = el("div", "filtros");
  const buscar = el("input"); buscar.type = "search"; buscar.placeholder = "Buscar contrato (ej. CLI97885)"; buscar.autocomplete = "off";
  buscar.setAttribute("aria-label", "Buscar por código de contrato"); buscar.value = estadoLista.buscar;
  buscar.addEventListener("input", () => { estadoLista.buscar = buscar.value; estadoLista.pagina = 1; pintarLista($("lista")); });
  const conteo = el("output", "conteo"); conteo.id = "conteo";
  filtros.append(buscar, conteo);
  const lista = el("div", "lista"); lista.id = "lista";
  const pager = el("nav", "pager"); pager.id = "pager"; pager.setAttribute("aria-label", "Páginas de la lista");
  sec.append(filtros, lista, pager);
  v.append(sec);
  $("contenido").replaceChildren(v);
  pintarLista(lista);
}

function abrirDetalle(a) {
  $("detalle-titulo").textContent = `Contrato ${a.contrato_id}`;
  const motivos = partesMotivo(a);
  $("detalle-cuerpo").replaceChildren(
    el("p", null, el("span", `pill ${a.nivel_riesgo}`, `Prioridad ${NIVELES[a.nivel_riesgo]}`), ` · puesto ${a.posicion} de ${datos.alertas.length}${a.producto && a.producto !== "No informado" ? ` · ${a.producto}` : ""}${a.segmento_nombre ? ` · ${a.segmento_nombre}` : ""}`),
    el("h3", null, "Por qué aparece"),
    el("ul", null, ...motivos.map((m) => el("li", null, m))),
    el("p", "muted", "Son asociaciones del modelo sobre el vehículo y el contrato; no son causas ni un juicio sobre la persona."),
    el("div", "accion", el("b", null, "Qué hacer"), a.accion || "Revisar el contexto del contrato antes de decidir.", el("br"), el("em", null, "Requiere revisión humana.")),
  );
  $("detalle").showModal();
}

/* ---------------------------------------------------------------- 2. Qué tan confiable es */
function barrasModelos(m, principal) {
  const lista = m.modelos.filter((x) => x.algoritmo === principal || x.algoritmo === "reglas");
  const orden = ["pagos_gps", "pagos", "reglas", "gps"];
  lista.sort((a, b) => orden.indexOf(a.modelo) - orden.indexOf(b.modelo));
  const azar = m.meta.pct_top;
  const host = el("div", "barras");
  lista.forEach((x) => {
    const relleno = el("i", "relleno"); relleno.style.width = `${100 * x.recall_media}%`;
    const marca = el("i", "azar"); marca.style.left = `${100 * azar}%`;
    const esPrincipal = x.modelo === "pagos_gps";
    host.append(el("div", `barra-fila${esPrincipal ? " principal" : ""}`,
      el("span", "nom", MODELOS[x.modelo]), el("div", "pista", relleno, marca), el("span", "valor", pct(x.recall_media))));
  });
  return host;
}

function graficoIntervalo(c) {
  const ns = "http://www.w3.org/2000/svg";
  const W = 560, H = 78, M = 28;
  const min = Math.min(-5, Math.floor(c.ic_bajo_pp) - 1), max = Math.max(5, Math.ceil(c.ic_alto_pp) + 1);
  const x = (v) => M + ((v - min) / (max - min)) * (W - 2 * M);
  const s = document.createElementNS(ns, "svg");
  s.setAttribute("viewBox", `0 0 ${W} ${H}`); s.setAttribute("role", "img");
  s.setAttribute("aria-label", `Diferencia ${signo(c.diferencia_pp)} puntos; intervalo de ${signo(c.ic_bajo_pp)} a ${signo(c.ic_alto_pp)}`);
  const add = (tag, attrs, texto) => { const n = document.createElementNS(ns, tag); Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); if (texto != null) n.textContent = texto; s.append(n); };
  add("line", { class: "eje", x1: M, x2: W - M, y1: 40, y2: 40 });
  for (let v = Math.ceil(min / 2) * 2; v <= max; v += 2) add("text", { x: x(v), y: 66, "text-anchor": "middle" }, String(v));
  add("line", { class: "cero", x1: x(0), x2: x(0), y1: 22, y2: 50 });
  add("line", { class: "rango", x1: x(c.ic_bajo_pp), x2: x(c.ic_alto_pp), y1: 40, y2: 40 });
  add("circle", { class: "punto", cx: x(c.diferencia_pp), cy: 40, r: 7 });
  add("text", { x: x(0), y: 14, "text-anchor": "middle" }, "0 = sin diferencia");
  const wrap = el("div", "intervalo"); wrap.append(s);
  return wrap;
}

function vistaConfiable() {
  const { metricas, resumen } = datos;
  const meta = metricas.meta;
  const principal = meta.algoritmo_principal;
  const pg = metricas.modelos.find((x) => x.modelo === "pagos_gps" && x.algoritmo === principal);
  const solo = metricas.modelos.find((x) => x.modelo === "pagos" && x.algoritmo === principal);
  const gps = metricas.modelos.find((x) => x.modelo === "gps" && x.algoritmo === principal);
  const c = metricas.comparacion || resumen.comparacion;
  const top = Math.round(100 * meta.pct_top);
  const v = el("div", "vista");
  v.append(el("h1", null, "Qué tan confiable es el modelo"),
    el("p", "lead", "Resultados reales del backtest: se simuló el modelo en cortes pasados y se comparó con lo que de verdad ocurrió."));

  if (pg) {
    const veces = pg.recall_media / meta.pct_top;
    v.append(el("div", "titular",
      el("div", "grande", `${Math.round(100 * pg.recall_media)} de cada 100`),
      el("p", null, `De los contratos que sí se atrasaron, ${Math.round(100 * pg.recall_media)} de cada 100 estaban en la lista del ${top} % que el modelo marcó como más riesgosa. Elegir al azar acertaría ${top} de cada 100: el modelo rinde unas ${veces.toFixed(1).replace(".", ",")} veces mejor.`),
      el("p", "muted", `Medida: Recall@${top} %, promedio de ${pg.n_cortes} cortes, ${pg.n_positivos} casos de atraso en total (tasa base ${pct(pg.tasa_base)}). Variación entre cortes: ± ${(100 * pg.recall_std).toFixed(1)} pp.`)));
  }

  const comp = el("section", "seccion");
  comp.append(el("h2", null, "Comparación entre enfoques"), el("p", "muted", `Cuánto del atraso real cae dentro del ${top} % de mayor riesgo. La línea roja punteada es el azar.`));
  comp.append(barrasModelos(metricas, principal), el("p", "leyenda", el("i"), `Azar: ${top} %. Algoritmo principal: ${principal}; reglas simples no aprenden de los datos.`));
  v.append(comp);

  const gpsSec = el("section", "seccion");
  gpsSec.append(el("h2", null, "¿El GPS ayuda?"));
  if (c && Number.isFinite(c.diferencia_pp)) {
    gpsSec.append(el("p", "muted", `Pagos + GPS frente a solo pagos: ${signo(c.diferencia_pp)} puntos porcentuales (intervalo de ${signo(c.ic_bajo_pp)} a ${signo(c.ic_alto_pp)}).`),
      graficoIntervalo(c),
      el("p", `veredicto${c.veredicto === "a_favor" ? " favor" : ""}`, c.texto || "Sin veredicto disponible."));
  }
  if (gps && solo) {
    gpsSec.append(el("p", "muted", `El GPS solo acierta ${pct(gps.recall_media)} (por encima del azar, ${top} %), pero menos que el historial de pagos (${pct(solo.recall_media)}). Hoy el valor principal está en los pagos; el GPS suma poco y no se puede probar que mejore.`));
  }
  v.append(gpsSec);

  const lim = el("section", "seccion");
  lim.append(el("h2", null, "Lo que hay que tener presente"));
  const textos = [
    meta.alcance_metricas ? `${meta.alcance_metricas[0].toUpperCase()}${meta.alcance_metricas.slice(1)}.` : null,
    `Solo ${pg ? pg.n_cortes : metricas.comparacion?.cortes ?? "pocos"} cortes semanales: la medida puede cambiar bastante con más datos.`,
    ...(resumen.calidad_datos?.advertencias || []),
    "Un puesto alto no es una causa ni una sentencia; es una prioridad para que una persona revise.",
  ].filter(Boolean);
  lim.append(el("ul", "limites", ...textos.map((t) => el("li", null, t))));
  const det = el("details");
  det.append(el("summary", null, "Ver todos los algoritmos probados"));
  const tabla = el("table");
  tabla.append(el("thead", null, el("tr", null, el("th", null, "Enfoque"), el("th", null, "Algoritmo"), el("th", "n", `Recall@${top} %`), el("th", "n", "± entre cortes"), el("th", "n", "PR-AUC media"))),
    el("tbody", null, ...metricas.modelos.map((x) => el("tr", null, el("td", null, MODELOS[x.modelo]), el("td", null, x.algoritmo),
      el("td", "n", pct(x.recall_media, 1)), el("td", "n", x.recall_std == null ? "—" : `± ${(100 * x.recall_std).toFixed(1)}`),
      el("td", "n", x.pr_auc_media == null ? "—" : x.pr_auc_media.toFixed(3))))));
  det.append(el("div", "tabla", tabla));
  lim.append(det);
  v.append(lim);
  $("contenido").replaceChildren(v);
}

/* ---------------------------------------------------------------- 3. Qué falta entregar */
function tarea(clase, simbolo, titulo, texto, extra, accion) {
  return el("article", "tarea", el("div", `estado ${clase}`, simbolo), el("div", null, el("h3", null, titulo), el("p", null, texto), extra), accion);
}

function vistaEntrega() {
  const { entregas, gps } = datos;
  const e1 = entregas.entregable_1 || {}, e2 = entregas.entregable_2 || {};
  const v = el("div", "vista");
  v.append(el("h1", null, "Qué falta entregar"),
    el("p", "lead", "Plazo: miércoles 2 de diciembre, 4:00 p. m. (hora de Lima). Esto es lo que ya está listo y lo que sigue pendiente."));
  const lista = el("div", "tareas");

  const dl = (n) => { const a = el("a", "boton primario", "Descargar CSV"); a.href = `/api/entregas/${n}.csv`; a.download = ""; return a; };
  const e1listo = /validado|preparado/.test(e1.estado || "");
  lista.append(tarea(e1listo ? "revisar" : "falta", e1listo ? "!" : "×", `Entregable 1 · ${e1.filas ?? 492} contratos`,
    e1listo ? `Formato válido, corte ${e1.corte || "1/11"}, top ${e1.top_k ?? 98}. Falta confirmar que el GPS usado no incluye datos posteriores al corte.` : "Aún no se preparó el archivo.", null, e1listo ? dl(1) : null));

  const e2listo = /validado|preparado/.test(e2.estado || "");
  lista.append(tarea(e2listo ? "revisar" : "falta", e2listo ? "!" : "×", `Entregable 2 · ${e2.filas_esperadas ?? 702} cuotas`,
    e2listo ? "Archivo preparado; revisar la trazabilidad temporal antes de enviar." : "Falta la plantilla oficial de 702 cuotas (se descarga de «Data del reto»). Sin ella no se puede generar el CSV ni la agenda por cliente.", null, e2listo ? dl(2) : null));

  if (gps.estado === "disponible") {
    const avance = gps.unidades ? (100 * gps.en_cache) / gps.unidades : 0;
    const barra = el("div", "progreso", el("i")); barra.firstChild.style.width = `${avance}%`;
    lista.append(tarea("revisar", "!", "Semana nueva de GPS (2–8 nov.)", `${gps.en_cache} de ${gps.unidades} unidades descargadas (${avance.toFixed(0)} %). Es opcional para el Entregable 2; no se usa hasta completar la descarga y re-puntuar.`, barra, null));
  }

  lista.append(tarea("falta", "×", "Repositorio, video y láminas", "Repositorio con licencia MIT, video de máximo 1 minuto y PDF de hasta 7 láminas. El borrador del guion está en docs/ENTREGA_HACKCIS_BORRADOR.md; los archivos finales aún no se han producido.", null, null));
  v.append(lista);

  const lims = (entregas.limites || []);
  if (lims.length) v.append(el("section", "seccion", el("h2", null, "Límites a declarar"), el("ul", "limites", ...lims.map((t) => el("li", null, t)))));
  v.append(el("p", "aviso neutro", "Para el detalle por contrato y la agenda por cliente (cuando exista el Entregable 2), abre el ",
    (() => { const a = el("a", null, "tablero completo"); a.href = "dashboard.html"; return a; })(), "."));
  $("contenido").replaceChildren(v);
}

/* ---------------------------------------------------------------- navegación */
function pintar() {
  if (!datos) return;
  document.querySelectorAll("[data-vista]").forEach((b) => (b.dataset.vista === vista ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
  const titulos = { hoy: "A quién revisar", confiable: "Qué tan confiable es", entrega: "Qué falta entregar" };
  document.title = `${titulos[vista]} · PULSE`;
  ({ hoy: vistaHoy, confiable: vistaConfiable, entrega: vistaEntrega })[vista]();
}
function ir(nueva, empujar = true) {
  if (!["hoy", "confiable", "entrega"].includes(nueva)) nueva = "hoy";
  vista = nueva;
  if (empujar) history.replaceState(null, "", `#${nueva}`);
  pintar();
  window.scrollTo({ top: 0 });
}
document.querySelectorAll("[data-vista]").forEach((b) => b.addEventListener("click", () => ir(b.dataset.vista)));
window.addEventListener("hashchange", () => ir(location.hash.slice(1), false));
$("retry").addEventListener("click", cargar);
$("cerrar").addEventListener("click", () => $("detalle").close());
vista = ["hoy", "confiable", "entrega"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "hoy";
cargar();
