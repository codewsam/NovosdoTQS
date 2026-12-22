# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - DETALHE CONSTRUTIVO PARA PILARES POLIGONAIS (TQS EAG)
================================================================================
Detecta automaticamente pilares poligonais (L, U, T, C, etc. — poligonos com
mais de 4 vertices nos niveis 2/3/4/5) e seus centros de gravidade (ponto no
nivel 242), copia os pilares para a lateral direita dentro de um quadro
organizado com titulo dinamico, marca '*CG' e cotagem completa (arestas externas,
espessuras, faces internas e coordenadas do CG).
================================================================================
"""
import re
import math
import importlib
from TQS import TQSUtil, TQSDwg
import cotas_helper


def _simplificar_poligono(pts, tol_dup=0.2, tol_col=0.15):
    """Remove fechamento duplicado e vertices colineares intermediarios."""
    if not pts:
        return []
    clean = []
    for x, y in pts:
        if not clean or abs(x - clean[-1][0]) > tol_dup or abs(y - clean[-1][1]) > tol_dup:
            clean.append((float(x), float(y)))
    if len(clean) > 1 and abs(clean[0][0] - clean[-1][0]) <= tol_dup and abs(clean[0][1] - clean[-1][1]) <= tol_dup:
        clean.pop()
    if len(clean) < 3:
        return clean

    out = []
    n = len(clean)
    for i in range(n):
        p_prev = clean[(i - 1) % n]
        p_curr = clean[i]
        p_next = clean[(i + 1) % n]
        v1x, v1y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
        v2x, v2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        l1 = math.hypot(v1x, v1y)
        l2 = math.hypot(v2x, v2y)
        if l1 < 1e-4 or l2 < 1e-4:
            continue
        cross = abs(v1x * v2y - v1y * v2x) / (l1 * l2)
        dot = (v1x * v2x + v1y * v2y) / (l1 * l2)
        if cross < 0.01 and dot > 0.0:
            # Colinear seguindo na mesma direcao -> dispensa vertice intermediario
            continue
        out.append(p_curr)
    return out


def _centroide_poligono(pts):
    """Calcula o centro de gravidade (area) de um poligono simples (fallback se nao houver nivel 242)."""
    n = len(pts)
    if n < 3:
        return (sum(p[0] for p in pts) / max(1, n), sum(p[1] for p in pts) / max(1, n))
    a2 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cr = x0 * y1 - x1 * y0
        a2 += cr
        cx += (x0 + x1) * cr
        cy += (y0 + y1) * cr
    if abs(a2) < 1e-6:
        return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)
    return (cx / (3.0 * a2), cy / (3.0 * a2))


def _eh_pilar_circular(pts):
    """Retorna True se o poligono for um pilar circular (poligono regular >= 8 lados aproximando circulo)."""
    n = len(pts)
    if n < 8:
        return False
    cx, cy = _centroide_poligono(pts)
    rs = [math.hypot(x - cx, y - cy) for x, y in pts]
    r_max = max(rs)
    if r_max < 1e-6:
        return False
    if (min(rs) / r_max) < 0.88:
        return False
    area = 0.0
    perim = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area += x0 * y1 - x1 * y0
        perim += math.hypot(x1 - x0, y1 - y0)
    area = 0.5 * abs(area)
    if perim < 1e-6:
        return False
    circularidade = (4.0 * math.pi * area) / (perim * perim)
    return circularidade >= 0.90


def _ponto_no_poligono(px, py, pts):
    """Ray-casting padrao para testar se (px, py) esta dentro do poligono."""
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _chave_num_pilar(nome):
    nums = re.findall(r"\d+", nome or "")
    return (int(nums[0]) if nums else 999999, nome or "")


def _apagar_quadro_anterior(dwg):
    """Apaga eventual quadro anterior de PILARES POLIGONAIS para idempotencia."""
    titulos_det = []
    linhas_moldura = []
    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if dwg.iterator.inBlock != 0:
            continue
        if tipo == TQSDwg.DWGTYPE_TEXT and "PILARES POLIGONAIS" in (dwg.iterator.text or "").upper():
            titulos_det.append((dwg.iterator.x1, dwg.iterator.y1))
        elif tipo == TQSDwg.DWGTYPE_LINE and dwg.iterator.level == 0 and dwg.iterator.color == 7:
            linhas_moldura.append((dwg.iterator.x1, dwg.iterator.y1, dwg.iterator.x2, dwg.iterator.y2))

    quadros_antigos = []
    for tx_d, ty_d in titulos_det:
        xs_m = []
        ys_m = []
        for lx1, ly1, lx2, ly2 in linhas_moldura:
            if min(lx1, lx2) - 250.0 <= tx_d <= max(lx1, lx2) + 250.0 and min(ly1, ly2) - 120.0 <= ty_d <= max(ly1, ly2) + 120.0:
                xs_m.extend([lx1, lx2])
                ys_m.extend([ly1, ly2])
        if xs_m and ys_m:
            quadros_antigos.append((min(xs_m) - 5.0, min(ys_m) - 5.0, max(xs_m) + 5.0, max(ys_m) + 5.0))

    if not quadros_antigos:
        return

    addrs_apagar = []
    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if dwg.iterator.inBlock != 0 or dwg.iterator.isOpenObject != 0:
            continue
        addr_e = dwg.iterator.GetElementReadPosition()
        ex = ey = None
        if tipo == TQSDwg.DWGTYPE_OBJECT and dwg.iterator.objectName == "IPOCOT":
            continue
        elif tipo == TQSDwg.DWGTYPE_TEXT:
            ex, ey = dwg.iterator.x1, dwg.iterator.y1
        elif tipo == TQSDwg.DWGTYPE_LINE:
            ex, ey = 0.5 * (dwg.iterator.x1 + dwg.iterator.x2), 0.5 * (dwg.iterator.y1 + dwg.iterator.y2)
        elif tipo == TQSDwg.DWGTYPE_CIRCLE:
            ex, ey = dwg.iterator.xc, dwg.iterator.yc
        elif tipo == TQSDwg.DWGTYPE_POLYLINE:
            pts_e = [dwg.iterator.GetPolylinePt(i) for i in range(dwg.iterator.xySize)]
            if pts_e:
                ex = 0.5 * (min(p[0] for p in pts_e) + max(p[0] for p in pts_e))
                ey = 0.5 * (min(p[1] for p in pts_e) + max(p[1] for p in pts_e))
        if ex is not None:
            if any(qx1 <= ex <= qx2 and qy1 <= ey <= qy2 for qx1, qy1, qx2, qy2 in quadros_antigos):
                addrs_apagar.append(addr_e)

    for c_old in cotas_helper.coletar_cotas_existentes(dwg):
        if c_old.get("addr"):
            cx_o, cy_o = c_old.get("x", 0.0), c_old.get("y", 0.0)
            if any(qx1 <= cx_o <= qx2 and qy1 <= cy_o <= qy2 for qx1, qy1, qx2, qy2 in quadros_antigos):
                addrs_apagar.append(c_old["addr"])

    for addr_del in set(addrs_apagar):
        try:
            dwg.edit.Erase(addr_del)
        except Exception:
            pass


def _cotar_pilar_poligonal(dwg, pts_copia, cg_x, cg_y, bx, escala=1.5):
    """
    Cota automaticamente um pilar poligonal copiado:
      - Pilares inclinados (ex: L a 45°): cota alinhada em cada aresta real pelo lado externo
      - Pilares ortogonais (L, T, U): largura total superior, alturas externas, cadeia inferior,
        espessuras internas e coordenadas do *CG em camada externa limpa sem sobreposicao.
    """
    nx1, ny1, nx2, ny2 = bx
    n = len(pts_copia)
    arestas_h = []  # (y, xmin, xmax)
    arestas_v = []  # (x, ymin, ymax)
    arestas_inc = []  # (x1, y1, x2, y2, comp)
    for i in range(n):
        x1, y1 = pts_copia[i]
        x2, y2 = pts_copia[(i + 1) % n]
        comp = math.hypot(x2 - x1, y2 - y1)
        if comp < 2.0 * escala:
            continue
        if abs(y1 - y2) <= 0.5:
            arestas_h.append((0.5 * (y1 + y2), min(x1, x2), max(x1, x2)))
        elif abs(x1 - x2) <= 0.5:
            arestas_v.append((0.5 * (x1 + x2), min(y1, y2), max(y1, y2)))
        else:
            arestas_inc.append((x1, y1, x2, y2, comp))

    # Caso especial: pilar rotacionado/inclinado (ex: L a 45°) -> cota alinhada nas arestas reais!
    if arestas_inc and len(arestas_inc) >= (len(arestas_h) + len(arestas_v)):
        off_inc = 20.0
        for x1, y1, x2, y2, comp in arestas_inc:
            ux, uy = (x2 - x1) / comp, (y2 - y1) / comp
            nx_e, ny_e = -uy, ux
            mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
            # Garante normal apontando para FORA do concreto do poligono
            if _ponto_no_poligono(mx + nx_e * 2.5, my + ny_e * 2.5, pts_copia):
                nx_e, ny_e = -nx_e, -ny_e
            cotas_helper.criar_dim_alinhada(
                dwg, x1, y1, x2, y2,
                mx + nx_e * off_inc, my + ny_e * off_inc,
                arredondar=False,
            )
        return

    # Helper para evitar duplicar cotas na mesma linha
    cotas_locais = []

    def _dim_h(xa, ya, xb, yb, yc, arred=False):
        if abs(xb - xa) < 2.0 * escala:
            return
        p1, p2 = min(xa, xb), max(xa, xb)
        if any(o == "H" and abs(a - p1) < 1.0 * escala and abs(b - p2) < 1.0 * escala and abs(pl - yc) < 12.0 for o, a, b, pl in cotas_locais):
            return
        cotas_helper.criar_dim_horizontal(dwg, xa, ya, xb, yb, 0.5 * (xa + xb), yc, arredondar=arred)
        cotas_locais.append(("H", p1, p2, yc))

    def _dim_v(xa, ya, xb, yb, xc, arred=False):
        if abs(yb - ya) < 2.0 * escala:
            return
        p1, p2 = min(ya, yb), max(ya, yb)
        if any(o == "V" and abs(a - p1) < 1.0 * escala and abs(b - p2) < 1.0 * escala and abs(pl - xc) < 12.0 for o, a, b, pl in cotas_locais):
            return
        cotas_helper.criar_dim_vertical(dwg, xa, ya, xb, yb, xc, 0.5 * (ya + yb), arredondar=arred)
        cotas_locais.append(("V", p1, p2, xc))

    off_ext = 24.0
    off_cg = 48.0

    # 1. Cota horizontal total no topo
    _dim_h(nx1, ny2, nx2, ny2, ny2 + off_ext)

    # 2. Cotas verticais externas na esquerda e na direita
    v_esq = [a for a in arestas_v if abs(a[0] - nx1) <= 1.0 * escala]
    for xv, y1, y2 in v_esq:
        _dim_v(xv, y1, xv, y2, nx1 - off_ext)

    v_dir = [a for a in arestas_v if abs(a[0] - nx2) <= 1.0 * escala]
    for xv, y1, y2 in v_dir:
        _dim_v(xv, y1, xv, y2, nx2 + off_ext)

    # 3. Cadeia horizontal na base (pernas + vao interno, ex: 13 | 12 ou 23 | 375 | 23)
    xs_bot = [nx1, nx2]
    for xv, y1, y2 in arestas_v:
        xs_bot.append(xv)
    xs_bot = cotas_helper.filtrar_e_ordenar_pontos(xs_bot, tolerancia=1.0 * escala)
    y_cota_bot = ny1 - off_ext
    if len(xs_bot) >= 2:
        for k in range(len(xs_bot) - 1):
            xa, xb = xs_bot[k], xs_bot[k + 1]
            ys_a = [y1 for xv, y1, y2 in arestas_v if abs(xv - xa) <= 1.0 * escala]
            ys_b = [y1 for xv, y1, y2 in arestas_v if abs(xv - xb) <= 1.0 * escala]
            ya_ref = min(ys_a) if ys_a else ny1
            yb_ref = min(ys_b) if ys_b else ny1
            _dim_h(xa, ya_ref, xb, yb_ref, y_cota_bot)

    # 4. Espessura da aba horizontal superior + arestas verticais internas (somente se houver folga)
    h_topo = [a for a in arestas_h if abs(a[0] - ny2) <= 1.0 * escala]
    h_internas = [a for a in arestas_h if (ny1 + 1.5 * escala) < a[0] < (ny2 - 1.5 * escala)]

    if h_topo and h_internas:
        h_int_sup = max(h_internas, key=lambda a: a[0])
        esp_sup = ny2 - h_int_sup[0]
        if (5.0 * escala) <= esp_sup <= (80.0 * escala) and (h_int_sup[2] - h_int_sup[1]) >= (25.0 * escala):
            x_e1 = h_int_sup[1] + 22.0
            _dim_v(x_e1, h_int_sup[0], x_e1, ny2, x_e1)
            if (h_int_sup[2] - h_int_sup[1]) >= (120.0 * escala):
                x_e2 = h_int_sup[2] - 22.0
                _dim_v(x_e2, h_int_sup[0], x_e2, ny2, x_e2)

    for xv, y1, y2 in arestas_v:
        if (nx1 + 1.5 * escala) < xv < (nx2 - 1.5 * escala):
            ym = 0.5 * (y1 + y2)
            dir_aberto = 1.0 if not _ponto_no_poligono(xv + 3.0 * escala, ym, pts_copia) else -1.0
            # So coloca cota interna se nao ficar colada na cota externa esquerda/direita
            x_int_c = xv + dir_aberto * 18.0
            if (nx1 - 8.0) < x_int_c < (nx2 + 8.0):
                _dim_v(xv, y1, xv, y2, x_int_c)

    # 5. Cotas do Centro de Gravidade (*CG) em camada externa dedicada (sem colidir com cavidade/faces!)
    # Vertical do CG: ate a face horizontal mais proxima (topo ou base), na 2a camada a esquerda
    cand_y_cg = [(abs(yh - cg_y), yh) for yh, x1, x2 in arestas_h if abs(yh - cg_y) >= 3.0 * escala]
    if cand_y_cg:
        cand_y_cg.sort(key=lambda it: it[0])
        y_ref_cg = cand_y_cg[0][1]
        _dim_v(cg_x, cg_y, cg_x, y_ref_cg, nx1 - off_cg, arred=False)

    # Horizontal do CG: ate a face vertical mais proxima (esquerda ou direita), na 2a camada abaixo
    cand_x_cg = [(abs(xv - cg_x), xv) for xv, y1, y2 in arestas_v if abs(xv - cg_x) >= 3.0 * escala]
    if cand_x_cg:
        cand_x_cg.sort(key=lambda it: it[0])
        x_ref_cg = cand_x_cg[0][1]
        _dim_h(cg_x, cg_y, x_ref_cg, cg_y, ny1 - off_cg, arred=False)


def cmd_detalhe_pilares_poligonais(eag, tqsjan):
    """
    Detecta todos os pilares poligonais da planta (>4 vertices nos niveis 2/3/4/5),
    copia para a lateral direita dentro de um quadro com titulo dinamico, marca
    o ponto de CG (nivel 242) como '*CG' e gera toda a cotagem construtiva.
    """
    importlib.reload(cotas_helper)

    try:
        dwg = tqsjan.dwg

        # 0. Remove eventual quadro anterior (idempotente)
        _apagar_quadro_anterior(dwg)

        poligonais = []
        pts_242 = []
        txts_p9 = []

        dwg_xmax = float("-inf")
        conc_ymin = float("inf")
        conc_ymax = float("-inf")

        dwg.iterator.Begin()
        while True:
            tipo = dwg.iterator.Next()
            if tipo == TQSDwg.DWGTYPE_EOF:
                break
            if dwg.iterator.inBlock != 0:
                continue
            lvl = dwg.iterator.level

            if tipo == TQSDwg.DWGTYPE_POLYLINE:
                pts = [dwg.iterator.GetPolylinePt(i) for i in range(dwg.iterator.xySize)]
                if not pts:
                    continue
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                bx = (min(xs), min(ys), max(xs), max(ys))
                if bx[2] > dwg_xmax:
                    dwg_xmax = bx[2]
                if lvl in (1, 2, 3, 4, 5, 201, 237):
                    conc_ymin = min(conc_ymin, bx[1])
                    conc_ymax = max(conc_ymax, bx[3])

                if lvl in (2, 3, 4, 5):
                    simp = _simplificar_poligono(pts)
                    dx_b = bx[2] - bx[0]
                    dy_b = bx[3] - bx[1]
                    if len(simp) >= 5 and (not _eh_pilar_circular(simp)) and 15.0 <= dx_b <= 1500.0 and 15.0 <= dy_b <= 1500.0:
                        poligonais.append({
                            "pts_orig": pts,
                            "pts": simp,
                            "bx": bx,
                            "lvl": lvl,
                            "col": dwg.iterator.color,
                            "sty": dwg.iterator.style,
                            "filled": dwg.iterator.isFilled,
                        })
            elif tipo == TQSDwg.DWGTYPE_LINE:
                x1, y1, x2, y2 = dwg.iterator.x1, dwg.iterator.y1, dwg.iterator.x2, dwg.iterator.y2
                dwg_xmax = max(dwg_xmax, x1, x2)
                if lvl in (1, 2, 201, 237):
                    conc_ymin = min(conc_ymin, y1, y2)
                    conc_ymax = max(conc_ymax, y1, y2)
                if lvl == 242 and abs(x2 - x1) <= 0.3 and abs(y2 - y1) <= 0.3:
                    pts_242.append((x1, y1))
            elif tipo == TQSDwg.DWGTYPE_TEXT:
                tx, ty = dwg.iterator.x1, dwg.iterator.y1
                dwg_xmax = max(dwg_xmax, tx)
                if lvl == 9:
                    s = (dwg.iterator.text or "").strip()
                    if s.upper().startswith("P"):
                        txts_p9.append((s, tx, ty))
            elif tipo == TQSDwg.DWGTYPE_BLOCK:
                dwg_xmax = max(dwg_xmax, dwg.iterator.xc + 50.0)

        # Deduplica poligonos sobrepostos
        unicos = []
        for pl in poligonais:
            bx = pl["bx"]
            if not any(
                abs(bx[0] - u["bx"][0]) < 2.0 and abs(bx[1] - u["bx"][1]) < 2.0
                and abs(bx[2] - u["bx"][2]) < 2.0 and abs(bx[3] - u["bx"][3]) < 2.0
                for u in unicos
            ):
                unicos.append(pl)

        if not unicos:
            eag.msg.Print("G3 Plugins: Nenhum pilar poligonal encontrado na planta.")
            eag.msg.PrintStatus("Nenhum pilar poligonal encontrado.")
            return

        # Associa nome (nivel 9) e CG (nivel 242 ou centroide matematico)
        itens = []
        for idx, pl in enumerate(unicos):
            bx1, by1, bx2, by2 = pl["bx"]
            cx_m, cy_m = 0.5 * (bx1 + bx2), 0.5 * (by1 + by2)

            # Nome do pilar
            nome = "P?"
            melhor_d = float("inf")
            for s, tx, ty in txts_p9:
                dx = max(0.0, bx1 - tx, tx - bx2)
                dy = max(0.0, by1 - ty, ty - by2)
                d = math.hypot(dx, dy)
                if d < melhor_d and d <= 220.0:
                    melhor_d = d
                    nome = s

            # CG do nivel 242 dentro do bbox do pilar
            cgs_cand = [
                pt for pt in pts_242
                if (bx1 - 5.0) <= pt[0] <= (bx2 + 5.0) and (by1 - 5.0) <= pt[1] <= (by2 + 5.0)
            ]
            if cgs_cand:
                cg = min(cgs_cand, key=lambda pt: math.hypot(pt[0] - cx_m, pt[1] - cy_m))
            else:
                cg = _centroide_poligono(pl["pts"])

            pl["nome"] = nome
            pl["cg"] = cg
            pl["w"] = bx2 - bx1
            pl["h"] = by2 - by1
            itens.append(pl)

        itens.sort(key=lambda it: _chave_num_pilar(it["nome"]))

        # Monta titulo limpo + subtitulo quebrado automaticamente em linhas compactas
        nomes_unicos = []
        for it in itens:
            if it["nome"] not in nomes_unicos:
                nomes_unicos.append(it["nome"])
        titulo_base = "DETALHE CONSTRUTIVO - PILARES POLIGONAIS"

        # Posicionamento do quadro a direita de todo o desenho
        x_base = (dwg_xmax if dwg_xmax > float("-inf") else 0.0) + 220.0
        y_centro = 0.5 * (conc_ymin + conc_ymax) if conc_ymin < conc_ymax else 0.0

        # Amplia a geometria em 1.5x (mantendo cotas reais via fator_cota=1/1.5)
        escala = 1.5
        fator_cota = 1.0 / escala

        # Grade equilibrada conforme a quantidade de pilares (evita quadro gigante ou estreito)
        n_itens = len(itens)
        if n_itens <= 3:
            max_por_linha = max(1, n_itens)
        elif n_itens <= 8:
            max_por_linha = 4
        elif n_itens <= 15:
            max_por_linha = 5
        else:
            max_por_linha = 6
        linhas = [itens[i:i + max_por_linha] for i in range(0, n_itens, max_por_linha)]

        margem_x = 120.0
        margem_bot = 120.0
        gap_x = 200.0
        gap_y = 185.0
        h_tit = 24.0
        h_sub = 16.0
        h_nome_pil = 16.0
        esp_nome_pil = 85.0  # espaco reservado acima de cada pilar (folga limpa acima da cota superior)
        fator_larg_tqs = 1.05

        def _larg_txt(txt, h_t):
            try:
                from cotas.visualizador.fonte_tqs import medir_texto_tqs
                wt, _ = medir_texto_tqs(txt, h_t)
                if wt > 0:
                    return wt
            except Exception:
                pass
            return len(txt) * h_t * fator_larg_tqs

        larg_max_row = max(
            sum(max(it["w"] * escala, 90.0) for it in row) + gap_x * max(0, len(row) - 1)
            for row in linhas
        )
        larg_tit_base = _larg_txt(titulo_base, h_tit)
        larg_quadro = max(larg_max_row + 2.0 * margem_x, larg_tit_base + 140.0)

        # Quebra a lista de nomes em sublinhas que caibam confortavelmente dentro de larg_quadro
        sublinhas_nomes = []
        if nomes_unicos:
            larg_disp_sub = max(300.0, larg_quadro - 140.0)
            cur_nomes = []
            for nm in nomes_unicos:
                cand = " / ".join(cur_nomes + [nm])
                if cur_nomes and _larg_txt(cand, h_sub) > larg_disp_sub:
                    sublinhas_nomes.append(" / ".join(cur_nomes))
                    cur_nomes = [nm]
                else:
                    cur_nomes.append(nm)
            if cur_nomes:
                sublinhas_nomes.append(" / ".join(cur_nomes))
            # Envolve primeira e ultima linha com parenteses
            if len(sublinhas_nomes) == 1:
                sublinhas_nomes[0] = "(%s)" % sublinhas_nomes[0]
            else:
                sublinhas_nomes[0] = "(%s" % sublinhas_nomes[0]
                sublinhas_nomes[-1] = "%s)" % sublinhas_nomes[-1]

        esp_sub_lin = h_sub * 1.65
        alt_cabecalho = 78.0 + len(sublinhas_nomes) * esp_sub_lin
        margem_top = alt_cabecalho + 65.0

        alt_conteudo = sum(
            max(it["h"] * escala for it in row) + esp_nome_pil
            for row in linhas
        ) + gap_y * max(0, len(linhas) - 1)
        alt_quadro = alt_conteudo + margem_top + margem_bot

        q_xmin = x_base
        q_xmax = x_base + larg_quadro
        q_ymax = y_centro + 0.5 * alt_quadro
        q_ymin = q_ymax - alt_quadro

        old_lvl = dwg.draw.level
        old_col = dwg.draw.color
        old_sty = dwg.draw.style

        try:
            # Estilo de cota compacto e limpo para detalhe (geometria 1.5x -> fator_comprimento=1/1.5)
            cotas_helper.configurar_estilo_cotas(
                dwg,
                altura_texto=0.13,
                tamanho_tick=0.12,
                extensao_linha=0.12,
                extensao_chamada=0.12,
                folga_chamada=0.08,
                fator_comprimento=fator_cota,
            )

            # 1. Titulo principal + lista de pilares quebrada em linhas centralizadas no topo
            dwg.draw.level = 9
            dwg.draw.color = -1
            dwg.draw.style = 0
            x_tit = q_xmin + max(50.0, 0.5 * (larg_quadro - larg_tit_base))
            y_tit = q_ymax - 54.0
            dwg.draw.Text(x_tit, y_tit, h_tit, 0.0, titulo_base)

            for idx_s, sub_txt in enumerate(sublinhas_nomes):
                lw_s = _larg_txt(sub_txt, h_sub)
                xs = q_xmin + max(50.0, 0.5 * (larg_quadro - lw_s))
                ys = y_tit - (idx_s + 1) * esp_sub_lin - 10.0
                dwg.draw.Text(xs, ys, h_sub, 0.0, sub_txt)

            # 2. Desenha cada pilar poligonal ampliado 1.5x com seu nome acima, marca *CG e cotas reais
            y_cursor_top = q_ymax - margem_top
            for row in linhas:
                max_h_row = max(it["h"] * escala for it in row)
                larg_row = sum(max(it["w"] * escala, 90.0) for it in row) + gap_x * max(0, len(row) - 1)
                x_cursor = q_xmin + 0.5 * (larg_quadro - larg_row)

                for it in row:
                    bx1, by1, bx2, by2 = it["bx"]
                    w_des = it["w"] * escala
                    h_des = it["h"] * escala
                    w_cel = max(w_des, 90.0)
                    ox = x_cursor + 0.5 * (w_cel - w_des)
                    # Centraliza verticalmente na linha para harmonizar pilares pequenos e grandes (ex: P66)
                    oy = y_cursor_top - esp_nome_pil - 0.5 * (max_h_row - h_des) - h_des

                    # Nome do pilar centralizado bem acima da cota superior (sem sobrepor!)
                    if it["nome"]:
                        dwg.draw.level = 9
                        dwg.draw.color = -1
                        dwg.draw.style = 0
                        lw_nm = _larg_txt(it["nome"], h_nome_pil)
                        dwg.draw.Text(
                            ox + 0.5 * (w_des - lw_nm),
                            oy + h_des + 52.0,
                            h_nome_pil,
                            0.0,
                            it["nome"],
                        )

                    # Copia literal da polyline original em escala 1.5x (preservando nivel, cor, estilo e preenchimento!)
                    dwg.draw.level = it["lvl"]
                    dwg.draw.color = it["col"]
                    dwg.draw.style = it["sty"]
                    dwg.draw.PolyStart()
                    for px, py in it["pts_orig"]:
                        dwg.draw.PolyEnterPoint(ox + (px - bx1) * escala, oy + (py - by1) * escala)
                    if it["filled"]:
                        dwg.draw.PolylineFilled()
                    else:
                        dwg.draw.Polyline()

                    pts_copia = [(ox + (px - bx1) * escala, oy + (py - by1) * escala) for px, py in it["pts"]]
                    ncg_x = ox + (it["cg"][0] - bx1) * escala
                    ncg_y = oy + (it["cg"][1] - by1) * escala
                    nbx = (ox, oy, ox + w_des, oy + h_des)

                    # Marca do CG (circulo + ponto central nivel 242 + texto *CG fora da cota direita)
                    dwg.draw.level = 242
                    dwg.draw.color = -1
                    dwg.draw.style = 0
                    dwg.draw.Line(ncg_x, ncg_y, ncg_x, ncg_y)
                    dwg.draw.level = 221
                    dwg.draw.Circle(ncg_x, ncg_y, 4.5)
                    dwg.draw.level = 9
                    x_txt_cg = (ox + w_des + 36.0) if (ncg_x + 36.0 > ox + w_des + 10.0) else (ncg_x + 10.0)
                    dwg.draw.Text(x_txt_cg, ncg_y + 4.0, 11.0, 0.0, "*CG")

                    # Cotagem automatica do pilar poligonal e do CG (valores reais via dimlfc=1/1.5)
                    _cotar_pilar_poligonal(dwg, pts_copia, ncg_x, ncg_y, nbx, escala=escala)

                    x_cursor += w_cel + gap_x

                y_cursor_top -= (max_h_row + esp_nome_pil + gap_y)

            # 3. Legenda inferior esquerda (*CG - CENTRO DE GRAVIDADE)
            dwg.draw.level = 9
            dwg.draw.color = -1
            dwg.draw.style = 0
            dwg.draw.Text(q_xmin + 40.0, q_ymin + 28.0, 16.0, 0.0, "*CG - CENTRO DE GRAVIDADE")

            # 4. Moldura retangular do quadro (nivel 0, cor 7)
            dwg.draw.level = 0
            dwg.draw.color = 7
            dwg.draw.style = 0
            dwg.draw.Line(q_xmin, q_ymin, q_xmax, q_ymin)
            dwg.draw.Line(q_xmax, q_ymin, q_xmax, q_ymax)
            dwg.draw.Line(q_xmax, q_ymax, q_xmin, q_ymax)
            dwg.draw.Line(q_xmin, q_ymax, q_xmin, q_ymin)

        finally:
            dwg.draw.level = old_lvl
            dwg.draw.color = old_col
            dwg.draw.style = old_sty
            cotas_helper.configurar_estilo_cotas(dwg)

        tqsjan.Regen()
        eag.msg.Print(
            "G3 Plugins: Detalhe construtivo gerado para %d pilar(es) poligonal(is) (%s)!"
            % (len(itens), "/".join(nomes_unicos))
        )
        eag.msg.PrintStatus("Pilares poligonais (%s) gerados!" % "/".join(nomes_unicos))

    except Exception as e:
        try:
            TQSUtil.ShowException(e)
        except Exception:
            pass
