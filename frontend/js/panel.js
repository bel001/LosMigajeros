import { barras, enTabla, leyenda } from "./graficos.js";
import { icono } from "./iconos.js";
import { resumenPiloto } from "./piloto.js";
import { MAYOR_RIESGO, anillo, api, aviso, campo, cifra, el, sesion, soles, tarjeta, titulo, vacio, validacionModelo } from "./ui.js";
import { tabla } from "./graficos.js";

const SIN_MONTOS = "Sin cuota de referencia: escríbela en Reglas para ver soles";
const ROLES = { principal: "Modelo principal", pagos_gps: "Pagos + GPS", solo_pagos: "Solo pagos", regla_simple: "Regla simple" };
const es = (v, d = 1) => Number(v).toLocaleString("es", { maximumFractionDigits: d });
const decimal = (v) => (v === null || v === undefined ? "—" : es(v, 3));
const corteCorto = (c) => (/^\d{4}-\d\d-\d\d/.test(c) ? `${c.slice(8, 10)}/${c.slice(5, 7)}` : c);

const textosRegla = () => sesion.datos.reglas.textos;   // la regla vigente se nombra desde la configuración

function bloque(id, encabezado, ...contenido) {
  return el("div", { class: "bloque", id }, el("h2", { class: "grupo" }, encabezado), contenido);
}

function semana(i) {
  const parte = i.alertas ? i.gestionadas / i.alertas : 0;
  return bloque("semana", "Observado esta semana",
    el("section", { class: "portada" },
      el("div", { class: "portada-texto" },
        el("p", { class: "sobre" }, "Importe esperado en mora"),
        i.importe_esperado === null
          ? el("p", {}, SIN_MONTOS)
          : el("p", { class: "enorme" }, soles(i.importe_esperado)),
        i.importe_esperado === null ? null
          : el("p", {}, `De ${soles(i.importe_programado)} programados en ${i.cuotas_ventana} cuotas. Estimación, no pérdida definitiva.`),
        el("p", {}, `${i.capacidad}.`)),
      anillo(parte, String(i.gestionadas), `de ${i.alertas} gestionados`, "sobre-color")),
    el("div", { class: "cifras" },
      cifra(String(i.alertas), "casos en bandeja", { nombreIcono: "bandeja" }),
      cifra(`${i.pct_gestionadas} %`.replace("100 %", "todas"), "gestionadas", { nombreIcono: "listo" }),
      cifra(String(i.promesas), "promesas de pago", { nombreIcono: "meta" }),
      cifra(String(i.promesas_cumplidas), "promesas cumplidas", { nombreIcono: "escudo" }),
      cifra(String(i.pagos), "pagos reportados", { nombreIcono: "dinero" }),
      cifra(String(i.pagos_confirmados), "pagos confirmados", { nombreIcono: "listo" })),
    aviso(MAYOR_RIESGO, "atencion", "alerta"));
}

function inclusion(i) {
  if (!i) {
    return bloque("inclusion", "IA que incluya",
      aviso("Faltan equidad.csv y equidad_noche.csv. Descárgalos de una versión reciente del notebook.", "info", "visita"));
  }
  return bloque("inclusion", "IA que incluya",
    tarjeta(null,
      el("p", { class: "nota" }, "Cómo trata el modelo a grupos distintos."),
      i.mensajes.map((m) => aviso(m.texto, m.alerta ? "atencion" : "exito", m.alerta ? "alerta" : "escudo")),
      i.por_noche.length ? enTabla(["Manejo nocturno", "Mora real", "Riesgo del modelo", "Alertados"],
        i.por_noche.map((f) => [f.grupo, f.mora_real, f.riesgo_medio, f.alertados]), "Ver por manejo nocturno") : null,
      i.por_antiguedad.length ? enTabla(["Contratos", "N", "Mora real", "Alertados", "Recall", "Precisión"],
        i.por_antiguedad.map((f) => [f.grupo, f.contratos, f.mora_real, f.alertados, f.recall, f.precision]), "Ver por antigüedad") : null));
}

/** 100 puntos: cuántas de cada 100 alertas terminaron en el evento. */
function cienPuntos(n) {
  return el("div", { class: "puntos", role: "img", "aria-label": `${n} de cada 100 alertas` },
    Array.from({ length: 100 }, (_, i) => el("i", { class: i < n ? "si" : null })));
}

function titulares(e) {
  const r = e.resumen;
  if (!e.roles.principal) {
    return aviso("No se reconoció el modelo principal en backtest.csv. Indícalo en config.yaml (evidencia.modelo_principal).", "atencion", "alerta");
  }
  const extra = r.extra_vs_regla;
  // Comparación honesta, lado a lado: recall medio de cada modelo en los cortes.
  const barra = e.recall.series.map((s) => {
    const validos = s.valores.filter((v) => v !== null);
    const media = validos.reduce((a, v) => a + v, 0) / (validos.length || 1);
    const rol = ["principal", "solo_pagos", "regla_simple", "pagos_gps"].find((k) => e.roles[k] === s.modelo);
    const pista = el("i", { class: rol === "principal" ? "s1" : rol === "regla_simple" ? "s3" : "s2" });
    pista.style.width = `${100 * media}%`;
    return el("li", {}, el("div", { class: "fila" }, el("b", {}, ROLES[rol] || s.modelo),
      el("span", { class: "porcentaje" }, `${Math.round(media * 100)} %`)),
    el("div", { class: "pista gruesa" }, pista), s.modelo === ROLES[rol] ? null : el("small", { class: "nota" }, s.modelo));
  });
  return el("div", { class: "dos" },
    tarjeta("De cada 100 alertas",
      r.de_cada_100 === null ? el("p", {}, "No se puede calcular con estos datos.") : [
        el("p", { class: "enorme tinta" }, `${r.de_cada_100} de 100`),
        el("p", {}, `terminaron en ${textosRegla().evento_corto} (promedio de los cortes).`),
        cienPuntos(r.de_cada_100)],
      el("p", { class: "nota" }, `Estimado con ${r.alertas_por_corte} alertas por corte.`)),
    tarjeta("Eventos captados (recall medio)",
      el("ul", { class: "comparacion" }, barra),
      extra === null || extra === undefined ? null
        : aviso(`${extra > 0 ? "+" : ""}${extra} eventos vs. la regla simple en ${r.cortes_comparados} cortes (${r.extra_por_semana > 0 ? "+" : ""}${es(r.extra_por_semana)} por corte).`,
          extra > 0 ? "exito" : "atencion", "chispa")));
}

function calibracion(filas) {
  if (!filas.length) return tarjeta("¿Los niveles se cumplen?", el("p", { class: "nota" }, "Falta calibracion.csv. Descárgalo de una versión reciente del notebook."));
  const series = [{ nombre: "Riesgo predicho", clase: "s1", valores: filas.map((f) => f.predicho) },
    { nombre: "Evento real", clase: "s2", valores: filas.map((f) => f.real) }];
  return tarjeta("¿Los niveles se cumplen?",
    leyenda(series),
    el("figure", {}, el("figcaption", {}, "Valores en porcentaje"),
      barras({ categorias: filas.map((f) => f.nivel), series, maximo: 0.95, valoresVisibles: true,
        formato: (v) => String(Math.round(v * 100)), descripcion: "Riesgo predicho y evento real por nivel, en porcentaje" })),
    enTabla(["Nivel", "Contratos", "Predicho", "Evento real"], filas.map((f) => [f.nivel, f.contratos, f.predicho_texto, f.real_texto])));
}

function recall(e) {
  const clases = ["s1", "s2", "s3"];
  const series = e.recall.series.map((s, i) => ({ nombre: s.modelo, clase: clases[i], valores: s.valores }));
  return tarjeta("Eventos captados por corte",
    el("p", { class: "nota" }, `Evento: ${textosRegla().evento}. Se mide la ${textosRegla().metrica} (${textosRegla().alertas}).`),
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
  const formato = s.son_tasas ? (v) => `${Math.round(Math.min(v, 0.95) * 100)}%` : (v) => es(Math.round(v * 10) / 10);
  const series = [{ nombre: "Modelo", clase: "s1", valores: s.modelo }, { nombre: "Al azar", clase: "s2", valores: s.azar }];
  return tarjeta("Sorpresas frente al azar",
    s.veces === null ? null : el("p", { class: "enorme tinta" }, `${es(s.veces)}×`),
    el("p", {}, `Contratos al día que luego llegaron a ${textosRegla().evento_corto}: el modelo señaló ${formato(s.total_modelo)}; al azar saldrían ${formato(s.total_azar)}.`),
    leyenda(series),
    barras({ categorias: s.cortes.map(corteCorto), series, formato, maximo: s.son_tasas ? 0.95 : null,
      descripcion: "Sorpresas detectadas por el modelo y al azar" }),
    enTabla(["Corte", "Modelo", "Al azar"], s.cortes.map((c, i) => [c, formato(s.modelo[i]), formato(s.azar[i])])));
}

/** Qué agrega el GPS (Signal Delta) y cuánta incertidumbre tiene. */
function senalDelta(filas, medida) {
  if (!filas.length) return tarjeta("Aporte del GPS (Signal Delta)", el("p", { class: "nota" }, "Falta oof_validacion.csv (cuaderno v18)."));
  const suma = (campo) => filas.reduce((a, f) => a + f[campo], 0);
  const puntos = (v) => `${v > 0 ? "+" : ""}${(v * 100).toFixed(1).replace(".", ",")} puntos`;
  const cruza = medida && medida.ic_bajo <= 0 && medida.ic_alto >= 0;
  return tarjeta("Aporte del GPS (Signal Delta)",
    el("p", { class: "enorme tinta" }, `${suma("neto") > 0 ? "+" : ""}${suma("neto")}`),
    el("p", {}, `Eventos netos entre las alertas (${textosRegla().alertas}): suma ${suma("ganadas")} y pierde ${suma("perdidas")} frente a usar solo pagos.`),
    medida ? aviso(`Diferencia de recall ${puntos(medida.delta_recall)}; intervalo 95 %: ${puntos(medida.ic_bajo)} a ${puntos(medida.ic_alto)}. ${
      cruza ? "Incluye cero: el aporte del GPS no está demostrado." : "El intervalo no incluye cero."}`, cruza ? "atencion" : "exito", cruza ? "alerta" : "listo")
      : el("p", { class: "nota" }, "Sin medida de incertidumbre."),
    tabla(["Corte", "Moras", "Suma", "Pierde", "Neto"], filas.map((f) => [corteCorto(f.corte), f.moras, f.ganadas, f.perdidas, f.neto])),
    el("p", { class: "nota" }, "Los mismos contratos aparecen en varios cortes: no son pruebas independientes ni demuestran causa."));
}

function importancia(filas) {
  return tarjeta("Qué señales pesan",
    el("p", { class: "nota" }, "Importancia relativa para el modelo. No indica causa."),
    filas.some((f) => /noct|noche|madrugada/i.test(f.variable))
      ? aviso("Manejar de noche es normal en taxistas por aplicativo: no es motivo para observar a nadie.", "info", "escudo") : null,
    el("ol", { class: "comparacion" }, filas.map((f) => {
      const pista = el("i", { class: "s1" });
      pista.style.width = `${100 * f.peso}%`;
      return el("li", {}, el("span", {}, f.variable), el("div", { class: "pista" }, pista));
    })));
}

function simulador(inicial) {
  const salida = el("div", { role: "status" });
  const campos = [["cuota_semanal", "Cuota semanal (S/)"], ["contratos", "Contratos"], ["ejecutivos", "Ejecutivos"],
    ["capacidad_diaria", "Clientes por día y persona"], ["dias_por_semana", "Días por semana"],
    ["recuperacion_adicional", "Recuperación adicional hipotética (%)"], ["costo_por_intervencion", "Costo por intervención (S/)"],
    ["terminaciones_evitadas", "Terminaciones evitadas hipotéticas"], ["valor_por_terminacion", "Valor por terminación evitada (S/)"]]
    .map(([nombre, texto]) => {
      const entrada = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal", name: nombre });
      if (inicial[nombre] !== null && inicial[nombre] !== undefined) entrada.value = inicial[nombre];
      return [nombre, texto, entrada];
    });
  const calcular = async (ev) => {
    ev.preventDefault();
    const cuerpo = Object.fromEntries(campos.filter(([, , i]) => i.value !== "").map(([n, , i]) =>
      [n, n === "recuperacion_adicional" ? Number(i.value) / 100 : Number(i.value)]));
    try {
      const r = await api("/api/simulador", { metodo: "POST", cuerpo });
      const linea = (v, texto, tono = "") => cifra(v === null ? "—" : soles(v), texto, { tono });
      salida.replaceChildren(
        el("p", {}, `Capacidad en ${r.semanas} semana(s): ${r.capacidad_del_horizonte} atenciones; alcanzan para ${r.contratos_atendibles} contratos.`),
        el("div", { class: "cifras" },
          linea(r.importe_programado, `programado (${r.cuotas_por_contrato} cuotas por contrato)`),
          linea(r.recuperacion_hipotetica, "recuperación hipotética", "marca-tono"),
          linea(r.costo_hipotetico, "costo hipotético"),
          linea(r.diferencia_recuperacion_menos_costo, "recuperación menos costo (hipótesis)"),
          linea(r.terminaciones_hipoteticas, "terminaciones evitadas (hipótesis)")),
        el("ul", {}, r.avisos.map((a) => el("li", { class: "nota" }, a))));
    } catch (e) { salida.replaceChildren(aviso(e.message, "atencion", "alerta")); }
  };
  return bloque("simulador", "Simulador económico (hipótesis, no resultados)",
    tarjeta(null,
      inicial.cuota_rango ? el("p", { class: "nota" }, `Rango habitual de cuota: S/ ${inicial.cuota_rango[0]} a ${inicial.cuota_rango[1]}.`) : null,
      el("form", { onsubmit: calcular },
        el("div", { class: "campos" }, campos.map(([, texto, entrada]) => campo(texto, entrada))),
        el("button", { type: "submit", class: "principal ancho" }, "Simular")),
      salida));
}

function aprendizaje(a) {
  return bloque("aprendizaje", "Qué intervenciones se hicieron y qué pasó",
    tarjeta(null,
      el("p", { class: "nota" }, a.nota),
      a.filas.length ? tabla(["Intervención", "Canal", "Gestiones", "Con pago confirmado", "Promesas", "Cumplidas"],
        a.filas.map((f) => [f.intervencion, f.canal, f.gestiones, f.con_pago_confirmado, f.promesas, f.promesas_cumplidas]))
        : el("p", {}, "Todavía no hay gestiones registradas.")));
}

export async function mostrar(lienzo) {
  const [p, inicial, aprendido] = await Promise.all([api("/api/panel"), api("/api/simulador"), api("/api/aprendizaje")]);
  const e = p.evidencia;
  const gerente = sesion.rol() === "gerente";
  const indice = [["evidencia", "Evidencia histórica"], ["inclusion", "IA que incluya"], ["observado", "Observado"],
    ["piloto", "Piloto"], ["simulador", "Simulación"]];
  const ir = (id) => () => lienzo.querySelector(`#${id}`)?.scrollIntoView({ block: "start", behavior: "smooth" });
  lienzo.replaceChildren(
    titulo("Impacto", "Evidencia histórica, resultados observados, objetivo del piloto y simulaciones, por separado."),
    el("div", { class: "fichas indice", role: "group", "aria-label": "Ir a una sección" },
      indice.map(([id, texto]) => el("button", { type: "button", onclick: ir(id) }, texto))),
    bloque("evidencia", "Evidencia histórica del modelo",
      sesion.datos.demo ? el("p", { class: "nota" }, "Cifras inventadas para la demostración.") : null,
      e.modelo?.declarado ? (() => { const v = validacionModelo(e.modelo);
        return aviso(`${v.texto} Algoritmo: ${e.modelo.modelo}.`, v.tono, v.tono === "atencion" ? "alerta" : "escudo"); })() : null,
      e.modelos.length ? titulares(e) : vacio("Sin datos de validación", "Importa los archivos de validación del notebook."),
      el("div", { class: "dos" }, senalDelta(e.signal_delta, e.incertidumbre_gps), calibracion(e.calibracion), recall(e),
        sorpresas(e.sorpresas), importancia(e.importancia))),
    inclusion(e.inclusion),
    el("div", { class: "bloque", id: "observado" }, semana(p.indicadores), aprendizaje(aprendido)),
    el("div", { class: "bloque", id: "piloto" }, resumenPiloto(p.piloto, gerente)),
    simulador(inicial),
  );
}
