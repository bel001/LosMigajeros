// PULSE Protect: casos con deterioro sostenido, su etapa y su evolución. No es una probabilidad.
import * as cola from "./cola.js";
import { icono } from "./iconos.js";
import { api, aviso, avisar, boton, campo, chipNivel, claseNivel, codigo, el, etiqueta, segmentos, selector, sesion, titulo, vacio } from "./ui.js";

const TONO = { Inmediata: "peligro", Alta: "alerta", Seguimiento: "marca-tono" };
const ORDEN = ["detectado", "evaluacion", "plan", "revision", "seguimiento", "estabilizado"];
const filtro = { urgencia: "", etapa: "" };

function etapas(c, nombres) {
  if (c.etapa === "escalado") return etiqueta("Escalado", "peligro", "alerta");
  const actual = ORDEN.indexOf(c.etapa);
  return el("ol", { class: "recorrido seis", "aria-label": `Etapa: ${c.etapa_nombre}` }, ORDEN.map((k, i) => el("li",
    { class: i < actual ? "hecho" : i === actual ? "actual" : null }, el("i", { "aria-hidden": "true" }), el("span", {}, nombres[k]))));
}

function gestionar(c, recargar) {
  const caja = el("div", {}, el("p", { class: "nota" }, "Cargando…"));
  const detalles = el("details", {}, el("summary", {}, "Evolución y cambio de etapa"), caja);
  detalles.addEventListener("toggle", async () => {
    if (!detalles.open) return;
    try {
      const d = await api(`/api/continuidad/${c.ref}`);
      const opciones = [["evaluacion", "En evaluación"], ...(sesion.rol() === "supervisor" ? [["estabilizado", "Estabilizado"], ["escalado", "Escalado"]] : [])];
      const etapa = selector("Etapa", opciones);
      const nota = el("input", { type: "text", maxlength: "280", placeholder: "Qué se observó o acordó" });
      const revision = el("input", { type: "date", min: sesion.datos.reloj.fecha });
      caja.replaceChildren(...[
        d.evolucion.length ? el("ol", { class: "linea-tiempo" }, d.evolucion.map((h) => el("li", {},
          el("p", {}, el("b", {}, h.etapa), ` · ${h.responsable}`), el("p", { class: "nota" }, `${h.fecha} · ${h.nota || ""}`))))
          : el("p", { class: "nota" }, "Sin cambios registrados todavía."),
        campo("Etapa", etapa), campo("Observación", nota), campo("Fecha de revisión (opcional)", revision),
        boton("Guardar", async () => {
          await api(`/api/continuidad/${c.ref}`, { metodo: "POST", cuerpo: { etapa: etapa.value, nota: nota.value, revision: revision.value || null } });
          avisar("Caso actualizado.");
          recargar();
        }, { clase: "ancho" }),
      ]);
    } catch (e) { caja.replaceChildren(aviso(e.message, "atencion", "alerta")); }
  });
  return detalles;
}

export async function mostrar(lienzo, contexto) {
  const d = await api("/api/continuidad");
  const recargar = () => mostrar(lienzo, contexto);
  const visibles = d.casos.filter((c) => (!filtro.urgencia || c.urgencia === filtro.urgencia) && (!filtro.etapa || c.etapa === filtro.etapa));
  const refs = visibles.map((c) => c.ref);
  const hecho = (nombre, valor) => el("div", {}, el("dt", {}, nombre), el("dd", {}, valor ?? "sin dato"));

  const tarjeta = (c) => el("li", { class: `panel borde-${claseNivel(c.nivel)} caso-continuidad` },
    el("div", { class: "cabeza" }, el("a", { class: "codigo", href: `#/ficha/${c.ref}`, onclick: () => cola.fijar(refs, "continuidad") }, codigo(c.id)), chipNivel(c.nivel)),
    el("div", { class: "etiquetas" }, etiqueta(`Urgencia ${c.urgencia.toLowerCase()}`, TONO[c.urgencia], "alerta"),
      c.propuesta ? etiqueta(c.propuesta.nombre, "marca-tono", "copiloto") : null,
      c.gestionado ? etiqueta("Atendido esta semana", "exito", "listo") : null),
    etapas(c, d.etapas),
    el("p", { class: "nota" }, `Urgente porque ${c.porque}.`),
    el("ul", { class: "senales" }, c.senales.map((s) => el("li", {}, s))),
    el("dl", { class: "mini" },
      hecho("Cuotas pendientes", c.cuotas_pendientes), hecho("Atrasos consecutivos", c.atrasos_consecutivos),
      hecho("Próximo vencimiento", c.proximo_vencimiento), hecho("Promesas pendientes", c.promesas_pendientes),
      hecho("Gestiones", c.ultima_gestion ? `${c.gestiones} · última ${c.ultima_gestion}` : String(c.gestiones)),
      hecho("Responsable", c.responsable), hecho("Revisión", c.revision || "sin fecha"),
      hecho("Información", `${c.calidad.historial} · GPS: ${c.calidad.gps}`)),
    el("p", {}, el("b", {}, "Intervención recomendada: "), `${c.accion} (requiere supervisión).`),
    el("a", { class: "boton ancho", href: `#/ficha/${c.ref}`, onclick: () => cola.fijar(refs, "continuidad") }, "Abrir el caso", icono("adelante")),
    gestionar(c, recargar));

  lienzo.replaceChildren(
    titulo("Continuidad", "Deterioro sostenido: acompañar antes de que el contrato se pierda."),
    aviso(d.nota, "atencion", "alerta"),
    segmentos("Urgencia", [["", "Todas", d.total], ...Object.entries(d.por_urgencia).map(([u, n]) => [u, u, n])], filtro.urgencia,
      (v) => { filtro.urgencia = v; recargar(); }, "fichas"),
    segmentos("Etapa", [["", "Todas las etapas"], ...Object.entries(d.etapas).map(([k, t]) => [k, t, d.por_etapa[k]])], filtro.etapa,
      (v) => { filtro.etapa = v; recargar(); }, "fichas"),
    visibles.length ? el("ul", { class: "rejilla sin-marcas" }, visibles.slice(0, 60).map(tarjeta))
      : vacio("Sin casos aquí", "No hay contratos con deterioro sostenido en este filtro."),
    visibles.length > 60 ? el("p", { class: "nota" }, `Se muestran los 60 más urgentes de ${visibles.length}.`) : "",
  );
}
