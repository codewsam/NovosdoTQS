# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - CORTES: ACOES DE CORTE (1 CLIQUE)
================================================================================
Executa automaticamente as 5 acoes de acabamento em todos os cortes do desenho
(horizontais, verticais ou inclinados, ex: Corte A-A, B-B, C-C):
  1. Pintar corte: extrai as areas internas fechadas das linhas ciano (niveis
     18 e 30) fora da secao amarela (nivel 88) e aplica hachura preenchida no
     Nivel 60 (Cor: Por nivel).
  2. Trocar textos do corte (Nivel 219) para o Nivel 216 (Cor: Por nivel).
  3. Inserir bloco catalogado $COTAZ (C:\\TQSW\\SUPORTE\\BLOCOS\\GERAIS\\$COTAZ.DWG)
     sobre o topo da laje, preenchido com o nivel do pavimento lido do EDIFICIO.DAT.
  4. Cotar na vertical (perpendicular ao corte): altura de vigas, espessura da
     laje e ressaltos/vigas invertidas no Nivel 216 (DimAligned).
  5. Inserir no canto superior direito do corte o nome do pavimento (EDIFICIO.DAT).

Integrado ao Desfazer universal (g3_undo).
================================================================================
"""
import os
import math
import traceback
from TQS import TQSDwg, TQSUtil

NIVEL_HACHURA_CORTE = 89  # 'PENA CINZA' na TABPLTF.DAT (pena 10 = cinza claro #C0C0C0 na impressao)
COR_CINZA_TELA = 8        # Cinza na tela preta do EAG (mantem boa leitura dos textos)
NIVEL_TEXTO_CORTE_ORIG = 219
NIVEL_TEXTO_CORTE_DEST = 216
NIVEL_COTA_CORTE = 221  # Nivel oficial de cotagem do TQS ('Cotagem (novo)')
CAMINHO_BLOCO_COTAZ = os.path.join(r"C:\TQSW\SUPORTE\BLOCOS\GERAIS", "$COTAZ.DWG")


# ==============================================================================
# GEOMETRIA AUXILIAR E EXTRACAO DE FACES FECHADAS (HACHURA NIVEL 60)
# ==============================================================================
def _ponto_no_poligono(px, py, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _ponto_interno_poligono(poly):
    """Retorna um ponto garantidamente interno a um poligono simples (mesmo concavo/em U)."""
    n = len(poly)
    if n < 3:
        return poly[0] if poly else (0.0, 0.0)
    cx = sum(p[0] for p in poly) / float(n)
    cy = sum(p[1] for p in poly) / float(n)
    if _ponto_no_poligono(cx, cy, poly):
        return (cx, cy)

    # Fallback para poligonos concavos (ex: em U): testa pontos ligeiramente para dentro de cada aresta CCW
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 2.0:
            continue
        nx, ny = -dy / L, dx / L  # normal para dentro em poligono CCW
        mx, my = 0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])
        for d in (2.0, 5.0, 10.0, 1.0):
            tx, ty = mx + nx * d, my + ny * d
            if _ponto_no_poligono(tx, ty, poly):
                return (tx, ty)
    return (cx, cy)


def _extrair_regioes_fechadas(segmentos, tol=0.05):
    """
    Extrai faces fechadas minimas (ciclos CCW internos) de um conjunto de segmentos 2D.
    Usa tol=0.05 cm (0.5 mm) com hash espacial para preservar micro-trechos do TQS
    (0.2..0.5 cm) sem quebrar a topologia do grafo planar, e limite de 2500 nos por ciclo.
    """
    if len(segmentos) < 3:
        return []

    pts_por_seg = [[a, b] for a, b in segmentos]
    n = len(segmentos)
    bbs = [
        (min(a[0], b[0]) - tol, min(a[1], b[1]) - tol, max(a[0], b[0]) + tol, max(a[1], b[1]) + tol)
        for a, b in segmentos
    ]
    for i in range(n):
        a1, b1 = segmentos[i]
        dx1, dy1 = b1[0] - a1[0], b1[1] - a1[1]
        l1 = math.hypot(dx1, dy1)
        if l1 < tol:
            continue
        bb1 = bbs[i]
        for j in range(i + 1, n):
            bb2 = bbs[j]
            if bb1[2] < bb2[0] or bb2[2] < bb1[0] or bb1[3] < bb2[1] or bb2[3] < bb1[1]:
                continue
            a2, b2 = segmentos[j]
            dx2, dy2 = b2[0] - a2[0], b2[1] - a2[1]
            l2 = math.hypot(dx2, dy2)
            if l2 < tol:
                continue
            cross = dx1 * dy2 - dy1 * dx2
            if abs(cross) > 1e-6:
                rx, ry = a2[0] - a1[0], a2[1] - a1[1]
                t = (rx * dy2 - ry * dx2) / cross
                u = (rx * dy1 - ry * dx1) / cross
                if -0.005 <= t <= 1.005 and -0.005 <= u <= 1.005:
                    ip = (a1[0] + t * dx1, a1[1] + t * dy1)
                    if 0.0 < t < 1.0:
                        pts_por_seg[i].append(ip)
                    if 0.0 < u < 1.0:
                        pts_por_seg[j].append(ip)
            else:
                for p in (a2, b2):
                    proj = ((p[0] - a1[0]) * dx1 + (p[1] - a1[1]) * dy1) / (l1 * l1)
                    perp = abs(-(p[0] - a1[0]) * dy1 + (p[1] - a1[1]) * dx1) / l1
                    if 0.001 < proj < 0.999 and perp < tol:
                        pts_por_seg[i].append(p)
                for p in (a1, b1):
                    proj = ((p[0] - a2[0]) * dx2 + (p[1] - a2[1]) * dy2) / (l2 * l2)
                    perp = abs(-(p[0] - a2[0]) * dy2 + (p[1] - a2[1]) * dx2) / l2
                    if 0.001 < proj < 0.999 and perp < tol:
                        pts_por_seg[j].append(p)

    nodes = []
    grid = {}
    cell = max(tol * 2.0, 0.1)

    def _get_nid(p):
        gx = int(math.floor(p[0] / cell))
        gy = int(math.floor(p[1] / cell))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for idx in grid.get((gx + dx, gy + dy), ()):
                    np = nodes[idx]
                    if math.hypot(p[0] - np[0], p[1] - np[1]) <= tol:
                        return idx
        nid = len(nodes)
        nodes.append((float(p[0]), float(p[1])))
        grid.setdefault((gx, gy), []).append(nid)
        return nid

    adj = {}
    for i, (a, b) in enumerate(segmentos):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        if l2 < tol * tol:
            continue
        ps = sorted(pts_por_seg[i], key=lambda p: ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)
        nids = []
        for p in ps:
            nid = _get_nid(p)
            if not nids or nids[-1] != nid:
                nids.append(nid)
        for k in range(len(nids) - 1):
            u, v = nids[k], nids[k + 1]
            if u != v:
                adj.setdefault(u, set()).add(v)
                adj.setdefault(v, set()).add(u)

    # Remove pontas soltas iterativamente
    mudou = True
    while mudou:
        mudou = False
        for u in list(adj.keys()):
            if len(adj[u]) <= 1:
                for v in list(adj[u]):
                    adj[v].discard(u)
                del adj[u]
                mudou = True

    out_order = {
        u: sorted(nbrs, key=lambda v: math.atan2(nodes[v][1] - nodes[u][1], nodes[v][0] - nodes[u][0]))
        for u, nbrs in adj.items()
    }

    visited = set()
    faces = []
    for u in out_order:
        for v in out_order[u]:
            if (u, v) in visited:
                continue
            cycle = []
            cu, cv = u, v
            ok = True
            for _ in range(2500):
                if (cu, cv) in visited:
                    ok = (cu == u and cv == v)
                    break
                visited.add((cu, cv))
                cycle.append(nodes[cu])
                nbrs = out_order[cv]
                nxt = nbrs[(nbrs.index(cu) - 1) % len(nbrs)]
                cu, cv = cv, nxt
            if ok and len(cycle) >= 3:
                area2 = sum(
                    cycle[i][0] * cycle[(i + 1) % len(cycle)][1]
                    - cycle[(i + 1) % len(cycle)][0] * cycle[i][1]
                    for i in range(len(cycle))
                )
                if area2 > 40.0:  # area > 20 cm2
                    faces.append((area2 * 0.5, cycle))
    return faces


# ==============================================================================
# LEITURA DO BLOCO CATALOGADO $COTAZ.DWG E DO EDIFICIO.DAT
# ==============================================================================
def _ler_geometria_cotaz():
    """
    Le linhas, polilinhas e posicao de texto do bloco catalogado $COTAZ.DWG
    normalizados em relacao a ponta inferior do triangulo (tip = (0, 0)).
    """
    linhas = []
    polilinhas = []
    txt_pos = (-1.66, 0.60, 0.20)  # fallback fiel ao $COTAZ.DWG padrao

    if os.path.exists(CAMINHO_BLOCO_COTAZ):
        try:
            dwg_b = TQSDwg.Dwg()
            dwg_b.file.Open(CAMINHO_BLOCO_COTAZ)
            it = dwg_b.iterator
            it.Begin()
            raw_l = []
            raw_p = []
            raw_t = None
            min_y = float("inf")
            tip_x = 0.0
            while True:
                t = it.Next()
                if t == TQSDwg.DWGTYPE_EOF:
                    break
                if t == TQSDwg.DWGTYPE_LINE:
                    raw_l.append((it.x1, it.y1, it.x2, it.y2))
                    for x, y in ((it.x1, it.y1), (it.x2, it.y2)):
                        if y < min_y:
                            min_y = y
                            tip_x = x
                elif t == TQSDwg.DWGTYPE_POLYLINE:
                    pts = list(it.xy)
                    if pts:
                        raw_p.append((pts, it.isFilled))
                        for x, y in pts:
                            if y < min_y:
                                min_y = y
                                tip_x = x
                elif t == TQSDwg.DWGTYPE_TEXT:
                    raw_t = (it.x1, it.y1, it.textHeight or 0.20)
            dwg_b.file.Close()

            if min_y < float("inf"):
                for x1, y1, x2, y2 in raw_l:
                    linhas.append((x1 - tip_x, y1 - min_y, x2 - tip_x, y2 - min_y))
                for pts, fl in raw_p:
                    polilinhas.append(([(x - tip_x, y - min_y) for x, y in pts], fl))
                if raw_t is not None:
                    txt_pos = (raw_t[0] - tip_x, raw_t[1] - min_y, raw_t[2])
        except Exception:
            pass

    if not linhas and not polilinhas:
        # Fallback geometrico identico ao $COTAZ.DWG (tip em (0, 0))
        linhas = [
            (0.25, 0.50, -1.67, 0.50),
            (0.0, 0.0, -0.25, 0.50),
            (0.0, 0.0, 0.25, 0.50),
        ]
        polilinhas = [([(-0.25, 0.50), (0.0, 0.0), (0.25, 0.50), (-0.25, 0.50)], 0)]
    return linhas, polilinhas, txt_pos


def _obter_info_pavimento(dwg, tqsjan=None, caminho_dwg=""):
    """Obtem (nome_pavimento, cota_m) lendo do EDIFICIO.DAT via tabelas_formas."""
    caminho_dwg = (caminho_dwg or "").strip()
    if not caminho_dwg:
        for getter in (
            lambda: dwg.file.Name() if callable(getattr(dwg.file, "Name", None)) else None,
            lambda: getattr(dwg.file, "name", None),
            lambda: getattr(tqsjan, "name", None) if tqsjan is not None else None,
        ):
            try:
                raw = getter()
                if raw:
                    v = str(raw).strip()
                    if v and v.lower() != "none":
                        caminho_dwg = v
                        break
            except Exception:
                pass

    nome_pav = ""
    cota_m = None
    try:
        import tabelas_formas
        dados = tabelas_formas.ler_dados_edificio(caminho_dwg=caminho_dwg)
        nome_pav = str(dados.get("pavimento_atual") or "").strip()
        pavs = dados.get("pavimentos") or []
        for p in pavs:
            if p.get("atual"):
                cota_m = float(p.get("cota", 0.0))
                if not nome_pav:
                    nome_pav = str(p.get("nome_base") or p.get("nome") or "").strip()
                break
        if cota_m is None and nome_pav and pavs:
            nm_low = nome_pav.lower()
            for p in pavs:
                if nm_low in str(p.get("nome", "")).lower() or nm_low in str(p.get("nome_base", "")).lower():
                    cota_m = float(p.get("cota", 0.0))
                    break
    except Exception:
        pass

    return nome_pav, cota_m


def _formatar_cota_nivel(cota_m):
    if cota_m is None:
        return "0.00"
    if abs(cota_m) < 1e-4:
        return "0.00"
    if cota_m > 0:
        return "+%.2f" % cota_m
    return "%.2f" % cota_m


# ==============================================================================
# DETECCAO DE CORTES NO DESENHO (COMPONENTES CONEXOS)
# ==============================================================================
def _detectar_cortes(dwg):
    """
    Identifica cada corte desenhado no DWG a partir dos titulos 'Corte X-X'
    (excluindo 'Corte esquematico') e agrupa os elementos de cada corte:
      - lvl 18 (linhas ciano)
      - lvl 30 (polilinhas ciano)
      - lvl 88 (secao amarela cortada preenchida)
      - lvl 60 (hachuras ja existentes, para idempotencia)
      - lvl 219 e 216 (textos do corte)
    """
    titulos = []
    l18 = []
    p30 = []
    p88 = []
    p60 = []
    txts_219 = []
    txts_216 = []

    it = dwg.iterator
    it.Begin()
    while True:
        t = it.Next()
        if t == TQSDwg.DWGTYPE_EOF:
            break
        if it.inBlock != 0:
            continue
        lvl = it.level
        pos = int(it.GetElementReadPosition())

        if t == TQSDwg.DWGTYPE_TEXT:
            s = (it.text or "").strip()
            s_low = s.lower()
            if s_low.startswith("corte ") and "esquem" not in s_low:
                titulos.append({
                    "pos": pos,
                    "lvl": lvl,
                    "color": int(getattr(it, "color", -1)),
                    "align": int(getattr(it, "textAlignment", 0) or 0),
                    "texto": s,
                    "x": float(it.x1),
                    "y": float(it.y1),
                    "ang": float(it.textAngle) % 360.0,
                    "h": float(it.textHeight or 20.0),
                })
            elif lvl == NIVEL_TEXTO_CORTE_ORIG:
                txts_219.append({
                    "pos": pos,
                    "txt": s,
                    "x": float(it.x1),
                    "y": float(it.y1),
                    "h": float(it.textHeight or 10.0),
                    "ang": float(it.textAngle or 0.0),
                    "align": int(getattr(it, "textAlignment", 0) or 0),
                })
            elif lvl in (NIVEL_TEXTO_CORTE_DEST, NIVEL_COTA_CORTE):
                txts_216.append({
                    "pos": pos,
                    "lvl": lvl,
                    "txt": s,
                    "x": float(it.x1),
                    "y": float(it.y1),
                    "h": float(it.textHeight or 10.0),
                    "ang": float(it.textAngle or 0.0),
                    "align": int(getattr(it, "textAlignment", 0) or 0),
                })
        elif lvl == 18 and t == TQSDwg.DWGTYPE_LINE:
            l18.append({
                "pos": pos, "lvl": lvl,
                "color": int(getattr(it, "color", -1)),
                "style": int(getattr(it, "style", 0)),
                "seg": ((float(it.x1), float(it.y1)), (float(it.x2), float(it.y2))),
            })
        elif lvl == 30 and t == TQSDwg.DWGTYPE_POLYLINE:
            pts = [(float(x), float(y)) for x, y in it.xy]
            if len(pts) >= 2:
                p30.append({
                    "pos": pos, "lvl": lvl,
                    "color": int(getattr(it, "color", -1)),
                    "style": int(getattr(it, "style", 0)),
                    "filled": int(getattr(it, "isFilled", 0) or 0),
                    "pts": pts,
                })
        elif lvl == 88 and t == TQSDwg.DWGTYPE_POLYLINE:
            pts = [(float(x), float(y)) for x, y in it.xy]
            if len(pts) >= 3:
                p88.append({
                    "pos": pos, "lvl": lvl,
                    "color": int(getattr(it, "color", -1)),
                    "style": int(getattr(it, "style", 0)),
                    "filled": int(getattr(it, "isFilled", 1) or 1),
                    "pts": pts,
                })
        elif lvl in (NIVEL_HACHURA_CORTE, 60) and t == TQSDwg.DWGTYPE_POLYLINE:
            pts = [(float(x), float(y)) for x, y in it.xy]
            if len(pts) >= 3:
                p60.append({
                    "pos": pos, "lvl": lvl,
                    "color": int(getattr(it, "color", -1)),
                    "style": int(getattr(it, "style", -1)),
                    "filled": int(getattr(it, "isFilled", 1) or 1),
                    "pts": pts,
                })

    if not titulos or (not l18 and not p30):
        return []

    # Agrupa elementos de corte (l18 + p30 + p88) em componentes conexos por proximidade de bbox
    elems = []
    for item in l18:
        a, b = item["seg"]
        bb = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
        elems.append(("l18", item, bb))
    for item in p30:
        pts = item["pts"]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        elems.append(("p30", item, (min(xs), min(ys), max(xs), max(ys))))
    for item in p88:
        pts = item["pts"]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        elems.append(("p88", item, (min(xs), min(ys), max(xs), max(ys))))

    n_e = len(elems)
    parent = list(range(n_e))

    def _find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a, b):
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[ra] = rb

    tol_comp = 25.0
    for i in range(n_e):
        b1 = elems[i][2]
        for j in range(i + 1, n_e):
            b2 = elems[j][2]
            if b1[2] + tol_comp >= b2[0] and b2[2] + tol_comp >= b1[0] and b1[3] + tol_comp >= b2[1] and b2[3] + tol_comp >= b1[1]:
                _union(i, j)

    comps = {}
    for i in range(n_e):
        r = _find(i)
        comps.setdefault(r, []).append(elems[i])

    # Associa cada titulo 'Corte X-X' ao componente conexo mais proximo que contenha lvl 88/18
    cortes = []
    usados = set()
    for tit in titulos:
        tx, ty = tit["x"], tit["y"]
        melhor_r = None
        menor_d = float("inf")
        for r, itens in comps.items():
            if r in usados:
                continue
            tem_geom = any(k in ("l18", "p30") for k, _, _ in itens)
            if not tem_geom:
                continue
            x0 = min(b[0] for _, _, b in itens)
            y0 = min(b[1] for _, _, b in itens)
            x1 = max(b[2] for _, _, b in itens)
            y1 = max(b[3] for _, _, b in itens)
            dx = max(0.0, max(x0 - tx, tx - x1))
            dy = max(0.0, max(y0 - ty, ty - y1))
            d = math.hypot(dx, dy)
            if d < menor_d and d <= 600.0:
                menor_d = d
                melhor_r = r

        if melhor_r is None:
            continue
        usados.add(melhor_r)
        itens = comps[melhor_r]
        x0 = min(b[0] for _, _, b in itens)
        y0 = min(b[1] for _, _, b in itens)
        x1 = max(b[2] for _, _, b in itens)
        y1 = max(b[3] for _, _, b in itens)

        c_l18_meta = [obj for k, obj, _ in itens if k == "l18"]
        c_p30_meta = [obj for k, obj, _ in itens if k == "p30"]
        c_p88_meta = [obj for k, obj, _ in itens if k == "p88"]
        c_p60_meta = [
            item for item in p60
            if item["pts"] and (x0 - 30.0) <= item["pts"][0][0] <= (x1 + 30.0) and (y0 - 30.0) <= item["pts"][0][1] <= (y1 + 30.0)
        ]
        c_l18 = [item["seg"] for item in c_l18_meta]
        c_p30 = [item["pts"] for item in c_p30_meta]
        c_p88 = [item["pts"] for item in c_p88_meta]
        c_p60 = [item["pts"] for item in c_p60_meta]
        c_219 = [
            t_it for t_it in txts_219
            if (x0 - 80.0) <= t_it["x"] <= (x1 + 80.0) and (y0 - 80.0) <= t_it["y"] <= (y1 + 80.0)
        ]
        c_216 = [
            t_it for t_it in txts_216
            if (x0 - 160.0) <= t_it["x"] <= (x1 + 160.0) and (y0 - 160.0) <= t_it["y"] <= (y1 + 160.0)
        ]

        cortes.append({
            "titulo": tit,
            "bbox": (x0, y0, x1, y1),
            "l18": c_l18,
            "p30": c_p30,
            "p88": c_p88,
            "p60": c_p60,
            "l18_meta": c_l18_meta,
            "p30_meta": c_p30_meta,
            "p88_meta": c_p88_meta,
            "p60_meta": c_p60_meta,
            "txts_219": c_219,
            "txts_216": c_216,
        })

    return cortes


# ==============================================================================
# EXECUCAO DAS 5 ACOES EM CADA CORTE
# ==============================================================================
def _desenhar_cotaz(dwg, x_tip, y_tip, ang_deg, escala, texto_nivel, geom_cotaz):
    """Desenha o bloco catalogado $COTAZ (tip em x_tip, y_tip) rotacionado em ang_deg."""
    linhas, polilinhas, txt_pos = geom_cotaz
    rad = math.radians(ang_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def _tr(lx, ly):
        sx, sy = lx * escala, ly * escala
        return (x_tip + sx * ca - sy * sa, y_tip + sx * sa + sy * ca)

    dwg.draw.level = NIVEL_COTA_CORTE
    dwg.draw.color = -1
    dwg.draw.style = 0

    for x1, y1, x2, y2 in linhas:
        p1 = _tr(x1, y1)
        p2 = _tr(x2, y2)
        dwg.draw.Line(p1[0], p1[1], p2[0], p2[1])

    for pts, fl in polilinhas:
        dwg.draw.PolyStart()
        for px, py in pts:
            wp = _tr(px, py)
            dwg.draw.PolyEnterPoint(wp[0], wp[1])
        if fl:
            dwg.draw.PolylineFilled()
        else:
            dwg.draw.Polyline()

    tx, ty = _tr(txt_pos[0], txt_pos[1])
    h_txt = max(8.0, float(txt_pos[2]) * escala)
    dwg.draw.Text(tx, ty, h_txt, ang_deg, texto_nivel)


def _agrupar_valores(vals, tol=1.5):
    """Agrupa valores numericos proximos (<= tol) retornando representantes ordenados."""
    if not vals:
        return []
    s = sorted(vals)
    grupos = [[s[0]]]
    for v in s[1:]:
        if abs(v - grupos[-1][-1]) <= tol:
            grupos[-1].append(v)
        else:
            grupos.append([v])
    return [sum(g) / float(len(g)) for g in grupos]


TODAS_ACOES_CORTE = (
    "espelhar",
    "pintar",
    "textos_216",
    "base_cotaz",
    "cotas_vert",
    "nome_pav",
)


def executar_acoes_corte(dwg, tqsjan=None, caminho_dwg="", acoes=None):
    """
    Aplica as acoes selecionadas de corte em todos os cortes encontrados no DWG:
      - "espelhar"   : Espelhar verticalmente cortes de cabeca para baixo (alinhado aos pilares)
      - "pintar"     : Pintar areas internas azuis com Nivel 89 (Pena Cinza)
      - "textos_216" : Converter textos do corte (Nivel 219 -> Nivel 216) por cima da pintura
      - "base_cotaz" : Linha de base dos pilares (Nivel 18) + bloco $COTAZ (.DAT)
      - "cotas_vert" : Cotagem vertical de obra (Nivel 221) via cotas.modo_corte
      - "nome_pav"   : Nome do pavimento (.DAT) no canto superior direito (Nivel 216)
    Se acoes=None, executa todas as 6 acoes.
    Retorna dicionario com resumo das quantidades aplicadas.
    """
    acoes_set = set(TODAS_ACOES_CORTE) if acoes is None else set(acoes)
    if not acoes_set:
        return {
            "cortes": 0, "rotacionados": 0, "hachuras_60": 0,
            "textos_216": 0, "cotaz": 0, "cotas_vert": 0, "nomes_pav": 0,
        }
    try:
        TQSUtil.LoadDll("IPOCOT.DLL")
    except Exception:
        pass

    cortes = _detectar_cortes(dwg)
    resumo = {
        "cortes": len(cortes),
        "rotacionados": 0,
        "hachuras_60": 0,
        "textos_216": 0,
        "cotaz": 0,
        "cotas_vert": 0,
        "nomes_pav": 0,
    }
    if not cortes:
        return resumo

    nome_pav, cota_m = _obter_info_pavimento(dwg, tqsjan=tqsjan, caminho_dwg=caminho_dwg)
    texto_nivel = _formatar_cota_nivel(cota_m)
    texto_pav = (nome_pav or "").strip().upper()
    geom_cotaz = _ler_geometria_cotaz()

    try:
        escala = float(dwg.settings.scale or 50.0)
        if escala <= 0:
            escala = 50.0
    except Exception:
        escala = 50.0

    # Configura estilo de cotas para o Nivel 221 (nivel oficial de cotagem do TQS em tudo)
    try:
        import cotas_helper
        cotas_helper.configurar_estilo_cotas(dwg, nivel=NIVEL_COTA_CORTE, arredondar_5=False)
    except Exception:
        try:
            dwg.dim.idmniv = NIVEL_COTA_CORTE
            dwg.dim.idmnic = NIVEL_COTA_CORTE
            dwg.dim.idmnil = NIVEL_COTA_CORTE
            dwg.dim.idmnib = NIVEL_COTA_CORTE
            dwg.dim.dimtxt = 0.20
            dwg.dim.dimblk = "TICK"
            dwg.dim.idmar5 = 0
        except Exception:
            pass

    for corte in cortes:
        tit = corte["titulo"]
        ox, oy = tit["x"], tit["y"]
        ang_deg = float(tit["ang"]) % 360.0

        # Garante que +v aponte SEMPRE dos pilares (lvl 18) para a laje amarela (lvl 88)
        rad = math.radians(ang_deg)
        ca, sa = math.cos(rad), math.sin(rad)

        def _to_loc(x, y, _ca=ca, _sa=sa):
            dx, dy = x - ox, y - oy
            return (dx * _ca + dy * _sa, -dx * _sa + dy * _ca)

        if corte["p88"] and corte["l18"]:
            v88 = [
                _to_loc(p[0], p[1])[1]
                for poly in corte["p88"] for p in poly
            ]
            v18 = [
                _to_loc(p[0], p[1])[1]
                for seg in corte["l18"] for p in seg
            ]
            if v88 and v18 and (sum(v88) / len(v88)) < (sum(v18) / len(v18)):
                ang_deg = (ang_deg + 180.0) % 360.0
                rad = math.radians(ang_deg)
                ca, sa = math.cos(rad), math.sin(rad)

        # ----------------------------------------------------------------------
        # 0. CORTE DE CABECA PARA BAIXO -> ESPELHAMENTO VERTICAL NO PROPRIO EIXO DO CORTE
        # ----------------------------------------------------------------------
        # Quando cos(ang_deg) < -0.05, a laje esta abaixo dos pilares (ex: Corte B-B em 180°).
        # Espelhar apenas no eixo perpendicular ao corte (mantendo a coordenada ao longo do corte)
        # coloca a laje para cima e os textos em pe, mantendo cada pilar alinhado (igualado)
        # com o respectivo pilar na planta de formas!
        espelhou_este_corte = False
        if ("espelhar" in acoes_set) and math.cos(math.radians(ang_deg)) < -0.05:
            espelhou_este_corte = True
            bx0, by0, bx1, by1 = corte["bbox"]
            cx_r, cy_r = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
            ang_up = (ang_deg + 180.0) % 360.0
            rad_u = math.radians(ang_up)
            cu, su = math.cos(rad_u), math.sin(rad_u)

            def _espelhar_v(px, py):
                """Espelha (px, py) em relacao a reta que passa em (cx_r, cy_r) com direcao (cu, su)."""
                dx = px - cx_r
                dy = py - cy_r
                v_perp = -dx * su + dy * cu
                return (px + 2.0 * v_perp * su, py - 2.0 * v_perp * cu)

            # Redesenha secao amarela (lvl 88), contornos azuis (lvl 18/30) e eventuais hachuras espelhados
            novas_p88 = []
            for item in corte["p88_meta"]:
                try:
                    dwg.edit.Erase(item["pos"])
                except Exception:
                    pass
                rpts = [_espelhar_v(p[0], p[1]) for p in item["pts"]]
                dwg.draw.level = item["lvl"]
                dwg.draw.color = item["color"]
                dwg.draw.style = item["style"]
                dwg.draw.PolyStart()
                for wx, wy in rpts:
                    dwg.draw.PolyEnterPoint(wx, wy)
                if item["filled"]:
                    dwg.draw.PolylineFilled()
                else:
                    dwg.draw.Polyline()
                novas_p88.append(rpts)
            corte["p88"] = novas_p88

            novas_l18 = []
            for item in corte["l18_meta"]:
                try:
                    dwg.edit.Erase(item["pos"])
                except Exception:
                    pass
                ra = _espelhar_v(item["seg"][0][0], item["seg"][0][1])
                rb = _espelhar_v(item["seg"][1][0], item["seg"][1][1])
                dwg.draw.level = item["lvl"]
                dwg.draw.color = item["color"]
                dwg.draw.style = item["style"]
                dwg.draw.Line(ra[0], ra[1], rb[0], rb[1])
                novas_l18.append((ra, rb))
            corte["l18"] = novas_l18

            novas_p30 = []
            for item in corte["p30_meta"]:
                try:
                    dwg.edit.Erase(item["pos"])
                except Exception:
                    pass
                rpts = [_espelhar_v(p[0], p[1]) for p in item["pts"]]
                dwg.draw.level = item["lvl"]
                dwg.draw.color = item["color"]
                dwg.draw.style = item["style"]
                dwg.draw.PolyStart()
                for wx, wy in rpts:
                    dwg.draw.PolyEnterPoint(wx, wy)
                if item["filled"]:
                    dwg.draw.PolylineFilled()
                else:
                    dwg.draw.Polyline()
                novas_p30.append(rpts)
            corte["p30"] = novas_p30

            novas_p60 = []
            for item in corte["p60_meta"]:
                try:
                    dwg.edit.Erase(item["pos"])
                except Exception:
                    pass
                rpts = [_espelhar_v(p[0], p[1]) for p in item["pts"]]
                dwg.draw.level = item["lvl"]
                dwg.draw.color = item["color"]
                dwg.draw.style = item["style"]
                dwg.draw.PolyStart()
                for wx, wy in rpts:
                    dwg.draw.PolyEnterPoint(wx, wy)
                dwg.draw.PolylineFilled()
                novas_p60.append(rpts)
            corte["p60"] = novas_p60

            def _espelhar_texto(t_it):
                """Espelha a posicao do texto preservando exatamente seu alinhamento ao longo do corte."""
                mx, my = _espelhar_v(t_it["x"], t_it["y"])
                ang_t = float(t_it.get("ang", 0.0)) % 360.0
                if math.cos(math.radians(ang_t)) < -0.05:
                    # Texto estava de cabeca para baixo (ancora no topo-direito):
                    # desloca -W ao longo de (cu, su) para que a nova ancora em pe fique no canto inf-esquerdo
                    ht = float(t_it.get("h", 10.0) or 10.0)
                    w_txt = len(str(t_it.get("txt", ""))) * ht * 0.72
                    mx -= w_txt * cu
                    my -= w_txt * su
                    ang_t = (ang_t + 180.0) % 360.0
                t_it["x"] = mx
                t_it["y"] = my
                t_it["ang"] = ang_t

            # Atualiza coordenadas/angulo dos textos 219 (serao apagados e redesenhados no Nivel 216 na etapa 2)
            for t_it in corte["txts_219"]:
                _espelhar_texto(t_it)

            # Tambem espelha os textos que JA estavam no Nivel 216 (caso o corte ja tivesse sido processado antes)
            novos_txts_216 = []
            for t_it in corte["txts_216"]:
                tx_up = t_it["txt"].strip().upper()
                lvl_t = t_it.get("lvl", NIVEL_TEXTO_CORTE_DEST)
                if lvl_t == NIVEL_TEXTO_CORTE_DEST:
                    # Nome do pavimento antigo de cabeca para baixo -> apaga para recriar em pe no topo direito
                    if texto_pav and tx_up == texto_pav:
                        try:
                            dwg.edit.Erase(t_it["pos"])
                        except Exception:
                            pass
                        continue
                    # Nomes de elementos (P, V, L...) ja em 216 -> espelha e envia para redesenho na etapa 2
                    _espelhar_texto(t_it)
                    corte["txts_219"].append(t_it)
                else:
                    # Textos de cota / $COTAZ antigos em 221 -> limpa se for +X.XX de cabeca para baixo
                    if (tx_up == texto_nivel.upper() or ((tx_up.startswith("+") or tx_up.startswith("-")) and "." in tx_up)) and math.cos(math.radians(t_it.get("ang", 0.0))) < -0.05:
                        try:
                            dwg.edit.Erase(t_it["pos"])
                        except Exception:
                            pass
                        continue
                    novos_txts_216.append(t_it)
            corte["txts_216"] = novos_txts_216

            # Novo angulo do corte (em pe!) e reposicionamento do titulo 'Corte X-X' abaixo da base a esquerda
            ang_deg = ang_up
            rad = rad_u
            ca, sa = cu, su

            pts_rot = [p for seg in corte["l18"] for p in seg] + [p for poly in corte["p88"] for p in poly]
            if pts_rot:
                u_rot_min = min((p[0] - cx_r) * ca + (p[1] - cy_r) * sa for p in pts_rot)
                v_rot_min = min(-(p[0] - cx_r) * sa + (p[1] - cy_r) * ca for p in pts_rot)
                ox_n = cx_r + u_rot_min * ca - (v_rot_min - 40.0) * sa
                oy_n = cy_r + u_rot_min * sa + (v_rot_min - 40.0) * ca
            else:
                ox_n, oy_n = _espelhar_v(ox, oy)

            try:
                dwg.edit.Erase(tit["pos"])
            except Exception:
                pass
            dwg.draw.level = tit["lvl"]
            dwg.draw.color = tit["color"]
            dwg.draw.style = 0
            try:
                dwg.draw.textAlignment = tit.get("align", 0)
            except Exception:
                pass
            dwg.draw.Text(ox_n, oy_n, tit["h"], ang_deg, tit["texto"])
            try:
                dwg.draw.textAlignment = 0
            except Exception:
                pass

            ox, oy = ox_n, oy_n
            tit["x"], tit["y"], tit["ang"] = ox, oy, ang_deg
            resumo["rotacionados"] += 1

        def to_loc(x, y):
            dx, dy = x - ox, y - oy
            return (dx * ca + dy * sa, -dx * sa + dy * ca)

        def to_world(u, v):
            return (ox + u * ca - v * sa, oy + u * sa + v * ca)

        # ----------------------------------------------------------------------
        # 1. PINTAR CORTE (NIVEL 89 'PENA CINZA' - CINZA CLARO NA IMPRESSAO E CINZA NA TELA)
        # ----------------------------------------------------------------------
        p88_loc = [[to_loc(p[0], p[1]) for p in poly] for poly in corte["p88"]]
        p60_loc = [[to_loc(p[0], p[1]) for p in poly] for poly in corte["p60"]]

        # Calcula limites iniciais ignorando eventual linha de base longa ja criada em execucao anterior
        raw_l18_loc = [(to_loc(a[0], a[1]), to_loc(b[0], b[1])) for a, b in corte["l18"]]
        raw_p30_loc = [[to_loc(p[0], p[1]) for p in poly] for poly in corte["p30"]]
        pts_ref_p88 = [p for poly in p88_loc for p in poly] or [p for poly in raw_p30_loc for p in poly]
        u_span_ref = (
            (max(p[0] for p in pts_ref_p88) - min(p[0] for p in pts_ref_p88))
            if pts_ref_p88 else 0.0
        )
        v_min_ref = min(
            [p[1] for seg in raw_l18_loc for p in seg] + [p[1] for p in pts_ref_p88]
        ) if (raw_l18_loc or pts_ref_p88) else 0.0

        segs_loc = []
        ja_tem_linha_base = False
        for al, bl in raw_l18_loc:
            du = abs(bl[0] - al[0])
            dv = abs(bl[1] - al[1])
            vm = 0.5 * (al[1] + bl[1])
            # Detecta linha de base continua criada pelo plugin (passa alem do corte na base dos pilares)
            if u_span_ref > 50.0 and dv <= 1.0 and abs(vm - v_min_ref) <= 2.0 and du >= (u_span_ref + 20.0):
                ja_tem_linha_base = True
                continue
            segs_loc.append((al, bl))
        for pts_l in raw_p30_loc:
            for k in range(len(pts_l) - 1):
                segs_loc.append((pts_l[k], pts_l[k + 1]))

        # Inclui tambem as arestas de contorno de p88 no grafo planar para que regioes azuis
        # encostadas na laje/viga amarela (ex: vigas invertidas em vista) fechem perfeitamente
        # sem vazar para dentro de p88.
        segs_grafo = list(segs_loc)
        for pts_88 in p88_loc:
            for k in range(len(pts_88) - 1):
                segs_grafo.append((pts_88[k], pts_88[k + 1]))
            if len(pts_88) >= 3 and math.hypot(pts_88[0][0] - pts_88[-1][0], pts_88[0][1] - pts_88[-1][1]) > 0.05:
                segs_grafo.append((pts_88[-1], pts_88[0]))

        faces = _extrair_regioes_fechadas(segs_grafo, tol=0.05)
        dwg.draw.level = NIVEL_HACHURA_CORTE
        dwg.draw.color = COR_CINZA_TELA
        dwg.draw.style = -1

        faces_azuis_loc = []
        for _area, cyc_loc in faces:
            pt_in = _ponto_interno_poligono(cyc_loc)
            # Nao pinta por cima da secao amarela (lvl 88)
            em_88 = any(_ponto_no_poligono(pt_in[0], pt_in[1], p8) for p8 in p88_loc)
            if em_88:
                continue
            faces_azuis_loc.append(cyc_loc)
            if "pintar" not in acoes_set:
                continue
            # Nao duplica pintura ja existente
            em_60 = any(_ponto_no_poligono(pt_in[0], pt_in[1], p6) for p6 in p60_loc)
            if em_60:
                continue

            pts_w = [to_world(u, v) for u, v in cyc_loc]
            dwg.draw.PolyStart()
            for wx, wy in pts_w:
                dwg.draw.PolyEnterPoint(wx, wy)
            dwg.draw.PolyEnterPoint(pts_w[0][0], pts_w[0][1])
            dwg.draw.PolylineFilled()
            resumo["hachuras_60"] += 1

        # ----------------------------------------------------------------------
        # 2. TROCAR OS NIVEIS DOS TEXTOS DO CORTE (219 -> 216) POR CIMA DA PINTURA
        # ----------------------------------------------------------------------
        if ("textos_216" in acoes_set) or espelhou_este_corte:
            converter_para_216 = ("textos_216" in acoes_set)
            dwg.draw.color = -1
            dwg.draw.style = -1
            for t_it in corte["txts_219"]:
                lvl_dest = NIVEL_TEXTO_CORTE_DEST if converter_para_216 else int(t_it.get("lvl", NIVEL_TEXTO_CORTE_ORIG))
                dwg.draw.level = lvl_dest
                try:
                    dwg.edit.Erase(t_it["pos"])
                    try:
                        dwg.draw.textAlignment = t_it.get("align", 0)
                    except Exception:
                        pass
                    dwg.draw.Text(t_it["x"], t_it["y"], t_it["h"], t_it["ang"], t_it["txt"])
                    if converter_para_216:
                        resumo["textos_216"] += 1
                except Exception:
                    if converter_para_216:
                        try:
                            dwg.edit.ModifyLevel(t_it["pos"], NIVEL_TEXTO_CORTE_DEST)
                            dwg.edit.ModifyColor(t_it["pos"], -1)
                            resumo["textos_216"] += 1
                        except Exception:
                            pass
            try:
                dwg.draw.textAlignment = 0
            except Exception:
                pass

        # Coordenadas chave da laje/vigas no referencial local (u, v)
        all_pts_loc = [p for seg in segs_loc for p in seg] + [p for poly in p88_loc for p in poly]
        if not all_pts_loc:
            continue
        u_min = min(p[0] for p in all_pts_loc)
        u_max = max(p[0] for p in all_pts_loc)
        v_min_all = min(p[1] for p in all_pts_loc)
        v_max_all = max(p[1] for p in all_pts_loc)

        # Identifica topo da laje (v_laje_sup), fundo da laje (v_laje_inf) e trechos de fundo de viga
        peso_v_p30 = {}
        for poly in corte["p30"]:
            pts_l = [to_loc(p[0], p[1]) for p in poly]
            for k in range(len(pts_l) - 1):
                du = abs(pts_l[k + 1][0] - pts_l[k][0])
                dv = abs(pts_l[k + 1][1] - pts_l[k][1])
                if du >= 15.0 and dv <= 1.0:
                    kv = round(0.5 * (pts_l[k][1] + pts_l[k + 1][1]), 1)
                    peso_v_p30[kv] = peso_v_p30.get(kv, 0.0) + du

        spans_v_l18 = {}
        peso_v_l18 = {}
        for a, b in corte["l18"]:
            al, bl = to_loc(a[0], a[1]), to_loc(b[0], b[1])
            du = abs(bl[0] - al[0])
            dv = abs(bl[1] - al[1])
            if du >= 15.0 and dv <= 1.0:
                kv = round(0.5 * (al[1] + bl[1]), 1)
                peso_v_l18[kv] = peso_v_l18.get(kv, 0.0) + du
                spans_v_l18.setdefault(kv, []).append((min(al[0], bl[0]), max(al[0], bl[0])))

        if peso_v_p30:
            ordenados_p30 = sorted(peso_v_p30.items(), key=lambda x: x[1], reverse=True)
            v_dom = [ordenados_p30[0][0]]
            for v_c, _w in ordenados_p30[1:]:
                if abs(v_c - v_dom[0]) >= 5.0 and abs(v_c - v_dom[0]) <= 60.0:
                    v_dom.append(v_c)
                    break
            v_laje_sup = max(v_dom)
            v_laje_inf = min(v_dom) if len(v_dom) > 1 else (v_laje_sup - 12.0)
        else:
            v_laje_sup = v_max_all
            v_laje_inf = v_max_all - 12.0

        # Niveis distintos de fundo de vigas abaixo da laje (ex: 210, 225 cm a partir da base)
        v_vigas_cands = [
            v_c for v_c, w_c in peso_v_l18.items()
            if (v_min_all + 25.0) < v_c < (v_laje_inf - 3.0) and w_c >= 30.0
        ]
        v_vigas_uniq = _agrupar_valores(v_vigas_cands, tol=2.0)

        txts_existentes_216 = [t_it["txt"].strip().upper() for t_it in corte["txts_216"]]

        # ----------------------------------------------------------------------
        # 3. LINHA NA BASE DOS PILARES (NIVEL 18) + BLOCO $COTAZ ENCOSTADO NELA
        # ----------------------------------------------------------------------
        v_base = v_min_all
        folga_esq = max(125.0, 2.5 * escala)
        folga_dir = max(95.0, 1.9 * escala)
        if "base_cotaz" in acoes_set:
            if not ja_tem_linha_base:
                pb1 = to_world(u_min - folga_esq, v_base)
                pb2 = to_world(u_max + folga_dir, v_base)
                dwg.draw.level = 18
                dwg.draw.color = -1
                dwg.draw.style = -1
                dwg.draw.Line(pb1[0], pb1[1], pb2[0], pb2[1])

            ja_tem_cotaz = any(
                texto_nivel.upper() == tx or ((tx.startswith("+") or tx.startswith("-")) and "." in tx)
                for tx in txts_existentes_216
            )
            if not ja_tem_cotaz:
                # Ponta inferior do $COTAZ encostada diretamente na linha de base (v = v_base),
                # na extensao esquerda fora dos pilares (sem colidir com P/V/cotas).
                u_tip_cz = u_min - max(25.0, 0.50 * escala)
                wx_cz, wy_cz = to_world(u_tip_cz, v_base)
                _desenhar_cotaz(dwg, wx_cz, wy_cz, ang_deg, escala, texto_nivel, geom_cotaz)
                resumo["cotaz"] += 1

        # ----------------------------------------------------------------------
        # 4. COTAR NA VERTICAL VIA MODULO DEDICADO (cotas.modo_corte - VISAO DE OBRA)
        # ----------------------------------------------------------------------
        if "cotas_vert" in acoes_set:
            from cotas.modo_corte import cotar_corte_vertical

            txts_exist_loc = []
            txts_obs_loc = []
            for t_it in corte["txts_216"]:
                ut, vt = to_loc(t_it["x"], t_it["y"])
                txts_exist_loc.append({"txt": t_it["txt"], "u": ut, "v": vt})
                ht = float(t_it.get("h", 10.0) or 10.0)
                lt = max(ht, len(str(t_it.get("txt", ""))) * ht * 0.90)
                txts_obs_loc.append((ut - 0.35 * lt - 4.0, vt - 4.0, ut + lt + 4.0, vt + ht + 4.0))

            for t_it in corte["txts_219"]:
                ut, vt = to_loc(t_it["x"], t_it["y"])
                ht = float(t_it.get("h", 10.0) or 10.0)
                lt = max(ht, len(str(t_it.get("txt", ""))) * ht * 0.90)
                txts_obs_loc.append((ut - 0.35 * lt - 4.0, vt - 4.0, ut + lt + 4.0, vt + ht + 4.0))

            # Reserva tambem area do $COTAZ (esquerda da base) e do nome do pavimento (topo direito)
            txts_obs_loc.append((u_min - folga_esq, v_base - 5.0, u_min - 5.0, v_base + 0.9 * escala))
            if texto_pav:
                h_pav_est = max(14.0, 0.36 * escala)
                w_pav_est = len(texto_pav) * h_pav_est * 0.95
                txts_obs_loc.append((u_max - w_pav_est - 5.0, v_laje_sup + 15.0, u_max + 10.0, max(v_laje_sup + 25.0, v_max_all + 12.0) + h_pav_est + 5.0))

            qtd_c_vert, _det_vert = cotar_corte_vertical(
                dwg=dwg,
                to_loc=to_loc,
                to_world=to_world,
                l18=corte["l18"],
                p30=corte["p30"],
                p88=corte["p88"],
                faces_azuis_loc=faces_azuis_loc,
                txts_existentes_loc=txts_exist_loc,
                txts_obstaculos_loc=txts_obs_loc,
                escala=escala,
                nivel_cota=NIVEL_COTA_CORTE,
            )
            resumo["cotas_vert"] += qtd_c_vert

        # ----------------------------------------------------------------------
        # 5. NOME DO PAVIMENTO NO CANTO SUPERIOR DIREITO DO CORTE
        # ----------------------------------------------------------------------
        if ("nome_pav" in acoes_set) and texto_pav and texto_pav not in txts_existentes_216:
            h_pav = max(14.0, 0.36 * escala)
            comp_est = len(texto_pav) * h_pav * 0.90
            u_pav = u_max - comp_est
            v_pav = max(v_laje_sup + 25.0, v_max_all + 12.0)
            wx_p, wy_p = to_world(u_pav, v_pav)
            dwg.draw.level = NIVEL_TEXTO_CORTE_DEST
            dwg.draw.color = -1
            dwg.draw.style = 0
            dwg.draw.Text(wx_p, wy_p, h_pav, ang_deg, texto_pav)
            resumo["nomes_pav"] += 1

    return resumo


def meucmd(eag, tqsjan):
    """Ponto de entrada chamado pelo TQS EAG / Painel Lateral (aba Cortes -> Acoes de Corte)."""
    try:
        dwg = tqsjan.dwg

        try:
            import g3_undo
            snap_antes = g3_undo.capturar_snapshot(dwg)
        except Exception:
            g3_undo = None
            snap_antes = None

        res = executar_acoes_corte(dwg, tqsjan=tqsjan)

        if g3_undo is not None and snap_antes is not None:
            try:
                g3_undo.registrar_diff(dwg, tqsjan, snap_antes, "Ações de Corte")
            except Exception:
                pass

        try:
            tqsjan.Regen()
        except Exception:
            pass

        if res["cortes"] == 0:
            eag.msg.Print("G3 Plugins [Cortes]: Nenhum corte ('Corte A-A', 'Corte B-B'...) encontrado neste desenho.")
            eag.msg.PrintStatus("Nenhum corte encontrado.")
            return

        extra_rot = (" | %d espelhado(s) p/ pe" % res["rotacionados"]) if res.get("rotacionados") else ""
        eag.msg.Print(
            "G3 Plugins [Acoes de Corte]: %d corte(s)%s | %d pintura(s) N89 (cinza) | %d texto(s) -> N216 | "
            "%d $COTAZ | %d cota(s) vert. | %d titulo(s) pav."
            % (
                res["cortes"],
                extra_rot,
                res["hachuras_60"],
                res["textos_216"],
                res["cotaz"],
                res["cotas_vert"],
                res["nomes_pav"],
            )
        )
        eag.msg.PrintStatus("Acoes de Corte concluido (%d cortes)!" % res["cortes"])

    except Exception as e:
        traceback.print_exc()
        try:
            TQSUtil.ShowException(e)
        except Exception:
            pass
