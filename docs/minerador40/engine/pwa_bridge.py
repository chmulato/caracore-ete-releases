"""
A ponte que o Web Worker chama dentro do Pyodide: uma função, entrada e saída textuais.

``despacho(blob_json) -> blob_json``. Texto entra e texto sai de propósito: passando
dict pelo muro JS/Python ficariam proxies vivos no GC do Pyodide a cada cálculo, e o
memory leak só apareceria depois de dezenas de simulações no telemóvel.

Por que isto não reimplementa nada:

* ``validators`` e ``json_estruto`` são cópias literais dos módulos que a API Flask usa
  (geradas por ``scripts/gera_pwa.py``). Faixas, defaults e a sentinela ``-Infinity``
  tratam igual dos dois lados — é a paridade de contrato que a Etapa 2 pede.
* ``etecore`` é o mesmo pacote do desktop, lido do FS do navegador.

Formato da resposta — igual ao da borda HTTP para a tela não ter duas regras:

    {"ok": true,  "status": 200, "corpo": {...}}
    {"ok": false, "status": 400, "corpo": {"erro": ..., "codigo": ..., "campo": ...}}
"""

import json

from etecore.cascade import CalculadorReagentes, CascataRefino, MotorSeparacao
from etecore.errors import (
    EteCoreError,
    MetalDesconhecido,
    ModoDesconhecido,
    ParametroInvalido,
    PerfilDesconhecido,
)
from etecore.refdata import referencia
from json_edge import json_estruto
from validators import (
    ValidationError,
    parse_non_negative,
    parse_percent,
    parse_ph,
    parse_positive,
    parse_str,
)

# Mesma tupla de `minerador_40/routes/separacao.py`: entrada ruim é 400, o resto é nosso.
ERROS_DE_ENTRADA = (ParametroInvalido, MetalDesconhecido, PerfilDesconhecido, ModoDesconhecido)

MAX_METAIS = 40
VERSION = "pwa-bridge/1"

_RESPOSTA_SEM_NUCLEO = "núcleo indisponível nesta bancada"


def _ok(corpo):
    return {"ok": True, "status": 200, "corpo": json_estruto(corpo)}


def _recusa(exc):
    # `corpo` repete o `ok` de propósito: é o corpo exato que `api_error` serve na borda
    # Flask, e manter os dois iguais é o que `scripts/pwa_paro.py` pode comparar.
    return {
        "ok": False,
        "status": 400,
        "corpo": {
            "ok": False,
            "erro": str(exc),
            "codigo": getattr(exc, "codigo", "pedido.invalido"),
        },
    }


def _falha_nossa(exc):
    return {
        "ok": False,
        "status": 500,
        "corpo": {
            "ok": False,
            "erro": str(exc),
            "codigo": getattr(exc, "codigo", "nucleo.indisponivel"),
        },
    }


def _valido_blob(blob):
    """JSON do worker é entrada de usuário: nada de exceção cruzando para o JS."""
    if not isinstance(blob, str) or len(blob) > 200_000:
        raise ValidationError("payload ausente ou acima de 200 KB.", field="payload")
    try:
        data = json.loads(blob)
    except ValueError as exc:
        raise ValidationError("payload não é JSON válido: %s" % exc, field="payload")
    if not isinstance(data, dict):
        raise ValidationError("payload deve ser um objeto.", field="payload")
    return data


def _exige_metal(simbolo):
    """Fora da tabela de solubilidade: 400 com código, como na borda HTTP.

    Devolve o símbolo **como a tabela o escreve**, porque a comparação daqui é
    case-insensitive e a consulta do núcleo não é: `etecore/cascade.py` levanta `ValueError`
    para `ND`. Medido em navegador em 2026-12-16 — a casca manda `ND` (o campo tem
    `autocapitalize="characters"` e o `boot.js` faz `.toUpperCase()`) e a aba principal
    estourava o traceback na tela em vez de calcular.
    """
    for escrito in referencia().simbolos:
        if escrito.upper() == simbolo.upper():
            return escrito
    raise MetalDesconhecido(simbolo)


def _composicao(bruto, campo):
    """Mesma validação item a item de `routes/separacao.py:_composicao`."""
    if not isinstance(bruto, list) or not bruto:
        raise ValidationError(
            'Campo "%s" deve ser uma lista não vazia de {"simbolo": ..., "concentracao_mol_l": ...}.'
            % campo,
            field=campo,
        )
    if len(bruto) > MAX_METAIS:
        raise ValidationError(
            "Campo '%s' excede %d metais (recebido: %d)." % (campo, MAX_METAIS, len(bruto)),
            field=campo,
        )
    saida = []
    for i, item in enumerate(bruto):
        nome = "%s[%d]" % (campo, i)
        if not isinstance(item, dict):
            raise ValidationError("Campo '%s' deve ser um objeto." % nome, field=nome)
        simbolo = parse_str(item.get("simbolo"), nome + ".simbolo", max_length=4)
        if not simbolo:
            raise ValidationError("Campo '%s.simbolo' é obrigatório." % nome, field=nome + ".simbolo")
        saida.append(
            {
                "simbolo": simbolo,
                "concentracao_mol_l": parse_non_negative(
                    item.get("concentracao_mol_l"),
                    nome + ".concentracao_mol_l",
                    max_value=1_000.0,
                ),
            }
        )
    return saida


def _health(_data):
    ref = referencia()
    from etecore.teaching import MODOS

    return _ok(
        {
            "ok": True,
            "app": "Minerador 4.0 (offline)",
            "nucleo": "etecore",
            "ponte": VERSION,
            "modos": list(MODOS),
            "metais": len(ref.simbolos),
            "perfis": ref.nomes_perfis(),
            "digests": {k: v[:16] for k, v in ref.digests().items()},
        }
    )


def _ph_otimo(data):
    metal_alvo = parse_str(data.get("metal_alvo"), "metal_alvo", max_length=4)
    if not metal_alvo:
        raise ValidationError("Campo 'metal_alvo' é obrigatório.", field="metal_alvo")
    metal_contaminante = parse_str(
        data.get("metal_contaminante"), "metal_contaminante", max_length=4
    )
    if not metal_contaminante:
        raise ValidationError(
            "Campo 'metal_contaminante' é obrigatório.", field="metal_contaminante"
        )
    concentracao_alvo = parse_non_negative(
        data.get("concentracao_alvo_mol_l"), "concentracao_alvo_mol_l",
        default=0.01, max_value=1_000.0,
    )
    concentracao_cont = parse_non_negative(
        data.get("concentracao_contaminante_mol_l"), "concentracao_contaminante_mol_l",
        default=0.01, max_value=1_000.0,
    )
    volume_l = parse_positive(
        data.get("volume_l"), "volume_l", default=1.0, max_value=1_000_000.0
    )
    pureza_minima = parse_percent(data.get("pureza_minima"), "pureza_minima", default=80.0)
    tipo_precipitado = parse_str(
        data.get("tipo_precipitado"), "tipo_precipitado",
        default="hidroxido", max_length=20, allowed=["hidroxido", "oxalato"],
    )
    passo_ph = parse_positive(data.get("passo_ph"), "passo_ph", default=0.1, max_value=1.0)

    metal_alvo = _exige_metal(metal_alvo)
    metal_contaminante = _exige_metal(metal_contaminante)
    return _ok(
        MotorSeparacao().encontrar_ph_otimo(
            metal_alvo,
            metal_contaminante,
            concentracao_alvo_mol_l=concentracao_alvo,
            concentracao_contaminante_mol_l=concentracao_cont,
            volume_l=volume_l,
            pureza_minima=pureza_minima,
            tipo_precipitado=tipo_precipitado,
            passo_ph=passo_ph,
        )
    )


def _dosagem(data):
    ph_inicial = parse_ph(data.get("ph_inicial"), "ph_inicial", default=7.0)
    ph_alvo = parse_ph(data.get("ph_alvo"), "ph_alvo", default=9.5)
    volume_l = parse_positive(
        data.get("volume_l"), "volume_l", default=1000.0, max_value=1_000_000.0
    )
    tipo_reagente = parse_str(
        data.get("tipo_reagente"), "tipo_reagente",
        default="naoh", max_length=10, allowed=["naoh", "cal"],
    )
    composicao = (
        _composicao(data["composicao"], "composicao")
        if data.get("composicao") is not None
        else None
    )
    for metal in composicao or []:
        metal["simbolo"] = _exige_metal(metal["simbolo"])
    return _ok(
        CalculadorReagentes().calcular_dosagem_ph(
            ph_inicial, ph_alvo, volume_l, tipo_reagente, composicao
        )
    )


def _otimizar(data):
    composicao = _composicao(data.get("composicao"), "composicao")
    metal_alvo = parse_str(data.get("metal_alvo"), "metal_alvo", max_length=4)
    if not metal_alvo:
        raise ValidationError("metal_alvo é obrigatório.", field="metal_alvo")
    pureza_meta = parse_percent(data.get("pureza_meta"), "pureza_meta", default=99.9)
    max_estagios_raw = parse_positive(
        data.get("max_estagios"), "max_estagios", default=10.0, max_value=10.0
    )
    ph_min = parse_ph(data.get("ph_min"), "ph_min", default=5.0)
    ph_max = parse_ph(data.get("ph_max"), "ph_max", default=10.0)
    eficiencia_captura = parse_percent(
        data.get("eficiencia_captura"), "eficiencia_captura", default=95.0
    ) / 100.0

    metal_alvo = _exige_metal(metal_alvo)
    for metal in composicao:
        metal["simbolo"] = _exige_metal(metal["simbolo"])
    return _ok(
        CascataRefino().otimizar_cascata(
            composicao,
            metal_alvo,
            pureza_meta=pureza_meta,
            ph_min=ph_min,
            ph_max=ph_max,
            eficiencia_captura=eficiencia_captura,
            max_estagios=int(max_estagios_raw),
        )
    )


OPS = {"health": _health, "ph_otimo": _ph_otimo, "dosagem": _dosagem, "otimizar": _otimizar}


def despacho(blob):
    """Ponto único de entrada do worker. Nunca levanta: erro vira corpo com ``codigo``."""
    try:
        data = _valido_blob(blob)
        op = data.get("op")
        if op not in OPS:
            raise ValidationError(
                "Operação desconhecida: %r (usar %s)." % (op, sorted(OPS)), field="op"
            )
        return json.dumps(OPS[op](data.get("dados") or {}), ensure_ascii=False)
    except ValidationError as exc:
        corpo = {"ok": False, "erro": exc.message, "codigo": "pedido.invalido"}
        if exc.field:
            corpo["campo"] = exc.field
        return json.dumps({"ok": False, "status": 400, "corpo": corpo}, ensure_ascii=False)
    except ERROS_DE_ENTRADA as exc:
        return json.dumps(_recusa(exc), ensure_ascii=False)
    except EteCoreError as exc:
        return json.dumps(_falha_nossa(exc), ensure_ascii=False)
    except ImportError as exc:
        return json.dumps(
            {
                "ok": False,
                "status": 503,
                "corpo": {
                    "ok": False,
                    "erro": "%s: %s" % (_RESPOSTA_SEM_NUCLEO, exc),
                    "codigo": "nucleo.ausente",
                },
            },
            ensure_ascii=False,
        )
