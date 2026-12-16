/*
 * Casca da PWA: registra o Service Worker, acorda o worker do motor, liga as três
 * telas e guarda o histórico no IndexedDB. Nenhuma conta aqui faz cálculo — tudo o que
 * sai de números vem do `etecore` rodando dentro do Pyodide.
 */

(function () {
  "use strict";

  var DB_NOME = "minerador40";
  var DB_VERSAO = 1;
  var DB_LOJA = "historico";
  var versao_pacote = "";

  var $ = function (id) {
    return document.getElementById(id);
  };
  var numfmt = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 4 });

  function chip(el, texto, estado, aviso) {
    el.textContent = texto;
    if (estado) {
      el.setAttribute("data-estado", estado);
    } else {
      el.removeAttribute("data-estado");
    }
    el.title = aviso || "";
  }

  function barra(pct) {
    var i = $("progresso").firstElementChild;
    i.style.width = Math.max(0, Math.min(100, pct)) + "%";
    if (pct >= 100) {
      setTimeout(function () {
        i.style.width = "0%";
      }, 400);
    }
  }

  /* ------------------------------------------------------------------ IndexedDB */
  var db = null;

  function abrirDB() {
    return new Promise(function (resolve, reject) {
      if (!("indexedDB" in window)) {
        reject(new Error("IndexedDB indisponível neste navegador"));
        return;
      }
      var ped = indexedDB.open(DB_NOME, DB_VERSAO);
      ped.onupgradeneeded = function () {
        var d = ped.result;
        if (!d.objectStoreNames.contains(DB_LOJA)) {
          var loja = d.createObjectStore(DB_LOJA, { keyPath: "id", autoIncrement: true });
          loja.createIndex("por_data", "ts");
        }
      };
      ped.onsuccess = function () {
        db = ped.result;
        resolve(db);
      };
      ped.onerror = function () {
        reject(ped.error || new Error("falha ao abrir o IndexedDB"));
      };
    });
  }

  function transacao(modo, fn) {
    return new Promise(function (resolve, reject) {
      if (!db) {
        reject(new Error("banco local fechado"));
        return;
      }
      var tx = db.transaction(DB_LOJA, modo);
      var ped = fn(tx.objectStore(DB_LOJA));
      tx.oncomplete = function () {
        resolve(ped && ped.result);
      };
      tx.onerror = function () {
        reject(tx.error);
      };
    });
  }

  function guardarRegistro(reg) {
    return transacao("readwrite", function (loja) {
      return loja.add(reg);
    }).then(mostrarHistorico);
  }

  function listarHistorico() {
    return transacao("readonly", function (loja) {
      return loja.getAll(null, 40);
    });
  }

  function esvaziarHistorico() {
    return transacao("readwrite", function (loja) {
      return loja.clear();
    }).then(mostrarHistorico);
  }

  function mostrarHistorico() {
    return listarHistorico().then(function (itens) {
      var ul = $("hist");
      ul.textContent = "";
      if (!itens || !itens.length) {
        var vazio = document.createElement("li");
        vazio.textContent = "Ainda sem cálculos guardados neste aparelho.";
        ul.appendChild(vazio);
        return;
      }
      itens
        .slice()
        .reverse()
        .forEach(function (it) {
          var li = document.createElement("li");
          var nome = document.createElement("span");
          nome.textContent = it.titulo;
          var quando = document.createElement("time");
          quando.dateTime = new Date(it.ts).toISOString();
          quando.textContent = new Date(it.ts).toLocaleString("pt-BR");
          li.appendChild(nome);
          li.appendChild(quando);
          li.addEventListener("click", function () {
            preencher(it);
          });
          ul.appendChild(li);
        });
    });
  }

  /* ---------------------------------------------------------------------- worker */
  var worker = new Worker("engine-worker.js");
  var seq = 0;
  var pendentes = {};

  worker.onmessage = function (ev) {
    var m = ev.data || {};
    if (m.tipo === "progresso") {
      chip($("estado-motor"), "motor: " + m.etapa);
      barra(m.pct);
      return;
    }
    if (m.tipo === "pronto") {
      chip($("estado-motor"), "motor: pronto (" + m.arquivos + " arquivos, Pyodide " + m.versao_pyodide + ")", "ok");
      barra(100);
      versao_pacote = "Pyodide " + m.versao_pyodide + " · Python " + m.versao_python;
      habilitar(true);
      conferirSaude();
      return;
    }
    if (m.tipo === "erro") {
      chip($("estado-motor"), "motor: falhou", "ruim");
      $("r-ph").innerHTML =
        '<p class="m40-erro">Não consegui carregar o motor: ' + esc(m.erro) + "</p>";
      return;
    }
    if (m.tipo === "resposta" && pendentes[m.id]) {
      var par = pendentes[m.id];
      delete pendentes[m.id];
      par.resolve(m);
    }
  };

  worker.onerror = function (ev) {
    chip($("estado-motor"), "motor: erro de thread", "ruim");
    if (ev.message) {
      console.error("worker:", ev.message);
    }
  };

  function pedir(op, dados) {
    return new Promise(function (resolve, reject) {
      seq += 1;
      pendentes[seq] = { resolve: resolve, reject: reject };
      worker.postMessage({ tipo: "pedido", id: seq, op: op, dados: dados || {} });
    });
  }

  function esc(texto) {
    return String(texto).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  /* ------------------------------------------------------------------- entrada */
  function numero(id, alvo) {
    var bruto = $(id).value.trim();
    if (bruto === "") {
      throw new Error('Preencha "' + alvo + '".');
    }
    var v = Number(bruto.replace(",", "."));
    if (!isFinite(v)) {
      throw new Error('"' + alvo + '" não é número: ' + bruto);
    }
    return v;
  }

  function composicao(id) {
    var bruto = $(id).value.trim();
    if (!bruto) {
      return null;
    }
    return bruto
      .split(/[,;]/)
      .map(function (peca) {
        return peca.trim();
      })
      .filter(Boolean)
      .map(function (peca) {
        var partes = peca.split("=");
        if (partes.length !== 2) {
          throw new Error('Composição no formato "Nd=0.02, Pr=0.005" (recebido: ' + peca + ").");
        }
        var c = Number(partes[1].replace(",", "."));
        if (!isFinite(c) || c < 0) {
          throw new Error("Concentração inválida para " + partes[0].toUpperCase() + ".");
        }
        return { simbolo: partes[0].trim().toUpperCase(), concentracao_mol_l: c };
      });
  }

  /* -------------------------------------------------------------------- saída */
  function cartao(rotulo, valor) {
    var d = document.createElement("div");
    d.className = "m40-num";
    var b = document.createElement("b");
    b.textContent = valor;
    var s = document.createElement("span");
    s.textContent = rotulo;
    d.appendChild(b);
    d.appendChild(s);
    return d;
  }

  function valor_formatado(v) {
    if (v === null || v === undefined) {
      return "—";
    }
    if (typeof v === "number") {
      return numfmt.format(v);
    }
    return String(v);
  }

  function erro_bruto(resp) {
    var corpo = resp.corpo || {};
    var alvo = corpo.campo ? " (" + corpo.campo + ")" : "";
    return (
      '<p class="m40-erro">' +
      esc(corpo.erro || "recusado pelo motor") +
      alvo +
      ' <code>' +
      esc(corpo.codigo || "sem.codigo") +
      "</code></p>"
    );
  }

  function desenhar_ph(alvo, resp) {
    alvo.innerHTML = "";
    if (!resp.ok) {
      alvo.innerHTML = erro_bruto(resp);
      return;
    }
    var c = resp.corpo;
    var grade = document.createElement("div");
    grade.className = "m40-grade";
    grade.appendChild(cartao("viabilidade", c.viabilidade));
    grade.appendChild(cartao("pH ótimo", valor_formatado(c.ph_otimo)));
    grade.appendChild(cartao("pureza %", valor_formatado(c.pureza_percent)));
    grade.appendChild(cartao("separação Δ", valor_formatado(c.diferenca_maxima)));
    alvo.appendChild(grade);
    if (c.mensagem) {
      var p = document.createElement("p");
      p.className = "m40-dica";
      p.textContent = c.mensagem;
      alvo.appendChild(p);
    }
    var curva = (c.curva_separacao || []).filter(function (pt) {
      return pt.ph !== null && pt.ph !== undefined;
    });
    if (curva.length) {
      var tab = document.createElement("table");
      tab.className = "m40-tabela";
      var thead = "<tr><th>pH</th><th>alvo %</th><th>contaminante %</th></tr>";
      var linhas = curva
        .slice(0, 40)
        .map(function (pt) {
          return (
            "<tr><td>" +
            valor_formatado(pt.ph) +
            "</td><td>" +
            valor_formatado(pt.precipitado_alvo_percent) +
            "</td><td>" +
            valor_formatado(pt.precipitado_contaminante_percent) +
            "</td></tr>"
          );
        })
        .join("");
      tab.innerHTML = thead + linhas;
      alvo.appendChild(tab);
      if (curva.length > 40) {
        var nota = document.createElement("p");
        nota.className = "m40-dica";
        nota.textContent = "curva completa: " + curva.length + " pontos (40 mostrados).";
        alvo.appendChild(nota);
      }
    }
  }

  function desenhar_dosagem(alvo, resp) {
    alvo.innerHTML = "";
    if (!resp.ok) {
      alvo.innerHTML = erro_bruto(resp);
      return;
    }
    var c = resp.corpo;
    var grade = document.createElement("div");
    grade.className = "m40-grade";
    ["massa_naoh_kg", "massa_cal_kg", "moles_oh_neutralizacao", "moles_oh_precipitacao"].forEach(function (k) {
      if (c[k] !== undefined) {
        grade.appendChild(cartao(k.replace(/_/g, " "), valor_formatado(c[k])));
      }
    });
    alvo.appendChild(grade);
    if (c.mensagem) {
      var p = document.createElement("p");
      p.className = "m40-dica";
      p.textContent = c.mensagem;
      alvo.appendChild(p);
    }
  }

  function desenhar_cascata(alvo, resp) {
    alvo.innerHTML = "";
    if (!resp.ok) {
      alvo.innerHTML = erro_bruto(resp);
      return;
    }
    var c = resp.corpo;
    var grade = document.createElement("div");
    grade.className = "m40-grade";
    grade.appendChild(cartao("viabilidade", c.viabilidade));
    grade.appendChild(cartao("estágios", valor_formatado(c.numero_estagios_otimo)));
    grade.appendChild(cartao("pureza final %", valor_formatado(c.pureza_final_percent)));
    grade.appendChild(cartao("NaOH kg", valor_formatado(c.consumo_naoh_kg)));
    alvo.appendChild(grade);
    var est = c.configuracao_otima || [];
    if (est.length) {
      var tab = document.createElement("table");
      tab.className = "m40-tabela";
      tab.innerHTML =
        "<tr><th>#</th><th>pH</th><th>captura %</th></tr>" +
        est
          .map(function (e, i) {
            return (
              "<tr><td>" +
              (i + 1) +
              "</td><td>" +
              valor_formatado(e.ph) +
              "</td><td>" +
              valor_formatado(e.captura_percent) +
              "</td></tr>"
            );
          })
          .join("");
      alvo.appendChild(tab);
    }
  }

  /* ------------------------------------------------------------------- controles */
  function habilitar(ligado) {
    ["btn-ph", "btn-dos", "btn-cas"].forEach(function (id) {
      $(id).disabled = !ligado;
    });
  }

  function rodar(quem, op, dados, alvo, desenhador, titulo) {
    quem.disabled = true;
    var inicio = Date.now();
    pedir(op, dados).then(function (resp) {
      quem.disabled = false;
      desenhador(alvo, resp);
      if (resp.ok) {
        guardarRegistro({
          ts: Date.now(),
          op: op,
          titulo: titulo,
          dados: dados,
          ms: resp.ms || Date.now() - inicio,
        });
      }
    });
  }

  function ligar_botoes() {
    $("btn-ph").addEventListener("click", function () {
      var dados = {
        metal_alvo: $("in-alvo").value.trim().toUpperCase(),
        metal_contaminante: $("in-cont").value.trim().toUpperCase(),
        pureza_minima: numero("in-pureza", "pureza mínima"),
        passo_ph: numero("in-passo", "passo de pH"),
        tipo_precipitado: $("in-tipo").value,
        volume_l: numero("in-vol", "volume"),
      };
      rodar($("btn-ph"), "ph_otimo", dados, $("r-ph"), desenhar_ph, "pH ótimo " + dados.metal_alvo + "/" + dados.metal_contaminante);
    });

    $("btn-dos").addEventListener("click", function () {
      var dados = {
        ph_inicial: numero("in-ph0", "pH inicial"),
        ph_alvo: numero("in-ph1", "pH alvo"),
        volume_l: numero("in-vol2", "volume"),
        tipo_reagente: $("in-reag").value,
      };
      var comp = composicao("in-comp-dos");
      if (comp) {
        dados.composicao = comp;
      }
      rodar($("btn-dos"), "dosagem", dados, $("r-dos"), desenhar_dosagem, "dosagem " + dados.ph_inicial + "→" + dados.ph_alvo);
    });

    $("btn-cas").addEventListener("click", function () {
      var dados = {
        composicao: composicao("in-comp-cas") || [],
        metal_alvo: $("in-alvo-cas").value.trim().toUpperCase(),
        pureza_meta: numero("in-meta", "meta de pureza"),
        max_estagios: numero("in-estag", "máximo de estágios"),
        ph_min: numero("in-phmin", "pH mínimo"),
        ph_max: numero("in-phmax", "pH máximo"),
      };
      rodar($("btn-cas"), "otimizar", dados, $("r-cas"), desenhar_cascata, "cascata " + dados.metal_alvo);
    });

    $("btn-limpa-hist").addEventListener("click", function () {
      esvaziarHistorico();
    });

    Array.prototype.forEach.call(document.querySelectorAll("nav.m40-abas button"), function (b) {
      b.addEventListener("click", function () {
        ir_para(b.getAttribute("data-painel"));
      });
    });
  }

  function ir_para(painel) {
    Array.prototype.forEach.call(document.querySelectorAll("nav.m40-abas button"), function (b) {
      b.setAttribute("aria-selected", String(b.getAttribute("data-painel") === painel));
    });
    ["ph-otimo", "dosagem", "cascata", "historico"].forEach(function (nome) {
      var el = $("painel-" + nome);
      if (el) {
        el.hidden = nome !== painel;
      }
    });
    if (painel === "historico") {
      mostrarHistorico();
    }
  }

  function preencher(reg) {
    ir_para(reg.op === "ph_otimo" ? "ph-otimo" : reg.op === "dosagem" ? "dosagem" : "cascata");
    if (reg.op === "ph_otimo") {
      $("in-alvo").value = reg.dados.metal_alvo;
      $("in-cont").value = reg.dados.metal_contaminante;
      $("in-pureza").value = reg.dados.pureza_minima;
      $("in-passo").value = reg.dados.passo_ph;
    }
  }

  /* ------------------------------------------------------------- servidor × local */
  function conferirSaude() {
    pedir("health", {}).then(function (resp) {
      if (!resp.ok) {
        chip($("estado-nucleo"), "núcleo: " + ((resp.corpo || {}).codigo || "indisponível"), "ruim");
        return;
      }
      var c = resp.corpo;
      chip($("estado-nucleo"), "núcleo: " + c.metais + " metais", "ok");
      $("rodape-versao").textContent = "versão do pacote: " + (versao_pacote || "?");
      comparar_com_servidor(c);
    });
  }

  function comparar_com_servidor(local) {
    if (!navigator.onLine) {
      chip($("estado-paridade"), "paridade: só local (sem rede)");
      return;
    }
    fetch("../api/health", { cache: "no-store" })
      .then(function (r) {
        return r.ok ? r.json() : null;
      })
      .then(function (srv) {
        if (!srv || !srv.digests) {
          chip($("estado-paridade"), "paridade: servidor ausente");
          return;
        }
        var iguais = Object.keys(local.digests).every(function (k) {
          return srv.digests[k] === local.digests[k];
        });
        chip(
          $("estado-paridade"),
          iguais ? "paridade: igual ao servidor" : "paridade: dados DIFEREM",
          iguais ? "ok" : "ruim"
        );
      })
      .catch(function () {
        chip($("estado-paridade"), "paridade: servidor inacessível");
      });
  }

  /* ------------------------------------------------------------------------ boot */
  function pintar_rede() {
    var ligado = navigator.onLine;
    chip($("estado-rede"), ligado ? "rede: on-line" : "rede: fora de linha", ligado ? "ok" : "ruim");
    $("anuncio").setAttribute("data-sem-rede", String(!ligado));
    if (!ligado && !$("anuncio").dataset.aviso) {
      $("anuncio").dataset.aviso = "1";
      $("anuncio").textContent =
        "Sem rede: o anúncio não carrega, mas todos os cálculos continuam funcionando neste aparelho.";
    }
  }

  window.addEventListener("online", pintar_rede);
  window.addEventListener("offline", pintar_rede);

  if ("serviceWorker" in navigator) {
    // O verde do chip é consequência de conta batida, não de "install terminou": enquanto o
    // worker não devolver `guardados`/`total`/`faltando`, a casca diz "sem prova" em vez de
    // prometer um pacote inteiro (A-07-D1).
    function pintar_cache(m) {
      var el = $("estado-cache");
      if (!m || m.tipo !== "estado") {
        return;
      }
      if (typeof m.guardados !== "number" || typeof m.total !== "number" || !m.faltando) {
        chip(el, "cache: " + (m.revisao || "?") + " (sem contagem)", "alerta",
          "O Service Worker respondeu sem o resultado do pré-cache.");
        return;
      }
      var falta = m.faltando.length;
      var aviso = falta
        ? "Fora do cache: " + m.faltando.slice(0, 4).join(", ") + (falta > 4 ? " (+" + (falta - 4) + ")" : "")
        : m.total + " arquivos conferidos byte a byte antes de entrar no cache.";
      if (falta) {
        chip(el, "cache: " + m.guardados + "/" + m.total + " · faltam " + falta, "alerta", aviso);
      } else {
        chip(el, "cache: " + m.total + "/" + m.total + " · " + (m.revisao || "?"), "ok", aviso);
      }
    }

    function perguntar_cache(alvo) {
      if (alvo) {
        alvo.postMessage({ tipo: "estado" });
      }
    }

    navigator.serviceWorker
      .register("sw.js")
      .then(function (reg) {
        var pronto = reg.active || reg.installing || reg.waiting;
        perguntar_cache(pronto);
        navigator.serviceWorker.addEventListener("message", function (ev) {
          pintar_cache(ev.data);
        });
        ["installing", "waiting", "active"].forEach(function (nome) {
          var srv = reg[nome];
          if (srv && !srv._m40_observado) {
            srv._m40_observado = true;
            srv.addEventListener("statechange", function () {
              perguntar_cache(srv);
            });
          }
        });
        // Mensagem de worker que ainda não controla a página não chega pelo `onmessage`:
        // perguntar de novo quando o controle assume é o que garante o chip inteiro.
        navigator.serviceWorker.ready.then(function (r) {
          perguntar_cache(r.active);
        });
      })
      .catch(function (exc) {
        chip($("estado-cache"), "cache: indisponível", "ruim", String(exc && exc.message || exc));
        console.warn("service worker:", exc);
      });
  } else {
    chip($("estado-cache"), "cache: sem SW", "ruim");
  }

  abrirDB()
    .then(mostrarHistorico)
    .catch(function (exc) {
      var ul = $("hist");
      ul.textContent = "Histórico indisponível: " + exc.message;
    });

  ligar_botoes();
  pintar_rede();
  ir_para((location.hash || "#ph-otimo").slice(1));
  // Os botões só acendem quando o worker avisa "pronto": um pedido antes do boot
  // responderia 503 e o usuário veria um erro que não é dele.
  habilitar(false);
  worker.postMessage({ tipo: "arranque" });
})();
