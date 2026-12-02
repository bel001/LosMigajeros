// Integración con el ERP (supervisión) y estado del modelo importado.
import { conectarERP } from "./erp.js";
import { tabla } from "./graficos.js";
import { tablaReglas } from "./reglas.js";
import { api, aviso, el, tarjeta, titulo } from "./ui.js";

function estadoDelModelo(m) {
  if (!m?.declarado) {
    return tarjeta("Modelo", aviso("Las salidas importadas no declaran versión (falta auditoria_final.json).", "atencion", "alerta"));
  }
  const fallan = m.verificaciones.filter((v) => !v.ok);
  return tarjeta(`Modelo ${m.version}`,
    m.estado?.includes("NO_CERTIFICADA")
      ? aviso("Candidata NO certificada: revisar antes de usarla como entrega.", "atencion", "alerta") : aviso(m.estado || "", "info", "escudo"),
    el("p", {}, el("b", {}, "Modelo activo: "), m.modelo || "—"),
    m.plantilla_verificada ? null : el("p", { class: "nota" }, "El cuaderno del modelo no comparó su salida con la plantilla oficial: el archivo de entrega se valida aparte antes de enviarlo."),
    m.gps_certificado ? null : el("p", { class: "nota" }, `GPS sin certificar (${m.gps_origen || "origen no declarado"}): las horas históricas no se muestran como evidencia.`),
    el("details", {}, el("summary", {}, `Verificaciones de la importación: ${m.verificaciones.length - fallan.length} de ${m.verificaciones.length}`),
      el("ul", {}, m.verificaciones.map((v) => el("li", {}, `${v.ok ? "✓" : "✗"} ${v.nombre}${v.ok ? "" : ` — ${v.detalle}`}`)))));
}

export async function mostrar(lienzo, { seccion }) {
  if (seccion === "modelo") {
    const d = await api("/api/modelo");
    lienzo.replaceChildren(...[
      titulo("Modelo y datos", `Corte ${d.fecha_corte} · importado el ${d.importado_en.replace("T", " ")} · ${d.origen === "demo" ? "datos ficticios" : "datos reales"}`),
      d.regla_coincide ? null : aviso("Los datos se importaron con una regla distinta de la vigente: vuelve a importar.", "atencion", "alerta"),
      estadoDelModelo(d.modelo),
      tarjeta("Importación",
        d.faltantes.length ? aviso(`No disponible: ${d.faltantes.join(", ")}.`, "atencion", "alerta") : aviso("Están todos los archivos.", "exito", "listo"),
        d.avisos.length ? el("details", {}, el("summary", {}, `Avisos (${d.avisos.length})`), el("ul", {}, d.avisos.map((a) => el("li", {}, a)))) : null),
      tablaReglas(d.reglas),
    ].filter(Boolean));
    return;
  }
  const estado = await api("/api/erp/estado");
  lienzo.replaceChildren(
    titulo("Integraciones", "Todo funciona en este equipo."),
    aviso(estado.nota, "atencion", "alerta"),
    conectarERP(),
    tarjeta("Sincronizaciones",
      estado.sincronizaciones.length ? tabla(["Fecha", "Sentido", "Recibidas", "Nuevas", "Repetidas", "Rechazadas"],
        estado.sincronizaciones.map((s) => [s.creado.replace("T", " "), s.sentido, s.recibidas, s.nuevas, s.repetidas, s.rechazadas]))
        : el("p", { class: "nota" }, "Todavía no hay intercambios."),
      estado.sincronizaciones.some((s) => s.errores.length) ? el("details", {}, el("summary", {}, "Registro de errores"),
        el("ul", {}, estado.sincronizaciones.flatMap((s) => s.errores.map((e) => el("li", {}, `${s.creado.slice(0, 10)} · fila ${e.fila}: ${e.motivo}`))))) : null),
  );
}
