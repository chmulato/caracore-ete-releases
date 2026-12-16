"""
Módulo de Análise Econômica - Fase 4: Operações Industriais

Este módulo implementa análise de viabilidade econômica para processos de
separação de terras raras, incluindo custos operacionais (OPEX), valoração
de produto (Revenue), ROI e indicadores de desempenho.

Autor: Sistema de Simulação de Processos
Data: 2026
"""

from dataclasses import dataclass, asdict
from math import ceil
from typing import Any, Dict, List, Optional
from datetime import datetime


# -----------------------------------------------------------------------------
# Congelamento único — espelhar em docs/premissas/congelamento_precos_oxidos.json
# (validado nos testes com json da biblioteca padrão). Metadata humana em inventario_v1.yaml.
# Qualquer revisão de mercado deve atualizar data, JSON e dict abaixo em conjunto (rebenchmark).
# -----------------------------------------------------------------------------
PRECO_OXIDO_DATA_CONGELAMENTO: str = "2025-02-15"

PRECOS_OXIDOS_USD_KG_CONGELADOS: Dict[str, float] = {
    "La2O3": 2.5,
    "CeO2": 3.0,
    "Pr6O11": 65.0,
    "Nd2O3": 85.0,
    "Sm2O3": 12.0,
    "Eu2O3": 1200.0,
    "Gd2O3": 45.0,
    "Tb4O7": 1200.0,
    "Dy2O3": 280.0,
    "Ho2O3": 75.0,
    "Er2O3": 25.0,
    "Tm2O3": 2000.0,
    "Yb2O3": 18.0,
    "Lu2O3": 5000.0,
    "Y2O3": 8.0,
}


@dataclass(frozen=True)
class BenchmarksCapex:
    """
    Benchmarks paramétricos (ordem de grandeza) para CAPEX.

    Importante:
    - Estes valores NÃO substituem orçamento (RFQ). Servem para estudo preliminar.
    - Foram desenhados para permitir "majoritariedade química" (meio corrosivo),
      elevando custos típicos de saneamento para materiais como PRFV / Inox 316L.
    """

    # Capacidade de referência (m³/dia)
    capacidade_ref_m3_dia: float = 100.0

    # Expoente de escala (regra dos seis décimos)
    expoente_escala_n: float = 0.60

    # Premissas hidráulicas simplificadas para dimensionar tancagem via vazão
    # (tancagem_total_m3 = vazao_m3_dia * (hrt_total_horas / 24))
    hrt_base_horas: float = 6.0
    hrt_por_estagio_horas: float = 1.0

    # Benchmarks base (saneamento / não-corrosivo) — ajustar conforme RFQ
    custo_tancagem_brl_por_m3: float = 2500.0        # R$/m³ de volume útil (tanques)
    custo_pacote_bombas_brl_ref: float = 250000.0    # R$ @ capacidade_ref_m3_dia
    custo_pacote_filtragem_brl_ref: float = 450000.0 # R$ @ capacidade_ref_m3_dia

    # Fator para montagem/instalação/EPC (Lang-like), aplicado sobre a soma de equipamentos
    fator_epc_instalacao: float = 2.5

    # Referências (links) para rastreabilidade do método (não são cotações)
    referencia_regra_06: str = "https://eng.libretexts.org/Bookshelves/Chemical_Engineering/Foundations_of_Chemical_and_Biological_Engineering_I_(Verret_Qiao_Barghout)/06:_Process_Economics/6.02:_Purchased_Equipment_(PE)_Cost"
    referencia_prfv_maior_custo: str = "https://tecniplas.com.br/cases/custo-beneficio-e-o-diferencial-megatanques/"


@dataclass(frozen=True)
class PremissasOpex:
    """
    Premissas de OPEX para planta (além do que já sai do simulador por m³).
    """

    # Energia — custo marginal adicional por estágio (além do consumo hidráulico "base")
    multiplicador_energia_por_estagio: float = 0.12  # +12% por estágio acima do 1º

    # Mão de obra — modelo simplificado por estágios (turnos)
    salario_operador_mensal_brl: float = 3260.10
    encargos_fator: float = 1.70  # salários + encargos/benefícios/overhead
    turnos_por_dia: int = 3       # operação contínua
    operadores_base_por_turno: float = 1.0
    operadores_adicionais_por_estagio: float = 0.25  # proporcional aos estágios


class AnalisadorEconomico:
    """
    Analisador de viabilidade econômica para processos de refino de terras raras.
    
    Responsável por:
    - Calcular custos operacionais (OPEX)
    - Valoração de produtos (Revenue)
    - Análise de ROI e break-even
    - Geração de KPIs para dashboard
    """
    
    def __init__(self, agora: Optional[datetime] = None):
        """
        Inicializa o analisador com preços de mercado e custos operacionais.

        `agora` é o relógio injetado: com ele, `data_analise` sai desse instante, o que
        torna o resultado reprodutível no navegador e no portão dourado.
        """
        self.agora = agora
        # Preços de reagentes (R$/kg) - Atualizados 2026
        self.custos_reagentes = {
            'naoh': 2.50,      # Hidróxido de sódio (Soda cáustica)
            'caoh2': 0.80,     # Hidróxido de cálcio (Cal hidratada)
            'h2so4': 1.20,     # Ácido sulfúrico (para ajuste de pH ácido)
            'oxalato_amonio': 8.50,  # Oxalato de amônio (precipitante alternativo)
            'na2co3': 1.80     # Carbonato de sódio (alternativa alcalina)
        }
        
        # Preços de mercado de óxidos (USD/kg) — congelamento único
        # docs/premissas/congelamento_precos_oxidos.json (paridade em testes)
        self.precos_oxidos_usd_kg = dict(PRECOS_OXIDOS_USD_KG_CONGELADOS)
        
        # Taxa de câmbio USD/BRL (atualizar conforme necessário)
        self.taxa_cambio_usd_brl = 5.20
        
        # Custos energéticos (R$/m³ processado)
        # Baseado em consumo de bombas e agitadores
        self.custo_energia_por_m3 = 0.15  # R$/m³
        
        # Custos de disposição de lodo (R$/ton)
        self.custo_disposicao_lodo = 150.0  # R$/ton
        
        # Custos de água (R$/m³)
        self.custo_agua_por_m3 = 3.50  # R$/m³
        
    def converter_preco_brl(self, preco_usd: float) -> float:
        """
        Converte preço de USD para BRL.
        
        Args:
            preco_usd: Preço em dólares
            
        Returns:
            Preço em reais
        """
        return preco_usd * self.taxa_cambio_usd_brl
    
    def calcular_custo_reagentes(
        self,
        massa_naoh_kg: float = 0.0,
        massa_cal_kg: float = 0.0,
        massa_h2so4_kg: float = 0.0,
        massa_oxalato_kg: float = 0.0,
        massa_na2co3_kg: float = 0.0
    ) -> Dict[str, float]:
        """
        Calcula custo total de reagentes.
        
        Args:
            massa_naoh_kg: Massa de NaOH em kg
            massa_cal_kg: Massa de Ca(OH)2 em kg
            massa_h2so4_kg: Massa de H2SO4 em kg
            massa_oxalato_kg: Massa de oxalato de amônio em kg
            massa_na2co3_kg: Massa de Na2CO3 em kg
            
        Returns:
            Dicionário com breakdown de custos
        """
        custo_naoh = massa_naoh_kg * self.custos_reagentes['naoh']
        custo_cal = massa_cal_kg * self.custos_reagentes['caoh2']
        custo_h2so4 = massa_h2so4_kg * self.custos_reagentes['h2so4']
        custo_oxalato = massa_oxalato_kg * self.custos_reagentes['oxalato_amonio']
        custo_na2co3 = massa_na2co3_kg * self.custos_reagentes['na2co3']
        
        custo_total = custo_naoh + custo_cal + custo_h2so4 + custo_oxalato + custo_na2co3
        
        return {
            'custo_naoh_brl': custo_naoh,
            'custo_cal_brl': custo_cal,
            'custo_h2so4_brl': custo_h2so4,
            'custo_oxalato_brl': custo_oxalato,
            'custo_na2co3_brl': custo_na2co3,
            'custo_total_reagentes_brl': custo_total,
            'breakdown': {
                'naoh': {'massa_kg': massa_naoh_kg, 'custo_brl': custo_naoh},
                'caoh2': {'massa_kg': massa_cal_kg, 'custo_brl': custo_cal},
                'h2so4': {'massa_kg': massa_h2so4_kg, 'custo_brl': custo_h2so4},
                'oxalato_amonio': {'massa_kg': massa_oxalato_kg, 'custo_brl': custo_oxalato},
                'na2co3': {'massa_kg': massa_na2co3_kg, 'custo_brl': custo_na2co3}
            }
        }
    
    def calcular_custo_operacional(
        self,
        volume_m3: float,
        massa_lodo_ton: float = 0.0,
        consumo_agua_m3: float = 0.0
    ) -> Dict[str, float]:
        """
        Calcula custos operacionais totais (OPEX).
        
        Args:
            volume_m3: Volume de efluente processado (m³)
            massa_lodo_ton: Massa de lodo gerado (ton)
            consumo_agua_m3: Consumo de água (m³)
            
        Returns:
            Dicionário com breakdown de OPEX
        """
        custo_energia = volume_m3 * self.custo_energia_por_m3
        custo_disposicao = massa_lodo_ton * self.custo_disposicao_lodo
        custo_agua = consumo_agua_m3 * self.custo_agua_por_m3
        
        opex_total = custo_energia + custo_disposicao + custo_agua
        
        return {
            'custo_energia_brl': custo_energia,
            'custo_disposicao_lodo_brl': custo_disposicao,
            'custo_agua_brl': custo_agua,
            'opex_total_brl': opex_total,
            'breakdown': {
                'energia': {'valor_brl': custo_energia, 'unidade': 'R$'},
                'disposicao_lodo': {'valor_brl': custo_disposicao, 'unidade': 'R$'},
                'agua': {'valor_brl': custo_agua, 'unidade': 'R$'}
            }
        }
    
    def calcular_valor_produto(
        self,
        massa_metal_recuperada_g: Dict[str, float],
        pureza_por_metal: Dict[str, float]
    ) -> Dict[str, float]:
        """
        Calcula valor bruto de venda (VBP) baseado na massa recuperada e pureza.
        
        Args:
            massa_metal_recuperada_g: Dicionário {simbolo: massa_g}
            pureza_por_metal: Dicionário {simbolo: pureza_%}
            
        Returns:
            Dicionário com valoração por metal e total
        """
        # Mapeamento de símbolo para óxido
        simbolo_para_oxido = {
            'La': 'La2O3', 'Ce': 'CeO2', 'Pr': 'Pr6O11', 'Nd': 'Nd2O3',
            'Sm': 'Sm2O3', 'Eu': 'Eu2O3', 'Gd': 'Gd2O3', 'Tb': 'Tb4O7',
            'Dy': 'Dy2O3', 'Ho': 'Ho2O3', 'Er': 'Er2O3', 'Tm': 'Tm2O3',
            'Yb': 'Yb2O3', 'Lu': 'Lu2O3', 'Y': 'Y2O3'
        }
        
        # Fatores de conversão: metal → óxido
        # Exemplo: 2Nd → Nd2O3, então massa_oxido = massa_metal * (MM_oxido / (2*MM_metal))
        fatores_conversao = {
            'La': 1.172,   # La → La2O3
            'Ce': 1.228,   # Ce → CeO2
            'Pr': 1.170,   # Pr → Pr6O11
            'Nd': 1.166,   # Nd → Nd2O3
            'Sm': 1.160,   # Sm → Sm2O3
            'Eu': 1.158,   # Eu → Eu2O3
            'Gd': 1.153,   # Gd → Gd2O3
            'Tb': 1.152,   # Tb → Tb4O7
            'Dy': 1.148,   # Dy → Dy2O3
            'Ho': 1.145,   # Ho → Ho2O3
            'Er': 1.143,   # Er → Er2O3
            'Tm': 1.140,   # Tm → Tm2O3
            'Yb': 1.138,   # Yb → Yb2O3
            'Lu': 1.136,   # Lu → Lu2O3
            'Y': 1.270     # Y → Y2O3
        }
        
        valoracao_por_metal = {}
        valor_total_usd = 0.0
        valor_total_brl = 0.0
        
        for simbolo, massa_g in massa_metal_recuperada_g.items():
            if simbolo not in simbolo_para_oxido:
                continue
            
            oxido = simbolo_para_oxido[simbolo]
            
            # Obter preço do óxido
            preco_usd_kg = self.precos_oxidos_usd_kg.get(oxido, 0.0)
            
            # Converter massa de metal para massa de óxido
            fator = fatores_conversao.get(simbolo, 1.0)
            massa_oxido_kg = (massa_g / 1000.0) * fator
            
            # Aplicar pureza
            pureza = pureza_por_metal.get(simbolo, 100.0) / 100.0
            massa_oxido_puro_kg = massa_oxido_kg * pureza
            
            # Calcular valor
            valor_usd = massa_oxido_puro_kg * preco_usd_kg
            valor_brl = self.converter_preco_brl(valor_usd)
            
            valoracao_por_metal[simbolo] = {
                'oxido': oxido,
                'massa_metal_g': massa_g,
                'massa_oxido_kg': massa_oxido_kg,
                'massa_oxido_puro_kg': massa_oxido_puro_kg,
                'pureza_percentual': pureza_por_metal.get(simbolo, 100.0),
                'preco_usd_kg': preco_usd_kg,
                'valor_usd': valor_usd,
                'valor_brl': valor_brl
            }
            
            valor_total_usd += valor_usd
            valor_total_brl += valor_brl
        
        return {
            'valoracao_por_metal': valoracao_por_metal,
            'valor_total_usd': valor_total_usd,
            'valor_total_brl': valor_total_brl,
            'taxa_cambio': self.taxa_cambio_usd_brl
        }
    
    def analise_financeira(
        self,
        custo_reagentes_brl: float,
        opex_total_brl: float,
        valor_produto_brl: float,
        massa_produzida_kg: float = 0.0
    ) -> Dict[str, float]:
        """
        Realiza análise financeira completa: lucro, ROI, break-even.
        
        Args:
            custo_reagentes_brl: Custo total de reagentes (R$)
            opex_total_brl: Custo operacional total (R$)
            valor_produto_brl: Valor bruto de venda (R$)
            massa_produzida_kg: Massa total produzida (kg)
            
        Returns:
            Dicionário com análise financeira completa
        """
        # Custos totais
        custo_total_brl = custo_reagentes_brl + opex_total_brl
        
        # Lucro bruto
        lucro_bruto_brl = valor_produto_brl - custo_total_brl
        
        # Margem bruta (%)
        margem_bruta_percent = (lucro_bruto_brl / valor_produto_brl * 100.0) if valor_produto_brl > 0 else 0.0
        
        # Custo por kg produzido
        custo_por_kg_brl = custo_total_brl / massa_produzida_kg if massa_produzida_kg > 0 else 0.0
        
        # Ponto de equilíbrio (break-even)
        # Break-even ocorre quando valor_produto = custo_total
        # Se valor_produto < custo_total, processo é inviável
        # Ponto de equilíbrio = custo_total / (valor_unitário)
        valor_unitario_brl_kg = valor_produto_brl / massa_produzida_kg if massa_produzida_kg > 0 and valor_produto_brl > 0 else 0.0
        ponto_equilibrio_kg = custo_total_brl / valor_unitario_brl_kg if valor_unitario_brl_kg > 0 else 0.0
        
        # ROI (Return on Investment) - simplificado
        # ROI = (Lucro / Investimento) * 100
        roi_percent = (lucro_bruto_brl / custo_total_brl * 100.0) if custo_total_brl > 0 else 0.0
        
        # Viabilidade
        viabilidade = 'VIÁVEL' if lucro_bruto_brl > 0 else 'INVIÁVEL'
        
        # Alertas
        alertas = []
        if custo_reagentes_brl > valor_produto_brl:
            alertas.append('Custo de reagentes superior ao valor do produto - Processo inviável')
        if margem_bruta_percent < 10.0:
            alertas.append('Margem bruta muito baixa (<10%) - Risco operacional')
        if roi_percent < 0:
            alertas.append('ROI negativo - Processo não gera retorno')
        
        return {
            'custo_total_brl': custo_total_brl,
            'custo_reagentes_brl': custo_reagentes_brl,
            'opex_total_brl': opex_total_brl,
            'valor_produto_brl': valor_produto_brl,
            'lucro_bruto_brl': lucro_bruto_brl,
            'margem_bruta_percent': margem_bruta_percent,
            'custo_por_kg_brl': custo_por_kg_brl,
            'ponto_equilibrio_kg': ponto_equilibrio_kg,
            'roi_percent': roi_percent,
            'viabilidade': viabilidade,
            'alertas': alertas,
            'data_analise': (self.agora or datetime.now()).isoformat()
        }
    
    def gerar_kpis_dashboard(
        self,
        resultado_cascata: Dict,
        analise_financeira: Dict,
        volume_m3: float
    ) -> Dict[str, float]:
        """
        Gera indicadores de desempenho (KPIs) para dashboard.
        
        Args:
            resultado_cascata: Resultado da simulação de cascata
            analise_financeira: Resultado da análise financeira
            volume_m3: Volume processado (m³)
            
        Returns:
            Dicionário com KPIs
        """
        # Rendimento metalúrgico (%)
        resumo = resultado_cascata.get('resumo_global', {})
        balanco = resultado_cascata.get('balanco_massa_global', {})
        massa_recuperada_g = resumo.get('massa_total_recuperada_g', 0.0)
        massa_inicial_g = balanco.get('massa_inicial_total_g', 0.0)
        if massa_inicial_g == 0:
            # Tentar calcular a partir do primeiro estágio
            estagios = resultado_cascata.get('estagios', [])
            if estagios:
                primeiro_estagio = estagios[0]
                resultado_precip = primeiro_estagio.get('resultado_precipitacao', {})
                metais = resultado_precip.get('metais', [])
                massa_inicial_g = sum(m.get('massa_inicial_g', 0.0) for m in metais)
        rendimento_metalurgico = (massa_recuperada_g / massa_inicial_g * 100.0) if massa_inicial_g > 0 else 0.0
        
        # Massa de lodo gerada (ton) — a chave viva é `massa_final_lodos_g` no balanço
        # global; `resumo_global` nunca teve `massa_total_lodos_g`, então o KPI saía 0.
        massa_lodo_total_g = balanco.get('massa_final_lodos_g', 0.0)
        massa_lodo_ton = massa_lodo_total_g / 1e6  # g → ton
        
        # Consumo de reagentes (kg)
        consumo_oh_total = resumo.get('consumo_total_oh_mol', 0.0)
        # Estimativa: 1 mol OH- ≈ 0.04 kg NaOH
        consumo_naoh_estimado_kg = consumo_oh_total * 0.04
        
        # Consumo de água (m³)
        # Assumir que volume processado = consumo de água
        consumo_agua_m3 = volume_m3
        
        # Eficiência global
        eficiencia_global = resumo.get('eficiencia_global', 0.0)
        
        # Pureza do metal alvo no lodo final — a chave viva é `pureza_final_metal_alvo`.
        pureza_final = resumo.get('pureza_final_metal_alvo', 0.0)
        
        return {
            'rendimento_metalurgico_percent': rendimento_metalurgico,
            'massa_lodo_gerada_ton': massa_lodo_ton,
            'consumo_naoh_estimado_kg': consumo_naoh_estimado_kg,
            'consumo_agua_m3': consumo_agua_m3,
            'eficiencia_global_percent': eficiencia_global,
            'pureza_final_percent': pureza_final,
            'lucro_bruto_brl': analise_financeira.get('lucro_bruto_brl', 0.0),
            'margem_bruta_percent': analise_financeira.get('margem_bruta_percent', 0.0),
            'roi_percent': analise_financeira.get('roi_percent', 0.0),
            'viabilidade': analise_financeira.get('viabilidade', 'INDEFINIDO')
        }

    # -------------------------------------------------------------------------
    # CAPEX + OPEX de planta (modelo preliminar para ETE-Mineração)
    # -------------------------------------------------------------------------

    def estimar_capex_planta(
        self,
        vazao_projeto_m3_dia: float,
        numero_estagios: int,
        fator_majoritariedade_quimica: float = 1.6,
        benchmarks: BenchmarksCapex = BenchmarksCapex(),
    ) -> Dict[str, float]:
        """
        Estima CAPEX por escala (regra dos seis décimos) com ajuste químico.

        Fórmula de escala:
            CAPEX_final = CAPEX_ref * (Capacidade_real / Capacidade_ref)^n

        Onde CAPEX_ref é construído a partir de benchmarks de tancagem/bombas/filtragem.

        Args:
            vazao_projeto_m3_dia: Vazão de projeto (m³/dia) — input mínimo do usuário.
            numero_estagios: Nº de estágios da cascata (impacta tancagem e complexidade).
            fator_majoritariedade_quimica: >1 aumenta custos (PRFV/Inox 316L).
            benchmarks: estrutura de benchmarks (editável).
        """
        if vazao_projeto_m3_dia <= 0:
            raise ValueError("vazao_projeto_m3_dia deve ser > 0")
        if numero_estagios <= 0:
            raise ValueError("numero_estagios deve ser > 0")
        if fator_majoritariedade_quimica <= 0:
            raise ValueError("fator_majoritariedade_quimica deve ser > 0")

        # Dimensionamento simplificado de tancagem via HRT equivalente
        hrt_total_h = benchmarks.hrt_base_horas + (numero_estagios * benchmarks.hrt_por_estagio_horas)
        tancagem_total_m3 = vazao_projeto_m3_dia * (hrt_total_h / 24.0)

        # CAPEX de referência (equipamentos base) na capacidade_ref
        hrt_total_ref_h = benchmarks.hrt_base_horas + (numero_estagios * benchmarks.hrt_por_estagio_horas)
        tancagem_ref_m3 = benchmarks.capacidade_ref_m3_dia * (hrt_total_ref_h / 24.0)

        capex_tancagem_ref = tancagem_ref_m3 * benchmarks.custo_tancagem_brl_por_m3
        capex_bombas_ref = benchmarks.custo_pacote_bombas_brl_ref
        capex_filtragem_ref = benchmarks.custo_pacote_filtragem_brl_ref

        capex_equip_ref = capex_tancagem_ref + capex_bombas_ref + capex_filtragem_ref
        capex_epc_ref = capex_equip_ref * benchmarks.fator_epc_instalacao
        capex_total_ref = capex_equip_ref + capex_epc_ref

        # Escalonar por capacidade (regra dos seis décimos)
        fator_escala = (vazao_projeto_m3_dia / benchmarks.capacidade_ref_m3_dia) ** benchmarks.expoente_escala_n

        # Para transparência Classe 5: escalar componentes e recompor o total
        capex_tancagem_escalado = capex_tancagem_ref * fator_escala
        capex_bombas_escalado = capex_bombas_ref * fator_escala
        capex_filtragem_escalado = capex_filtragem_ref * fator_escala

        capex_equip_escalado = capex_tancagem_escalado + capex_bombas_escalado + capex_filtragem_escalado
        capex_epc_escalado = capex_equip_escalado * benchmarks.fator_epc_instalacao
        capex_total_escalado = capex_equip_escalado + capex_epc_escalado

        # Ajuste por majoritariedade química (materiais e instrumentação)
        capex_total_final = capex_total_escalado * fator_majoritariedade_quimica
        uplift_brl = capex_total_final - capex_total_escalado
        uplift_percent = (fator_majoritariedade_quimica - 1.0) * 100.0

        return {
            "capex_total_brl": capex_total_final,
            "capex_ref_total_brl": capex_total_ref,
            "capex_escalado_brl": capex_total_escalado,
            "capacidade_ref_m3_dia": benchmarks.capacidade_ref_m3_dia,
            "expoente_escala_n": benchmarks.expoente_escala_n,
            "fator_escala": fator_escala,
            "fator_majoritariedade_quimica": fator_majoritariedade_quimica,
            "majoritariedade_uplift_percent": uplift_percent,
            "majoritariedade_uplift_brl": uplift_brl,
            "tancagem_total_m3": tancagem_total_m3,
            "hrt_total_horas": hrt_total_h,
            "benchmarks": asdict(benchmarks),
            "componentes_ref": {
                "tancagem_ref_m3": tancagem_ref_m3,
                "capex_tancagem_ref_brl": capex_tancagem_ref,
                "capex_bombas_ref_brl": capex_bombas_ref,
                "capex_filtragem_ref_brl": capex_filtragem_ref,
                "capex_epc_ref_brl": capex_epc_ref,
            },
            "breakdown": {
                "equipamentos": {
                    "tanques_brl": capex_tancagem_escalado,
                    "bombas_brl": capex_bombas_escalado,
                    "filtragem_brl": capex_filtragem_escalado,
                    "subtotal_equipamentos_brl": capex_equip_escalado,
                },
                "epc_instalacao_brl": capex_epc_escalado,
                "subtotal_sem_majoritariedade_brl": capex_total_escalado,
                "majoritariedade_uplift_brl": uplift_brl,
                "capex_total_brl": capex_total_final,
            },
        }

    def estimar_opex_planta_mensal(
        self,
        vazao_projeto_m3_dia: float,
        numero_estagios: int,
        receita_brl_por_m3: float,
        opex_base_brl_por_m3: float,
        custo_reagentes_brl_por_m3: float,
        opex_base_breakdown_brl_por_m3: Optional[Dict[str, float]] = None,
        premissas: PremissasOpex = PremissasOpex(),
        dias_por_mes: float = 30.0,
    ) -> Dict[str, float]:
        """
        Consolida OPEX mensal (reagentes + opex base do simulador + energia/labor).

        - **Reagentes**: derivado da estequiometria/dosagem interna do motor de separação
          (no projeto atual, sai como `consumo_oh_mol` por estágio e é convertido em kg).
        - **Energia e Mão de Obra**: proporcional ao número de estágios (premissa do estudo).
        """
        if vazao_projeto_m3_dia <= 0:
            raise ValueError("vazao_projeto_m3_dia deve ser > 0")
        if numero_estagios <= 0:
            raise ValueError("numero_estagios deve ser > 0")
        if dias_por_mes <= 0:
            raise ValueError("dias_por_mes deve ser > 0")

        volume_mes_m3 = vazao_projeto_m3_dia * dias_por_mes

        # OPEX base (água/disposição/energia hidráulica já contabilizada) e reagentes
        opex_base_mes = opex_base_brl_por_m3 * volume_mes_m3
        reagentes_mes = custo_reagentes_brl_por_m3 * volume_mes_m3

        breakdown_base = opex_base_breakdown_brl_por_m3 or {}
        energia_base_mes = float(breakdown_base.get("energia_brl_por_m3", 0.0) or 0.0) * volume_mes_m3
        agua_base_mes = float(breakdown_base.get("agua_brl_por_m3", 0.0) or 0.0) * volume_mes_m3
        disposicao_base_mes = float(breakdown_base.get("disposicao_lodo_brl_por_m3", 0.0) or 0.0) * volume_mes_m3
        outros_base_mes = max(0.0, opex_base_mes - (energia_base_mes + agua_base_mes + disposicao_base_mes))

        # Energia adicional por complexidade de estágios (multiplicador sobre base)
        if numero_estagios > 1:
            energia_adicional_factor = 1.0 + premissas.multiplicador_energia_por_estagio * (numero_estagios - 1)
        else:
            energia_adicional_factor = 1.0
        energia_mes = opex_base_mes * max(0.0, energia_adicional_factor - 1.0)

        # Mão de obra (turnos), proporcional aos estágios
        operadores_por_turno = premissas.operadores_base_por_turno + premissas.operadores_adicionais_por_estagio * max(0, numero_estagios - 1)
        operadores_por_turno_int = int(ceil(operadores_por_turno))
        mao_obra_mes = (
            operadores_por_turno_int
            * premissas.turnos_por_dia
            * premissas.salario_operador_mensal_brl
            * premissas.encargos_fator
        )

        # Receita mensal (para break-even/payback)
        receita_mes = receita_brl_por_m3 * volume_mes_m3

        opex_total_mes = opex_base_mes + reagentes_mes + energia_mes + mao_obra_mes
        lucro_operacional_mes = receita_mes - opex_total_mes

        return {
            "volume_mes_m3": volume_mes_m3,
            "receita_mensal_brl": receita_mes,
            "opex_base_mensal_brl": opex_base_mes,
            "opex_base_breakdown_mensal": {
                "energia_brl": energia_base_mes,
                "agua_brl": agua_base_mes,
                "disposicao_lodo_brl": disposicao_base_mes,
                "outros_brl": outros_base_mes,
            },
            "reagentes_mensal_brl": reagentes_mes,
            "energia_adicional_mensal_brl": energia_mes,
            "mao_obra_mensal_brl": mao_obra_mes,
            "opex_total_mensal_brl": opex_total_mes,
            "lucro_operacional_mensal_brl": lucro_operacional_mes,
            "premissas_opex": asdict(premissas),
            "operadores_por_turno": operadores_por_turno_int,
        }

    def calcular_payback(
        self,
        capex_brl: float,
        lucro_operacional_mensal_brl: float,
        horizonte_meses: int = 120,
    ) -> Dict[str, object]:
        """
        Calcula curva de payback (acumulado) e o mês aproximado de retorno.
        """
        if horizonte_meses <= 0:
            raise ValueError("horizonte_meses deve ser > 0")

        fluxo_caixa_mensal = lucro_operacional_mensal_brl
        acumulado = []
        saldo = -capex_brl
        payback_mes: Optional[int] = None

        for mes in range(1, horizonte_meses + 1):
            saldo += fluxo_caixa_mensal
            acumulado.append({"mes": mes, "saldo_acumulado_brl": saldo})
            if payback_mes is None and saldo >= 0:
                payback_mes = mes

        return {
            "capex_brl": capex_brl,
            "fluxo_caixa_mensal_brl": fluxo_caixa_mensal,
            "payback_mes": payback_mes,
            "serie": acumulado,
        }


# Fatores de cenário de mercado (preço de óxidos / receita), alinhados ao plano em library/roadmap_ete.md
CENARIOS_PRECO_OXIDOS_PADRAO: Dict[str, float] = {
    "pessimista": 0.85,
    "base": 1.0,
    "otimista": 1.15,
}


def taxa_mensal_equivalente(taxa_desconto_anual: float) -> float:
    """Converte taxa anual composta em taxa mensal equivalente."""
    if taxa_desconto_anual <= -1.0:
        raise ValueError("taxa_desconto_anual deve ser > -1")
    return (1.0 + taxa_desconto_anual) ** (1.0 / 12.0) - 1.0


def calcular_vpl_fluxo_mensal_uniforme(
    capex_brl: float,
    lucro_operacional_mensal_brl: float,
    horizonte_meses: int,
    taxa_desconto_anual: float,
) -> Dict[str, float]:
    """
    VPL com CAPEX em t=0 e fluxos operacionais mensais constantes (Classe 5).

    Convenção: meses t = 1..H recebem o mesmo lucro_operacional_mensal_brl.
    """
    if horizonte_meses <= 0:
        raise ValueError("horizonte_meses deve ser > 0")
    r_m = taxa_mensal_equivalente(taxa_desconto_anual)
    vpl = -float(capex_brl)
    lucro = float(lucro_operacional_mensal_brl)
    for t in range(1, horizonte_meses + 1):
        vpl += lucro / ((1.0 + r_m) ** t)
    return {
        "vpl_brl": vpl,
        "taxa_desconto_anual": float(taxa_desconto_anual),
        "taxa_desconto_mensal_efetiva": r_m,
        "horizonte_meses": float(horizonte_meses),
    }


def _npv_uniform_monthly(capex_brl: float, lucro_mensal: float, horizonte_meses: int, taxa_anual: float) -> float:
    return calcular_vpl_fluxo_mensal_uniforme(
        capex_brl, lucro_mensal, horizonte_meses, taxa_anual
    )["vpl_brl"]


def _tir_por_bisseccao(npv_fn, lo: float, hi: float, max_iter: int = 200) -> Optional[float]:
    """Raiz de npv_fn(r)=0 por bissecção; None se não houver mudança de sinal em [lo, hi]."""
    v_lo, v_hi = npv_fn(lo), npv_fn(hi)
    if v_lo * v_hi > 0:
        return None
    a, b = lo, hi
    fa, fb = v_lo, v_hi
    for _ in range(max_iter):
        mid = 0.5 * (a + b)
        fm = npv_fn(mid)
        if abs(fm) < 1e-8 or abs(b - a) < 1e-12:
            return mid
        if fa * fm <= 0:
            b, fb = mid, fm
        else:
            a, fa = mid, fm
    return 0.5 * (a + b)


def calcular_tir_anual_fluxo_mensal_uniforme(
    capex_brl: float,
    lucro_operacional_mensal_brl: float,
    horizonte_meses: int,
) -> Dict[str, Optional[float]]:
    """
    TIR anual (IRR) que zera o VPL do projeto, com fluxo mensal constante.

    Retorna None se não houver raiz num intervalo razoável ou fluxo não gerador de retorno.
    """
    if capex_brl <= 0:
        raise ValueError("capex_brl deve ser > 0 para TIR")
    if horizonte_meses <= 0:
        raise ValueError("horizonte_meses deve ser > 0")

    lucro = float(lucro_operacional_mensal_brl)
    if lucro <= 0:
        return {"tir_anual": None, "tir_anual_percent": None}

    def npv_em_taxa_anual(r_a: float) -> float:
        return _npv_uniform_monthly(capex_brl, lucro, horizonte_meses, r_a)

    tir_anual: Optional[float] = None
    try:
        if npv_em_taxa_anual(0.0) <= 0:
            return {"tir_anual": None, "tir_anual_percent": None}
        hi = 0.05
        while hi < 100.0 and npv_em_taxa_anual(hi) > 0:
            hi = min(hi * 2.0, 100.0)
        if npv_em_taxa_anual(hi) > 0:
            return {"tir_anual": None, "tir_anual_percent": None}
        tir_anual = _tir_por_bisseccao(npv_em_taxa_anual, 0.0, hi)
    except (ValueError, ArithmeticError):
        tir_anual = None

    return {
        "tir_anual": tir_anual,
        "tir_anual_percent": (tir_anual * 100.0) if tir_anual is not None else None,
    }


def calcular_triplo_cenario_preco_receita(
    receita_mensal_brl: float,
    opex_total_mensal_brl: float,
    fatores_preco: Optional[Dict[str, float]] = None,
) -> Dict[str, Dict[str, float]]:
    """
    Três cenários de preço de óxidos (multiplicadores sobre a receita mensal).

    OPEX mantido fixo no MVP (choque só no lado receita); ver docs/premissas/.
    """
    fatores = fatores_preco or CENARIOS_PRECO_OXIDOS_PADRAO
    out: Dict[str, Dict[str, float]] = {}
    for nome, mult in fatores.items():
        m = float(mult)
        rec = float(receita_mensal_brl) * m
        lucro = rec - float(opex_total_mensal_brl)
        out[nome] = {
            "fator_preco": m,
            "receita_mensal_brl": rec,
            "lucro_operacional_mensal_brl": lucro,
        }
    return out


def matriz_sensibilidade_minima(
    receita_mensal_brl: float,
    opex_planta_mensal: Dict[str, Any],
    *,
    pct_choque_energia: float = 0.20,
    pct_choque_reagentes: float = 0.15,
    pct_choque_logistica: float = 0.10,
) -> List[Dict[str, Any]]:
    """
    Sensibilidade mínima: choques em energia, reagentes e logística (disposição de lodo).

    Base: lucro = receita_mensal - opex_total_mensal.
    Choques aumentam custos (reduzem lucro).
    """
    rec = float(receita_mensal_brl)
    opex_tot = float(opex_planta_mensal.get("opex_total_mensal_brl", 0.0) or 0.0)
    lucro_base = rec - opex_tot

    bd = (opex_planta_mensal.get("opex_base_breakdown_mensal") or {}) or {}
    energia_base = float(bd.get("energia_brl", 0.0) or 0.0)
    energia_add = float(opex_planta_mensal.get("energia_adicional_mensal_brl", 0.0) or 0.0)
    energia_total_mes = energia_base + energia_add

    reagentes_mes = float(opex_planta_mensal.get("reagentes_mensal_brl", 0.0) or 0.0)
    logistica_mes = float(bd.get("disposicao_lodo_brl", 0.0) or 0.0)

    linhas: List[Dict[str, Any]] = [
        {
            "variavel": "Base (sem choque)",
            "descricao": "Referência",
            "delta_opex_mensal_brl": 0.0,
            "lucro_mensal_brl": lucro_base,
        },
        {
            "variavel": "Energia",
            "descricao": f"+{pct_choque_energia:.0%} sobre energia mensal (base + adicional estágios)",
            "delta_opex_mensal_brl": pct_choque_energia * energia_total_mes,
            "lucro_mensal_brl": lucro_base - pct_choque_energia * energia_total_mes,
        },
        {
            "variavel": "Reagentes",
            "descricao": f"+{pct_choque_reagentes:.0%} sobre reagentes mensais",
            "delta_opex_mensal_brl": pct_choque_reagentes * reagentes_mes,
            "lucro_mensal_brl": lucro_base - pct_choque_reagentes * reagentes_mes,
        },
        {
            "variavel": "Logística (disposição de lodo)",
            "descricao": f"+{pct_choque_logistica:.0%} sobre disposição mensal (proxy logística)",
            "delta_opex_mensal_brl": pct_choque_logistica * logistica_mes,
            "lucro_mensal_brl": lucro_base - pct_choque_logistica * logistica_mes,
        },
    ]
    return linhas
