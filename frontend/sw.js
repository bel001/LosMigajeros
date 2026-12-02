// Service worker: guarda SOLO la interfaz. Nada de /api (datos de clientes) entra a la caché.
const CACHE = "pulse-interfaz-v10";
const INTERFAZ = [
  "/", "/index.html", "/styles.css", "/manifest.json", "/iconos/icono-192.png",
  "/js/admin.js", "/js/bandeja.js", "/js/caso.js", "/js/cola.js", "/js/continuidad.js", "/js/copiloto.js",
  "/js/erp.js", "/js/ficha.js", "/js/gerencia.js", "/js/gestion.js", "/js/graficos.js", "/js/iconos.js",
  "/js/integraciones.js", "/js/jornada.js", "/js/login.js", "/js/main.js", "/js/operaciones.js", "/js/panel.js",
  "/js/piloto.js", "/js/plan.js", "/js/propuesta.js", "/js/reglas.js", "/js/reto.js", "/js/reloj.js", "/js/seguimientos.js",
  "/js/ui.js",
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
