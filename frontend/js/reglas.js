// Reglas vigentes (solo lectura), prueba de un cambio de regla (datos ficticios), montos y supuestos y reloj.
import { reloj } from "./reloj.js";
import { tabla } from "./graficos.js";
import { api, aviso, avisar, campo, cifra, el, sesion, tarjeta, titulo } from "./ui.js";

const GRUPOS = [
  ["Montos", [
    ["cuota_semanal_promedio", "Cuota semanal de referencia (S/)", "Sin este dato la app no muestra soles.", 0.01, 1],
    ["tasa_recuperacion_gestion", "Tasa de recuperación supuesta (%)", "Supuesto propio, para escenarios.", 0.1, 100],
    ["costo_por_gestion", "Costo por gestión (S/)", "Solo si se conoce.", 0.01, 1],
    ["costo_sistema", "Costo del sistema (S/)", "Solo si se conoce.", 0.01, 1],
  ]],
  ["Capacidad", [
    ["llamadas_por_dia", "Clientes por día por ejecutivo", "Máximo operativo del plan.", 1, 1],
    ["dias_por_semana", "Días de gestión por semana", "", 1, 1],
    ["gestores", "Ejecutivos (para simulaciones sin cuentas)", "", 1, 1],
  ]],
];

export function tablaReglas(r) {
  const nivel = (v) => v.toFixed(2).replace(".", ",");
  const filas = [["Identificador", r.id], ["Fecha de corte", r.fecha_corte], ["Horizonte", `${r.horizonte_dias} días`],
    ["Evento", r.textos.evento], ["Filtro de elegibilidad", r.textos.filtro],
    ["Mora operativa", `desde el día ${r.mora_operativa_desde_dia}`],
    ["Alertas", `${r.textos.porcentaje_alertas} del ranking, redondeo ${r.redondeo_top}`],
    ["Lista preventiva", `${r.top_preventivos} contratos`], ["Métrica", r.textos.metrica],
    ["Niveles", `Muy alto ≥ ${nivel(r.niveles.muy_alto)} · Alto ≥ ${nivel(r.niveles.alto)} · Medio ≥ ${nivel(r.niveles.medio)}`],
    ["Cuotas por contrato", r.cuotas_por_contrato ?? "sin exigir"],
    ["Contratos esperados", r.contratos_esperados ?? "se calcula"], ["Cortes de validación", r.cortes_validacion],
    ["Modelo", r.version_modelo], ["Cambio de regla anunciado", r.cambio_anunciado_incorporado ? "incorporado" : "no incorporado"]];
  return tarjeta("Regla vigente", el("p", { class: "nota" }, r.descripcion), tabla(["Parámetro", "Valor"], filas),
    el("p", { class: "nota" }, "Se cambia en config.yaml → reglas, volviendo a ejecutar el modelo e importando sus salidas (docs/CAMBIO_DE_REGLA.md)."));
}

async function montos() {
  const valores = await api("/api/ajustes");
  const campos = [];
  const grupos = GRUPOS.map(([nombre, lista]) => el("fieldset", {}, el("legend", {}, nombre), el("div", { class: "campos" },
    lista.map(([clave, texto, ayuda, paso, escala]) => {
      const entrada = el("input", { type: "number", step: String(paso), min: "0", inputmode: "decimal", name: clave, disabled: !valores.editable });
      entrada.value = valores[clave] === null ? "" : Math.round(valores[clave] * escala * 100) / 100;
      campos.push([clave, escala, entrada]);
      const rango = clave === "cuota_semanal_promedio" && valores.cuota_rango ? ` Rango habitual: S/ ${valores.cuota_rango[0]} a ${valores.cuota_rango[1]}.` : "";
      return campo(texto, entrada, `${ayuda}${rango}`);
    }))));
  const error = el("p", { class: "aviso atencion", role: "alert", hidden: true });
  return tarjeta("Montos y supuestos",
    el("p", { class: "nota" }, "La app no inventa cifras. Se guardan solo en la base local."),
    el("form", { onsubmit: async (ev) => {
      ev.preventDefault();
      error.hidden = true;
      const cuerpo = Object.fromEntries(campos.map(([clave, escala, entrada]) => [clave,
        entrada.value === "" ? null : Number(entrada.value) / escala]));
      try {
        await api("/api/ajustes", { metodo: "PUT", cuerpo });
        avisar("Ajustes guardados.");
      } catch (e) { error.textContent = e.message; error.hidden = false; }
    } }, grupos, error, valores.editable ? el("button", { type: "submit", class: "principal grande ancho" }, "Guardar cambios")
      : aviso("Solo gerencia puede cambiarlos.", "info", "escudo")));
}

const porciento = (v) => `${(100 * v).toFixed(1).replace(".", ",")} %`;

function resultadoPrueba(d) {
  const fila = (texto, formato) => [texto, formato(d.base), formato(d.nueva)];
  const comparacion = tabla(["", "Vigente", d.nueva.id], [
    fila("Evento", (r) => r.textos.evento),
    fila("Filtro", (r) => r.textos.filtro),
    fila("Contratos", (r) => r.filas),
    fila("Alertas", (r) => `${r.alertas} (${r.textos.porcentaje_alertas})`),
    fila("Eventos", (r) => porciento(r.tasa_eventos)),
    fila("Recall", (r) => porciento(r.recall)),
    fila("Regla simple", (r) => porciento(r.recall_regla_simple)),
  ]);
  comparacion.classList.add("comparar");
  return [
    el("div", { class: "cifras" },
      cifra(String(d.entran), "alertas que entran", { tono: "marca-tono" }),
      cifra(String(d.salen), "alertas que salen"),
      cifra(String(d.se_mantienen), "se mantienen"),
      cifra(porciento(d.nueva.tasa_eventos), `nueva tasa de eventos (antes ${porciento(d.base.tasa_eventos)})`)),
    comparacion,
    el("p", { class: "nota" }, "Eventos: parte de los contratos con evento en la validación. Recall: parte de ellos que queda entre las alertas, del modelo y de la regla simple."),
    d.nueva.regla_simple_gana
      ? aviso("Con esta regla, la regla simple iguala o supera al modelo: habría que revisarlo antes de usarlo.", "atencion", "alerta")
      : null,
    el("p", { class: "nota" }, `${d.nota} Recalculado en ${d.segundos} s.`),
  ].filter(Boolean);
}

async function pruebaDeRegla() {
  const { presets } = await api("/api/reglas/presets");
  const selector = el("select", { name: "regla" }, presets.map((p) => el("option", { value: p.id }, p.id)));
  const detalle = el("p", { class: "nota" });
  const describir = () => {
    const p = presets.find((x) => x.id === selector.value);
    detalle.textContent = p ? `${p.descripcion} Evento: ${p.evento}. Alertas: ${p.alertas}.` : "";
  };
  selector.addEventListener("change", describir);
  describir();
  const salida = el("div", { role: "status", "aria-live": "polite" });
  const boton = el("button", { type: "submit", class: "principal ancho" }, "Recalcular el ranking");
  return tarjeta("Probar un cambio de regla (datos ficticios)",
    el("p", { class: "nota" }, "Ejecuta el modelo con la regla vigente y con la elegida sobre los mismos datos ficticios. No cambia la regla ni la base."),
    el("form", { onsubmit: async (ev) => {
      ev.preventDefault();
      boton.disabled = true;
      salida.replaceChildren(el("p", {}, "Recalculando… puede tardar cerca de un minuto."));
      try {
        salida.replaceChildren(...resultadoPrueba(await api("/api/reglas/simular", { metodo: "POST", cuerpo: { regla: selector.value } })));
      } catch (e) {
        salida.replaceChildren(aviso(e.message, "atencion", "alerta"));
      } finally { boton.disabled = false; }
    } }, campo("Cambio de regla", selector), detalle, boton),
    salida);
}

export async function mostrar(lienzo, contexto) {
  // Gerencia ve además políticas y supuestos; administración, la regla, la prueba y el reloj.
  const gerencia = sesion.puede("impacto.ver") ? await api("/api/gerencia") : null;
  const partes = [
    titulo("Reglas y supuestos", "Qué reglas rigen hoy y con qué supuestos se calculan los importes."),
    tablaReglas(sesion.datos.reglas),
    sesion.datos.demo && sesion.puede("reglas.simular") ? await pruebaDeRegla() : null,
    gerencia ? tarjeta("Políticas de cobranza", tabla(["Código", "Acción", "Supervisión", "Condición de uso"],
      gerencia.politicas.map((p) => [p.politica, p.nombre, p.supervisor ? "Sí" : "No", p.texto]))) : null,
    sesion.puede("negocio.editar") ? await montos() : null,
    sesion.puede("reloj.cambiar") ? reloj(() => mostrar(lienzo, contexto)) : null,
  ];
  lienzo.replaceChildren(...partes.filter(Boolean));
}
