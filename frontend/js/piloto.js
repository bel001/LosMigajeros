import { tabla } from "./graficos.js";
import { icono } from "./iconos.js";
import { api, aviso, avisar, el, sesion, soles, tarjeta, titulo } from "./ui.js";

// Botón de dos pasos: el primer toque pide confirmar.
function confirmar(texto, textoConfirmacion, accion, clase = "principal grande") {
  let armado = false;
  const boton = el("button", { type: "button", class: `${clase} ancho`, onclick: async () => {
    if (!armado) {
      armado = true;
      boton.textContent = textoConfirmacion;
      return;
    }
    boton.disabled = true;
    try { await accion(); } catch (e) { avisar(e.message); boton.disabled = false; }
  } }, texto);
  return boton;
}

const tasa = (exitos, total) => {
  if (!total) return "sin datos aún";
  const pct = (100 * exitos) / total;
  return `${pct > 95 ? "más de 95" : Math.round(pct)} % (${exitos}/${total})`;
};

function diferencia(nombre, d, formato, menorEsMejor = false) {
  if (!d) return el("li", {}, el("b", {}, `${nombre}: `), "todavía no hay datos suficientes en ambos grupos.");
  const cruza = d.bajo <= 0 && d.alto >= 0;
  const mejor = menorEsMejor ? d.alto < 0 : d.bajo > 0;
  return el("li", {}, el("b", {}, `${nombre}: `),
    `${formato(d.diferencia)} (intervalo 95 %: ${formato(d.bajo)} a ${formato(d.alto)}). `,
    cruza ? "No se distingue del azar." : mejor ? "Favorece a PULSE." : "Favorece al proceso actual.");
}

const puntos = (v) => `${v > 0 ? "+" : ""}${Math.round(v * 100)} pts`;
const dinero = (v) => `${v < 0 ? "−" : "+"}${soles(Math.abs(v))}`;
const cifra = (v) => (v === null || v === undefined ? "—" : Number(v).toLocaleString("es", { maximumFractionDigits: 2 }));
const horas = (v) => `${v > 0 ? "+" : ""}${cifra(v)} h`;

function duelo(a, b) {
  const lado = (g, clase) => el("div", { class: `lado ${clase}` },
    el("h3", {}, g.grupo),
    el("b", {}, tasa(g.con_evento, g.evaluables)),
    el("span", {}, `${g.casos} asignados · ${g.en_seguimiento} en seguimiento`));
  return el("div", { class: "duelo" }, lado(a, "pulse"), el("span", { class: "versus", "aria-hidden": "true" }, "vs"), lado(b, "control"));
}

function definicion(d) {
  return el("details", { class: "panel" }, el("summary", {}, "Qué se compara y cómo"),
    el("dl", { class: "resultado" }, [["PULSE", d.pulse], ["Proceso actual", d.control], ["Unidad", d.unidad],
      ["Ventana de seguimiento", d.ventana], ["Análisis", d.analisis]].map(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])));
}

function metricas(p) {
  const [a, b] = p.grupos;
  const monto = (g, campo) => (p.con_montos ? soles(g[campo]) : "sin cuota configurada");
  const filas = (lista) => tabla(["Indicador", a.grupo, b.grupo], lista.map(([texto, f]) => [texto, f(a), f(b)]));
  return [
    tarjeta(`Observado · contratos con ${p.dias_evento}+ días de atraso`,
      duelo(a, b),
      p.evaluable_con_corte && !a.evaluables && !b.evaluables
        ? el("p", { class: "nota" }, `Se podrá juzgar al importar un corte del ${p.evaluable_con_corte} o posterior.`) : null,
      el("ul", {}, diferencia("PULSE menos proceso actual", p.diferencias.evento, puntos, true))),
    tarjeta("Observado · dinero",
      filas([
        ["Soles confirmados", (g) => monto(g, "soles_confirmados")],
        ["Soles confirmados por gestión", (g) => (g.soles_por_gestion === null ? "—" : soles(g.soles_por_gestion))],
        ["Pagos confirmados con monto", (g) => g.pagos_confirmados],
        ["Pagos confirmados, monto desconocido", (g) => g.pagos_confirmados_sin_monto],
        ["Pagos por confirmar (no suman)", (g) => `${g.pagos_sin_confirmar}${p.con_montos ? ` · ${soles(g.monto_sin_confirmar)}` : ""}`],
        ["Promesas (no son dinero recuperado)", (g) => `${g.promesas}${p.con_montos ? ` · ${soles(g.monto_prometido)}` : ""}`],
        ["Promesas cumplidas con pago confirmado", (g) => tasa(g.promesas_cumplidas, g.promesas_resueltas)],
        ["Promesas esperando confirmación", (g) => g.promesas_por_confirmar],
      ]),
      el("ul", {}, diferencia("Soles confirmados por contrato", p.diferencias.soles, dinero),
        diferencia("Promesas cumplidas", p.diferencias.promesas, puntos)),
      p.con_montos ? null : el("p", { class: "nota" }, "Los soles aparecen cuando gerencia escribe la cuota semanal de referencia en Reglas. Sin ese dato no se calcula ningún monto.")),
    tarjeta("Atención",
      filas([
        ["Gestiones registradas", (g) => g.gestiones],
        ["Horas medidas", (g) => `${g.horas_medidas} (${g.gestiones_medidas} gestiones)`],
        ["Horas estimadas (sin medir)", (g) => cifra(g.horas_estimadas)],
        ["Contactos por contrato", (g) => cifra(g.contactos_por_contrato)],
        ["Costo conocido", (g) => (g.costo_conocido === null ? "sin costo por gestión" : soles(g.costo_conocido))],
        ["Contratos sin datos para juzgar", (g) => g.sin_datos],
      ]),
      el("ul", {}, diferencia("Horas por contrato (medidas + estimadas)", p.diferencias.horas, horas, true)),
      el("p", { class: "nota" }, `La estimación usa ${p.minutos_estimados_por_gestion} minutos por gestión (jornada ÷ clientes por día): es un supuesto.`)),
    aviso(`Continuidad contractual: no se mide. ${p.continuidad.motivo}`, "info", "continuidad"),
  ];
}

const otro = (a) => tarjeta(a.nombre, aviso(`${a.estado}. ${a.motivo}`, "atencion", "alerta"));

/** Bloque compacto para el panel de impacto. */
export function resumenPiloto(p, puedeIniciar) {
  if (!p.activo) {
    return el("section", {}, el("h2", { class: "grupo" }, "Piloto A/B · objetivo"),
      tarjeta(null, el("p", {}, "No hay un piloto en curso, así que no existen resultados del piloto."),
        puedeIniciar ? el("a", { class: "boton", href: "#/piloto" }, "Ver el diseño e iniciarlo", icono("adelante")) : null));
  }
  return el("section", {}, el("h2", { class: "grupo" }, "Piloto A/B"),
    p.preliminar ? el("p", { class: "preliminar" }, "RESULTADOS PRELIMINARES") : null,
    metricas(p));
}

export async function mostrar(lienzo, contexto) {
  const p = await api("/api/piloto");
  const recargar = () => mostrar(lienzo, contexto);
  const gestiona = sesion.puede("piloto.gestionar");
  const intro = titulo("Piloto B · intervención", "Mide al azar si las recomendaciones ayudan frente al proceso actual.");
  if (!p.activo) {
    const grupo = (nombreIcono, nombre, texto, clase) => el("div", { class: `lado ${clase}` },
      el("i", { class: "sello" }, icono(nombreIcono)), el("h3", {}, nombre), el("span", {}, texto));
    lienzo.replaceChildren(intro, definicion(p.definicion), tarjeta("Cómo funciona",
      el("p", {}, "Los contratos de la semana se reparten al azar, con una semilla que queda guardada. Todavía no hay resultados."),
      el("div", { class: "duelo" },
        grupo("chispa", "PULSE", "Escenario, guion, propuestas y contacto anticipado.", "pulse"),
        el("span", { class: "versus", "aria-hidden": "true" }, "vs"),
        grupo("reloj", "Proceso actual", "Recordatorio el día anterior, sin escenario, guion ni propuestas.", "control")),
      gestiona ? confirmar("Iniciar piloto", "Confirmar: repartir los contratos al azar", async () => {
        await api("/api/piloto/iniciar", { metodo: "POST" });
        avisar("Piloto iniciado.");
        recargar();
      }) : el("p", { class: "nota" }, "Lo inicia gerencia.")), otro(p.piloto_a));
    return;
  }
  lienzo.replaceChildren(...[intro, definicion(p.definicion),
    p.preliminar ? el("p", { class: "preliminar" }, "RESULTADOS PRELIMINARES") : null,
    el("p", { class: "nota" }, `Inició el ${p.inicio.replace("T", " ")} · semilla ${p.semilla} · modelo ${p.version_modelo || "sin versión"} · regla ${p.regla} · concluyente desde ${p.min_casos} casos evaluables por grupo.`),
    ...metricas(p),
    aviso("El evento se mide al importar semanas siguientes con el Excel. Soles y horas dependen de lo que se registre: registrar igual en ambos grupos."),
    otro(p.piloto_a),
    gestiona ? confirmar("Terminar piloto", "Confirmar: terminar el piloto", async () => {
      await api("/api/piloto/terminar", { metodo: "POST" });
      recargar();
    }, "") : null].filter(Boolean));
}
