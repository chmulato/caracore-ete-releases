/* Espaço de anúncio — portão de consentimento da casa.
   Nenhum script de terceiro é carregado antes de o visitante permitir.
   Sem consentimento, sem rede ou sem JS, o cartão permanece estático no lugar.
   A unidade do anúncio é lida de data-cc-ad-slot: sem ela, o cartão segue reservado. */
(function () {
    'use strict';
    var CARREGANDO = false;

    function cartoes() {
        return Array.prototype.slice.call(document.querySelectorAll('aside[data-cc-anuncio-pub]'));
    }
    function chave(el) {
        return 'cc_anuncio_' + (el.getAttribute('data-cc-anuncio-casa') || location.hostname);
    }
    function ler(k) {
        try { return localStorage.getItem(k); } catch (e) { return null; }
    }
    function gravar(k, v) {
        try { localStorage.setItem(k, v); return true; } catch (e) { return false; }
    }
    /* Casas que já têm faixa própria informam a chave via data-cc-anuncio-consent="chave=valor". */
    function faixaAceita(el) {
        var sim = false;
        (el.getAttribute('data-cc-anuncio-consent') || '').split(',').forEach(function (par) {
            var p = par.split('=');
            if (p.length === 2 && ler(p[0]) === p[1]) { sim = true; }
        });
        return sim;
    }
    function carregarScript(pub) {
        if (CARREGANDO) { return; }
        CARREGANDO = true;
        var s = document.createElement('script');
        s.async = true;
        s.crossOrigin = 'anonymous';
        s.src = 'https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=' + pub;
        document.head.appendChild(s);
    }
    function unidade(el) {
        var slot = el.getAttribute('data-cc-ad-slot');
        if (!slot) { return; }
        var ins = document.createElement('ins');
        ins.className = 'adsbygoogle';
        ins.style.display = 'block';
        ins.setAttribute('data-ad-client', el.getAttribute('data-cc-anuncio-pub'));
        ins.setAttribute('data-ad-slot', slot);
        ins.setAttribute('data-ad-format', 'auto');
        ins.setAttribute('data-full-width-responsive', 'true');
        el.appendChild(ins);
        try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (e) { /* unidade indisponível */ }
    }
    function botao(el, rotulo, acao) {
        var velho = el.querySelector('[data-cc-anuncio-botao]');
        if (velho && velho.parentNode) { velho.parentNode.removeChild(velho); }
        var n = document.createElement('button');
        n.type = 'button';
        n.className = 'cc-reserva-btn';
        n.setAttribute('data-cc-anuncio-botao', '');
        n.textContent = rotulo;
        n.addEventListener('click', acao);
        var estado = el.querySelector('[data-cc-anuncio-estado]');
        if (estado && estado.parentNode) { estado.parentNode.insertBefore(n, estado.nextSibling); }
    }
    function pintarAtivo(el) {
        var estado = el.querySelector('[data-cc-anuncio-estado]');
        if (estado) {
            estado.textContent = el.getAttribute('data-cc-ad-slot')
                ? 'Anúncios permitidos: o Google pode preencher este espaço.'
                : 'Anúncios permitidos. A casa ainda não publicou a unidade deste espaço, então o cartão segue reservado.';
        }
        botao(el, 'Desativar anúncios', function () {
            gravar(chave(el), 'negado');
            location.reload();
        });
        unidade(el);
    }
    function ligar() {
        var el = document.querySelector('aside[data-cc-anuncio-pub]');
        if (!el) { return; }
        carregarScript(el.getAttribute('data-cc-anuncio-pub'));
        cartoes().forEach(pintarAtivo);
    }
    function iniciar() {
        var todos = cartoes();
        if (!todos.length) { return; }
        var el = todos[0];
        var opto = ler(chave(el));
        if (opto === 'permitido' || (opto === null && faixaAceita(el))) {
            ligar();
            return;
        }
        todos.forEach(function (c) {
            botao(c, 'Permitir anúncios', function () {
                gravar(chave(c), 'permitido');
                ligar();
            });
        });
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', iniciar);
    } else {
        iniciar();
    }
})();
