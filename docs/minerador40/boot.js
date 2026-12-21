/*
 * Casca da PWA: registra o Service Worker, acorda o worker do motor, liga as três telas,
 * conduz o roteiro de estudo e guarda o histórico no IndexedDB. Nenhuma conta aqui faz
 * cálculo: tudo o que sai de números vem do `etecore` rodando dentro do Pyodide.
 */

(function () {
  "use strict";

  var DB_NOME = "minerador40";
  var DB_VERSAO = 1;
  var DB_LOJA = "historico";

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

  /* ---------------------------------------------------------------- registro vivo */
  // Só o que acontece **neste** aparelho: boot do motor, cache, conta e rede. O legado lia o
  // registro do servidor (`minerador_40/templates/index.html:692-701`, rota de auditoria) e esse
  // fio é o que a casca proibiu; o teto de linhas é o que mantém o painel de um pulso só em vez de
  // crescer para sempre, como o `max-height` do legado.
  var LOG_TETO = 40;
  var ultima_linha = "";

  function registrar_log(texto, estado) {
    var el = $("log-vivo");
    if (!el || texto === ultima_linha) {
      return;
    }
    ultima_linha = texto;
    var linha = document.createElement("p");
    linha.className = "m40-vivo-linha";
    if (estado) {
      linha.setAttribute("data-estado", estado);
    }
    var hora = document.createElement("time");
    hora.dateTime = new Date().toISOString();
    hora.textContent = new Date().toLocaleTimeString("pt-BR", { hour12: false });
    linha.appendChild(hora);
    var msg = document.createElement("span");
    msg.textContent = texto;
    linha.appendChild(msg);
    el.appendChild(linha);
    while (el.childElementCount > LOG_TETO) {
      el.removeChild(el.firstElementChild);
    }
    el.scrollTop = el.scrollHeight;
  }

  /* O registro vivo e o aviso de soberania vêm dobrados no telemóvel: juntos mediram 241 px de
     640 px e empurravam o mapa para y=490 na primeira carga. O HTML nasce fechado — que é o
     estado do alvo —, e quem abre a tela grande é aqui: sem isto o registro vivo sumiria da tela
     grande, o que é pior do que um registro a mais na tela pequena. A quebra é a mesma de
     `@media (max-width: 900px)` no styles.css, para os dois lados não discordarem. O listener é o
     que resolve a rotação: um telemóvel em paisagem passa de 900 px (932 px num iPhone 15 Pro
     Max) e, sem re-sincronizar, o registro ficaria escondido sem nenhuma barra para abrir. */
  var QUERIE_TELEMOVEL = window.matchMedia("(max-width: 900px)");

  function ajustar_registro() {
    var alvo = $("registro-topo");
    if (alvo) {
      alvo.open = !QUERIE_TELEMOVEL.matches;
    }
  }

  /* ------------------------------------------------------------- trilha do roteiro */
  // Herda a trilha do desktop (`minerador_40/templates/index.html:62-79` + `renderTrail()`
  // `:1577-1590`): os cinco pontos acendem na mesma ordem em que os cartões `data-feito` acendem,
  // e o `aria-valuenow` é o que um leitor de tela anuncia.
  function pintar_trilha() {
    var el = $("roteiro-trilha");
    if (!el) {
      return;
    }
    var n = passos_feitos();
    el.setAttribute("aria-valuenow", String(n));
    el.style.setProperty("--m40-trilha", String(n / 5));
    Array.prototype.forEach.call(document.querySelectorAll(".m40-trilha-ponto"), function (p) {
      p.setAttribute("data-feito", String(!!feitos[String(p.getAttribute("data-passo"))]));
    });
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
      registrar_log("motor: " + m.etapa);
      return;
    }
    if (m.tipo === "pronto") {
      chip($("estado-motor"), "motor: pronto", "ok",
           m.arquivos + " arquivos, Pyodide " + m.versao_pyodide);
      barra(100);
      habilitar(true);
      registrar_log("motor pronto: " + m.arquivos + " arquivos, Pyodide " + m.versao_pyodide, "ok");
      conferirSaude();
      return;
    }
    if (m.tipo === "erro") {
      chip($("estado-motor"), "motor: falhou", "ruim");
      registrar_log("motor falhou: " + m.erro, "ruim");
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
    registrar_log("erro de thread do motor: " + (ev.message || "sem detalhe"), "ruim");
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

  /* ------------------------------------------------------- deslizador de pH (Dosagem) */
  // Herda o controle do legado (`minerador_40/templates/index.html:286-312`, faixa
  // `minerador.css:497-506`): o deslize e o campo numérico são a mesma medida vista de duas
  // formas, e a leitura fica em monoespaçada para as casas não pularem a cada degrau de 0,1.
  function pintar_leitura_ph(v) {
    var saida = $("out-ph1");
    if (saida && isFinite(v)) {
      saida.textContent = numfmt.format(Math.round(v * 10) / 10) + " pH";
    }
  }

  function definir_ph1(v) {
    var campo = $("in-ph1");
    var desl = $("in-ph1-desl");
    if (campo) {
      campo.value = String(v);
    }
    if (desl) {
      desl.value = String(Math.max(0, Math.min(14, Math.round(v * 10) / 10)));
    }
    pintar_leitura_ph(v);
  }

  function ligar_deslizador() {
    var desl = $("in-ph1-desl");
    var campo = $("in-ph1");
    if (!desl || !campo) {
      return;
    }
    desl.addEventListener("input", function () {
      campo.value = desl.value;
      pintar_leitura_ph(Number(desl.value));
    });
    campo.addEventListener("input", function () {
      if (campo.value.trim() === "") {
        return;
      }
      var v = Number(campo.value.replace(",", "."));
      if (isFinite(v)) {
        desl.value = String(Math.max(0, Math.min(14, v)));
        pintar_leitura_ph(v);
      }
    });
    definir_ph1(Number(campo.value));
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
    // Guardado para o roteiro levar o pH achado para a aba de Dosagem sem reprisar o número à mão.
    if (typeof c.ph_otimo === "number") {
      ultimo_ph = c.ph_otimo;
    }
    var grade = document.createElement("div");
    grade.className = "m40-grade";
    grade.appendChild(cartao("viabilidade", c.viabilidade));
    grade.appendChild(cartao("pH ótimo", valor_formatado(c.ph_otimo)));
    grade.appendChild(cartao("pureza %", valor_formatado(c.pureza_obtida)));
    grade.appendChild(cartao("separação Δ", valor_formatado(c.diferenca_maxima)));
    alvo.appendChild(grade);
    if (c.mensagem) {
      var p = document.createElement("p");
      p.className = "m40-dica";
      p.textContent = c.mensagem;
      alvo.appendChild(p);
    }
    desenhar_curva(alvo, resp);
  }

  /*
   * Curva de separação em SVG inline. O legado desenhava a mesma curva com Plotly
   * (`minerador_40/static/vendor/`, 4,8 MB) e o corte da PWA proibiu vendor pesado — então o
   * desenho é feito à mão a partir do mesmo `curva_separacao` que alimenta a tabela, nas cores de
   * estado do design-system (ouro = alvo, ciano = contaminante). O `viewBox` é medido na largura
   * real da caixa, então o texto sai em proporção 1:1 no primeiro paint; `max-width: 100%` no CSS
   * é o que impede o transbordamento horizontal em 360 px.
   *
   * Declarado: girar o aparelho não redesenha — as proporções ficam as do paint inicial.
   */
  function desenhar_curva(alvo, resp) {
    var c = resp.corpo;
    var pontos = (c.curva_separacao || []).filter(function (pt) {
      return typeof pt.ph === "number" && typeof pt.eficiencia_alvo === "number";
    });
    if (!pontos.length) {
      return;
    }
    var W = Math.max(280, Math.min(640, alvo.clientWidth || 320));
    var H = 210;
    var esq = 36;
    var topo = 12;
    var larg = W - esq - 10;
    var alt = H - topo - 26;
    var ph0 = pontos[0].ph;
    var ph1 = pontos[pontos.length - 1].ph;
    var span = ph1 - ph0 || 1;
    var px = function (v) {
      return esq + ((v - ph0) / span) * larg;
    };
    var py = function (v) {
      return topo + alt - (Math.max(0, Math.min(100, v)) / 100) * alt;
    };
    var metal_alvo = (($("in-alvo") || {}).value || "alvo").trim().toUpperCase();
    var metal_cont = (($("in-cont") || {}).value || "contaminante").trim().toUpperCase();
    var grade = "";
    [0, 25, 50, 75, 100].forEach(function (v) {
      var y = py(v);
      grade +=
        '<line class="m40-curva-grade" x1="' + esq + '" y1="' + y.toFixed(1) +
        '" x2="' + (esq + larg) + '" y2="' + y.toFixed(1) + '"/>' +
        '<text class="m40-curva-eixo" x="' + (esq - 5) + '" y="' + (y + 3).toFixed(1) +
        '" text-anchor="end">' + v + "%</text>";
    });
    var degrau = span > 8 ? 2 : span > 4 ? 1 : 0.5;
    for (var t = Math.ceil(ph0 / degrau) * degrau; t <= ph1 + 1e-9; t += degrau) {
      var x = px(t);
      grade +=
        '<line class="m40-curva-grade" x1="' + x.toFixed(1) + '" y1="' + topo +
        '" x2="' + x.toFixed(1) + '" y2="' + (topo + alt) + '"/>' +
        '<text class="m40-curva-eixo" x="' + x.toFixed(1) + '" y="' + (topo + alt + 14) +
        '" text-anchor="middle">' + valor_formatado(t) + "</text>";
    }
    function trajeto(campo) {
      return pontos
        .map(function (pt) {
          return px(pt.ph).toFixed(1) + "," + py(pt[campo]).toFixed(1);
        })
        .join(" ");
    }
    var base = py(0).toFixed(1);
    var area =
      '<polygon class="m40-curva-area" points="' + px(ph0).toFixed(1) + "," + base +
      " " + trajeto("eficiencia_alvo") + " " + px(ph1).toFixed(1) + "," + base + '"/>';
    var marca = "";
    if (typeof c.ph_otimo === "number" && c.ph_otimo >= ph0 && c.ph_otimo <= ph1) {
      var melhor = pontos.reduce(function (a, b) {
        return Math.abs(b.ph - c.ph_otimo) < Math.abs(a.ph - c.ph_otimo) ? b : a;
      });
      var xm = px(c.ph_otimo).toFixed(1);
      marca =
        '<line class="m40-curva-marca" x1="' + xm + '" y1="' + topo +
        '" x2="' + xm + '" y2="' + (topo + alt) + '"/>' +
        '<circle class="m40-curva-ponto" cx="' + xm +
        '" cy="' + py(melhor.eficiencia_alvo).toFixed(1) + '" r="4"/>';
    }
    var fig = document.createElement("div");
    fig.className = "m40-curva";
    fig.innerHTML =
      '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' +
      esc("Curva de separacao entre " + metal_alvo + " e " + metal_cont + " ao longo do pH") + '">' +
      '<defs><linearGradient id="m40-grad-alvo" x1="0" y1="0" x2="0" y2="1">' +
      '<stop class="m40-curva-alta" offset="0"/><stop class="m40-curva-baixa" offset="1"/>' +
      "</linearGradient></defs>" + grade + area + marca +
      '<polyline class="m40-curva-alvo" points="' + trajeto("eficiencia_alvo") + '"/>' +
      '<polyline class="m40-curva-cont" points="' + trajeto("eficiencia_contaminante") + '"/>' +
      "</svg>" +
      '<p class="m40-curva-legenda">' +
      '<span class="m40-leg-alvo"><i></i>' + esc(metal_alvo) + " (alvo) — eficiência %</span>" +
      '<span class="m40-leg-cont"><i></i>' + esc(metal_cont) + " (contaminante) — eficiência %</span>" +
      (marca ? '<span class="m40-leg-melhor"><i></i>pH ótimo ' + valor_formatado(c.ph_otimo) + "</span>" : "") +
      "</p>";
    alvo.appendChild(fig);

    // Os pontos da varredura ficam dobrados: a curva já mostra a forma, a tabela mostra o número.
    var pontos_el = document.createElement("details");
    pontos_el.className = "m40-pontos";
    var resumo = document.createElement("summary");
    resumo.textContent = "Os " + pontos.length + " pontos da varredura, número por número";
    pontos_el.appendChild(resumo);
    var tab = document.createElement("table");
    tab.className = "m40-tabela";
    var thead = "<tr><th>pH</th><th>alvo %</th><th>contaminante %</th></tr>";
    var linhas = pontos
      .slice(0, 40)
      .map(function (pt) {
        return "<tr><td>" + valor_formatado(pt.ph) + "</td><td>" +
          valor_formatado(pt.eficiencia_alvo) + "</td><td>" +
          valor_formatado(pt.eficiencia_contaminante) + "</td></tr>";
      })
      .join("");
    tab.innerHTML = thead + linhas;
    pontos_el.appendChild(tab);
    if (pontos.length > 40) {
      var nota = document.createElement("p");
      nota.className = "m40-dica";
      nota.textContent = "curva completa: " + pontos.length + " pontos (40 na tabela).";
      pontos_el.appendChild(nota);
    }
    alvo.appendChild(pontos_el);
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
    ["massa_naoh_kg", "massa_cal_kg", "moles_oh_necessarias", "moles_oh_neutralizacao", "moles_oh_precipitacao"].forEach(function (k) {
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
    grade.appendChild(cartao("pureza final %", valor_formatado(c.pureza_atingida)));
    grade.appendChild(cartao("NaOH kg", valor_formatado(c.consumo_naoh_kg)));
    alvo.appendChild(grade);
    var est = c.configuracao_otima || [];
    if (est.length) {
      var tab = document.createElement("table");
      tab.className = "m40-tabela";
      tab.innerHTML =
        "<tr><th>#</th><th>pH</th><th>metal alvo</th></tr>" +
        est
          .map(function (e, i) {
            return (
              "<tr><td>" +
              (i + 1) +
              "</td><td>" +
              valor_formatado(e.ph) +
              "</td><td>" +
              valor_formatado(e.metal_alvo) +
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
    registrar_log("calculando: " + titulo);
    pedir(op, dados).then(function (resp) {
      quem.disabled = false;
      desenhador(alvo, resp);
      var ms = resp.ms || Date.now() - inicio;
      if (resp.ok) {
        registrar_log(titulo + " concluído em " + ms + " ms", "ok");
        marcar_passo(PASSO_DA_OPERACAO[op]);
        guardarRegistro({
          ts: Date.now(),
          op: op,
          titulo: titulo,
          dados: dados,
          ms: ms,
        });
      } else {
        registrar_log(
          titulo + " recusado pelo motor: " + ((resp.corpo || {}).codigo || "sem.codigo"),
          "ruim"
        );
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
      registrar_log("histórico apagado neste aparelho", "alerta");
    });

    Array.prototype.forEach.call(document.querySelectorAll("nav.m40-abas button"), function (b) {
      b.addEventListener("click", function () {
        ir_para(b.getAttribute("data-painel"));
      });
    });
  }

  /* ------------------------------------------------- palco esquemático do processo E.T.E. */
  // O mapa liga a aba à estação que ela está atuando. `historico` fica de fora de propósito:
  // não é estação do processo, e a nota sob a faixa já diz isso — acender um cartão à toa
  // ensinaria que guardar conta é etapa do refino. O destaque só pode nascer aqui porque
  // `ir_para` é o único caminho que troca de painel; em qualquer outro lugar o mapa ficaria
  // preso numa aba só. Definido antes de `ir_para` para que a guarda que lê o corpo dessa
  // função continue vendo o array de painéis como primeira ocorrência.
  var PALCO_DA_ABA = { roteiro: 1, "ph-otimo": 2, dosagem: 3, cascata: 4 };

  /* No telemóvel a faixa rola na horizontal e o cartão aceso vem para o centro: sem isto o aluno
     troca de aba e o destaque fica fora da vista, justamente quando ele precisa ver onde está na
     cadeia. O caminho é o `scrollLeft` da trilha e nunca `scrollIntoView`, porque este rola a
     página junto — no carregamento puxaria o palco para dentro da tela e o aluno perderia o
     cabeçalho. No desktop a trilha não rola e a função não faz nada. */
  function centralizar_palco(li) {
    var trilha = li && li.parentElement;
    if (!trilha || trilha.scrollWidth <= trilha.clientWidth) {
      return;
    }
    var fora = li.getBoundingClientRect().left - trilha.getBoundingClientRect().left;
    trilha.scrollLeft += fora - (trilha.clientWidth - li.offsetWidth) / 2;
  }

  function acender_palco(painel) {
    var alvo = PALCO_DA_ABA[painel];
    Array.prototype.forEach.call(
      document.querySelectorAll(".m40-palco-trilha .m40-estacao"),
      function (li) {
        var atual = li.getAttribute("data-estacao") === String(alvo);
        li.classList.toggle("m40-estacao-atual", atual);
        if (atual) {
          li.setAttribute("aria-current", "step");
          centralizar_palco(li);
        } else {
          li.removeAttribute("aria-current");
        }
      }
    );
  }

  function ir_para(painel) {
    Array.prototype.forEach.call(document.querySelectorAll("nav.m40-abas button"), function (b) {
      b.setAttribute("aria-selected", String(b.getAttribute("data-painel") === painel));
    });
    ["roteiro", "ph-otimo", "dosagem", "cascata", "historico"].forEach(function (nome) {
      var el = $("painel-" + nome);
      if (el) {
        el.hidden = nome !== painel;
      }
    });
    if (painel === "historico") {
      mostrarHistorico();
      if (passos_feitos() > 0) {
        marcar_passo(5);
      }
    }
    acender_palco(painel);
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

  /* ------------------------------------------------------------- roteiro de estudo */
  // O placar só acende pelo que aconteceu de verdade: um passo é marcado quando o cálculo
  // correspondente devolveu `ok` (ou quando o par foi escolhido), não quando o texto foi lido.
  var feitos = {};
  var ultimo_ph = null;
  var PASSO_DA_OPERACAO = { ph_otimo: 2, dosagem: 3, otimizar: 4 };

  function passos_feitos() {
    return Object.keys(feitos).length;
  }

  function marcar_passo(n) {
    var chave = String(n);
    if (!n || feitos[chave]) {
      return;
    }
    feitos[chave] = true;
    var li = document.querySelector('.m40-passo[data-passo="' + chave + '"]');
    if (li) {
      li.setAttribute("data-feito", "true");
    }
    var placar = $("roteiro-placar");
    if (placar) {
      chip(placar, passos_feitos() + " de 5 passos feitos", passos_feitos() === 5 ? "ok" : null);
    }
    pintar_trilha();
    registrar_log(
      "roteiro: passo " + n + " de 5 concluído (" + passos_feitos() + "/5)",
      passos_feitos() === 5 ? "ok" : null
    );
  }

  function aviso(texto) {
    var el = $("roteiro-aviso");
    if (!el) {
      return;
    }
    el.hidden = false;
    chip(el, texto, "alerta");
    setTimeout(function () {
      el.hidden = true;
    }, 5000);
  }

  function escolher_par(b) {
    $("in-alvo").value = b.getAttribute("data-alvo");
    $("in-cont").value = b.getAttribute("data-cont");
    Array.prototype.forEach.call(document.querySelectorAll("button.m40-par"), function (o) {
      o.setAttribute("aria-pressed", String(o === b));
    });
    marcar_passo(1);
  }

  function disparar(botao) {
    var b = $(botao);
    if (b.disabled) {
      aviso("o motor ainda está carregando — tente de novo em instantes");
      return false;
    }
    b.click();
    return true;
  }

  function mistura_do_par() {
    var alvo = $("in-alvo").value.trim().toUpperCase() || "Nd";
    var cont = $("in-cont").value.trim().toUpperCase() || "Mg";
    return alvo + "=0.02, " + cont + "=0.005";
  }

  function ligar_roteiro() {
    Array.prototype.forEach.call(document.querySelectorAll("button.m40-par"), function (b) {
      b.addEventListener("click", function () {
        escolher_par(b);
      });
    });
    $("btn-passo-ph").addEventListener("click", function () {
      ir_para("ph-otimo");
      if (!disparar("btn-ph")) {
        ir_para("roteiro");
      }
    });
    $("btn-ver-ph").addEventListener("click", function () {
      ir_para("ph-otimo");
    });
    $("btn-passo-dos").addEventListener("click", function () {
      if (ultimo_ph !== null) {
        // O varredor anda de 0,1 em 0,1: arredondar devolve o degrau real e limpa o lixo binário
        // que senão apareceria no campo, no histórico e na conversa com o aluno.
        definir_ph1(Math.round(ultimo_ph * 10) / 10);
      }
      // Sem composição no campo, a dosagem só neutraliza e o aluno nunca vê a parcela de precipitação.
      if (!$("in-comp-dos").value.trim()) {
        $("in-comp-dos").value = mistura_do_par();
      }
      var ph0 = parseFloat($("in-ph0").value);
      if (!isNaN(ph0) && parseFloat($("in-ph1").value) <= ph0) {
        // Dosagem calcula subida com base; descida pede ácido. Ficar no roteiro é o que mantém
        // o aviso legível -- no painel da Dosagem o chip mora numa aba oculta.
        aviso("a Dosagem só sobe o pH: baixe o pH inicial para a sua polpa ou escolha um pH alvo maior");
        return;
      }
      ir_para("dosagem");
      if (!disparar("btn-dos")) {
        ir_para("roteiro");
      }
    });
    $("btn-passo-cas").addEventListener("click", function () {
      $("in-alvo-cas").value = $("in-alvo").value.trim().toUpperCase() || "Nd";
      $("in-comp-cas").value = mistura_do_par();
      ir_para("cascata");
      if (!disparar("btn-cas")) {
        ir_para("roteiro");
      }
    });
    $("btn-ver-hist").addEventListener("click", function () {
      ir_para("historico");
    });
  }

  /* ------------------------------------------------------------- servidor × local */
  function conferirSaude() {
    pedir("health", {}).then(function (resp) {
      if (!resp.ok) {
        var codigo = (resp.corpo || {}).codigo || "indisponível";
        chip($("estado-nucleo"), "núcleo: " + codigo, "ruim");
        registrar_log("núcleo indisponível: " + codigo, "ruim");
        return;
      }
      var c = resp.corpo;
      chip($("estado-nucleo"), "núcleo: " + c.metais + " metais", "ok");
      registrar_log(
        "núcleo: " + c.metais + " metais e " + (c.perfis || []).length + " perfis de carga",
        "ok"
      );
      // O roteiro cita a tabela real do pacote: contar no núcleo é o que impede o texto
      // didático de envelhecer quando um metal ou um perfil entra no `etecore`.
      var metais = $("roteiro-metais");
      if (metais) {
        metais.textContent = c.metais;
      }
      var perfis = $("roteiro-perfis");
      if (perfis && c.perfis && c.perfis.length) {
        perfis.textContent = c.perfis.join(", ");
      }
      comparar_com_servidor(c);
    });
  }

  function comparar_com_servidor(local) {
    if (!navigator.onLine) {
      chip($("estado-paridade"), "paridade: só local (sem rede)");
      registrar_log("paridade: só local (sem rede)");
      return;
    }
    fetch("../api/health", { cache: "no-store" })
      .then(function (r) {
        if (r.status === 404) {
          // Deploy estático (Pages): nao existe servidor de paridade; um alerta
          // permanente poluiria a experiencia PWA, entao o chip informa sem acusar.
          chip($("estado-paridade"), "paridade: sem servidor neste deploy");
          registrar_log("paridade: sem servidor neste deploy (estatico)");
          return undefined;
        }
        return r.ok ? r.json() : null;
      })
      .then(function (srv) {
        if (srv === undefined) {
          return;
        }
        if (!srv || !srv.digests) {
          chip($("estado-paridade"), "paridade: servidor ausente");
          registrar_log("paridade: servidor ausente", "alerta");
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
        registrar_log(
          iguais ? "paridade: mesmos digestos do servidor" : "paridade: dados DIFEREM do servidor",
          iguais ? "ok" : "ruim"
        );
      })
      .catch(function () {
        chip($("estado-paridade"), "paridade: servidor inacessível");
        registrar_log("paridade: servidor inacessível", "alerta");
      });
  }

  /* ------------------------------------------------------------------------ boot */
  var revisao_lote = "";
  var versao_base = ($("rodape-versao") || {}).textContent || "";

  // O número do produto nasce estático no HTML; o lote assinado só o Service Worker conhece.
  // Sem lote, a linha fica só com o número — nunca com um travessão no lugar do que já é sabido.
  function pinta_versao() {
    var el = $("rodape-versao");
    if (el) {
      el.textContent = versao_base + (revisao_lote ? " · lote " + revisao_lote : "");
    }
  }

  function pintar_rede() {
    var ligado = navigator.onLine;
    chip($("estado-rede"), ligado ? "rede: on-line" : "rede: fora de linha", ligado ? "ok" : "ruim");
    registrar_log(ligado ? "rede: on-line" : "rede: fora de linha", ligado ? "ok" : "ruim");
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
      if (m.revisao && m.revisao !== revisao_lote) {
        revisao_lote = m.revisao;
        pinta_versao();
        registrar_log("lote assinado: " + m.revisao, "ok");
      }
      if (typeof m.guardados !== "number" || typeof m.total !== "number" || !m.faltando) {
        chip(el, "cache: " + (m.revisao || "?") + " (sem contagem)", "alerta",
          "O Service Worker respondeu sem o resultado do pré-cache.");
        registrar_log("cache: " + (m.revisao || "?") + " sem contagem do pré-cache", "alerta");
        return;
      }
      var falta = m.faltando.length;
      var aviso = falta
        ? "Fora do cache: " + m.faltando.slice(0, 4).join(", ") + (falta > 4 ? " (+" + (falta - 4) + ")" : "")
        : m.total + " arquivos conferidos byte a byte antes de entrar no cache.";
      if (falta) {
        chip(el, "cache: " + m.guardados + "/" + m.total + " · faltam " + falta, "alerta", aviso);
        registrar_log("cache: " + m.guardados + "/" + m.total + " · faltam " + falta, "alerta");
      } else {
        chip(el, "cache: " + m.total + "/" + m.total + " · " + (m.revisao || "?"), "ok", aviso);
        registrar_log("cache: " + m.total + "/" + m.total + " arquivos conferidos byte a byte", "ok");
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
        registrar_log("cache: indisponível — " + (exc && exc.message || exc), "ruim");
        console.warn("service worker:", exc);
      });
  } else {
    chip($("estado-cache"), "cache: sem SW", "ruim");
    registrar_log("cache: sem service worker neste navegador", "ruim");
  }

  // ── Cartao de instalacao PWA (mesmo padrao do Circuito Ferradura) ──────────
  // O navegador so oferece o app quando cumpre os criterios dele; sem o evento,
  // iOS recebe a instrucao manual uma vez. O aviso de estado funciona em
  // qualquer origem porque nao depende do worker.
  var pedido_instalacao = null;
  var caixa_pwa = null;
  var status_pwa = null;
  var cartao_pwa = null;
  var titulo_pwa = null;
  var texto_pwa = null;
  var modo_pwa = "";

  function leia_local(chave) {
    try {
      return localStorage.getItem(chave);
    } catch (erro) {
      return null;
    }
  }

  function grave_local(chave, valor) {
    try {
      localStorage.setItem(chave, valor);
    } catch (erro) {
      /* aba privada ou origem sem armazenamento: segue sem memoria */
    }
  }

  function pwa_ja_instalado() {
    return (
      window.matchMedia("(display-mode: standalone)").matches ||
      navigator.standalone === true
    );
  }

  function pwa_eh_ios() {
    return (
      /iPad|iPhone|iPod/.test(navigator.userAgent || "") ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)
    );
  }

  function pintar_pwa() {
    if (!status_pwa) {
      return;
    }
    if (pwa_ja_instalado() || leia_local("m40_pwa_instalado") === "1") {
      status_pwa.textContent = "PWA: instalado";
      status_pwa.classList.remove("m40-pwa-status--offline");
      return;
    }
    status_pwa.textContent = navigator.onLine ? "PWA: online" : "PWA: modo offline local";
    status_pwa.classList.toggle("m40-pwa-status--offline", !navigator.onLine);
  }

  function mostrar_cartao_pwa(tipo, cab, corpo) {
    if (!cartao_pwa) {
      return;
    }
    modo_pwa = tipo;
    titulo_pwa.textContent = cab;
    texto_pwa.textContent = corpo;
    cartao_pwa.hidden = false;
  }

  function fechar_cartao_pwa() {
    if (!cartao_pwa) {
      return;
    }
    cartao_pwa.hidden = true;
    if (modo_pwa === "ios") {
      grave_local("m40_pwa_dica_ios", "1");
    }
  }

  function instalar_pwa() {
    if (!pedido_instalacao) {
      return;
    }
    pedido_instalacao.prompt();
    pedido_instalacao.userChoice
      .then(function (escolha) {
        pedido_instalacao = null;
        cartao_pwa.hidden = true;
        if (escolha && escolha.outcome === "accepted") {
          grave_local("m40_pwa_instalado", "1");
          pintar_pwa();
          registrar_log("instalacao PWA aceita pelo navegador", "ok");
        }
      })
      .catch(function () {
        cartao_pwa.hidden = true;
      });
  }

  function oferecer_pwa() {
    if (!cartao_pwa || pwa_ja_instalado() || leia_local("m40_pwa_instalado") === "1") {
      return;
    }
    if (pedido_instalacao) {
      mostrar_cartao_pwa(
        "prompt",
        "Instalar o Minerador 4.0",
        "Abre como aplicativo na tela inicial e continua funcionando sem internet depois do primeiro carregamento."
      );
      return;
    }
    if (pwa_eh_ios() && leia_local("m40_pwa_dica_ios") !== "1") {
      mostrar_cartao_pwa(
        "ios",
        "Instalar no iPhone ou iPad",
        "Toque no botao Compartilhar e depois em Adicionar Tela de Inicio."
      );
    }
  }

  function construir_pwa() {
    if (caixa_pwa || !document.body) {
      return;
    }

    caixa_pwa = document.createElement("div");
    caixa_pwa.className = "m40-pwa-aviso";

    status_pwa = document.createElement("span");
    status_pwa.className = "m40-pwa-status";
    status_pwa.id = "m40-pwa-status";
    status_pwa.setAttribute("role", "status");
    status_pwa.setAttribute("aria-live", "polite");
    caixa_pwa.appendChild(status_pwa);

    cartao_pwa = document.createElement("div");
    cartao_pwa.className = "m40-pwa-instalar";
    cartao_pwa.hidden = true;

    titulo_pwa = document.createElement("p");
    titulo_pwa.className = "m40-pwa-instalar-titulo";
    cartao_pwa.appendChild(titulo_pwa);

    texto_pwa = document.createElement("p");
    texto_pwa.className = "m40-pwa-instalar-texto";
    cartao_pwa.appendChild(texto_pwa);

    var acoes = document.createElement("div");
    acoes.className = "m40-pwa-acoes";

    var botao = document.createElement("button");
    botao.type = "button";
    botao.className = "m40-pwa-botao";
    botao.textContent = "Instalar";
    botao.addEventListener("click", instalar_pwa);
    acoes.appendChild(botao);

    var fechar = document.createElement("button");
    fechar.type = "button";
    fechar.className = "m40-pwa-botao m40-pwa-fechar";
    fechar.setAttribute("aria-label", "Fechar aviso");
    fechar.textContent = "x";
    fechar.addEventListener("click", fechar_cartao_pwa);
    acoes.appendChild(fechar);

    cartao_pwa.appendChild(acoes);
    caixa_pwa.appendChild(cartao_pwa);
    document.body.appendChild(caixa_pwa);

    pintar_pwa();
    window.addEventListener("online", pintar_pwa);
    window.addEventListener("offline", pintar_pwa);
    oferecer_pwa();
  }

  window.addEventListener("beforeinstallprompt", function (evento) {
    evento.preventDefault();
    pedido_instalacao = evento;
    oferecer_pwa();
  });

  window.addEventListener("appinstalled", function () {
    pedido_instalacao = null;
    grave_local("m40_pwa_instalado", "1");
    if (cartao_pwa) {
      cartao_pwa.hidden = true;
    }
    pintar_pwa();
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", construir_pwa);
  } else {
    construir_pwa();
  }

  abrirDB()
    .then(mostrarHistorico)
    .catch(function (exc) {
      var ul = $("hist");
      ul.textContent = "Histórico indisponível: " + exc.message;
      registrar_log("histórico indisponível: " + exc.message, "ruim");
    });

  ajustar_registro();
  QUERIE_TELEMOVEL.addEventListener("change", ajustar_registro);
  ligar_botoes();
  ligar_roteiro();
  ligar_deslizador();
  pintar_rede();
  ir_para((location.hash || "#ph-otimo").slice(1));
  // Os botões só acendem quando o worker avisa "pronto": um pedido antes do boot
  // responderia 503 e o usuário veria um erro que não é dele.
  habilitar(false);
  worker.postMessage({ tipo: "arranque" });
})();
