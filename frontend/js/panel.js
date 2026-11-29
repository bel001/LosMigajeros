import { MAYOR_RIESGO, api, cifra, el, soles, vacio } from "./ui.js";
import { resumenPiloto } from "./piloto.js";
import { barras, enTabla, leyenda } from "./graficos.js";

const SIN_MONTOS = "Complete el monto para ver soles";
const decimal = (v) => (v === null || v === undefined ? "—" : v.toFixed(3));
const corteCorto = (c) => (/^\d{4}-\d\d-\d\d/.test(c) ? `${c.slice(8, 10)}/${c.slice(5, 7)}` : c);

function semana(i) {
  return el("section", {},
    el("h2", {}, "Esta semana"),
    el("p", { class: "panel" }, el("b", {}, i.capacidad), " · ", el("a", { href: "#/plan" }, "Ver el Plan del lunes")),
    el("p", { class: "panel destacado" }, MAYOR_RIESGO),
    el("div", { class: "cifras" },
      cifra(String(i.alertas), "casos en bandeja"),
      cifra(`${i.pct_gestionadas} %`.replace("100 %", "todas"), `gestionadas (${i.gestionadas})`),
      cifra(String(i.promesas), "promesas de pago"),
      cifra(String(i.promesas_cumplidas), "promesas cumplidas"),
      cifra(String(i.pagos), "pagos registrados"),
      i.perdida_esperada === null
        ? el("a", { class: "cifra", href: "#/ajustes" }, el("b", {}, "S/ —"), el("span", {}, SIN_MONTOS))
        : cifra(soles(i.perdida_esperada), `pérdida esperada (${i.cuotas_ventana} cuotas por caso)`)));
}

function resumen(e) {
  const r = e.resumen;
  if (!e.roles.principal) {
    return el("p", { class: "panel" }, "No se reconoció el modelo principal en backtest.csv. Indícalo en config.yaml (evidencia.modelo_principal).");
  }
  const extra = r.extra_vs_regla;
  return el("div", {},
    el("div", { class: "cifras" },
      cifra(r.de_cada_100 === null ? "—" : `${r.de_cada_100} de 100`, "alertas terminaron en 7+ días de atraso (promedio de los cortes)"),
      extra === null || extra === undefined ? cifra("—", "no hay regla simple para comparar")
        : cifra(`${extra > 0 ? "+" : ""}${extra} eventos`,
          `vs. la regla simple en ${r.cortes_comparados} cortes (${r.extra_por_semana > 0 ? "+" : ""}${r.extra_por_semana} por corte)`)),
    el("p", { class: "nota" }, `Modelo principal: ${e.roles.principal}. Estimado con ${r.alertas_por_corte} alertas por corte.`));
}

function calibracion(filas) {
  if (!filas.length) return el("section", { class: "panel" }, el("h2", {}, "¿Los niveles se cumplen?"),
    el("p", { class: "nota" }, "Falta calibracion.csv. Descárgalo de una versión reciente del notebook."));
  const series = [{ nombre: "Riesgo predicho", clase: "s1", valores: filas.map((f) => f.predicho) },
    { nombre: "Evento real", clase: "s2", valores: filas.map((f) => f.real) }];
  return el("section", { class: "panel" },
    el("h2", {}, "¿Los niveles se cumplen?"),
    leyenda(series),
    el("figure", {}, el("figcaption", {}, "Valores en porcentaje"),
      barras({ categorias: filas.map((f) => f.nivel), series, maximo: 0.95, valoresVisibles: true,
        formato: (v) => String(Math.round(v * 100)), descripcion: "Riesgo predicho y evento real por nivel, en porcentaje" })),
    enTabla(["Nivel", "Contratos", "Predicho", "Evento real"],
      filas.map((f) => [f.nivel, f.contratos, f.predicho_texto, f.real_texto])));
}

function recall(e) {
  const clases = ["s1", "s2", "s3"];
  const series = e.recall.series.map((s, i) => ({ nombre: s.modelo, clase: clases[i], valores: s.valores }));
  return el("section", { class: "panel" },
    el("h2", {}, "Eventos captados por corte"),
    el("p", { class: "nota" }, "De los eventos reales (7 días o más), qué parte quedó dentro del 20 % de mayor riesgo (recall)."),
    leyenda(series),
    barras({ categorias: e.recall.cortes.map(corteCorto), series, maximo: 0.95,
      formato: (v) => `${Math.round(v * 100)}%`, descripcion: "Recall por corte y modelo" }),
    enTabla(["Modelo", "Recall medio", "PR-AUC", "Brier", "Cortes"],
      e.modelos.map((m) => [m.modelo, m.recall, decimal(m.pr_auc), decimal(m.brier), m.cortes]), "Ver resumen por modelo"),
    enTabla(["Corte", ...series.map((s) => s.nombre)],
      e.recall.cortes.map((c, i) => [c, ...series.map((s) => (s.valores[i] === null ? "—" : `${Math.round(s.valores[i] * 100)} %`))]), "Ver cada corte"));
}

function sorpresas(s) {
  if (!s) return null;
  const formato = s.son_tasas ? (v) => `${Math.round(Math.min(v, 0.95) * 100)}%` : (v) => String(Math.round(v * 10) / 10);
  const series = [{ nombre: "Modelo", clase: "s1", valores: s.modelo }, { nombre: "Al azar", clase: "s2", valores: s.azar }];
  return el("section", { class: "panel" },
    el("h2", {}, "Sorpresas frente al azar"),
    el("p", { class: "nota" }, "Contratos que estaban al día y luego llegaron a 7+ días: cuántos señaló el modelo y cuántos saldrían eligiendo al azar."),
    s.veces === null ? null : el("p", {}, el("b", {}, `${s.veces} veces el azar`),
      ` (${formato(s.total_modelo)} frente a ${formato(s.total_azar)}).`),
    leyenda(series),
    barras({ categorias: s.cortes.map(corteCorto), series, formato, maximo: s.son_tasas ? 0.95 : null,
      descripcion: "Sorpresas detectadas por el modelo y al azar" }),
    enTabla(["Corte", "Modelo", "Al azar"], s.cortes.map((c, i) => [c, formato(s.modelo[i]), formato(s.azar[i])])));
}

function importancia(filas) {
  return el("section", { class: "panel" },
    el("h2", {}, "Qué señales pesan"),
    el("p", { class: "nota" }, "Importancia relativa para el modelo. No indica causa."),
    filas.some((f) => /noct|noche|madrugada/i.test(f.variable))
      ? el("p", { class: "nota" }, "Manejar de noche es normal en taxistas por aplicativo: no es motivo para observar a nadie.") : null,
    el("ol", { class: "escalera" }, filas.map((f) => {
      const pista = el("i");
      pista.style.width = `${100 * f.peso}%`;
      return el("li", {}, el("span", {}, f.variable), el("div", { class: "pista" }, pista));
    })));
}

function calculadora() {
  const salida = el("div", { role: "status" });
  const campos = [["gestores", "Ejecutivos"], ["llamadas_por_dia", "Clientes por día por ejecutivo"], ["dias_por_semana", "Días por semana"]]
    .map(([nombre, texto]) => [nombre, texto, el("input", { type: "number", name: nombre, min: "1", max: nombre === "dias_por_semana" ? "7" : "1000", inputmode: "numeric" })]);

  async function calcular(consulta = "") {
    try {
      const r = await api(`/api/calculadora${consulta}`);
      for (const [nombre, , entrada] of campos) entrada.value = r.supuestos[nombre];
      const faltan = r.faltan.length ? el("p", {}, el("a", { href: "#/ajustes" }, `Complete en Ajustes: ${r.faltan.join(", ")}.`)) : null;
      const pago = r.semanas_para_pagar !== null ? `${r.semanas_para_pagar} semana(s)`
        : r.neto !== null && r.neto <= 0 ? "No se paga con estos supuestos" : "—";
      salida.replaceChildren(
        el("p", {}, `Capacidad: ${r.capacidad} gestiones por semana; alcanzan para ${r.atendidos} casos.`),
        el("div", { class: "cifras" },
          cifra(soles(r.protegido), r.protegido === null ? SIN_MONTOS : "protegidos por semana"),
          cifra(soles(r.costo), "costo de las gestiones"),
          cifra(soles(r.neto), "beneficio neto semanal"),
          cifra(pago, "para pagar el sistema")),
        faltan || "");
    } catch (e) { salida.replaceChildren(el("p", { class: "etiqueta alerta" }, e.message)); }
  }

  const forma = el("form", { onsubmit: (ev) => {
    ev.preventDefault();
    calcular(`?${new URLSearchParams(campos.filter(([, , i]) => i.value).map(([n, , i]) => [n, i.value]))}`);
  } },
  el("div", { class: "campos" }, campos.map(([, texto, entrada]) => el("label", { class: "campo" }, texto, entrada))),
  el("button", { type: "submit", class: "principal ancho" }, "Calcular"));
  calcular();
  return el("section", { class: "panel" },
    el("h2", {}, "Calculadora de retorno"),
    forma, salida,
    el("p", { class: "nota" }, "Estimación: riesgo × cuota × tasa de recuperación de los casos de mayor pérdida esperada, una cuota por semana y caso. Depende por completo de los supuestos que usted ingrese."));
}

function inclusion(i) {
  const falta = el("section", { class: "panel" }, el("h2", {}, "IA que incluya"),
    el("p", { class: "nota" }, "Faltan equidad.csv y equidad_noche.csv. Descárgalos de una versión reciente del notebook."));
  if (!i) return falta;
  return el("section", { class: "panel" },
    el("h2", {}, "IA que incluya"),
    el("p", { class: "nota" }, "Cómo trata el modelo a grupos distintos."),
    i.mensajes.map((m) => el("p", { class: m.alerta ? "panel destacado" : "panel" }, m.texto)),
    i.por_noche.length ? enTabla(["Manejo nocturno", "Mora real", "Riesgo del modelo", "Alertados"],
      i.por_noche.map((f) => [f.grupo, f.mora_real, f.riesgo_medio, f.alertados]), "Ver por manejo nocturno") : null,
    i.por_antiguedad.length ? enTabla(["Contratos", "N", "Mora real", "Alertados", "Recall", "Precisión"],
      i.por_antiguedad.map((f) => [f.grupo, f.contratos, f.mora_real, f.alertados, f.recall, f.precision]), "Ver por antigüedad") : null);
}

export async function mostrar(lienzo, { estado }) {
  const p = await api("/api/panel");
  const e = p.evidencia;
  lienzo.replaceChildren(
    el("h1", {}, "Panel del gerente"),
    semana(p.indicadores),
    resumenPiloto(p.piloto),
    inclusion(e.inclusion),
    calculadora(),
    el("h2", {}, "Evidencia del modelo"),
    estado.origen === "demo" ? el("p", { class: "nota" }, "Cifras inventadas para la demostración.") : "",
    e.modelos.length ? resumen(e) : vacio("Sin datos de validación"),
    el("div", { class: "dos" }, calibracion(e.calibracion), recall(e), sorpresas(e.sorpresas) || "", importancia(e.importancia)),
  );
}
