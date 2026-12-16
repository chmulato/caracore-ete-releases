"""
Modo didático (heurístico) explícito do núcleo.

No desenho antigo, o modelo heurístico era um *fallback*: qualquer exceção do motor
real — inclusive um banco de dados ausente — silenciava e virava número bonito com
`erro_ete` escondido no payload. Aqui ele é um **modo escolhido pelo chamador**:
`simular_didatico()` nunca é chamado por cima de um erro.

As faixas e coeficientes vêm de `etecore/data/constantes.json` (grupo `didatico`),
com os mesmos tipos literais da fórmula original para que o resultado serialize
idêntico no portão dourado.
"""

from typing import Any, Dict, Optional

from .errors import ModoDesconhecido
from .refdata import referencia

MODOS = ("real", "didatico")


def simular_didatico(
    volume_m3: float,
    ph_final: float,
    concentracao_oxido_g_l: float,
    erro_ete: Optional[str] = None,
) -> Dict[str, Any]:
    """Modelo didático: massa = conc * volume; pureza e sustentabilidade heurísticas."""
    d = referencia().constantes("didatico")
    volume_l = volume_m3 * d["volume_l_por_m3"]
    massa_oxido_kg = (concentracao_oxido_g_l * volume_l) / d["gramas_por_kg"]
    # Pureza simulada: pH 9–10 ótimo para precipitação seletiva
    faixa = d["pureza_janela_ph"]
    if faixa[0] <= ph_final <= faixa[1]:
        pureza = d["pureza_base"] + (ph_final - d["pureza_referencia_ph"]) * d["pureza_inclinacao_ph"]
    else:
        pureza = max(
            d["pureza_min"],
            d["pureza_fora_base"] - abs(ph_final - d["pureza_fora_referencia_ph"]) * d["pureza_fora_inclinacao"],
        )
    pureza = min(d["pureza_max"], max(d["pureza_min"], pureza))
    # Sustentabilidade: pH próximo de 9–10 = menos reagente agressivo
    sust = d["sust_base"] - abs(ph_final - d["sust_referencia_ph"]) * d["sust_inclinacao"]
    sust = min(d["sust_max"], max(d["sust_min"], sust))
    # Receita ilustrativa (USD/kg Neodímio ~ 100–150)
    receita_brl = massa_oxido_kg * d["preco_usd_kg"] * d["fator_cambio"]
    rejeito_m3 = volume_m3 * d["rejeito_fracao_volume"]
    roi = round(
        (receita_brl / max(d["roi_piso_custo"], receita_brl * d["roi_custo_fracao"])) * d["roi_base"] - d["roi_base"],
        d["arredonda_receita"],
    )
    return {
        "ok": True,
        "fonte": "simplificado",
        "pureza_percent": round(pureza, d["arredonda_pureza"]),
        "massa_oxido_kg": round(massa_oxido_kg, d["arredonda_massa"]),
        "sustentabilidade": round(sust, d["arredonda_sust"]),
        "receita_brl": round(receita_brl, d["arredonda_receita"]),
        "roi_percent": roi,
        "rejeito_volume_m3": round(rejeito_m3, d["arredonda_rejeito"]),
        "rejeito_ph_estimado": round(ph_final - d["rejeito_ph_deslocamento"], d["arredonda_ph_rejeito"]),
        "erro_ete": erro_ete,
    }


def resolver_modo(modo: Optional[str], perfil_feedstock: str) -> str:
    """
    Modo efetivo da simulação. Vazio é o estado "aluno ainda não escolheu perfil",
    que pertence ao modo didático; qualquer outro nome fora de MODOS é erro.
    """
    if modo is None:
        return "real" if perfil_feedstock else "didatico"
    if modo not in MODOS:
        raise ModoDesconhecido("modo '%s' fora de %s" % (modo, " / ".join(MODOS)))
    return modo
