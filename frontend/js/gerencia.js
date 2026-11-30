// Inteligencia de cartera (gerencia): solo cifras agregadas, separando observado, estimado y no disponible.
import { tabla } from "./graficos.js";
import { icono } from "./iconos.js";
import { api, aviso, chipNivel, cifra, el, soles, tarjeta, titulo } from "./ui.js";

const SIN = "Falta la cuota de referencia";

function barras(lista) {
  const maximo = Math.max(1, ...lista.map(([, n]) => n));
  return el("ul", { class: "comparacion" }, lista.map(([nombre, n]) => {
    const pista = el("i", { class: "s1" });
    pista.style.width = `${(100 * n) / maximo}%`;
    return el("li", {}, el("div", { class: "fila" }, typeof nombre === "string" ? el("span", {}, nombre) : nombre, el("b", {}, String(n))),
      el("div", { class: "pista" }, pista));
  }));
}

export async function mostrar(lienzo) {
  const g = await api("/api/gerencia");
  const m = g.importes, o = g.observado_al_corte;
  const importe = (v) => (v === null ? "—" : soles(v));
  const fila = (concepto, valor, clase) => [concepto, importe(valor), el("span", { class: `etiqueta ${clase[1]}` }, clase[0])];
  const OBSERVADO = ["Observado", "exito"], ESTIMADO = ["Estimado por el modelo", "marca-tono"], PROGRAMADO = ["Programado", ""];

  lienzo.replaceChildren(
    titulo("Inteligencia de cartera", `${g.cartera.evaluados} contratos evaluados · corte ${g.reglas.fecha_corte}`),
    el("div", { class: "cifras" },
      cifra(String(g.cartera.alertas_oficiales), "alertas oficiales"),
      cifra(String(g.cartera.preventivos), "preventivos (comparten capacidad)"),
      cifra(String(g.continuidad.casos), "con deterioro sostenido", { tono: "alerta" }),
      cifra(o ? String(o.con_cuota_sin_completar_larga) : "—", o ? `con cuota impaga de ${o.dias}+ días al corte` : "sin historial", { tono: "peligro" })),
    el("div", { class: "dos" },
      tarjeta("Distribución del riesgo", barras(g.cartera.por_nivel.map((n) => [chipNivel(n.nivel), n.contratos])),
        el("p", { class: "nota" }, "Probabilidad del modelo para la ventana. No es mora observada.")),
      tarjeta("Continuidad contractual", barras(Object.entries(g.continuidad.por_urgencia).map(([u, n]) => [`Urgencia ${u.toLowerCase()}`, n])),
        el("p", { class: "nota" }, g.continuidad.nota))),
    tarjeta("Exposición y resultados",
      m.con_montos ? null : aviso(`${SIN}: escríbela en Reglas para ver soles.`, "atencion", "alerta"),
      tabla(["Concepto", "Importe", "Tipo"], [
        fila(`Programado en la ventana (${m.cuotas_programadas} cuotas)`, m.programado, PROGRAMADO),
        fila("Pendiente al corte (cuotas sin completar)", m.pendiente_al_corte, OBSERVADO),
        fila("Esperado en mora en la ventana", m.esperado_en_mora, ESTIMADO),
        fila("Pagos confirmados", m.pagos_confirmados, OBSERVADO),
        fila("Pagos reportados sin confirmar", m.pagos_por_confirmar, ["Por confirmar", "alerta"]),
        fila("Promesas registradas (no son pagos)", m.promesas, ["Compromiso", ""]),
        fila(`Costo conocido de ${m.gestiones} gestiones`, m.costo_gestiones, ["Supuesto de costo", ""]),
      ]),
      el("p", { class: "nota" }, `Pagos confirmados sin monto: ${m.pagos_sin_monto}. No disponible: pérdida por terminación anticipada (no hay datos).`),
      el("a", { class: "enlace", href: "#/impacto" }, "Evidencia del modelo y simulador", icono("adelante"))),
    tarjeta("Rendimiento por equipo",
      tabla(["Equipo", "Casos", "Con gestión", "Gestiones", "Pagos confirmados", "Soles confirmados", "Promesas cumplidas"],
        g.equipos.map((e) => [e.equipo, e.casos, e.con_gestion, e.gestiones, e.pagos_confirmados, importe(e.soles_confirmados), `${e.promesas_cumplidas}/${e.promesas_resueltas}`])),
      el("p", { class: "nota" }, "Descriptivo: los equipos no reciben carteras equivalentes por diseño.")),
  );
}
