# -*- coding: utf-8 -*-
"""
Modo de cotagem de pilares em capiteis / quadrados amarelos (Nivel 207).
"""
import math

try:
    from TQS import TQSDwg
except Exception:
    TQSDwg = None

from .arredondar import aplicar_arredondamento_cotas
from .tqs_dim import (
    _organizar_cotas_apertadas,
    _registrar_cota_em_memoria,
    coletar_cotas_existentes,
    cota_ja_existe,
    criar_dim_horizontal,
    criar_dim_vertical,
)


def _faces_exatas_pilar(pts):
    u_pts = (
        pts[:-1]
        if len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 0.1 and abs(pts[0][1] - pts[-1][1]) < 0.1
        else pts
    )
    if len(u_pts) == 4:
        sx = sorted(u_pts, key=lambda p: p[0])
        sy = sorted(u_pts, key=lambda p: p[1])
        x_esq = 0.5 * (sx[0][0] + sx[1][0])
        x_dir = 0.5 * (sx[2][0] + sx[3][0])
        y_inf = 0.5 * (sy[0][1] + sy[1][1])
        y_sup = 0.5 * (sy[2][1] + sy[3][1])
        return (x_esq, y_inf, x_dir, y_sup)
    xs = [p[0] for p in u_pts]
    ys = [p[1] for p in u_pts]
    return (min(xs), min(ys), max(xs), max(ys))


def cotar_pilares_quadrados(
    self,
    incluir_cadeia_horizontal=True,
    incluir_cotas_capitel=True,
    incluir_pilares_laterais=True,
    arredondar_valores=True
):
    """
    Identifica automaticamente os pilares que estao dentro dos quadrados amarelos
    (capiteis/macicos no Nivel 207, ignorando pilares soltos nas bordas) e gera:
      1. Cadeia horizontal continua comecando la do inicio horizontal (vigas de borda/apoio)
         e passando pelas faces dos pilares dos quadrados ao longo de cada alinhamento.
      2. Cotas locais de cada quadrado/capitel (distancias do pilar ate as faces do
         quadrado, folga ate as cubetas e abertura total entre cubetas na horizontal e vertical).
      3. Cotas dos pilares laterais de borda: o quanto ele se sobressai da viga e a
         distancia entre eles ao longo da viga (com cota da face de contato do pilar).
    """
    self.configurar_estilo()

    quadrados_207 = []
    pilares_poly = []
    vigas_vert = []
    vigas_horiz = []
    cubetas = []
    textos_pilar = []

    self.dwg.iterator.Begin()
    while True:
        tipo = self.dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break

        nivel = self.dwg.iterator.level
        if self.dwg.iterator.inBlock != 0:
            if tipo == TQSDwg.DWGTYPE_POLYLINE and nivel == 208:
                pts = [self.dwg.iterator.GetPolylinePt(i) for i in range(self.dwg.iterator.xySize)]
                if pts:
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    cubetas.append((min(xs), min(ys), max(xs), max(ys)))
            continue

        if tipo == TQSDwg.DWGTYPE_POLYLINE:
            pts = [self.dwg.iterator.GetPolylinePt(i) for i in range(self.dwg.iterator.xySize)]
            if not pts:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            bx = (min(xs), min(ys), max(xs), max(ys))
            dx_b = bx[2] - bx[0]
            dy_b = bx[3] - bx[1]

            if nivel == 207 and len(pts) >= 4 and 80.0 <= dx_b <= 600.0 and 80.0 <= dy_b <= 600.0:
                quadrados_207.append((bx, pts))
            elif nivel in (3, 4, 5) and len(pts) >= 4 and 8.0 <= dx_b <= 250.0 and 8.0 <= dy_b <= 250.0:
                pilares_poly.append((nivel, bx, pts))
            elif nivel in (1, 2, 201):
                for k in range(len(pts) - 1):
                    x1, y1 = pts[k]
                    x2, y2 = pts[k + 1]
                    dy = abs(y2 - y1)
                    dx = abs(x2 - x1)
                    if dy >= 15.0 and dx <= 0.15 * dy:
                        vigas_vert.append((x1, y1, x2, y2, nivel))
                    elif dx >= 15.0 and dy <= 0.15 * dx:
                        vigas_horiz.append((x1, y1, x2, y2, nivel))
        elif tipo == TQSDwg.DWGTYPE_LINE and nivel in (1, 2, 201):
            x1, y1 = self.dwg.iterator.x1, self.dwg.iterator.y1
            x2, y2 = self.dwg.iterator.x2, self.dwg.iterator.y2
            dy = abs(y2 - y1)
            dx = abs(x2 - x1)
            if dy >= 15.0 and dx <= 0.15 * dy:
                vigas_vert.append((x1, y1, x2, y2, nivel))
            elif dx >= 15.0 and dy <= 0.15 * dx:
                vigas_horiz.append((x1, y1, x2, y2, nivel))
        elif tipo == TQSDwg.DWGTYPE_TEXT and nivel in (9, 12):
            textos_pilar.append((
                nivel,
                self.dwg.iterator.text.strip(),
                self.dwg.iterator.x1,
                self.dwg.iterator.y1,
                self.dwg.iterator.textHeight,
            ))

    def _faces_exatas_pilar(pts):
        return _faces_exatas_pilar(pts)

    # Associa cada quadrado amarelo (Nivel 207) ao pilar interno (ignorando pilares soltos)
    capiteis = []
    for sq_bx, sq_pts in quadrados_207:
        sx1, sy1, sx2, sy2 = sq_bx
        scx = 0.5 * (sx1 + sx2)
        scy = 0.5 * (sy1 + sy2)
        melhor_pilar = None
        menor_d = float("inf")
        for _, pbx, ppts in pilares_poly:
            pcx = 0.5 * (pbx[0] + pbx[2])
            pcy = 0.5 * (pbx[1] + pbx[3])
            if sx1 <= pcx <= sx2 and sy1 <= pcy <= sy2:
                d = math.hypot(pcx - scx, pcy - scy)
                if d < menor_d:
                    menor_d = d
                    melhor_pilar = _faces_exatas_pilar(ppts)

        if melhor_pilar is not None:
            txs = [
                t for t in textos_pilar
                if (sx1 - 30.0) <= t[2] <= (sx2 + 30.0) and (sy1 - 30.0) <= t[3] <= (sy2 + 30.0)
            ]
            y_txt_min = min(t[3] for t in txs) if txs else melhor_pilar[1]
            capiteis.append({
                "sq": sq_bx,
                "pilar": melhor_pilar,
                "y_txt_min": y_txt_min,
            })

    total_criadas = 0
    criadas_capitel = 0

    # Agrupa os quadrados em linhas horizontais (mesma faixa Y, tolerancia 200 cm)
    capiteis_ord = sorted(capiteis, key=lambda c: -0.5 * (c["sq"][1] + c["sq"][3]))
    linhas_capiteis = []
    for c in capiteis_ord:
        cy = 0.5 * (c["sq"][1] + c["sq"][3])
        if not linhas_capiteis or abs(cy - linhas_capiteis[-1]["cy"]) > 200.0:
            linhas_capiteis.append({"cy": cy, "caps": [c]})
        else:
            linhas_capiteis[-1]["caps"].append(c)
            linhas_capiteis[-1]["cy"] = (
                sum(0.5 * (x["sq"][1] + x["sq"][3]) for x in linhas_capiteis[-1]["caps"])
                / float(len(linhas_capiteis[-1]["caps"]))
            )

    for row in linhas_capiteis:
        caps_row = row["caps"]
        y_cota_row = min(c["y_txt_min"] for c in caps_row) - 18.0
        row["y_cota"] = y_cota_row
        for c in caps_row:
            c["y_cota_row"] = y_cota_row

    # ---------------------------------------------------------------------
    # 1. COTAS LOCAIS DE CADA QUADRADO / CAPITEL (PADRAO IMAGEM 2)
    # ---------------------------------------------------------------------
    if incluir_cotas_capitel:
        for c in capiteis:
            sx1, sy1, sx2, sy2 = c["sq"]
            px1, py1, px2, py2 = c["pilar"]
            y_cota_r = c.get("y_cota_row", c["y_txt_min"] - 18.0)

            c_esq = [
                cb[2] for cb in cubetas
                if not (cb[3] < sy1 + 45.0 or cb[1] > sy2 - 45.0) and (sx1 - 120.0) <= cb[2] <= (sx1 + 0.5)
            ]
            c_dir = [
                cb[0] for cb in cubetas
                if not (cb[3] < sy1 + 45.0 or cb[1] > sy2 - 45.0) and (sx2 - 0.5) <= cb[0] <= (sx2 + 120.0)
            ]
            c_inf = [
                cb[3] for cb in cubetas
                if not (cb[2] < sx1 + 45.0 or cb[0] > sx2 - 45.0) and (sy1 - 120.0) <= cb[3] <= (sy1 + 0.5)
            ]
            c_sup = [
                cb[1] for cb in cubetas
                if not (cb[2] < sx1 + 45.0 or cb[0] > sx2 - 45.0) and (sy2 - 0.5) <= cb[1] <= (sy2 + 120.0)
            ]

            xe = max(c_esq) if c_esq else None
            xd = min(c_dir) if c_dir else None
            yi = max(c_inf) if c_inf else None
            ys = min(c_sup) if c_sup else None

            # A) Cotas verticais a esquerda do pilar (109.9 | 110.1, 334.2 e 37.7)
            x_v1 = px1 - 22.0
            if (py1 - sy1) >= 2.0 and not cota_ja_existe(sy1, py1, self.cotas_existentes, orient="V", pos_linha=x_v1, tol_linha=12.0):
                criar_dim_vertical(self.dwg, px1, sy1, px1, py1, x_v1, 0.5 * (sy1 + py1), arredondar=arredondar_valores)
                _registrar_cota_em_memoria(self.cotas_existentes, "V", sy1, py1, x_v1)
                total_criadas += 1

            if (sy2 - py2) >= 2.0 and not cota_ja_existe(py2, sy2, self.cotas_existentes, orient="V", pos_linha=x_v1, tol_linha=12.0):
                criar_dim_vertical(self.dwg, px1, py2, px1, sy2, x_v1, 0.5 * (py2 + sy2), arredondar=arredondar_valores)
                _registrar_cota_em_memoria(self.cotas_existentes, "V", py2, sy2, x_v1)
                total_criadas += 1

            x_v2 = px1 - 52.0
            if yi is not None and ys is not None and (ys - yi) >= 10.0:
                if not cota_ja_existe(yi, ys, self.cotas_existentes, orient="V", pos_linha=x_v2, tol_linha=12.0):
                    criar_dim_vertical(self.dwg, x_v2, yi, x_v2, ys, x_v2, 0.5 * (yi + ys), arredondar=arredondar_valores)
                    _registrar_cota_em_memoria(self.cotas_existentes, "V", yi, ys, x_v2)
                    total_criadas += 1

            x_v3 = sx1 + 12.0
            if ys is not None and (ys - sy2) >= 2.0:
                if not cota_ja_existe(sy2, ys, self.cotas_existentes, orient="V", pos_linha=x_v3, tol_linha=12.0):
                    criar_dim_vertical(self.dwg, sx1, sy2, sx1, ys, x_v3, 0.5 * (sy2 + ys), arredondar=arredondar_valores)
                    _registrar_cota_em_memoria(self.cotas_existentes, "V", sy2, ys, x_v3)
                    total_criadas += 1

            # B) Cotas horizontais locais do quadrado (115.1 | 47.1 e 334.3)
            y_h1 = min(c["y_txt_min"] - 14.0, py1 - 48.0)
            if incluir_cadeia_horizontal and abs(y_h1 - y_cota_r) < 18.0:
                y_h1 = y_cota_r - 20.0

            if (sx2 - px2) >= 2.0 and not cota_ja_existe(px2, sx2, self.cotas_existentes, orient="H", pos_linha=y_h1, tol_linha=12.0):
                criar_dim_horizontal(self.dwg, px2, py1, sx2, y_h1, 0.5 * (px2 + sx2), y_h1, arredondar=arredondar_valores)
                _registrar_cota_em_memoria(self.cotas_existentes, "H", px2, sx2, y_h1)
                total_criadas += 1

            if xd is not None and (xd - sx2) >= 2.0:
                if not cota_ja_existe(sx2, xd, self.cotas_existentes, orient="H", pos_linha=y_h1, tol_linha=12.0):
                    criar_dim_horizontal(self.dwg, sx2, y_h1, xd, y_h1, 0.5 * (sx2 + xd), y_h1, arredondar=arredondar_valores)
                    _registrar_cota_em_memoria(self.cotas_existentes, "H", sx2, xd, y_h1)
                    total_criadas += 1

            y_h2 = sy1 + 14.0
            if incluir_cadeia_horizontal and abs(y_h2 - y_cota_r) < 18.0:
                y_h2 = min(sy1 + 10.0, y_cota_r - 20.0)
            if abs(y_h2 - y_h1) < 18.0:
                y_h2 = y_h1 - 20.0

            if xe is not None and xd is not None and (xd - xe) >= 10.0:
                if not cota_ja_existe(xe, xd, self.cotas_existentes, orient="H", pos_linha=y_h2, tol_linha=12.0):
                    criar_dim_horizontal(self.dwg, xe, y_h2, xd, y_h2, 0.5 * (xe + xd), y_h2, arredondar=arredondar_valores)
                    _registrar_cota_em_memoria(self.cotas_existentes, "H", xe, xd, y_h2)
                    total_criadas += 1

    # ---------------------------------------------------------------------
    # 2. CADEIA HORIZONTAL CONTINUA DO INICIO HORIZONTAL PASSANDO PELOS PILARES (IMAGENS 3 E 4)
    # ---------------------------------------------------------------------
    if incluir_cadeia_horizontal:
        for row in linhas_capiteis:
            caps = sorted(row["caps"], key=lambda c: c["sq"][0])
            y_cota = row["y_cota"]

            pts_chain = []
            # Vigas verticais de borda/apoio que cruzam a linha horizontal y_cota (inicio horizontal ate o fim)
            for x1, y1, x2, y2, _ in vigas_vert:
                ymin_v = min(y1, y2)
                ymax_v = max(y1, y2)
                if (ymin_v - 10.0) <= y_cota <= (ymax_v + 10.0):
                    x_at = x1 + (y_cota - y1) / (y2 - y1) * (x2 - x1) if abs(y2 - y1) > 0.1 else x1
                    pts_chain.append((x_at, y_cota, "viga"))

            # Faces esquerda e direita dos pilares dentro dos quadrados desta linha
            for c in caps:
                px1, py1, px2, py2 = c["pilar"]
                pts_chain.append((px1, py1, "pilar_esq"))
                pts_chain.append((px2, py1, "pilar_dir"))

            pts_chain.sort(key=lambda item: item[0])

            # Remove pontos duplicados (< 1.0 cm), priorizando o ponto do pilar
            filtrados = []
            for pt in pts_chain:
                if not filtrados or abs(pt[0] - filtrados[-1][0]) >= 1.0:
                    filtrados.append(pt)
                elif pt[2].startswith("pilar") and filtrados[-1][2] == "viga":
                    filtrados[-1] = pt

            for i in range(len(filtrados) - 1):
                x1, y1, t1 = filtrados[i]
                x2, y2, t2 = filtrados[i + 1]
                # Ignora frestas de junta de dilatacao (< 5.0 cm)
                if (x2 - x1) < 5.0:
                    continue

                if cota_ja_existe(x1, x2, self.cotas_existentes, orient="H", pos_linha=y_cota, tol_linha=12.0):
                    continue

                if t1 == "pilar_esq" and t2 == "pilar_dir":
                    yr1, yr2 = y1, y2
                else:
                    yr1, yr2 = y_cota, y_cota

                dx = x2 - x1
                x1_d, x2_d = x1, x2
                if 19.85 <= dx < 20.02 or 29.85 <= dx < 30.02 or 39.85 <= dx < 40.02:
                    x1_d -= 0.015
                    x2_d += 0.015

                criar_dim_horizontal(self.dwg, x1_d, yr1, x2_d, yr2, 0.5 * (x1_d + x2_d), y_cota, arredondar=arredondar_valores)
                _registrar_cota_em_memoria(self.cotas_existentes, "H", x1, x2, y_cota)
                total_criadas += 1

    # ---------------------------------------------------------------------
    # 3. COTAS DOS PILARES LATERAIS (CADEIA EXTERNA ENCADEADA NO CONTORNO)
    # ---------------------------------------------------------------------
    criadas_capitel = total_criadas
    if criadas_capitel > 0:
        _organizar_cotas_apertadas(self.dwg)
        if arredondar_valores:
            aplicar_arredondamento_cotas(self.dwg)
        self.cotas_existentes = coletar_cotas_existentes(self.dwg)

    if incluir_pilares_laterais:
        total_criadas += self.cotar_pilares_laterais(arredondar_valores=arredondar_valores)

    return total_criadas

