// Ficha del cliente: lo esencial arriba, el detalle en pestañas y la acción siempre a mano.
import * as cola from "./cola.js";
import { barras, enTabla, leyenda } from "./graficos.js";
import { formulario, lineaDeTiempo } from "./gestion.js";
import { icono } from "./iconos.js";
import { panelCopiloto } from "./propuesta.js";
import { ESTADOS, MAYOR_RIESGO, anillo, api, aviso, avisar, boton, campo, chipNivel, claseNivel, codigo, dato, el, etiqueta, sesion, soles, tarjeta } from "./ui.js";

const PESTANAS = [["resumen", "Resumen"], ["guion", "Guion"], ["historial", "Evidencia"], ["gestiones", "Gestiones"]];
const VOLVER = { jornada: "Mi jornada", bandeja: "Cartera", plan: "Plan", aprobaciones: "Aprobaciones", continuidad: "Continuidad",
  operaciones: "Operaciones", seguimientos: "Compromisos", copiloto: "Copilot" };
let activa = { ref: null, pestana: "resumen" };

function navegacion(ficha, embebida) {
  const p = cola.posicion(ficha.ref);
  const desde = cola.origen();
  const ruta = (ref) => (embebida ? `#/jornada/${ref}` : `#/ficha/${ref}`);
  const paso = (ref, texto, nombre) => el(ref === null ? "button" : "a", {
    class: "boton redondo", href: ref === null ? null : ruta(ref), disabled: ref === null, type: ref === null ? "button" : null,
    "aria-label": texto,
  }, icono(nombre));
  return el("div", { class: `navegacion${embebida ? " embebida" : ""}` },
    el("a", { class: "enlace volver", href: `#/${embebida ? "jornada" : desde}` }, icono("atras"), VOLVER[embebida ? "jornada" : desde] || "Volver"),
    p ? el("div", { class: "paso" }, paso(p.anterior, "Caso anterior", "atras"),
      el("span", {}, `${p.numero} de ${p.total}`), paso(p.siguiente, "Caso siguiente", "adelante")) : null);
}

function portada(ficha) {
  const r = ficha.riesgo, proxima = ficha.riesgo_proxima, i = ficha.importe;
  const celda = (nombre, valor) => el("div", {}, el("dt", {}, nombre), el("dd", {}, valor));
  return el("section", { class: `heroe borde-${claseNivel(r.nivel)}` },
    el("div", { class: "heroe-cabeza" },
      r.texto.startsWith("más de ")
        ? anillo(r.barra, r.texto.replace("más de ", ""), "contrato: más de", `encima tono-${claseNivel(r.nivel)}`)
        : anillo(r.barra, r.texto, "contrato", `tono-${claseNivel(r.nivel)}`),
      el("div", {},
        el("h1", {}, codigo(ficha.id)),
        el("div", { class: "etiquetas" }, chipNivel(r.nivel),
          etiqueta(ficha.oficial ? "Alerta oficial" : "Preventivo", "", ficha.oficial ? "alerta" : "chispa"),
          ficha.caida_sostenida ? etiqueta("Caída sostenida", "peligro", "bajada") : null,
          ficha.grupo_piloto === "control" ? etiqueta("Piloto: proceso actual", "", "piloto") : null),
        dato("reloj", "Contactar", ficha.contactar))),
    el("dl", { class: "mini" },
      celda(`Próxima cuota${ficha.proxima_cuota ? ` · ${ficha.proxima_cuota}` : ""}`, proxima ? `${proxima.texto} · ${proxima.nivel}` : "Sin dato"),
      celda("Atención", ESTADOS[ficha.atencion] || ficha.atencion),
      celda("Responsable", ficha.responsable ? `${ficha.responsable.nombre} · ${ficha.responsable.equipo}` : "Sin asignar"),
      celda("Próxima acción", ficha.seguimiento ? `${ficha.seguimiento.motivo} (${ficha.seguimiento.revisar})` : `Contactar ${ficha.contactar}`),
      celda(`Esperado en mora (${i.cuotas.length} cuotas)`, ficha.con_montos ? soles(i.esperado) : "Falta la cuota de referencia"),
      celda("Pendiente al corte", ficha.con_montos ? soles(i.pendiente) : "—")),
    el("details", {}, el("summary", {}, "Cómo se calculan los importes y calidad del dato"),
      el("p", { class: "nota" }, `${i.nota}${ficha.con_montos ? ` Programado en las cuotas de la ventana: ${soles(i.programado)}. Pendiente: cuotas sin completar × cuota de referencia.` : ""}`),
      el("p", { class: "nota" }, `Historial: ${ficha.calidad.historial}. GPS: ${ficha.calidad.gps}.`)));
}

function accion(ficha) {
  return el("section", { class: "accion" },
    el("i", { class: "sello" }, icono(ficha.caida_sostenida ? "escudo" : "chispa")),
    el("div", {},
      el("h2", {}, "Qué hacer"),
      el("p", {}, ficha.accion),
      ficha.accion_caida ? el("p", { class: "fuerte" }, ficha.accion_caida) : null,
      el("p", { class: "nota" }, "Sugerencia del modelo. La decisión la toma una persona.")));
}

function escalera(ficha) {
  const escenario = ficha.escenario;
  if (!escenario) return null;
  const encabezado = "Explorador de escenarios de recuperación";
  const limites = el("details", {}, el("summary", {}, "Limitaciones"),
    el("ul", {}, escenario.limitaciones.map((t) => el("li", {}, t))), el("p", { class: "nota" }, escenario.nota));
  if (!escenario.pasos.length) return tarjeta(encabezado, el("p", {}, escenario.texto), limites);
  return tarjeta(encabezado,
    el("p", {}, `Todo se refiere a la próxima cuota${ficha.proxima_cuota ? ` (${ficha.proxima_cuota})` : ""}. Condición actual: ${escenario.condicion_actual}.`),
    el("p", { class: "nota" }, "Simulación del modelo: no demuestra que la acción cause el cambio."),
    el("ol", { class: "escalera" }, escenario.pasos.map((p) => {
      const pista = el("i");
      pista.style.width = `${100 * p.barra}%`;
      return el("li", { class: `tono-${claseNivel(p.nivel)}${p.es_meta ? " meta" : ""}` },
        el("span", { class: "punto", "aria-hidden": "true" }, p.es_meta ? icono("meta") : null),
        el("div", {},
          el("div", { class: "fila" }, el("b", {}, p.paso), el("span", { class: "porcentaje" }, p.texto)),
          el("div", { class: "pista" }, pista),
          p.cambio === null ? null : el("p", { class: "nota" }, p.cambio === 0 ? "Sin cambio estimado" : `${p.cambio > 0 ? "+" : ""}${p.cambio} puntos estimados`),
          p.variables.length ? el("p", { class: "nota" }, `Cambia: ${p.variables.join("; ")}.`) : null,
          el("div", { class: "etiquetas" }, chipNivel(p.nivel), p.es_meta ? etiqueta("Paso sugerido", "marca-tono") : null)));
    })),
    limites);
}

const motivos = (ficha) => tarjeta("Por qué aparece",
  el("ul", { class: "motivos" }, [ficha.motivo_principal, ...ficha.otros_motivos].map((m, i) => el("li",
    { class: i ? null : "principal-motivo" }, icono(i ? "adelante" : "alerta"), el("span", {}, m)))));

async function copiar(texto, caja) {
  try {
    await navigator.clipboard.writeText(texto);
    avisar("Mensaje copiado. Revísalo antes de enviarlo.");
  } catch {
    const rango = document.createRange();
    rango.selectNodeContents(caja);
    getSelection().removeAllRanges();
    getSelection().addRange(rango);
    avisar("Texto seleccionado: cópialo.");
  }
}

function guion(ficha) {
  if (!ficha.guion) {
    return [aviso("Piloto: grupo «Proceso actual» (recordatorio el día anterior). Este caso se gestiona sin escenario, guion ni propuestas.", "info", "piloto")];
  }
  const mensaje = el("blockquote", { class: "burbuja" }, ficha.guion.whatsapp);
  return [
    tarjeta("Guion de llamada",
      el("p", { class: "nota" }, "Toca cada paso al completarlo."),
      el("ol", { class: "guion" }, ficha.guion.llamada.map((paso, i) => el("li", {}, el("button", {
        type: "button", "aria-pressed": "false",
        onclick: (e) => e.currentTarget.setAttribute("aria-pressed", String(e.currentTarget.getAttribute("aria-pressed") !== "true")),
      }, el("span", { class: "numero", "aria-hidden": "true" }, String(i + 1)), el("span", {}, paso)))))),
    tarjeta("Mensaje de WhatsApp (solo para copiar)",
      ficha.caida_sostenida ? aviso("Úsalo solo después de que un supervisor revise el caso.", "atencion", "escudo") : null,
      mensaje,
      el("button", { type: "button", class: "ancho", onclick: () => copiar(ficha.guion.whatsapp, mensaje) }, icono("copiar"), "Copiar"),
      el("p", { class: "nota" }, "PULSE no envía mensajes ni guarda números.")),
  ];
}

function pagos(ficha) {
  const h = ficha.historial;
  if (!h) return null;
  const categorias = h.map((c) => `N° ${c.n}`);
  const valores = h.map((c) => (c.pendiente ? c.dias_transcurridos : c.dias));
  const { dias_mora: mora, dias_evento: evento } = ficha;
  const color = (v) => (v >= evento ? "critica" : v >= mora ? "s2" : "s1");
  const texto = (c) => (c.refinanciada ? "refinanciada (no cuenta como impaga)" : c.pendiente
    ? `${c.sin_pagos ? "sin pagos" : "sin completar"}, ${c.dias_transcurridos ?? "?"} día(s) desde el vencimiento`
    : c.dias === null ? "sin dato"
      : c.adelanto ? `completada ${c.adelanto} día(s) antes` : `${c.dias} día(s) de atraso`);
  return tarjeta(`Historial de pagos (${h.length} cuotas)`,
    leyenda([{ nombre: "A tiempo", clase: "s1" }, { nombre: `En mora (1 a ${evento - 1} días)`, clase: "s2" },
      { nombre: `${evento} días o más`, clase: "critica" }]),
    el("figure", {}, el("figcaption", {}, `Días de atraso por cuota. Línea punteada: ${evento} días. Borde punteado: sin completar.`),
      barras({
        categorias, series: [{ nombre: "Días", clase: "s1", valores }], descripcion: "Días de atraso por cuota",
        umbral: evento, textoUmbral: String(evento), valoresVisibles: true,
        claseDe: (v, i) => (h[i].pendiente ? `${color(v)} pendiente` : color(v)),
      })),
    enTabla(["Cuota", "Vencía", "Pagos", "Situación"], h.map((c) => [`N° ${c.n}`, c.fecha, c.pagos, texto(c)])));
}

function trabajo(ficha) {
  const t = ficha.trabajo;
  if (!t) return null;
  const categorias = t.semanas.map((s) => (s.etiqueta || s.semana).replace(/^\S+ /, ""));
  const cambio = (v, nombre) => {
    if (v === null) return null;
    const texto = v === 0 ? "igual que su promedio" : v === 100 ? "el doble de su promedio"
      : `${v < -95 ? "más de 95" : Math.abs(v)} % ${v > 0 ? "por encima" : "por debajo"} de su promedio`;
    return el("div", { class: `cifra ${v <= -20 ? "alerta" : ""}`.trim() }, el("b", {}, `${v > 0 ? "▲" : v < 0 ? "▼" : "="} ${nombre}`), el("span", {}, texto));
  };
  const grafico = (campo, nombre) => el("figure", {}, el("figcaption", {}, `${nombre} por semana`),
    barras({ categorias, series: [{ nombre, clase: "s1", valores: t.semanas.map((s) => s[campo]) }], descripcion: `${nombre} por semana`,
      marca: (i) => (t.semanas[i].sin_senal ? "s/señal" : null) }));
  const horas = t.calidad.horas_certificadas;
  return tarjeta("Termómetro de trabajo",
    el("p", { class: "nota" }, "Resumen semanal del vehículo, sin ubicaciones. La última semana frente a las anteriores."),
    el("p", {}, `Calidad: ${t.calidad.con_km} de ${t.calidad.semanas} semanas con kilómetros; ${t.calidad.sin_senal} sin señal.`),
    aviso(t.calidad.limitaciones.join(" "), "atencion", "alerta"),
    el("div", { class: "cifras" }, cambio(t.cambio_pct.km, "Kilómetros"), horas ? cambio(t.cambio_pct.horas, "Horas") : null),
    grafico("km", "Kilómetros"), horas ? grafico("horas", "Horas") : null,
    enTabla(horas ? ["Semana", "Km", "Horas"] : ["Semana", "Km"], t.semanas.map((s) => [s.etiqueta || s.semana,
      s.sin_senal ? "sin señal" : s.km, ...(horas ? [s.horas] : [])])));
}

function seguimiento(ficha) {
  const s = ficha.seguimiento;
  if (!s) return null;
  const texto = s.tipo === "promesa"
    ? `Promesa para el ${s.promesa}${s.estado === "vencida" ? " (vencida)" : ""}. Revisar el ${s.revisar}.`
    : `${s.motivo}: ${s.revisar}${s.estado === "vencida" ? " (vencido)" : ""}.`;
  return aviso(`Seguimiento: ${texto}`, s.estado === "vencida" ? "atencion" : "marca-tono", "reloj");
}

function agendar(ficha, alCambiar) {
  if (!sesion.puede("gestion.registrar")) return null;
  const fecha = el("input", { type: "date", min: sesion.datos.reloj.fecha });
  const motivo = el("input", { type: "text", maxlength: "200", placeholder: "Qué revisar, sin datos personales" });
  return el("details", { class: "panel" }, el("summary", {}, "Programar un seguimiento"),
    campo("Fecha", fecha), campo("Motivo", motivo),
    boton("Programar", async () => {
      await api(`/api/clientes/${ficha.ref}/seguimientos`, { metodo: "POST", cuerpo: { fecha: fecha.value, motivo: motivo.value } });
      avisar("Seguimiento programado.");
      alCambiar();
    }, { clase: "ancho", nombreIcono: "reloj" }));
}

/** Hoja para registrar: una gestión libre o lo realizado con una propuesta aprobada. */
function hoja(ficha, alCerrar, embebida, propuesta = null) {
  const siguiente = cola.posicion(ficha.ref)?.siguiente ?? null;
  const cuerpo = el("div");
  const dialogo = el("dialog", { class: "hoja", "aria-labelledby": "hoja-titulo" },
    el("div", { class: "hoja-cabeza" }, el("h2", { id: "hoja-titulo" }, propuesta ? "Registrar lo realizado" : "Registrar gestión"),
      el("button", { type: "button", class: "redondo", "aria-label": "Cerrar", onclick: () => dialogo.close() }, icono("cerrar"))),
    el("p", { class: "nota" }, `Contrato ${codigo(ficha.id)}${propuesta ? ` · propuesta aprobada: ${propuesta.nombre}` : ""}`),
    cuerpo);
  let guardada = false;
  const destino = propuesta ? { destino: `/api/propuestas/${propuesta.id}/ejecutar` } : {};
  cuerpo.append(formulario(ficha.ref, async (respuesta) => {
    guardada = true;
    cuerpo.replaceChildren(...[el("div", { class: "exito-grande" },
      el("i", { class: "sello grande" }, icono("listo")),
      el("h3", {}, "Gestión registrada"),
      respuesta?.seguimiento ? seguimiento({ seguimiento: respuesta.seguimiento }) : null,
      siguiente === null ? el("a", { class: "boton principal grande ancho", href: "#/jornada" }, "Volver a la jornada")
        : el("a", { class: "boton principal grande ancho", href: embebida ? `#/jornada/${siguiente}` : `#/ficha/${siguiente}` }, "Siguiente caso", icono("adelante")),
      el("button", { type: "button", class: "ancho", onclick: () => dialogo.close() }, "Quedarme en esta ficha"))]);
    cuerpo.querySelector("a").focus();
  }, destino));
  dialogo.addEventListener("close", () => { dialogo.remove(); if (guardada) alCerrar(); });
  return dialogo;
}

export async function mostrar(lienzo, contexto) {
  const ficha = await api(`/api/clientes/${encodeURIComponent(contexto.parametro)}`);
  const embebida = Boolean(contexto.embebida);
  if (activa.ref !== ficha.ref) activa = { ref: ficha.ref, pestana: "resumen" };
  const recargar = () => {
    if (!lienzo.isConnected) return;
    if (contexto.alCambiar) contexto.alCambiar();
    else mostrar(lienzo, contexto);
  };

  const contenido = {
    resumen: [motivos(ficha), escalera(ficha), aviso(MAYOR_RIESGO, "atencion", "alerta")],
    guion: guion(ficha),
    historial: [pagos(ficha), trabajo(ficha), ficha.historial || ficha.trabajo ? null
      : aviso("No se importó el historial de pagos ni el GPS.", "info", "plan")],
    gestiones: [agendar(ficha, recargar), tarjeta("Gestiones", lineaDeTiempo(ficha.gestiones, recargar))],
  };
  const panel = el("div", { class: "pestana-contenido", role: "tabpanel", id: "panel-ficha", tabindex: "0" });
  const botones = PESTANAS.map(([clave, texto]) => el("button", {
    type: "button", role: "tab", id: `tab-${clave}`, "aria-controls": "panel-ficha",
    onclick: () => elegir(clave),
    onkeydown: (e) => {
      const salto = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!salto) return;
      const i = (PESTANAS.findIndex(([c]) => c === clave) + salto + PESTANAS.length) % PESTANAS.length;
      elegir(PESTANAS[i][0]);
      botones[i].focus();
    },
  }, texto, clave === "gestiones" && ficha.gestiones.length ? el("b", {}, String(ficha.gestiones.length)) : null));
  function elegir(clave) {
    activa.pestana = clave;
    botones.forEach((b, i) => {
      const si = PESTANAS[i][0] === clave;
      b.setAttribute("aria-selected", String(si));
      b.setAttribute("tabindex", si ? "0" : "-1");
    });
    panel.setAttribute("aria-labelledby", `tab-${clave}`);
    panel.replaceChildren(...contenido[clave].flat().filter(Boolean));
  }

  const registrar = (propuesta = null) => {
    const dialogo = hoja(ficha, recargar, embebida, propuesta);
    document.body.append(dialogo);
    dialogo.showModal();
  };
  const copiloto = await panelCopiloto(ficha.ref, { alCambiar: recargar, alRegistrar: registrar });

  const pestanas = el("div", { class: "pestanas", role: "tablist", "aria-label": "Detalle del caso" }, botones);
  const ir = (destino) => () => lienzo.querySelector(destino)?.scrollIntoView({ block: "start" });
  lienzo.replaceChildren(...[
    el("div", { class: "ficha" },
      navegacion(ficha, embebida),
      el("div", { class: "columna" }, portada(ficha), seguimiento(ficha), accion(ficha), copiloto),
      el("div", { class: "columna" }, pestanas, panel)),
    el("div", { class: "barra-accion" },
      ficha.guion ? el("button", { type: "button", onclick: () => { elegir("guion"); pestanas.scrollIntoView({ block: "start" }); } },
        icono("llamada"), "Guion") : null,
      el("button", { type: "button", onclick: ir("#copiloto") }, icono("copiloto"), "Copilot"),
      el("button", { type: "button", class: "principal", onclick: () => registrar() }, icono("mas"), "Registrar")),
  ]);
  elegir(activa.pestana);
}
