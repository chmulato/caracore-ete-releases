/*
 * Service Worker do Minerador 4.0 offline-first.
 *
 * O nome do cache vem de `sw-manifest.js` (gerado por `scripts/gera_pwa.py`) e carrega a
 * revisão do lote: `minerador40-pwa-v1-<rev>`. Pacote novo ⇒ cache novo ⇒ o velho é
 * apagado no `activate`. Nada aqui é edítado à mão além desta lógica.
 *
 * Precache por hash: cada arquivo é conferido com SHA-256 antes de entrar no cache. Um
 * runtime truncado no meio de um Wi-Fi fraco não vira "app instalado que não abre" —
 * vira falha de instalação visível, que é o que se pode remediar.
 */

importScripts("./sw-manifest.js");

const MANIFEST = self.M40;
const CACHE = MANIFEST.cache;
const HASHES = MANIFEST.arquivos;

async function sha256(buffer) {
  const d = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(d))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function urlDe(caminho) {
  return new URL(caminho, self.location).href;
}

async function precache() {
  const cache = await caches.open(CACHE);
  const caminhos = Object.keys(HASHES);
  let guardados = 0;
  const faltando = [];
  for (const caminho of caminhos) {
    const url = urlDe(caminho);
    if (await cache.match(url)) {
      guardados++;
      continue;
    }
    const resp = await fetch(url, { cache: "reload" });
    if (!resp.ok) {
      faltando.push(caminho + " (" + resp.status + ")");
      continue;
    }
    const buffer = await resp.arrayBuffer();
    const real = await sha256(buffer);
    if (real !== HASHES[caminho]) {
      faltando.push(caminho + " (hash " + real.slice(0, 12) + " != " + HASHES[caminho].slice(0, 12) + ")");
      continue;
    }
    await cache.put(url, new Response(buffer, { status: 200, headers: resp.headers }));
    guardados++;
  }
  return { guardados: guardados, total: caminhos.length, faltando: faltando };
}

// Recontagem sem rede: depois que o worker acorda de uma vida anterior, `precache()` não
// corre de novo, mas a UI continua perguntando se o pacote está inteiro. Conferir o cache
// responde isso com os fatos do disco local (presença, não hash — o hash foi conferido na
// escrita, em `precache`).
async function conferir() {
  const cache = await caches.open(CACHE);
  const caminhos = Object.keys(HASHES);
  let guardados = 0;
  const faltando = [];
  for (const caminho of caminhos) {
    if (await cache.match(urlDe(caminho))) {
      guardados++;
    } else {
      faltando.push(caminho + " (fora do cache)");
    }
  }
  return { guardados: guardados, total: caminhos.length, faltando: faltando };
}

function resumo(r) {
  return {
    guardados: r.guardados,
    total: r.total,
    faltando: r.faltando,
    completo: r.faltando.length === 0 && r.guardados === r.total,
  };
}

let ultimo = null;

function estado() {
  if (ultimo) return Promise.resolve(ultimo);
  return conferir().then((r) => {
    ultimo = resumo(r);
    return ultimo;
  });
}

function mensagem(r) {
  return {
    tipo: "estado",
    cache: CACHE,
    revisao: MANIFEST.revisao,
    guardados: r.guardados,
    total: r.total,
    faltando: r.faltando,
    completo: r.completo,
  };
}

self.addEventListener("install", (ev) => {
  ev.waitUntil(
    precache().then((r) => {
      // Instalação incompleta não se esconde: o resultado do precache vira estado do
      // worker e chega à página por `getRegistration`/`postMessage` (A-07-D1).
      ultimo = resumo(r);
      self.skipWaiting();
      return self.clients.matchAll({ includeGroups: true }).then((clientes) => {
        for (const c of clientes) c.postMessage(mensagem(ultimo));
        return ultimo;
      });
    })
  );
});

self.addEventListener("activate", (ev) => {
  ev.waitUntil(
    caches
      .keys()
      .then((chaves) =>
        Promise.all(chaves.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (ev) => {
  if (!(ev.data && ev.data.tipo === "estado")) return;
  const fonte = ev.source || ev.ports && ev.ports[0];
  estado().then((r) => {
    if (fonte && fonte.postMessage) fonte.postMessage(mensagem(r));
  });
});

self.addEventListener("fetch", (ev) => {
  const req = ev.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return; // o slot de anúncio e a CDN ficam de fora

  // Navegação fora de linha: a casca é o index, não a URL pedida.
  if (req.mode === "navigate") {
    ev.respondWith(
      caches.match(urlDe("index.html")).then(
        (hit) =>
          hit ||
          new Response("<h1>Sem rede e sem cache</h1><p>Abra o Minerador uma vez com internet para instalar o motor.</p>", {
            status: 503,
            headers: { "Content-Type": "text/html; charset=utf-8" },
          })
      )
    );
    return;
  }

  ev.respondWith(
    caches.match(url.href).then(
      (hit) =>
        hit ||
        fetch(req).then((resp) => {
          // Anything the manifest knows about is worth keeping; anything else passes through.
          if (resp.ok && Object.prototype.hasOwnProperty.call(HASHES, caminhoRelativo(url))) {
            const copia = resp.clone();
            caches.open(CACHE).then((c) => c.put(url.href, copia));
          }
          return resp;
        })
    )
  );
});

function caminhoRelativo(url) {
  const base = new URL("./", self.location).pathname;
  return url.pathname.startsWith(base) ? url.pathname.slice(base.length) : url.pathname;
}
