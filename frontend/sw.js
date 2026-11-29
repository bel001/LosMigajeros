// Service worker: guarda SOLO la interfaz. Nada de /api (datos de clientes) entra a la caché.
const CACHE = "pulse-interfaz-v5";
const INTERFAZ = [
  "/", "/index.html", "/styles.css", "/manifest.json", "/iconos/icono-192.png",
  "/js/main.js", "/js/ui.js", "/js/iconos.js", "/js/cola.js", "/js/caso.js", "/js/hoy.js", "/js/graficos.js",
  "/js/bandeja.js", "/js/ficha.js", "/js/gestion.js", "/js/panel.js", "/js/piloto.js", "/js/ajustes.js",
  "/js/plan.js", "/js/erp.js", "/js/propuesta.js", "/js/copiloto.js", "/js/continuidad.js", "/js/integraciones.js",
];

self.addEventListener("install", (evento) => {
  evento.waitUntil(caches.open(CACHE).then((c) => c.addAll(INTERFAZ)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil(caches.keys()
    .then((nombres) => Promise.all(nombres.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (evento) => {
  const url = new URL(evento.request.url);
  if (evento.request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api")) return;
  // Primero la red (para recibir actualizaciones); la caché solo si la app está apagada.
  evento.respondWith(fetch(evento.request)
    .then((respuesta) => {
      if (respuesta.ok && INTERFAZ.includes(url.pathname)) {
        const copia = respuesta.clone();
        evento.waitUntil(caches.open(CACHE).then((c) => c.put(url.pathname, copia)));
      }
      return respuesta;
    })
    .catch(async () => (await caches.match(url.pathname))
      || (evento.request.mode === "navigate" ? caches.match("/index.html") : Response.error())));
});
