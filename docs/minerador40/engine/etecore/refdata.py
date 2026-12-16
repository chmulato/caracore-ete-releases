"""
Dados de referência do núcleo: solubilidade, perfis de feedstock e constantes.

A fonte é `etecore/data/*.json`, gerada por `scripts/gera_refdata.py` a partir do
código vivo e assinada com SHA-256 do conteúdo canónico. O digest é verificado na
carga: um JSON editado à mão sem regerar falha em vez de calcular com números
errados.

Este módulo é o único ponto do `etecore` que conhece dados. Não abre SQLite, não
escreve no diretório corrente e não depende de `sys.path` — é o que permite ao
mesmo núcleo correr no desktop e no navegador.

Durante a transição, `Referencia.get_solubility_params` mantém o contrato de
9 chaves e o `None` de `DatabaseManagerTerrasRaras`, para que os pontos de chamada
herdados de `engine_v2.py` não mudem de comportamento.
"""

import copy
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .errors import (
    DadosReferenciaDigest,
    DadosReferenciaErro,
    MetalDesconhecido,
    PerfilDesconhecido,
)

DADOS = Path(__file__).resolve().parent / "data"
FORMATO = "etecore-refdata/1"

METAIS = "metais_solubilidade.json"
PERFIS = "perfis_feedstock.json"
CONSTANTES = "constantes.json"


def _canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(dados) -> str:
    return hashlib.sha256(_canon(dados).encode("utf-8")).hexdigest()


def carregar(nome: str) -> Dict[str, Any]:
    """Lê um ficheiro assinado e confirma o digest; erro nomeado em vez de número mudo."""
    caminho = DADOS / nome
    try:
        blob = json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DadosReferenciaErro("ficheiro de referência ausente: %s" % caminho) from exc
    except (OSError, ValueError) as exc:
        raise DadosReferenciaErro(
            "ficheiro de referência ilegível (%s): %s" % (nome, exc)
        ) from exc
    if blob.get("formato") != FORMATO:
        raise DadosReferenciaErro(
            "%s tem formato '%s', esperava '%s'" % (nome, blob.get("formato"), FORMATO)
        )
    dados = blob.get("dados")
    if dados is None:
        raise DadosReferenciaErro("%s não tem bloco 'dados'" % nome)
    assinado = blob.get("digest_sha256")
    calculado = _digest(dados)
    if assinado != calculado:
        raise DadosReferenciaDigest(
            "%s: digest assinado %s não bate com o conteúdo %s. Regenerar com "
            "`python scripts/gera_refdata.py`." % (nome, assinado, calculado)
        )
    return dados


class Referencia:
    """Vista imutável dos dados de referência usada por toda a química."""

    def __init__(self, metais=None, perfis=None, constantes=None):
        self._metais = metais if metais is not None else carregar(METAIS)
        self._perfis = perfis if perfis is not None else carregar(PERFIS)
        self._constantes = constantes if constantes is not None else carregar(CONSTANTES)
        self._por_simbolo = {m["simbolo"]: m for m in self._metais}

    # ---------------------------------------------------------------- metais
    def solubilidade(self, simbolo: str) -> Dict[str, Any]:
        """Os 9 parâmetros do elemento; erro nomeado se ele não está na tabela."""
        metal = self._por_simbolo.get(simbolo)
        if metal is None:
            raise MetalDesconhecido(simbolo)
        return dict(metal)

    def get_solubility_params(self, simbolo: str) -> Optional[Dict[str, Any]]:
        """Compatibilidade com `DatabaseManagerTerrasRaras`: devolve None se falta."""
        metal = self._por_simbolo.get(simbolo)
        return dict(metal) if metal is not None else None

    def todos_metais(self) -> List[Dict[str, Any]]:
        return [dict(m) for m in self._metais]

    @property
    def simbolos(self):
        return sorted(self._por_simbolo)

    # ---------------------------------------------------------------- perfis
    def nomes_perfis(self) -> List[str]:
        return list(self._perfis["nomes"])

    def perfil(self, nome: str) -> List[Dict[str, Any]]:
        composicoes = self._perfis["composicoes"]
        if nome not in composicoes:
            raise PerfilDesconhecido(nome, self.nomes_perfis())
        return [dict(l) for l in composicoes[nome]]

    # ------------------------------------------------------------ constantes
    def constantes(self, grupo: Optional[str] = None):
        if grupo is None:
            return copy.deepcopy(self._constantes)
        if grupo not in self._constantes:
            raise DadosReferenciaErro(
                "grupo de constantes '%s' não existe; disponíveis: %s"
                % (grupo, ", ".join(sorted(self._constantes)))
            )
        return copy.deepcopy(self._constantes[grupo])

    def dados_campo(self) -> Dict[str, Any]:
        return copy.deepcopy(self._constantes["campo"])

    def dados_mercado(self) -> Dict[str, Any]:
        return copy.deepcopy(self._constantes["mercado"])

    # ------------------------------------------------------------ proveniência
    def digests(self) -> Dict[str, str]:
        return {
            METAIS: _digest(self._metais),
            PERFIS: _digest(self._perfis),
            CONSTANTES: _digest(self._constantes),
        }

    def __repr__(self):
        return "<Referencia %s metais, %s perfis>" % (len(self._metais), len(self.nomes_perfis()))


_referencia: Optional[Referencia] = None


def referencia() -> Referencia:
    """Instância partilhada; a carga é feita no primeiro uso, não no import."""
    global _referencia
    if _referencia is None:
        _referencia = Referencia()
    return _referencia


def reiniciar_referencia(ouv: Optional[Referencia] = None) -> None:
    """Injeta (ou limpa, com None) a referência — usado por testes e pelo PoC WASM."""
    global _referencia
    _referencia = ouv
