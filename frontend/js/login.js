// Pantalla de acceso. El acceso rápido solo aparece con datos ficticios (lo decide el servidor).
import { icono } from "./iconos.js";
import { api, aviso, campo, el } from "./ui.js";

export function mostrar(vista, datos, alEntrar) {
  const error = el("p", { class: "aviso atencion", role: "alert", hidden: true });
  const correo = el("input", { type: "email", name: "correo", autocomplete: "username", required: true });
  const clave = el("input", { type: "password", name: "clave", autocomplete: "current-password", required: true });
  const enviar = el("button", { type: "submit", class: "principal grande ancho" }, "Iniciar sesión");

  const intentar = async (ruta, cuerpo) => {
    error.hidden = true;
    enviar.disabled = true;
    try {
      await alEntrar(await api(ruta, { metodo: "POST", cuerpo }));
    } catch (e) {
      error.textContent = e.message;
      error.hidden = false;
      clave.value = "";
    } finally { enviar.disabled = false; }
  };

  const formulario = el("form", { onsubmit: (ev) => { ev.preventDefault(); intentar("/api/entrar", { correo: correo.value, clave: clave.value }); } },
    campo("Correo corporativo", correo), campo("Contraseña", clave), error, enviar);

  const rapidos = datos.accesos?.length ? el("section", { class: "rapidos", "aria-label": "Acceso rápido de demostración" },
    el("h2", {}, "Entrar a la demostración"),
    el("p", { class: "nota" }, "Cuentas ficticias. Este acceso no existe con datos reales."),
    el("div", { class: "perfiles" }, datos.accesos.map((a) => el("button", {
      type: "button", onclick: () => intentar("/api/demo/entrar", { correo: a.correo }),
    }, icono({ ejecutivo: "hoy", supervisor: "escudo", gerente: "panel", admin: "ajustes" }[a.rol]), el("span", {}, a.nombre.replace(" (demo)", "")))))) : null;

  vista.replaceChildren(el("div", { class: "lienzo acceso" },
    el("section", { class: "propuesta-valor" },
      el("img", { src: "/iconos/icono-192.png", alt: "", width: "56", height: "56" }),
      el("h1", {}, "PULSE AI"),
      el("p", { class: "lema" }, "Cobranza preventiva y continuidad contractual."),
      el("ul", {}, ["A quién acompañar hoy y por qué.", "Cada propuesta, aprobada por una persona.", "Resultados observados, separados de las simulaciones."]
        .map((t) => el("li", {}, icono("listo"), el("span", {}, t))))),
    el("section", { class: "panel entrada" },
      datos.sin_cuentas ? aviso("Todavía no hay cuentas. Crea la primera en la consola: python -m app.usuarios crear --rol admin …", "atencion", "alerta") : null,
      formulario, rapidos)));
  correo.focus();
}
