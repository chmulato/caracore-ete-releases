/*
 * Motor do Minerador 4.0 dentro do navegador: Pyodide single-thread, sem scipy e sem
 * sqlite3. O `etecore/` que roda aqui é o mesmo arquivo que roda no desktop — a lista
 * vem de `engine/indice.json`, gerado por `scripts/gera_pwa.py`.
 *
 * Regras desta thread:
 *   * nada de cálculo na thread principal (o boot custa ~2,7 s e um caso pesado ~45 ms);
 *   * o muro Python/JS é atravessado só por texto: `despacho(string)` devolve string,
 *     então nenhum proxy do Pyodide fica vivo depois da resposta;
 *   * um pedido por vez: a fila existe porque o interpretador é um só, não porque a UI
 *     precise esperar.
 */

const BASE_ENGINE = "./engine/";
const VENDOR = "./vendor/pyodide/";
const FS_RAIZ = "/engine";

let pyodide = null;
let despacho = null;
let pronto = false;
let erroBoot = null;

const fila = [];
let processando = false;

function avisa(tipo, detalhe) {
  self.postMessage(Object.assign({ tipo: tipo }, detalhe || {}));
}

async function baixar(caminho) {
  const resp = await fetch(BASE_ENGINE + caminho, { cache: "default" });
  if (!resp.ok) {
    throw new Error("engine/" + caminho + " respondeu " + resp.status);
  }
  return resp.text();
}

async function carregarMotor() {
  avisa("progresso", { etapa: "runtime", pct: 5 });
  importScripts(VENDOR + "pyodide.js");
  // `indexURL` aponta para o pacote local: sem isto o arranque procura o CDN e a PWA
  // deixa de ser offline no primeiro uso depois do cache.
  pyodide = await self.loadPyodide({
    indexURL: VENDOR,
    fullStdLib: false,
    stdout: (linha) => avisa("log", { linha: linha }),
    stderr: (linha) => avisa("log", { linha: linha }),
  });

  avisa("progresso", { etapa: "nucleo", pct: 45 });
  const indice = JSON.parse(await baixar("indice.json"));
  const arquivos = indice.arquivos.filter((a) => a !== "indice.json");
  pyodide.FS.mkdirTree(FS_RAIZ + "/etecore/data");
  for (let i = 0; i < arquivos.length; i++) {
    const nome = arquivos[i];
    const sub = FS_RAIZ + "/" + nome;
    if (nome.indexOf("/") >= 0) {
      pyodide.FS.mkdirTree(sub.slice(0, sub.lastIndexOf("/")));
    }
    pyodide.FS.writeFile(sub, await baixar(nome));
    avisa("progresso", { etapa: "nucleo", pct: 45 + Math.round((40 * (i + 1)) / arquivos.length) });
  }

  avisa("progresso", { etapa: "import", pct: 92 });
  // `noscript` não: o sys.path do Pyodide já tem /lib/python; /engine entra na frente.
  despacho = pyodide.runPython(
    "import sys\n" +
      "if " + JSON.stringify(FS_RAIZ) + " not in sys.path:\n" +
      "    sys.path.insert(0, " + JSON.stringify(FS_RAIZ) + ")\n" +
      "import pwa_bridge\n" +
      "pwa_bridge.despacho\n"
  );
  pronto = true;
  avisa("pronto", {
    modulo: "pwa_bridge",
    versao_pyodide: pyodide.version,
    versao_python: pyodide.runPython("import sys; sys.version.split()[0]"),
    arquivos: arquivos.length,
  });
}

async function executar(msg) {
  const out = { id: msg.id, tipo: "resposta", op: msg.op };
  if (!pronto) {
    out.ok = false;
    out.status = 503;
    out.corpo = { erro: erroBoot || "motor ainda a carregar", codigo: "motor.carregando" };
    return out;
  }
  const inicio = Date.now();
  try {
    const texto = despacho(JSON.stringify({ op: msg.op, dados: msg.dados || {} }));
    Object.assign(out, JSON.parse(texto));
  } catch (exc) {
    // Exceção Python fora do vocabulário do núcleo: diz o nome, não esconde em número.
    out.ok = false;
    out.status = 500;
    out.corpo = { erro: String(exc && exc.message ? exc.message : exc), codigo: "motor.excecao" };
  }
  out.ms = Date.now() - inicio;
  return out;
}

async function processar() {
  if (processando) return;
  processando = true;
  while (fila.length) {
    const msg = fila.shift();
    const resposta = await executar(msg);
    self.postMessage(resposta);
  }
  processando = false;
}

self.onmessage = async function (ev) {
  const msg = ev.data || {};
  if (msg.tipo === "arranque") {
    if (pyodide) return;
    try {
      await carregarMotor();
    } catch (exc) {
      erroBoot = String(exc && exc.message ? exc.message : exc);
      avisa("erro", { etapa: "boot", erro: erroBoot });
    }
    return;
  }
  if (msg.tipo === "pedido") {
    fila.push(msg);
    processar();
  }
};
