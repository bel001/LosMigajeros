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
  const respuesta = await fetch(ruta);
  if (respuesta.ok) return await respuesta.json();
  throw new Error(`Error al consultar ${ruta}. Importa los resultados con python run_pipeline.py.`);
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
    meta.definicion || (`Atraso nuevo: no tener ${meta.umbral_dias_atraso} o más días de atraso al corte y llegar a tenerlos en las ` +
    `${meta.horizonte_semanas} semanas siguientes. Corte: ${meta.fecha_corte}.`);
  if (meta.gps_origen && meta.origen_datos !== "sintetico") {
    $("aviso-datos").textContent = `Origen GPS declarado: ${meta.gps_origen}. Verificar trazabilidad temporal antes de entregar.`;
    $("aviso-datos").hidden = false;
  }
}

async function pintarEntregas() {
  const datos = await api("/api/entregas");
  const textos = {
    pendiente_plantilla: "Pendiente: falta la plantilla oficial de 702 cuotas.",
    sin_preparar: "Pendiente de preparación y validación.",
    formato_validado_revisar_trazabilidad: "Formato validado. Revisar trazabilidad temporal antes de enviar.",
    preparado_revisar_trazabilidad: "Archivo preparado. Revisar trazabilidad temporal antes de enviar.",
  };
  $("estado-entregas").replaceChildren(...[1, 2].map((n) => {
    const d = datos[`entregable_${n}`] || { estado: "sin_preparar" };
    const listo = ["formato_validado_revisar_trazabilidad", "preparado_revisar_trazabilidad"].includes(d.estado);
    return el("p", {}, el("b", {}, `Entregable ${n} · ${n === 1 ? "492 contratos, corte 1/11" : "702 cuotas, límite de datos 8/11"}: `),
      textos[d.estado] || "Revisar validación.",
      listo ? el("a", { href: `/api/entregas/${n}.csv`, download: "" }, " Descargar CSV") : null,
      n === 2 ? el("span", { class: "nota" }, " Se evalúan las dos cuotas de cada cliente; la plantilla excluye la mora previa. La semana nueva es opcional y debe respetar el vencimiento de cada cuota.") : null);
  }));
}

let agendaCuotas = null;
let paginaAgenda = 1;
const gestionesPorPagina = 12;

function pintarAgendaCuotas() {
  const buscado = $("filtro-agenda").elements.cliente.value.trim().toLowerCase();
  const items = agendaCuotas.items.filter((item) => item.codigo_cliente.toLowerCase().includes(buscado));
  const paginas = Math.max(1, Math.ceil(items.length / gestionesPorPagina));
  paginaAgenda = Math.min(paginaAgenda, paginas);
  const inicio = (paginaAgenda - 1) * gestionesPorPagina;
  const visibles = items.slice(inicio, inicio + gestionesPorPagina);
  $("conteo-agenda").textContent = `${items.length} gestiones · ${agendaCuotas.filas_cuota} cuotas`;
  $("agenda-pagina-info").textContent = `${inicio + (items.length ? 1 : 0)}–${Math.min(inicio + gestionesPorPagina, items.length)} de ${items.length}`;
  $("paginacion-agenda").hidden = items.length <= gestionesPorPagina;
  $("agenda-anterior").disabled = paginaAgenda <= 1;
  $("agenda-siguiente").disabled = paginaAgenda >= paginas;
  const celda = (etiqueta, ...contenido) => el("td", { "data-label": etiqueta },
    el("span", { class: "celda-contenido" }, ...contenido));
  $("lista-agenda").replaceChildren(...visibles.map((item) => el("tr", {},
    celda("Orden", el("b", {}, `#${item.prioridad_gestion}`)),
    celda("Cliente", el("b", {}, item.codigo_cliente), el("span", { class: "etiqueta" }, "Una gestión")),
    celda("Cuotas y scores", el("ul", { class: "cuotas-mini" }, ...item.cuotas.map((cuota, i) =>
      el("li", {}, `Cuota ${cuota.n_cuota || i + 1} · vence ${cuota.fecha_vencimiento} · score ${pct(cuota.probabilidad, 1)}`)))),
    celda("Prioridad de gestión", `${pct(item.probabilidad_maxima, 1)} · mayor score de sus cuotas`),
    celda("Acción", el("button", { type: "button", class: "boton-secundario",
      "aria-label": `Preparar gestión para ${item.codigo_cliente}`,
      onclick: () => abrirBorradorGestion(item.codigo_cliente).catch(mostrarError) }, "Preparar gestión")),
  )));
  if (!visibles.length) {
    $("lista-agenda").append(el("tr", { class: "sin-resultados" }, el("td", { colspan: 5 },
      el("b", {}, "No encontramos clientes"),
      el("span", {}, " Prueba con otro código."),
      el("button", { type: "button", class: "boton-secundario", onclick: () => {
        $("filtro-agenda").elements.cliente.value = "";
        pintarAgendaCuotas();
      } }, "Ver toda la agenda"),
    )));
  }
}

async function cargarAgendaCuotas() {
  try {
    const datos = await api("/api/gestion-cuotas");
    if (datos.estado !== "listo") {
      $("estado-agenda").textContent = datos.estado === "pendiente_plantilla"
        ? "Agenda pendiente: falta la plantilla oficial del Entregable 2. No se sustituyen sus 702 cuotas con el ranking anterior por contrato."
        : "Agenda pendiente: prepara y valida el Entregable 2 para mostrar una gestión por cliente.";
      return;
    }
    agendaCuotas = datos;
    $("estado-agenda").textContent =
      `${datos.clientes} clientes y ${datos.filas_cuota} cuotas. ${datos.evidencia_temporal} ` +
      "La agenda agrupa contactos; mantiene cada score por separado.";
    $("filtro-agenda").hidden = false;
    $("marco-agenda").hidden = false;
    pintarAgendaCuotas();
  } catch (error) {
    $("estado-agenda").textContent = `${error.message} Revisa el estado de la entrega y vuelve a cargar la página.`;
  }
}

async function abrirBorradorGestion(codigo) {
  const borrador = await api(`/api/gestion-cuotas/${encodeURIComponent(codigo)}/borrador`);
  $("gestion-titulo").textContent = `Una gestión para ${codigo}`;
  $("gestion-cuerpo").replaceChildren(
    el("p", {}, "Las cuotas conservan sus scores individuales; se presenta un solo contacto para revisión."),
    el("ul", { class: "cuotas-mini" }, ...borrador.cuotas.map((cuota, i) =>
      el("li", {}, `Cuota ${cuota.n_cuota || i + 1} · vence ${cuota.fecha_vencimiento} · score ${pct(cuota.probabilidad, 1)}`))),
    el("p", { class: "nota" }, borrador.limite),
  );
  $("borrador-gestion").value = borrador.borrador;
  $("estado-copia").textContent = "";
  $("dialogo-gestion").showModal();
}

async function copiarBorradorGestion() {
  const campo = $("borrador-gestion");
  try {
    await navigator.clipboard.writeText(campo.value);
    $("estado-copia").textContent = "Borrador copiado; todavía requiere revisión.";
  } catch {
    campo.focus();
    campo.select();
    $("estado-copia").textContent = "Seleccionamos el texto para que puedas copiarlo manualmente.";
  }
}

const riesgo = (nivel) => el("span", { class: `riesgo ${nivel}` }, el("i", { "aria-hidden": "true" }), NIVELES[nivel]);
const cifra = (valor, texto) => el("div", { class: "cifra" }, el("b", {}, valor), el("span", {}, texto));
const cifraFiltro = (valor, texto, filtro) => el("button", {
  type: "button", class: "cifra cifra-filtro", "data-riesgo": filtro, "aria-pressed": "false",
  onclick: () => aplicarFiltroRapido(filtro),
}, el("b", {}, valor), el("span", {}, texto), el("span", { class: "cifra-ayuda" }, "Ver contratos"));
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
  const disponible = [c.diferencia_pp, c.ic_bajo_pp, c.ic_alto_pp].every((v) => Number.isFinite(v));
  $("grafico-intervalo").replaceChildren(disponible ? graficoIntervalo(c) : el("p", {}, "Intervalo no disponible en las salidas importadas."));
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
    ...ORDEN.filter((m) => de(m)).map((m) => cifra(pct(de(m).recall_media),
      `${NOMBRES[m]}: Recall histórico por contrato (${Number.isFinite(de(m).recall_std) ? `± ${(100 * de(m).recall_std).toFixed(0)}` : "dispersión no disponible"})`)),
    cifra(`${top} %`, "referencia: elegir contratos al azar"),
  );
  $("impacto").textContent =
    `En el backtest histórico se comparan pagos + GPS y solo pagos. ` +
    `El corte importado contiene ${por_riesgo.alto || 0} alertas oficiales de ${universo.evaluados} contratos. ` +
    `Estas métricas no representan la evaluación del Entregable 2 sobre 702 cuotas.`;
  await pintarEntregas();
}

/* ------------------------------------------------------------------ tablero */
let alertasCargadas = [];
let pedido = 0;
let paginaActual = 1;
const alertasPorPagina = 12;
function pintarLista(meta) {
  const buscado = $("filtros").elements.buscar.value.trim().toLowerCase();
  const resultados = alertasCargadas.filter((a) => a.contrato_id.toLowerCase().includes(buscado));
  const totalPaginas = Math.max(1, Math.ceil(resultados.length / alertasPorPagina));
  paginaActual = Math.min(paginaActual, totalPaginas);
  const inicio = (paginaActual - 1) * alertasPorPagina;
  const visibles = resultados.slice(inicio, inicio + alertasPorPagina);
  $("conteo").textContent = `${resultados.length} ${resultados.length === 1 ? "contrato" : "contratos"}`;
  $("pagina-info").textContent = `${inicio + (resultados.length ? 1 : 0)}–${Math.min(inicio + alertasPorPagina, resultados.length)} de ${resultados.length}`;
  $("paginacion-alertas").hidden = resultados.length <= alertasPorPagina;
  $("pagina-anterior").disabled = paginaActual <= 1;
  $("pagina-siguiente").disabled = paginaActual >= totalPaginas;
  const celda = (etiqueta, ...contenido) => el("td", { "data-label": etiqueta },
    el("span", { class: "celda-contenido" }, ...contenido));
  $("lista").replaceChildren(...visibles.map((a) => el("tr", {},
    celda("Prioridad", el("b", {}, a.prioridad), el("span", { class: "etiqueta" }, `puesto ${a.posicion}`)),
    celda("Contrato",
      el("button", { type: "button", class: "enlace", "aria-label": `Ver detalle del contrato ${a.contrato_id}`,
        onclick: () => abrirDetalle(a.contrato_id).catch(mostrarError) }, a.contrato_id),
      el("span", { class: "etiqueta" }, `Producto ${a.producto}`)),
    celda("Riesgo", riesgo(a.nivel_riesgo), a.segmento_nombre ? el("span", { class: "etiqueta" }, a.segmento_nombre) : null),
    celda("Motivo", a.motivo),
    celda("Acción sugerida", a.accion, el("span", { class: "revision" }, meta.leyenda_revision)),
  )));
  if (!visibles.length) {
    $("lista").append(el("tr", { class: "sin-resultados" }, el("td", { colspan: 5 },
      el("b", {}, "No encontramos contratos"),
      el("span", {}, buscado ? ` No hay coincidencias para “${buscado}”.` : " Prueba con otros filtros."),
      el("button", { type: "button", class: "boton-secundario", onclick: resetearFiltros }, "Ver alertas principales"),
    )));
  }
  actualizarAccesosRapidos();
}

function actualizarAccesosRapidos() {
  const filtros = $("filtros").elements;
  $("cifras").querySelectorAll(".cifra-filtro").forEach((boton) => {
    const activo = boton.dataset.riesgo === filtros.riesgo.value
      && (!boton.dataset.riesgo || !filtros.segmento.value);
    boton.setAttribute("aria-pressed", String(activo));
    boton.classList.toggle("activa", activo);
  });
}

function aplicarFiltroRapido(nivel) {
  const filtros = $("filtros").elements;
  filtros.riesgo.value = nivel;
  filtros.segmento.value = "";
  cargarAlertas().catch(mostrarError);
}

function resetearFiltros() {
  $("filtros").reset();
}

async function cargarAlertas() {
  const f = $("filtros").elements;
  const consulta = new URLSearchParams();
  if (f.riesgo.value) consulta.set("riesgo", f.riesgo.value);
  if (f.segmento.value) consulta.set("segmento", f.segmento.value);
  const turno = ++pedido;
  paginaActual = 1;
  $("lista").setAttribute("aria-busy", "true");
  $("conteo").textContent = "Cargando contratos…";
  $("lista").replaceChildren(el("tr", { class: "cargando" }, el("td", { colspan: 5 }, "Actualizando la lista…")));
  let datos;
  try {
    datos = await api(`/api/alertas?${consulta}`);
  } catch (error) {
    if (turno === pedido) {
      $("lista").removeAttribute("aria-busy");
      $("conteo").textContent = "Lista no disponible";
      $("lista").replaceChildren(el("tr", { class: "error-carga" }, el("td", { colspan: 5 },
        el("span", {}, "No pudimos actualizar la lista. Comprueba la conexión e inténtalo de nuevo."),
        el("button", { type: "button", class: "boton-secundario", onclick: () => cargarAlertas().catch(mostrarError) }, "Reintentar"),
      )));
    }
    throw error;
  }
  if (turno !== pedido) return; // llegó una respuesta antigua
  alertasCargadas = datos.alertas;
  $("error").hidden = true;
  $("lista").removeAttribute("aria-busy");
  pintarLista(datos.meta);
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
  if (!semanas.length) return el("p", {}, "Sin mediciones observadas disponibles.");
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
    el("p", { class: "nota" }, historial.length ? "Historial observado disponible." : "No se importó historial observado. No se infieren kilómetros, atrasos ni ubicaciones a partir del score."),
    el("details", {}, el("summary", {}, "Ver los datos en tabla"),
      el("div", { class: "tabla-marco" }, el("table", {},
        el("thead", {}, fila(["Semana", "Km/día", "Días sin señal", "Días de atraso"], "th")),
        el("tbody", {}, ...historial.map((s) => fila([
          s.semana, kmFiable(s) === null ? "sin dato" : s.km_dia.toFixed(0),
          String(s.dias_sin_senal ?? "—"), s.dias_atraso === null ? "—" : String(s.dias_atraso)])))))),
  );
  $("detalle").showModal();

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
      num("Desv. entre cortes", "th"), num("Frente a solo pagos", "th"), num("PR-AUC media", "th")], "th")),
    el("tbody", {}, ...orden.map((m) => {
      const base = referencia[m.algoritmo] || referencia[meta.algoritmo_principal];
      const relleno = el("i");
      relleno.style.width = `${100 * m.recall_media}%`; // CSS no admite espacio antes de %
      return fila([
        NOMBRES[m.modelo], m.algoritmo === "reglas" ? "sin aprendizaje" : m.algoritmo,
        el("td", {}, pct(m.recall_media, 1), el("div", { class: "barrita" }, relleno)),
        num(Number.isFinite(m.recall_std) ? `± ${(100 * m.recall_std).toFixed(1)}` : "—"),
        num(m.modelo === "pagos" ? "referencia" : base ? `${conSigno(100 * (m.recall_media - base.recall_media))} pp` : "—"),
        num(Number.isFinite(m.pr_auc_media) ? m.pr_auc_media.toFixed(3) : "—"),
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
    cifraFiltro(String(por_riesgo.alto || 0), "alertas de riesgo alto para revisar", "alto"),
    cifraFiltro(String(por_riesgo.medio || 0), "en monitoreo (riesgo medio)", "medio"),
    cifraFiltro(String(universo.evaluados), "contratos evaluados en este corte", ""),
    cifra(String(meta.top_k ?? por_riesgo.alto ?? 0), "cupo oficial por contrato; incluye mora previa de la plantilla"),
  );
  const filtros = $("filtros");
  filtros.elements.segmento.append(...meta.segmentos.map((s) => el("option", { value: s.id },
    `${s.nombre} (${resumen.por_segmento[s.id] || 0})`)));
  filtros.addEventListener("submit", (e) => e.preventDefault());
  filtros.addEventListener("reset", () => {
    requestAnimationFrame(() => {
      if (filtros.elements.riesgo.value === "alto") filtros.elements.segmento.value = "";
      cargarAlertas().catch(mostrarError);
    });
  });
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
  filtros.elements.buscar.addEventListener("input", () => {
    paginaActual = 1;
    pintarLista(meta);
  });
  $("filtro-agenda").elements.cliente.addEventListener("input", () => {
    paginaAgenda = 1;
    pintarAgendaCuotas();
  });
  $("agenda-anterior").addEventListener("click", () => {
    paginaAgenda = Math.max(1, paginaAgenda - 1);
    pintarAgendaCuotas();
  });
  $("agenda-siguiente").addEventListener("click", () => {
    paginaAgenda += 1;
    pintarAgendaCuotas();
  });
  $("pagina-anterior").addEventListener("click", () => {
    paginaActual = Math.max(1, paginaActual - 1);
    pintarLista(meta);
  });
  $("pagina-siguiente").addEventListener("click", () => {
    paginaActual += 1;
    pintarLista(meta);
  });
  $("cerrar").addEventListener("click", () => $("detalle").close());
  $("detalle").addEventListener("close", () => { $("globo").hidden = true; });
  $("cerrar-gestion").addEventListener("click", () => $("dialogo-gestion").close());
  $("copiar-borrador").addEventListener("click", () => copiarBorradorGestion());

  pintarModelos(metricas);
  await Promise.all([cargarAlertas(), pintarEntregas(), cargarAgendaCuotas()]);
}

(document.body.dataset.pagina === "tablero" ? iniciarTablero : iniciarInicio)().catch(mostrarError);
