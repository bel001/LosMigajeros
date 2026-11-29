// PULSE Copilot: estado del modo, bandeja de aprobaciones y acceso al siguiente caso.
import * as cola from "./cola.js";
import { icono } from "./iconos.js";
import { tarjetaPropuesta } from "./propuesta.js";
import { api, aviso, avisar, codigo, el, titulo, usuario, vacio } from "./ui.js";

const GRUPOS = [["pendiente_aprobacion", "Por aprobar"], ["aprobada", "Aprobadas, por realizar"], ["propuesta", "Sin enviar"]];

export async function mostrar(lienzo, contexto) {
  const [estado, datos, hoy] = await Promise.all([api("/api/agente/estado"), api("/api/propuestas"), api("/api/hoy")]);
  const recargar = () => mostrar(lienzo, contexto);
  const conPropuesta = new Set(datos.propuestas.filter((p) => p.vigente).map((p) => p.ref));
  const siguiente = hoy.cola.find((ref) => !conPropuesta.has(ref));
  const vigentes = datos.propuestas.filter((p) => p.vigente);
  const cabeza = (p) => el("p", {}, el("a", { class: "enlace", href: `#/ficha/${p.ref}`,
    onclick: () => cola.fijar(vigentes.map((x) => x.ref), "copiloto") }, `Contrato ${codigo(p.contrato)}`, icono("adelante")));

  const modo = estado.modo === "llm"
    ? aviso(`Modo con modelo de lenguaje (${estado.proveedor}: ${estado.modelo}), solo con datos ficticios.`, "marca-tono", "copiloto")
    : aviso(`Modo sin LLM: reglas explícitas. ${estado.nota || ""}`, "info", "escudo");

  const analizar = siguiente === undefined ? null : el("button", { type: "button", class: "principal grande ancho", onclick: async () => {
    analizar.disabled = true;
    try {
      await api(`/api/clientes/${siguiente}/analizar`, { metodo: "POST" });
      cola.fijar(hoy.cola, "copiloto");
      location.hash = `#/ficha/${siguiente}`;
    } catch (e) { avisar(e.message); analizar.disabled = false; }
  } }, icono("chispa"), "Analizar el siguiente caso");

  const grupos = GRUPOS.map(([clave, nombre]) => {
    const lista = vigentes.filter((p) => p.estado === clave);
    return lista.length ? el("section", {}, el("h2", { class: "grupo" }, `${nombre} · ${lista.length}`),
      lista.map((p) => el("div", { class: "panel" }, tarjetaPropuesta(p, { alCambiar: recargar, extra: cabeza(p) })))) : null;
  });
  const cerradas = datos.propuestas.filter((p) => !p.vigente || ["rechazada", "ejecutada"].includes(p.estado));

  lienzo.replaceChildren(...[
    titulo("PULSE Copilot", "Consulta la evidencia y propone. Una persona aprueba y actúa."),
    modo,
    aviso(usuario.esSupervisor() ? "Estás como Supervisión: puedes aprobar las acciones especiales y confirmar pagos."
      : "Las acciones especiales las aprueba Supervisión (cambia de usuario arriba, solo en la demo).", "info", "visita"),
    analizar,
    ...grupos,
    vigentes.some((p) => GRUPOS.some(([c]) => c === p.estado)) ? null
      : vacio("No hay propuestas abiertas", "Analiza un caso para crear la primera."),
    cerradas.length ? el("details", { class: "panel" }, el("summary", {}, `Historial (${cerradas.length})`),
      cerradas.map((p) => tarjetaPropuesta(p, { alCambiar: recargar, extra: cabeza(p) }))) : null,
    el("details", { class: "panel" }, el("summary", {}, `Qué puede consultar (${estado.herramientas.length} herramientas)`),
      el("ul", {}, estado.herramientas.map((h) => el("li", {}, h.descripcion))),
      el("p", { class: "nota" }, "Solo consulta y propone: no envía mensajes, no cambia probabilidades ni modifica contratos.")),
  ].filter(Boolean));
}
