import { api, avisar, cifra, el, soles } from "./ui.js";
import { tabla } from "./graficos.js";

// Botón de dos pasos: el primer toque pide confirmar.
function confirmar(texto, textoConfirmacion, accion, clase = "principal") {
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

function diferencia(titulo, d, formato, menorEsMejor = false) {
  if (!d) return el("li", {}, el("b", {}, `${titulo}: `), "todavía no hay datos suficientes en ambos grupos.");
  const cruza = d.bajo <= 0 && d.alto >= 0;
  const mejor = menorEsMejor ? d.alto < 0 : d.bajo > 0;
  return el("li", {}, el("b", {}, `${titulo}: `),
    `${formato(d.diferencia)} (intervalo 95 %: ${formato(d.bajo)} a ${formato(d.alto)}). `,
    cruza ? "No se distingue del azar." : mejor ? "Favorece a PULSE." : "Favorece al proceso actual.");
}

export async function mostrar(lienzo, contexto) {
  const p = await api("/api/piloto");
  const recargar = () => mostrar(lienzo, contexto);
  const intro = [
    el("h1", {}, "Piloto A/B"),
    el("p", { class: "nota" }, "Reparte las alertas al azar en dos grupos para medir si PULSE ayuda. El grupo «Proceso actual» ve la bandeja sin meta de rescate ni guion."),
  ];
  if (!p.activo) {
    lienzo.replaceChildren(...intro, el("section", { class: "panel" },
      el("p", {}, "No hay un piloto en curso."),
      confirmar("Iniciar piloto", "Confirmar: repartir las alertas al azar", async () => {
        await api("/api/piloto/iniciar", { metodo: "POST" });
        avisar("Piloto iniciado.");
        recargar();
      })));
    return;
  }
  const [a, b] = p.grupos;
  const puntos = (v) => `${v > 0 ? "+" : ""}${Math.round(v * 100)} pts`;
  const dinero = (v) => `${v < 0 ? "−" : "+"}${soles(Math.abs(v))}`;
  lienzo.replaceChildren(...intro,
    p.preliminar ? el("p", { class: "franja" }, "RESULTADOS PRELIMINARES") : "",
    el("p", { class: "nota" }, `Inició el ${p.inicio.replace("T", " ")} · semilla ${p.semilla} · se considera concluyente con ${p.min_casos} casos evaluables por grupo.`),
    el("div", { class: "cifras" }, cifra(String(a.casos), `casos en ${a.grupo}`), cifra(String(b.casos), `casos en ${b.grupo}`)),
    el("section", { class: "panel" }, el("h2", {}, "Por grupo"),
      tabla(["Indicador", a.grupo, b.grupo], [
        ["Casos gestionados", a.gestionados, b.gestionados],
        ["Mora observada", tasa(a.en_mora, a.evaluables), tasa(b.en_mora, b.evaluables)],
        ["Promesas cumplidas", tasa(a.promesas_cumplidas, a.promesas_resueltas), tasa(b.promesas_cumplidas, b.promesas_resueltas)],
        ["Pagos registrados", a.pagos, b.pagos],
        ["Soles registrados", p.con_montos ? soles(a.soles) : "complete el monto", p.con_montos ? soles(b.soles) : "complete el monto"],
      ])),
    el("section", { class: "panel" }, el("h2", {}, "PULSE menos proceso actual"),
      el("ul", {},
        diferencia("Mora", p.diferencias.mora, puntos, true),
        diferencia("Promesas cumplidas", p.diferencias.promesas, puntos),
        diferencia("Soles registrados por caso", p.diferencias.soles, dinero)),
      el("p", { class: "nota" }, "La mora se mide con cuotas posteriores al inicio, al importar semanas siguientes con el Excel. Promesas, pagos y soles dependen de lo que se registre: registrar igual en ambos grupos.")),
    confirmar("Terminar piloto", "Confirmar: terminar el piloto", async () => {
      await api("/api/piloto/terminar", { metodo: "POST" });
      recargar();
    }, ""));
}
