// Propuestas: tarjeta con evidencia, historia y las decisiones que permite el rol actual.
import { icono } from "./iconos.js";
import { api, aviso, avisar, el, etiqueta, usuario } from "./ui.js";

const PASOS = ["Propuesta", "Pendiente de aprobación", "Aprobada", "Ejecutada"];
const TONOS = { propuesta: "marca-tono", pendiente_aprobacion: "alerta", aprobada: "exito", rechazada: "peligro", ejecutada: "exito" };
export const NOMBRES_HERRAMIENTA = {
  riesgo_cartera: "Riesgo de cartera", riesgo_contrato: "Riesgo del contrato", evidencia_financiera: "Pagos observados",
  evidencia_gps: "GPS y calidad de señal", proximos_vencimientos: "Próximos vencimientos", promesas_de_pago: "Promesas de pago",
  deterioro_contractual: "Deterioro del contrato", politicas_cobranza: "Políticas de cobranza",
  capacidad_ejecutivos: "Capacidad del equipo", plan_operativo: "Plan de la semana", acciones_permitidas: "Acciones permitidas",
  proponer_accion: "Crear propuesta", explicar_recomendacion: "Explicar recomendación",
};

const nombreCampo = (clave) => clave.replaceAll("_", " ");

/** Muestra un resultado de herramienta tal como llegó, sin reinterpretarlo. */
function valor(v) {
  if (v === null || v === undefined) return "sin dato";
  if (typeof v === "boolean") return v ? "sí" : "no";
  if (Array.isArray(v)) return v.length ? el("ul", {}, v.map((x) => el("li", {}, valor(x)))) : "ninguno";
  if (typeof v === "object") {
    return el("dl", { class: "resultado" }, Object.entries(v).map(([k, x]) => [el("dt", {}, nombreCampo(k)), el("dd", {}, valor(x))]));
  }
  return String(v);
}

export function traza(ejecucion) {
  if (!ejecucion?.pasos?.length) return null;
  return el("details", { class: "traza" },
    el("summary", {}, `Herramientas ejecutadas (${ejecucion.pasos.length})`),
    el("p", { class: "nota" }, ejecucion.modo === "llm" ? `Elegidas por el modelo ${ejecucion.modelo}.` : "Modo sin LLM: secuencia fija de consultas y reglas explícitas."),
    el("ol", {}, ejecucion.pasos.map((p) => el("li", { class: p.ok ? null : "fallo" }, el("details", {},
      el("summary", {}, `${NOMBRES_HERRAMIENTA[p.herramienta] || p.herramienta}${p.ok ? "" : " · rechazada"}`),
      valor(p.resultado))))));
}

function recorrido(p) {
  if (p.estado === "rechazada") return etiqueta("Rechazada", "peligro", "cerrar");
  const actual = PASOS.indexOf(p.estado_texto);
  return el("ol", { class: "recorrido", "aria-label": `Estado: ${p.estado_texto}` }, PASOS.map((nombre, i) => el("li", {
    class: i < actual ? "hecho" : i === actual ? "actual" : null,
  }, el("i", { "aria-hidden": "true" }), el("span", {}, nombre === "Pendiente de aprobación" ? "Pendiente" : nombre))));
}

/** `alCambiar` recarga; `alRegistrar` abre el formulario de la gestión de una propuesta aprobada. */
export function tarjetaPropuesta(p, { alCambiar, alRegistrar = null, extra = null } = {}) {
  const comentario = el("input", { type: "text", maxlength: "280", placeholder: "Comentario (obligatorio para rechazar)", "aria-label": "Comentario de la decisión" });
  const hacer = (accion, cuerpo, mensaje) => async () => {
    try {
      await api(`/api/propuestas/${p.id}/${accion}`, { metodo: "POST", cuerpo });
      avisar(mensaje);
      alCambiar();
    } catch (e) { avisar(e.message); }
  };
  const boton = (texto, accion, clase = "", nombreIcono = "listo") => el("button", { type: "button", class: clase, onclick: accion }, icono(nombreIcono), texto);

  let decisiones = null;
  if (!p.vigente) {
    decisiones = aviso("Es de un corte anterior: ya no se puede aprobar ni registrar. Vuelve a analizar el contrato.", "info", "reloj");
  } else if (p.estado === "propuesta") {
    decisiones = el("div", { class: "botones" }, boton("Enviar a aprobación", hacer("enviar", {}, "Enviada a aprobación."), "principal", "subir"));
  } else if (p.estado === "pendiente_aprobacion" && p.requiere_supervisor && !usuario.esSupervisor()) {
    decisiones = [aviso("Acción especial: la aprueba supervisión.", "atencion", "escudo"),
      el("button", { type: "button", class: "ancho", onclick: () => {
        const selector = document.getElementById("usuario");
        selector.value = "supervisor";
        selector.dispatchEvent(new Event("change"));
      } }, "Cambiar a Supervisión (demo)")];
  } else if (p.estado === "pendiente_aprobacion") {
    decisiones = [el("label", { class: "campo" }, "Comentario", comentario), el("div", { class: "botones" },
      boton("Aprobar", () => hacer("aprobar", { comentario: comentario.value || null }, "Propuesta aprobada.")(), "principal"),
      boton("Rechazar", () => hacer("rechazar", { comentario: comentario.value || null }, "Propuesta rechazada.")(), "", "cerrar"))];
  } else if (p.estado === "aprobada") {
    decisiones = el("div", { class: "botones" }, alRegistrar
      ? boton("Registrar lo realizado", () => alRegistrar(p), "principal", "mas")
      : el("a", { class: "boton principal", href: `#/ficha/${p.ref}` }, "Abrir el caso y registrar", icono("adelante")));
  }

  return el("article", { class: "propuesta" },
    el("div", { class: "cabeza" }, el("b", {}, p.nombre),
      el("div", { class: "etiquetas" }, etiqueta(p.estado_texto, TONOS[p.estado]),
        p.requiere_supervisor ? etiqueta("Requiere supervisión", "peligro", "escudo") : null)),
    extra,
    recorrido(p),
    el("p", {}, p.razon),
    el("p", { class: "nota" }, el("b", {}, "Política: "), p.politica),
    el("p", { class: "nota" }, `Origen: ${p.origen}`),
    el("details", {}, el("summary", {}, "Quién hizo qué"), el("ol", { class: "linea-tiempo" }, p.historia.map((h) => el("li", {},
      el("p", {}, el("b", {}, h.estado), ` · ${h.responsable}`), el("p", { class: "nota" }, h.fecha),
      h.comentario ? el("p", {}, h.comentario) : null)))),
    decisiones);
}

/** Bloque del Copilot dentro de la ficha. */
export async function panelCopiloto(ref, { alCambiar, alRegistrar }) {
  const datos = await api(`/api/clientes/${ref}/copiloto`);
  const caja = el("section", { class: "panel copiloto", id: "copiloto" },
    el("h2", {}, icono("copiloto"), "PULSE Copilot"));
  if (datos.control) {
    caja.append(aviso("Grupo de control del piloto: este contrato sigue el proceso actual, sin propuestas.", "info", "piloto"));
    return caja;
  }
  const abierta = datos.propuestas.find((p) => p.vigente && ["propuesta", "pendiente_aprobacion", "aprobada"].includes(p.estado));
  const reciente = abierta || datos.propuestas[0];
  const nota = datos.ejecucion?.nota;
  if (reciente) caja.append(tarjetaPropuesta(reciente, { alCambiar, alRegistrar }));
  if (nota) caja.append(aviso(nota, "info", "alerta"));
  if (!abierta) {
    const analizar = el("button", { type: "button", class: "principal grande ancho", onclick: async () => {
      analizar.disabled = true;
      analizar.textContent = "Consultando la evidencia…";
      try {
        await api(`/api/clientes/${ref}/analizar`, { metodo: "POST" });
        alCambiar();
      } catch (e) { avisar(e.message); alCambiar(); }
    } }, icono("chispa"), reciente ? "Volver a analizar" : "Analizar este contrato");
    caja.append(el("p", { class: "nota" }, "Consulta la evidencia y propone una acción permitida. Nada se envía ni se ejecuta solo."), analizar);
    if (datos.permitidas.length) {
      const accion = el("select", { "aria-label": "Acción" }, datos.permitidas.map((a) => el("option", { value: a.accion },
        `${a.nombre}${a.requiere_supervisor ? " (supervisión)" : ""}`)));
      const razon = el("textarea", { maxlength: "600", placeholder: "Por qué propones esta acción. Sin datos personales." });
      caja.append(el("details", {}, el("summary", {}, "Proponer yo"),
        el("label", { class: "campo" }, "Acción permitida", accion), el("label", { class: "campo" }, "Razón", razon),
        el("button", { type: "button", class: "ancho", onclick: async () => {
          try {
            await api(`/api/clientes/${ref}/propuestas`, { metodo: "POST", cuerpo: { accion: accion.value, razon: razon.value } });
            alCambiar();
          } catch (e) { avisar(e.message); }
        } }, "Crear propuesta")));
    }
  }
  const t = traza(datos.ejecucion);
  if (t) caja.append(t);
  return caja;
}
