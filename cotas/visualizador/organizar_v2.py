# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - INVERTER E ORGANIZAR V2 (MOTOR UNIFICADO PARA PRE-VISUALIZACAO)
================================================================================
Logica nova, limpa e previsivel (isolada para testes na tela de pre-visualizacao
antes de substituir o botao antigo):
  1. Pilares travados (deslocamento maximo <= 2.0 cm, sem setas automaticas):
     outros elementos desviam dos pilares, evitando erros silenciosos de leitura.
  2. Vigas tratadas como bloco unico (Nome + Secao + VIGA INVERTIDA xCM) preso
     ao proprio vao livre:
       a) desliza no mesmo lado do vao sem cruzar vigas perpendiculares;
       b) espelha para a face oposta da mesma viga;
       c) empilha em 2 linhas compactas em vaos curtos;
       d) ultimo recurso: desloca apenas VIGA INVERTIDA com seta oficial DimNote.
  3. Lajes (Titulo + h= + LAJE REBAIXADA / xCM) movidas em bloco dentro do
     proprio painel, sem vazar para fora da laje.
  4. Colisao exata via fonte vetorial nativa FONTEIN.DAT + OBB rotacionado.
================================================================================
"""
import math
import re

try:
    from TQS import TQSDwg, TQSUtil
except Exception:
    TQSDwg = None
    TQSUtil = None

from .fonte_tqs import medir_texto_tqs
from ..tqs_dim import desenhar_seta_cota_oficial

MAX_DESLOC_PILAR_V2 = 2.0  # Trava rigida pedida pelo usuario: pilares nunca andam > 2 cm


# ------------------------------------------------------------------------------
# Geometria OBB / Colisao Exata (compartilhavel com o preview)
# ------------------------------------------------------------------------------
def _norm_ang_leitura(ang):
    """Normaliza angulo para leitura padrao de engenharia (-85° < ang <= 95°, ou [0..90] / (270..360))."""
    a = float(ang) % 360.0
    if 95.0 < a <= 275.0:
        a = (a - 180.0) % 360.0
    if abs(a) <= 2.0 or abs(a - 360.0) <= 2.0:
        return 0.0
    if abs(a - 90.0) <= 2.0:
        return 90.0
    return round(a, 2)


def _diff_ang_180(a1, a2):
    d = abs((float(a1) - float(a2)) % 180.0)
    return min(d, 180.0 - d)


def _criar_obb_texto(x, y, h, ang, txt, folga=1.2):
    """Cria OBB exata a partir da ancora SW (x, y) usando largura real de FONTEIN.DAT."""
    wt, _ = medir_texto_tqs(txt, h)
    wt = max(h * 0.5, wt)
    rad = math.radians(ang)
    ux, uy = math.cos(rad), math.sin(rad)
    vx, vy = -uy, ux
    cx = x + 0.5 * wt * ux + 0.5 * h * vx
    cy = y + 0.5 * wt * uy + 0.5 * h * vy
    hx = 0.5 * wt + folga
    hy = 0.5 * h + folga
    ex = abs(ux) * hx + abs(vx) * hy
    ey = abs(uy) * hx + abs(vy) * hy
    return (cx, cy, hx, hy, ux, uy, (cx - ex, cy - ey, cx + ex, cy + ey))


def _aabb_colide(a, b):
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def _obb_colide_obb(o1, o2):
    if not _aabb_colide(o1[6], o2[6]):
        return False
    c1x, c1y, h1x, h1y, u1x, u1y, _ = o1
    c2x, c2y, h2x, h2y, u2x, u2y, _ = o2
    v1x, v1y = -u1y, u1x
    v2x, v2y = -u2y, u2x
    dx, dy = c2x - c1x, c2y - c1y
    for ax, ay in ((u1x, u1y), (v1x, v1y), (u2x, u2y), (v2x, v2y)):
        if abs(dx * ax + dy * ay) > (
            h1x * abs(u1x * ax + u1y * ay) + h1y * abs(v1x * ax + v1y * ay)
            + h2x * abs(u2x * ax + u2y * ay) + h2y * abs(v2x * ax + v2y * ay)
        ):
            return False
    return True


def _seg_colide_obb(x1, y1, x2, y2, saabb, obb):
    if not _aabb_colide(saabb, obb[6]):
        return False
    cx, cy, hx, hy, ux, uy, _ = obb
    vx, vy = -uy, ux
    dx1, dy1 = x1 - cx, y1 - cy
    dx2, dy2 = x2 - cx, y2 - cy
    lx1, ly1 = dx1 * ux + dy1 * uy, dx1 * vx + dy1 * vy
    lx2, ly2 = dx2 * ux + dy2 * uy, dx2 * vx + dy2 * vy
    dlx, dly = lx2 - lx1, ly2 - ly1
    t0, t1 = 0.0, 1.0
    for p_val, q_val in ((-dlx, lx1 + hx), (dlx, hx - lx1), (-dly, ly1 + hy), (dly, hy - ly1)):
        if abs(p_val) < 1e-9:
            if q_val < 0.0:
                return False
        else:
            r = q_val / p_val
            if p_val < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def _ponto_no_poligono(px, py, pts):
    dentro = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi):
            dentro = not dentro
        j = i
    return dentro


def _poly_colide_obb(pts, paabb, obb):
    if not _aabb_colide(paabb, obb[6]):
        return False
    cx, cy, hx, hy, ux, uy, _ = obb
    if _ponto_no_poligono(cx, cy, pts):
        return True
    vx, vy = -uy, ux
    for px, py in pts:
        dx, dy = px - cx, py - cy
        if abs(dx * ux + dy * uy) <= hx and abs(dx * vx + dy * vy) <= hy:
            return True
    n = len(pts)
    for i in range(n):
        p1x, p1y = pts[i]
        p2x, p2y = pts[(i + 1) % n]
        eaabb = (min(p1x, p2x), min(p1y, p2y), max(p1x, p2x), max(p1y, p2y))
        if _seg_colide_obb(p1x, p1y, p2x, p2y, eaabb, obb):
            return True
    return False


def _parse_valor_bolinha(txt):
    if not txt:
        return None
    s = txt.strip().replace(",", ".")
    try:
        v = float(s)
        return v if abs(v) >= 0.5 else None
    except ValueError:
        return None


def _fmt_cm(val):
    va = abs(float(val))
    if abs(va - round(va)) < 1e-4:
        return str(int(round(va)))
    return ("%g" % va).replace(".", ",")


def _dist_ponto_seg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-6:
        return math.hypot(px - ax, py - ay), 0.0, ax, ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    qx, qy = ax + t * dx, ay + t * dy
    return math.hypot(px - qx, py - qy), t, qx, qy


# ------------------------------------------------------------------------------
# Extracao Read-Only + Motor Unificado V2
# ------------------------------------------------------------------------------
def calcular_organizacao_v2(dwg):
    """
    Le o DWG sem modificar nenhuma entidade e calcula o plano completo de
    Inverter e Organizar V2:
      - pilares travados em <= 2.0 cm (nunca arremessados para longe)
      - vigas agrupadas em blocos (Nome + Secao + VIGA INVERTIDA xCM) dentro do proprio vao
      - lajes agrupadas em blocos (Titulo + h= + LAJE REBAIXADA / xCM) dentro do proprio painel
    Retorna dict serializavel em JSON pronto para o pre-visualizador interativo e para aplicar no DWG.
    """
    if TQSDwg is None or dwg is None:
        return {"ok": False, "itens": [], "apagar_addrs": [], "setas": [], "bolinhas_restantes": [], "n_alterados": 0}

    pilares = []          # [(pts, aabb, cx, cy)]
    vigas_segs = []       # [(x1, y1, x2, y2, aabb, ang, comp)]
    cortes_segs = []      # [(x1, y1, x2, y2, aabb)]
    circulos_11_13 = []   # [{addr, xc, yc, r, nivel}]
    textos_raw = []       # [{addr, x, y, h, ang, txt, nivel, cat}]
    xs_pl, ys_pl = [], []

    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if dwg.iterator.inBlock != 0:
            continue
        nivel = int(dwg.iterator.level)
        addr = int(dwg.iterator.GetElementReadPosition())

        if tipo == TQSDwg.DWGTYPE_CIRCLE and nivel in (11, 13):
            r_c = float(getattr(dwg.iterator, "radius", 0.0) or 0.0)
            if 2.0 <= r_c <= 80.0:
                circulos_11_13.append({
                    "addr": addr,
                    "xc": float(dwg.iterator.xc),
                    "yc": float(dwg.iterator.yc),
                    "r": r_c,
                    "nivel": nivel,
                })
        elif tipo == TQSDwg.DWGTYPE_TEXT and nivel in (8, 9, 10, 11, 12, 13, 216, 226):
            txt = (dwg.iterator.text or "").strip()
            if not txt:
                continue
            h_t = float(dwg.iterator.textHeight or 12.0)
            if h_t < 2.0:
                continue
            cat = "P" if nivel in (9, 12) else ("V" if nivel in (8, 11) else ("L" if nivel in (10, 13) else "O"))
            textos_raw.append({
                "addr": addr,
                "x": float(dwg.iterator.x1),
                "y": float(dwg.iterator.y1),
                "h": h_t,
                "ang": float(dwg.iterator.textAngle or 0.0),
                "txt": txt,
                "nivel": nivel,
                "cat": cat,
            })
        elif tipo == TQSDwg.DWGTYPE_LINE:
            x1, y1 = float(dwg.iterator.x1), float(dwg.iterator.y1)
            x2, y2 = float(dwg.iterator.x2), float(dwg.iterator.y2)
            comp = math.hypot(x2 - x1, y2 - y1)
            if nivel == 205 and comp >= 10.0:
                cortes_segs.append((x1, y1, x2, y2, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))))
            elif nivel in (1, 2, 3, 201) and comp >= 4.0:
                ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
                vigas_segs.append((x1, y1, x2, y2, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), ang, comp))
                xs_pl.extend((x1, x2))
                ys_pl.extend((y1, y2))
        elif tipo == TQSDwg.DWGTYPE_POLYLINE and nivel in (1, 2, 3, 4, 201, 244):
            npts = dwg.iterator.xySize
            if npts < 2:
                continue
            pts = [(float(p[0]), float(p[1])) for p in (dwg.iterator.GetPolylinePt(i) for i in range(npts))]
            eh_pilar = False
            if nivel in (4, 244):
                eh_pilar = True
            elif nivel in (2, 3) and npts >= 4:
                pxs = [p[0] for p in pts]
                pys = [p[1] for p in pts]
                fechado = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1.0
                if fechado and (max(pxs) - min(pxs)) <= 160.0 and (max(pys) - min(pys)) <= 160.0:
                    eh_pilar = True
            if eh_pilar:
                pxs = [p[0] for p in pts]
                pys = [p[1] for p in pts]
                paabb = (min(pxs), min(pys), max(pxs), max(pys))
                pilares.append((pts, paabb, 0.5 * (paabb[0] + paabb[2]), 0.5 * (paabb[1] + paabb[3])))
                xs_pl.extend(pxs)
                ys_pl.extend(pys)
            else:
                for k in range(npts - 1):
                    x1, y1 = pts[k]
                    x2, y2 = pts[k + 1]
                    comp = math.hypot(x2 - x1, y2 - y1)
                    if comp >= 4.0:
                        ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
                        vigas_segs.append((x1, y1, x2, y2, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), ang, comp))
                        xs_pl.extend((x1, x2))
                        ys_pl.extend((y1, y2))

    # Limita a area da planta (evita textos de detalhes/cortes distantes)
    if pilares:
        pxs = [p[0] for pol, _, _, _ in pilares for p in pol]
        pys = [p[1] for pol, _, _, _ in pilares for p in pol]
        bbox = (min(pxs) - 180.0, min(pys) - 180.0, max(pxs) + 180.0, max(pys) + 180.0)
    elif xs_pl and ys_pl:
        bbox = (min(xs_pl) - 120.0, min(ys_pl) - 120.0, max(xs_pl) + 120.0, max(ys_pl) + 120.0)
    else:
        return {"ok": True, "itens": [], "apagar_addrs": [], "setas": [], "bolinhas_restantes": [], "n_alterados": 0}

    bx0, by0, bx1, by1 = bbox
    textos = [t for t in textos_raw if bx0 <= t["x"] <= bx1 and by0 <= t["y"] <= by1]
    circs = [c for c in circulos_11_13 if bx0 <= c["xc"] <= bx1 and by0 <= c["yc"] <= by1]

    # ------------------------------------------------------------------
    # 1) Emparelhar bolinhas de inversao/rebaixo (circulo + texto numerico dentro)
    # ------------------------------------------------------------------
    apagar_addrs = []
    bolinhas_usadas = set()
    addrs_txt_bolinha = set()
    bolinhas_viga = []   # [{xc, yc, r, valor, ang_orig, h_orig, circ_addr, txt_addr}]
    bolinhas_laje = []   # [{xc, yc, r, valor, h_orig, circ_addr, txt_addr}]

    for c_idx, circ in enumerate(circs):
        melhor_t = None
        melhor_d = circ["r"] * 1.45
        for t in textos:
            if t["addr"] in addrs_txt_bolinha:
                continue
            if t["nivel"] not in (11, 13):
                continue
            val = _parse_valor_bolinha(t["txt"])
            if val is None:
                continue
            obb_t = _criar_obb_texto(t["x"], t["y"], t["h"], t["ang"], t["txt"], folga=0.0)
            d = math.hypot(obb_t[0] - circ["xc"], obb_t[1] - circ["yc"])
            if d <= melhor_d:
                melhor_d = d
                melhor_t = (t, val)
        if melhor_t is None:
            continue
        t_bol, val = melhor_t
        bolinhas_usadas.add(c_idx)
        addrs_txt_bolinha.add(t_bol["addr"])
        apagar_addrs.append(circ["addr"])
        apagar_addrs.append(t_bol["addr"])
        niv_eff = circ["nivel"] if circ["nivel"] == t_bol["nivel"] else t_bol["nivel"]
        info_b = {
            "xc": circ["xc"],
            "yc": circ["yc"],
            "r": circ["r"],
            "valor": val,
            "ang": _norm_ang_leitura(t_bol["ang"]),
            "h": t_bol["h"],
            "circ_addr": circ["addr"],
            "txt_addr": t_bol["addr"],
        }
        if niv_eff == 13:
            bolinhas_laje.append(info_b)
        else:
            bolinhas_viga.append(info_b)

    bolinhas_restantes = [
        [round(c["xc"], 1), round(c["yc"], 1), round(c["r"], 1), c["nivel"]]
        for idx, c in enumerate(circs) if idx not in bolinhas_usadas
    ]

    # Textos sobreviventes (remove os numeros das bolinhas convertidas)
    itens = []
    for idx_t, t in enumerate(textos):
        if t["addr"] in addrs_txt_bolinha:
            continue
        itens.append({
            "id": len(itens),
            "addr": t["addr"],
            "novo": False,
            "x": t["x"], "y": t["y"],
            "x_orig": t["x"], "y_orig": t["y"],
            "h": t["h"],
            "ang": t["ang"], "ang_orig": t["ang"],
            "txt": t["txt"],
            "nivel": t["nivel"],
            "cat": t["cat"],
            "grupo": "",
            "papel": "",      # 'pilar_nome'|'pilar_sec'|'viga_nome'|'viga_sec'|'viga_inv'|'laje_nome'|'laje_esp'|'laje_reb'
            "alterado": False,
            "viga_info": None,
            "seta_alvo": None,
        })

    # ------------------------------------------------------------------
    # 2) Agrupar PILARES (N9 + N12) — TRAVADOS (<= 2.0 cm, prioridade maxima!)
    # ------------------------------------------------------------------
    pilar_nomes = [it for it in itens if it["nivel"] == 9]
    pilar_secs = [it for it in itens if it["nivel"] == 12]
    usados_psec = set()
    for pi, pn in enumerate(pilar_nomes):
        grp = "pilar_%d" % (pi + 1)
        pn["grupo"] = grp
        pn["papel"] = "pilar_nome"
        obb_n = _criar_obb_texto(pn["x"], pn["y"], pn["h"], pn["ang"], pn["txt"], folga=0.0)
        melhor_s = None
        melhor_ds = 60.0
        for ps in pilar_secs:
            if ps["id"] in usados_psec:
                continue
            obb_s = _criar_obb_texto(ps["x"], ps["y"], ps["h"], ps["ang"], ps["txt"], folga=0.0)
            d = math.hypot(obb_s[0] - obb_n[0], obb_s[1] - obb_n[1])
            if d < melhor_ds:
                melhor_ds = d
                melhor_s = ps
        if melhor_s is not None:
            melhor_s["grupo"] = grp
            melhor_s["papel"] = "pilar_sec"
            usados_psec.add(melhor_s["id"])
    for ps in pilar_secs:
        if ps["id"] not in usados_psec:
            ps["grupo"] = "pilar_s_%d" % ps["id"]
            ps["papel"] = "pilar_sec"

    # ------------------------------------------------------------------
    # 3) Funcao auxiliar: encontrar viga fisica (par de faces paralelas) para um ponto+angulo
    # ------------------------------------------------------------------
    def _achar_viga_fisica(px, py, ang_ref):
        """
        Encontra a face de viga mais proxima de (px, py) paralela a ang_ref,
        sua face oposta (largura da viga bw) e o vao livre [u_min, u_max] sem cruzar vigas perpendiculares.
        """
        melhor = None
        melhor_d = 55.0
        for x1, y1, x2, y2, _aabb, s_ang, comp in vigas_segs:
            if comp < 18.0:
                continue
            if _diff_ang_180(s_ang, ang_ref) > 10.0:
                continue
            d, _t, qx, qy = _dist_ponto_seg(px, py, x1, y1, x2, y2)
            if d < melhor_d:
                melhor_d = d
                melhor = (x1, y1, x2, y2, s_ang, comp, qx, qy)
        if melhor is None:
            return None

        x1, y1, x2, y2, s_ang, _comp, qx, qy = melhor
        ang_l = _norm_ang_leitura(s_ang)
        rad = math.radians(ang_l)
        ux, uy = math.cos(rad), math.sin(rad)
        nx, ny = -uy, ux  # perpendicular 'para cima' da leitura

        v_face = qx * nx + qy * ny
        u_ref = px * ux + py * uy
        v_pt = px * nx + py * ny
        lado_atual = 1.0 if v_pt >= v_face else -1.0

        # Procura segmentos colineares desta mesma face para descobrir o comprimento real do vao
        us_face = [x1 * ux + y1 * uy, x2 * ux + y2 * uy]
        v_oposta = None
        best_dv_op = 45.0
        for ax, ay, bx, by, _ab, a2, c2 in vigas_segs:
            if c2 < 12.0 or _diff_ang_180(a2, ang_l) > 8.0:
                continue
            ua, va = ax * ux + ay * uy, ax * nx + ay * ny
            ub, vb = bx * ux + by * uy, bx * nx + by * ny
            vm = 0.5 * (va + vb)
            u_lo, u_hi = min(ua, ub), max(ua, ub)
            if abs(vm - v_face) <= 3.0 and u_hi >= min(us_face) - 40.0 and u_lo <= max(us_face) + 40.0:
                us_face.extend((u_lo, u_hi))
            elif u_hi >= u_ref - 40.0 and u_lo <= u_ref + 40.0:
                # Face oposta esta no sentido contrario ao lado_atual do texto (dentro do corpo da viga)
                dv = (vm - v_face) * (-lado_atual)
                if 9.0 <= dv <= best_dv_op:
                    best_dv_op = dv
                    v_oposta = vm

        bw = best_dv_op if v_oposta is not None else 15.0
        v_center = 0.5 * (v_face + v_oposta) if v_oposta is not None else (v_face - lado_atual * 7.5)

        # Delimita o vao livre [u_min_vao, u_max_vao] encontrando vigas perpendiculares / pilares que cruzam
        u_min_face, u_max_face = min(us_face), max(us_face)
        u_esq = u_min_face
        u_dir = u_max_face
        # Procura pilares ou vigas perpendiculares encostados no lado do texto (ou no eixo da viga)
        for ax, ay, bx, by, _ab, a2, c2 in vigas_segs:
            if c2 < 12.0 or _diff_ang_180(a2, ang_l) < 45.0:
                continue
            ua, va = ax * ux + ay * uy, ax * nx + ay * ny
            ub, vb = bx * ux + by * uy, bx * nx + by * ny
            vmin_s, vmax_s = min(va, vb), max(va, vb)
            # So corta o vao se a viga perpendicular invade a faixa do texto deste lado
            if vmin_s <= v_face + lado_atual * 20.0 <= vmax_s or vmin_s <= v_center <= vmax_s:
                um = 0.5 * (ua + ub)
                if u_esq < um < u_ref - 5.0:
                    u_esq = um
                elif u_ref + 5.0 < um < u_dir:
                    u_dir = um

        for _pts, paabb, pcx, pcy in pilares:
            pu = pcx * ux + pcy * uy
            pv = pcx * nx + pcy * ny
            if abs(pv - v_center) <= 32.0:
                pr = 0.5 * max(paabb[2] - paabb[0], paabb[3] - paabb[1])
                if u_esq < pu + pr < u_ref - 5.0:
                    u_esq = pu + pr
                elif u_ref + 5.0 < pu - pr < u_dir:
                    u_dir = pu - pr

        # Garante vao minimo razoavel caso a viga seja curta
        if u_dir - u_esq < 30.0:
            u_esq, u_dir = u_min_face, u_max_face

        return {
            "ang": ang_l,
            "ux": ux, "uy": uy,
            "nx": nx, "ny": ny,
            "v_face": v_face,
            "v_oposta": v_oposta if v_oposta is not None else (v_face - lado_atual * bw),
            "v_center": v_center,
            "bw": bw,
            "lado_orig": lado_atual,
            "u_min": u_esq,
            "u_max": u_dir,
            "u_ref": u_ref,
        }

    # ------------------------------------------------------------------
    # 4) Agrupar VIGAS (Nome N8 + Secao N11 + Bolinha de Inversao N11) por vao fisico
    # ------------------------------------------------------------------
    viga_nomes = [it for it in itens if it["nivel"] == 8]
    viga_secs = [it for it in itens if it["nivel"] == 11]

    # Cria novos itens de texto para cada bolinha de viga (N11)
    viga_invs = []
    for bv in bolinhas_viga:
        txt_inv = "INVERTIDA %sCM" % _fmt_cm(bv["valor"])
        novo_it = {
            "id": len(itens),
            "addr": None,
            "novo": True,
            "x": bv["xc"], "y": bv["yc"],
            "x_orig": bv["xc"], "y_orig": bv["yc"],
            "h": bv["h"],
            "ang": bv["ang"], "ang_orig": bv["ang"],
            "txt": txt_inv,
            "nivel": 11,
            "cat": "V",
            "grupo": "",
            "papel": "viga_inv",
            "alterado": True,
            "viga_info": None,
            "seta_alvo": None,
        }
        itens.append(novo_it)
        viga_invs.append(novo_it)

    # Descobre a viga fisica de cada texto de viga (N8, N11, viga_inv)
    todos_v = viga_nomes + viga_secs + viga_invs
    for it in todos_v:
        obb = _criar_obb_texto(it["x"], it["y"], it["h"], it["ang"], it["txt"], folga=0.0)
        vf = _achar_viga_fisica(obb[0], obb[1], it["ang"])
        it["viga_info"] = vf
        if it["papel"] == "":
            it["papel"] = "viga_nome" if it["nivel"] == 8 else "viga_sec"

    # Agrupa textos que pertencem ao MESMO eixo/vao de viga
    grupos_viga = []  # lista de listas de itens
    usados_v = set()

    # Semente 1: cada secao ou inversao tenta juntar com nome/secao/inversao do mesmo vao
    for it in todos_v:
        if it["id"] in usados_v:
            continue
        vf = it["viga_info"]
        grp_itens = [it]
        usados_v.add(it["id"])
        if vf is not None:
            ux, uy, nx, ny = vf["ux"], vf["uy"], vf["nx"], vf["ny"]
            v_c = vf["v_center"]
            u0_g = it["x"] * ux + it["y"] * uy
            for outro in todos_v:
                if outro["id"] in usados_v:
                    continue
                vf2 = outro["viga_info"]
                if vf2 is None:
                    continue
                if _diff_ang_180(vf["ang"], vf2["ang"]) > 8.0:
                    continue
                if abs(vf2["v_center"] - v_c) > 22.0:
                    continue
                # Mesmo vao (sem viga perpendicular no meio e distancia razoavel <= 240 cm)
                u_o = outro["x"] * ux + outro["y"] * uy
                if abs(u_o - u0_g) <= 240.0 and (vf["u_min"] - 35.0 <= u_o <= vf["u_max"] + 35.0):
                    # Evita juntar dois nomes V diferentes no mesmo bloco
                    if outro["papel"] == "viga_nome" and any(g["papel"] == "viga_nome" for g in grp_itens):
                        continue
                    grp_itens.append(outro)
                    usados_v.add(outro["id"])
        grupos_viga.append(grp_itens)

    for gi, grp_it in enumerate(grupos_viga):
        grp_nm = "viga_%d" % (gi + 1)
        for it in grp_it:
            it["grupo"] = grp_nm

    # ------------------------------------------------------------------
    # 5) Agrupar LAJES (N10 + N13 + bolinhas de rebaixo N13)
    # ------------------------------------------------------------------
    laje_nomes = [it for it in itens if it["nivel"] == 10]
    laje_esps = [it for it in itens if it["nivel"] == 13]
    grupos_laje = []
    usados_lesp = set()

    for li, ln in enumerate(laje_nomes):
        grp_nm = "laje_%d" % (li + 1)
        ln["grupo"] = grp_nm
        ln["papel"] = "laje_nome"
        grp_it = [ln]
        obb_n = _criar_obb_texto(ln["x"], ln["y"], ln["h"], ln["ang"], ln["txt"], folga=0.0)
        melhor_e = None
        melhor_de = 75.0
        for le in laje_esps:
            if le["id"] in usados_lesp:
                continue
            obb_e = _criar_obb_texto(le["x"], le["y"], le["h"], le["ang"], le["txt"], folga=0.0)
            d = math.hypot(obb_e[0] - obb_n[0], obb_e[1] - obb_n[1])
            if d < melhor_de:
                melhor_de = d
                melhor_e = le
        if melhor_e is not None:
            melhor_e["grupo"] = grp_nm
            melhor_e["papel"] = "laje_esp"
            usados_lesp.add(melhor_e["id"])
            grp_it.append(melhor_e)
        grupos_laje.append(grp_it)

    # Bolinhas de rebaixo de laje (N13) -> 'LAJE REBAIXADA' / 'xCM' associadas ao bloco da laje mais proxima
    for bl in bolinhas_laje:
        txt_l1 = "LAJE REBAIXADA"
        txt_l2 = "%sCM" % _fmt_cm(bl["valor"])
        h_r = bl["h"]
        melhor_g = None
        melhor_dg = 220.0
        for grp_it in grupos_laje:
            d = math.hypot(grp_it[0]["x"] - bl["xc"], grp_it[0]["y"] - bl["yc"])
            if d < melhor_dg:
                melhor_dg = d
                melhor_g = grp_it
        if melhor_g is not None:
            base = melhor_g[-1]
            bx_r = melhor_g[0]["x"]
            by_r = base["y"] - h_r * 1.65
            grp_nm = melhor_g[0]["grupo"]
        else:
            bx_r, by_r = bl["xc"], bl["yc"]
            grp_nm = "laje_reb_%d" % len(itens)
            melhor_g = []
            grupos_laje.append(melhor_g)

        for idx_l, txt_l in enumerate((txt_l1, txt_l2)):
            it_r = {
                "id": len(itens),
                "addr": None,
                "novo": True,
                "x": bx_r, "y": by_r - idx_l * (h_r * 1.65),
                "x_orig": bx_r, "y_orig": by_r - idx_l * (h_r * 1.65),
                "h": h_r,
                "ang": 0.0, "ang_orig": 0.0,
                "txt": txt_l,
                "nivel": 13,
                "cat": "L",
                "grupo": grp_nm,
                "papel": "laje_reb",
                "alterado": True,
                "viga_info": None,
                "seta_alvo": None,
            }
            itens.append(it_r)
            melhor_g.append(it_r)

    # ------------------------------------------------------------------
    # 6) Detector unificado de colisao (OBBs exatas + vigas + pilares + cortes)
    # ------------------------------------------------------------------
    obbs_atuais = {it["id"]: _criar_obb_texto(it["x"], it["y"], it["h"], it["ang"], it["txt"], folga=1.5) for it in itens}

    def _contar_colisoes_obb(obb, ids_ignorar):
        """Retorna penalidade ponderada (0 = 100% limpo)."""
        pen = 0.0
        # Colisao com outros textos
        for oid, o_obb in obbs_atuais.items():
            if oid in ids_ignorar:
                continue
            if _obb_colide_obb(obb, o_obb):
                pen += 100.0
        # Colisao com pilares
        for pts, paabb, _pcx, _pcy in pilares:
            if _poly_colide_obb(pts, paabb, obb):
                pen += 120.0
        # Colisao com linhas de viga
        for x1, y1, x2, y2, vaabb, _a, _c in vigas_segs:
            if _seg_colide_obb(x1, y1, x2, y2, vaabb, obb):
                pen += 80.0
        # Colisao com linhas de corte N205
        for x1, y1, x2, y2, caabb in cortes_segs:
            if _seg_colide_obb(x1, y1, x2, y2, caabb, obb):
                pen += 40.0
        return pen

    def _grupo_colide(grp_it):
        ids_g = {it["id"] for it in grp_it}
        for it in grp_it:
            if _contar_colisoes_obb(obbs_atuais[it["id"]], ids_g) > 0.0:
                return True
        # Tambem checa se elementos DENTRO do proprio grupo colidem entre si!
        for i in range(len(grp_it)):
            for j in range(i + 1, len(grp_it)):
                if _obb_colide_obb(obbs_atuais[grp_it[i]["id"]], obbs_atuais[grp_it[j]["id"]]):
                    return True
        return False

    # ------------------------------------------------------------------
    # 7) OTIMIZACAO DE VIGAS (Bloco unico dentro do proprio vao!)
    #    Hierarquia:
    #      1) 1 linha no mesmo lado (deslizando dentro do vao)
    #      2) 1 linha no lado oposto da mesma viga
    #      3) 2 linhas empilhadas (Nome+Secao / VIGA INVERTIDA, ou Nome / Secao)
    #      4) Ultimo recurso: apenas VIGA INVERTIDA deslocada com seta oficial DimNote
    # ------------------------------------------------------------------
    def _layout_viga_1_linha(grp_ord, vf, u_start, lado):
        """Posiciona os itens de grp_ord em 1 linha limpa ao longo da face escolhida da viga."""
        ang_l = vf["ang"]
        ux, uy, nx, ny = vf["ux"], vf["uy"], vf["nx"], vf["ny"]
        v_borda = vf["v_face"] if lado == vf["lado_orig"] else vf["v_oposta"]
        folga_v = 4.5
        cur_u = u_start
        pos_list = []
        for it in grp_ord:
            h_i = it["h"]
            wt_i, _ = medir_texto_tqs(it["txt"], h_i)
            # Ancora SW: se lado > 0 (acima da face), baseline = v_borda + folga_v;
            # se lado < 0 (abaixo da face), topo do texto = v_borda - folga_v -> baseline = v_borda - folga_v - h_i
            v_base = (v_borda + folga_v) if lado > 0 else (v_borda - folga_v - h_i)
            px = cur_u * ux + v_base * nx
            py = cur_u * uy + v_base * ny
            pos_list.append((it, px, py, ang_l))
            cur_u += wt_i + max(8.0, h_i * 0.75)
        return pos_list

    def _layout_viga_2_linhas(grp_ord, vf, u_start, lado):
        """Empilha em 2 linhas: linha 1 = Nome+Secao (perto da viga), linha 2 = VIGA INVERTIDA (ou Secao)."""
        ang_l = vf["ang"]
        ux, uy, nx, ny = vf["ux"], vf["uy"], vf["nx"], vf["ny"]
        v_borda = vf["v_face"] if lado == vf["lado_orig"] else vf["v_oposta"]
        invs = [it for it in grp_ord if it["papel"] == "viga_inv"]
        outros = [it for it in grp_ord if it["papel"] != "viga_inv"]
        if invs and outros:
            lin1, lin2 = outros, invs
        elif len(grp_ord) >= 2:
            lin1, lin2 = [grp_ord[0]], grp_ord[1:]
        else:
            return _layout_viga_1_linha(grp_ord, vf, u_start, lado)

        folga_v = 4.5
        h1 = max(it["h"] for it in lin1)
        h2 = max(it["h"] for it in lin2)
        gap_lin = 5.0
        pos_list = []
        for idx_l, linha in enumerate((lin1, lin2)):
            cur_u = u_start
            for it in linha:
                h_i = it["h"]
                wt_i, _ = medir_texto_tqs(it["txt"], h_i)
                if lado > 0:
                    v_base = v_borda + folga_v + (0.0 if idx_l == 0 else (h1 + gap_lin))
                else:
                    v_base = v_borda - folga_v - h_i - (0.0 if idx_l == 0 else (h1 + gap_lin))
                px = cur_u * ux + v_base * nx
                py = cur_u * uy + v_base * ny
                pos_list.append((it, px, py, ang_l))
                cur_u += wt_i + max(7.0, h_i * 0.70)
        return pos_list

    # Processa primeiro grupos que tem inversao (prioridade) e depois os que tem colisao
    grupos_viga.sort(key=lambda g: (0 if any(it["papel"] == "viga_inv" for it in g) else 1))

    for grp_it in grupos_viga:
        tem_inv = any(it["papel"] == "viga_inv" for it in grp_it)
        if (not tem_inv) and (not _grupo_colide(grp_it)):
            continue

        # Escolhe viga_info de referencia do grupo
        vf = None
        for it in grp_it:
            if it["viga_info"] is not None:
                vf = it["viga_info"]
                break
        if vf is None:
            continue

        # Ordenacao limpa padrao de obra: Nome -> Secao -> VIGA INVERTIDA
        ordem_papel = {"viga_nome": 0, "viga_sec": 1, "viga_inv": 2}
        grp_ord = sorted(grp_it, key=lambda it: (ordem_papel.get(it["papel"], 3), it["id"]))
        ids_g = {it["id"] for it in grp_ord}

        # Largura total em 1 linha e em 2 linhas
        w_tot_1 = sum(medir_texto_tqs(it["txt"], it["h"])[0] + max(8.0, it["h"] * 0.75) for it in grp_ord) - max(8.0, grp_ord[-1]["h"] * 0.75)
        u_min, u_max = vf["u_min"], vf["u_max"]
        u_mid_orig = sum(it["x_orig"] * vf["ux"] + it["y_orig"] * vf["uy"] for it in grp_ord) / len(grp_ord)

        def _avaliar_layout(pos_list, pen_base=0.0):
            pen = pen_base
            obbs_l = []
            for it, px, py, ang_p in pos_list:
                o = _criar_obb_texto(px, py, it["h"], ang_p, it["txt"], folga=1.5)
                pen += _contar_colisoes_obb(o, ids_g)
                obbs_l.append(o)
                # Penaliza levemente distancia da posicao original para preferir minimo movimento
                pen += 0.04 * math.hypot(px - it["x_orig"], py - it["y_orig"])
            for i in range(len(obbs_l)):
                for j in range(i + 1, len(obbs_l)):
                    if _obb_colide_obb(obbs_l[i], obbs_l[j]):
                        pen += 150.0
            return pen, obbs_l

        melhor_pen = 1e12
        melhor_pos = None
        melhor_obbs = None

        # Gera posicoes u candidatas dentro do vao livre (comecando mais perto da posicao original)
        def _cands_u(larg_blk):
            u_lo = u_min + 5.0
            u_hi = max(u_lo, u_max - larg_blk - 5.0)
            u_pref = max(u_lo, min(u_hi, u_mid_orig - 0.5 * larg_blk))
            cs = [u_pref]
            passo = 16.0
            for k in range(1, 14):
                for sgn in (1.0, -1.0):
                    uc = u_pref + sgn * k * passo
                    if u_lo - 4.0 <= uc <= u_hi + 4.0:
                        cs.append(max(u_lo, min(u_hi, uc)))
            cs.append(0.5 * (u_lo + u_hi))
            return cs

        lado0 = vf["lado_orig"]
        # Estagio 1 & 2: 1 linha (mesmo lado, depois lado oposto)
        for pen_lado, lado in ((0.0, lado0), (6.0, -lado0)):
            if (u_max - u_min) >= w_tot_1 * 0.85:
                for u_s in _cands_u(w_tot_1):
                    pl = _layout_viga_1_linha(grp_ord, vf, u_s, lado)
                    p, obs = _avaliar_layout(pl, pen_base=pen_lado)
                    if p < melhor_pen:
                        melhor_pen, melhor_pos, melhor_obbs = p, pl, obs
                        if p < 12.0:
                            break
            if melhor_pen < 12.0:
                break

        # Estagio 3: 2 linhas compactas (se 1 linha nao coube limpa!)
        if melhor_pen >= 20.0 and len(grp_ord) >= 2:
            w_2 = max(medir_texto_tqs(it["txt"], it["h"])[0] for it in grp_ord) + 12.0
            for pen_lado, lado in ((10.0, lado0), (14.0, -lado0)):
                for u_s in _cands_u(w_2):
                    pl = _layout_viga_2_linhas(grp_ord, vf, u_s, lado)
                    p, obs = _avaliar_layout(pl, pen_base=pen_lado)
                    if p < melhor_pen:
                        melhor_pen, melhor_pos, melhor_obbs = p, pl, obs
                        if p < 22.0:
                            break
                if melhor_pen < 22.0:
                    break

        # Estagio 4: Ultimo recurso (so se tem VIGA INVERTIDA e ainda colide no vao):
        # posiciona Nome+Secao limpos na viga e busca um espaco livre na laje adjacente para VIGA INVERTIDA com seta oficial!
        seta_inv_extra = None
        if melhor_pen >= 80.0 and tem_inv:
            invs = [it for it in grp_ord if it["papel"] == "viga_inv"]
            base_v = [it for it in grp_ord if it["papel"] != "viga_inv"]
            if invs and base_v:
                inv_it = invs[0]
                # Aplica primeiro a melhor posicao para base_v (sem inv)
                w_b = sum(medir_texto_tqs(it["txt"], it["h"])[0] + 8.0 for it in base_v)
                best_bp, best_bpos = 1e12, None
                for pen_l, ld in ((0.0, lado0), (5.0, -lado0)):
                    for u_s in _cands_u(w_b):
                        pl_b = _layout_viga_1_linha(base_v, vf, u_s, ld)
                        pb, _ = _avaliar_layout(pl_b, pen_base=pen_l)
                        if pb < best_bp:
                            best_bp, best_bpos = pb, pl_b
                if best_bpos is not None:
                    # Tenta colocar VIGA INVERTIDA livre a 25..105 cm da face da viga
                    ux, uy, nx, ny = vf["ux"], vf["uy"], vf["nx"], vf["ny"]
                    u_mid_b = 0.5 * (u_min + u_max)
                    wt_inv, _ = medir_texto_tqs(inv_it["txt"], inv_it["h"])
                    best_ip, best_ipos = 1e12, None
                    obbs_base_tmp = [_criar_obb_texto(px, py, it["h"], an, it["txt"], folga=1.5) for it, px, py, an in best_bpos]
                    for dist_n in (28.0, 44.0, 62.0, 82.0, 102.0):
                        for ld in (lado0, -lado0):
                            v_b = (vf["v_face"] if ld == lado0 else vf["v_oposta"]) + ld * dist_n
                            if ld < 0:
                                v_b -= inv_it["h"]
                            for du in (0.0, 25.0, -25.0, 50.0, -50.0):
                                ui = u_mid_b - 0.5 * wt_inv + du
                                px_i = ui * ux + v_b * nx
                                py_i = ui * uy + v_b * ny
                                o_i = _criar_obb_texto(px_i, py_i, inv_it["h"], vf["ang"], inv_it["txt"], folga=1.5)
                                pi_val = _contar_colisoes_obb(o_i, ids_g)
                                if any(_obb_colide_obb(o_i, ob) for ob in obbs_base_tmp):
                                    pi_val += 120.0
                                pi_val += 0.1 * dist_n
                                if pi_val < best_ip:
                                    best_ip = pi_val
                                    best_ipos = (inv_it, px_i, py_i, vf["ang"])
                    if best_ipos is not None and (best_bp + best_ip) < melhor_pen:
                        melhor_pos = list(best_bpos) + [best_ipos]
                        # Ponto alvo da seta: face mais proxima da viga
                        px_i, py_i = best_ipos[1], best_ipos[2]
                        u_alvo = max(u_min + 8.0, min(u_max - 8.0, (px_i * ux + py_i * uy) + 0.5 * wt_inv))
                        v_alvo = vf["v_center"]
                        seta_inv_extra = (inv_it["id"], round(u_alvo * ux + v_alvo * nx, 2), round(u_alvo * uy + v_alvo * ny, 2))

        if melhor_pos is not None:
            for it, px, py, ang_p in melhor_pos:
                it["x"] = round(px, 2)
                it["y"] = round(py, 2)
                it["ang"] = round(ang_p, 2)
                if it["novo"] or math.hypot(it["x"] - it["x_orig"], it["y"] - it["y_orig"]) > 0.5 or _diff_ang_180(it["ang"], it["ang_orig"]) > 0.5:
                    it["alterado"] = True
                obbs_atuais[it["id"]] = _criar_obb_texto(it["x"], it["y"], it["h"], it["ang"], it["txt"], folga=1.5)
            if seta_inv_extra is not None:
                sid, sx, sy = seta_inv_extra
                for it in grp_ord:
                    if it["id"] == sid:
                        it["seta_alvo"] = [sx, sy]

    # ------------------------------------------------------------------
    # 8) OTIMIZACAO DE LAJES (move bloco inteiro dentro da propria laje!)
    # ------------------------------------------------------------------
    for grp_it in grupos_laje:
        tem_reb = any(it["papel"] == "laje_reb" for it in grp_it)
        if (not tem_reb) and (not _grupo_colide(grp_it)):
            continue
        ids_g = {it["id"] for it in grp_it}
        pen_orig = sum(_contar_colisoes_obb(obbs_atuais[it["id"]], ids_g) for it in grp_it)
        if pen_orig <= 0.0:
            continue
        best_p = pen_orig
        best_d = (0.0, 0.0)
        for raio in (18.0, 34.0, 52.0, 72.0):
            for ang_d in range(0, 360, 45):
                rad_d = math.radians(ang_d)
                dx_t, dy_t = raio * math.cos(rad_d), raio * math.sin(rad_d)
                p_tot = 0.05 * raio
                for it in grp_it:
                    o_t = _criar_obb_texto(it["x"] + dx_t, it["y"] + dy_t, it["h"], it["ang"], it["txt"], folga=1.5)
                    p_tot += _contar_colisoes_obb(o_t, ids_g)
                if p_tot < best_p:
                    best_p = p_tot
                    best_d = (dx_t, dy_t)
            if best_p < 5.0:
                break
        if best_p < pen_orig - 20.0:
            dx_b, dy_b = best_d
            for it in grp_it:
                it["x"] = round(it["x"] + dx_b, 2)
                it["y"] = round(it["y"] + dy_b, 2)
                it["alterado"] = True
                obbs_atuais[it["id"]] = _criar_obb_texto(it["x"], it["y"], it["h"], it["ang"], it["txt"], folga=1.5)

    # ------------------------------------------------------------------
    # 9) PILARES: TRAVA RIGIDA <= 2.0 cm (NUNCA sai do lugar nem cria seta!)
    # ------------------------------------------------------------------
    # (Nenhuma movimentacao > 2.0 cm e permitida em pilares no modo automatico.)

    # Prepara saida limpa serializavel em JSON
    itens_out = []
    setas_out = []
    n_alt = 0
    for it in itens:
        if it["alterado"]:
            n_alt += 1
        vi = it.get("viga_info")
        vi_ser = None
        if isinstance(vi, dict):
            vi_ser = {
                "ang": round(vi["ang"], 2),
                "ux": round(vi["ux"], 5), "uy": round(vi["uy"], 5),
                "nx": round(vi["nx"], 5), "ny": round(vi["ny"], 5),
                "v_face": round(vi["v_face"], 2),
                "v_oposta": round(vi["v_oposta"], 2),
                "v_center": round(vi["v_center"], 2),
                "bw": round(vi["bw"], 2),
                "lado_orig": vi["lado_orig"],
                "u_min": round(vi["u_min"], 2),
                "u_max": round(vi["u_max"], 2),
            }
        rec = {
            "id": it["id"],
            "addr": it["addr"],
            "novo": bool(it["novo"]),
            "x": round(it["x"], 2), "y": round(it["y"], 2),
            "x_orig": round(it["x_orig"], 2), "y_orig": round(it["y_orig"], 2),
            "h": round(it["h"], 2),
            "ang": round(it["ang"], 2), "ang_orig": round(it["ang_orig"], 2),
            "txt": it["txt"],
            "nivel": int(it["nivel"]),
            "cat": it["cat"],
            "grupo": it["grupo"],
            "papel": it["papel"],
            "alterado": bool(it["alterado"]),
            "viga_info": vi_ser,
            "seta_alvo": it["seta_alvo"],
        }
        itens_out.append(rec)
        if it["seta_alvo"] is not None:
            obb_s = _criar_obb_texto(it["x"], it["y"], it["h"], it["ang"], it["txt"], folga=0.0)
            setas_out.append([
                round(obb_s[0], 2), round(obb_s[1], 2),
                it["seta_alvo"][0], it["seta_alvo"][1],
                it["id"],
            ])

    return {
        "ok": True,
        "itens": itens_out,
        "apagar_addrs": apagar_addrs,
        "bolinhas_restantes": bolinhas_restantes,
        "setas": setas_out,
        "n_alterados": n_alt,
        "n_inversoes": len(bolinhas_viga) + len(bolinhas_laje),
    }


def aplicar_organizacao_v2(dwg, plano):
    """
    Aplica no DWG real EXATAMENTE o plano aprovado/ajustado no pre-visualizador V2:
      1. Apaga as bolinhas convertidas (circulo + texto numerico)
      2. Move textos existentes (ou recria se o angulo foi alterado)
      3. Desenha os novos textos (VIGA INVERTIDA xCM / LAJE REBAIXADA / xCM)
      4. Desenha setas oficiais do TQS (DimNote, ARROW, Nivel 221) onde indicado.
    Retorna (n_movidos, n_criados, n_setas).
    """
    if TQSDwg is None or dwg is None or not isinstance(plano, dict):
        return 0, 0, 0

    n_mov = 0
    n_cri = 0
    n_set = 0

    # 1) Apaga bolinhas convertidas
    for addr in (plano.get("apagar_addrs") or []):
        try:
            dwg.edit.Erase(int(addr))
        except Exception:
            pass

    old_lvl = dwg.draw.level
    old_col = dwg.draw.color
    old_sty = dwg.draw.style
    try:
        for it in (plano.get("itens") or []):
            x = float(it["x"])
            y = float(it["y"])
            x0 = float(it.get("x_orig", x))
            y0 = float(it.get("y_orig", y))
            h = float(it["h"])
            ang = float(it["ang"])
            ang0 = float(it.get("ang_orig", ang))
            txt = str(it["txt"])
            lvl = int(it["nivel"])

            if it.get("novo"):
                dwg.draw.level = lvl
                dwg.draw.color = -1
                dwg.draw.style = 0
                dwg.draw.Text(x, y, h, ang, txt)
                n_cri += 1
            elif it.get("addr") is not None:
                dx = x - x0
                dy = y - y0
                mudou_pos = math.hypot(dx, dy) > 0.1
                mudou_ang = _diff_ang_180(ang, ang0) > 0.5
                if mudou_ang:
                    try:
                        dwg.edit.Erase(int(it["addr"]))
                    except Exception:
                        pass
                    dwg.draw.level = lvl
                    dwg.draw.color = -1
                    dwg.draw.style = 0
                    dwg.draw.Text(x, y, h, ang, txt)
                    n_mov += 1
                elif mudou_pos:
                    try:
                        dwg.edit.Move(int(it["addr"]), float(dx), float(dy))
                        n_mov += 1
                    except Exception:
                        pass

            # Seta oficial do TQS (DimNote) quando configurada no item
            sa = it.get("seta_alvo")
            if isinstance(sa, (list, tuple)) and len(sa) == 2:
                wt, _ = medir_texto_tqs(txt, h)
                rad = math.radians(ang)
                ux, uy = math.cos(rad), math.sin(rad)
                cx = x + 0.5 * wt * ux - 0.5 * h * uy
                cy = y + 0.5 * wt * uy + 0.5 * h * ux
                if math.hypot(float(sa[0]) - cx, float(sa[1]) - cy) >= 18.0:
                    if desenhar_seta_cota_oficial(
                        dwg, float(sa[0]), float(sa[1]), cx, cy,
                        h_txt=h, w_txt=wt, ang_txt=ang
                    ):
                        n_set += 1
    finally:
        dwg.draw.level = old_lvl
        dwg.draw.color = old_col
        dwg.draw.style = old_sty

    return n_mov, n_cri, n_set
