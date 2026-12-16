"""
Núcleo do Minerador 4.0 / ETE: química, economia e dados de referência sem interface.

Regra do pacote: nada aqui importa Flask, licença, registro do Windows, `sqlite3` ou
caminho de banco, e nada faz I/O no momento do import. Os dados vêm de
`etecore/data/*.json` assinados com SHA-256 e são carregados no primeiro uso. É essa
ausência de dependências que permite ao mesmo código correr no desktop e no navegador.

Camadas:
  * `refdata`      — snapshot assinado (solubilidade, perfis, constantes)
  * `cascade`      — precipitação seletiva, dosagem e cascata de estágios
  * `economy`      — OPEX, valoração, ROI, VPL/TIR com relógio injetável
  * `lab`          — o simulador industrial e as leituras de laboratório
  * `environmental`— portão CONAMA, neutralização e Índice de Soberania
  * `teaching`     — modo didático (heurístico) explícito
  * `errors`       — erros nomeados: dado ruim sobe erro, não vira número
"""

from .cascade import CalculadorReagentes, CascataRefino, MotorSeparacao
from .economy import AnalisadorEconomico
from .environmental import (
    calcular_neutralizacao_rejeito,
    indice_soberania,
    validar_ambiental,
)
from .errors import (
    DadosReferenciaDigest,
    DadosReferenciaErro,
    EteCoreError,
    MetalDesconhecido,
    ModoDesconhecido,
    ParametroInvalido,
    PerfilDesconhecido,
)
from .feedstock import PerfisFeedstock
from .lab import SimuladorIndustrial, simular_cascata, simular_lab_real
from .refdata import Referencia, carregar, referencia
from .teaching import MODOS, resolver_modo, simular_didatico

__all__ = [
    "CalculadorReagentes",
    "CascataRefino",
    "MotorSeparacao",
    "AnalisadorEconomico",
    "SimuladorIndustrial",
    "PerfisFeedstock",
    "Referencia",
    "validar_ambiental",
    "calcular_neutralizacao_rejeito",
    "indice_soberania",
    "simular_cascata",
    "simular_lab_real",
    "simular_didatico",
    "resolver_modo",
    "MODOS",
    "referencia",
    "carregar",
    "EteCoreError",
    "DadosReferenciaErro",
    "DadosReferenciaDigest",
    "PerfilDesconhecido",
    "MetalDesconhecido",
    "ParametroInvalido",
    "ModoDesconhecido",
]
