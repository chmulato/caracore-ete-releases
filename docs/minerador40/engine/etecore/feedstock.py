"""
Perfis de feedstock do núcleo, lidos do snapshot assinado `etecore/data`.

Mantém os nomes públicos de `feedstock_profiles.PerfisFeedstock` para que desktop e
Streamlit continuem funcionando. A diferença é o erro: perfil fora da lista sobe
como `PerfilDesconhecido` (que é um `ValueError`, como antes) em vez de uma string
solta, e a composição vem de um JSON com digest verificado.
"""

from typing import Any, Dict, List

from .refdata import referencia


class PerfisFeedstock:
    """Consulta dos 5 perfis congelados no snapshot de referência."""

    @staticmethod
    def listar_perfis() -> List[str]:
        return referencia().nomes_perfis()

    @staticmethod
    def obter_perfil(nome_perfil: str) -> List[Dict[str, Any]]:
        return referencia().perfil(nome_perfil)
