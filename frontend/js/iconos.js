// Iconos propios en SVG (trazo), sin librerías ni recursos externos.
import { svg } from "./ui.js";

const TRAZOS = {
  hoy: "M3 11 12 3.5 21 11M5.5 9.5V20h5v-5.5h3V20h5V9.5",
  bandeja: "M4 13h4.5l1.5 3h4l1.5-3H20M6 5h12l2 8v6H4v-6z",
  plan: "M4 6h16v14H4zM4 10.5h16M8.5 3.5v5M15.5 3.5v5M8 14.5h3",
  panel: "M4 20h16M7 17v-6M12 17V6M17 17v-9",
  piloto: "M9 3.5h6M10 3.5V9l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3.5M7.5 15h9",
  ajustes: "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5",
  buscar: "M11 4.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zM20 20l-4.3-4.3",
  atras: "M15 5l-7 7 7 7",
  adelante: "M9 5l7 7-7 7",
  llamada: "M6 4h3.5l1.7 4.5-2.3 1.4a10.5 10.5 0 0 0 5.2 5.2l1.4-2.3L20 14.5V18a2 2 0 0 1-2 2A14 14 0 0 1 4 6a2 2 0 0 1 2-2z",
  whatsapp: "M4.5 19.5 6 15.8A8 8 0 1 1 9 18.6zM9 11h6M9 14h3",
  visita: "M12 4.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7zM5 20a7 7 0 0 1 14 0",
  listo: "M5 12.5l4.5 4.5L19 7.5",
  alerta: "M12 4 2.8 19.5h18.4zM12 10v4M12 17v.1",
  bajada: "M3 7l6 6 4-4 8 8M15.5 17H21v-5.5",
  reloj: "M12 4a8 8 0 1 1 0 16 8 8 0 0 1 0-16zM12 8v4.5l3 1.8",
  copiar: "M9 9h11v11H9zM5.5 15H4V4h11v1.5",
  mas: "M12 5v14M5 12h14",
  menos: "M5 12h14",
  escudo: "M12 3.5l7.5 3v5.5c0 4.6-3.2 7.6-7.5 8.8-4.3-1.2-7.5-4.2-7.5-8.8V6.5zM8.8 12l2.3 2.3 4.3-4.3",
  chispa: "M11 4l1.8 5.2L18 11l-5.2 1.8L11 18l-1.8-5.2L4 11l5.2-1.8zM18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z",
  dinero: "M3.5 6.5h17v11h-17zM12 9.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5zM6.5 12v.1M17.5 12v.1",
  meta: "M5.5 21V4M5.5 4.5h12l-2.5 4 2.5 4h-12",
  subir: "M12 15V4.5M8 8.5l4-4 4 4M4.5 15v4.5h15V15",
  bajar: "M12 4.5V15M8 11l4 4 4-4M4.5 15v4.5h15V15",
  cerrar: "M6.5 6.5l11 11M17.5 6.5l-11 11",
  salir: "M14 4.5H5.5v15H14M10 12h10M16.5 8.5 20 12l-3.5 3.5",
  copiloto: "M12 3.5v3M6 6.5h12a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8.5a2 2 0 0 1 2-2zM9 11.5v1.5M15 11.5v1.5M9.5 16h5",
  continuidad: "M3 12h4l2.5-6 4 12 2.5-6h5",
  integraciones: "M8 4v5M16 4v5M6 9h12v2.5a6 6 0 0 1-12 0zM12 17.5V21",
  nuevo: "M12 3.5v4M12 16.5v4M3.5 12h4M16.5 12h4M6 6l2.8 2.8M15.2 15.2 18 18M18 6l-2.8 2.8M8.8 15.2 6 18",
};

export function icono(nombre, clase = "") {
  return svg("svg", { viewBox: "0 0 24 24", class: `icono ${clase}`.trim(), "aria-hidden": "true", focusable: "false" },
    svg("path", { d: TRAZOS[nombre] || TRAZOS.chispa }));
}
