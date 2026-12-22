# -*- coding: utf-8 -*-
"""
Extracao da geometria estrutural da planta de formas (pilares N4, vigas/bordas 1/2/201,
lajes) e escolha de corredores livres para cotas verticais internas.
"""
import math

try:
    from TQS import TQSDwg
except Exception:
    TQSDwg = None

from .tqs_dim import (
    _bbox_texto,
    _boxes_colidem,
    filtrar_e_ordenar_pontos,
)


def extrair_geometria_forma(dwg):
    """
    Extrai automaticamente a geometria estrutural da planta de formas:
      - bbox_estrutura: (x_min, y_min, x_max, y_max) das faces de concreto (Niveis 1, 2, 4, 201)
      - pontos_x_todos: todas as faces verticais de vigas (comprimento >= 40cm)
      - pontos_y_todos: todas as faces horizontais de vigas (comprimento >= 40cm)
      - pontos_x_pilares: faces externas + faces de pilares para a Camada 2 horizontal
      - pontos_y_pilares: faces externas + faces de pilares para a Camada 2 vertical
      - pontos_y_bordas: [y_min, y_face_int_inf, y_face_int_sup, y_max]
      - pilares_bboxes: lista de bounding boxes (xmin, ymin, xmax, ymax) de cada pilar (Nivel 4)
    """
    xs_concreto = []
    ys_concreto = []
    xs_pilares = []
    ys_pilares = []
    pilares_bboxes = []
    seg_vert = []
    seg_horiz = []

    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if dwg.iterator.inBlock != 0:
            continue

        nivel = dwg.iterator.level
        if tipo == TQSDwg.DWGTYPE_POLYLINE and nivel in (1, 2, 4, 201):
            pts = [dwg.iterator.GetPolylinePt(i) for i in range(dwg.iterator.xySize)]
            if not pts:
                continue

            if nivel == 4:
                pxs = [p[0] for p in pts]
                pys = [p[1] for p in pts]
                pilares_bboxes.append((min(pxs), min(pys), max(pxs), max(pys)))
                for px, py in pts:
                    xs_pilares.append(px)
                    ys_pilares.append(py)
                    xs_concreto.append(px)
                    ys_concreto.append(py)
            else:
                for k in range(len(pts) - 1):
                    x1, y1 = pts[k]
                    x2, y2 = pts[k + 1]
                    comp = math.hypot(x2 - x1, y2 - y1)
                    if comp < 5.0:
                        continue
                    xs_concreto.extend([x1, x2])
                    ys_concreto.extend([y1, y2])
                    if abs(x1 - x2) < 0.5 and abs(y2 - y1) >= 20.0:
                        seg_vert.append((0.5 * (x1 + x2), min(y1, y2), max(y1, y2)))
                    elif abs(y1 - y2) < 0.5 and abs(x2 - x1) >= 20.0:
                        seg_horiz.append((0.5 * (y1 + y2), min(x1, x2), max(x1, x2)))

    if not xs_concreto or not ys_concreto:
        return None

    x_min = min(xs_concreto)
    x_max = max(xs_concreto)
    y_min = min(ys_concreto)
    y_max = max(ys_concreto)
    bbox = (x_min, y_min, x_max, y_max)

    xs_vigas = [s[0] for s in seg_vert if (s[2] - s[1]) >= 40.0]
    ys_vigas = [s[0] for s in seg_horiz if (s[2] - s[1]) >= 40.0]

    pontos_x_todos = filtrar_e_ordenar_pontos([x_min, x_max] + xs_vigas, tolerancia=1.0)
    pontos_y_todos = filtrar_e_ordenar_pontos([y_min, y_max] + ys_vigas, tolerancia=1.0)

    pontos_x_pilares = filtrar_e_ordenar_pontos([x_min, x_max] + xs_pilares, tolerancia=1.0)
    pontos_y_pilares = filtrar_e_ordenar_pontos([y_min, y_max] + ys_pilares, tolerancia=1.0)

    x_int_esq = None
    for x in pontos_x_todos:
        if 8.0 <= (x - x_min) <= 35.0:
            x_int_esq = x
            break

    x_int_dir = None
    for x in reversed(pontos_x_todos):
        if 8.0 <= (x_max - x) <= 35.0:
            x_int_dir = x
            break

    y_int_inf = None
    for y in pontos_y_todos:
        if 8.0 <= (y - y_min) <= 35.0:
            y_int_inf = y
            break

    y_int_sup = None
    for y in reversed(pontos_y_todos):
        if 8.0 <= (y_max - y) <= 35.0:
            y_int_sup = y
            break

    pts_y_bordas = [y_min]
    if y_int_inf is not None:
        pts_y_bordas.append(y_int_inf)
    if y_int_sup is not None:
        pts_y_bordas.append(y_int_sup)
    pts_y_bordas.append(y_max)
    pts_y_bordas = filtrar_e_ordenar_pontos(pts_y_bordas, tolerancia=1.0)

    return {
        "bbox": bbox,
        "pontos_x_todos": pontos_x_todos,
        "pontos_y_todos": pontos_y_todos,
        "pontos_x_pilares": pontos_x_pilares,
        "pontos_y_pilares": pontos_y_pilares,
        "pontos_y_bordas": pts_y_bordas,
        "pilares_bboxes": pilares_bboxes,
        "seg_vert": seg_vert,
        "seg_horiz": seg_horiz,
        "x_int_esq": x_int_esq,
        "x_int_dir": x_int_dir,
        "y_int_inf": y_int_inf,
        "y_int_sup": y_int_sup,
    }


def _escolher_x_livre_para_cota_vertical(dwg, x_pref, x_min_faixa, x_max_faixa, y_ini, y_fim):
    """
    Escolhe uma coordenada X dentro de [x_min_faixa, x_max_faixa] para uma linha de cota
    vertical que minimize colisoes com textos de laje (L..., h=..., LAJE REBAIXADA).
    """
    textos_laje = []
    dwg.iterator.Begin()
    while True:
        it = dwg.iterator.Next()
        if it == TQSDwg.DWGTYPE_EOF:
            break
        if it == TQSDwg.DWGTYPE_TEXT and dwg.iterator.level in (10, 13):
            txt = dwg.iterator.text.strip()
            x1, y1 = dwg.iterator.x1, dwg.iterator.y1
            h = dwg.iterator.textHeight
            ang = dwg.iterator.textAngle
            textos_laje.append(_bbox_texto(x1, y1, h, ang, txt))

    def _colide_com_laje(x_cand):
        # Faixa ocupada pela linha de cota vertical e seu texto (x_cand - 14 a x_cand + 6)
        b_cota = (x_cand - 14.0, y_ini, x_cand + 6.0, y_fim)
        for bl in textos_laje:
            if _boxes_colidem(b_cota, bl, margem=3.0):
                return True
        return False

    if not _colide_com_laje(x_pref):
        return x_pref

    # Testa candidatos dentro da faixa do balanco
    for delta in (70.0, 60.0, 50.0, 75.0, -10.0, 40.0):
        cand = x_pref + delta
        if x_min_faixa <= cand <= x_max_faixa and not _colide_com_laje(cand):
            return cand

    return x_pref

