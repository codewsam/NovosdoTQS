# -*- coding: utf-8 -*-
"""
Modo de cotagem de pequenos detalhes geometricos da forma (ressaltos/degraus
entre pilares proximos e contornos auxiliares).
"""
import math

try:
    from TQS import TQSDwg
except Exception:
    TQSDwg = None

from .arredondar import aplicar_arredondamento_cotas
from .tqs_dim import (
    _bbox_texto,
    _boxes_colidem,
    _normalizar_angulo,
    _registrar_cota_em_memoria,
    coletar_cotas_existentes,
    configurar_estilo_cotas,
    cota_ja_existe,
    criar_dim_horizontal,
    criar_dim_vertical,
)


def cotar_detalhes(self, arredondar_valores=True):
    """
    Cota pequenos detalhes geometricos da forma (ressaltos/degraus entre pilares proximos
    e quanto um pilar passa de uma viga), usando fonte reduzida e posicionando
    as cotas SEMPRE fora dos poligonos dos pilares e sem sobrepor textos.
    """
    h_det = 6.0
    configurar_estilo_cotas(
        self.dwg,
        altura_texto=0.12,
        extensao_linha=0.12,
        extensao_chamada=0.12,
        folga_chamada=0.06,
        tamanho_tick=0.12,
    )

    pilares_poly = []
    vigas_vert = []
    vigas_horiz = []
    lajes_237_seg = []
    textos_obst = []

    try:
        self.dwg.iterator.Begin()
        while True:
            tipo = self.dwg.iterator.Next()
            if tipo == TQSDwg.DWGTYPE_EOF:
                break
            if self.dwg.iterator.inBlock != 0:
                continue
            nivel = self.dwg.iterator.level

            if tipo == TQSDwg.DWGTYPE_POLYLINE:
                pts = [self.dwg.iterator.GetPolylinePt(i) for i in range(self.dwg.iterator.xySize)]
                if not pts:
                    continue
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                bx = (min(xs), min(ys), max(xs), max(ys))
                dx_b = bx[2] - bx[0]
                dy_b = bx[3] - bx[1]
                if nivel in (2, 3, 4, 5) and len(pts) >= 4 and 5.0 <= dx_b <= 450.0 and 5.0 <= dy_b <= 450.0:
                    pilares_poly.append((bx, self._faces_exatas_pilar(pts)))
                elif nivel in (1, 2, 201, 237):
                    for k in range(len(pts) - 1):
                        x1, y1 = pts[k]
                        x2, y2 = pts[k + 1]
                        dy = abs(y2 - y1)
                        dx = abs(x2 - x1)
                        if nivel == 237:
                            if (dy >= 10.0 and dx <= 0.15 * dy) or (dx >= 10.0 and dy <= 0.15 * dx):
                                lajes_237_seg.append((x1, y1, x2, y2))
                        else:
                            if dy >= 10.0 and dx <= 0.15 * dy:
                                vigas_vert.append((x1, y1, x2, y2))
                            elif dx >= 10.0 and dy <= 0.15 * dx:
                                vigas_horiz.append((x1, y1, x2, y2))
            elif tipo == TQSDwg.DWGTYPE_LINE and nivel in (1, 2, 201, 237):
                x1, y1 = self.dwg.iterator.x1, self.dwg.iterator.y1
                x2, y2 = self.dwg.iterator.x2, self.dwg.iterator.y2
                dy = abs(y2 - y1)
                dx = abs(x2 - x1)
                if nivel == 237:
                    if (dy >= 10.0 and dx <= 0.15 * dy) or (dx >= 10.0 and dy <= 0.15 * dx):
                        lajes_237_seg.append((x1, y1, x2, y2))
                else:
                    if dy >= 10.0 and dx <= 0.15 * dy:
                        vigas_vert.append((x1, y1, x2, y2))
                    elif dx >= 10.0 and dy <= 0.15 * dx:
                        vigas_horiz.append((x1, y1, x2, y2))
            elif tipo == TQSDwg.DWGTYPE_TEXT and nivel not in (28, 29, 122, 216):
                textos_obst.append(_bbox_texto(
                    self.dwg.iterator.x1,
                    self.dwg.iterator.y1,
                    self.dwg.iterator.textHeight,
                    _normalizar_angulo(self.dwg.iterator.textAngle),
                    self.dwg.iterator.text.strip(),
                ))

        if not pilares_poly:
            return 0

        boxes_pilares = [pbx for pbx, _ in pilares_poly]
        vigas_todas = vigas_vert + vigas_horiz
        cotas_det_boxes = []
        total_criadas = 0

        def _chamada_corta_texto_h(x_c, y_a, y_b):
            y_lo, y_hi = min(y_a, y_b) + 1.0, max(y_a, y_b) - 1.0
            if y_hi <= y_lo:
                return False
            bx_ch = (x_c - 0.5, y_lo, x_c + 0.5, y_hi)
            return any(_boxes_colidem(bx_ch, tb, margem=0.2) for tb in textos_obst)

        def _chamada_corta_texto_v(y_c, x_a, x_b):
            x_lo, x_hi = min(x_a, x_b) + 1.0, max(x_a, x_b) - 1.0
            if x_hi <= x_lo:
                return False
            bx_ch = (x_lo, y_c - 0.5, x_hi, y_c + 0.5)
            return any(_boxes_colidem(bx_ch, tb, margem=0.2) for tb in textos_obst)

        def _pos_livre_h(x1, x2, y_pref, direcao, y_alt=None):
            """Escolhe Y fora de todos os pilares; evita textos se possivel, mas nunca pula o detalhe."""
            xmin, xmax = min(x1, x2), max(x1, x2)
            xc_m = 0.5 * (xmin + xmax)
            if (xmax - xmin) < 20.0:
                tx_x1 = xmin - 24.0
                tx_x2 = xmax
            else:
                larg_t = max(8.0, min(xmax - xmin - 1.6, 15.0))
                tx_x1 = xc_m - 0.5 * larg_t
                tx_x2 = xc_m + 0.5 * larg_t

            offs_up = [6.5, 10.5, 15.0, 20.0]
            offs_dn = [11.0, 15.0, 19.5, 24.0]
            pares = []
            if direcao > 0:
                pares.extend((y_pref, y_pref + d) for d in offs_up)
                yr2 = y_alt if y_alt is not None else y_pref
                pares.extend((yr2, yr2 - d) for d in offs_dn)
            else:
                pares.extend((y_pref, y_pref - d) for d in offs_dn)
                yr2 = y_alt if y_alt is not None else y_pref
                pares.extend((yr2, yr2 + d) for d in offs_up)

            # Passada 1: fora de pilares, fora de textos, fora de outras cotas de detalhe e sem chamada cortando texto
            for y_ref_c, yc in pares:
                bx_linha = (xmin, yc - 1.0, xmax, yc + h_det + 2.5)
                bx_texto = (tx_x1, yc + 1.0, tx_x2, yc + h_det + 2.5)
                if any(_boxes_colidem(bx_linha, pb, margem=0.5) for pb in boxes_pilares):
                    continue
                if any(_boxes_colidem(bx_texto, pb, margem=0.5) for pb in boxes_pilares):
                    continue
                if any(_boxes_colidem(bx_texto, cb, margem=0.3) for cb in cotas_det_boxes):
                    continue
                if any(_boxes_colidem(bx_texto, tb, margem=0.3) for tb in textos_obst):
                    continue
                if _chamada_corta_texto_h(xmin, y_ref_c, yc) or _chamada_corta_texto_h(xmax, y_ref_c, yc):
                    continue
                sgn_c = 1.0 if yc >= y_ref_c else -1.0
                if cota_ja_existe(xmin, xmax, self.cotas_existentes, orient="H", pos_linha=y_ref_c + sgn_c * 15.0, tol_linha=16.0):
                    continue
                return (y_ref_c, yc)

            # Passada 2 (fallback): garante que o detalhe SEMPRE seja cotado fora dos pilares e sem encavalar outra cota
            for y_ref_c, yc in pares:
                bx_linha = (xmin, yc - 1.0, xmax, yc + h_det + 2.5)
                bx_texto = (tx_x1, yc + 1.0, tx_x2, yc + h_det + 2.5)
                if any(_boxes_colidem(bx_linha, pb, margem=0.5) for pb in boxes_pilares):
                    continue
                if any(_boxes_colidem(bx_texto, pb, margem=0.5) for pb in boxes_pilares):
                    continue
                if any(_boxes_colidem(bx_texto, cb, margem=0.3) for cb in cotas_det_boxes):
                    continue
                sgn_c = 1.0 if yc >= y_ref_c else -1.0
                if cota_ja_existe(xmin, xmax, self.cotas_existentes, orient="H", pos_linha=y_ref_c + sgn_c * 15.0, tol_linha=16.0):
                    continue
                return (y_ref_c, yc)
            return None

        def _pos_livre_v(y1, y2, x_pref, direcao, x_alt=None):
            """Escolhe X fora de todos os pilares; evita textos se possivel, mas nunca pula o detalhe."""
            ymin, ymax = min(y1, y2), max(y1, y2)
            yc_m = 0.5 * (ymin + ymax)
            if (ymax - ymin) < 20.0:
                ty_y1 = ymin - 24.0
                ty_y2 = ymax
            else:
                larg_t = max(8.0, min(ymax - ymin - 1.6, 15.0))
                ty_y1 = yc_m - 0.5 * larg_t
                ty_y2 = yc_m + 0.5 * larg_t

            offs_esq = [6.5, 10.5, 15.0, 20.0]
            offs_dir = [11.0, 15.0, 19.5, 24.0]
            pares = []
            if direcao < 0:
                pares.extend((x_pref, x_pref - d) for d in offs_esq)
                xr2 = x_alt if x_alt is not None else x_pref
                pares.extend((xr2, xr2 + d) for d in offs_dir)
            else:
                pares.extend((x_pref, x_pref + d) for d in offs_dir)
                xr2 = x_alt if x_alt is not None else x_pref
                pares.extend((xr2, xr2 - d) for d in offs_esq)

            for x_ref_c, xc in pares:
                bx_linha = (xc - h_det - 2.5, ymin, xc + 1.0, ymax)
                bx_texto = (xc - h_det - 2.5, ty_y1, xc - 1.0, ty_y2)
                if any(_boxes_colidem(bx_linha, pb, margem=0.5) for pb in boxes_pilares):
                    continue
                if any(_boxes_colidem(bx_texto, pb, margem=0.5) for pb in boxes_pilares):
                    continue
                if any(_boxes_colidem(bx_texto, cb, margem=0.3) for cb in cotas_det_boxes):
                    continue
                if any(_boxes_colidem(bx_texto, tb, margem=0.3) for tb in textos_obst):
                    continue
                if _chamada_corta_texto_v(ymin, x_ref_c, xc) or _chamada_corta_texto_v(ymax, x_ref_c, xc):
                    continue
                sgn_c = 1.0 if xc >= x_ref_c else -1.0
                if cota_ja_existe(ymin, ymax, self.cotas_existentes, orient="V", pos_linha=x_ref_c + sgn_c * 15.0, tol_linha=16.0):
                    continue
                return (x_ref_c, xc)

            for x_ref_c, xc in pares:
                bx_linha = (xc - h_det - 2.5, ymin, xc + 1.0, ymax)
                bx_texto = (xc - h_det - 2.5, ty_y1, xc - 1.0, ty_y2)
                if any(_boxes_colidem(bx_linha, pb, margem=0.5) for pb in boxes_pilares):
                    continue
                if any(_boxes_colidem(bx_texto, pb, margem=0.5) for pb in boxes_pilares):
                    continue
                if any(_boxes_colidem(bx_texto, cb, margem=0.3) for cb in cotas_det_boxes):
                    continue
                sgn_c = 1.0 if xc >= x_ref_c else -1.0
                if cota_ja_existe(ymin, ymax, self.cotas_existentes, orient="V", pos_linha=x_ref_c + sgn_c * 15.0, tol_linha=16.0):
                    continue
                return (x_ref_c, xc)
            return None

        def _add_h(x1, x2, y_ref, direcao, y_alt=None):
            nonlocal total_criadas
            xa, xb = min(x1, x2), max(x1, x2)
            if not (2.0 <= (xb - xa) <= 80.0):
                return
            # Evita duplicar qualquer cota ja existente naquela mesma face/lado (sem bloquear a face oposta em pilares estreitos)
            if cota_ja_existe(xa, xb, self.cotas_existentes, orient="H", pos_linha=y_ref + direcao * 15.0, tol_linha=16.0):
                return
            if y_alt is not None and cota_ja_existe(xa, xb, self.cotas_existentes, orient="H", pos_linha=y_alt - direcao * 15.0, tol_linha=16.0):
                return
            res = _pos_livre_h(xa, xb, y_ref, direcao, y_alt=y_alt)
            if res is None:
                return
            y_ref_ok, yc = res
            criar_dim_horizontal(self.dwg, xa, y_ref_ok, xb, y_ref_ok, 0.5 * (xa + xb), yc, arredondar=arredondar_valores)
            _registrar_cota_em_memoria(self.cotas_existentes, "H", xa, xb, yc)
            if (xb - xa) < 20.0:
                cotas_det_boxes.append((xa - 24.0, yc + 1.0, xb - 0.8, yc + h_det + 2.5))
            else:
                cotas_det_boxes.append((xa + 0.8, yc + 1.0, xb - 0.8, yc + h_det + 2.5))
            total_criadas += 1

        def _add_v(y1, y2, x_ref, direcao, x_alt=None):
            nonlocal total_criadas
            ya, yb = min(y1, y2), max(y1, y2)
            if not (2.0 <= (yb - ya) <= 80.0):
                return
            # Evita duplicar qualquer cota ja existente naquela mesma face/lado (sem bloquear a face oposta em pilares estreitos)
            if cota_ja_existe(ya, yb, self.cotas_existentes, orient="V", pos_linha=x_ref + direcao * 15.0, tol_linha=16.0):
                return
            if x_alt is not None and cota_ja_existe(ya, yb, self.cotas_existentes, orient="V", pos_linha=x_alt - direcao * 15.0, tol_linha=16.0):
                return
            res = _pos_livre_v(ya, yb, x_ref, direcao, x_alt=x_alt)
            if res is None:
                return
            x_ref_ok, xc = res
            criar_dim_vertical(self.dwg, x_ref_ok, ya, x_ref_ok, yb, xc, 0.5 * (ya + yb), arredondar=arredondar_valores)
            _registrar_cota_em_memoria(self.cotas_existentes, "V", ya, yb, xc)
            if (yb - ya) < 20.0:
                cotas_det_boxes.append((xc - h_det - 2.5, ya - 24.0, xc - 1.0, yb - 0.8))
            else:
                cotas_det_boxes.append((xc - h_det - 2.5, ya + 0.8, xc - 1.0, yb - 0.8))
            total_criadas += 1

        # 1. Sobressaimentos de pilares em relacao as vigas (niveis 1/2/201) e linhas de fechamento de laje (nivel 237)
        for _, (px1, py1, px2, py2) in pilares_poly:
            for y_face, dir_y in ((py2, 1.0), (py1, -1.0)):
                xs_v = []
                for x1, y1, x2, y2 in vigas_todas:
                    if abs(x2 - x1) <= 0.25 * abs(y2 - y1) or abs(x2 - x1) < 4.0:
                        ymin_s, ymax_s = min(y1, y2), max(y1, y2)
                        sai_para_lado = (ymax_s > py2 + 5.0) if dir_y > 0 else (ymin_s < py1 - 5.0)
                        entra_no_pilar = (ymin_s <= py2 + 4.0) and (ymax_s >= py1 - 4.0)
                        if sai_para_lado and entra_no_pilar:
                            if abs(y2 - y1) > 0.1:
                                xp = x1 + (y_face - y1) / (y2 - y1) * (x2 - x1)
                            else:
                                xp = 0.5 * (x1 + x2)
                            if (px1 - 4.0) <= xp <= (px2 + 4.0):
                                xs_v.append(xp)
                xs_u = sorted(list(set(round(x, 1) for x in xs_v)))
                tem_viga_face = False
                if len(xs_u) >= 2:
                    v_esq, v_dir = xs_u[0], xs_u[-1]
                    if 10.0 <= (v_dir - v_esq) <= 45.0:
                        tem_viga_face = True
                        if (v_esq - px1) >= 3.0:
                            _add_h(px1, v_esq, y_face, dir_y)
                        if (px2 - v_dir) >= 3.0:
                            _add_h(v_dir, px2, y_face, dir_y)

                if not tem_viga_face and lajes_237_seg:
                    xs_l = []
                    for x1, y1, x2, y2 in lajes_237_seg:
                        if abs(x2 - x1) <= 0.25 * abs(y2 - y1) or abs(x2 - x1) < 4.0:
                            ymin_s, ymax_s = min(y1, y2), max(y1, y2)
                            sai_para_lado = (ymax_s > py2 + 5.0) if dir_y > 0 else (ymin_s < py1 - 5.0)
                            entra_no_pilar = (ymin_s <= py2 + 4.0) and (ymax_s >= py1 - 4.0)
                            if sai_para_lado and entra_no_pilar:
                                xp = (x1 + (y_face - y1) / (y2 - y1) * (x2 - x1)) if abs(y2 - y1) > 0.1 else 0.5 * (x1 + x2)
                                if (px1 - 4.0) <= xp <= (px2 + 4.0):
                                    xs_l.append(round(xp, 1))
                    for x_l in sorted(set(xs_l)):
                        if (x_l - px1) >= 3.0:
                            _add_h(px1, x_l, y_face, dir_y)
                        if (px2 - x_l) >= 3.0:
                            _add_h(x_l, px2, y_face, dir_y)

            for x_face, dir_x in ((px1, -1.0), (px2, 1.0)):
                ys_v = []
                for x1, y1, x2, y2 in vigas_todas:
                    if abs(y2 - y1) <= 0.25 * abs(x2 - x1) or abs(y2 - y1) < 4.0:
                        xmin_s, xmax_s = min(x1, x2), max(x1, x2)
                        sai_para_lado = (xmax_s > px2 + 5.0) if dir_x > 0 else (xmin_s < px1 - 5.0)
                        entra_no_pilar = (xmin_s <= px2 + 4.0) and (xmax_s >= px1 - 4.0)
                        if sai_para_lado and entra_no_pilar:
                            if abs(x2 - x1) > 0.1:
                                yp = y1 + (x_face - x1) / (x2 - x1) * (y2 - y1)
                            else:
                                yp = 0.5 * (y1 + y2)
                            if (py1 - 4.0) <= yp <= (py2 + 4.0):
                                ys_v.append(yp)
                ys_u = sorted(list(set(round(y, 1) for y in ys_v)))
                tem_viga_face = False
                if len(ys_u) >= 2:
                    v_inf, v_sup = ys_u[0], ys_u[-1]
                    if 10.0 <= (v_sup - v_inf) <= 45.0:
                        tem_viga_face = True
                        if (v_inf - py1) >= 3.0:
                            _add_v(py1, v_inf, x_face, dir_x)
                        if (py2 - v_sup) >= 3.0:
                            _add_v(v_sup, py2, x_face, dir_x)

                if not tem_viga_face and lajes_237_seg:
                    ys_l = []
                    for x1, y1, x2, y2 in lajes_237_seg:
                        if abs(y2 - y1) <= 0.25 * abs(x2 - x1) or abs(y2 - y1) < 4.0:
                            xmin_s, xmax_s = min(x1, x2), max(x1, x2)
                            sai_para_lado = (xmax_s > px2 + 5.0) if dir_x > 0 else (xmin_s < px1 - 5.0)
                            entra_no_pilar = (xmin_s <= px2 + 4.0) and (xmax_s >= px1 - 4.0)
                            if sai_para_lado and entra_no_pilar:
                                yp = (y1 + (x_face - x1) / (x2 - x1) * (y2 - y1)) if abs(x2 - x1) > 0.1 else 0.5 * (y1 + y2)
                                if (py1 - 4.0) <= yp <= (py2 + 4.0):
                                    ys_l.append(round(yp, 1))
                    for y_l in sorted(set(ys_l)):
                        if (y_l - py1) >= 3.0:
                            _add_v(py1, y_l, x_face, dir_x)
                        if (py2 - y_l) >= 3.0:
                            _add_v(y_l, py2, x_face, dir_x)

        # 2. Degraus / ressaltos entre pares de pilares proximos (junta de dilatacao)
        # Posiciona no lado do pilar recuado (menor), alinhando em cadeia com o sobressaimento dele
        for i in range(len(pilares_poly)):
            _, (ax1, ay1, ax2, ay2) = pilares_poly[i]
            for j in range(i + 1, len(pilares_poly)):
                _, (bx1, by1, bx2, by2) = pilares_poly[j]
                gx = max(0.0, max(ax1, bx1) - min(ax2, bx2))
                gy = max(0.0, max(ay1, by1) - min(ay2, by2))
                if gx > 15.0 or gy > 15.0:
                    continue

                if gy <= 15.0 and min(ax2, bx2) > max(ax1, bx1):
                    if ay2 >= by2:
                        sup, inf = (ax1, ay1, ax2, ay2), (bx1, by1, bx2, by2)
                    else:
                        sup, inf = (bx1, by1, bx2, by2), (ax1, ay1, ax2, ay2)

                    if 3.0 <= abs(sup[0] - inf[0]) <= 80.0:
                        if sup[0] > inf[0]:
                            _add_h(sup[0], inf[0], sup[3], 1.0, y_alt=inf[1])
                        else:
                            _add_h(sup[0], inf[0], inf[1], -1.0, y_alt=sup[3])
                    if 3.0 <= abs(sup[2] - inf[2]) <= 80.0:
                        if sup[2] < inf[2]:
                            _add_h(sup[2], inf[2], sup[3], 1.0, y_alt=inf[1])
                        else:
                            _add_h(sup[2], inf[2], inf[1], -1.0, y_alt=sup[3])
                elif gx <= 15.0 and min(ay2, by2) > max(ay1, by1):
                    if ax2 >= bx2:
                        dir_p, esq_p = (ax1, ay1, ax2, ay2), (bx1, by1, bx2, by2)
                    else:
                        dir_p, esq_p = (bx1, by1, bx2, by2), (ax1, ay1, ax2, ay2)

                    if 3.0 <= abs(dir_p[1] - esq_p[1]) <= 80.0:
                        if dir_p[1] > esq_p[1]:
                            _add_v(dir_p[1], esq_p[1], dir_p[2], 1.0, x_alt=esq_p[0])
                        else:
                            _add_v(dir_p[1], esq_p[1], esq_p[0], -1.0, x_alt=dir_p[2])
                    if 3.0 <= abs(dir_p[3] - esq_p[3]) <= 80.0:
                        if dir_p[3] < esq_p[3]:
                            _add_v(dir_p[3], esq_p[3], dir_p[2], 1.0, x_alt=esq_p[0])
                        else:
                            _add_v(dir_p[3], esq_p[3], esq_p[0], -1.0, x_alt=dir_p[2])

        if arredondar_valores:
            aplicar_arredondamento_cotas(self.dwg)
        self.cotas_existentes = coletar_cotas_existentes(self.dwg)

        return total_criadas
    finally:
        self.configurar_estilo()

