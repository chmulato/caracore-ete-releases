"""
Erros do núcleo. Nada aqui depende de interface, licença ou sistema operativo.

Regra da casa que estes tipos aplicam: um problema de dados ou de entrada tem de
subir como erro nomeado, nunca virar número silencioso. Quem chama decide o que
mostrar ao utilizador.

`ParametroInvalido` herda de `ValueError` de propósito: a cascata já levanta
`ValueError` para pH impossível (ex.: alvo <= inicial) e a suíte numérica conta
com isso. O erro de domínio é um `ValueError` com nome, não uma rutura.
"""


class EteCoreError(Exception):
    """Base de todos os erros do núcleo."""

    codigo = "etecore"


class DadosReferenciaErro(EteCoreError):
    """O ficheiro de referência falta, está ilegível ou sem a estrutura mínima."""

    codigo = "refdata.ilegivel"


class DadosReferenciaDigest(DadosReferenciaErro):
    """O conteúdo não bate com o digest assinado: alguém editou o JSON sem regerar."""

    codigo = "refdata.digest"


class PerfilDesconhecido(EteCoreError, ValueError):
    """Perfil de feedstock fora da lista. Substitui o silêncio de cair no padrão."""

    codigo = "perfil.desconhecido"

    def __init__(self, perfil, disponiveis=()):
        super().__init__(
            "perfil '%s' não existe; disponíveis: %s"
            % (perfil, ", ".join(disponiveis) if disponiveis else "(nenhum)")
        )
        self.perfil = perfil
        self.disponiveis = list(disponiveis)


class MetalDesconhecido(EteCoreError):
    """Símbolo químico fora da tabela de referência."""

    codigo = "metal.desconhecido"

    def __init__(self, simbolo):
        super().__init__("símbolo '%s' não está na tabela de solubilidade" % simbolo)
        self.simbolo = simbolo


class ParametroInvalido(EteCoreError, ValueError):
    """Entrada numericamente impossível para o modelo (pH, volume, concentração)."""

    codigo = "parametro.invalido"


class ModoDesconhecido(EteCoreError, ValueError):
    """Modo de simulação fora de 'real' / 'didatico'. O núcleo não adivinha modo."""

    codigo = "modo.desconhecido"
