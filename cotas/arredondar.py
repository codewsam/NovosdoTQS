# -*- coding: utf-8 -*-
"""
Regras G3 de arredondamento de cotas (0..2 -> .0, 3..7 -> .5, 8..9 -> +1.0)
e recriacao fiel de objetos IPOCOT (preservando cotas inclinadas).
"""
import math


def arredondar_valor_cota(valor):
    """
    Regra de arredondamento personalizada:
      - Termina em 0.1 ate 0.2 -> arredonda para .0
      - Termina em 0.3 ate 0.7 -> arredonda para .5
      - Termina em 0.8 ate 0.9 -> arredonda para 1.0 (inteiro seguinte)
    """
    v = round(float(valor), 2)
    sinal = -1.0 if v < 0 else 1.0
    v = abs(v)
    inteiro = int(math.floor(v + 1e-7))
    dec = round(v - inteiro, 2)

    if dec <= 0.25:
        res = float(inteiro)
    elif dec <= 0.75:
        res = float(inteiro) + 0.5
    else:
        res = float(inteiro + 1)

    return sinal * res


def formatar_valor_cota(valor_arr):
    """
    Formata o valor arredondado:
      - Se inteiro (ex: 80.0): '80'
      - Se meio (ex: 7.5): '7.5'
    """
    if abs(valor_arr - round(valor_arr)) < 1e-5:
        return str(int(round(valor_arr)))
    else:
        return "%.1f" % valor_arr


def re_criar_cota_ipocot(dwg, cota_dict, novo_texto):
    """
    Recria uma cota existente como um objeto IPOCOT REAL com o novo texto (arredondado),
    mantendo os pontos originais de definicao e a linha de cota.
    Garante que a cota continue sendo uma COTA REAL do TQS, permitindo mover/esticar normalmente.
    """
    from .tqs_dim import _desativar_texto_manual_cota
    if cota_dict.get("tipo") != "IPOCOT" or not cota_dict.get("addr"):
        return False

    orient = cota_dict.get("orient", "H")
    pos_linha = float(cota_dict.get("pos_linha", 0.0))

    pts_orig = [
        ln for ln in cota_dict.get("lines", [])
        if abs(ln[1] - ln[3]) < 0.05 and abs(ln[2] - ln[4]) < 0.05
    ]

    if len(pts_orig) >= 2:
        pt1 = (float(pts_orig[0][1]), float(pts_orig[0][2]))
        pt2 = (float(pts_orig[1][1]), float(pts_orig[1][2]))
    elif cota_dict.get("p1") is not None and cota_dict.get("p2") is not None:
        p1 = float(cota_dict["p1"])
        p2 = float(cota_dict["p2"])
        if orient == "H":
            pt1 = (p1, pos_linha)
            pt2 = (p2, pos_linha)
        else:
            pt1 = (pos_linha, p1)
            pt2 = (pos_linha, p2)
    else:
        return False

    try:
        dwg.edit.Erase(cota_dict["addr"])
    except Exception:
        return False

    # Detecta se a cota original e inclinada/alinhada (angulo fora de 0/90/180 graus)
    ang_txt_mod = float(cota_dict.get("ang", 0.0)) % 180.0
    eh_inclinada = (min(ang_txt_mod, 180.0 - ang_txt_mod) > 2.0) and (abs(ang_txt_mod - 90.0) > 2.0)

    try:
        dwg.dim.dimtxu = str(novo_texto)
        if eh_inclinada:
            # Encontra o ponto medio da linha de cota original (paralela ao texto) para manter posicao exata
            x3 = float(cota_dict.get("x", 0.5 * (pt1[0] + pt2[0])))
            y3 = float(cota_dict.get("y", 0.5 * (pt1[1] + pt2[1])))
            melhor_comp = -1.0
            for ln in cota_dict.get("lines", []):
                lx1, ly1, lx2, ly2 = float(ln[1]), float(ln[2]), float(ln[3]), float(ln[4])
                comp = math.hypot(lx2 - lx1, ly2 - ly1)
                if comp < 2.0:
                    continue
                ang_ln = math.degrees(math.atan2(ly2 - ly1, lx2 - lx1)) % 180.0
                diff_ang = min(abs(ang_ln - ang_txt_mod), 180.0 - abs(ang_ln - ang_txt_mod))
                if diff_ang <= 3.0 and comp > melhor_comp:
                    melhor_comp = comp
                    x3 = 0.5 * (lx1 + lx2)
                    y3 = 0.5 * (ly1 + ly2)

            ang_pts = math.degrees(math.atan2(pt2[1] - pt1[1], pt2[0] - pt1[0])) % 180.0
            diff_pts = min(abs(ang_pts - ang_txt_mod), 180.0 - abs(ang_pts - ang_txt_mod))
            if diff_pts <= 2.5:
                dwg.dim.DimAligned(pt1[0], pt1[1], pt2[0], pt2[1], x3, y3)
            else:
                dwg.dim.DimInclined(pt1[0], pt1[1], pt2[0], pt2[1], x3, y3, ang_txt_mod)
        elif orient == "H":
            dwg.dim.DimHorizontal(pt1[0], pt1[1], pt2[0], pt2[1], 0.5 * (pt1[0] + pt2[0]), pos_linha)
        else:
            dwg.dim.DimVertical(pt1[0], pt1[1], pt2[0], pt2[1], pos_linha, 0.5 * (pt1[1] + pt2[1]))
    finally:
        _desativar_texto_manual_cota(dwg)

    cota_dict["texto"] = str(novo_texto)
    return True

def aplicar_arredondamento_cotas(dwg, cotas_alvo=None):
    from .tqs_dim import coletar_cotas_existentes
    """
    Aplica o arredondamento (0.1..0.2 -> 0, 0.3..0.7 -> 0.5, 0.8..0.9 -> 1.0)
    nas cotas mantendo-as 100% como objetos IPOCOT REAIS do TQS.
    """
    cotas = coletar_cotas_existentes(dwg, nivel_cota=216) if cotas_alvo is None else cotas_alvo
    if not cotas:
        return 0

    total_arredondadas = 0
    for c in cotas:
        txt_orig = c.get("texto", "").strip()
        try:
            val = float(txt_orig.replace(",", "."))
        except (ValueError, TypeError):
            continue

        val_arr = arredondar_valor_cota(val)
        txt_novo = formatar_valor_cota(val_arr)

        if txt_novo == txt_orig:
            continue

        if c.get("tipo") == "IPOCOT" and c.get("addr"):
            if re_criar_cota_ipocot(dwg, c, txt_novo):
                total_arredondadas += 1
        elif c.get("tipo") == "TEXT" and c.get("addr"):
            old_lvl = dwg.draw.level
            old_col = dwg.draw.color
            try:
                dwg.edit.Erase(c["addr"])
                dwg.draw.level = 216
                dwg.draw.color = 3
                dwg.draw.Text(float(c["x"]), float(c["y"]), float(c.get("h", 10.0)), float(c.get("ang", 0.0)), txt_novo)
                total_arredondadas += 1
            finally:
                dwg.draw.level = old_lvl
                dwg.draw.color = old_col

    return total_arredondadas
