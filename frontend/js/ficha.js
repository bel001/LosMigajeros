// Ficha del cliente: lo esencial arriba, el detalle en pestañas y la acción siempre a mano.
import * as cola from "./cola.js";
import { barras, enTabla, leyenda } from "./graficos.js";
import { formulario, lineaDeTiempo } from "./gestion.js";
import { icono } from "./iconos.js";
import { MAYOR_RIESGO, anillo, api, aviso, avisar, chipNivel, claseNivel, codigo, dato, el, etiqueta, soles, tarjeta } from "./ui.js";

const PESTANAS = [["resumen", "Resumen"], ["guion", "Guion"], ["historial", "Historial"], ["gestiones", "Gestiones"]];
const VOLVER = { hoy: "Hoy", bandeja: "Bandeja", plan: "Plan" };
let activa = { ref: null, pestana: "resumen" };

function navegacion(ficha) {
  const p = cola.posicion(ficha.ref);
  const desde = cola.origen();
  const paso = (ref, texto, nombre) => el(ref === null ? "button" : "a", {
    class: "boton redondo", href: ref === null ? null : `#/ficha/${ref}`, disabled: ref === null, type: ref === null ? "button" : null,
    "aria-label": texto,
  }, icono(nombre));
  return el("div", { class: "navegacion" },
    el("a", { class: "enlace", href: `#/${desde}` }, icono("atras"), VOLVER[desde] || "Volver"),
    p ? el("div", { class: "paso" }, paso(p.anterior, "Caso anterior", "atras"),
      el("span", {}, `${p.numero} de ${p.total}`), paso(p.siguiente, "Caso siguiente", "adelante")) : null);
}

function portada(ficha) {
  const r = ficha.riesgo, proxima = ficha.riesgo_proxima;
  return el("section", { class: `heroe borde-${claseNivel(r.nivel)}` },
    el("div", { class: "heroe-cabeza" },
      r.texto.startsWith("más de ")
        ? anillo(r.barra, r.texto.replace("más de ", ""), "riesgo: más de", `encima tono-${claseNivel(r.nivel)}`)
        : anillo(r.barra, r.texto, "riesgo", `tono-${claseNivel(r.nivel)}`),
      el("div", {},
        el("h1", {}, codigo(ficha.id)),
        el("div", { class: "etiquetas" }, chipNivel(r.nivel),
          ficha.caida_sostenida ? etiqueta("Caída sostenida", "peligro", "bajada") : null,
          ficha.grupo_piloto === "control" ? etiqueta("Piloto: proceso actual", "", "piloto") : null),
        dato("reloj", "Contactar", ficha.contactar))),
    el("dl", { class: "mini" },
      el("div", {}, el("dt", {}, `Próxima cuota${ficha.proxima_cuota ? ` · ${ficha.proxima_cuota}` : ""}`),
        el("dd", {}, proxima ? `${proxima.texto} · ${proxima.nivel}` : "Sin dato")),
      el("div", {}, el("dt", {}, `Pérdida esperada (${ficha.cuotas_ventana} cuotas)`),
        el("dd", {}, ficha.con_montos ? soles(ficha.perdida) : el("a", { href: "#/ajustes" }, "Complete el monto para ver soles")))));
}

function accion(ficha) {
  return el("section", { class: "accion" },
    el("i", { class: "sello" }, icono(ficha.caida_sostenida ? "escudo" : "chispa")),
    el("div", {},
      el("h2", {}, "Acción sugerida"),
      el("p", {}, ficha.accion),
      ficha.accion_caida ? el("p", { class: "fuerte" }, ficha.accion_caida) : null,
      dato("meta", "Meta de rescate", ficha.meta),
      el("p", { class: "nota" }, "Es una sugerencia. La decisión la toma una persona.")));
}

function escalera(ficha) {
  const ruta = ficha.ruta;
  if (!ruta) return null;
  if (!ruta.pasos.length) return tarjeta("Ruta de rescate", el("p", {}, ruta.texto));
  return tarjeta("Ruta de rescate",
    el("p", { class: "nota" }, "Riesgo estimado si se cumple cada paso. Es una estimación del modelo, no una promesa."),
    el("ol", { class: "escalera" }, ruta.pasos.map((p) => {
      const pista = el("i");
      pista.style.width = `${100 * p.barra}%`;
      return el("li", { class: `tono-${claseNivel(p.nivel)}${p.es_meta ? " meta" : ""}` },
        el("span", { class: "punto", "aria-hidden": "true" }, p.es_meta ? icono("meta") : null),
        el("div", {},
          el("div", { class: "fila" }, el("b", {}, p.paso), el("span", { class: "porcentaje" }, p.texto)),
          el("div", { class: "pista" }, pista),
          el("div", { class: "etiquetas" }, chipNivel(p.nivel), p.es_meta ? etiqueta("META DE RESCATE", "marca-tono") : null)));
    })));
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
    return [aviso("Piloto: grupo «Proceso actual» (recordatorio el día anterior). Este caso se gestiona sin meta de rescate ni guion.", "info", "piloto")];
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
  const texto = (c) => (c.pendiente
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
    barras({ categorias, series: [{ nombre, clase: "s1", valores: t.semanas.map((s) => s[campo]) }], descripcion: `${nombre} por semana` }));
  return tarjeta("Termómetro de trabajo",
    el("p", { class: "nota" }, "Resumen semanal del vehículo, sin ubicaciones. La última semana frente a las anteriores."),
    el("div", { class: "cifras" }, cambio(t.cambio_pct.km, "Kilómetros"), cambio(t.cambio_pct.horas, "Horas")),
    grafico("km", "Kilómetros"), grafico("horas", "Horas"),
    enTabla(["Semana", "Km", "Horas"], t.semanas.map((s) => [s.etiqueta || s.semana, s.km, s.horas])));
}

function hoja(ficha, alCerrar) {
  const siguiente = cola.posicion(ficha.ref)?.siguiente ?? null;
  const cuerpo = el("div");
  const dialogo = el("dialog", { class: "hoja", "aria-labelledby": "hoja-titulo" },
    el("div", { class: "hoja-cabeza" }, el("h2", { id: "hoja-titulo" }, "Registrar gestión"),
      el("button", { type: "button", class: "redondo", "aria-label": "Cerrar", onclick: () => dialogo.close() }, icono("cerrar"))),
    cuerpo);
  let guardada = false;
  cuerpo.append(formulario(ficha.ref, () => {
    guardada = true;
    cuerpo.replaceChildren(el("div", { class: "exito-grande" },
      el("i", { class: "sello grande" }, icono("listo")),
      el("h3", {}, "Gestión registrada"),
      el("p", { class: "nota" }, "Gracias. Esto ayuda a saber qué acción funciona con cada cliente."),
      siguiente === null ? el("a", { class: "boton principal grande ancho", href: "#/hoy" }, "Volver a Hoy")
        : el("a", { class: "boton principal grande ancho", href: `#/ficha/${siguiente}` }, "Siguiente caso", icono("adelante")),
      el("button", { type: "button", class: "ancho", onclick: () => dialogo.close() }, "Quedarme en esta ficha")));
    cuerpo.querySelector("a").focus();
  }));
  dialogo.addEventListener("close", () => { dialogo.remove(); if (guardada) alCerrar(); });
  return dialogo;
}

export async function mostrar(lienzo, contexto) {
  const ficha = await api(`/api/clientes/${encodeURIComponent(contexto.parametro)}`);
  if (activa.ref !== ficha.ref) activa = { ref: ficha.ref, pestana: "resumen" };

  const contenido = {
    resumen: [escalera(ficha), motivos(ficha), aviso(MAYOR_RIESGO, "atencion", "alerta")],
    guion: guion(ficha),
    historial: [pagos(ficha), trabajo(ficha), ficha.historial || ficha.trabajo ? null
      : aviso("Importa el Excel de cuotas y pagos para ver el historial.", "info", "plan")],
    gestiones: [tarjeta("Gestiones", lineaDeTiempo(ficha.gestiones))],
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

  const registrar = () => {
    const dialogo = hoja(ficha, () => { if (location.hash === `#/ficha/${ficha.ref}`) mostrar(lienzo, contexto); });
    document.body.append(dialogo);
    dialogo.showModal();
  };

  const pestanas = el("div", { class: "pestanas", role: "tablist", "aria-label": "Detalle del caso" }, botones);
  lienzo.replaceChildren(
    el("div", { class: "ficha" },
      navegacion(ficha),
      el("div", { class: "columna" }, portada(ficha), accion(ficha)),
      el("div", { class: "columna" }, pestanas, panel)),
    el("div", { class: "barra-accion" },
      ficha.guion ? el("button", { type: "button", onclick: () => { elegir("guion"); pestanas.scrollIntoView({ block: "start" }); } },
        icono("llamada"), "Guion") : null,
      el("button", { type: "button", class: "principal", onclick: registrar }, icono("mas"), "Registrar gestión")),
  );
  elegir(activa.pestana);
}
