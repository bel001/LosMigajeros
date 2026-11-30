// Sección "Conectar con ERP": importar y exportar gestiones y promesas.
import { icono } from "./iconos.js";
import { api, aviso, el, tarjeta } from "./ui.js";

export function conectarERP() {
  const resultado = el("div", { role: "status" });
  const mostrarError = (e) => resultado.replaceChildren(aviso(e.message, "atencion", "alerta"));
  const archivo = el("input", { type: "file", accept: ".csv,text/csv" });

  const importar = async () => {
    const elegido = archivo.files[0];
    if (!elegido) return mostrarError(new Error("Elige primero el archivo CSV del ERP."));
    try {
      const r = await api("/api/erp/importar", { metodo: "POST", cuerpo: { contenido: await elegido.text() } });
      resultado.replaceChildren(...[
        aviso(`${r.nuevas} gestión(es) nuevas, ${r.repetidas} ya registradas, ${r.rechazadas.length} rechazadas.`, "exito", "listo"),
        r.notas_omitidas ? el("p", { class: "nota" }, `${r.notas_omitidas} nota(s) se omitieron por contener datos personales.`) : null,
        el("ul", {}, r.rechazadas.slice(0, 10).map((f) => el("li", {}, `Fila ${f.fila}: ${f.motivo}`))),
      ].filter(Boolean));
      archivo.value = "";
    } catch (e) { mostrarError(e); }
    return null;
  };
  const exportar = async () => {
    try {
      const r = await api("/api/erp/exportar", { metodo: "POST" });
      resultado.replaceChildren(aviso(`${r.filas} gestión(es), ${r.aprobaciones} aprobación(es) y ${r.seguimientos} seguimiento(s) guardados en la carpeta de exportaciones.`, "exito", "listo"));
    } catch (e) { mostrarError(e); }
  };

  return tarjeta("Conectar con ERP (CSV y REST local)",
    el("p", { class: "nota" }, "El ERP registra las gestiones y promesas. Columnas del CSV: codigo_cliente, fecha, canal, resultado, monto_prometido, fecha_promesa, nota."),
    el("label", { class: "campo" }, "Archivo CSV del ERP", archivo),
    el("div", { class: "botones" },
      el("button", { type: "button", class: "principal", onclick: importar }, icono("subir"), "Importar gestiones"),
      el("button", { type: "button", onclick: exportar }, icono("bajar"), "Exportar para el ERP")),
    resultado,
    el("details", {}, el("summary", {}, "Conexión automática (REST)"),
      el("p", {}, "En este equipo, el ERP o un conector puede usar:"),
      el("ul", {},
        el("li", {}, el("code", {}, `GET ${location.origin}/api/erp/gestiones?desde=AAAA-MM-DD`)),
        el("li", {}, el("code", {}, `POST ${location.origin}/api/erp/gestiones`))),
      el("p", { class: "nota" }, "Solo en el mismo equipo y con la credencial del conector (PULSE_ERP_TOKEN). Detalle en docs/ERP.md.")));
}
