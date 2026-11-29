// Sección "Conectar con ERP": importar y exportar gestiones y promesas.
import { api, el } from "./ui.js";

export function conectarERP() {
  const resultado = el("div", { role: "status" });
  const mostrarError = (e) => resultado.replaceChildren(el("p", { class: "etiqueta alerta" }, e.message));
  const archivo = el("input", { type: "file", accept: ".csv,text/csv" });

  const importar = async () => {
    const elegido = archivo.files[0];
    if (!elegido) return mostrarError(new Error("Elige primero el archivo CSV del ERP."));
    try {
      const r = await api("/api/erp/importar", { metodo: "POST", cuerpo: { contenido: await elegido.text() } });
      resultado.replaceChildren(
        el("p", {}, `${r.nuevas} gestión(es) nuevas, ${r.repetidas} ya registradas, ${r.rechazadas.length} rechazadas.`),
        r.notas_omitidas ? el("p", { class: "nota" }, `${r.notas_omitidas} nota(s) se omitieron por contener datos personales.`) : "",
        el("ul", {}, r.rechazadas.slice(0, 10).map((f) => el("li", {}, `Fila ${f.fila}: ${f.motivo}`))));
      archivo.value = "";
    } catch (e) { mostrarError(e); }
    return null;
  };
  const exportar = async () => {
    try {
      const r = await api("/api/erp/exportar", { metodo: "POST" });
      resultado.replaceChildren(el("p", {}, `${r.filas} gestión(es) guardadas en ${r.archivo}`));
    } catch (e) { mostrarError(e); }
  };

  return el("section", { class: "panel" },
    el("h2", {}, "Conectar con ERP"),
    el("p", { class: "nota" }, "El ERP registra las gestiones y promesas. Columnas del CSV: codigo_cliente, fecha, canal, resultado, monto_prometido, fecha_promesa, nota."),
    el("label", { class: "campo" }, "Archivo CSV del ERP", archivo),
    el("p", {}, el("button", { type: "button", class: "principal ancho", onclick: importar }, "Importar gestiones")),
    el("p", {}, el("button", { type: "button", class: "ancho", onclick: exportar }, "Exportar para el ERP")),
    resultado,
    el("details", {}, el("summary", {}, "Conexión automática (REST)"),
      el("p", {}, "En este equipo, el ERP o un conector puede usar:"),
      el("ul", {},
        el("li", {}, el("code", {}, `GET ${location.origin}/api/erp/gestiones?desde=AAAA-MM-DD`)),
        el("li", {}, el("code", {}, `POST ${location.origin}/api/erp/gestiones`))),
      el("p", { class: "nota" }, "Solo funciona en el mismo equipo y no tiene contraseña. Detalle en docs/ERP.md.")));
}
