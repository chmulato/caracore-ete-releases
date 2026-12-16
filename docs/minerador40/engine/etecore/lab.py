"""
Módulo de Operações Industriais - Fase 4

Este módulo integra análise econômica, perfis de feedstock e simulação
de cascata para fornecer uma análise completa de viabilidade industrial.

Autor: Sistema de Simulação de Processos
Data: 2026
"""

from typing import Dict, List, Optional

from .cascade import CascataRefino, MotorSeparacao, _proveniente
from .economy import AnalisadorEconomico
from .feedstock import PerfisFeedstock
from .refdata import referencia as _referencia_comum


class SimuladorIndustrial:
    """
    Simulador completo de operações industriais para refino de terras raras.
    
    Integra:
    - Simulação de cascata (Fase 3)
    - Análise econômica (OPEX, Revenue, ROI)
    - Perfis de feedstock pré-definidos
    - Geração de KPIs para dashboard
    """
    
    def __init__(self, referencia=None, agora=None):
        """
        Args:
            referencia: provedor de dados de referência; None usa `etecore/data` assinado.
            agora: relógio injetado na análise econômica; None usa o relógio do sistema.
        """
        self.ref = _proveniente(referencia)
        self.cascata = CascataRefino(self.ref)
        self.motor = MotorSeparacao(self.ref)
        self.analisador = AnalisadorEconomico(agora=agora)
        self.db = self.ref
    
    def simular_processo_completo(
        self,
        composicao_inicial: List[Dict[str, float]],
        configuracoes_estagios: List[Dict[str, float]],
        volume_m3: float = 1.0,
        eficiencia_captura: float = 0.95,
        tipo_precipitado: str = 'hidroxido',
        incluir_analise_economica: bool = True
    ) -> Dict:
        """
        Simula processo completo com análise econômica integrada.
        
        Args:
            composicao_inicial: Lista de metais com concentrações
            configuracoes_estagios: Configurações de pH por estágio
            volume_m3: Volume em m³
            eficiencia_captura: Eficiência de captura de lodo
            tipo_precipitado: 'hidroxido' ou 'oxalato'
            incluir_analise_economica: Se True, inclui análise financeira
            
        Returns:
            Dicionário completo com resultados técnicos e econômicos
        """
        # Converter volume para litros
        volume_l = volume_m3 * 1000.0
        
        # Simular cascata
        resultado_cascata = self.cascata.simular_cascata(
            composicao_inicial,
            configuracoes_estagios,
            volume_l,
            eficiencia_captura,
            tipo_precipitado=tipo_precipitado
        )
        
        resultado_completo = {
            'resultado_cascata': resultado_cascata,
            'parametros_entrada': {
                'volume_m3': volume_m3,
                'volume_l': volume_l,
                'eficiencia_captura': eficiencia_captura,
                'tipo_precipitado': tipo_precipitado,
                'numero_estagios': len(configuracoes_estagios)
            }
        }
        
        # Análise econômica
        if incluir_analise_economica:
            analise = self._calcular_analise_economica(
                resultado_cascata,
                volume_m3,
                configuracoes_estagios
            )
            resultado_completo['analise_economica'] = analise
            
            # KPIs para dashboard
            kpis = self.analisador.gerar_kpis_dashboard(
                resultado_cascata,
                analise['analise_financeira'],
                volume_m3
            )
            resultado_completo['kpis'] = kpis
        
        return resultado_completo
    
    def _calcular_analise_economica(
        self,
        resultado_cascata: Dict,
        volume_m3: float,
        configuracoes_estagios: List[Dict[str, float]]
    ) -> Dict:
        """
        Calcula análise econômica completa.
        
        Args:
            resultado_cascata: Resultado da simulação de cascata
            volume_m3: Volume processado (m³)
            configuracoes_estagios: Configurações de estágios
            
        Returns:
            Dicionário com análise econômica completa
        """
        # Extrair dados da cascata
        resumo = resultado_cascata.get('resumo_global', {})
        balanco = resultado_cascata.get('balanco_massa_global', {})
        estagios = resultado_cascata.get('estagios', [])
        
        # Calcular consumo total de reagentes
        consumo_total_naoh_kg = 0.0
        consumo_total_cal_kg = 0.0
        
        for estagio in estagios:
            # Estimar consumo de reagentes por estágio
            consumo_oh_mol = estagio.get('consumo_oh_mol', 0.0)
            # 1 mol OH- ≈ 0.04 kg NaOH
            consumo_naoh_estagio = consumo_oh_mol * 0.04
            # 1 mol OH- ≈ 0.037 kg Ca(OH)2 (divide por 2 porque Ca(OH)2 tem 2 OH-)
            consumo_cal_estagio = consumo_oh_mol * 0.037
            
            consumo_total_naoh_kg += consumo_naoh_estagio
            consumo_total_cal_kg += consumo_cal_estagio
        
        # Calcular custos de reagentes
        custos_reagentes = self.analisador.calcular_custo_reagentes(
            massa_naoh_kg=consumo_total_naoh_kg,
            massa_cal_kg=consumo_total_cal_kg
        )
        
        # Calcular massa de lodo gerada — chave viva no balanço global (o `resumo_global`
        # nunca expôs massa de lodo; com a chave errada o OPEX de lodo saía 0).
        massa_lodo_total_g = balanco.get('massa_final_lodos_g', 0.0)
        massa_lodo_ton = massa_lodo_total_g / 1e6
        
        # Calcular OPEX
        opex = self.analisador.calcular_custo_operacional(
            volume_m3=volume_m3,
            massa_lodo_ton=massa_lodo_ton,
            consumo_agua_m3=volume_m3  # Assumir que volume processado = consumo de água
        )
        
        # Calcular valoração de produto
        # Extrair massa recuperada por metal dos lodos capturados
        massa_metal_recuperada = {}
        pureza_por_metal = {}
        
        # Calcular massa recuperada de cada metal nos lodos capturados
        for estagio in estagios:
            resultado_precip = estagio.get('resultado_precipitacao', {})
            metais = resultado_precip.get('metais', [])
            massa_lodo_capturado = estagio.get('massa_lodo_capturado_g', 0.0)
            massa_lodo_total_estagio = resultado_precip.get('balanco_massa', {}).get('massa_total_lodo_g', 0.0)
            
            if massa_lodo_total_estagio > 0:
                for metal in metais:
                    simbolo = metal.get('simbolo', '')
                    if not simbolo:
                        continue
                    
                    if simbolo not in massa_metal_recuperada:
                        massa_metal_recuperada[simbolo] = 0.0
                        pureza_por_metal[simbolo] = 0.0
                    
                    # Calcular fração do metal no lodo total
                    massa_metal_precipitada = metal.get('massa_precipitada_g', 0.0)
                    fracao_metal = massa_metal_precipitada / massa_lodo_total_estagio
                    
                    # Massa do metal no lodo capturado (considerando eficiência de captura)
                    massa_metal_capturada = massa_lodo_capturado * fracao_metal
                    massa_metal_recuperada[simbolo] += massa_metal_capturada
        
        # Calcular pureza por metal (baseado na massa recuperada)
        massa_total_recuperada = sum(massa_metal_recuperada.values())
        if massa_total_recuperada > 0:
            for simbolo in massa_metal_recuperada.keys():
                pureza_por_metal[simbolo] = (massa_metal_recuperada[simbolo] / massa_total_recuperada) * 100.0
        else:
            # Se não há massa recuperada, usar a pureza do metal alvo do resumo
            pureza_final = resumo.get('pureza_final_metal_alvo', 0.0)
            for simbolo in massa_metal_recuperada.keys():
                pureza_por_metal[simbolo] = pureza_final
        
        # Valoração de produto
        valoracao = self.analisador.calcular_valor_produto(
            massa_metal_recuperada_g=massa_metal_recuperada,
            pureza_por_metal=pureza_por_metal
        )
        
        # Análise financeira
        massa_produzida_kg = sum(massa_metal_recuperada.values()) / 1000.0  # g → kg
        
        analise_financeira = self.analisador.analise_financeira(
            custo_reagentes_brl=custos_reagentes['custo_total_reagentes_brl'],
            opex_total_brl=opex['opex_total_brl'],
            valor_produto_brl=valoracao['valor_total_brl'],
            massa_produzida_kg=massa_produzida_kg
        )
        
        return {
            'custos_reagentes': custos_reagentes,
            'opex': opex,
            'valoracao_produto': valoracao,
            'analise_financeira': analise_financeira,
            'massa_produzida_kg': massa_produzida_kg,
            'massa_lodo_ton': massa_lodo_ton
        }
    
    def simular_perfil_feedstock(
        self,
        nome_perfil: str,
        configuracoes_estagios: List[Dict[str, float]],
        volume_m3: float = 1.0,
        eficiencia_captura: float = 0.95
    ) -> Dict:
        """
        Simula processo usando perfil de feedstock pré-definido.
        
        Args:
            nome_perfil: Nome do perfil ('apatita_registro', 'lodo_ete_urbana', etc.)
            configuracoes_estagios: Configurações de pH por estágio
            volume_m3: Volume em m³
            eficiencia_captura: Eficiência de captura de lodo
            
        Returns:
            Dicionário completo com resultados
        """
        # Obter composição do perfil
        composicao = PerfisFeedstock.obter_perfil(nome_perfil)
        
        # Simular processo completo
        resultado = self.simular_processo_completo(
            composicao,
            configuracoes_estagios,
            volume_m3,
            eficiencia_captura,
            incluir_analise_economica=True
        )
        
        # Adicionar informação do perfil
        resultado['perfil_feedstock'] = {
            'nome': nome_perfil,
            'composicao_inicial': composicao
        }
        
        return resultado


def simular_lab_real(
    volume_m3: float,
    ph_final: float,
    composicao: List[Dict],
    *,
    referencia=None,
    agora=None,
) -> Dict:
    """
    Leitura do laboratório a partir do motor real: os mesmos campos que o desktop e a
    PWA mostram, sem política de licença e sem fallback para o modelo didático.
    """
    e = _referencia_comum().constantes("ete_real")
    sim = SimuladorIndustrial(referencia, agora=agora)
    resultado = sim.simular_processo_completo(
        composicao_inicial=composicao,
        # `metal_alvo` só escolhe qual pureza o relatório destaca; não muda a precipitação.
        # Sem ele, `pureza_final_metal_alvo` é zero por construção, não por química.
        configuracoes_estagios=[{"ph": ph_final, "metal_alvo": e["metal_alvo_lab"]}],
        volume_m3=volume_m3,
        eficiencia_captura=e["eficiencia_captura"],
        incluir_analise_economica=True,
    )
    kpis = resultado.get("kpis", {}) or {}
    analise = resultado.get("analise_economica", {}) or {}
    fin = analise.get("analise_financeira", {}) or {}
    # Sustentabilidade: penalizar pH extremo, recompensar eficiência
    sust = min(
        e["sust_max"],
        e["sust_base"] + (kpis.get("rendimento_metalurgico_percent", 0) * e["sust_inclinacao_rendimento"]),
    )
    # Massa de óxido do produto: é a que a própria valoração precifica (a chave
    # `massa_total_lodos_g` nunca existiu no resumo, então o campo saía 0).
    valoracao = analise.get("valoracao_produto", {}).get("valoracao_por_metal", {})
    massa_kg = sum(v.get("massa_oxido_kg", 0.0) for v in valoracao.values())
    rejeito_m3 = volume_m3 * e["rejeito_fracao_volume"]
    return {
        "ok": True,
        "fonte": "ETE",
        "pureza_percent": float(kpis.get("pureza_final_percent", 0)),
        "massa_oxido_kg": massa_kg,
        "sustentabilidade": round(sust, e["arredonda_sust"]),
        "receita_brl": float(fin.get("valor_produto_brl", 0)),
        "roi_percent": float(fin.get("roi_percent", 0)),
        "rejeito_volume_m3": round(rejeito_m3, e["arredonda_rejeito"]),
        "rejeito_ph_estimado": round(ph_final - e["rejeito_ph_deslocamento"], e["arredonda_ph_rejeito"]),
    }


def simular_cascata(*, referencia=None, **kwargs) -> Dict:
    """Atalho da cascata de estagios, usado pelo portao dourado e pela camada PWA."""
    return CascataRefino(_proveniente(referencia)).simular_cascata(**kwargs)


if __name__ == "__main__":
    # Exemplo de uso
    simulador = SimuladorIndustrial()
    
    # Exemplo 1: Apatita de Registro
    print("=" * 80)
    print("SIMULAÇÃO: Apatita de Registro")
    print("=" * 80)
    
    configuracoes = [
        {'ph': 7.0, 'metal_alvo': 'Fe'},   # Remover interferências
        {'ph': 7.5, 'metal_alvo': 'Nd'},  # Precipitar Nd
        {'ph': 8.0, 'metal_alvo': 'Nd'},  # Refinar Nd
        {'ph': 8.5, 'metal_alvo': 'Pr'}   # Precipitar Pr
    ]
    
    resultado = simulador.simular_perfil_feedstock(
        'apatita_registro',
        configuracoes,
        volume_m3=10.0,
        eficiencia_captura=0.95
    )
    
    # Exibir resultados
    kpis = resultado.get('kpis', {})
    analise = resultado.get('analise_economica', {}).get('analise_financeira', {})
    
    print(f"\nKPIs:")
    print(f"  Rendimento Metalúrgico: {kpis.get('rendimento_metalurgico_percent', 0):.2f}%")
    print(f"  Massa de Lodo Gerada: {kpis.get('massa_lodo_gerada_ton', 0):.4f} ton")
    print(f"  Consumo de NaOH: {kpis.get('consumo_naoh_estimado_kg', 0):.2f} kg")
    print(f"  Consumo de Água: {kpis.get('consumo_agua_m3', 0):.2f} m³")
    
    print(f"\nAnálise Financeira:")
    print(f"  Custo Total: R$ {analise.get('custo_total_brl', 0):.2f}")
    print(f"  Valor do Produto: R$ {analise.get('valor_produto_brl', 0):.2f}")
    print(f"  Lucro Bruto: R$ {analise.get('lucro_bruto_brl', 0):.2f}")
    print(f"  Margem Bruta: {analise.get('margem_bruta_percent', 0):.2f}%")
    print(f"  ROI: {analise.get('roi_percent', 0):.2f}%")
    print(f"  Viabilidade: {analise.get('viabilidade', 'INDEFINIDO')}")
    
    if analise.get('alertas'):
        print(f"\nAlertas:")
        for alerta in analise['alertas']:
            print(f"  - {alerta}")
