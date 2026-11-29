import { api, chipNivel, codigo, dato, el, seleccion, vacio } from "./ui.js";

const NOMBRES = { atrasados: "Ya atrasados", sorpresas: "Sorpresas" };
// Se conserva al ir a una ficha y volver.
const filtros = { pestana: "atrasados", nivel: "", orden: "riesgo" };
let pedido = 0;

function tarjeta(caso) {
  return el("li", {}, el("a", { class: "tarjeta", href: `#/ficha/${caso.ref}` },
    el("div", { class: "cabeza" }, el("span", { class: "codigo" }, codigo(caso.id)), chipNivel(caso.nivel)),
    el("p", { class: "motivo" }, caso.motivo),
    dato("Próxima cuota", caso.proxima_cuota),
    dato("Meta", caso.meta),
    dato("Acción", caso.accion),
  ));
}

export async function mostrar(lienzo, { estado }) {
  const faltaBandeja = estado.faltantes.includes("bandeja_cobranzas.csv");
  const faltaSorpresas = estado.faltantes.includes("sorpresas.csv");
  const pestanas = el("div", { class: "pestanas", role: "group", "aria-label": "Tipo de caso" });
  const lista = el("ul", { class: "lista" });
  const conteo = el("p", { class: "nota", role: "status" });

  async function cargar() {
    const turno = ++pedido;
    const consulta = new URLSearchParams(Object.entries(filtros).filter(([, v]) => v));
    const datos = await api(`/api/bandeja?${consulta}`);
    if (turno !== pedido) return;
    pestanas.replaceChildren(...Object.entries(NOMBRES).map(([clave, nombre]) => el("button", {
      type: "button", "aria-pressed": String(filtros.pestana === clave),
      onclick: () => { filtros.pestana = clave; cargar(); },
    }, `${nombre} (${datos.conteos[clave]})`)));
    conteo.textContent = `${datos.total} caso(s)${filtros.orden === "perdida" ? " · primero los de mayor pérdida esperada" : ""}`;
    lista.replaceChildren(...datos.casos.map(tarjeta));
    if (!datos.total) {
      lista.replaceChildren(el("li", {}, vacio("No hay casos aquí",
        filtros.nivel ? "Prueba quitando algún filtro." : "Esta semana no hay casos en esta pestaña.")));
    }
  }

  const elegir = (campo) => (valor) => { filtros[campo] = valor; cargar(); };
  lienzo.replaceChildren(
    el("h1", {}, "Casos de la semana"),
    el("p", { class: "nota" }, `Corte: ${estado.fecha_corte}. Acompañar primero; toda decisión la toma una persona.`),
    faltaBandeja || faltaSorpresas ? el("div", { class: "panel" }, el("p", {},
      `Falta ${[faltaBandeja && "bandeja_cobranzas.csv", faltaSorpresas && "sorpresas.csv"].filter(Boolean).join(" y ")}. `
      + "Descárgalos de una versión reciente del notebook y vuelve a importar.")) : "",
    pestanas,
    el("div", { class: "filtros" },
      seleccion("Nivel", [["", "Todos"], ...["Muy alto", "Alto", "Medio", "Bajo"].map((n) => [n, n])], filtros.nivel, elegir("nivel")),
      seleccion("Ordenar por", [["riesgo", "Riesgo"], ["perdida", "Pérdida esperada"]], filtros.orden, elegir("orden")),
    ),
    conteo, lista,
  );
  await cargar();
}
