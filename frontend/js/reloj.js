// Cambio de la fecha operativa (gerencia y administración).
import { api, avisar, boton, campo, el, selector, sesion, tarjeta } from "./ui.js";

export function reloj(alCambiar) {
  if (!sesion.puede("reloj.cambiar")) return null;
  const actual = sesion.datos.reloj;
  const modos = sesion.datos.demo ? [["demo", "Demostración sintética"], ["simulacion", "Simulación histórica"]]
    : [["real", "Operación real"], ["simulacion", "Simulación histórica"]];
  const modo = selector("Modo", modos, actual.modo);
  const fecha = el("input", { type: "date" });
  if (actual.simulada) fecha.value = actual.fecha;
  return tarjeta("Reloj operativo",
    el("p", { class: "nota" }, "Gobierna plan, vencimientos, compromisos y seguimientos. Lo registrado en un modo no aparece en otro. No cambia datos importados."),
    el("div", { class: "campos" }, campo("Modo", modo), campo("Fecha operativa (simulación)", fecha)),
    boton("Aplicar", async () => {
      const r = await api("/api/reloj", { metodo: "PUT", cuerpo: { modo: modo.value, fecha: modo.value === "real" ? null : fecha.value || null } });
      avisar(`${r.nombre}: ${r.fecha}`);
      sesion.datos.reloj = r;
      sesion.alCambiarReloj(); // la cabecera indica siempre la fecha vigente
      alCambiar();
    }, { clase: "ancho", nombreIcono: "reloj" }));
}
