"use strict";
/* Consume la API local. Todo el texto se inserta con textContent (nunca innerHTML). */

const NOMBRES = { pagos: "Solo pagos", gps: "Solo GPS", pagos_gps: "Pagos + GPS", reglas: "Reglas simples" };
const ORDEN = ["pagos_gps", "pagos", "gps", "reglas"];
const NIVELES = { alto: "Alto", medio: "Medio", bajo: "Bajo" };
const $ = (id) => document.getElementById(id);

function el(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(atributos)) {
    if (k.startsWith("on")) nodo.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) nodo.setAttribute(k, v);
  }
  nodo.append(...hijos.filter((h) => h !== null && h !== undefined));
  return nodo;
}

function svg(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElementNS("http://www.w3.org/2000/svg", etiqueta);
  for (const [k, v] of Object.entries(atributos)) nodo.setAttribute(k, v);
  nodo.append(...hijos);
  return nodo;
}

async function api(ruta) {
  try {
    const respuesta = await fetch(ruta);
    if (respuesta.ok) return await respuesta.json();
  } catch (_) {
    // Si la API falla, intentar fallback estático
  }
  const estaticoMap = {
    "/api/resumen": "data/resumen.json",
    "/api/metricas": "data/metricas.json",
    "/api/alertas": "data/alertas.json",
  };
  const baseRuta = ruta.split("?")[0];
  if (estaticoMap[baseRuta]) {
    try {
      const respEst = await fetch(estaticoMap[baseRuta]);
      if (respEst.ok) return await respEst.json();
    } catch (_) {}
  }
  throw new Error(`Error al consultar ${ruta}`);
}

function mostrarError(error) {
  $("error").textContent = error.message;
  $("error").hidden = false;
}

const pct = (v, d = 0) => (v === null || v === undefined ? "—" : `${(100 * v).toFixed(d)} %`);
const conSigno = (v) => `${v > 0 ? "+" : ""}${v.toFixed(1)}`;

function pintarContexto(meta) {
  if (meta.origen_datos === "sintetico") {
    $("aviso-datos").textContent =
      "DATOS SINTÉTICOS: sirven para probar la solución. Estos resultados no son evidencia sobre la cartera real.";
    $("aviso-datos").hidden = false;
  }
  $("definicion").textContent =
    `Atraso nuevo: no tener ${meta.umbral_dias_atraso} o más días de atraso al corte y llegar a tenerlos en las ` +
    `${meta.horizonte_semanas} semanas siguientes. Corte: ${meta.fecha_corte}.`;
}

const riesgo = (nivel) => el("span", { class: `riesgo ${nivel}` }, el("i", { "aria-hidden": "true" }), NIVELES[nivel]);
const cifra = (valor, texto) => el("div", { class: "cifra" }, el("b", {}, valor), el("span", {}, texto));
const fila = (celdas, tipo = "td", clase = null) =>
  el("tr", { class: clase }, ...celdas.map((c) => (c instanceof HTMLTableCellElement ? c : el(tipo, {}, c))));
const num = (contenido, tipo = "td") => el(tipo, { class: "num" }, contenido);

// El ancho del dibujo sigue al de la pantalla para que el texto siga legible en el móvil.
const anchoGrafico = () => Math.max(290, Math.min(640, window.innerWidth - 80));

function graficoIntervalo(c) {
  const ancho = anchoGrafico(), alto = 80, margen = 30;
  const min = Math.min(-10, Math.floor(c.ic_bajo_pp / 10) * 10);
  const max = Math.max(10, Math.ceil(c.ic_alto_pp / 10) * 10);
  const x = (v) => margen + ((v - min) / (max - min)) * (ancho - 2 * margen);
  const paso = (max - min) > 60 ? 20 : 10;
  const grafico = svg("svg", {
    viewBox: `0 0 ${ancho} ${alto}`, role: "img",
    "aria-label": `Diferencia ${conSigno(c.diferencia_pp)} puntos, intervalo de ${conSigno(c.ic_bajo_pp)} a ${conSigno(c.ic_alto_pp)}`,
  });
  grafico.append(svg("line", { class: "eje", x1: margen, x2: ancho - margen, y1: 52, y2: 52 }));
  for (let v = Math.ceil(min / paso) * paso; v <= max; v += paso) {
    grafico.append(svg("text", { x: x(v), y: 70, "text-anchor": "middle" }, String(v)));
  }
  grafico.append(
    svg("line", { class: "cero", x1: x(0), x2: x(0), y1: 8, y2: 52 }),
    svg("line", { class: "intervalo", x1: x(c.ic_bajo_pp), x2: x(c.ic_alto_pp), y1: 32, y2: 32 }),
    svg("circle", { class: "marca", cx: x(c.diferencia_pp), cy: 32, r: 7 }),
    svg("text", { x: Math.min(Math.max(x(c.diferencia_pp), 90), ancho - 90), y: 16, "text-anchor": "middle" },
      `${conSigno(c.diferencia_pp)} pp [${conSigno(c.ic_bajo_pp)} ; ${conSigno(c.ic_alto_pp)}]`),
  );
  return grafico;
}

function pintarComparacion(c) {
  $("veredicto").textContent = c.texto;
  $("grafico-intervalo").replaceChildren(graficoIntervalo(c));
}

/* ------------------------------------------------------------------ página de resumen */
async function iniciarInicio() {
  const [resumen, metricas] = await Promise.all([api("/api/resumen"), api("/api/metricas")]);
  const { meta, comparacion, evidencia, universo, por_riesgo } = resumen;
  pintarContexto(meta);
  pintarComparacion(comparacion);

  const tabla = $("tabla-evidencia");
  if (!evidencia.length) {
    tabla.replaceChildren(el("caption", {}, "No hay grupos suficientemente grandes para publicar agregados."));
  } else {
    tabla.replaceChildren(
      el("thead", {}, fila([el("th", {}, "Señal"), num("Antes de un atraso nuevo", "th"), num("Resto de casos", "th"),
        num("Intervalo de la diferencia", "th")], "th")),
      el("tbody", {}, ...evidencia.map((e) => fila([
        e.senal,
        num(`${e.pct_con_atraso_nuevo.toFixed(0)} %`),
        num(`${e.pct_sin_atraso_nuevo.toFixed(0)} %`),
        num(`${conSigno(e.ic_bajo_pp)} a ${conSigno(e.ic_alto_pp)} pp`),
      ]))),
    );
  }

  const de = (modelo) => metricas.modelos.find(
    (m) => m.modelo === modelo && (m.algoritmo === meta.algoritmo_principal || m.algoritmo === "reglas"));
  const top = Math.round(100 * meta.pct_top);
  $("cifras").replaceChildren(
    ...ORDEN.map((m) => cifra(pct(de(m).recall_media),
      `${NOMBRES[m]}: atrasos nuevos dentro del ${top} % de mayor riesgo (± ${(100 * de(m).recall_std).toFixed(0)})`)),
    cifra(`${top} %`, "referencia: elegir contratos al azar"),
  );
  $("impacto").textContent =
    `En la validación, de cada 100 atrasos nuevos la lista del ${top} % habría incluido en promedio ` +
    `${Math.round(100 * de("pagos_gps").recall_media)} con pagos + GPS y ${Math.round(100 * de("pagos").recall_media)} ` +
    `solo con pagos. Esta semana eso significa revisar ${por_riesgo.alto || 0} de ${universo.evaluados} contratos evaluados.`;
}

/* ------------------------------------------------------------------ tablero */
let alertasCargadas = [];
let pedido = 0;
let mapaInstancia = null;
let marcadoresCapa = null;
let mapaModalInstancia = null;

function capasOsm(mapa) {
  return L.tileLayer("/api/tiles/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>',
    maxZoom: 18,
    updateWhenIdle: true,
    keepBuffer: 2,
  }).addTo(mapa);
}

function renderizarMapa(alertas) {
  const contenedor = $("vista-mapa-contenedor");
  if (!contenedor || typeof L === "undefined") return;

  if (!mapaInstancia) {
    mapaInstancia = L.map("vista-mapa-contenedor").setView([-12.0464, -77.0428], 12);
    capasOsm(mapaInstancia);
    marcadoresCapa = L.layerGroup().addTo(mapaInstancia);
  }

  marcadoresCapa.clearLayers();
  const validas = alertas.filter((a) => a.lat && a.lon);

  validas.forEach((a) => {
    const color = a.nivel_riesgo === "alto" ? "#ef4444" : (a.nivel_riesgo === "medio" ? "#f59e0b" : "#10b981");
    const circulo = L.circleMarker([a.lat, a.lon], {
      radius: a.nivel_riesgo === "alto" ? 8 : 6,
      fillColor: color,
      color: "#ffffff",
      weight: 1.5,
      opacity: 1,
      fillOpacity: 0.85,
    });

    const popupHtml = `
      <div style="font-family: inherit; font-size: 13px;">
        <strong style="color: #0f172a; font-size: 14px;">${a.contrato_id}</strong>
        <span style="display:inline-block; margin-left: 6px; padding: 1px 6px; border-radius: 99px; font-size: 11px; font-weight: 600; background: ${color}22; color: ${color};">${NIVELES[a.nivel_riesgo]}</span>
        <div style="color: #64748b; margin-top: 4px;">${a.segmento_nombre || ""}</div>
        <p style="margin: 6px 0; font-size: 12px; line-height: 1.4;">${a.motivo.slice(0, 110)}...</p>
        <button type="button" style="background:#2563eb; color:#fff; border:0; padding:4px 8px; border-radius:4px; cursor:pointer; font-size:12px; font-weight:600;" onclick="window.abrirDetalleGlobal('${a.contrato_id}')">Ver detalle</button>
      </div>
    `;
    circulo.bindPopup(popupHtml);
    marcadoresCapa.addLayer(circulo);
  });

  if (validas.length > 0) {
    const grupo = new L.featureGroup(marcadoresCapa.getLayers());
    mapaInstancia.fitBounds(grupo.getBounds().pad(0.1));
  }
}

window.abrirDetalleGlobal = (id) => {
  abrirDetalle(id).catch(mostrarError);
};

function pintarLista(meta) {
  const buscado = $("filtros").elements.buscar.value.trim().toLowerCase();
  const visibles = alertasCargadas.filter((a) => a.contrato_id.toLowerCase().includes(buscado));
  $("conteo").textContent = `${visibles.length} contrato(s)`;
  $("lista").replaceChildren(...visibles.map((a) => el("tr", {},
    el("td", {}, el("b", {}, a.prioridad), el("span", { class: "etiqueta" }, `puesto ${a.posicion}`)),
    el("td", {},
      el("button", { type: "button", class: "enlace", "aria-label": `Ver detalle del contrato ${a.contrato_id}`,
        onclick: () => abrirDetalle(a.contrato_id).catch(mostrarError) }, a.contrato_id),
      el("span", { class: "etiqueta" }, `Producto ${a.producto}`)),
    el("td", {}, riesgo(a.nivel_riesgo), a.segmento_nombre ? el("span", { class: "etiqueta" }, a.segmento_nombre) : null),
    el("td", {}, a.motivo),
    el("td", {}, a.accion, el("br"), el("span", { class: "revision" }, meta.leyenda_revision)),
  )));
  if (!visibles.length) {
    $("lista").append(el("tr", {}, el("td", { colspan: 5 }, "No hay contratos con estos filtros.")));
  }
}

async function cargarAlertas() {
  const f = $("filtros").elements;
  const consulta = new URLSearchParams();
  if (f.riesgo.value) consulta.set("riesgo", f.riesgo.value);
  if (f.segmento.value) consulta.set("segmento", f.segmento.value);
  const turno = ++pedido;
  const datos = await api(`/api/alertas?${consulta}`);
  if (turno !== pedido) return; // llegó una respuesta antigua
  alertasCargadas = datos.alertas;
  pintarLista(datos.meta);
  renderizarMapa(datos.alertas);
}

function mostrarGlobo(evento, texto) {
  const globo = $("globo");
  // Dentro del diálogo, para que quede por encima de él.
  if (globo.parentElement !== $("detalle")) $("detalle").append(globo);
  globo.textContent = texto;
  globo.hidden = false;
  globo.style.left = `${Math.min(evento.clientX + 12, window.innerWidth - 230)}px`;
  globo.style.top = `${evento.clientY + 12}px`;
}

function graficoSemanal(semanas, { valor, texto, umbral = null, descripcion }) {
  const ancho = anchoGrafico(), alto = 150, izq = 36, base = 125;
  const maximo = Math.max(umbral ? umbral * 1.3 : 1, ...semanas.map((s) => valor(s) ?? 0));
  const paso = (ancho - izq) / semanas.length;
  const y = (v) => base - (v / maximo) * (base - 15);
  const grafico = svg("svg", { viewBox: `0 0 ${ancho} ${alto}`, role: "img", "aria-label": descripcion });
  grafico.append(
    svg("line", { class: "eje", x1: izq, x2: ancho, y1: base, y2: base }),
    svg("text", { x: izq - 6, y: y(maximo) + 4, "text-anchor": "end" }, String(Math.round(maximo))),
    svg("text", { x: izq - 6, y: base + 4, "text-anchor": "end" }, "0"),
  );
  semanas.forEach((s, i) => {
    const v = valor(s);
    const x = izq + i * paso + paso * 0.2, w = paso * 0.6;
    if (v === null || v === undefined) {
      // Sin dato: trama y rótulo, nunca una barra en cero.
      for (let k = 0; k < 4; k += 1) {
        grafico.append(svg("line", { class: "trama", x1: x, x2: x + w, y1: base - 6 - k * 9, y2: base - 14 - k * 9 }));
      }
      grafico.append(svg("text", { x: x + w / 2, y: base - 44, "text-anchor": "middle" }, "s/d"));
    } else if (v === 0) {
      grafico.append(svg("text", { x: x + w / 2, y: base - 5, "text-anchor": "middle" }, "0"));
    } else if (v > 0) {
      const altura = base - y(v), r = Math.min(4, altura);
      grafico.append(svg("path", {
        class: umbral && v >= umbral ? "marca critica" : "marca",
        d: `M${x} ${base}v${-(altura - r)}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}v${altura - r}z`,
      }));
    }
    if (i % 2 === (semanas.length - 1) % 2) {
      grafico.append(svg("text", { x: x + w / 2, y: base + 18, "text-anchor": "middle" }, s.semana.slice(5)));
    }
    const zona = svg("rect", { class: "zona", x: izq + i * paso, y: 0, width: paso, height: base });
    zona.addEventListener("pointermove", (e) => mostrarGlobo(e, `Semana del ${s.semana}: ${texto(s)}`));
    zona.addEventListener("pointerleave", () => { $("globo").hidden = true; });
    grafico.append(zona);
  });
  if (umbral) {
    grafico.append(
      svg("line", { class: "umbral", x1: izq, x2: ancho, y1: y(umbral), y2: y(umbral) }),
      svg("text", { x: ancho, y: y(umbral) - 4, "text-anchor": "end" }, `umbral ${umbral} días`),
    );
  }
  return grafico;
}

async function abrirDetalle(id) {
  const { meta, alerta, historial } = await api(`/api/contrato/${encodeURIComponent(id)}`);
  // Con muy pocos días con datos el promedio engaña: la semana se muestra como "sin dato".
  const kmFiable = (s) => (s.dias_con_datos >= meta.min_dias_validos ? s.km_dia : null);
  const km = (s) => (kmFiable(s) === null ? `sin dato suficiente (${s.dias_sin_senal ?? 0} día(s) sin señal)`
    : `${s.km_dia.toFixed(0)} km por día con datos; ${s.dias_sin_senal} día(s) sin señal`);
  const atraso = (s) => (s.dias_atraso === null ? "sin medición" : `${s.dias_atraso} día(s) de atraso`);

  $("detalle-titulo").textContent = `Contrato ${alerta.contrato_id}`;
  $("detalle-cuerpo").replaceChildren(
    el("p", {}, riesgo(alerta.nivel_riesgo),
      ` · ${alerta.prioridad}, puesto ${alerta.posicion} · Producto ${alerta.producto}` +
      (alerta.segmento_nombre ? ` · ${alerta.segmento_nombre}` : "")),
    el("h3", {}, "Por qué aparece"),
    el("ul", {}, ...alerta.factores.map((f) => el("li", {}, f.texto))),
    el("p", { class: "nota" }, "Son asociaciones del modelo sobre el vehículo y el contrato, no causas ni juicios sobre la persona."),
    el("div", { class: "accion-caja" }, el("b", {}, "Acción sugerida: "), alerta.accion, el("br"),
      el("span", { class: "revision" }, meta.leyenda_revision)),
    el("figure", {}, el("figcaption", {}, "Kilómetros promedio por día con datos (s/d = sin dato, no es cero)"),
      graficoSemanal(historial, { valor: kmFiable, texto: km, descripcion: "Kilómetros por día, por semana" })),
    el("figure", {}, el("figcaption", {}, "Días de atraso medidos cada semana"),
      graficoSemanal(historial, { valor: (s) => s.dias_atraso, texto: atraso, umbral: meta.umbral_dias_atraso,
        descripcion: "Días de atraso por semana" })),
    el("h3", {}, "Última zona detectada"),
    el("div", { class: "mapa-modal", id: "mapa-detalle-modal" }),
    el("details", {}, el("summary", {}, "Ver los datos en tabla"),
      el("div", { class: "tabla-marco" }, el("table", {},
        el("thead", {}, fila(["Semana", "Km/día", "Días sin señal", "Días de atraso"], "th")),
        el("tbody", {}, ...historial.map((s) => fila([
          s.semana, kmFiable(s) === null ? "sin dato" : s.km_dia.toFixed(0),
          String(s.dias_sin_senal ?? "—"), s.dias_atraso === null ? "—" : String(s.dias_atraso)])))))),
  );
  $("detalle").showModal();
  if (alerta.lat && alerta.lon && typeof L !== "undefined") {
    setTimeout(() => {
      if (mapaModalInstancia) {
        mapaModalInstancia.remove();
        mapaModalInstancia = null;
      }
      mapaModalInstancia = L.map("mapa-detalle-modal").setView([alerta.lat, alerta.lon], 14);
      capasOsm(mapaModalInstancia);
      const color = alerta.nivel_riesgo === "alto" ? "#ef4444" : (alerta.nivel_riesgo === "medio" ? "#f59e0b" : "#10b981");
      L.circleMarker([alerta.lat, alerta.lon], {
        radius: 9,
        fillColor: color,
        color: "#ffffff",
        weight: 2,
        fillOpacity: 0.9,
      }).bindPopup(`<strong>Vehículo ${alerta.contrato_id}</strong><br>Última zona detectada`).addTo(mapaModalInstancia).openPopup();
    }, 100);
  }
}

function pintarModelos(metricas) {
  const { meta, modelos, comparacion } = metricas;
  const top = Math.round(100 * meta.pct_top);
  const referencia = Object.fromEntries(modelos.filter((m) => m.modelo === "pagos").map((m) => [m.algoritmo, m]));
  const orden = [...modelos].sort((a, b) => (b.principal - a.principal) || a.algoritmo.localeCompare(b.algoritmo)
    || ORDEN.indexOf(a.modelo) - ORDEN.indexOf(b.modelo));
  $("explica-metrica").textContent =
    `Recall@${top} %: de los atrasos nuevos reales, cuántos quedaron dentro del ${top} % con mayor riesgo. ` +
    `Promedio de ${comparacion.cortes} cortes semanales; al azar sería cercano a ${top} %. ` +
    `Algoritmo principal (el que genera las alertas): ${meta.algoritmo_principal}.`;
  $("tabla-modelos").replaceChildren(
    el("thead", {}, fila([el("th", {}, "Modelo"), el("th", {}, "Algoritmo"), el("th", {}, `Recall@${top} %`),
      num("Desv. entre cortes", "th"), num("Frente a solo pagos", "th"), num("PR-AUC", "th")], "th")),
    el("tbody", {}, ...orden.map((m) => {
      const base = referencia[m.algoritmo] || referencia[meta.algoritmo_principal];
      const relleno = el("i");
      relleno.style.width = `${100 * m.recall_media}%`; // CSS no admite espacio antes de %
      return fila([
        NOMBRES[m.modelo], m.algoritmo === "reglas" ? "sin aprendizaje" : m.algoritmo,
        el("td", {}, pct(m.recall_media, 1), el("div", { class: "barrita" }, relleno)),
        num(`± ${(100 * m.recall_std).toFixed(1)}`),
        num(m.modelo === "pagos" ? "referencia" : `${conSigno(100 * (m.recall_media - base.recall_media))} pp`),
        num(m.pr_auc_global.toFixed(3)),
      ], "td", m.modelo === "pagos_gps" && m.algoritmo === meta.algoritmo_principal ? "destacada" : null);
    })),
  );
  pintarComparacion(comparacion);
}

async function iniciarTablero() {
  const [resumen, metricas] = await Promise.all([api("/api/resumen"), api("/api/metricas")]);
  const { meta, universo, por_riesgo } = resumen;
  pintarContexto(meta);
  $("cifras").replaceChildren(
    cifra(String(por_riesgo.alto || 0), "alertas de riesgo alto para revisar"),
    cifra(String(por_riesgo.medio || 0), "en monitoreo (riesgo medio)"),
    cifra(String(universo.evaluados), "contratos evaluados en este corte"),
    cifra(String(universo.excluidos.ya_atrasado || 0), "ya atrasados al corte: gestión aparte, no se predicen"),
  );
  const filtros = $("filtros");
  filtros.elements.segmento.append(...meta.segmentos.map((s) => el("option", { value: s.id },
    `${s.nombre} (${resumen.por_segmento[s.id] || 0})`)));
  filtros.addEventListener("submit", (e) => e.preventDefault());
  filtros.elements.segmento.addEventListener("change", () => {
    if (filtros.elements.segmento.value) {
      if (filtros.elements.segmento.value === "preventiva") {
        filtros.elements.riesgo.value = "";
      } else {
        filtros.elements.riesgo.value = "alto";
      }
    }
    cargarAlertas().catch(mostrarError);
  });
  filtros.elements.riesgo.addEventListener("change", () => {
    if (!["alto", ""].includes(filtros.elements.riesgo.value)) filtros.elements.segmento.value = "";
    cargarAlertas().catch(mostrarError);
  });
  filtros.elements.buscar.addEventListener("input", () => pintarLista(meta));
  $("cerrar").addEventListener("click", () => $("detalle").close());
  $("detalle").addEventListener("close", () => { $("globo").hidden = true; });

  const tabTabla = $("tab-tabla");
  const tabMapa = $("tab-mapa");
  const vistaTabla = $("vista-tabla-contenedor");
  const vistaMapa = $("vista-mapa-contenedor");

  if (tabTabla && tabMapa) {
    tabTabla.addEventListener("click", () => {
      tabTabla.classList.add("activa");
      tabMapa.classList.remove("activa");
      vistaTabla.hidden = false;
      vistaMapa.hidden = true;
    });
    tabMapa.addEventListener("click", () => {
      tabMapa.classList.add("activa");
      tabTabla.classList.remove("activa");
      vistaTabla.hidden = true;
      vistaMapa.hidden = false;
      if (mapaInstancia) {
        mapaInstancia.invalidateSize();
      }
    });
  }

  pintarModelos(metricas);
  await cargarAlertas();
}

(document.body.dataset.pagina === "tablero" ? iniciarTablero : iniciarInicio)().catch(mostrarError);
