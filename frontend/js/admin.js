// Administración: usuarios, permisos, estado del sistema y auditoría. Sin datos financieros.
import { tabla } from "./graficos.js";
import { reloj } from "./reloj.js";
import { api, aviso, avisar, boton, campo, cifra, el, etiqueta, selector, sesion, tarjeta, titulo } from "./ui.js";

const ALCANCE = { propios: "Propios", equipo: "Su equipo", agregado: "Agregado", sistema: "Sí" };

async function usuarios(lienzo, recargar) {
  const d = await api("/api/admin/usuarios");
  const correo = el("input", { type: "email", autocomplete: "off" });
  const nombre = el("input", { type: "text", maxlength: "80" });
  const rol = selector("Rol", Object.entries(d.roles));
  const equipo = el("input", { type: "text", maxlength: "40", list: "equipos" });
  const clave = el("input", { type: "password", autocomplete: "new-password", minlength: "10" });
  const fila = (u) => {
    const yo = u.id === sesion.datos.usuario.id;
    const nuevoRol = selector(`Rol de ${u.nombre}`, Object.entries(d.roles), u.rol);
    const nuevoEquipo = el("input", { type: "text", maxlength: "40", list: "equipos", "aria-label": `Equipo de ${u.nombre}` });
    nuevoEquipo.value = u.equipo || "";
    const nuevaClave = el("input", { type: "password", autocomplete: "new-password", placeholder: "Sin cambio" });
    const cambiar = (cuerpo, mensaje) => async () => {
      await api(`/api/admin/usuarios/${u.id}`, { metodo: "PUT", cuerpo });
      avisar(mensaje);
      recargar();
    };
    return el("li", {}, el("div", { class: "cabeza" }, el("b", {}, u.nombre), el("span", { class: "nota" }, u.correo),
      el("div", { class: "etiquetas" }, etiqueta(d.roles[u.rol]), u.equipo ? etiqueta(u.equipo) : null,
        etiqueta(u.activo ? "Activo" : "Inactivo", u.activo ? "exito" : "alerta"), u.demo ? etiqueta("Ficticio", "marca-tono") : null)),
    yo ? null : el("details", {}, el("summary", {}, "Modificar"),
      el("div", { class: "campos" }, campo("Rol", nuevoRol), campo("Equipo", nuevoEquipo), campo("Nueva contraseña", nuevaClave)),
      el("div", { class: "botones" },
        boton("Guardar", () => cambiar({ rol: nuevoRol.value, equipo: nuevoEquipo.value || null, clave: nuevaClave.value || null }, "Usuario actualizado; se cerraron sus sesiones.")(), { clase: "principal" }),
        boton(u.activo ? "Desactivar" : "Activar", cambiar({ activo: !u.activo }, "Estado actualizado.")))));
  };
  lienzo.replaceChildren(
    titulo("Usuarios y equipos", `${d.usuarios.length} cuentas · ${d.equipos.length} equipo(s)`),
    el("datalist", { id: "equipos" }, d.equipos.map((e) => el("option", { value: e }))),
    el("details", { class: "panel" }, el("summary", {}, "Crear usuario"),
      el("div", { class: "campos" }, campo("Correo", correo), campo("Nombre", nombre), campo("Rol", rol),
        campo("Equipo", equipo, "Obligatorio para ejecutivos y supervisión"), campo("Contraseña inicial", clave, "Mínimo 10 caracteres")),
      boton("Crear", async () => {
        await api("/api/admin/usuarios", { metodo: "POST", cuerpo: { correo: correo.value, nombre: nombre.value, rol: rol.value, equipo: equipo.value || null, clave: clave.value } });
        avisar("Usuario creado.");
        recargar();
      }, { clase: "principal ancho", nombreIcono: "mas" })),
    tarjeta("Cuentas", el("ul", { class: "filas" }, d.usuarios.map(fila))),
  );
}

async function permisos(lienzo) {
  const d = await api("/api/admin/permisos");
  const roles = Object.keys(d.roles);
  lienzo.replaceChildren(
    titulo("Matriz de permisos", "La aplica el servidor en cada petición. Lo que no aparece se deniega."),
    tarjeta(null, tabla(["Acción", ...roles.map((r) => d.roles[r])],
      d.matriz.map((f) => [f.descripcion, ...roles.map((r) => ALCANCE[f[r]] || "—")]))),
    aviso("Propios: contratos asignados. Su equipo: contratos del equipo. Agregado: solo cifras sumadas.", "info", "escudo"),
  );
}

async function sistema(lienzo, recargar) {
  const d = await api("/api/admin/sistema");
  const c = d.calidad;
  lienzo.replaceChildren(...[
    titulo("Sistema", "Servicios, calidad de datos y proveedores."),
    tarjeta("Servicios", tabla(["Servicio", "Estado", "Detalle"], d.servicios.map((s) => [s.nombre, s.estado, s.detalle]))),
    tarjeta("Calidad de datos", el("div", { class: "cifras" },
      cifra(String(c.contratos), "contratos"), cifra(String(c.con_historial), "con historial"), cifra(String(c.con_gps), "con GPS"),
      cifra(String(c.semanas_gps_sin_senal), "semanas GPS sin señal"), cifra(String(c.sin_responsable), "alertas sin responsable", { tono: c.sin_responsable ? "alerta" : "" }))),
    tarjeta("Proveedor de IA",
      el("p", {}, d.ia.configurado ? `${d.ia.proveedor} · ${d.ia.modelo}` : "Sin modelo de lenguaje configurado."),
      el("p", { class: "nota" }, `${d.ia.nota || ""} La configuración vive en el archivo .env y la clave nunca se muestra. Con datos reales el modelo queda desactivado.`)),
    reloj(recargar),
  ].filter(Boolean));
}

async function auditoria(lienzo) {
  const d = await api("/api/admin/auditoria");
  lienzo.replaceChildren(
    titulo("Auditoría", "Los 200 eventos más recientes."),
    tarjeta(null, tabla(["Fecha", "Quién", "Acción", "Objeto", "Detalle"],
      d.eventos.map((e) => [el("span", { class: "sin-corte" }, e.creado.replace("T", " ")), e.nombre || "Sistema", e.accion, e.objeto, e.detalle]))),
  );
}

export async function mostrar(lienzo, contexto) {
  const vistas = { usuarios, permisos, sistema, auditoria };
  await vistas[contexto.seccion](lienzo, () => mostrar(lienzo, contexto));
}
