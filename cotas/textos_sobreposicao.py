# -*- coding: utf-8 -*-
"""
Organizacao anti-sobreposicao de textos de pilares, vigas e lajes utilizada
no pos-processamento do modo cotar_forma.
"""
import math

try:
    from TQS import TQSDwg
except Exception:
    TQSDwg = None

from .tqs_dim import (
    _bbox_texto,
    _boxes_colidem,
    _garantir_ipocot_carregado,
    _normalizar_angulo,
    coletar_cotas_existentes,
)
from .geometria import extrair_geometria_forma


def _desenhar_seta_chamada_pilar(dwg, x_fim_patamar, x_joelho, y_patamar, x_seta, y_seta):
    """
    Desenha uma linha de chamada com patamar horizontal (sublinhando o texto do pilar)
    e seta na ponta tocando o pilar, no nivel 221 (padrao de cotas/chamadas do TQS).
    """
    dwg.draw.level = 221
    dwg.draw.color = -1
    dwg.draw.style = 0

    # 1. Patamar horizontal sob o nome do pilar
    dwg.draw.Line(x_fim_patamar, y_patamar, x_joelho, y_patamar)
    # 2. Linha diagonal do joelho ate a borda do pilar
    dwg.draw.Line(x_joelho, y_patamar, x_seta, y_seta)

    # 3. Seta na ponta (x_seta, y_seta) apontando de (x_joelho, y_patamar) para (x_seta, y_seta)
    dx = x_joelho - x_seta
    dy = y_patamar - y_seta
    comp = math.hypot(dx, dy)
    if comp > 1.0:
        ang_base = math.atan2(dy, dx)
        comp_seta = 6.0
        abertura = math.radians(18.0)
        for sinal in (-1.0, 1.0):
            ang_asa = ang_base + sinal * abertura
            xa = x_seta + comp_seta * math.cos(ang_asa)
            ya = y_seta + comp_seta * math.sin(ang_asa)
            dwg.draw.Line(x_seta, y_seta, xa, ya)


def organizar_textos_sem_sobreposicao(dwg, geo=None, cotas=None):
    """
    Reorganiza automaticamente textos de pilares (P1..Pn + secao), vigas (V101..Vn + secao
    + VIGA INVERTIDA) e lajes (L103 + h=15 + LAJE REBAIXADA) para eliminar colisoes com
    linhas de cota, ticks e textos de cota.
    Quando um pilar precisa ser afastado da linha de cota, desenha tambem a linha de
    chamada com seta e patamar sublinhando o nome do pilar (padrao executivo de obra).
    """
    _garantir_ipocot_carregado()
    if geo is None:
        geo = extrair_geometria_forma(dwg)
    if not geo:
        return 0

    if cotas is None:
        cotas = coletar_cotas_existentes(dwg)
    else:
        cotas_dwg = coletar_cotas_existentes(dwg)
        if len(cotas_dwg) > len(cotas):
            cotas = cotas_dwg

    # Coleta todas as caixas de textos de cota (nivel 216) e linhas de cota principais (nivel 221)
    caixas_cota_txt = []
    linhas_cota_v = []  # (x_linha, y_min, y_max)
    linhas_cota_h = []  # (y_linha, x_min, x_max)
    todos_segmentos_cota = []  # (xmin, ymin, xmax, ymax)

    for c in cotas:
        bx_txt = _bbox_texto(c["x"], c["y"], c.get("h", 10.0), c.get("ang", 0.0), c["texto"])
        caixas_cota_txt.append(bx_txt)
        todos_segmentos_cota.append(bx_txt)

        if c.get("orient") == "V" and c.get("p1") is not None and c.get("p2") is not None:
            xv = c["pos_linha"]
            p_min = min(c["p1"], c["p2"])
            p_max = max(c["p1"], c["p2"])
            yv1 = p_min - 12.5
            yv2 = p_max + 12.5
            linhas_cota_v.append((xv, yv1, yv2))
            # Haste fina da linha de cota vertical + blocos de tick nas extremidades
            todos_segmentos_cota.append((xv - 0.8, yv1, xv + 0.8, yv2))
            todos_segmentos_cota.append((xv - 5.0, p_min - 5.0, xv + 5.0, p_min + 5.0))
            todos_segmentos_cota.append((xv - 5.0, p_max - 5.0, xv + 5.0, p_max + 5.0))
        elif c.get("orient") == "H" and c.get("p1") is not None and c.get("p2") is not None:
            yh = c["pos_linha"]
            p_min = min(c["p1"], c["p2"])
            p_max = max(c["p1"], c["p2"])
            xh1 = p_min - 12.5
            xh2 = p_max + 12.5
            linhas_cota_h.append((yh, xh1, xh2))
            todos_segmentos_cota.append((xh1, yh - 0.8, xh2, yh + 0.8))
            todos_segmentos_cota.append((p_min - 5.0, yh - 5.0, p_min + 5.0, yh + 5.0))
            todos_segmentos_cota.append((p_max - 5.0, yh - 5.0, p_max + 5.0, yh + 5.0))

        for ln in c.get("lines", []):
            lvl, lx1, ly1, lx2, ly2 = ln
            if abs(lx1 - lx2) < 0.05 and abs(ly1 - ly2) < 0.05:
                continue
            b_ln = (min(lx1, lx2), min(ly1, ly2), max(lx1, lx2), max(ly1, ly2))
            todos_segmentos_cota.append(b_ln)
            # Se for linha de chamada vertical longa, adiciona tambem em linhas_cota_v
            if abs(lx1 - lx2) < 0.5 and abs(ly2 - ly1) >= 15.0:
                linhas_cota_v.append((0.5 * (lx1 + lx2), min(ly1, ly2), max(ly1, ly2)))

    # Coleta textos estruturais: Pilares (9, 12), Vigas (8, 11), Lajes (10, 13) e Linhas 242
    pilares_txt = []
    vigas_txt = []
    lajes_txt = []
    linhas_242 = []
    linhas_corte = []

    pilar_atual = None
    viga_atual = None
    laje_atual = None

    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if dwg.iterator.inBlock != 0:
            continue

        nivel = dwg.iterator.level
        addr = dwg.iterator.GetElementReadPosition()

        if tipo == TQSDwg.DWGTYPE_LINE and nivel == 242:
            linhas_242.append({
                "addr": addr,
                "x1": dwg.iterator.x1,
                "y1": dwg.iterator.y1,
                "x2": dwg.iterator.x2,
                "y2": dwg.iterator.y2,
            })
        elif tipo == TQSDwg.DWGTYPE_LINE and nivel in (200, 205):
            linhas_corte.append((
                min(dwg.iterator.x1, dwg.iterator.x2) - 2.0,
                min(dwg.iterator.y1, dwg.iterator.y2) - 2.0,
                max(dwg.iterator.x1, dwg.iterator.x2) + 2.0,
                max(dwg.iterator.y1, dwg.iterator.y2) + 2.0,
            ))
        elif tipo == TQSDwg.DWGTYPE_TEXT:
            txt = dwg.iterator.text.strip()
            x1, y1 = dwg.iterator.x1, dwg.iterator.y1
            x2, y2 = dwg.iterator.x2, dwg.iterator.y2
            h = dwg.iterator.textHeight
            ang = _normalizar_angulo(dwg.iterator.textAngle)

            if nivel == 9 and txt.upper().startswith("P"):
                pilar_atual = {
                    "nome": txt,
                    "addr_nome": addr,
                    "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                    "h": h, "ang": ang,
                    "secao": None,
                }
                pilares_txt.append(pilar_atual)
            elif nivel == 12 and pilar_atual is not None and pilar_atual["secao"] is None:
                pilar_atual["secao"] = {
                    "texto": txt,
                    "addr": addr,
                    "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                    "h": h, "ang": ang,
                }
            elif nivel == 8 and txt.upper().startswith("V"):
                viga_atual = {
                    "nome": txt,
                    "addr_nome": addr,
                    "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                    "h": h, "ang": ang,
                    "secao": None,
                    "invertida": None,
                }
                vigas_txt.append(viga_atual)
            elif nivel == 11:
                if "/" in txt and viga_atual is not None and viga_atual["secao"] is None:
                    viga_atual["secao"] = {
                        "texto": txt,
                        "addr": addr,
                        "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                        "h": h, "ang": ang,
                    }
                elif "INVERTIDA" in txt.upper():
                    # Associa ao cabecalho da viga na mesma faixa
                    for v in vigas_txt:
                        if v["ang"] == ang:
                            if ang == 0.0 and abs(v["y1"] - y1) <= 15.0:
                                v["invertida"] = {
                                    "texto": txt, "addr": addr,
                                    "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                                    "h": h, "ang": ang,
                                }
                                break
                            elif ang == 90.0 and abs(v["x1"] - x1) <= 15.0:
                                v["invertida"] = {
                                    "texto": txt, "addr": addr,
                                    "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                                    "h": h, "ang": ang,
                                }
                                break
            elif nivel == 10 and txt.upper().startswith("L"):
                laje_atual = {
                    "nome": txt,
                    "addr_nome": addr,
                    "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                    "h": h, "ang": ang,
                    "itens": [],
                }
                lajes_txt.append(laje_atual)
            elif nivel == 13 and any(ch.isalpha() for ch in txt):
                if laje_atual is not None and abs(x1 - laje_atual["x1"]) <= 45.0 and 0.0 <= (laje_atual["y1"] - y1) <= 115.0:
                    laje_atual["itens"].append({
                        "texto": txt,
                        "addr": addr,
                        "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                        "h": h, "ang": ang,
                    })
                else:
                    for lj in lajes_txt:
                        if abs(x1 - lj["x1"]) <= 45.0 and 0.0 <= (lj["y1"] - y1) <= 115.0:
                            lj["itens"].append({
                                "texto": txt,
                                "addr": addr,
                                "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                                "h": h, "ang": ang,
                            })
                            break

    ajustes = 0

    # -------------------------------------------------------------------------
    # 1. AJUSTAR TEXTOS DE VIGAS HORIZONTAIS QUE COLIDEM COM LINHAS DE COTA VERTICAIS
    # -------------------------------------------------------------------------
    for v in vigas_txt:
        if v["ang"] != 0.0 or v["secao"] is None:
            continue
        sec = v["secao"]
        inv = v["invertida"]

        # Verifica se alguma linha de cota vertical cruza o titulo V... ou a secao b/h
        b_nome = _bbox_texto(v["x1"], v["y1"], v["h"], 0.0, v["nome"])
        b_sec = _bbox_texto(sec["x1"], sec["y1"], sec["h"], 0.0, sec["texto"])

        colide_v = False
        for xv, yv1, yv2 in linhas_cota_v:
            b_lv = (xv - 6.0, yv1, xv + 4.0, yv2)
            if _boxes_colidem(b_nome, b_lv, margem=2.0) or _boxes_colidem(b_sec, b_lv, margem=2.0):
                colide_v = True
                break

        if not colide_v:
            continue

        larg_nome = len(v["nome"]) * v["h"]
        larg_sec = len(sec["texto"]) * sec["h"]
        larg_inv = (len(inv["texto"]) * inv["h"]) if inv else 0.0

        # Procura um X inicial livre para o grupo [V..., b/h, VIGA INVERTIDA]
        # mantendo o mesmo Y
        y_v = v["y1"]
        x_orig = v["x1"]
        candidatos_x = []
        # Adiciona candidatos logo apos qualquer linha de cota vertical que esteja na faixa da viga
        xvs_proximos = sorted(
            [xv for xv, yv1, yv2 in linhas_cota_v if yv1 <= y_v <= yv2 and -20.0 <= (xv - x_orig) <= 220.0]
        )
        for xv in xvs_proximos:
            candidatos_x.append(xv + 8.0)

        # Adiciona candidatos logo apos linhas de corte verticais (ex: corte D-D em x=320.1)
        for lc in sorted(linhas_corte):
            if (lc[2] - lc[0]) <= 15.0 and lc[1] <= y_v <= lc[3]:
                candidatos_x.append(lc[2] + 8.0)

        candidatos_x.extend([
            x_orig + 42.0,
            x_orig + 48.0,
            x_orig + 55.0,
            x_orig + 165.0,
            x_orig + 175.0,
            x_orig + 310.0,
            x_orig + 25.0,
            x_orig - 20.0,
        ])

        melhor_x = None
        for xc in candidatos_x:
            bn = _bbox_texto(xc, y_v, v["h"], 0.0, v["nome"])
            xs_cand = xc + larg_nome + 12.0
            bs = _bbox_texto(xs_cand, y_v, sec["h"], 0.0, sec["texto"])

            # Verifica se bn ou bs batem em alguma linha de cota vertical ou linha de corte
            bate = False
            for xv, yv1, yv2 in linhas_cota_v:
                b_lv = (xv - 6.0, yv1, xv + 4.0, yv2)
                if _boxes_colidem(bn, b_lv, margem=1.5) or _boxes_colidem(bs, b_lv, margem=1.5):
                    bate = True
                    break
            if not bate:
                for lc in linhas_corte:
                    if _boxes_colidem(bn, lc, margem=2.0) or _boxes_colidem(bs, lc, margem=2.0):
                        bate = True
                        break
            if not bate:
                melhor_x = xc
                break

        if melhor_x is not None and abs(melhor_x - x_orig) > 0.5:
            dx_n = melhor_x - v["x1"]
            dwg.edit.Move(v["addr_nome"], dx_n, 0.0)
            v["x1"] = melhor_x
            v["x2"] += dx_n

            novo_x_sec = melhor_x + larg_nome + 12.0
            dx_s = novo_x_sec - sec["x1"]
            dy_s = y_v - sec["y1"]
            dwg.edit.Move(sec["addr"], dx_s, dy_s)
            sec["x1"] = novo_x_sec
            sec["x2"] += dx_s
            sec["y1"] = y_v
            sec["y2"] = y_v

            if inv is not None:
                novo_x_inv = novo_x_sec + larg_sec + 14.0
                # Se novo_x_inv cruzar alguma linha vertical ou linha de corte, empurra logo para depois dela
                bi_test = _bbox_texto(novo_x_inv, y_v, inv["h"], 0.0, inv["texto"])
                for xv, yv1, yv2 in sorted(linhas_cota_v):
                    b_lv = (xv - 6.0, yv1, xv + 4.0, yv2)
                    if _boxes_colidem(bi_test, b_lv, margem=1.5) and abs(xv - novo_x_inv) <= 180.0:
                        novo_x_inv = max(novo_x_inv, xv + 8.0)
                        bi_test = _bbox_texto(novo_x_inv, y_v, inv["h"], 0.0, inv["texto"])
                for lc in sorted(linhas_corte):
                    # Apenas linhas de corte verticais (largura pequena em X)
                    if (lc[2] - lc[0]) <= 15.0 and _boxes_colidem(bi_test, lc, margem=2.0):
                        novo_x_inv = max(novo_x_inv, lc[2] + 6.0)
                        bi_test = _bbox_texto(novo_x_inv, y_v, inv["h"], 0.0, inv["texto"])
                dx_i = novo_x_inv - inv["x1"]
                dy_i = y_v - inv["y1"]
                dwg.edit.Move(inv["addr"], dx_i, dy_i)
                inv["x1"] = novo_x_inv
                inv["x2"] += dx_i
                inv["y1"] = y_v
                inv["y2"] = y_v

            ajustes += 1

    # -------------------------------------------------------------------------
    # 2. AJUSTAR TEXTOS DE PILARES (P1..Pn + SECAO) E CRIAR SETA DE CHAMADA
    # -------------------------------------------------------------------------
    pilares_bboxes = geo["pilares_bboxes"]

    # Coleta obstaculos fixos (vigas, lajes, linhas de concreto, cotas) para posicionar pilares
    obstaculos_para_pilar = list(todos_segmentos_cota) + list(pilares_bboxes) + list(linhas_corte)
    for v in vigas_txt:
        obstaculos_para_pilar.append(_bbox_texto(v["x1"], v["y1"], v["h"], v["ang"], v["nome"]))
        if v["secao"]:
            s = v["secao"]
            obstaculos_para_pilar.append(_bbox_texto(s["x1"], s["y1"], s["h"], s["ang"], s["texto"]))
        if v["invertida"]:
            i_obj = v["invertida"]
            obstaculos_para_pilar.append(_bbox_texto(i_obj["x1"], i_obj["y1"], i_obj["h"], i_obj["ang"], i_obj["texto"]))

    for p in pilares_txt:
        sec = p["secao"]
        b_p = _bbox_texto(p["x1"], p["y1"], p["h"], p["ang"], p["nome"])
        b_s = _bbox_texto(sec["x1"], sec["y1"], sec["h"], sec["ang"], sec["texto"]) if sec else b_p
        b_conj = (
            min(b_p[0], b_s[0]),
            min(b_p[1], b_s[1]),
            max(b_p[2], b_s[2]),
            max(b_p[3], b_s[3]),
        )

        # Encontra o poligono do pilar (Nivel 4) mais proximo
        pilar_box = None
        menor_d = float("inf")
        for pb in pilares_bboxes:
            pcx = 0.5 * (pb[0] + pb[2])
            pcy = 0.5 * (pb[1] + pb[3])
            d = math.hypot(p["x1"] - pcx, p["y1"] - pcy)
            if d < menor_d:
                menor_d = d
                pilar_box = pb

        # Verifica se o texto atual do pilar colide com alguma cota ou linha de concreto
        colide = False
        for obs in todos_segmentos_cota:
            if _boxes_colidem(b_conj, obs, margem=2.5):
                colide = True
                break

        if not colide:
            continue

        larg_conj = b_conj[2] - b_conj[0]
        alt_conj = b_conj[3] - b_conj[1]
        dy_sec = (sec["y1"] - p["y1"]) if sec else -18.0
        dx_sec = (sec["x1"] - p["x1"]) if sec else 0.0

        # Gera candidatos de posicao (x_novo, y_novo) ao redor do pilar
        pcx = 0.5 * (pilar_box[0] + pilar_box[2]) if pilar_box else p["x1"]
        pcy = 0.5 * (pilar_box[1] + pilar_box[3]) if pilar_box else p["y1"]

        candidatos = [
            # A direita da linha de cota vertical e abaixo do pilar (ideal p/ P1)
            (pcx + 62.0, pcy - 52.0),
            (pcx + 68.0, pcy - 56.0),
            # A esquerda do pilar e abaixo (ideal p/ P2, P3, P4)
            (pcx - larg_conj - 18.0, pcy - 32.0),
            (pcx - larg_conj - 18.0, pcy - 42.0),
            # A direita do pilar e abaixo (caso nao haja cota a direita)
            (pcx + 25.0, pcy - 38.0),
            (pcx + 25.0, pcy - 48.0),
            # A esquerda mais afastado (caso haja cota a esquerda)
            (pcx - larg_conj - 55.0, pcy - 32.0),
            # Acima e a direita/esquerda
            (pcx + 62.0, pcy + 30.0),
            (pcx - larg_conj - 18.0, pcy + 30.0),
        ]

        escolhido = None
        for cx_cand, cy_cand in candidatos:
            bp_c = _bbox_texto(cx_cand, cy_cand, p["h"], p["ang"], p["nome"])
            bs_c = _bbox_texto(cx_cand + dx_sec, cy_cand + dy_sec, sec["h"], sec["ang"], sec["texto"]) if sec else bp_c
            bc_c = (
                min(bp_c[0], bs_c[0]),
                min(bp_c[1], bs_c[1]),
                max(bp_c[2], bs_c[2]),
                max(bp_c[3], bs_c[3]),
            )

            # Verifica colisao com cotas, pilares e vigas
            livre = True
            for obs in obstaculos_para_pilar:
                if _boxes_colidem(bc_c, obs, margem=3.0):
                    livre = False
                    break
            # Evita tambem cruzar segmentos horizontais/verticais de concreto (vigas)
            if livre:
                for xv, yv1, yv2 in geo["seg_vert"]:
                    if _boxes_colidem(bc_c, (xv - 1.0, yv1, xv + 1.0, yv2), margem=2.0):
                        livre = False
                        break
            if livre:
                for yh, xh1, xh2 in geo["seg_horiz"]:
                    if _boxes_colidem(bc_c, (xh1, yh - 1.0, xh2, yh + 1.0), margem=2.0):
                        livre = False
                        break

            if livre:
                escolhido = (cx_cand, cy_cand, bc_c)
                break

        if escolhido is not None:
            nx, ny, bc_novo = escolhido
            dx = nx - p["x1"]
            dy = ny - p["y1"]
            dwg.edit.Move(p["addr_nome"], dx, dy)
            if sec is not None:
                dwg.edit.Move(sec["addr"], dx, dy)

            p["x1"] = nx
            p["y1"] = ny
            if sec is not None:
                sec["x1"] += dx
                sec["y1"] += dy

            obstaculos_para_pilar.append(bc_novo)

            # Se o texto do pilar ficou mais afastado do pilar (ou atravessou uma linha de cota),
            # desenha a seta de chamada com patamar sublinhando o nome do pilar (padrao Foto 1)
            if pilar_box is not None:
                y_patamar = ny - 3.0
                if nx >= pilar_box[2]:
                    x_joelho = nx - 4.0
                    x_fim_patamar = nx + larg_conj + 2.0
                    x_seta = min(pilar_box[2], max(pilar_box[0] + 6.0, 0.5 * (pilar_box[0] + pilar_box[2]) + 4.0))
                    y_seta = pilar_box[1] if y_patamar < pilar_box[1] else pilar_box[3]
                else:
                    x_joelho = nx + larg_conj + 4.0
                    x_fim_patamar = nx - 2.0
                    x_seta = max(pilar_box[0], min(pilar_box[2] - 6.0, 0.5 * (pilar_box[0] + pilar_box[2]) - 4.0))
                    y_seta = pilar_box[1] if y_patamar < pilar_box[1] else pilar_box[3]

                dist_pilar = math.hypot(x_joelho - x_seta, y_patamar - y_seta)
                if dist_pilar >= 40.0:
                    for l242 in linhas_242:
                        if abs(l242["x1"] - pcx) <= 5.0 and abs(l242["y1"] - pcy) <= 5.0:
                            dwg.edit.Erase(l242["addr"])

                    _desenhar_seta_chamada_pilar(
                        dwg, x_fim_patamar, x_joelho, y_patamar, x_seta, y_seta
                    )

            ajustes += 1

    # -------------------------------------------------------------------------
    # 3. AJUSTAR BLOCOS DE LAJE (L103 / h=15 / LAJE REBAIXADA) SE COLIDIREM COM COTAS
    # -------------------------------------------------------------------------
    for lj in lajes_txt:
        bloco_elems = [{"addr": lj["addr_nome"], "x1": lj["x1"], "y1": lj["y1"], "h": lj["h"], "ang": lj["ang"], "texto": lj["nome"]}]
        for it in lj["itens"]:
            bloco_elems.append(it)

        def _bloco_laje_colide(dx_t, dy_t):
            for el in bloco_elems:
                bx = _bbox_texto(el["x1"] + dx_t, el["y1"] + dy_t, el["h"], el["ang"], el["texto"])
                for obs in todos_segmentos_cota:
                    if _boxes_colidem(bx, obs, margem=1.5):
                        return True
                for lc in linhas_corte:
                    if _boxes_colidem(bx, lc, margem=2.5):
                        return True
                for v in vigas_txt:
                    if v["invertida"]:
                        inv = v["invertida"]
                        bi = _bbox_texto(inv["x1"], inv["y1"], inv["h"], inv["ang"], inv["texto"])
                        if _boxes_colidem(bx, bi, margem=2.5):
                            return True
            return False

        if _bloco_laje_colide(0.0, 0.0):
            encontrou = None
            for dy_c in (0.0, 15.0, -15.0, 75.0, 88.0, 95.0, -45.0, -60.0):
                for dx_c in (0.0, 18.0, 20.0, 22.0, 24.0, 26.0, 28.0, 32.0, -14.0, -25.0):
                    if not _bloco_laje_colide(dx_c, dy_c):
                        encontrou = (dx_c, dy_c)
                        break
                if encontrou:
                    break
            if encontrou:
                dx_c, dy_c = encontrou
                for el in bloco_elems:
                    dwg.edit.Move(el["addr"], dx_c, dy_c)
                ajustes += 1

    return ajustes

