"""
Portão ambiental do núcleo (CONAMA 430 / descarte seguro) e Índice de Soberania.

As faixas e os coeficientes vêm de `etecore/data/constantes.json`, assinado e
regenerado por `scripts/gera_refdata.py`, que confere cada número contra o
comportamento do motor. Assim o desktop e a PWA julgam conformidade com a mesma
régua, e mexer num limiar é um ato registrado, não uma edição solta em código.

Estas funções são puras: entrada entra, dicionário sai. Nenhuma licença, arquivo ou
relógio é lido aqui.
"""

from typing import Any, Dict, Optional

from .refdata import referencia


def _c():
    return referencia().constantes()


def validar_ambiental(
    ph_efluente: float = 7.0,
    dbo_mg_l: float = 30.0,
    dqo_mg_l: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Valida se os parâmetros de efluente estão dentro das normas ambientais.
    Se aprovado, o sistema pode desbloquear a Fase 2 (Mineração).
    """
    a = _c()["ambiental"]
    ph_min, ph_max = a["ph_efluente_min"], a["ph_efluente_max"]
    dbo_max, dqo_max = a["dbo_max_mg_l"], a["dqo_max_mg_l"]
    erros = []
    if not (ph_min <= ph_efluente <= ph_max):
        erros.append(f"pH do efluente fora da faixa permitida ({ph_min}-{ph_max}).")
    if dbo_mg_l > dbo_max:
        erros.append(f"DBO ({dbo_mg_l} mg/L) acima do limite ({dbo_max} mg/L).")
    if dqo_mg_l is not None and dqo_mg_l > dqo_max:
        erros.append(f"DQO ({dqo_mg_l} mg/L) acima do limite ({dqo_max} mg/L).")
    aprovado = len(erros) == 0
    # Score ambiental 0-100 para o Índice de Soberania
    if not aprovado:
        score = max(
            0, a["score_reprovado_base"] - len(erros) * a["score_reprovado_por_erro"]
        )
    else:
        # Bônus: pH próximo de 7 e DBO baixo
        faixa = a["faixa_bonus_ph"]
        score = min(
            100,
            a["score_aprovado_base"]
            + (a["score_aprovado_bonus"] if faixa[0] <= ph_efluente <= faixa[1] else 0)
            + (a["score_aprovado_bonus"] if dbo_mg_l < a["dbo_bonus_max"] else 0),
        )
    return {
        "aprovado": aprovado,
        "mensagem": a["mensagem_aprovado"] if aprovado else "; ".join(erros),
        "score_ambiental": round(score, 1),
        "norma_ref": a["norma_ref"],
    }


def calcular_neutralizacao_rejeito(
    volume_rejeito_m3: float = 1.0,
    ph_rejeito: float = 3.0,
    ph_alvo: float = 7.0,
) -> Dict[str, Any]:
    """
    O rejeito do módulo Mineração alimenta o Ambiental: calcula necessidade
    de neutralização (ex.: cal ou hidróxido) para tratamento do efluente.
    """
    n = _c()["neutralizacao"]
    delta_ph = abs(ph_alvo - ph_rejeito)
    # Estimativa: ~0,5 kg cal/m³ por ponto de pH (referência prática)
    kg_neutralizante = volume_rejeito_m3 * delta_ph * n["kg_por_m3_por_ph"]
    kg_neutralizante = max(n["kg_minimo"], round(kg_neutralizante, n["arredonda_kg"]))
    custo_estimado_brl = kg_neutralizante * n["custo_brl_por_kg"]  # R$/kg cal ilustrativo
    return {
        "volume_rejeito_m3": volume_rejeito_m3,
        "ph_rejeito": ph_rejeito,
        "ph_alvo": ph_alvo,
        "kg_neutralizante": kg_neutralizante,
        "custo_estimado_brl": round(custo_estimado_brl, 2),
    }


def indice_soberania(
    score_ambiental: float = 0.0,
    pureza_percent: float = 0.0,
    sustentabilidade: float = 0.0,
    receita_brl: float = 0.0,
) -> Dict[str, Any]:
    """
    Índice de Soberania (0-100): máximo valor extraído com mínimo impacto.
    Aumenta quando o aluno extrai bem (Mineração) e mantém conformidade (Ambiental).
    """
    s = _c()["soberania"]
    # Peso: 40% ambiental, 60% mineração (pureza + sustentabilidade + valor relativo)
    valor_norm = (
        min(s["limite_max"], (receita_brl / s["escala_receita_divisor"]) * s["escala_receita_fator"])
        if receita_brl
        else 0
    )  # escala suave
    mineracao_score = (
        pureza_percent * s["peso_pureza"]
        + sustentabilidade * s["peso_sustentabilidade"]
        + valor_norm * s["peso_valor"]
    )
    soberania = (score_ambiental * s["peso_ambiental"]) + (mineracao_score * s["peso_mineracao"])
    soberania = min(100, max(0, round(soberania, 1)))
    return {
        "indice_soberania": soberania,
        "score_ambiental": score_ambiental,
        "score_mineracao": round(mineracao_score, 1),
    }
