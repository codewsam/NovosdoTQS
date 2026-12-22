# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - LINHA DE CORTE (TQS EAG)
================================================================================
Modulo dedicado a criacao automatica (ou manual por 2 pontos) de linhas de corte
conectando marcadores $CORTEA / LINCOR (Nivel 205, Cor 2, Estilo -1).
================================================================================
"""
import math
from TQS import TQSUtil, TQSDwg, TQSEag


def _diff_angulo_graus(a1, a2):
    d = abs((a1 - a2) % 360.0)
    return min(d, 360.0 - d)


def encontrar_pares_de_corte(dwg):
    """
    Varre o desenho procurando blocos de corte ($CORTEA, LINCOR, etc.)
    e agrupa em pares colineares (verticais, horizontais e inclinados em qualquer angulo).
    """
    pontos_corte = []
    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if tipo == TQSDwg.DWGTYPE_BLOCK:
            nome_bloco = dwg.iterator.blockName.upper()
            if "CORTE" in nome_bloco or "LINCOR" in nome_bloco:
                pontos_corte.append({
                    "x": dwg.iterator.xc,
                    "y": dwg.iterator.yc,
                    "ang": float(dwg.iterator.insertAngle),
                    "bloco": dwg.iterator.blockName
                })

    pares = []
    usados = set()
    n = len(pontos_corte)

    # 1. Cortes Verticais (mesmo X aproximado, delta Y significativo)
    for i in range(n):
        if i in usados:
            continue
        for j in range(i + 1, n):
            if j in usados:
                continue
            p1 = pontos_corte[i]
            p2 = pontos_corte[j]
            if abs(p1["x"] - p2["x"]) <= 2.0 and abs(p1["y"] - p2["y"]) >= 10.0:
                pares.append(((p1["x"], p1["y"]), (p2["x"], p2["y"]), "vertical"))
                usados.add(i)
                usados.add(j)
                break

    # 2. Cortes Horizontais (mesmo Y aproximado, delta X significativo)
    for i in range(n):
        if i in usados:
            continue
        for j in range(i + 1, n):
            if j in usados:
                continue
            p1 = pontos_corte[i]
            p2 = pontos_corte[j]
            if abs(p1["y"] - p2["y"]) <= 2.0 and abs(p1["x"] - p2["x"]) >= 10.0:
                pares.append(((p1["x"], p1["y"]), (p2["x"], p2["y"]), "horizontal"))
                usados.add(i)
                usados.add(j)
                break

    # 3. Cortes Inclinados (qualquer angulo: mesmo insertAngle e pontos colineares ao eixo do bloco)
    for i in range(n):
        if i in usados:
            continue
        p1 = pontos_corte[i]
        melhor_j = None
        melhor_dist = None
        rad = math.radians(p1["ang"])
        ux, uy = math.cos(rad), math.sin(rad)
        for j in range(i + 1, n):
            if j in usados:
                continue
            p2 = pontos_corte[j]
            if _diff_angulo_graus(p1["ang"], p2["ang"]) > 2.0:
                continue
            dx = p2["x"] - p1["x"]
            dy = p2["y"] - p1["y"]
            dist = math.hypot(dx, dy)
            if dist < 10.0:
                continue
            # Distancia perpendicular do vetor (p1->p2) ao eixo do bloco (ou perpendicular a ele)
            perp = abs(-uy * dx + ux * dy)
            paral = abs(ux * dx + uy * dy)
            if min(perp, paral) <= 3.0:
                if melhor_dist is None or dist < melhor_dist:
                    melhor_dist = dist
                    melhor_j = j
        if melhor_j is not None:
            p2 = pontos_corte[melhor_j]
            pares.append(((p1["x"], p1["y"]), (p2["x"], p2["y"]), "inclinado"))
            usados.add(i)
            usados.add(melhor_j)

    return pares


def cmd_linha_de_corte(eag, tqsjan):
    """
    Cria automaticamente as linhas de corte conectando as marcas existentes ($CORTEA).
    Propriedades definidas: Nivel 205, Cor 2 (Amarelo), Estilo de linha -1 (Por nivel).
    Se nao encontrar marcadores automaticos, oferece selecao manual por 2 pontos.
    """
    try:
        dwg = tqsjan.dwg
        pares = encontrar_pares_de_corte(dwg)

        linhas_criadas = 0

        if pares:
            # Configura propriedades da linha de corte: Nivel 205, Cor 2 (Amarelo), Estilo -1 (Por nivel)
            dwg.draw.level = 205
            dwg.draw.color = 2
            dwg.draw.style = -1

            for pt1, pt2, direcao in pares:
                dwg.draw.Line(pt1[0], pt1[1], pt2[0], pt2[1])
                linhas_criadas += 1

            tqsjan.Regen()
            eag.msg.Print("G3 Plugins: %d linha(s) de corte gerada(s) automaticamente!" % linhas_criadas)
            eag.msg.PrintStatus("%d linha(s) de corte gerada(s) com sucesso!" % linhas_criadas)
        else:
            # Fallback interativo: se a forma nao tiver o bloco $CORTEA padrao
            eag.msg.Print("Nenhum marcador de corte automatico encontrado.")
            eag.msg.Print("Modo manual: selecione os dois pontos da linha de corte.")
            
            icod, x1, y1 = eag.locate.GetPoint(tqsjan, "Linha de Corte: Selecione o 1o ponto (ou <Esc> para sair)")
            if icod != 1:
                return
            
            icod2, x2, y2 = eag.locate.GetSecondPoint(
                tqsjan, x1, y1, TQSEag.EAG_RUBLINEAR, TQSEag.EAG_RUBRET_NAOPREEN,
                "Linha de Corte: Selecione o 2o ponto"
            )
            if icod2 != 1:
                return

            dwg.draw.level = 205
            dwg.draw.color = 2
            dwg.draw.style = -1
            dwg.draw.Line(x1, y1, x2, y2)
            tqsjan.Regen()
            eag.msg.Print("G3 Plugins: Linha de corte manual desenhada com sucesso!")

    except Exception as e:
        try:
            TQSUtil.ShowException(e)
        except Exception:
            pass


