import { tarjetaCaso } from "./caso.js";
import { icono } from "./iconos.js";
import { SECCIONES, api, aviso, el, esqueleto, segmentos, subnav, titulo, vacio } from "./ui.js";

const NOMBRES = { atrasados: "Ya atrasados", sorpresas: "Sorpresas" };
// Se conservan al ir a una ficha y volver; la pantalla Hoy puede fijarlos.
export const filtros = { pestana: "atrasados", nivel: "", orden: "riesgo", estado: "", caida: false, buscar: "" };
let pedido = 0;

function chip(texto, activo, alTocar, tono = "") {
  return el("button", { type: "button", class: tono, "aria-pressed": String(activo), onclick: alTocar }, texto);
}

function exportacion() {
  const resultado = el("p", { role: "status" });
  return el("details", { class: "panel" },
    el("summary", {}, "Exportar gestiones"),
    el("p", { class: "nota" }, "Este archivo es lo que en el futuro le enseña al modelo qué acción funciona con qué cliente. "
      + "Se guarda en la carpeta local de datos, que nunca va a git."),
    el("button", { type: "button", class: "ancho", onclick: async () => {
      try {
        const r = await api("/api/gestiones/exportar", { metodo: "POST" });
        resultado.textContent = `${r.filas} gestión(es) guardadas en ${r.archivo}`;
      } catch (e) { resultado.textContent = e.message; }
    } }, icono("bajar"), "Exportar a CSV"), resultado);
}

export async function mostrar(lienzo, { estado }) {
  const faltan = ["bandeja_cobranzas.csv", "sorpresas.csv"].filter((a) => estado.faltantes.includes(a));
  const pestanas = el("div");
  const chips = el("div", { class: "fichas", role: "group", "aria-label": "Filtros" });
  const lista = el("ul", { class: "lista" });
  const conteo = el("p", { class: "nota", role: "status" });
  let datos = null;

  function pintar() {
    const buscado = filtros.buscar.trim().toLowerCase();
    const visibles = datos.casos.filter((c) => (!filtros.caida || c.caida_sostenida) && c.id.toLowerCase().includes(buscado));
    const refs = visibles.map((c) => c.ref);
    conteo.replaceChildren(`${visibles.length} caso(s)`,
      filtros.orden === "importe" ? " · primero los de mayor importe esperado en mora" : " · ranking oficial del modelo",
      filtros.orden === "importe" && !datos.con_montos ? el("a", { href: "#/ajustes" }, " · complete el monto para ver soles") : "");
    lista.replaceChildren(...visibles.map((c) => tarjetaCaso(c, { refs, desde: "bandeja" })));
    if (!visibles.length) {
      lista.replaceChildren(el("li", {}, vacio("No hay casos aquí", "Prueba quitando algún filtro.",
        el("button", { type: "button", onclick: () => { Object.assign(filtros, { nivel: "", estado: "", caida: false, buscar: "" }); buscador.value = ""; cargar(); } }, "Quitar filtros"))));
    }
    pintarChips();
  }

  function pintarChips() {
    const alternar = (campo, valor) => () => { filtros[campo] = filtros[campo] === valor ? "" : valor; cargar(); };
    const previo = chips.scrollLeft;
    chips.replaceChildren(
      chip("Caída sostenida", filtros.caida, () => { filtros.caida = !filtros.caida; pintar(); }),
      chip("Pendiente", filtros.estado === "pendiente", alternar("estado", "pendiente")),
      chip("Promesa vencida", filtros.estado === "promesa_vencida", alternar("estado", "promesa_vencida")),
      chip("Gestionado", filtros.estado === "gestionado", alternar("estado", "gestionado")),
      ...["Muy alto", "Alto", "Medio", "Bajo"].map((n) => chip(n, filtros.nivel === n, alternar("nivel", n))),
    );
    chips.scrollLeft = previo;
  }

  async function cargar() {
    const turno = ++pedido;
    if (!datos) lista.replaceChildren(el("li", {}, esqueleto()));
    const consulta = new URLSearchParams(["pestana", "nivel", "orden", "estado"]
      .filter((k) => filtros[k]).map((k) => [k, filtros[k]]));
    const respuesta = await api(`/api/bandeja?${consulta}`);
    if (turno !== pedido) return;
    datos = respuesta;
    pestanas.replaceChildren(segmentos("Tipo de caso",
      Object.entries(NOMBRES).map(([clave, nombre]) => [clave, nombre, datos.conteos[clave]]),
      filtros.pestana, (v) => { filtros.pestana = v; cargar(); }));
    pintar();
  }

  const buscador = el("input", {
    type: "search", placeholder: "Buscar código", "aria-label": "Buscar código de cliente", autocomplete: "off",
    oninput: (e) => { filtros.buscar = e.target.value; if (datos) pintar(); },
  });
  buscador.value = filtros.buscar;
  const orden = el("select", { "aria-label": "Ordenar por", onchange: (e) => { filtros.orden = e.target.value; cargar(); } },
    el("option", { value: "riesgo" }, "Riesgo"), el("option", { value: "importe" }, "Importe"));
  orden.value = filtros.orden;

  lienzo.replaceChildren(
    subnav("Cartera", SECCIONES.cartera, "bandeja"),
    titulo("Cartera de la semana", `Corte ${estado.fecha_corte}. Acompañar primero.`),
    faltan.length ? aviso(`Falta ${faltan.join(" y ")}. Descárgalos de una versión reciente del notebook y vuelve a importar.`, "atencion", "alerta") : "",
    pestanas,
    el("div", { class: "herramientas" }, el("label", { class: "buscador" }, icono("buscar"), buscador), orden),
    chips, conteo, lista, exportacion(),
  );
  await cargar();
}
