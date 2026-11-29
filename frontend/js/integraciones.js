// Integraciones: ERP, estado del modelo importado y del Copilot.
import { conectarERP } from "./erp.js";
import { SECCIONES, api, aviso, el, subnav, tarjeta, titulo } from "./ui.js";

function datos(estado) {
  return tarjeta("Datos cargados",
    el("p", {}, `Corte ${estado.fecha_corte} · importado el ${estado.importado_en.replace("T", " ")} · ${estado.origen === "demo" ? "datos ficticios" : "datos reales"}`),
    estado.faltantes.length ? aviso(`No disponible: ${estado.faltantes.join(", ")}.`, "atencion", "alerta") : aviso("Están todos los archivos.", "exito", "listo"),
    estado.avisos.length ? el("details", {}, el("summary", {}, `Avisos de la importación (${estado.avisos.length})`),
      el("ul", {}, estado.avisos.map((a) => el("li", {}, a)))) : null);
}

export function estadoDelModelo(m) {
  if (!m?.declarado) {
    return tarjeta("Modelo", aviso("Las salidas importadas no declaran versión (falta auditoria_final.json).", "atencion", "alerta"));
  }
  const fallan = m.verificaciones.filter((v) => !v.ok);
  return tarjeta(`Modelo ${m.version}`,
    m.estado && m.estado.includes("NO_CERTIFICADA")
      ? aviso("Candidata NO certificada: revisar antes de usarla como entrega.", "atencion", "alerta") : aviso(m.estado || "", "info", "escudo"),
    el("p", {}, el("b", {}, "Modelo activo: "), m.modelo || "—"),
    m.plantilla_verificada ? null : el("p", { class: "nota" }, "La plantilla oficial de entrega no fue verificada por el cuaderno."),
    m.gps_certificado ? null : el("p", { class: "nota" }, `GPS sin certificar (${m.gps_origen || "origen no declarado"}): las horas históricas no se muestran como evidencia.`),
    el("details", {}, el("summary", {}, `Verificaciones de la importación: ${m.verificaciones.length - fallan.length} de ${m.verificaciones.length}`),
      el("ul", {}, m.verificaciones.map((v) => el("li", {}, `${v.ok ? "✓" : "✗"} ${v.nombre}${v.ok ? "" : ` — ${v.detalle}`}`)))));
}

export async function mostrar(lienzo, { estado, seccion }) {
  const cabeza = [subnav("Integraciones", SECCIONES.integraciones, seccion), titulo("Integraciones", "Todo funciona en este equipo.")];
  if (seccion === "modelo") {
    lienzo.replaceChildren(...cabeza, estadoDelModelo(estado.modelo), datos(estado));
    return;
  }
  const copiloto = await api("/api/agente/estado");
  lienzo.replaceChildren(...cabeza,
    conectarERP(),
    tarjeta("Modelo de lenguaje del Copilot",
      aviso(copiloto.modo === "llm" ? `Configurado: ${copiloto.proveedor} · ${copiloto.modelo} (solo datos ficticios).`
        : `Sin LLM. ${copiloto.nota || ""}`, copiloto.modo === "llm" ? "marca-tono" : "exito", "escudo"),
      el("p", { class: "nota" }, "Se configura en el archivo local .env (ver docs/AGENTE.md). Con datos reales queda desactivado.")),
    tarjeta("Usuarios",
      aviso("Usuarios y roles de demostración, sin contraseña. No sirve como autenticación (ver docs/SEGURIDAD.md).", "atencion", "alerta")));
}
