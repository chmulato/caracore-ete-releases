"""
Motor de Cálculo de Separação - Fases 2 e 3 do Simulador de Terras Raras

Este módulo implementa a lógica de precipitação fracionada, cálculo de janelas de pH
para separação seletiva, dosagem de reagentes, validação termodinâmica e simulação
de cascata de múltiplos estágios.

Filosofia: "Equilíbrio Químico antes da Lógica" - Todos os cálculos respeitam
a conservação de massa (Lavoisier) e as constantes de equilíbrio termodinâmico.

Autor: Sistema de Simulação de Processos
Data: 2026
"""

import math
from typing import Dict, List, Optional, Tuple

from .errors import ParametroInvalido
from .refdata import Referencia, referencia


def _proveniente(ouv):
    """
    Resolve o provedor de dados. Um caminho de SQLite não é mais aceito: o núcleo
    lê apenas os JSON assinados, para dar o mesmo número no desktop e no navegador.
    """
    if ouv is None:
        return referencia()
    if isinstance(ouv, str):
        raise TypeError(
            "MotorSeparacao/CascataRefino não recebem caminho de banco; injete um "
            "Referencia (etecore.refdata.referencia())."
        )
    return ouv


class MotorSeparacao:
    """
    Motor principal de cálculo de separação de terras raras por precipitação seletiva.
    
    Responsável por:
    - Simular precipitação fracionada em pH específico
    - Encontrar janelas de pH ótimas para separação
    - Calcular dosagem de reagentes
    - Validar consistência termodinâmica (GIGO)
    """
    
    def __init__(self, referencia: Optional[Referencia] = None):
        """
        Args:
            referencia: provedor dos dados de solubilidade; None usa o snapshot assinado.
        """
        self.ref = _proveniente(referencia)
        self.calculador_reagentes = CalculadorReagentes()
    
    def calcular_concentracao_residual(
        self, 
        simbolo: str, 
        ph: float, 
        tipo_precipitado: str = 'hidroxido'
    ) -> Optional[float]:
        """
        Calcula a concentração residual de um metal em solução em um pH específico.
        
        Física do Processo:
        A partir do equilíbrio químico: Kps = [M^n+] × [OH^-]^n
        
        Rearranjando: [M^n+] = Kps / [OH^-]^n
        
        Onde: [OH^-] = 10^(pOH-14) e pOH = 14 - pH
        
        Esta é a concentração máxima que pode permanecer em solução no pH dado.
        Qualquer concentração acima disso precipitará.
        
        Args:
            simbolo: Símbolo químico do elemento
            ph: pH de operação (0-14)
            tipo_precipitado: 'hidroxido' ou 'oxalato'
            
        Returns:
            Concentração residual em mol/L ou None se elemento não encontrado
        """
        params = self.ref.get_solubility_params(simbolo)
        
        if params is None:
            return None
        
        # Validar pH
        if ph < 0 or ph > 14:
            raise ValueError(f"pH deve estar entre 0 e 14. Recebido: {ph}")
        
        # Selecionar Kps apropriado
        if tipo_precipitado.lower() == 'hidroxido':
            kps = params['kps_hidroxido']
            n = params['valencia']
        elif tipo_precipitado.lower() == 'oxalato':
            kps = params['kps_oxalato']
            n = 3  # Oxalatos de terras raras são M2(C2O4)3
        else:
            raise ValueError(f"Tipo de precipitado inválido: {tipo_precipitado}")
        
        # Calcular [OH^-] a partir do pH
        # pOH = 14 - pH
        # [OH^-] = 10^(-pOH) = 10^(-(14-pH)) = 10^(pH-14)
        poh = 14.0 - ph
        oh_concentracao = 10.0 ** (-poh)  # [OH^-] = 10^(-pOH) = 10^(pH-14)
        
        # Calcular concentração residual: [M^n+] = Kps / [OH^-]^n
        if oh_concentracao <= 0:
            # pH muito baixo - todo metal precipita
            return 0.0
        
        oh_potencia = oh_concentracao ** n
        if oh_potencia <= 0:
            return 0.0
        
        concentracao_residual = kps / oh_potencia
        
        # Garantir que não seja negativa
        return max(0.0, concentracao_residual)
    
    def simular_precipitacao(
        self,
        lista_metais: List[Dict[str, float]],
        ph_operacao: float,
        volume_l: float = 1.0,
        tipo_precipitado: str = 'hidroxido'
    ) -> Dict:
        """
        Simula a precipitação fracionada de múltiplos metais em um pH específico.
        
        Args:
            lista_metais: Lista de dicionários com {'simbolo': str, 'concentracao_mol_l': float}
            ph_operacao: pH de operação (0-14)
            volume_l: Volume da solução em litros (padrão: 1.0)
            tipo_precipitado: 'hidroxido' ou 'oxalato' (padrão: 'hidroxido')
            
        Returns:
            Dicionário com resultados da simulação:
            {
                'ph_operacao': float,
                'volume_l': float,
                'metais': [
                    {
                        'simbolo': str,
                        'nome_elemento': str,
                        'concentracao_inicial_mol_l': float,
                        'massa_inicial_g': float,
                        'concentracao_residual_mol_l': float,
                        'massa_residual_g': float,
                        'massa_precipitada_g': float,
                        'porcentagem_precipitada': float,
                        'porcentagem_solucao': float
                    },
                    ...
                ],
                'balanco_massa': {
                    'massa_total_inicial_g': float,
                    'massa_total_lodo_g': float,
                    'massa_total_solucao_g': float,
                    'erro_balanco_g': float,
                    'erro_percentual': float
                },
                'pureza_lodo': float,  # Pureza do lodo (massa de TR / massa total)
                'validacao': {
                    'ph_valido': bool,
                    'balanco_fechado': bool,
                    'erros': List[str],
                    'alertas': List[str]
                }
            }
        """
        # Validação GIGO: pH
        if ph_operacao < 0 or ph_operacao > 14:
            raise ValueError(f"pH deve estar entre 0 e 14. Recebido: {ph_operacao}")
        
        if volume_l <= 0:
            raise ValueError(f"Volume deve ser positivo. Recebido: {volume_l}")
        
        # Inicializar estruturas de dados
        resultados_metais = []
        massa_total_inicial = 0.0
        massa_total_lodo = 0.0
        massa_total_solucao = 0.0
        massa_terras_raras_lodo = 0.0
        erros = []
        alertas = []
        
        # Processar cada metal
        for metal_info in lista_metais:
            simbolo = metal_info.get('simbolo')
            concentracao_inicial = metal_info.get('concentracao_mol_l', 0.0)
            
            if not simbolo:
                erros.append(f"Metal sem símbolo: {metal_info}")
                continue
            
            if concentracao_inicial < 0:
                erros.append(f"Concentração negativa para {simbolo}: {concentracao_inicial}")
                continue
            
            # Obter parâmetros do metal
            params = self.ref.get_solubility_params(simbolo)
            if params is None:
                erros.append(f"Metal não encontrado no banco: {simbolo}")
                continue
            
            # Calcular concentração residual no pH de operação
            concentracao_residual = self.calcular_concentracao_residual(
                simbolo, ph_operacao, tipo_precipitado
            )
            
            if concentracao_residual is None:
                erros.append(f"Erro ao calcular concentração residual para {simbolo}")
                continue
            
            # Garantir que concentração residual não exceda a inicial
            concentracao_residual = min(concentracao_residual, concentracao_inicial)
            
            # Calcular massas
            massa_atomica = params['massa_atomica']
            massa_inicial = concentracao_inicial * volume_l * massa_atomica  # g
            massa_residual = concentracao_residual * volume_l * massa_atomica  # g
            massa_precipitada = massa_inicial - massa_residual  # g
            
            # Garantir que massa precipitada não seja negativa
            massa_precipitada = max(0.0, massa_precipitada)
            massa_residual = massa_inicial - massa_precipitada
            
            # Calcular porcentagens
            if massa_inicial > 0:
                porcentagem_precipitada = (massa_precipitada / massa_inicial) * 100.0
                porcentagem_solucao = (massa_residual / massa_inicial) * 100.0
            else:
                porcentagem_precipitada = 0.0
                porcentagem_solucao = 0.0
            
            # Acumular totais
            massa_total_inicial += massa_inicial
            massa_total_lodo += massa_precipitada
            massa_total_solucao += massa_residual
            
            # Identificar terras raras (para cálculo de pureza)
            lantanideos = ['La', 'Ce', 'Pr', 'Nd', 'Pm', 'Sm', 'Eu', 'Gd', 
                          'Tb', 'Dy', 'Ho', 'Er', 'Tm', 'Yb', 'Lu', 'Y']
            if simbolo in lantanideos:
                massa_terras_raras_lodo += massa_precipitada
            
            # Adicionar resultado do metal
            resultados_metais.append({
                'simbolo': simbolo,
                'nome_elemento': params['nome_elemento'],
                'concentracao_inicial_mol_l': concentracao_inicial,
                'massa_inicial_g': massa_inicial,
                'concentracao_residual_mol_l': concentracao_residual,
                'massa_residual_g': massa_residual,
                'massa_precipitada_g': massa_precipitada,
                'porcentagem_precipitada': porcentagem_precipitada,
                'porcentagem_solucao': porcentagem_solucao
            })
        
        # Calcular pureza do lodo (massa de TR / massa total)
        if massa_total_lodo > 0:
            pureza_lodo = (massa_terras_raras_lodo / massa_total_lodo) * 100.0
        else:
            pureza_lodo = 0.0
        
        # Validar balanço de massa (Lavoisier)
        massa_total_calculada = massa_total_lodo + massa_total_solucao
        erro_balanco = abs(massa_total_inicial - massa_total_calculada)
        
        if massa_total_inicial > 0:
            erro_percentual = (erro_balanco / massa_total_inicial) * 100.0
        else:
            erro_percentual = 0.0
        
        # Tolerância para balanço de massa (0.1% devido a arredondamentos)
        balanco_fechado = erro_percentual < 0.1
        
        if not balanco_fechado:
            alertas.append(f"Balanço de massa com erro: {erro_percentual:.4f}%")
        
        # Construir resultado
        resultado = {
            'ph_operacao': ph_operacao,
            'volume_l': volume_l,
            'tipo_precipitado': tipo_precipitado,
            'metais': resultados_metais,
            'balanco_massa': {
                'massa_total_inicial_g': massa_total_inicial,
                'massa_total_lodo_g': massa_total_lodo,
                'massa_total_solucao_g': massa_total_solucao,
                'massa_terras_raras_lodo_g': massa_terras_raras_lodo,
                'erro_balanco_g': erro_balanco,
                'erro_percentual': erro_percentual
            },
            'pureza_lodo_percentual': pureza_lodo,
            'validacao': {
                'ph_valido': True,
                'balanco_fechado': balanco_fechado,
                'erros': erros,
                'alertas': alertas
            }
        }
        
        return resultado
    
    def encontrar_ph_otimo(
        self,
        metal_alvo: str,
        metal_contaminante: str,
        concentracao_alvo_mol_l: float = 0.01,
        concentracao_contaminante_mol_l: float = 0.01,
        volume_l: float = 1.0,
        pureza_minima: float = 80.0,
        tipo_precipitado: str = 'hidroxido',
        passo_ph: float = 0.01
    ) -> Dict:
        """
        Encontra o pH ótimo para máxima seletividade entre dois metais.
        
        Varre a escala de pH para encontrar o ponto onde a diferença entre
        a precipitação do metal_alvo e do contaminante é máxima.
        
        Args:
            metal_alvo: Símbolo do metal desejado
            metal_contaminante: Símbolo do metal contaminante
            concentracao_alvo_mol_l: Concentração inicial do metal alvo
            concentracao_contaminante_mol_l: Concentração inicial do contaminante
            volume_l: Volume da solução
            pureza_minima: Pureza mínima desejada (%)
            tipo_precipitado: 'hidroxido' ou 'oxalato'
            passo_ph: Incremento de pH para varredura (padrão: 0.01)
            
        Returns:
            Dicionário com resultados:
            {
                'ph_otimo': float,
                'diferenca_maxima': float,
                'pureza_obtida': float,
                'eficiencia_alvo': float,
                'eficiencia_contaminante': float,
                'viabilidade': str,  # 'VIÁVEL', 'MARGINAL', 'INVIÁVEL'
                'mensagem': str,
                'curva_separacao': List[Dict]  # pH, eficiência_alvo, eficiência_contaminante
            }
        """
        # Validar entrada
        if pureza_minima < 0 or pureza_minima > 100:
            raise ParametroInvalido(f"Pureza mínima deve estar entre 0 e 100. Recebido: {pureza_minima}")
        
        # Verificar se metais existem
        params_alvo = self.ref.get_solubility_params(metal_alvo)
        params_cont = self.ref.get_solubility_params(metal_contaminante)
        
        if params_alvo is None:
            raise ValueError(f"Metal alvo não encontrado: {metal_alvo}")
        
        if params_cont is None:
            raise ValueError(f"Metal contaminante não encontrado: {metal_contaminante}")
        
        # Varredura de pH (0 a 14)
        ph_otimo = None
        diferenca_maxima = -float('inf')
        pureza_obtida = 0.0
        eficiencia_alvo_otima = 0.0
        eficiencia_contaminante_otima = 0.0
        curva_separacao = []
        
        ph_atual = 0.0
        while ph_atual <= 14.0:
            try:
                # Calcular concentrações residuais
                conc_residual_alvo = self.calcular_concentracao_residual(
                    metal_alvo, ph_atual, tipo_precipitado
                )
                conc_residual_cont = self.calcular_concentracao_residual(
                    metal_contaminante, ph_atual, tipo_precipitado
                )
                
                if conc_residual_alvo is None or conc_residual_cont is None:
                    ph_atual += passo_ph
                    continue
                
                # Calcular eficiências de precipitação
                if concentracao_alvo_mol_l > 0:
                    massa_precip_alvo = max(0.0, (concentracao_alvo_mol_l - conc_residual_alvo) * volume_l * params_alvo['massa_atomica'])
                    massa_total_alvo = concentracao_alvo_mol_l * volume_l * params_alvo['massa_atomica']
                    eficiencia_alvo = (massa_precip_alvo / massa_total_alvo) * 100.0 if massa_total_alvo > 0 else 0.0
                else:
                    eficiencia_alvo = 0.0
                
                if concentracao_contaminante_mol_l > 0:
                    massa_precip_cont = max(0.0, (concentracao_contaminante_mol_l - conc_residual_cont) * volume_l * params_cont['massa_atomica'])
                    massa_total_cont = concentracao_contaminante_mol_l * volume_l * params_cont['massa_atomica']
                    eficiencia_contaminante = (massa_precip_cont / massa_total_cont) * 100.0 if massa_total_cont > 0 else 0.0
                else:
                    eficiencia_contaminante = 0.0
                
                # Calcular pureza (massa alvo / (massa alvo + massa contaminante))
                massa_total_precip = massa_precip_alvo + massa_precip_cont
                if massa_total_precip > 0:
                    pureza = (massa_precip_alvo / massa_total_precip) * 100.0
                else:
                    pureza = 0.0
                
                # Calcular diferença de eficiência (quanto maior, melhor a separação)
                diferenca = eficiencia_alvo - eficiencia_contaminante
                
                # Armazenar ponto da curva
                curva_separacao.append({
                    'ph': ph_atual,
                    'eficiencia_alvo': eficiencia_alvo,
                    'eficiencia_contaminante': eficiencia_contaminante,
                    'diferenca': diferenca,
                    'pureza': pureza
                })
                
                # Verificar se este é o melhor ponto (maior diferença E pureza mínima atendida)
                if diferenca > diferenca_maxima and pureza >= pureza_minima:
                    diferenca_maxima = diferenca
                    ph_otimo = ph_atual
                    pureza_obtida = pureza
                    eficiencia_alvo_otima = eficiencia_alvo
                    eficiencia_contaminante_otima = eficiencia_contaminante
                
            except Exception as e:
                # Ignorar erros em pH específicos e continuar
                pass
            
            ph_atual += passo_ph
        
        # Determinar viabilidade
        if ph_otimo is None:
            viabilidade = 'INVIÁVEL'
            mensagem = f"Não foi possível encontrar pH que atenda pureza mínima de {pureza_minima}%"
        elif diferenca_maxima < 20.0:
            viabilidade = 'MARGINAL'
            mensagem = f"Separação possível, mas janela de pH é estreita (diferença = {diferenca_maxima:.2f}%)"
        else:
            viabilidade = 'VIÁVEL'
            mensagem = f"Separação viável em pH = {ph_otimo:.2f} com pureza de {pureza_obtida:.2f}%"
        
        resultado = {
            'ph_otimo': ph_otimo,
            'diferenca_maxima': diferenca_maxima,
            'pureza_obtida': pureza_obtida,
            'eficiencia_alvo': eficiencia_alvo_otima,
            'eficiencia_contaminante': eficiencia_contaminante_otima,
            'viabilidade': viabilidade,
            'mensagem': mensagem,
            'curva_separacao': curva_separacao
        }
        
        return resultado
    
    def gerar_veredito_tecnico(
        self,
        lista_metais: List[Dict[str, float]],
        ph_sugerido: float,
        volume_l: float = 1.0,
        tipo_precipitado: str = 'hidroxido',
        preco_naoh_kg: float = 2.5,
        preco_cal_kg: float = 0.8
    ) -> Dict:
        """
        Gera um veredito técnico completo da simulação.
        
        Inclui: pH sugerido, pureza alcançada, eficiência de recuperação,
        custo estimado de reagentes e validações.
        
        Args:
            lista_metais: Lista de metais com concentrações
            ph_sugerido: pH sugerido para operação
            volume_l: Volume da solução
            tipo_precipitado: 'hidroxido' ou 'oxalato'
            preco_naoh_kg: Preço do NaOH em R$/kg
            preco_cal_kg: Preço da Cal em R$/kg
            
        Returns:
            Dicionário com veredito técnico completo
        """
        # Simular precipitação
        resultado_simulacao = self.simular_precipitacao(
            lista_metais, ph_sugerido, volume_l, tipo_precipitado
        )
        
        # Calcular dosagem de reagentes
        # Assumir pH inicial = 5.0 (ácido típico de efluente) como padrão
        # Se não especificado, usar um valor mais realista para efluentes
        ph_inicial = 5.0
        dosagem = self.calculador_reagentes.calcular_dosagem_ph(
            ph_inicial, ph_sugerido, volume_l,
            lista_metais=lista_metais,
            referencia=self.ref
        )
        
        # Calcular custo de reagentes
        custo_naoh = dosagem['massa_naoh_kg'] * preco_naoh_kg
        custo_cal = dosagem['massa_cal_kg'] * preco_cal_kg
        custo_total = custo_naoh + custo_cal
        
        # Calcular eficiência de recuperação de terras raras
        massa_tr_lodo = resultado_simulacao['balanco_massa']['massa_terras_raras_lodo_g']
        massa_tr_total = sum(
            m['massa_inicial_g'] for m in resultado_simulacao['metais']
            if m['simbolo'] in ['La', 'Ce', 'Pr', 'Nd', 'Pm', 'Sm', 'Eu', 'Gd', 
                               'Tb', 'Dy', 'Ho', 'Er', 'Tm', 'Yb', 'Lu', 'Y']
        )
        
        if massa_tr_total > 0:
            eficiencia_recuperacao = (massa_tr_lodo / massa_tr_total) * 100.0
        else:
            eficiencia_recuperacao = 0.0
        
        # Construir veredito técnico
        veredito = {
            'ph_sugerido': ph_sugerido,
            'pureza_alcançada_percentual': resultado_simulacao['pureza_lodo_percentual'],
            'eficiencia_recuperacao_percentual': eficiencia_recuperacao,
            'massa_terras_raras_recuperada_g': massa_tr_lodo,
            'custo_reagentes': {
                'naoh_kg': dosagem['massa_naoh_kg'],
                'cal_kg': dosagem['massa_cal_kg'],
                'custo_naoh_rs': custo_naoh,
                'custo_cal_rs': custo_cal,
                'custo_total_rs': custo_total,
                'custo_por_kg_tr_rs': custo_total / (massa_tr_lodo / 1000.0) if massa_tr_lodo > 0 else 0.0
            },
            'dosagem_reagentes': dosagem,
            'resultado_simulacao': resultado_simulacao,
            'recomendacao': self._gerar_recomendacao(resultado_simulacao, eficiencia_recuperacao)
        }
        
        return veredito
    
    def _gerar_recomendacao(self, resultado: Dict, eficiencia: float) -> str:
        """Gera recomendação técnica baseada nos resultados."""
        if not resultado['validacao']['balanco_fechado']:
            return "ATENÇÃO: Balanço de massa não fecha. Revisar cálculos."
        
        if eficiencia < 50:
            return "Eficiência baixa. Considerar múltiplos estágios ou ajuste de pH."
        elif eficiencia < 80:
            return "Eficiência moderada. Avaliar viabilidade econômica."
        else:
            return "Eficiência adequada. Processo viável tecnicamente."


class CalculadorReagentes:
    """
    Calculadora de dosagem de reagentes para ajuste de pH.
    
    Implementa cálculos estequiométricos para neutralização e elevação de pH.
    """
    
    def calcular_dosagem_ph(
        self,
        ph_inicial: float,
        ph_alvo: float,
        volume_l: float,
        tipo_reagente: str = 'naoh',
        lista_metais: Optional[List[Dict[str, float]]] = None,
        referencia: Optional[Referencia] = None
    ) -> Dict:
        """
        Calcula a dosagem de reagente necessária para ajustar o pH.
        
        Física do Processo:
        Para elevar o pH, adicionamos base (OH^-):
        - NaOH: NaOH → Na^+ + OH^-
        - Ca(OH)2: Ca(OH)2 → Ca^2+ + 2OH^-
        
        A quantidade de OH^- necessária depende de:
        1. Diferença de pH (neutralização de H+ e elevação de [OH^-])
        2. Consumo de OH^- pela precipitação dos metais: M^n+ + nOH^- → M(OH)n
        
        Args:
            ph_inicial: pH inicial da solução
            ph_alvo: pH desejado
            volume_l: Volume da solução em litros
            tipo_reagente: 'naoh' ou 'cal' (Ca(OH)2)
            lista_metais: Lista opcional de metais com {'simbolo': str, 'concentracao_mol_l': float}
                         para calcular consumo de OH- pela precipitação
            referencia: provedor dos parâmetros de solubilidade (ver `etecore.refdata`)
            
        Returns:
            Dicionário com dosagem calculada:
            {
                'massa_naoh_kg': float,
                'massa_cal_kg': float,
                'moles_oh_necessarias': float,
                'moles_oh_neutralizacao': float,
                'moles_oh_precipitacao': float,
                'ph_inicial': float,
                'ph_alvo': float,
                'volume_l': float
            }
        """
        # Validar pH
        if ph_inicial < 0 or ph_inicial > 14:
            raise ParametroInvalido(f"pH inicial deve estar entre 0 e 14. Recebido: {ph_inicial}")

        # Sem provedor, o termo de precipitação sumia em silêncio e a dosagem saía
        # baixa. `None` resolve o snapshot comum; caminho de banco continua recusado.
        referencia = _proveniente(referencia)
        
        if ph_alvo < 0 or ph_alvo > 14:
            raise ParametroInvalido(f"pH alvo deve estar entre 0 e 14. Recebido: {ph_alvo}")
        
        if ph_alvo <= ph_inicial:
            raise ParametroInvalido(f"pH alvo deve ser maior que pH inicial para elevação de pH")
        
        if volume_l <= 0:
            raise ParametroInvalido(f"Volume deve ser positivo. Recebido: {volume_l}")
        
        # Calcular concentrações de H+ e OH-
        h_inicial = 10.0 ** (-ph_inicial)
        h_alvo = 10.0 ** (-ph_alvo)
        oh_inicial = 10.0 ** (ph_inicial - 14.0)
        oh_alvo = 10.0 ** (ph_alvo - 14.0)
        
        # Calcular moles de OH- necessárias
        # Para elevar pH, precisamos adicionar OH- suficiente para:
        # 1. Neutralizar H+ existente (se pH < 7)
        # 2. Elevar [OH^-] até o valor desejado
        
        if ph_inicial < 7.0:
            # Neutralizar H+ até pH = 7
            h_neutro = 10.0 ** (-7.0)
            moles_h_neutralizar = (h_inicial - h_neutro) * volume_l
            
            # Elevar de pH 7 até pH alvo
            oh_neutro = 10.0 ** (7.0 - 14.0)  # 10^-7
            moles_oh_elevacao = (oh_alvo - oh_neutro) * volume_l
            
            moles_oh = moles_h_neutralizar + moles_oh_elevacao
        else:
            # pH inicial >= 7, apenas elevar [OH^-]
            delta_oh = oh_alvo - oh_inicial
            moles_oh = delta_oh * volume_l
        
        # Garantir valor positivo e razoável
        # Se o valor for muito pequeno, usar uma estimativa mínima baseada na diferença de pH
        if moles_oh < 1e-4:
            # Aproximação: para cada unidade de pH, precisamos de aproximadamente 0.001 mol/L de OH-
            delta_ph = ph_alvo - ph_inicial
            moles_oh = delta_ph * 0.001 * volume_l
        
        moles_oh_neutralizacao = max(1e-4, moles_oh)  # Mínimo de 0.1 mmol
        
        # Calcular consumo de OH- pela precipitação dos metais
        moles_oh_precipitacao = 0.0
        if lista_metais is not None:
            # Para cada metal que precipita como M(OH)n, precisamos de n moles de OH- por mol de metal
            for metal_info in lista_metais:
                simbolo = metal_info.get('simbolo')
                concentracao_inicial = metal_info.get('concentracao_mol_l', 0.0)
                
                if not simbolo or concentracao_inicial <= 0:
                    continue
                
                # Obter parâmetros do metal
                params = referencia.get_solubility_params(simbolo)
                if params is None:
                    continue
                
                # Calcular concentração residual no pH alvo
                # Usar método do MotorSeparacao para calcular concentração residual
                motor_temp = MotorSeparacao(referencia)
                conc_residual = motor_temp.calcular_concentracao_residual(
                    simbolo, ph_alvo, 'hidroxido'
                )
                
                if conc_residual is None:
                    continue
                
                # Massa precipitada (mol)
                conc_precipitada = max(0.0, concentracao_inicial - conc_residual)
                moles_metal_precipitado = conc_precipitada * volume_l
                
                # Consumo de OH-: n moles de OH- por mol de metal (onde n = valência)
                valencia = params['valencia']
                moles_oh_precipitacao += moles_metal_precipitado * valencia
        
        # Total de moles de OH- necessárias
        moles_oh_total = moles_oh_neutralizacao + moles_oh_precipitacao
        
        # Massas molares
        mm_naoh = 40.0  # g/mol
        mm_caoh2 = 74.0  # g/mol (Ca(OH)2 fornece 2 OH^- por mol)
        
        # Calcular massas
        massa_naoh_kg = (moles_oh_total * mm_naoh) / 1000.0  # kg
        massa_cal_kg = (moles_oh_total * mm_caoh2 / 2.0) / 1000.0  # kg (divide por 2 porque Ca(OH)2 tem 2 OH^-)
        
        # Ajuste empírico: adicionar 20% de excesso para compensar capacidade tampão
        fator_seguranca = 1.2
        massa_naoh_kg *= fator_seguranca
        massa_cal_kg *= fator_seguranca
        
        return {
            'massa_naoh_kg': massa_naoh_kg,
            'massa_cal_kg': massa_cal_kg,
            'moles_oh_necessarias': moles_oh_total * fator_seguranca,
            'moles_oh_neutralizacao': moles_oh_neutralizacao,
            'moles_oh_precipitacao': moles_oh_precipitacao,
            'ph_inicial': ph_inicial,
            'ph_alvo': ph_alvo,
            'volume_l': volume_l,
            'tipo_reagente': tipo_reagente
        }


class CascataRefino:
    """
    Simulador de cascata de múltiplos estágios para refino de terras raras.
    
    Implementa a Fase 3 do desenvolvimento: Operações em Cascata.
    Permite simular múltiplos tanques em série, onde o sobrenadante de um estágio
    serve como alimentação do próximo, permitindo fracionamento sequencial e
    aumento progressivo de pureza.
    
    Características:
    - Múltiplos estágios com pH independente
    - Eficiência de captura por estágio (simula arraste real)
    - Recirculação de lodo opcional
    - Cálculo de pureza acumulada
    - Otimização global de estágios e pHs
    """
    
    def __init__(self, referencia: Optional[Referencia] = None):
        """
        Args:
            referencia: provedor partilhado com o motor de separação; None usa o snapshot.
        """
        self.ref = _proveniente(referencia)
        self.motor = MotorSeparacao(self.ref)
    
    def simular_cascata(
        self,
        composicao_inicial: List[Dict[str, float]],
        configuracoes_estagios: List[Dict[str, float]],
        volume_l: float = 1.0,
        eficiencia_captura: float = 0.95,
        recirculacao_lodo: bool = False,
        taxa_recirculacao: float = 0.0,
        tipo_precipitado: str = 'hidroxido'
    ) -> Dict:
        """
        Simula uma cascata de N estágios de precipitação.
        
        Física do Processo:
        Cada estágio opera como um tanque de precipitação seguido de decantador:
        1. Recebe alimentação (solução do estágio anterior ou inicial)
        2. Ajusta pH para valor específico do estágio
        3. Precipita metais conforme Kps e pH
        4. Decanta: separa lodo (sólido) do sobrenadante (líquido)
        5. Sobrenadante vai para próximo estágio
        6. Lodo é removido (ou recirculado se configurado)
        
        A eficiência de captura simula a realidade: nem todo sólido precipitado
        é recuperado no fundo do decantador (há arraste no sobrenadante).
        
        Args:
            composicao_inicial: Lista de metais com {'simbolo': str, 'concentracao_mol_l': float}
            configuracoes_estagios: Lista de configurações por estágio:
                [{'ph': float, 'metal_alvo': str (opcional)}, ...]
            volume_l: Volume da solução em litros (padrão: 1.0)
            eficiencia_captura: Eficiência de captura do lodo (0.0-1.0, padrão: 0.95)
                Ex: 0.95 = 95% do lodo é capturado, 5% arrasta no sobrenadante
            recirculacao_lodo: Se True, permite recirculação de lodo
            taxa_recirculacao: Fração do lodo recirculado (0.0-1.0, padrão: 0.0)
            tipo_precipitado: 'hidroxido' ou 'oxalato'
            
        Returns:
            Dicionário completo com resultados de cada estágio e totais:
            {
                'estagios': [
                    {
                        'numero_estagio': int,
                        'ph_aplicado': float,
                        'composicao_entrada': List[Dict],
                        'resultado_precipitacao': Dict,
                        'massa_lodo_capturado_g': float,
                        'massa_lodo_arrastado_g': float,
                        'composicao_saida': List[Dict],
                        'pureza_lodo_estagio': float,
                        'eficiencia_remocao_por_metal': Dict[str, float]
                    },
                    ...
                ],
                'resumo_global': {
                    'numero_estagios': int,
                    'pureza_final_metal_alvo': float,
                    'massa_total_recuperada_g': float,
                    'massa_total_perdida_g': float,
                    'eficiencia_global': float,
                    'consumo_total_oh_mol': float,
                    'consumo_total_naoh_kg': float
                },
                'balanco_massa_global': {
                    'massa_inicial_total_g': float,
                    'massa_final_lodos_g': float,
                    'massa_final_solucao_g': float,
                    'massa_perdida_arraste_g': float,
                    'erro_balanco_percentual': float
                },
                'validacao': {
                    'balanco_fechado': bool,
                    'erros': List[str],
                    'alertas': List[str]
                }
            }
        """
        # Validações iniciais
        if not composicao_inicial:
            raise ValueError("Composição inicial não pode estar vazia")
        
        if not configuracoes_estagios:
            raise ValueError("Deve haver pelo menos um estágio configurado")
        
        if eficiencia_captura < 0 or eficiencia_captura > 1:
            raise ValueError(f"Eficiência de captura deve estar entre 0 e 1. Recebido: {eficiencia_captura}")
        
        if taxa_recirculacao < 0 or taxa_recirculacao > 1:
            raise ValueError(f"Taxa de recirculação deve estar entre 0 e 1. Recebido: {taxa_recirculacao}")
        
        # Inicializar estruturas
        resultados_estagios = []
        composicao_atual = composicao_inicial.copy()
        massa_total_lodos = 0.0
        massa_total_perdida = 0.0
        consumo_total_oh = 0.0
        erros = []
        alertas = []
        
        # Processar cada estágio
        for idx, config in enumerate(configuracoes_estagios, start=1):
            ph_estagio = config.get('ph')
            metal_alvo = config.get('metal_alvo')  # Opcional: metal focado neste estágio
            
            if ph_estagio is None:
                erros.append(f"Estágio {idx}: pH não especificado")
                continue
            
            # Validação GIGO: pH deve estar entre 0 e 14
            if ph_estagio < 0 or ph_estagio > 14:
                raise ValueError(f"Estágio {idx}: pH deve estar entre 0 e 14. Recebido: {ph_estagio}")
            
            # Simular precipitação neste estágio
            try:
                resultado_precip = self.motor.simular_precipitacao(
                    composicao_atual,
                    ph_estagio,
                    volume_l,
                    tipo_precipitado
                )
            except Exception as e:
                erros.append(f"Estágio {idx}: Erro na simulação - {e}")
                continue
            
            # Calcular eficiência de captura (simula arraste real)
            # Parte do lodo é capturada, parte arrasta no sobrenadante
            massa_lodo_total_estagio = resultado_precip['balanco_massa']['massa_total_lodo_g']
            massa_lodo_capturado = massa_lodo_total_estagio * eficiencia_captura
            massa_lodo_arrastado = massa_lodo_total_estagio * (1.0 - eficiencia_captura)
            
            # Calcular composição do sobrenadante (saída do estágio)
            # Inclui: concentração residual + arraste de lodo
            composicao_saida = []
            eficiencia_remocao = {}
            
            for metal_resultado in resultado_precip['metais']:
                simbolo = metal_resultado['simbolo']
                massa_residual = metal_resultado['massa_residual_g']
                
                # Obter massa atômica do banco de dados
                params = self.ref.get_solubility_params(simbolo)
                massa_atomica = params['massa_atomica'] if params else 144.24  # Fallback para Nd
                
                # Adicionar arraste de lodo ao sobrenadante
                # Encontrar massa precipitada deste metal
                massa_precipitada = metal_resultado['massa_precipitada_g']
                massa_arrastada = massa_precipitada * (1.0 - eficiencia_captura)
                
                # Massa total no sobrenadante = residual + arrastada
                massa_total_saida = massa_residual + massa_arrastada
                concentracao_saida = massa_total_saida / (volume_l * massa_atomica) if volume_l > 0 and massa_atomica > 0 else 0.0
                
                composicao_saida.append({
                    'simbolo': simbolo,
                    'concentracao_mol_l': max(0.0, concentracao_saida),
                    'massa_total_g': massa_total_saida
                })
                
            # Calcular eficiência de remoção (considerando captura)
            massa_inicial_metal = metal_resultado['massa_inicial_g']
            if massa_inicial_metal > 0 and massa_lodo_total_estagio > 0:
                fracao_metal_no_lodo = metal_resultado['massa_precipitada_g'] / massa_lodo_total_estagio
                massa_metal_capturado = massa_lodo_capturado * fracao_metal_no_lodo
                eficiencia = (massa_metal_capturado / massa_inicial_metal) * 100.0
                eficiencia_remocao[simbolo] = eficiencia
            else:
                eficiencia_remocao[simbolo] = 0.0
            
            # Calcular pureza do lodo capturado neste estágio
            # Considerar apenas o lodo capturado (não o arrastado)
            massa_tr_lodo_capturado = 0.0
            lantanideos = ['La', 'Ce', 'Pr', 'Nd', 'Pm', 'Sm', 'Eu', 'Gd', 
                          'Tb', 'Dy', 'Ho', 'Er', 'Tm', 'Yb', 'Lu', 'Y']
            
            for metal_resultado in resultado_precip['metais']:
                if metal_resultado['simbolo'] in lantanideos:
                    fracao_metal = metal_resultado['massa_precipitada_g'] / massa_lodo_total_estagio if massa_lodo_total_estagio > 0 else 0.0
                    massa_tr_lodo_capturado += massa_lodo_capturado * fracao_metal
            
            pureza_lodo_estagio = (massa_tr_lodo_capturado / massa_lodo_capturado * 100.0) if massa_lodo_capturado > 0 else 0.0
            
            # Calcular consumo de OH- neste estágio
            # Usar pH do estágio anterior ou pH inicial padrão
            if idx == 1:
                ph_anterior = 5.0  # pH inicial padrão
            else:
                ph_anterior = configuracoes_estagios[idx-2]['ph']
            
            dosagem = self.motor.calculador_reagentes.calcular_dosagem_ph(
                ph_anterior, ph_estagio, volume_l,
                lista_metais=composicao_atual,
                referencia=self.ref
            )
            consumo_oh_estagio = dosagem['moles_oh_necessarias']
            consumo_total_oh += consumo_oh_estagio
            
            # Recirculação de lodo (se configurado)
            if recirculacao_lodo and taxa_recirculacao > 0 and idx > 1:
                # Parte do lodo volta para o primeiro estágio
                massa_recirculada = massa_lodo_capturado * taxa_recirculacao
                # Ajustar composição inicial do primeiro estágio (simplificado)
                alertas.append(f"Recirculação: {massa_recirculada:.4f} g de lodo recirculado")
            
            # Armazenar resultado do estágio
            resultados_estagios.append({
                'numero_estagio': idx,
                'ph_aplicado': ph_estagio,
                'metal_alvo': metal_alvo,
                'composicao_entrada': composicao_atual.copy(),
                'resultado_precipitacao': resultado_precip,
                'massa_lodo_capturado_g': massa_lodo_capturado,
                'massa_lodo_arrastado_g': massa_lodo_arrastado,
                'composicao_saida': composicao_saida,
                'pureza_lodo_estagio': pureza_lodo_estagio,
                'eficiencia_remocao_por_metal': eficiencia_remocao,
                'consumo_oh_mol': consumo_oh_estagio
            })
            
            # Atualizar composição para próximo estágio
            composicao_atual = composicao_saida
            massa_total_lodos += massa_lodo_capturado
            massa_total_perdida += massa_lodo_arrastado
        
        # Calcular resumo global
        # Massa inicial: calcular a partir da composição inicial
        massa_inicial_total = 0.0
        if resultados_estagios:
            primeiro_resultado = resultados_estagios[0]['resultado_precipitacao']
            for metal in primeiro_resultado['metais']:
                massa_inicial_total += metal['massa_inicial_g']
        
        # Massa final em solução (último estágio)
        massa_final_solucao = sum(
            m['massa_total_g'] for m in composicao_atual
        ) if composicao_atual else 0.0
        
        # IMPORTANTE: A massa perdida (arraste) JÁ ESTÁ INCLUÍDA na massa_final_solucao
        # porque o arraste vai para o sobrenadante. Portanto, o balanço é:
        # massa_inicial = massa_lodos_capturados + massa_final_solucao
        # (a massa_perdida não é adicional, ela está dentro de massa_final_solucao)
        
        # Calcular pureza final do metal alvo (se especificado)
        metal_alvo_final = configuracoes_estagios[-1].get('metal_alvo')
        pureza_final = 0.0
        if metal_alvo_final and resultados_estagios:
            # Soma de lodos capturados contendo o metal alvo
            massa_alvo_total_lodos = 0.0
            massa_total_todos_lodos = 0.0
            
            for estagio in resultados_estagios:
                resultado = estagio['resultado_precipitacao']
                massa_lodo_estagio = estagio['massa_lodo_capturado_g']
                
                if massa_lodo_estagio > 0:
                    for metal in resultado['metais']:
                        if metal['simbolo'] == metal_alvo_final:
                            fracao = metal['massa_precipitada_g'] / resultado['balanco_massa']['massa_total_lodo_g'] if resultado['balanco_massa']['massa_total_lodo_g'] > 0 else 0.0
                            massa_alvo_total_lodos += massa_lodo_estagio * fracao
                    massa_total_todos_lodos += massa_lodo_estagio
            
            if massa_total_todos_lodos > 0:
                pureza_final = (massa_alvo_total_lodos / massa_total_todos_lodos) * 100.0
        
        # Balanço de massa global
        # massa_inicial = massa_lodos_capturados + massa_final_solucao
        # (massa_final_solucao já inclui o arraste)
        massa_final_calculada = massa_total_lodos + massa_final_solucao
        erro_balanco = abs(massa_inicial_total - massa_final_calculada)
        erro_percentual = (erro_balanco / massa_inicial_total * 100.0) if massa_inicial_total > 0 else 0.0
        
        # Consumo total de NaOH
        mm_naoh = 40.0  # g/mol
        consumo_total_naoh = (consumo_total_oh * mm_naoh) / 1000.0  # kg
        
        # Eficiência global
        eficiencia_global = ((massa_inicial_total - massa_final_solucao) / massa_inicial_total * 100.0) if massa_inicial_total > 0 else 0.0
        
        resultado = {
            'estagios': resultados_estagios,
            'resumo_global': {
                'numero_estagios': len(configuracoes_estagios),
                'pureza_final_metal_alvo': pureza_final,
                'metal_alvo': metal_alvo_final,
                'massa_total_recuperada_g': massa_total_lodos,
                'massa_total_perdida_g': massa_total_perdida,
                'eficiencia_global': eficiencia_global,
                'consumo_total_oh_mol': consumo_total_oh,
                'consumo_total_naoh_kg': consumo_total_naoh
            },
            'balanco_massa_global': {
                'massa_inicial_total_g': massa_inicial_total,
                'massa_final_lodos_g': massa_total_lodos,
                'massa_final_solucao_g': massa_final_solucao,
                'massa_perdida_arraste_g': massa_total_perdida,  # Informacional: arraste incluído em massa_final_solucao
                'massa_total_final_calculada_g': massa_final_calculada,
                'erro_balanco_g': erro_balanco,
                'erro_balanco_percentual': erro_percentual
            },
            'validacao': {
                'balanco_fechado': erro_percentual < 0.5,
                'erros': erros,
                'alertas': alertas
            }
        }
        
        return resultado
    
    def calcular_pureza_acumulada(
        self,
        resultado_cascata: Dict,
        metal_alvo: str
    ) -> Dict:
        """
        Calcula a pureza acumulada de um metal alvo após múltiplos estágios.
        
        Demonstra como a repetição do processo eleva a pureza progressivamente.
        A pureza acumulada considera todos os lodos capturados até o estágio atual,
        permitindo visualizar a melhoria progressiva de 80% para 99.9%.
        
        Args:
            resultado_cascata: Resultado de simular_cascata()
            metal_alvo: Símbolo do metal alvo
            
        Returns:
            Dicionário com pureza por estágio e acumulada:
            {
                'pureza_por_estagio': [float, ...],
                'pureza_acumulada_por_estagio': [float, ...],
                'pureza_final': float,
                'melhoria_pureza': float  # Diferença entre primeiro e último estágio
            }
        """
        pureza_por_estagio = []
        pureza_acumulada = []
        
        massa_alvo_total_acumulada = 0.0
        massa_total_todos_acumulada = 0.0
        
        for estagio in resultado_cascata['estagios']:
            # Pureza do estágio individual (apenas lodo deste estágio)
            resultado = estagio['resultado_precipitacao']
            massa_lodo_estagio = estagio['massa_lodo_capturado_g']
            
            # Encontrar massa do metal alvo no lodo deste estágio
            massa_alvo_estagio = 0.0
            for metal in resultado['metais']:
                if metal['simbolo'] == metal_alvo:
                    fracao_metal = metal['massa_precipitada_g'] / resultado['balanco_massa']['massa_total_lodo_g'] if resultado['balanco_massa']['massa_total_lodo_g'] > 0 else 0.0
                    massa_alvo_estagio = massa_lodo_estagio * fracao_metal
                    break
            
            # Pureza individual do estágio
            pureza_estagio = (massa_alvo_estagio / massa_lodo_estagio * 100.0) if massa_lodo_estagio > 0 else 0.0
            pureza_por_estagio.append(pureza_estagio)
            
            # Acumular para pureza acumulada (todos os lodos até este estágio)
            massa_alvo_total_acumulada += massa_alvo_estagio
            massa_total_todos_acumulada += massa_lodo_estagio
            
            # Pureza acumulada até este estágio
            pureza_acum = (massa_alvo_total_acumulada / massa_total_todos_acumulada * 100.0) if massa_total_todos_acumulada > 0 else 0.0
            pureza_acumulada.append(pureza_acum)
        
        pureza_final = pureza_acumulada[-1] if pureza_acumulada else 0.0
        pureza_inicial = pureza_acumulada[0] if pureza_acumulada else 0.0
        melhoria = pureza_final - pureza_inicial
        
        return {
            'metal_alvo': metal_alvo,
            'pureza_por_estagio': pureza_por_estagio,
            'pureza_acumulada_por_estagio': pureza_acumulada,
            'pureza_final': pureza_final,
            'pureza_inicial': pureza_inicial,
            'melhoria_pureza': melhoria,
            'numero_estagios': len(pureza_por_estagio)
        }
    
    def otimizar_cascata(
        self,
        composicao_inicial: List[Dict[str, float]],
        metal_alvo: str,
        pureza_meta: float = 99.9,
        pureza_minima_aceitavel: float = 80.0,
        ph_min: float = 5.0,
        ph_max: float = 10.0,
        eficiencia_captura: float = 0.95,
        max_estagios: int = 10
    ) -> Dict:
        """
        Otimiza a cascata para atingir uma meta de pureza, minimizando uso de reagentes.
        
        Algoritmo:
        1. Testa diferentes números de estágios (1 até max_estagios)
        2. Para cada número, testa diferentes sequências de pH
        3. Seleciona configuração que atinge pureza_meta com menor consumo de NaOH
        
        Args:
            composicao_inicial: Lista de metais iniciais
            metal_alvo: Metal que se deseja purificar
            pureza_meta: Pureza desejada (%, padrão: 99.9)
            pureza_minima_aceitavel: Pureza mínima aceitável (%, padrão: 80.0)
            ph_min: pH mínimo a testar (padrão: 5.0)
            ph_max: pH máximo a testar (padrão: 10.0)
            eficiencia_captura: Eficiência de captura (padrão: 0.95)
            max_estagios: Número máximo de estágios a testar (padrão: 10)
            
        Returns:
            Dicionário com configuração otimizada:
            {
                'numero_estagios_otimo': int,
                'configuracao_otima': List[Dict],
                'pureza_atingida': float,
                'consumo_naoh_kg': float,
                'viabilidade': str,  # 'VIÁVEL', 'MARGINAL', 'INVIÁVEL'
                'mensagem': str
            }
        """
        melhor_configuracao = None
        menor_consumo = float('inf')
        melhor_pureza = 0.0
        melhor_num_estagios = 0
        
        # Encontrar pH ótimo inicial para o metal alvo
        # Usar o método encontrar_ph_otimo para identificar pH de início
        ph_otimo_inicial = None
        for contaminante in composicao_inicial:
            if contaminante['simbolo'] != metal_alvo:
                resultado_ph = self.motor.encontrar_ph_otimo(
                    metal_alvo,
                    contaminante['simbolo'],
                    concentracao_alvo_mol_l=0.01,
                    concentracao_contaminante_mol_l=contaminante.get('concentracao_mol_l', 0.01),
                    pureza_minima=pureza_minima_aceitavel
                )
                if resultado_ph['ph_otimo']:
                    ph_otimo_inicial = resultado_ph['ph_otimo']
                    break
        
        if ph_otimo_inicial is None:
            ph_otimo_inicial = 7.5  # Fallback
        
        # Testar diferentes números de estágios
        for num_estagios in range(1, max_estagios + 1):
            # Gerar sequência de pHs progressivos
            # Estratégia: usar pH ótimo como base e criar sequência ao redor
            phs = []
            
            if ph_otimo_inicial and ph_min <= ph_otimo_inicial <= ph_max:
                # Construir sequência centrada no pH ótimo
                if num_estagios == 1:
                    phs = [ph_otimo_inicial]
                elif num_estagios == 2:
                    phs = [ph_otimo_inicial - 0.3, ph_otimo_inicial + 0.3]
                else:
                    # Distribuir pHs ao redor do ótimo
                    intervalo = min(1.0, (ph_max - ph_min) / num_estagios)
                    inicio = max(ph_min, ph_otimo_inicial - (num_estagios - 1) * intervalo / 2)
                    for i in range(num_estagios):
                        ph = inicio + i * intervalo
                        ph = min(ph_max, max(ph_min, ph))  # Garantir dentro dos limites
                        phs.append(ph)
            else:
                # Fallback: distribuição uniforme
                passo_ph = (ph_max - ph_min) / (num_estagios + 1)
                for i in range(num_estagios):
                    ph = ph_min + (i + 1) * passo_ph
                    phs.append(ph)
            
            # Garantir que pHs estão ordenados
            phs = sorted(phs)
            
            # Criar configuração de estágios
            configuracao = [{'ph': ph, 'metal_alvo': metal_alvo} for ph in phs]
            
            # Simular cascata
            try:
                resultado = self.simular_cascata(
                    composicao_inicial,
                    configuracao,
                    eficiencia_captura=eficiencia_captura
                )
                
                # Calcular pureza acumulada
                pureza_info = self.calcular_pureza_acumulada(resultado, metal_alvo)
                pureza_atingida = pureza_info['pureza_final']
                consumo_naoh = resultado['resumo_global']['consumo_total_naoh_kg']
                
                # Verificar se atinge meta e tem menor consumo
                if pureza_atingida >= pureza_meta:
                    if consumo_naoh < menor_consumo:
                        menor_consumo = consumo_naoh
                        melhor_pureza = pureza_atingida
                        melhor_configuracao = configuracao
                        melhor_num_estagios = num_estagios
                
            except Exception:
                # Ignorar erros e continuar testando
                continue
        
        # Determinar viabilidade
        if melhor_configuracao is None:
            viabilidade = 'INVIÁVEL'
            mensagem = f"Não foi possível atingir pureza de {pureza_meta}% com até {max_estagios} estágios"
        elif melhor_pureza >= pureza_meta:
            viabilidade = 'VIÁVEL'
            mensagem = f"Configuração otimizada: {melhor_num_estagios} estágios, pureza {melhor_pureza:.2f}%, consumo {menor_consumo:.4f} kg NaOH"
        else:
            viabilidade = 'MARGINAL'
            mensagem = f"Pureza máxima atingida: {melhor_pureza:.2f}% (meta: {pureza_meta}%)"
        
        return {
            'numero_estagios_otimo': melhor_num_estagios,
            'configuracao_otima': melhor_configuracao or [],
            'pureza_atingida': melhor_pureza,
            'consumo_naoh_kg': menor_consumo if menor_consumo != float('inf') else 0.0,
            'viabilidade': viabilidade,
            'mensagem': mensagem,
            'pureza_meta': pureza_meta
        }


# Exemplo de uso
if __name__ == "__main__":
    print("=== Motor de Separação de Terras Raras - Fase 2 ===\n")
    
    # Inicializar motor
    motor = MotorSeparacao()
    
    # Exemplo 1: Simular precipitação
    print("1. Simulação de Precipitação Fracionada")
    print("-" * 60)
    
    lista_metais = [
        {'simbolo': 'Nd', 'concentracao_mol_l': 0.01},
        {'simbolo': 'Pr', 'concentracao_mol_l': 0.01},
        {'simbolo': 'Fe', 'concentracao_mol_l': 0.005}
    ]
    
    resultado = motor.simular_precipitacao(lista_metais, ph_operacao=8.0, volume_l=1.0)
    
    print(f"pH de operação: {resultado['ph_operacao']}")
    print(f"\nResultados por metal:")
    for metal in resultado['metais']:
        print(f"  {metal['simbolo']:3s} - {metal['nome_elemento']:15s}: "
              f"{metal['porcentagem_precipitada']:6.2f}% precipitado, "
              f"{metal['porcentagem_solucao']:6.2f}% em solução")
    
    print(f"\nBalanço de Massa:")
    print(f"  Total inicial: {resultado['balanco_massa']['massa_total_inicial_g']:.4f} g")
    print(f"  Total lodo: {resultado['balanco_massa']['massa_total_lodo_g']:.4f} g")
    print(f"  Total solução: {resultado['balanco_massa']['massa_total_solucao_g']:.4f} g")
    print(f"  Erro: {resultado['balanco_massa']['erro_percentual']:.4f}%")
    print(f"  Pureza do lodo: {resultado['pureza_lodo_percentual']:.2f}%")
    
    # Exemplo 2: Encontrar pH ótimo
    print("\n\n2. Cálculo de Janela de Separação")
    print("-" * 60)
    
    resultado_ph = motor.encontrar_ph_otimo(
        metal_alvo='Nd',
        metal_contaminante='Pr',
        concentracao_alvo_mol_l=0.01,
        concentracao_contaminante_mol_l=0.01,
        pureza_minima=80.0,
        passo_ph=0.1
    )
    
    print(f"pH ótimo: {resultado_ph['ph_otimo']:.2f}")
    print(f"Viabilidade: {resultado_ph['viabilidade']}")
    print(f"Pureza obtida: {resultado_ph['pureza_obtida']:.2f}%")
    print(f"Eficiência alvo (Nd): {resultado_ph['eficiencia_alvo']:.2f}%")
    print(f"Eficiência contaminante (Pr): {resultado_ph['eficiencia_contaminante']:.2f}%")
    print(f"Mensagem: {resultado_ph['mensagem']}")
    
    # Exemplo 3: Veredito técnico
    print("\n\n3. Veredito Técnico Completo")
    print("-" * 60)
    
    veredito = motor.gerar_veredito_tecnico(
        lista_metais=lista_metais,
        ph_sugerido=8.0,
        volume_l=1.0
    )
    
    print(f"pH sugerido: {veredito['ph_sugerido']:.2f}")
    print(f"Pureza alcançada: {veredito['pureza_alcançada_percentual']:.2f}%")
    print(f"Eficiência de recuperação: {veredito['eficiencia_recuperacao_percentual']:.2f}%")
    print(f"Massa de TR recuperada: {veredito['massa_terras_raras_recuperada_g']:.4f} g")
    print(f"\nCusto de Reagentes:")
    print(f"  NaOH: {veredito['custo_reagentes']['naoh_kg']:.4f} kg = R$ {veredito['custo_reagentes']['custo_naoh_rs']:.2f}")
    print(f"  Cal: {veredito['custo_reagentes']['cal_kg']:.4f} kg = R$ {veredito['custo_reagentes']['custo_cal_rs']:.2f}")
    print(f"  Total: R$ {veredito['custo_reagentes']['custo_total_rs']:.2f}")
    if veredito['massa_terras_raras_recuperada_g'] > 0:
        print(f"  Custo por kg de TR: R$ {veredito['custo_reagentes']['custo_por_kg_tr_rs']:.2f}")
    print(f"\nRecomendação: {veredito['recomendacao']}")
    
    # Exemplo 4: Cascata de Refino (Fase 3)
    print("\n\n4. Simulação de Cascata de Refino (Fase 3)")
    print("=" * 60)
    
    cascata = CascataRefino()
    
    composicao_inicial = [
        {'simbolo': 'Nd', 'concentracao_mol_l': 0.01},
        {'simbolo': 'Pr', 'concentracao_mol_l': 0.01},
        {'simbolo': 'Fe', 'concentracao_mol_l': 0.005}
    ]
    
    configuracoes = [
        {'ph': 7.0, 'metal_alvo': 'Fe'},  # Estágio 1: Remover Fe
        {'ph': 7.5, 'metal_alvo': 'Nd'},  # Estágio 2: Precipitar Nd
        {'ph': 8.5, 'metal_alvo': 'Pr'}   # Estágio 3: Precipitar Pr residual
    ]
    
    resultado_cascata = cascata.simular_cascata(
        composicao_inicial,
        configuracoes,
        volume_l=1.0,
        eficiencia_captura=0.95
    )
    
    print(f"\nResumo Global:")
    print(f"  Número de estágios: {resultado_cascata['resumo_global']['numero_estagios']}")
    print(f"  Pureza final (Nd): {resultado_cascata['resumo_global']['pureza_final_metal_alvo']:.2f}%")
    print(f"  Massa total recuperada: {resultado_cascata['resumo_global']['massa_total_recuperada_g']:.4f} g")
    print(f"  Consumo total NaOH: {resultado_cascata['resumo_global']['consumo_total_naoh_kg']:.4f} kg")
    print(f"  Eficiência global: {resultado_cascata['resumo_global']['eficiencia_global']:.2f}%")
    
    print(f"\nDetalhamento por Estágio:")
    for estagio in resultado_cascata['estagios']:
        print(f"\n  Estágio {estagio['numero_estagio']}: pH = {estagio['ph_aplicado']:.2f}")
        print(f"    Lodo capturado: {estagio['massa_lodo_capturado_g']:.4f} g")
        print(f"    Lodo arrastado: {estagio['massa_lodo_arrastado_g']:.4f} g")
        print(f"    Pureza do lodo: {estagio['pureza_lodo_estagio']:.2f}%")
        print(f"    Eficiência de remoção:")
        for simbolo, efic in estagio['eficiencia_remocao_por_metal'].items():
            print(f"      {simbolo}: {efic:.2f}%")
    
    # Calcular pureza acumulada
    pureza_info = cascata.calcular_pureza_acumulada(resultado_cascata, 'Nd')
    print(f"\nPureza Acumulada (Nd):")
    print(f"  Inicial: {pureza_info['pureza_inicial']:.2f}%")
    print(f"  Final: {pureza_info['pureza_final']:.2f}%")
    print(f"  Melhoria: {pureza_info['melhoria_pureza']:.2f} pontos percentuais")
    print(f"  Por estágio: {[f'{p:.2f}%' for p in pureza_info['pureza_acumulada_por_estagio']]}")
    
    # Otimização
    print(f"\n\n5. Otimização de Cascata")
    print("=" * 60)
    
    otimizacao = cascata.otimizar_cascata(
        composicao_inicial,
        metal_alvo='Nd',
        pureza_meta=99.0,
        max_estagios=5
    )
    
    print(f"Viabilidade: {otimizacao['viabilidade']}")
    print(f"Mensagem: {otimizacao['mensagem']}")
    if otimizacao['configuracao_otima']:
        print(f"\nConfiguração Otimizada ({otimizacao['numero_estagios_otimo']} estágios):")
        for i, config in enumerate(otimizacao['configuracao_otima'], 1):
            print(f"  Estágio {i}: pH = {config['ph']:.2f}")
