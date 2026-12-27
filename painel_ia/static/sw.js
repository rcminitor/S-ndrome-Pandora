// Recebe os avisos do Tutor com a página fechada (computador, notebook e iPhone).
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (ev) => ev.waitUntil(self.clients.claim()));

self.addEventListener('push', (ev) => {
  let aviso = {};
  try { aviso = ev.data.json(); } catch (e) { /* aviso sem texto: mostra o nome do Tutor */ }
  ev.waitUntil(self.registration.showNotification(aviso.titulo || 'Tutor', {
    body: aviso.texto || '', tag: aviso.chave || 'tutor', renotify: true,
    icon: '/static/icone-192.png', badge: '/static/icone-192.png',
  }));
});

self.addEventListener('notificationclick', (ev) => {
  ev.notification.close();
  ev.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    .then((abertas) => (abertas.length ? abertas[0].focus() : self.clients.openWindow('/'))));
});

// Sem cópia guardada: uma página velha com o computador desligado enganaria. Só o recado.
const RECADO = '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' +
  '<title>Tutor fora do ar</title><body style="font-family:system-ui;padding:24px;line-height:1.6">' +
  '<h1>O Tutor não respondeu</h1><p>Veja se o computador de casa está ligado e se o Tailscale está conectado neste aparelho.</p>' +
  '<p><button onclick="location.reload()" style="font:inherit;padding:10px 18px">Tentar de novo</button></p>';

self.addEventListener('fetch', (ev) => {
  if (ev.request.mode !== 'navigate') return;
  ev.respondWith(fetch(ev.request).catch(() => new Response(RECADO, { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});
