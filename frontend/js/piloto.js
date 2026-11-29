import { tabla } from "./graficos.js";
import { icono } from "./iconos.js";
import { api, aviso, avisar, el, soles, tarjeta, titulo } from "./ui.js";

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
const horas = (v) => `${v > 0 ? "+" : ""}${v.toFixed(2)} h`;

function duelo(a, b) {
  const lado = (g, clase) => el("div", { class: `lado ${clase}` },
    el("h3", {}, g.grupo),
    el("b", {}, tasa(g.con_evento, g.evaluables)),
    el("span", {}, `${g.casos} casos asignados`));
  return el("div", { class: "duelo" }, lado(a, "pulse"), el("span", { class: "versus", "aria-hidden": "true" }, "vs"), lado(b, "control"));
}

function metricas(p) {
  const [a, b] = p.grupos;
  return [
    tarjeta(`Métrica principal: contratos alertados con ${p.dias_evento}+ días de atraso`,
      duelo(a, b),
      el("ul", {}, diferencia("PULSE menos proceso actual", p.diferencias.evento, puntos, true))),
    tarjeta("Métricas secundarias",
      tabla(["Indicador", a.grupo, b.grupo], [
        ["Soles recuperados", p.con_montos ? soles(a.soles) : "complete el monto", p.con_montos ? soles(b.soles) : "complete el monto"],
        ["Horas de gestión (estimadas)", a.horas, b.horas],
        ["Gestiones registradas", a.gestiones, b.gestiones],
        ["Promesas cumplidas", tasa(a.promesas_cumplidas, a.promesas_resueltas), tasa(b.promesas_cumplidas, b.promesas_resueltas)],
      ]),
      el("ul", {},
        diferencia("Soles recuperados por caso", p.diferencias.soles, dinero),
        diferencia("Horas de gestión por caso", p.diferencias.horas, horas, true)),
      el("p", { class: "nota" }, `Horas estimadas con ${p.minutos_por_gestion} minutos por gestión (jornada ÷ clientes por día).`)),
  ];
}

/** Bloque compacto para el panel del gerente. */
export function resumenPiloto(p) {
  if (!p.activo) {
    return el("section", {}, el("h2", { class: "grupo" }, "Piloto A/B"),
      tarjeta(null, el("p", {}, "No hay un piloto en curso. Es la forma de comprobar si PULSE ayuda."),
        el("a", { class: "boton", href: "#/piloto" }, "Iniciarlo", icono("adelante"))));
  }
  return el("section", {}, el("h2", { class: "grupo" }, "Piloto A/B"),
    p.preliminar ? el("p", { class: "preliminar" }, "RESULTADOS PRELIMINARES") : null,
    metricas(p),
    el("p", {}, el("a", { class: "enlace", href: "#/piloto" }, "Ver el piloto completo", icono("adelante"))));
}

export async function mostrar(lienzo, contexto) {
  const p = await api("/api/piloto");
  const recargar = () => mostrar(lienzo, contexto);
  const intro = titulo("Piloto A/B", "Mide al azar si PULSE ayuda frente al proceso actual.");
  if (!p.activo) {
    const grupo = (nombreIcono, nombre, texto, clase) => el("div", { class: `lado ${clase}` },
      el("i", { class: "sello" }, icono(nombreIcono)), el("h3", {}, nombre), el("span", {}, texto));
    lienzo.replaceChildren(intro, tarjeta("Cómo funciona",
      el("p", {}, "Las alertas de la semana se reparten al azar, con una semilla que queda guardada."),
      el("div", { class: "duelo" },
        grupo("chispa", "PULSE", "Meta de rescate, guion y contacto anticipado.", "pulse"),
        el("span", { class: "versus", "aria-hidden": "true" }, "vs"),
        grupo("reloj", "Proceso actual", "Recordatorio el día anterior, sin meta ni guion.", "control")),
      confirmar("Iniciar piloto", "Confirmar: repartir las alertas al azar", async () => {
        await api("/api/piloto/iniciar", { metodo: "POST" });
        avisar("Piloto iniciado.");
        recargar();
      })));
    return;
  }
  lienzo.replaceChildren(intro,
    p.preliminar ? el("p", { class: "preliminar" }, "RESULTADOS PRELIMINARES") : "",
    el("p", { class: "nota" }, `Inició el ${p.inicio.replace("T", " ")} · semilla ${p.semilla} · se considera concluyente con ${p.min_casos} casos evaluables por grupo.`),
    ...metricas(p),
    aviso("El evento se mide con cuotas posteriores al inicio, al importar semanas siguientes con el Excel. Soles y horas dependen de lo que se registre: registrar igual en ambos grupos."),
    confirmar("Terminar piloto", "Confirmar: terminar el piloto", async () => {
      await api("/api/piloto/terminar", { metodo: "POST" });
      recargar();
    }, ""));
}
