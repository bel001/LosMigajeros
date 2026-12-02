// Reto Millennium: qué tan confiable es el modelo, entregables y avance del GPS. Solo agregados.
import { tabla } from "./graficos.js";
import { api, aviso, cifra, el, tarjeta, titulo } from "./ui.js";

const MODELOS = { pagos_gps: "Pagos + GPS", pagos: "Solo pagos", gps: "Solo GPS", reglas: "Reglas simples" };
const ORDEN = ["pagos_gps", "pagos", "reglas", "gps"];
const es = (v, d) => Number(v).toLocaleString("es", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (v, d = 0) => (v == null ? "—" : `${es(100 * v, d)} %`);
const signo = (v) => `${v > 0 ? "+" : ""}${es(v, 1)}`;
const ESTADOS = {
  pendiente_plantilla: ["atencion", "Falta la plantilla oficial de 702 cuotas (se descarga de «Data del reto»)."],
  sin_preparar: ["atencion", "Todavía no se preparó ni validó."],
  formato_validado_revisar_trazabilidad: ["atencion", "Formato válido. Falta confirmar que el GPS no incluya datos posteriores al corte."],
  preparado_revisar_trazabilidad: ["atencion", "Archivo preparado. Falta revisar la trazabilidad temporal."],
};

function barras(modelos, principal, azar) {
  const filas = modelos.filter((m) => m.algoritmo === principal || m.algoritmo === "reglas")
    .sort((a, b) => ORDEN.indexOf(a.modelo) - ORDEN.indexOf(b.modelo));
  return el("div", { class: "grupo-barras" }, ...filas.map((m) => {
    const relleno = el("i"); relleno.style.width = `${100 * m.recall_media}%`;
    return el("div", { class: "fila" }, el("span", {}, el("b", {}, MODELOS[m.modelo]), ` · azar ${pct(azar)}`),
      el("b", { class: "porcentaje" }, pct(m.recall_media)), el("div", { class: "pista" }, relleno));
  }));
}

function confiabilidad(b) {
  const meta = b.meta, principal = meta.algoritmo_principal, azar = meta.pct_top;
  const pg = b.modelos.find((m) => m.modelo === "pagos_gps" && m.algoritmo === principal);
  const solo = b.modelos.find((m) => m.modelo === "pagos" && m.algoritmo === principal);
  const c = b.comparacion;
  return tarjeta("Qué tan confiable es el modelo",
    pg ? el("p", {}, `De los contratos que sí se atrasaron, ${Math.round(100 * pg.recall_media)} de cada 100 estaban en la lista del ${Math.round(100 * azar)} % que el modelo marcó como más riesgosa. Al azar serían ${Math.round(100 * azar)}.`) : null,
    pg ? barras(b.modelos, principal, azar) : null,
    pg ? el("p", { class: "nota" }, `Recall@${Math.round(100 * azar)} %, promedio de ${pg.n_cortes} cortes del backtest histórico por contrato (${pg.n_positivos} atrasos observados en total). No es la evaluación oficial de las 702 cuotas.`) : null,
    c && Number.isFinite(c.diferencia_pp)
      ? aviso(`GPS frente a solo pagos: ${signo(c.diferencia_pp)} puntos (intervalo de ${signo(c.ic_bajo_pp)} a ${signo(c.ic_alto_pp)}). ${c.texto}`, c.veredicto === "a_favor" ? "exito" : "atencion", c.veredicto === "a_favor" ? "listo" : "alerta") : null,
    solo ? el("p", { class: "nota" }, `Hoy el valor está sobre todo en el historial de pagos (${pct(solo.recall_media)} por sí solo).`) : null,
    el("details", {}, el("summary", {}, "Ver todos los algoritmos probados"),
      tabla(["Enfoque", "Algoritmo", "Recall", "± entre cortes", "PR-AUC media"], b.modelos.map((m) => [
        MODELOS[m.modelo], m.algoritmo, pct(m.recall_media, 1), m.recall_std == null ? "—" : `± ${es(100 * m.recall_std, 1)}`,
        m.pr_auc_media == null ? "—" : es(m.pr_auc_media, 3)]))));
}

function entrega(numero, nombre, d) {
  const [tono, texto] = ESTADOS[d.estado] || ["info", d.estado];
  return tarjeta(`Entregable ${numero} · ${nombre}`, aviso(texto, tono, "alerta"),
    d.filas || d.filas_esperadas ? el("p", { class: "nota" }, `${d.filas ?? d.filas_esperadas} filas${d.top_k ? ` · cupo oficial ${d.top_k}` : ""}${d.corte ? ` · corte ${d.corte}` : ""}`) : null,
    d.motivo ? el("p", { class: "nota" }, d.motivo) : null);
}

export async function mostrar(lienzo) {
  const d = await api("/api/reto/estado");
  if (d.demo) {
    lienzo.replaceChildren(titulo("Reto Millennium", "Entregables, GPS y confiabilidad del modelo"),
      aviso("Estás en la demostración con datos ficticios. El estado real del reto solo se muestra con la base real.", "atencion", "alerta"));
    return;
  }
  const b = d.backtest, e = d.entregas, g = d.gps;
  const alto = b?.por_riesgo?.alto;
  const pg = b?.modelos.find((m) => m.modelo === "pagos_gps" && m.algoritmo === b.meta.algoritmo_principal);
  const avance = g.estado === "disponible" && g.unidades ? (100 * g.en_cache) / g.unidades : null;
  const barra = avance == null ? null : (() => { const i = el("i"); i.style.width = `${avance}%`; return el("div", { class: "pista" }, i); })();
  lienzo.replaceChildren(...[
    titulo("Reto Millennium", "Plazo: miércoles 2 de diciembre, 4:00 p. m. (Lima). Repositorio MIT, video de 1 minuto y PDF de 7 láminas."),
    el("div", { class: "cifras" },
      cifra(pg ? pct(pg.recall_media) : "—", `acierto del modelo (azar ${b ? pct(b.meta.pct_top) : "—"})`, { nombreIcono: "meta", tono: "marca-tono" }),
      cifra(alto != null ? String(alto) : "—", "alertas de prioridad alta", { nombreIcono: "alerta", tono: "peligro" }),
      cifra(String(e.entregable_1?.filas ?? "—"), "contratos del Entregable 1", { nombreIcono: "bandeja" }),
      cifra(String(e.entregable_2?.filas_esperadas ?? 702), "cuotas del Entregable 2", { nombreIcono: "plan", tono: "alerta" })),
    b ? confiabilidad(b) : aviso("Aún no hay resultados del backtest. Ejecuta python run_pipeline.py.", "atencion", "alerta"),
    el("div", { class: "dos" }, entrega(1, "492 contratos", e.entregable_1 || {}), entrega(2, "702 cuotas", e.entregable_2 || {})),
    tarjeta("Semana nueva de GPS",
      g.estado === "disponible"
        ? [el("p", {}, `${g.en_cache} de ${g.unidades} unidades descargadas (${es(avance, 0)} %), del ${g.desde} al ${g.hasta}.`), barra,
          el("p", { class: "nota" }, "Es opcional para el Entregable 2 y no actualiza los scores hasta volver a puntuar con los cortes correctos.")]
        : aviso("La caché local de GPS no está disponible.", "atencion", "alerta")),
    e.limites?.length ? tarjeta("Límites a declarar", el("ul", {}, e.limites.map((t) => el("li", {}, t)))) : null,
    b?.calidad_datos?.advertencias?.length ? tarjeta("Calidad de datos", el("ul", {}, b.calidad_datos.advertencias.map((t) => el("li", {}, t)))) : null,
  ].filter(Boolean));
}
