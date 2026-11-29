import { MAYOR_RIESGO, api, avisar, chipNivel, codigo, dato, el, soles } from "./ui.js";
import { barras, enTabla, leyenda } from "./graficos.js";
import { formulario, lineaDeTiempo } from "./gestion.js";

function riesgoCaja(titulo, r) {
  return el("div", { class: "cifra" }, el("span", {}, titulo),
    r ? el("b", {}, r.texto) : el("b", {}, "Sin dato"), r ? chipNivel(r.nivel) : null);
}

function escalera(ficha) {
  const ruta = ficha.ruta;
  if (!ruta) return null;
  if (!ruta.pasos.length) return el("section", { class: "panel" }, el("h2", {}, "Ruta de rescate"), el("p", {}, ruta.texto));
  return el("section", { class: "panel" },
    el("h2", {}, "Ruta de rescate"),
    el("p", { class: "nota" }, "Riesgo estimado si se cumple cada paso. Es una estimación del modelo, no una promesa."),
    el("ol", { class: "escalera" }, ruta.pasos.map((p, i) => {
      const pista = el("i");
      pista.style.width = `${100 * p.barra}%`;
      const escalon = el("li", { class: p.es_meta ? "meta" : null },
        el("div", { class: "fila" }, el("b", {}, p.paso), el("span", {}, p.texto)),
        el("div", { class: "pista" }, pista),
        el("div", { class: "etiquetas" }, chipNivel(p.nivel), p.es_meta ? el("span", { class: "etiqueta" }, "META DE RESCATE") : null));
      escalon.style.marginLeft = `${Math.min(i, 4) * 8}px`;
      return escalon;
    })));
}

function pagos(ficha) {
  const h = ficha.historial;
  if (!h) return null;
  const categorias = h.map((c) => `N° ${c.n}`);
  const valores = h.map((c) => (c.pendiente ? c.dias_transcurridos : c.dias));
  const { dias_mora: mora, dias_evento: evento } = ficha;
  const color = (v) => (v >= evento ? "critica" : v >= mora ? "s2" : "s1");
  const texto = (c) => (c.pendiente
    ? `${c.sin_pagos ? "sin pagos" : "sin completar"}, ${c.dias_transcurridos ?? "?"} día(s) desde el vencimiento`
    : c.dias === null ? "sin dato"
      : c.adelanto ? `completada ${c.adelanto} día(s) antes` : `${c.dias} día(s) de atraso`);
  return el("section", { class: "panel" },
    el("h2", {}, `Historial de pagos (${h.length} cuotas)`),
    leyenda([{ nombre: "A tiempo", clase: "s1" }, { nombre: `En mora (1 a ${evento - 1} días)`, clase: "s2" },
      { nombre: `${evento} días o más`, clase: "critica" }]),
    el("p", { class: "nota" }, "Borde punteado: cuota sin completar (días a la fecha de corte)."),
    el("figure", {}, el("figcaption", {}, `Días de atraso por cuota (línea punteada: ${evento} días)`),
      barras({
        categorias, series: [{ nombre: "Días", clase: "s1", valores }], descripcion: "Días de atraso por cuota",
        umbral: evento, textoUmbral: String(evento), valoresVisibles: true,
        claseDe: (v, i) => (h[i].pendiente ? `${color(v)} pendiente` : color(v)),
      })),
    enTabla(["Cuota", "Vencía", "Pagos", "Situación"],
      h.map((c) => [`N° ${c.n}`, c.fecha, c.pagos, texto(c)])));
}

function trabajo(ficha) {
  const t = ficha.trabajo;
  if (!t) return null;
  const categorias = t.semanas.map((s) => (s.etiqueta || s.semana).replace(/^\S+ /, ""));
  const cambio = (v, nombre) => (v === null ? null
    : el("p", {}, el("b", {}, `${nombre}: `), v === 0 ? "igual que su promedio"
      : v === 100 ? "el doble de su promedio"
        : `${v < -95 ? "más de 95" : Math.abs(v)} % ${v > 0 ? "por encima" : "por debajo"} de su promedio`));
  const grafico = (campo, nombre) => el("figure", {}, el("figcaption", {}, `${nombre} por semana`),
    barras({ categorias, series: [{ nombre, clase: "s1", valores: t.semanas.map((s) => s[campo]) }],
      descripcion: `${nombre} por semana` }));
  return el("section", { class: "panel" },
    el("h2", {}, "Termómetro de trabajo"),
    el("p", { class: "nota" }, "Resumen semanal del vehículo. Sin ubicaciones. La última semana frente a las anteriores."),
    cambio(t.cambio_pct.km, "Kilómetros"), cambio(t.cambio_pct.horas, "Horas"),
    grafico("km", "Kilómetros"), grafico("horas", "Horas"),
    enTabla(["Semana", "Km", "Horas"], t.semanas.map((s) => [s.etiqueta || s.semana, s.km, s.horas])));
}

async function copiar(texto, caja) {
  try {
    await navigator.clipboard.writeText(texto);
    avisar("Mensaje copiado. Pégalo y revísalo antes de enviarlo.");
  } catch {
    const rango = document.createRange();
    rango.selectNodeContents(caja);
    getSelection().removeAllRanges();
    getSelection().addRange(rango);
    avisar("Copia el texto seleccionado.");
  }
}

function guion(ficha) {
  if (!ficha.guion) return null;
  const mensaje = el("blockquote", {}, ficha.guion.whatsapp);
  return el("section", { class: "panel" },
    el("h2", {}, "Guion de llamada"),
    el("ol", { class: "guion" }, ficha.guion.llamada.map((p) => el("li", {}, p))),
    el("h3", {}, "Mensaje de WhatsApp (solo para copiar)"),
    ficha.caida_sostenida ? el("p", { class: "etiqueta alerta" }, "Úsalo solo después de que un supervisor revise el caso.") : null,
    mensaje,
    el("button", { type: "button", class: "ancho", onclick: () => copiar(ficha.guion.whatsapp, mensaje) }, "Copiar"),
    el("p", { class: "nota" }, "PULSE no envía mensajes ni guarda números."));
}

export async function mostrar(lienzo, contexto) {
  const ficha = await api(`/api/clientes/${encodeURIComponent(contexto.parametro)}`);
  const registro = el("section", { class: "panel", id: "registro", hidden: true });
  const abrir = () => {
    registro.replaceChildren(el("h2", {}, "Registrar gestión"),
      formulario(ficha.ref, () => mostrar(lienzo, contexto)),
      el("button", { type: "button", class: "ancho", onclick: () => { registro.hidden = true; boton.parentElement.hidden = false; boton.focus(); } }, "Cancelar"));
    boton.parentElement.hidden = true;
    registro.hidden = false;
    registro.scrollIntoView({ block: "start" });
    registro.querySelector("button").focus({ preventScroll: true });
  };
  const boton = el("button", { type: "button", class: "principal ancho", onclick: abrir }, "Registrar gestión");

  lienzo.replaceChildren(
    el("p", {}, el("a", { class: "boton", href: "#/bandeja" }, "← Volver a la bandeja")),
    el("div", { class: "cabeza" }, el("h1", {}, codigo(ficha.id)), chipNivel(ficha.riesgo.nivel)),
    el("div", { class: "cifras" },
      riesgoCaja("Riesgo del contrato", ficha.riesgo),
      riesgoCaja(`Próxima cuota${ficha.proxima_cuota ? ` · ${ficha.proxima_cuota}` : ""}`, ficha.riesgo_proxima),
      ficha.con_montos
        ? el("div", { class: "cifra" }, el("span", {}, `Pérdida esperada (${ficha.cuotas_ventana} cuotas)`), el("b", {}, soles(ficha.perdida)))
        : el("a", { class: "cifra", href: "#/ajustes" }, el("span", {}, "Pérdida esperada"), el("span", {}, "Complete el monto para ver soles"))),
    el("p", { class: "panel destacado" }, MAYOR_RIESGO),
    ficha.caida_sostenida
      ? el("section", { class: "panel destacado" },
        el("div", { class: "etiquetas" }, el("span", { class: "etiqueta alerta" }, "Caída sostenida")),
        el("p", {}, ficha.accion_caida)) : "",
    ficha.grupo_piloto === "control"
      ? el("p", { class: "panel" }, "Piloto: grupo «Proceso actual» (recordatorio el día anterior). Sin meta de rescate ni guion.") : "",
    el("section", { class: "panel" },
      el("h2", {}, "Acción sugerida"), el("p", {}, ficha.accion),
      dato("Contactar", ficha.contactar),
      dato("Meta de rescate", ficha.meta),
      el("p", { class: "nota" }, "Es una sugerencia. La decisión la toma una persona.")),
    escalera(ficha) || "",
    el("section", { class: "panel" },
      el("h2", {}, "Motivos"),
      el("p", { class: "motivo" }, ficha.motivo_principal),
      ficha.otros_motivos.length ? el("ul", {}, ficha.otros_motivos.map((m) => el("li", {}, m))) : null),
    pagos(ficha) || "",
    trabajo(ficha) || "",
    guion(ficha) || "",
    el("section", { class: "panel" }, el("h2", {}, "Gestiones"), lineaDeTiempo(ficha.gestiones)),
    registro,
    el("div", { class: "pegado" }, boton),
  );
}
