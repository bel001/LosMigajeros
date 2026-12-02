// Propuestas: estado, evidencia, historia y las decisiones que el servidor permite a esta persona.
import { icono } from "./iconos.js";
import { api, aviso, avisar, boton, campo, el, etiqueta, selector, sesion } from "./ui.js";

const PASOS = ["Propuesta", "Revisión", "Aprobada", "Ejecutada", "Cerrada"];
const POSICION = { borrador: 0, propuesta: 0, devuelta: 0, pendiente_revision: 1, aprobada: 2, ejecutada: 3, en_seguimiento: 3, cerrada: 4 };
const TONOS = { borrador: "", propuesta: "marca-tono", pendiente_revision: "alerta", devuelta: "alerta", aprobada: "exito",
  rechazada: "peligro", ejecutada: "exito", en_seguimiento: "marca-tono", cerrada: "" };
export const NOMBRES_HERRAMIENTA = {
  riesgo_cartera: "Riesgo de cartera", riesgo_contrato: "Riesgo del contrato", evidencia_financiera: "Pagos observados",
  evidencia_gps: "GPS y calidad de señal", calidad_de_datos: "Calidad de la información", proximos_vencimientos: "Próximos vencimientos",
  promesas_de_pago: "Promesas de pago", historial_de_gestiones: "Gestiones anteriores", deterioro_contractual: "Deterioro del contrato",
  politicas_cobranza: "Políticas de cobranza", capacidad_ejecutivos: "Capacidad del equipo", plan_operativo: "Plan de la semana",
  organizar_jornada: "Jornada de hoy", prioridad_de_hoy: "Prioridad de hoy", promesas_vencidas: "Promesas vencidas",
  casos_con_deterioro: "Casos con deterioro", pendientes_de_supervision: "Pendientes de supervisión",
  resultados_equipo: "Resultados observados", resultados_piloto: "Piloto", acciones_permitidas: "Acciones permitidas",
  sugerir_intervencion: "Intervención sugerida", proponer_accion: "Crear propuesta", solicitar_aprobacion: "Enviar a revisión",
  programar_seguimiento: "Agendar seguimiento", explicar_recomendacion: "Explicar recomendación",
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
    el("p", { class: "nota" }, ejecucion.modo === "llm" ? `Elegidas por el modelo ${ejecucion.modelo}.` : "Modo sin LLM: consultas y reglas explícitas."),
    el("ol", {}, ejecucion.pasos.map((p) => el("li", { class: p.ok ? null : "fallo" }, el("details", {},
      el("summary", {}, `${NOMBRES_HERRAMIENTA[p.herramienta] || p.herramienta}${p.ok ? "" : " · rechazada"}`),
      valor(p.resultado))))));
}

export const modoCopiloto = (r) => (r.modo === "llm"
  ? etiqueta(`Modelo de lenguaje: ${r.modelo}`, "marca-tono", "copiloto") : etiqueta("Reglas, sin modelo de lenguaje", "", "escudo"));

function recorrido(p) {
  if (p.estado === "rechazada") return etiqueta("Rechazada", "peligro", "cerrar");
  const actual = POSICION[p.estado];
  return el("ol", { class: "recorrido", "aria-label": `Estado: ${p.estado_texto}` }, PASOS.map((nombre, i) => el("li", {
    class: i < actual ? "hecho" : i === actual ? "actual" : null,
  }, el("i", { "aria-hidden": "true" }), el("span", {}, nombre))));
}

function edicion(p, permitidas, alCambiar) {
  if (!p.puede.editar || !permitidas?.length) return null;
  const accion = selector("Acción", permitidas.map((a) => [a.accion, `${a.nombre}${a.requiere_supervisor ? " (supervisión)" : ""}`]), p.accion);
  const razon = el("textarea", { maxlength: "600" });
  razon.value = p.razon;
  return el("details", {}, el("summary", {}, "Corregir la propuesta"),
    ["aprobada", "pendiente_revision"].includes(p.estado)
      ? aviso("Cambiarla anula la aprobación: habrá que enviarla y aprobarla de nuevo.", "atencion", "alerta") : null,
    campo("Acción permitida", accion), campo("Razón", razon),
    boton("Guardar cambios", async () => {
      await api(`/api/propuestas/${p.id}`, { metodo: "PUT", cuerpo: { accion: accion.value, razon: razon.value } });
      avisar("Propuesta actualizada.");
      alCambiar();
    }, { clase: "ancho" }));
}

function cierre(p, alCambiar) {
  if (!p.puede.cerrar) return null;
  const resultado = selector("Resultado", [["cumplida", "Se logró"], ["sin_cambio", "Sin cambio"], ["incumplida", "No se logró"], ["escalada", "Escalar"]]);
  const nota = el("input", { type: "text", maxlength: "280", placeholder: "Qué pasó (obligatorio si no se logró)" });
  return el("details", {}, el("summary", {}, "Cerrar con su resultado"),
    campo("Resultado", resultado), campo("Observación", nota),
    boton("Cerrar propuesta", async () => {
      await api(`/api/propuestas/${p.id}/cerrar`, { metodo: "POST", cuerpo: { resultado: resultado.value, comentario: nota.value || null } });
      avisar("Propuesta cerrada.");
      alCambiar();
    }, { clase: "ancho" }));
}

/** `alCambiar` recarga; `alRegistrar` abre el formulario de la gestión de una propuesta aprobada. */
export function tarjetaPropuesta(p, { alCambiar, alRegistrar = null, extra = null, permitidas = null } = {}) {
  const comentario = el("input", { type: "text", maxlength: "280", placeholder: "Observación (obligatoria para rechazar o devolver)" });
  const hacer = (accion, cuerpo, mensaje) => async () => {
    await api(`/api/propuestas/${p.id}/${accion}`, { metodo: "POST", cuerpo });
    avisar(mensaje);
    alCambiar();
  };
  const decidir = (accion, mensaje) => () => hacer(accion, { comentario: comentario.value || null }, mensaje)();
  const decisiones = [];
  if (!p.vigente) decisiones.push(aviso("Es de un corte anterior: ya no se puede aprobar ni registrar.", "info", "reloj"));
  if (p.puede.enviar) {
    decisiones.push(el("div", { class: "botones" }, boton(p.estado === "devuelta" ? "Enviar de nuevo" : "Enviar a revisión",
      hacer("enviar", {}, "Enviada a revisión."), { clase: "principal", nombreIcono: "subir" })));
  }
  if (p.puede.decidir) {
    decisiones.push(campo("Observación", comentario), el("div", { class: "botones" },
      boton("Aprobar", decidir("aprobar", "Propuesta aprobada."), { clase: "principal", nombreIcono: "listo" }),
      boton("Devolver", decidir("devolver", "Devuelta para corrección."), { nombreIcono: "atras" }),
      boton("Rechazar", decidir("rechazar", "Propuesta rechazada."), { nombreIcono: "cerrar" })));
  } else if (p.impedimento && p.estado === "pendiente_revision") {
    decisiones.push(aviso(p.impedimento, "info", "escudo"));
  }
  if (p.puede.ejecutar) {
    decisiones.push(el("div", { class: "botones" }, alRegistrar
      ? boton("Registrar lo realizado", async () => alRegistrar(p), { clase: "principal", nombreIcono: "mas" })
      : el("a", { class: "boton principal", href: `#/ficha/${p.ref}` }, "Abrir el caso y registrar", icono("adelante"))));
  }
  const ultima = p.historia.filter((h) => h.comentario).at(-1);

  return el("article", { class: "propuesta" },
    el("div", { class: "cabeza" }, el("h3", {}, p.nombre),
      el("div", { class: "etiquetas" }, etiqueta(p.estado_texto, TONOS[p.estado]),
        p.requiere_supervisor ? etiqueta("Requiere supervisión", "peligro", "escudo") : null)),
    extra,
    recorrido(p),
    el("p", {}, p.razon),
    p.estado === "devuelta" && ultima ? aviso(`Observación: ${ultima.comentario}`, "atencion", "alerta") : null,
    p.resultado ? el("p", {}, el("b", {}, "Resultado: "), p.resultado) : null,
    el("details", {}, el("summary", {}, "Evidencia, política y responsables"),
      el("p", { class: "nota" }, el("b", {}, "Política: "), p.politica),
      el("p", { class: "nota" }, `Solicita: ${p.solicitante}${p.aprobador ? ` · Aprueba: ${p.aprobador}` : ""}`),
      el("p", { class: "nota" }, `Origen: ${p.origen} · modelo ${p.version_modelo || "sin versión"} · regla ${p.regla || "—"}`),
      el("p", { class: "nota" }, `Consultado: ${p.evidencia.map((h) => NOMBRES_HERRAMIENTA[h] || h).join(", ")}`),
      el("ol", { class: "linea-tiempo" }, p.historia.map((h) => el("li", {},
        el("p", {}, el("b", {}, h.estado), ` · ${h.responsable}`), el("p", { class: "nota" }, h.fecha),
        h.comentario ? el("p", {}, h.comentario) : null)))),
    decisiones,
    edicion(p, permitidas, alCambiar),
    cierre(p, alCambiar));
}

/** Preguntar al Copilot: sobre un contrato (`ref`) o sobre la cartera. */
export function consultaCopiloto({ ref = null, ejemplos, alCambiar = null }) {
  const salida = el("div", { class: "respuestas", "aria-live": "polite" });
  const entrada = el("input", { type: "text", maxlength: "400", placeholder: ref === null ? "Pregunta sobre tu cartera" : "Pregunta sobre este contrato" });
  const preguntar = async (pregunta) => {
    if (!pregunta.trim()) return;
    entrada.value = "";
    const turno = el("div", { class: "turno" }, el("p", { class: "pregunta" }, pregunta), el("p", { class: "nota" }, "Consultando…"));
    salida.prepend(turno);
    try {
      const r = await api("/api/agente/consulta", { metodo: "POST", cuerpo: { pregunta, ref } });
      const codigos = new Map(r.contratos.map((c) => [`C-${c.ref}`, c]));
      // Los códigos internos C-n se muestran como enlaces al contrato (solo a quien puede verlo).
      const partes = r.respuesta.split(/(C-\d+)/).map((t) => {
        const c = codigos.get(t);
        return c ? el("a", { href: `#/ficha/${c.ref}` }, c.id) : t;
      });
      turno.replaceChildren(...[el("p", { class: "pregunta" }, pregunta), modoCopiloto(r),
        r.nota ? el("p", { class: "nota" }, r.nota) : null, el("div", { class: "respuesta" }, partes), traza(r)].filter(Boolean));
      if (r.propuesta && alCambiar) alCambiar();
    } catch (e) {
      turno.replaceChildren(el("p", { class: "pregunta" }, pregunta), aviso(e.message, "atencion", "alerta"));
    }
  };
  const sugeridas = ref === null ? ejemplos
    : ["¿Por qué este contrato está en riesgo?", "¿Qué información falta para decidir?", "¿Cuál sería la siguiente intervención?"];
  return el("div", { class: "consulta" },
    el("form", { onsubmit: (e) => { e.preventDefault(); preguntar(entrada.value); } },
      el("label", { class: "buscador" }, icono("copiloto"), entrada),
      el("button", { type: "submit", class: "principal", "aria-label": "Preguntar" }, icono("adelante"))),
    el("div", { class: "fichas", role: "group", "aria-label": "Preguntas frecuentes" },
      sugeridas.map((s) => el("button", { type: "button", onclick: () => preguntar(s) }, s))),
    salida);
}

/** Bloque del Copilot dentro de la ficha. */
export async function panelCopiloto(ref, { alCambiar, alRegistrar }) {
  const datos = await api(`/api/clientes/${ref}/copiloto`);
  const caja = el("section", { class: "panel copiloto", id: "copiloto" }, el("h2", {}, icono("copiloto"), "PULSE Copilot"));
  if (datos.control) {
    caja.append(aviso("Grupo de control del piloto: este contrato sigue el proceso actual, sin propuestas.", "info", "piloto"));
    return caja;
  }
  const abiertos = ["borrador", "propuesta", "devuelta", "pendiente_revision", "aprobada", "ejecutada", "en_seguimiento"];
  const abierta = datos.propuestas.find((p) => p.vigente && abiertos.includes(p.estado));
  const reciente = abierta || datos.propuestas[0];
  if (reciente) caja.append(tarjetaPropuesta(reciente, { alCambiar, alRegistrar, permitidas: datos.permitidas }));
  if (datos.ejecucion?.nota) caja.append(el("p", { class: "nota" }, datos.ejecucion.nota));
  if (!abierta && sesion.puede("propuesta.crear")) {
    caja.append(el("p", { class: "nota" }, "Consulta la evidencia y propone una acción permitida. Nada se envía ni se ejecuta solo."),
      boton(reciente ? "Volver a analizar" : "Analizar este contrato", async () => {
        await api(`/api/clientes/${ref}/analizar`, { metodo: "POST" });
        alCambiar();
      }, { clase: "principal grande ancho", nombreIcono: "chispa" }));
    if (datos.permitidas.length) {
      const accion = selector("Acción", datos.permitidas.map((a) => [a.accion, `${a.nombre}${a.requiere_supervisor ? " (supervisión)" : ""}`]));
      const razon = el("textarea", { maxlength: "600", placeholder: "Por qué propones esta acción. Sin datos personales." });
      caja.append(el("details", {}, el("summary", {}, "Proponer yo"), campo("Acción permitida", accion), campo("Razón", razon),
        boton("Guardar borrador", async () => {
          await api(`/api/clientes/${ref}/propuestas`, { metodo: "POST", cuerpo: { accion: accion.value, razon: razon.value } });
          alCambiar();
        }, { clase: "ancho" })));
    }
  }
  const t = traza(datos.ejecucion);
  if (t) caja.append(t);
  if (sesion.puede("agente.consultar")) {
    caja.append(el("details", {}, el("summary", {}, "Preguntar sobre este contrato"), consultaCopiloto({ ref, alCambiar })));
  }
  return caja;
}
