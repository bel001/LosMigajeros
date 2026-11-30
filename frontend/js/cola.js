// Cola de trabajo: permite pasar de un caso al siguiente sin volver a la lista.
// Solo guarda números internos (ref), nunca códigos de cliente.

const CLAVE = "pulse-cola";
let cola = { refs: [], origen: "jornada" };
try { cola = JSON.parse(sessionStorage.getItem(CLAVE)) || cola; } catch { /* sin almacenamiento */ }

export function fijar(refs, origen) {
  cola = { refs, origen };
  try { sessionStorage.setItem(CLAVE, JSON.stringify(cola)); } catch { /* sin almacenamiento */ }
}

export function vaciar() {
  cola = { refs: [], origen: "jornada" };
  try { sessionStorage.removeItem(CLAVE); } catch { /* sin almacenamiento */ }
}

export const origen = () => cola.origen || "jornada";

export function posicion(ref) {
  const i = cola.refs.indexOf(Number(ref));
  if (i < 0) return null;
  return { numero: i + 1, total: cola.refs.length, anterior: cola.refs[i - 1] ?? null, siguiente: cola.refs[i + 1] ?? null };
}
