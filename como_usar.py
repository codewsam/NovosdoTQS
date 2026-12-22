# -*- coding: utf-8 -*-
"""
==============================================================================
G3 ENGENHARIA - GUIA DE UTILIZAÇÃO DOS PLUGINS TQS
Manual interativo com instruções diretas de operação para todos os módulos.
==============================================================================
"""
import os
import subprocess
from TQS import TQSUtil


def abrir_janela_como_usar():
    """Abre uma janela HTML moderna (HTA) explicando a operação de todos os plugins."""
    caminho_script = os.path.dirname(os.path.abspath(__file__))
    hta_path = os.path.join(caminho_script, "como_usar_guia.hta")

    hta_content = """<!DOCTYPE html>
<html>
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
    <meta http-equiv="x-ua-compatible" content="ie=edge" />
    <title>G3 Plugins - Manual de Utilização</title>
    <HTA:APPLICATION ID="oHTA" APPLICATIONNAME="G3PluginsGuia" BORDER="dialog" INNERBORDER="no" SCROLL="yes" SINGLEINSTANCE="yes" WINDOWSTATE="normal" CONTEXTMENU="no" />
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        
        body {
            font-family: 'Segoe UI', Tahoma, -apple-system, BlinkMacSystemFont, sans-serif;
            background: #f1f5f9;
            color: #1e293b;
            font-size: 13px;
            line-height: 1.5;
            padding-bottom: 24px;
        }

        /* TOPBAR */
        .topbar {
            background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
            color: #ffffff;
            padding: 16px 24px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            box-shadow: 0 4px 12px rgba(0,0,0,0.18);
        }

        .topbar-title {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .topbar-icon {
            width: 36px;
            height: 36px;
            background: linear-gradient(135deg, #3b82f6, #1d4ed8);
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 18px;
            box-shadow: 0 2px 6px rgba(0,0,0,0.25);
        }

        .topbar h1 {
            font-size: 18px;
            font-weight: 700;
            letter-spacing: 0.3px;
        }

        .topbar p {
            font-size: 11.5px;
            color: #93c5fd;
            margin-top: 2px;
        }

        .badge-ver {
            background: rgba(255,255,255,0.15);
            padding: 4px 10px;
            border-radius: 20px;
            font-size: 11px;
            font-weight: 600;
            border: 1px solid rgba(255,255,255,0.2);
        }

        /* CONTAINER */
        .container {
            max-width: 900px;
            margin: 18px auto 0 auto;
            padding: 0 20px;
        }

        /* TABS */
        .tabs {
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            margin-bottom: 16px;
            background: #e2e8f0;
            padding: 4px;
            border-radius: 10px;
        }

        .tab-btn {
            flex: 1 1 auto;
            min-width: 140px;
            padding: 9px 12px;
            font-size: 12.5px;
            font-weight: 600;
            border: none;
            background: transparent;
            color: #475569;
            cursor: pointer;
            border-radius: 7px;
            transition: all 0.2s ease;
            text-align: center;
        }

        .tab-btn.active {
            background: #ffffff;
            color: #1d4ed8;
            box-shadow: 0 2px 5px rgba(0,0,0,0.08);
        }

        .tab-btn:hover:not(.active) {
            background: rgba(255,255,255,0.5);
            color: #0f172a;
        }

        /* TAB CONTENT */
        .tab-pane {
            display: none;
        }

        .tab-pane.active {
            display: block;
            animation: fadeIn 0.2s ease-in-out;
        }

        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(4px); }
            to { opacity: 1; transform: translateY(0); }
        }

        /* CARDS */
        .card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 10px;
            padding: 18px 20px;
            margin-bottom: 14px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.03);
        }

        .card-header {
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 12px;
            padding-bottom: 8px;
            border-bottom: 1px solid #f1f5f9;
        }

        .card-header .num {
            width: 24px;
            height: 24px;
            background: #2563eb;
            color: #fff;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 12px;
            font-weight: 700;
        }

        .card-header h2 {
            font-size: 15px;
            font-weight: 700;
            color: #0f172a;
        }

        .feature-box {
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 8px;
            padding: 13px 15px;
            margin-bottom: 12px;
        }

        .feature-title {
            font-size: 13.5px;
            font-weight: 700;
            color: #1e3a8a;
            margin-bottom: 6px;
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .feature-desc {
            font-size: 12.5px;
            color: #475569;
            margin-bottom: 8px;
        }

        .step-list {
            list-style: none;
            display: flex;
            flex-direction: column;
            gap: 7px;
        }

        .step-item {
            display: flex;
            gap: 10px;
            align-items: flex-start;
        }

        .step-badge {
            background: #eff6ff;
            color: #1d4ed8;
            font-weight: 700;
            font-size: 11px;
            padding: 2px 7px;
            border-radius: 5px;
            border: 1px solid #bfdbfe;
            white-space: nowrap;
            margin-top: 1px;
        }

        .step-text {
            flex: 1;
        }

        .step-text strong {
            color: #0f172a;
        }

        /* CALLOUTS */
        .callout {
            padding: 10px 14px;
            border-radius: 8px;
            margin: 10px 0 6px 0;
            font-size: 12px;
            display: flex;
            gap: 8px;
            align-items: flex-start;
        }

        .callout-info {
            background: #f0f9ff;
            border-left: 4px solid #0284c7;
            color: #0369a1;
        }

        .callout-tip {
            background: #f0fdf4;
            border-left: 4px solid #16a34a;
            color: #15803d;
        }

        .callout-alert {
            background: #fffbeb;
            border-left: 4px solid #f59e0b;
            color: #b45309;
        }

        /* FOOTER */
        .footer-btns {
            max-width: 900px;
            margin: 16px auto 0 auto;
            padding: 0 20px;
            display: flex;
            justify-content: flex-end;
        }

        .btn-close {
            background: #0f172a;
            color: #ffffff;
            border: none;
            padding: 9px 24px;
            border-radius: 6px;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            box-shadow: 0 2px 4px rgba(0,0,0,0.15);
        }

        .btn-close:hover {
            background: #1e293b;
        }
    </style>
    <script>
        window.resizeTo(940, 760);
        window.moveTo(
            Math.max(0, Math.floor((screen.availWidth - 940) / 2)),
            Math.max(0, Math.floor((screen.availHeight - 760) / 2))
        );

        function showTab(tabId, btn) {
            var panes = document.getElementsByClassName('tab-pane');
            for (var i = 0; i < panes.length; i++) {
                panes[i].className = 'tab-pane';
            }
            var btns = document.getElementsByClassName('tab-btn');
            for (var j = 0; j < btns.length; j++) {
                btns[j].className = 'tab-btn';
            }
            document.getElementById(tabId).className = 'tab-pane active';
            btn.className = 'tab-btn active';
        }
    </script>
</head>
<body>
    <div class="topbar">
        <div class="topbar-title">
            <div class="topbar-icon">📘</div>
            <div>
                <h1>Manual de Operação - G3 Plugins</h1>
                <p>G3 Engenharia &#9679; Guia prático de utilização das ferramentas</p>
            </div>
        </div>
        <div class="badge-ver">Versão 2.1</div>
    </div>

    <div class="container">
        <!-- NAVEGAÇÃO POR ABAS -->
        <div class="tabs">
            <button class="tab-btn active" onclick="showTab('tab-formas', this)">📋 Fôrmas</button>
            <button class="tab-btn" onclick="showTab('tab-lajes', this)">🏗️ Armação de Laje</button>
            <button class="tab-btn" onclick="showTab('tab-puncao', this)">📌 Armação de Punção</button>
            <button class="tab-btn" onclick="showTab('tab-escadas', this)">📐 Escadas</button>
            <button class="tab-btn" onclick="showTab('tab-utilidades', this)">⚙️ Utilidades</button>
        </div>

        <!-- ABA 1: FÔRMAS -->
        <div id="tab-formas" class="tab-pane active">
            <div class="card">
                <div class="card-header">
                    <div class="num">1</div>
                    <h2>Módulo de Fôrmas</h2>
                </div>

                <!-- 1.1 CRIAR COTAS -->
                <div class="feature-box">
                    <div class="feature-title">📏 Criar Cotas</div>
                    <div class="feature-desc">Cotagem automática inteligente em camadas da planta de fôrmas, pilares e detalhes.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Cota de Pilar</span>
                            <div class="step-text"><strong>Quadrados / Capitéis:</strong> cota os pilares nos maciços, gerando cadeia horizontal contínua de viga a viga e cadeias nos pilares do contorno lateral da planta.</div>
                        </li>
                        <li class="step-item">
                            <span class="step-badge">Cota Geral</span>
                            <div class="step-text"><strong>Planta Completa:</strong> gera as 3 camadas externas (parciais, eixos e total) e fecha as cadeias internas da fôrma.</div>
                        </li>
                        <li class="step-item">
                            <span class="step-badge">Cotar detalhe</span>
                            <div class="step-text">Marque para cotar pequenos sobressaimentos de vigas, degraus entre pilares e linhas de laje (Nível 237) sem encavalar nem entrar no pilar.</div>
                        </li>
                    </ul>
                </div>

                <!-- 1.2 INVERTER E ORGANIZAR -->
                <div class="feature-box">
                    <div class="feature-title">🔄 Inverter e Organizar</div>
                    <div class="feature-desc">Substitui as bolinhas de desnível por textos definitivos e resolve textos sobrepostos.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Vigas</span>
                            <div class="step-text">Converte bolinhas de viga (Nível 11) em <strong>VIGA INVERTIDA xCM</strong> mantendo a orientação e o lado original. Se precisar afastar mais de 40 cm por causa de obstáculos, puxa automaticamente uma linha de chamada com seta (Nível 221).</div>
                        </li>
                        <li class="step-item">
                            <span class="step-badge">Lajes</span>
                            <div class="step-text">Converte bolinhas de laje (Nível 13) em <strong>LAJE REBAIXADA / xCM</strong> posicionando abaixo da espessura <em>h=...</em> da laje.</div>
                        </li>
                        <li class="step-item">
                            <span class="step-badge">Anti-sobreposição</span>
                            <div class="step-text">Ajusta textos de pilares, vigas e cubetas que estejam sobrepostos, respeitando a posição física original dos pilares.</div>
                        </li>
                    </ul>
                </div>

                <!-- 1.3 DETALHE MUDANÇA DE SEÇÃO -->
                <div class="feature-box">
                    <div class="feature-title">🏛️ Detalhe Mudança de Seção Pilares</div>
                    <div class="feature-desc">Gera o painel lateral com todos os pilares que mudam de seção para o pavimento superior.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Operação</span>
                            <div class="step-text">Varre a planta, detecta pilares com seção superior (Nível 244), agrupa pilares iguais (ex: P2/P5), desenha os detalhes em escala 1:25 ampliada à direita da fôrma com cotagem automática e quadro de aviso executivo.</div>
                        </li>
                    </ul>
                </div>

                <!-- 1.4 LINHA DE CORTE & CORRIGIR VAZIOS -->
                <div class="feature-box">
                    <div class="feature-title">✂️ Linha de Corte e Corrigir Vazio</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Linha de Corte</span>
                            <div class="step-text">Conecta automaticamente os marcadores de corte ($CORTEA) no Nível 205 cor 2 (amarelo). Se não houver blocos na fôrma, solicita a seleção de 2 pontos na tela.</div>
                        </li>
                        <li class="step-item">
                            <span class="step-badge">Corrigir Vazio</span>
                            <div class="step-text">Altera as linhas em X de vazio de laje do Nível 241 para o Nível 210 e apaga as setas de direção de laje (Nível 240).</div>
                        </li>
                    </ul>
                </div>
            </div>
        </div>

        <!-- ABA 2: ARMAÇÃO DE LAJE -->
        <div id="tab-lajes" class="tab-pane">
            <div class="card">
                <div class="card-header">
                    <div class="num">2</div>
                    <h2>Módulo de Armação de Laje</h2>
                </div>

                <div class="feature-box">
                    <div class="feature-title">↔️ Armar Laje Horizontal / ↕️ Vertical</div>
                    <div class="feature-desc">Lança faixas de armadura positiva ou negativa com ferros inteligentes na laje.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Configuração</span>
                            <div class="step-text">Defina na janela a bitola, espaçamento, comprimento das dobras, cobrimento e posição do texto.</div>
                        </li>
                        <li class="step-item">
                            <span class="step-badge">Aplicação</span>
                            <div class="step-text">Selecione na tela o contorno da laje ou os dois pontos da faixa para lançamento automático dos ferros.</div>
                        </li>
                    </ul>
                </div>

                <div class="feature-box">
                    <div class="feature-title">🔲 Armar Capitel</div>
                    <div class="feature-desc">Gera a armadura de reforço sobre os capitéis de lajes.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Operação</span>
                            <div class="step-text">Defina as bitolas das malhas superior/inferior e selecione os quadrados dos capitéis na fôrma.</div>
                        </li>
                    </ul>
                </div>

                <div class="feature-box">
                    <div class="feature-title">🕳️ Armar Furos</div>
                    <div class="feature-desc">Armadura de reforço de borda em aberturas, furos de tubulação e passagens de instalações.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Operação</span>
                            <div class="step-text">Configure a bitola e selecione as aberturas na laje para criar as barras diagonais e paralelas de reforço.</div>
                        </li>
                    </ul>
                </div>
            </div>
        </div>

        <!-- ABA 3: ARMAÇÃO DE PUNÇÃO -->
        <div id="tab-puncao" class="tab-pane">
            <div class="card">
                <div class="card-header">
                    <div class="num">3</div>
                    <h2>Módulo de Armação contra Punção</h2>
                </div>

                <div class="feature-box">
                    <div class="feature-title">📋 1. Copiar Pilar da Planta</div>
                    <div class="feature-desc">Captura a geometria e coordenadas do pilar na planta de fôrmas.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Operação</span>
                            <div class="step-text">Na planta de fôrmas, dê um clique sobre o pilar desejado. A geometria é gravada na memória temporária.</div>
                        </li>
                    </ul>
                </div>

                <div class="feature-box">
                    <div class="feature-title">📍 2. Transportar / Colar Pilar</div>
                    <div class="feature-desc">Cola o pilar copiado no desenho de detalhamento para montagem dos conectores de punção.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Operação</span>
                            <div class="step-text">No desenho de armação de punção, clique na tela no ponto onde deseja inserir o pilar com suas linhas de referência e perímetro crítico para lançamento dos conectores (studs / estribos).</div>
                        </li>
                    </ul>
                </div>
            </div>
        </div>

        <!-- ABA 4: ESCADAS -->
        <div id="tab-escadas" class="tab-pane">
            <div class="card">
                <div class="card-header">
                    <div class="num">4</div>
                    <h2>Módulo de Escadas</h2>
                </div>

                <div class="feature-box">
                    <div class="feature-title">📐 Desenhar Escada</div>
                    <div class="feature-desc">Gera a geometria completa da escada em Corte, Planta Baixa e Corte isolado do 1º Lance.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Configuração</span>
                            <div class="step-text">Ajuste os dados geométricos na janela (espelho, piso, espessura da laje, patamares e larguras).</div>
                        </li>
                        <li class="step-item">
                            <span class="step-badge">Inserção</span>
                            <div class="step-text">Clique em <strong>Gerar Escada</strong> e em seguida dê um clique na tela no ponto desejado para posicionar o desenho.</div>
                        </li>
                    </ul>
                </div>

                <div class="feature-box">
                    <div class="feature-title">🏗️ Armar Escada (SmartRebar TQS)</div>
                    <div class="feature-desc">Lança a armadura longitudinal e de distribuição com Ferros Inteligentes no corte e na planta.</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Corte</span>
                            <div class="step-text">Na aba <em>1. Corte / Perfil</em>, defina bitola, espaçamento e cobrimento, clique em <strong>► Escada</strong> e abra uma janela retangular cobrindo o corte da escada.</div>
                        </li>
                        <li class="step-item">
                            <span class="step-badge">Planta</span>
                            <div class="step-text">Na aba <em>2. Planta Baixa</em>, configure os dados, clique em <strong>► Planta Baixa</strong> e abra uma janela retangular sobre a planta da escada.</div>
                        </li>
                    </ul>
                </div>
            </div>
        </div>

        <!-- ABA 5: UTILIDADES -->
        <div id="tab-utilidades" class="tab-pane">
            <div class="card">
                <div class="card-header">
                    <div class="num">5</div>
                    <h2>Utilidades e Ajustes</h2>
                </div>

                <div class="feature-box">
                    <div class="feature-title">🎯 Arredondar Valor Cota</div>
                    <div class="feature-desc">Padroniza as cotas do desenho para medidas construtivas limpas (múltiplos de 0.5 cm).</div>
                    <ul class="step-list">
                        <li class="step-item">
                            <span class="step-badge">Regra</span>
                            <div class="step-text">
                                Ajusta todas as cotas reais (IPOCOT) do desenho automaticamente sem explodir:<br />
                                &bull; Final <strong>.1 a .2 &rarr; .0</strong><br />
                                &bull; Final <strong>.3 a .7 &rarr; .5</strong><br />
                                &bull; Final <strong>.8 a .9 &rarr; 1.0</strong> (próximo inteiro)
                            </div>
                        </li>
                    </ul>
                </div>

                <div class="callout callout-tip">
                    <span>💡</span>
                    <div>
                        <strong>Dica:</strong> Se precisar reverter qualquer alteração, utilize o <strong>Desfazer (Ctrl+Z)</strong> nativo do TQS EAG.
                    </div>
                </div>
            </div>
        </div>
    </div>

    <!-- BOTAO FECHAR -->
    <div class="footer-btns">
        <button class="btn-close" onclick="window.close()">Fechar Manual</button>
    </div>
</body>
</html>
"""

    with open(hta_path, "w", encoding="utf-8-sig") as f:
        f.write(hta_content)

    subprocess.call(["mshta", hta_path])

    if os.path.exists(hta_path):
        try:
            os.remove(hta_path)
        except:
            pass


def meucmd(eag, tqsjan):
    """Comando acionado ao clicar em 'Como Usar' no menu do TQS."""
    abrir_janela_como_usar()


if __name__ == "__main__":
    abrir_janela_como_usar()
