// Gráficos de barras en SVG, sin librerías. Cada uno se acompaña de una tabla con los mismos datos.
import { avisar, el, svg } from "./ui.js";

const anchoDisponible = () => Math.max(290, Math.min(640, window.innerWidth - 56));

function barra(x, base, ancho, alto, clase) {
  const r = Math.min(4, alto, ancho / 2);
  return svg("path", {
    class: clase,
    d: `M${x} ${base}v${-(alto - r)}q0 ${-r} ${r} ${-r}h${ancho - 2 * r}q${r} 0 ${r} ${r}v${alto - r}z`,
  });
}

/**
 * series: [{nombre, clase, valores:[número|null]}]; categorias: etiquetas del eje.
 * claseDe(valor, i) permite destacar barras; marca(i) dibuja "sin dato" con trama y texto.
 */
export function barras({ categorias, series, descripcion, umbral = null, textoUmbral = "", maximo = null,
  formato = (v) => String(v), claseDe = null, marca = null, valoresVisibles = false }) {
  const ancho = anchoDisponible(), alto = 170, izq = 40, base = 138;
  const tope = maximo ?? Math.ceil(Math.max(umbral ? umbral * 1.35 : 0, 1, ...series.flatMap((s) => s.valores.map((v) => v ?? 0))));
  const paso = (ancho - izq) / categorias.length;
  const y = (v) => base - (v / tope) * (base - 20);
  const cada = Math.ceil(52 / paso);
  const dibujo = svg("svg", { viewBox: `0 0 ${ancho} ${alto}`, role: "img", "aria-label": descripcion });
  dibujo.append(
    svg("line", { class: "eje", x1: izq, x2: ancho, y1: base, y2: base }),
    svg("line", { class: "eje", x1: izq, x2: ancho, y1: y(tope), y2: y(tope) }),
    svg("text", { x: izq - 6, y: y(tope) + 4, "text-anchor": "end" }, formato(Math.round(tope * 100) / 100)),
    svg("text", { x: izq - 6, y: base + 4, "text-anchor": "end" }, "0"),
  );
  categorias.forEach((categoria, i) => {
    const hueco = paso * 0.16;
    const w = (paso - 2 * hueco - 2 * (series.length - 1)) / series.length;
    series.forEach((serie, j) => {
      const valor = serie.valores[i];
      const x = izq + i * paso + hueco + j * (w + 2);
      const aviso = marca?.(i);
      if (valor === null || valor === undefined) {
        for (let k = 0; k < 4; k += 1) {
          dibujo.append(svg("line", { class: "trama", x1: x, x2: x + w, y1: base - 5 - k * 9, y2: base - 13 - k * 9 }));
        }
        dibujo.append(svg("text", { x: x + w / 2, y: base - 44, "text-anchor": "middle" }, aviso || "s/d"));
        return;
      }
      const altura = Math.max(base - y(valor), 0);
      if (altura > 0) dibujo.append(barra(x, base, w, altura, claseDe?.(valor, i) || serie.clase));
      if (valoresVisibles || altura === 0) {
        dibujo.append(svg("text", { x: x + w / 2, y: base - altura - 4, "text-anchor": "middle" }, formato(valor)));
      }
    });
    if ((categorias.length - 1 - i) % cada === 0) {
      dibujo.append(svg("text", { x: izq + i * paso + paso / 2, y: base + 18, "text-anchor": "middle" }, categoria));
    }
    const detalle = `${categoria}: ${series.map((s) => `${series.length > 1 ? `${s.nombre} ` : ""}${
      s.valores[i] === null || s.valores[i] === undefined ? "sin dato" : formato(s.valores[i])}`).join(" · ")}`;
    const zona = svg("rect", { x: izq + i * paso, y: 0, width: paso, height: base, fill: "transparent" },
      svg("title", {}, detalle));
    zona.addEventListener("click", () => avisar(detalle));
    dibujo.append(zona);
  });
  if (umbral) {
    dibujo.append(
      svg("line", { class: "umbral", x1: izq, x2: ancho, y1: y(umbral), y2: y(umbral) }),
      svg("text", { x: izq - 6, y: y(umbral) + 4, "text-anchor": "end" }, textoUmbral),
    );
  }
  return dibujo;
}

export const leyenda = (series) => el("div", { class: "leyenda" },
  series.map((s) => el("span", {}, el("i", { class: s.clase }), s.nombre)));

export function tabla(encabezados, filas) {
  return el("div", { class: "tabla-marco" }, el("table", {},
    el("thead", {}, el("tr", {}, encabezados.map((t) => el("th", { scope: "col" }, t)))),
    el("tbody", {}, filas.map((f) => el("tr", {}, f.map((c) => el("td", {}, c ?? "—")))))));
}

export const enTabla = (encabezados, filas, titulo = "Ver en tabla") => el("details", {}, el("summary", {}, titulo), tabla(encabezados, filas));
