# -*- coding: utf-8 -*-
"""
Modo de cotagem interna de plantas de formas:
  1. Lajes nervuradas com cubetas (Nivel 208): cadeias de capiteis e pilares internos.
  2. Formas convencionais (quadradas, em L/U ou inclinadas a 45°/135°/qualquer angulo):
     - Detecta automaticamente as familias angulares dominantes das vigas (0°/90°, 45°/135°, etc.)
     - Segmenta todos os paineis internos reais (lajes e vazios) descartando exterior e miolo de vigas
     - Traça cadeias continuas internas (vao livre | espessura da viga | vao livre | ...)
       nos corredores mais livres de pilares, textos da forma e vigas paralelas
     - Garante cobertura completa sem duplicar vaos identicos.
"""
import math
from collections import deque

try:
    from TQS import TQSDwg
except Exception:
    TQSDwg = None

from .arredondar import aplicar_arredondamento_cotas, arredondar_valor_cota, formatar_valor_cota
from .visualizador.fonte_tqs import medir_texto_tqs
from .tqs_dim import (
    coletar_cotas_existentes,
    cotar_cadeia_horizontal,
    cotar_cadeia_vertical,
    criar_dim_alinhada,
    criar_dim_horizontal,
    criar_dim_vertical,
)


def _detectar_familias_angulares(vigas_segs):
    """
    Identifica os pares ortogonais dominantes (angulo modulo 90°) das vigas da planta.
    Ex.: planta quadrada -> [0.0]; planta com alas a 45° -> [0.0, 45.0].
    """
    fam_acc = []
    tot_len = 0.0
    for ax, ay, bx, by in vigas_segs:
        comp = math.hypot(bx - ax, by - ay)
        if comp < 25.0:
            continue
        tot_len += comp
        a = math.degrees(math.atan2(by - ay, bx - ax)) % 90.0
        colocado = False
        for f in fam_acc:
            diff = min(abs(a - f[0]), 90.0 - abs(a - f[0]))
            if diff <= 3.5:
                da = a - f[0]
                if da > 45.0:
                    da -= 90.0
                elif da < -45.0:
                    da += 90.0
                f[0] = (f[0] + da * (comp / (f[1] + comp))) % 90.0
                f[1] += comp
                colocado = True
                break
        if not colocado:
            fam_acc.append([a, comp])

    fam_acc.sort(key=lambda x: -x[1])
    fams = []
    for a, comp in fam_acc:
        if comp >= max(400.0, tot_len * 0.06):
            if a <= 1.5 or a >= 88.5:
                a = 0.0
            a_r = round(a, 2)
            if not any(min(abs(a_r - f0), 90.0 - abs(a_r - f0)) <= 4.0 for f0 in fams):
                fams.append(a_r)
    if not fams:
        fams = [0.0]
    return fams


def _ponto_no_poligono_int(px, py, pts):
    """Teste rapido ponto-no-poligono (ray-casting) para pilares poligonais/em U."""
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


def _rasterizar_poligono_pilar_grid(grid, pts, x0, y0, cell, nx, ny):
    """
    Rasteriza um pilar na grade usando o poligono REAL (arestas + miolo interno),
    e NAO apenas a bounding box. Isso preserva o vao oco interno de pilares em U / L
    (como caixas de elevador e escadas) para que funcionem no Clicar Laje e no Interno.
    """
    n_p = len(pts)
    if n_p < 3:
        return []
    arestas = []
    # 1) Desenha todas as arestas do poligono como barreira estanque (grid = 1)
    for i in range(n_p):
        p1, p2 = pts[i], pts[(i + 1) % n_p]
        ax, ay, bx, by = p1[0], p1[1], p2[0], p2[1]
        comp = math.hypot(bx - ax, by - ay)
        if comp >= 8.0:
            arestas.append((ax, ay, bx, by))
        passos = max(1, int(math.ceil(comp / (cell * 0.45))))
        for k in range(passos + 1):
            t = k / passos
            gx = int((ax + (bx - ax) * t - x0) / cell)
            gy = int((ay + (by - ay) * t - y0) / cell)
            if 0 <= gx < nx and 0 <= gy < ny:
                grid[gy * nx + gx] = 1
    # 2) Preenche apenas as celulas cujo centro esta REALMENTE dentro do concreto do pilar
    xs_p = [p[0] for p in pts]
    ys_p = [p[1] for p in pts]
    gx0 = max(0, int((min(xs_p) - x0) / cell))
    gx1 = min(nx - 1, int((max(xs_p) - x0) / cell))
    gy0 = max(0, int((min(ys_p) - y0) / cell))
    gy1 = min(ny - 1, int((max(ys_p) - y0) / cell))
    for gy in range(gy0, gy1 + 1):
        cy = y0 + (gy + 0.5) * cell
        base = gy * nx
        for gx in range(gx0, gx1 + 1):
            if grid[base + gx] == 1:
                continue
            cx = x0 + (gx + 0.5) * cell
            if _ponto_no_poligono_int(cx, cy, pts):
                grid[base + gx] = 1
    return arestas


def calcular_cotas_interno_automatico(pilares_polys, vigas_segs, textos_bg=None, bbox=None):
    """
    Calculo geometrico puro das cadeias internas continuas para qualquer planta de formas
    (retangular ou inclinada em multiplos angulos).
    Inclui vaos livres e espessuras das vigas internas atravessadas:
      vao | espessura_viga | vao | espessura_viga | vao
    Retorna lista de dicts de cota no formato padrao do pre-visualizador e do TQS.
    """
    if not vigas_segs:
        return []

    textos_bg = textos_bg or []
    if bbox is None:
        xs_b = [p for s in vigas_segs for p in (s[0], s[2])]
        ys_b = [p for s in vigas_segs for p in (s[1], s[3])]
        if not xs_b or not ys_b:
            return []
        bbox = (min(xs_b), min(ys_b), max(xs_b), max(ys_b))

    xmin, ymin, xmax, ymax = bbox
    fams = _detectar_familias_angulares(vigas_segs)

    # 1) Rasterizacao rapida (celula 8 cm) + flood-fill do exterior + distancia ate paredes
    cell = 8.0
    pad = cell * 3.0
    x0, y0 = xmin - pad, ymin - pad
    nx = int(math.ceil((xmax + pad - x0) / cell)) + 1
    ny = int(math.ceil((ymax + pad - y0) / cell)) + 1
    # Limita resolucao caso o desenho seja gigantesco (> 400 m) para manter < 60 ms
    if nx * ny > 180000:
        fator = math.sqrt((nx * ny) / 140000.0)
        cell *= fator
        pad = cell * 3.0
        x0, y0 = xmin - pad, ymin - pad
        nx = int(math.ceil((xmax + pad - x0) / cell)) + 1
        ny = int(math.ceil((ymax + pad - y0) / cell)) + 1

    grid = bytearray(nx * ny)  # 0=interior, 1=parede(viga/pilar), 2=exterior

    def _marcar_seg(ax, ay, bx, by):
        comp = math.hypot(bx - ax, by - ay)
        passos = max(1, int(math.ceil(comp / (cell * 0.45))))
        for i in range(passos + 1):
            t = i / passos
            gx = int((ax + (bx - ax) * t - x0) / cell)
            gy = int((ay + (by - ay) * t - y0) / cell)
            if 0 <= gx < nx and 0 <= gy < ny:
                grid[gy * nx + gx] = 1

    for ax, ay, bx, by in vigas_segs:
        _marcar_seg(ax, ay, bx, by)

    pil_aabbs = []
    pil_arestas = []
    for pts in (pilares_polys or []):
        if len(pts) < 3:
            continue
        xs_p = [p[0] for p in pts]
        ys_p = [p[1] for p in pts]
        # So adiciona AABB para penalizacao de travessia em pilares compactos (<= 70 cm);
        # pilares poligonais grandes em U/L (caixa de elevador) nao bloqueiam seu proprio vao interno.
        if (max(xs_p) - min(xs_p)) <= 70.0 and (max(ys_p) - min(ys_p)) <= 70.0:
            pil_aabbs.append((min(xs_p), min(ys_p), max(xs_p), max(ys_p)))
        pil_arestas.extend(_rasterizar_poligono_pilar_grid(grid, pts, x0, y0, cell, nx, ny))

    # Flood-fill do exterior a partir da borda (0, 0)
    q = deque([0])
    grid[0] = 2
    while q:
        idx = q.popleft()
        gx = idx % nx
        gy = idx // nx
        if gx > 0 and grid[idx - 1] == 0:
            grid[idx - 1] = 2
            q.append(idx - 1)
        if gx + 1 < nx and grid[idx + 1] == 0:
            grid[idx + 1] = 2
            q.append(idx + 1)
        if gy > 0 and grid[idx - nx] == 0:
            grid[idx - nx] = 2
            q.append(idx - nx)
        if gy + 1 < ny and grid[idx + nx] == 0:
            grid[idx + nx] = 2
            q.append(idx + nx)

    # Distancia ate paredes (ate 3 passos = ~24 cm) para descartar o miolo fino das vigas
    dist = bytearray(nx * ny)
    q_d = deque(i for i in range(nx * ny) if grid[i] == 1)
    while q_d:
        idx = q_d.popleft()
        dcur = dist[idx]
        if dcur >= 3:
            continue
        gx = idx % nx
        gy = idx // nx
        for nb in (
            idx - 1 if gx > 0 else -1,
            idx + 1 if gx + 1 < nx else -1,
            idx - nx if gy > 0 else -1,
            idx + nx if gy + 1 < ny else -1,
        ):
            if nb >= 0 and grid[nb] == 0 and dist[nb] == 0:
                dist[nb] = dcur + 1
                q_d.append(nb)

    # 2) Componentes conexos dos paineis internos reais (lajes e vazios)
    panel_id = [-1] * (nx * ny)
    paineis = []
    vis = bytearray(nx * ny)
    for start in range(nx * ny):
        if grid[start] != 0 or vis[start]:
            continue
        comp = []
        has_core = False
        q = deque([start])
        vis[start] = 1
        while q:
            idx = q.popleft()
            comp.append(idx)
            if dist[idx] == 0 or dist[idx] >= 3:
                has_core = True
            gx = idx % nx
            gy = idx // nx
            for nb in (
                idx - 1 if gx > 0 else -1,
                idx + 1 if gx + 1 < nx else -1,
                idx - nx if gy > 0 else -1,
                idx + nx if gy + 1 < ny else -1,
            ):
                if nb >= 0 and grid[nb] == 0 and not vis[nb]:
                    vis[nb] = 1
                    q.append(nb)
        if not has_core or len(comp) * cell * cell < 2400.0:
            continue
        pid = len(paineis)
        # Amostra pontos do painel (passo de ate 4 celulas para projetar rapido em qualquer angulo)
        passo = max(1, len(comp) // 160)
        pts_amostra = []
        for k_i, idx in enumerate(comp):
            panel_id[idx] = pid
            if k_i % passo == 0:
                pts_amostra.append(((idx % nx) * cell + x0 + 0.5 * cell, (idx // nx) * cell + y0 + 0.5 * cell))
        paineis.append({"id": pid, "pts": pts_amostra, "fam_scores": [0.0] * len(fams)})

    if not paineis:
        return []

    # Associa cada painel a sua familia angular dominante (para priorizacao limpa)
    for ax, ay, bx, by in list(vigas_segs) + pil_arestas:
        comp = math.hypot(bx - ax, by - ay)
        if comp < 25.0:
            continue
        ang = math.degrees(math.atan2(by - ay, bx - ax)) % 90.0
        fam_idx = -1
        for fi, fa in enumerate(fams):
            if min(abs(ang - fa), 90.0 - abs(ang - fa)) <= 5.0:
                fam_idx = fi
                break
        if fam_idx < 0:
            continue
        ux_s, uy_s = (bx - ax) / comp, (by - ay) / comp
        nx_s, ny_s = -uy_s, ux_s
        n_samp = max(2, int(comp / 40.0))
        for k in range(1, n_samp):
            t = k / n_samp
            mx, my = ax + (bx - ax) * t, ay + (by - ay) * t
            for sgn in (-1.0, 1.0):
                gx = int((mx + sgn * 18.0 * nx_s - x0) / cell)
                gy = int((my + sgn * 18.0 * ny_s - y0) / cell)
                if 0 <= gx < nx and 0 <= gy < ny:
                    pid = panel_id[gy * nx + gx]
                    if pid >= 0:
                        paineis[pid]["fam_scores"][fam_idx] += comp / n_samp

    for pn in paineis:
        mx_sc = max(pn["fam_scores"])
        pn["fam"] = pn["fam_scores"].index(mx_sc) if mx_sc > 0.0 else 0

    # Pre-computa AABBs dos textos da forma (com largura real da fonte TQS) para evitar sobreposicao
    txt_aabbs = []
    for tx, ty, th, tang, tstr, _tcat in textos_bg:
        if not tstr:
            continue
        wt, _ = medir_texto_tqs(tstr, th)
        rad_t = math.radians(tang)
        ca_t, sa_t = math.cos(rad_t), math.sin(rad_t)
        xs_t = (tx, tx + wt * ca_t, tx - th * sa_t, tx + wt * ca_t - th * sa_t)
        ys_t = (ty, ty + wt * sa_t, ty + th * ca_t, ty + wt * sa_t + th * ca_t)
        txt_aabbs.append((min(xs_t), min(ys_t), max(xs_t), max(ys_t)))

    def _cell_info(wx, wy):
        gx = int((wx - x0) / cell)
        gy = int((wy - y0) / cell)
        if 0 <= gx < nx and 0 <= gy < ny:
            idx = gy * nx + gx
            return grid[idx], panel_id[idx]
        return 2, -1

    # 3) Varredura por familia angular e suas 2 direcoes ortogonais
    cotas_out = []
    seq_cadeia = 0
    todos_segs_estrut = list(vigas_segs) + pil_arestas

    for fi, fam_ang in enumerate(fams):
        # Prioriza paineis da familia, mas permite que paineis de transicao tambem sejam cotados
        # quando possuam faces paralelas reais nessa direcao
        pns_fam_ids = {pn["id"] for pn in paineis if pn["fam"] == fi}
        if not pns_fam_ids:
            continue

        for ang in (fam_ang, (fam_ang + 90.0) % 180.0):
            eh_h = (ang <= 1.0 or ang >= 179.0)
            eh_v = (abs(ang - 90.0) <= 1.0)
            ori = "H" if eh_h else ("V" if eh_v else "A")
            rad = math.radians(ang)
            ux, uy = math.cos(rad), math.sin(rad)
            vx, vy = -uy, ux

            # Classifica segmentos em (u, v): perpendiculares (alvos), paralelos (evitar), obliquos (barreiras)
            perp_segs = []
            par_segs = []
            bar_segs = []
            for ax, ay, bx, by in todos_segs_estrut:
                comp = math.hypot(bx - ax, by - ay)
                if comp < 5.0:
                    continue
                ua, va = ax * ux + ay * uy, ax * vx + ay * vy
                ub, vb = bx * ux + by * uy, bx * vx + by * vy
                du, dv = ub - ua, vb - va
                cos_r = abs(du) / comp
                if (cos_r <= 0.14 and abs(dv) >= 6.0) or (comp < 25.0 and cos_r <= 0.42 and abs(dv) >= 4.0):
                    perp_segs.append((min(va, vb), max(va, vb), ua, va, ub, vb))
                elif abs(dv) / comp <= 0.14 and abs(du) >= 20.0:
                    par_segs.append((0.5 * (va + vb), min(ua, ub), max(ua, ub)))
                elif comp >= 20.0:
                    bar_segs.append((min(va, vb), max(va, vb), ua, va, ub, vb))

            txts_uv = []
            for a0, b0, a1, b1 in txt_aabbs:
                cs = ((a0, b0), (a1, b0), (a1, b1), (a0, b1))
                us = [p[0] * ux + p[1] * uy for p in cs]
                vs = [p[0] * vx + p[1] * vy for p in cs]
                txts_uv.append((min(us), min(vs), max(us), max(vs)))

            pils_uv = []
            for a0, b0, a1, b1 in pil_aabbs:
                cs = ((a0, b0), (a1, b0), (a1, b1), (a0, b1))
                us = [p[0] * ux + p[1] * uy for p in cs]
                vs = [p[0] * vx + p[1] * vy for p in cs]
                pils_uv.append((min(us), min(vs), max(us), max(vs)))

            pn_vrange = {}
            for pn in paineis:
                vs_p = [px * vx + py * vy for px, py in pn["pts"]]
                pn_vrange[pn["id"]] = (min(vs_p), max(vs_p))

            def _avaliar_linha(v_scan):
                hits = []
                for vmin, vmax, ua, va, ub, vb in perp_segs:
                    if vmin - 1.5 <= v_scan <= vmax + 1.5:
                        dv = vb - va
                        u_h = ua + (ub - ua) * ((v_scan - va) / dv) if abs(dv) > 1e-6 else 0.5 * (ua + ub)
                        hits.append(u_h)
                if len(hits) < 2:
                    return []
                hits.sort()
                mh = [hits[0]]
                for h_val in hits[1:]:
                    if h_val - mh[-1] >= 4.0:
                        mh.append(h_val)
                if len(mh) < 2:
                    return []

                bars = []
                for vmin, vmax, ua, va, ub, vb in bar_segs:
                    if vmin - 1.0 <= v_scan <= vmax + 1.0:
                        dv = vb - va
                        if abs(dv) > 1e-6:
                            bars.append(ua + (ub - ua) * ((v_scan - va) / dv))

                runs = []
                cur = []
                for i in range(len(mh) - 1):
                    ua, ub = mh[i], mh[i + 1]
                    span = ub - ua
                    if any(ua + 2.5 < bu < ub - 2.5 for bu in bars):
                        if cur:
                            runs.append(cur)
                            cur = []
                        continue
                    pids_hit = set()
                    saiu = False
                    for frac in (0.25, 0.5, 0.75):
                        um = ua + span * frac
                        g_v, pid_v = _cell_info(um * ux + v_scan * vx, um * uy + v_scan * vy)
                        if g_v == 2:
                            saiu = True
                            break
                        if pid_v >= 0:
                            pids_hit.add(pid_v)
                    if saiu:
                        if cur:
                            runs.append(cur)
                            cur = []
                        continue
                    if pids_hit and span >= 26.0:
                        _, pid_m = _cell_info((0.5 * (ua + ub)) * ux + v_scan * vx, (0.5 * (ua + ub)) * uy + v_scan * vy)
                        pid_use = pid_m if pid_m >= 0 else next(iter(pids_hit))
                        cur.append(("vao", ua, ub, pid_use))
                    elif (not pids_hit) and 6.0 <= span <= 55.0:
                        cur.append(("viga", ua, ub, -1))
                    else:
                        if cur:
                            runs.append(cur)
                            cur = []
                if cur:
                    runs.append(cur)

                def _eh_perimetro_externo(u_borda, dir_s):
                    for d_chk in (6.0, 12.0):
                        u_t = u_borda + dir_s * d_chk
                        g_t, _ = _cell_info(u_t * ux + v_scan * vx, u_t * uy + v_scan * vy)
                        if g_t == 2:
                            return True
                    return False

                clean_runs = []
                for r in runs:
                    # Mantem espessura de viga de perimetro nas pontas (quando ha exterior logo apos a face),
                    # descartando apenas pontas de viga soltas no meio de pilares/solidos internos
                    while r and r[0][0] == "viga" and not _eh_perimetro_externo(r[0][1], -1.0):
                        r.pop(0)
                    while r and r[-1][0] == "viga" and not _eh_perimetro_externo(r[-1][2], 1.0):
                        r.pop()
                    if any(x[0] == "vao" for x in r):
                        clean_runs.append(r)
                return clean_runs

            # Conjunto de paineis elegiveis nessa familia/direcao
            uncovered = set(pns_fam_ids)
            covered_vaos = set()  # (pid, round(ua/6), round(ub/6)) para aparar pontas repetidas
            linhas_usadas = []    # (v_scan, u_min, u_max) para nao empilhar cadeias paralelas

            while uncovered:
                cands_v = []
                for pid in uncovered:
                    vmin, vmax = pn_vrange[pid]
                    wv = vmax - vmin
                    if wv < 24.0:
                        cands_v.append(0.5 * (vmin + vmax))
                    else:
                        for f_pos in (0.22, 0.32, 0.42, 0.50, 0.58, 0.68, 0.78):
                            cands_v.append(vmin + wv * f_pos)
                cands_v.sort()
                uniq_v = []
                for vc in cands_v:
                    if not uniq_v or vc - uniq_v[-1] >= 8.0:
                        uniq_v.append(vc)

                best_score = -1e12
                best_v = None
                best_runs = None
                best_new = set()

                for vc in uniq_v:
                    runs = _avaliar_linha(vc)
                    if not runs:
                        continue
                    runs_uteis = []
                    novos = set()
                    for r in runs:
                        # Apara pontas ja cotadas (mantendo pontes internas e vigas de perimetro nas pontas nao cotadas)
                        rr = list(r)
                        while rr:
                            if rr[0][0] == "vao" and (rr[0][3], round(rr[0][1] / 6.0), round(rr[0][2] / 6.0)) in covered_vaos:
                                rr.pop(0)
                                while rr and rr[0][0] == "viga":
                                    rr.pop(0)
                            elif rr[0][0] == "viga":
                                idx_v = next((k for k, xr in enumerate(rr) if xr[0] == "vao"), -1)
                                if idx_v >= 0 and (rr[idx_v][3], round(rr[idx_v][1] / 6.0), round(rr[idx_v][2] / 6.0)) in covered_vaos:
                                    rr.pop(0)
                                else:
                                    break
                            else:
                                break
                        while rr:
                            if rr[-1][0] == "vao" and (rr[-1][3], round(rr[-1][1] / 6.0), round(rr[-1][2] / 6.0)) in covered_vaos:
                                rr.pop()
                                while rr and rr[-1][0] == "viga":
                                    rr.pop()
                            elif rr[-1][0] == "viga":
                                idx_v = next((k for k in range(len(rr) - 1, -1, -1) if rr[k][0] == "vao"), -1)
                                if idx_v >= 0 and (rr[idx_v][3], round(rr[idx_v][1] / 6.0), round(rr[idx_v][2] / 6.0)) in covered_vaos:
                                    rr.pop()
                                else:
                                    break
                            else:
                                break
                        if not rr:
                            continue
                        n_r = {x[3] for x in rr if x[0] == "vao" and x[3] in uncovered}
                        if n_r:
                            runs_uteis.append(rr)
                            novos |= n_r
                    if not novos:
                        continue

                    pen = 0.0
                    for r in runs_uteis:
                        ru0, ru1 = r[0][1], r[-1][2]
                        for pu0, pv0, pu1, pv1 in pils_uv:
                            if pu1 >= ru0 and pu0 <= ru1 and pv0 - 4.0 <= vc <= pv1 + 14.0:
                                pen += 85.0
                        for tu0, tv0, tu1, tv1 in txts_uv:
                            if tu1 >= ru0 and tu0 <= ru1 and tv0 - 2.0 <= vc + 10.0 and tv1 + 2.0 >= vc - 4.0:
                                pen += 32.0
                        for pv_m, pu0, pu1 in par_segs:
                            if pu1 >= ru0 + 10.0 and pu0 <= ru1 - 10.0 and abs(vc - pv_m) < 22.0:
                                pen += 48.0
                        for lv, lu0, lu1 in linhas_usadas:
                            if lu1 >= ru0 and lu0 <= ru1 and abs(vc - lv) < 34.0:
                                pen += 110.0

                    sc = len(novos) * 125.0 - pen
                    if sc > best_score:
                        best_score = sc
                        best_v = vc
                        best_runs = runs_uteis
                        best_new = novos

                if best_runs is None:
                    break

                for r in best_runs:
                    seq_cadeia += 1
                    grp_nm = "int_%d" % seq_cadeia
                    linhas_usadas.append((best_v, r[0][1], r[-1][2]))
                    for tp, ua, ub, pid in r:
                        span = abs(ub - ua)
                        if span < 5.0:
                            continue
                        x1 = ua * ux + best_v * vx
                        y1 = ua * uy + best_v * vy
                        x2 = ub * ux + best_v * vx
                        y2 = ub * uy + best_v * vy
                        if eh_h:
                            if x2 < x1:
                                x1, x2 = x2, x1
                            ym = 0.5 * (y1 + y2)
                            c_item = {
                                "orient": "H",
                                "x1": round(x1, 2), "y1": round(ym, 2),
                                "x2": round(x2, 2), "y2": round(ym, 2),
                                "x3": round(0.5 * (x1 + x2), 2), "y3": round(ym, 2),
                            }
                        elif eh_v:
                            if y2 < y1:
                                y1, y2 = y2, y1
                            xm = 0.5 * (x1 + x2)
                            c_item = {
                                "orient": "V",
                                "x1": round(xm, 2), "y1": round(y1, 2),
                                "x2": round(xm, 2), "y2": round(y2, 2),
                                "x3": round(xm, 2), "y3": round(0.5 * (y1 + y2), 2),
                            }
                        else:
                            c_item = {
                                "orient": ori,
                                "x1": round(x1, 2), "y1": round(y1, 2),
                                "x2": round(x2, 2), "y2": round(y2, 2),
                                "x3": round(0.5 * (x1 + x2), 2), "y3": round(0.5 * (y1 + y2), 2),
                            }
                        c_item["txt_exato"] = formatar_valor_cota(round(span, 1))
                        c_item["txt_arred"] = formatar_valor_cota(arredondar_valor_cota(span))
                        c_item["eh_geral"] = False
                        c_item["grupo"] = grp_nm
                        c_item["tag"] = "interno"
                        c_item["ativo"] = True
                        cotas_out.append(c_item)
                        if tp == "vao":
                            covered_vaos.add((pid, round(ua / 6.0), round(ub / 6.0)))

                for pid in best_new:
                    uncovered.discard(pid)

    return cotas_out


# ==============================================================================
# FERRAMENTAS INTERATIVAS DO INTERIOR MANUAL (TRACAR LINHA + CLICAR LAJE)
# ==============================================================================
_CACHE_MAPA_INTERNO = {"chave": None, "dados": None}


def _criar_item_cota_interna(ua, ub, v_scan, ux, uy, vx, vy, ang, grp_nm, tag="interno_manual"):
    """Monta um dict de cota interna (H, V ou Alinhada) a partir de coordenadas (u, v)."""
    span = abs(ub - ua)
    eh_h = (ang <= 1.0 or ang >= 179.0)
    eh_v = (abs(ang - 90.0) <= 1.0)
    x1 = ua * ux + v_scan * vx
    y1 = ua * uy + v_scan * vy
    x2 = ub * ux + v_scan * vx
    y2 = ub * uy + v_scan * vy
    if eh_h:
        if x2 < x1:
            x1, x2 = x2, x1
        ym = 0.5 * (y1 + y2)
        c_item = {
            "orient": "H",
            "x1": round(x1, 2), "y1": round(ym, 2),
            "x2": round(x2, 2), "y2": round(ym, 2),
            "x3": round(0.5 * (x1 + x2), 2), "y3": round(ym, 2),
        }
    elif eh_v:
        if y2 < y1:
            y1, y2 = y2, y1
        xm = 0.5 * (x1 + x2)
        c_item = {
            "orient": "V",
            "x1": round(xm, 2), "y1": round(y1, 2),
            "x2": round(xm, 2), "y2": round(y2, 2),
            "x3": round(xm, 2), "y3": round(0.5 * (y1 + y2), 2),
        }
    else:
        c_item = {
            "orient": "A",
            "x1": round(x1, 2), "y1": round(y1, 2),
            "x2": round(x2, 2), "y2": round(y2, 2),
            "x3": round(0.5 * (x1 + x2), 2), "y3": round(0.5 * (y1 + y2), 2),
        }
    c_item["txt_exato"] = formatar_valor_cota(round(span, 1))
    c_item["txt_arred"] = formatar_valor_cota(arredondar_valor_cota(span))
    c_item["eh_geral"] = False
    c_item["grupo"] = grp_nm
    c_item["tag"] = tag
    c_item["ativo"] = True
    return c_item


def _obter_mapa_interno(pilares_polys, vigas_segs, bbox=None):
    """
    Constroi e mantem em cache o mapa leve de paineis internos, familias angulares
    e segmentos estruturais para respostas instantaneas (< 1 ms) ao tracar linhas
    ou clicar em lajes no pre-visualizador.
    """
    if not vigas_segs:
        return None
    chave = (
        len(vigas_segs),
        len(pilares_polys or ()),
        tuple(vigas_segs[0]),
        tuple(vigas_segs[-1]),
    )
    if _CACHE_MAPA_INTERNO["chave"] == chave and _CACHE_MAPA_INTERNO["dados"] is not None:
        return _CACHE_MAPA_INTERNO["dados"]

    if bbox is None:
        xs_b = [p for s in vigas_segs for p in (s[0], s[2])]
        ys_b = [p for s in vigas_segs for p in (s[1], s[3])]
        if not xs_b or not ys_b:
            return None
        bbox = (min(xs_b), min(ys_b), max(xs_b), max(ys_b))

    xmin, ymin, xmax, ymax = bbox
    fams = _detectar_familias_angulares(vigas_segs)

    cell = 8.0
    pad = cell * 3.0
    x0, y0 = xmin - pad, ymin - pad
    nx = int(math.ceil((xmax + pad - x0) / cell)) + 1
    ny = int(math.ceil((ymax + pad - y0) / cell)) + 1
    if nx * ny > 180000:
        fator = math.sqrt((nx * ny) / 140000.0)
        cell *= fator
        pad = cell * 3.0
        x0, y0 = xmin - pad, ymin - pad
        nx = int(math.ceil((xmax + pad - x0) / cell)) + 1
        ny = int(math.ceil((ymax + pad - y0) / cell)) + 1

    grid = bytearray(nx * ny)
    for ax, ay, bx, by in vigas_segs:
        comp = math.hypot(bx - ax, by - ay)
        passos = max(1, int(math.ceil(comp / (cell * 0.45))))
        for i in range(passos + 1):
            t = i / passos
            gx = int((ax + (bx - ax) * t - x0) / cell)
            gy = int((ay + (by - ay) * t - y0) / cell)
            if 0 <= gx < nx and 0 <= gy < ny:
                grid[gy * nx + gx] = 1

    pil_arestas = []
    for pts in (pilares_polys or []):
        if len(pts) < 3:
            continue
        pil_arestas.extend(_rasterizar_poligono_pilar_grid(grid, pts, x0, y0, cell, nx, ny))

    q = deque([0])
    grid[0] = 2
    while q:
        idx = q.popleft()
        gx = idx % nx
        gy = idx // nx
        if gx > 0 and grid[idx - 1] == 0:
            grid[idx - 1] = 2
            q.append(idx - 1)
        if gx + 1 < nx and grid[idx + 1] == 0:
            grid[idx + 1] = 2
            q.append(idx + 1)
        if gy > 0 and grid[idx - nx] == 0:
            grid[idx - nx] = 2
            q.append(idx - nx)
        if gy + 1 < ny and grid[idx + nx] == 0:
            grid[idx + nx] = 2
            q.append(idx + nx)

    dist = bytearray(nx * ny)
    q_d = deque(i for i in range(nx * ny) if grid[i] == 1)
    while q_d:
        idx = q_d.popleft()
        dcur = dist[idx]
        if dcur >= 3:
            continue
        gx = idx % nx
        gy = idx // nx
        for nb in (
            idx - 1 if gx > 0 else -1,
            idx + 1 if gx + 1 < nx else -1,
            idx - nx if gy > 0 else -1,
            idx + nx if gy + 1 < ny else -1,
        ):
            if nb >= 0 and grid[nb] == 0 and dist[nb] == 0:
                dist[nb] = dcur + 1
                q_d.append(nb)

    panel_id = [-1] * (nx * ny)
    paineis = []
    vis = bytearray(nx * ny)
    for start in range(nx * ny):
        if grid[start] != 0 or vis[start]:
            continue
        comp = []
        has_core = False
        q = deque([start])
        vis[start] = 1
        while q:
            idx = q.popleft()
            comp.append(idx)
            if dist[idx] == 0 or dist[idx] >= 3:
                has_core = True
            gx = idx % nx
            gy = idx // nx
            for nb in (
                idx - 1 if gx > 0 else -1,
                idx + 1 if gx + 1 < nx else -1,
                idx - nx if gy > 0 else -1,
                idx + nx if gy + 1 < ny else -1,
            ):
                if nb >= 0 and grid[nb] == 0 and not vis[nb]:
                    vis[nb] = 1
                    q.append(nb)
        if not has_core or len(comp) * cell * cell < 2000.0:
            continue
        pid = len(paineis)
        passo = max(1, len(comp) // 140)
        pts_amostra = []
        for k_i, idx in enumerate(comp):
            panel_id[idx] = pid
            if k_i % passo == 0:
                pts_amostra.append(((idx % nx) * cell + x0 + 0.5 * cell, (idx // nx) * cell + y0 + 0.5 * cell))
        paineis.append({"id": pid, "pts": pts_amostra, "fam_scores": [0.0] * len(fams)})

    for ax, ay, bx, by in list(vigas_segs) + pil_arestas:
        comp = math.hypot(bx - ax, by - ay)
        if comp < 25.0:
            continue
        ang = math.degrees(math.atan2(by - ay, bx - ax)) % 90.0
        fam_idx = -1
        for fi, fa in enumerate(fams):
            if min(abs(ang - fa), 90.0 - abs(ang - fa)) <= 5.0:
                fam_idx = fi
                break
        if fam_idx < 0:
            continue
        ux_s, uy_s = (bx - ax) / comp, (by - ay) / comp
        nx_s, ny_s = -uy_s, ux_s
        n_samp = max(2, int(comp / 40.0))
        for k in range(1, n_samp):
            t = k / n_samp
            mx, my = ax + (bx - ax) * t, ay + (by - ay) * t
            for sgn in (-1.0, 1.0):
                gx = int((mx + sgn * 18.0 * nx_s - x0) / cell)
                gy = int((my + sgn * 18.0 * ny_s - y0) / cell)
                if 0 <= gx < nx and 0 <= gy < ny:
                    pid = panel_id[gy * nx + gx]
                    if pid >= 0:
                        paineis[pid]["fam_scores"][fam_idx] += comp / n_samp

    for pn in paineis:
        mx_sc = max(pn["fam_scores"])
        pn["fam"] = pn["fam_scores"].index(mx_sc) if mx_sc > 0.0 else 0

    dados = {
        "fams": fams,
        "cell": cell,
        "x0": x0, "y0": y0,
        "nx": nx, "ny": ny,
        "grid": grid,
        "panel_id": panel_id,
        "paineis": paineis,
        "segs": list(vigas_segs) + pil_arestas,
    }
    _CACHE_MAPA_INTERNO["chave"] = chave
    _CACHE_MAPA_INTERNO["dados"] = dados
    return dados


def snappar_angulo_interno(vigas_segs, dx, dy, tol_snap=18.0):
    """
    Ajusta (snap) o angulo de um risco desenhado pelo usuario para a direcao
    estrutural real mais proxima (0°, 90°, 45°, 135°, etc.) dentro de tol_snap graus.
    """
    ang_raw = math.degrees(math.atan2(dy, dx)) % 180.0
    fams = _detectar_familias_angulares(vigas_segs) if vigas_segs else [0.0]
    cands = {0.0, 90.0}
    for fa in fams:
        cands.add(fa % 180.0)
        cands.add((fa + 90.0) % 180.0)
    melhor = ang_raw
    melhor_d = tol_snap
    for ca in cands:
        d = min(abs(ang_raw - ca), 180.0 - abs(ang_raw - ca))
        if d < melhor_d:
            melhor_d = d
            melhor = ca
    return melhor


def calcular_cotas_linha_interna(
    pilares_polys,
    vigas_segs,
    x1,
    y1,
    x2,
    y2,
    bbox=None,
    grupo="int_lin_1",
    tag="interno_manual",
):
    """
    Gera uma cadeia interna continua (vao | espessura viga | vao | ...) ao longo
    de um risco tracado pelo usuario de (x1, y1) ate (x2, y2).
    Faz snap automatico no angulo das vigas e estende automaticamente as pontas
    ate as faces internas das vigas onde o risco comecou e terminou.
    """
    dx, dy = float(x2) - float(x1), float(y2) - float(y1)
    if math.hypot(dx, dy) < 12.0:
        return []
    mapa = _obter_mapa_interno(pilares_polys, vigas_segs, bbox=bbox)
    if not mapa:
        return []

    ang = snappar_angulo_interno(vigas_segs, dx, dy, tol_snap=18.0)
    rad = math.radians(ang)
    ux, uy = math.cos(rad), math.sin(rad)
    vx, vy = -uy, ux

    v_scan = 0.5 * ((x1 * vx + y1 * vy) + (x2 * vx + y2 * vy))
    u1, u2 = x1 * ux + y1 * uy, x2 * ux + y2 * uy
    u_ini, u_fim = (u1, u2) if u1 <= u2 else (u2, u1)

    cell, x0, y0, nx, ny = mapa["cell"], mapa["x0"], mapa["y0"], mapa["nx"], mapa["ny"]
    grid, panel_id = mapa["grid"], mapa["panel_id"]

    def _cell_info(wx, wy):
        gx = int((wx - x0) / cell)
        gy = int((wy - y0) / cell)
        if 0 <= gx < nx and 0 <= gy < ny:
            idx = gy * nx + gx
            return grid[idx], panel_id[idx]
        return 2, -1

    # Encontra intersecoes da reta v = v_scan com faces perpendiculares e barreiras obliquas
    hits = []
    bars = []
    for ax, ay, bx, by in mapa["segs"]:
        comp = math.hypot(bx - ax, by - ay)
        if comp < 6.0:
            continue
        ua, va = ax * ux + ay * uy, ax * vx + ay * vy
        ub, vb = bx * ux + by * uy, bx * vx + by * vy
        du, dv = ub - ua, vb - va
        cos_r = abs(du) / comp
        vmin, vmax = (va, vb) if va <= vb else (vb, va)
        if vmin - 2.0 <= v_scan <= vmax + 2.0:
            u_h = ua + du * ((v_scan - va) / dv) if abs(dv) > 1e-6 else 0.5 * (ua + ub)
            if cos_r <= 0.16 and abs(dv) >= 6.0:
                hits.append(u_h)
            elif 0.18 < cos_r < 0.95 and comp >= 18.0:
                bars.append(u_h)

    if len(hits) < 2:
        return []
    hits.sort()
    mh = [hits[0]]
    for h_val in hits[1:]:
        if h_val - mh[-1] >= 4.0:
            mh.append(h_val)
    if len(mh) < 2:
        return []

    # Estende automaticamente o risco ate a face de viga anterior (<= u_ini) e posterior (>= u_fim)
    # para que o usuario possa comecar e terminar dentro das lajes sem precisar mirar no pixel exato!
    hits_esq = [h for h in mh if h <= u_ini + 2.0]
    hits_dir = [h for h in mh if h >= u_fim - 2.0]
    u_lim_esq = hits_esq[-1] if hits_esq else u_ini
    u_lim_dir = hits_dir[0] if hits_dir else u_fim
    mh_sel = [h for h in mh if u_lim_esq - 0.5 <= h <= u_lim_dir + 0.5]
    if len(mh_sel) < 2:
        return []

    runs = []
    cur = []
    for i in range(len(mh_sel) - 1):
        ua, ub = mh_sel[i], mh_sel[i + 1]
        span = ub - ua
        if any(ua + 2.5 < bu < ub - 2.5 for bu in bars):
            if cur:
                runs.append(cur)
                cur = []
            continue
        pids_hit = set()
        saiu = False
        for frac in (0.25, 0.5, 0.75):
            um = ua + span * frac
            g_v, pid_v = _cell_info(um * ux + v_scan * vx, um * uy + v_scan * vy)
            if g_v == 2:
                saiu = True
                break
            if pid_v >= 0:
                pids_hit.add(pid_v)
        if saiu:
            if cur:
                runs.append(cur)
                cur = []
            continue
        if pids_hit and span >= 20.0:
            cur.append(("vao", ua, ub))
        elif (not pids_hit) and 8.0 <= span <= 45.0:
            cur.append(("viga", ua, ub))
        else:
            if cur:
                runs.append(cur)
                cur = []
    if cur:
        runs.append(cur)

    # Limpa pontas de viga soltas (mas se o usuario riscou so uma viga isolada, mantem!)
    cotas_out = []
    for idx_r, r in enumerate(runs):
        rr = list(r)
        tem_vao = any(x[0] == "vao" for x in rr)
        if tem_vao:
            while rr and rr[0][0] == "viga":
                rr.pop(0)
            while rr and rr[-1][0] == "viga":
                rr.pop()
        if not rr:
            continue
        grp_r = grupo if len(runs) == 1 else "%s_%d" % (grupo, idx_r + 1)
        for _tp, ua, ub in rr:
            if abs(ub - ua) >= 5.0:
                cotas_out.append(_criar_item_cota_interna(ua, ub, v_scan, ux, uy, vx, vy, ang, grp_r, tag=tag))
    return cotas_out


def calcular_cotas_clique_laje(
    pilares_polys,
    vigas_segs,
    wx,
    wy,
    bbox=None,
    grupo_base="int_laje_1",
    tag="interno_manual",
    cotas_existentes=None,
):
    """
    Com 1 unico clique em (wx, wy) dentro de uma laje ou vazio, detecta o painel
    e cria as 2 cotas ortogonais internas desse painel no angulo real das vigas dele.
    Quando ha cotas existentes proximas em lajes adjacentes na mesma direcao, alinha
    automaticamente na mesma reta, insere a cota da espessura da viga divisoria e
    unifica tudo em uma unica cadeia continua.
    """
    mapa = _obter_mapa_interno(pilares_polys, vigas_segs, bbox=bbox)
    if not mapa or not mapa["paineis"]:
        return []

    cell, x0, y0, nx, ny = mapa["cell"], mapa["x0"], mapa["y0"], mapa["nx"], mapa["ny"]
    grid, panel_id = mapa["grid"], mapa["panel_id"]

    gx0 = int((wx - x0) / cell)
    gy0 = int((wy - y0) / cell)
    if not (0 <= gx0 < nx and 0 <= gy0 < ny):
        return []
    pid = panel_id[gy0 * nx + gx0]
    # Tolerancia de 1-2 celulas caso o usuario clique quase encostado na borda
    if pid < 0 and grid[gy0 * nx + gx0] != 2:
        for r_d in (1, 2):
            for dy_c in range(-r_d, r_d + 1):
                for dx_c in range(-r_d, r_d + 1):
                    nx_c, ny_c = gx0 + dx_c, gy0 + dy_c
                    if 0 <= nx_c < nx and 0 <= ny_c < ny and panel_id[ny_c * nx + nx_c] >= 0:
                        pid = panel_id[ny_c * nx + nx_c]
                        break
                if pid >= 0:
                    break
            if pid >= 0:
                break
    if pid < 0:
        return []

    pn = mapa["paineis"][pid]
    fam_ang = mapa["fams"][pn["fam"]]

    def _cell_info(px, py):
        gx = int((px - x0) / cell)
        gy = int((py - y0) / cell)
        if 0 <= gx < nx and 0 <= gy < ny:
            idx = gy * nx + gx
            return grid[idx], panel_id[idx]
        return 2, -1

    def _preparar_segs_ang(ang):
        rad = math.radians(ang)
        ux, uy = math.cos(rad), math.sin(rad)
        vx, vy = -uy, ux
        perp_segs = []
        bar_segs = []
        for ax, ay, bx, by in mapa["segs"]:
            comp = math.hypot(bx - ax, by - ay)
            if comp < 6.0:
                continue
            ua, va = ax * ux + ay * uy, ax * vx + ay * vy
            ub, vb = bx * ux + by * uy, bx * vx + by * vy
            du, dv = ub - ua, vb - va
            cos_r = abs(du) / comp
            vmin, vmax = (va, vb) if va <= vb else (vb, va)
            if cos_r <= 0.16 and abs(dv) >= 6.0:
                perp_segs.append((vmin, vmax, ua, va, ub, vb))
            elif 0.18 < cos_r < 0.95 and comp >= 18.0:
                bar_segs.append((vmin, vmax, ua, va, ub, vb))
        return ux, uy, vx, vy, perp_segs, bar_segs

    def _achar_vao_em_v(vc, u_click, ux, uy, vx, vy, perp_segs, bar_segs):
        hits = []
        for vmin, vmax, ua, va, ub, vb in perp_segs:
            if vmin - 2.0 <= vc <= vmax + 2.0:
                dv = vb - va
                u_h = ua + (ub - ua) * ((vc - va) / dv) if abs(dv) > 1e-6 else 0.5 * (ua + ub)
                hits.append(u_h)
        if len(hits) < 2:
            return None
        hits.sort()
        mh = [hits[0]]
        for hv in hits[1:]:
            if hv - mh[-1] >= 4.0:
                mh.append(hv)
        bars = []
        for vmin, vmax, ua, va, ub, vb in bar_segs:
            if vmin - 1.5 <= vc <= vmax + 1.5:
                dv = vb - va
                if abs(dv) > 1e-6:
                    bars.append(ua + (ub - ua) * ((vc - va) / dv))

        melhor = None
        for i in range(len(mh) - 1):
            ua, ub = mh[i], mh[i + 1]
            span = ub - ua
            if span < 20.0:
                continue
            if any(ua + 2.5 < bu < ub - 2.5 for bu in bars):
                continue
            um = 0.5 * (ua + ub)
            g_m, pid_m = _cell_info(um * ux + vc * vx, um * uy + vc * vy)
            if g_m == 2 or pid_m != pid:
                continue
            g1, p1 = _cell_info((ua + 0.25 * span) * ux + vc * vx, (ua + 0.25 * span) * uy + vc * vy)
            g2, p2 = _cell_info((ua + 0.75 * span) * ux + vc * vx, (ua + 0.75 * span) * uy + vc * vy)
            if g1 == 2 or g2 == 2 or (p1 != pid and p2 != pid):
                continue
            contem_click = (ua <= u_click <= ub)
            score = (1000.0 if contem_click else 0.0) + span
            if melhor is None or score > melhor[0]:
                melhor = (score, ua, ub, vc)
        return melhor[1:] if melhor is not None else None

    def _eh_viga_entre(ua_gap, ub_gap, vc, ux, uy, vx, vy):
        """Confirma que o trecho [ua_gap, ub_gap] em v=vc e uma viga/pilar divisorio (nao vazio/externo)."""
        gap = ub_gap - ua_gap
        if not (6.0 <= gap <= 55.0):
            return False
        um = 0.5 * (ua_gap + ub_gap)
        g_m, pid_m = _cell_info(um * ux + vc * vx, um * uy + vc * vy)
        if g_m == 2 or pid_m >= 0:
            return False
        return True

    def _tentar_conectar_existente(ang, v_pref, u_click, ux, uy, vx, vy, perp_segs, bar_segs):
        """
        Procura cadeias existentes na mesma direcao cuja linha passe dentro do painel clicado
        e fique imediatamente separada por uma viga divisoria (6..55 cm).
        Retorna (ua, ub, vc, pontes_viga, grp_destino, grps_unificar) ou None.
        """
        if not cotas_existentes:
            return None
        vs_p = [px * vx + py * vy for px, py in pn["pts"]]
        vmin_p, vmax_p = min(vs_p), max(vs_p)

        # Coleta cotas existentes paralelas a ang agrupadas por coordenada v_ce
        linhas_ext = []  # lista de {"v": float, "itens": [(u1, u2, grp), ...]}
        for ce in cotas_existentes:
            if not ce.get("ativo", True) or ce.get("eh_geral"):
                continue
            dx_e = float(ce["x2"]) - float(ce["x1"])
            dy_e = float(ce["y2"]) - float(ce["y1"])
            if math.hypot(dx_e, dy_e) < 5.0:
                continue
            ang_e = math.degrees(math.atan2(dy_e, dx_e)) % 180.0
            if min(abs(ang_e - ang), 180.0 - abs(ang_e - ang)) > 3.0:
                continue
            v_ce = float(ce["x3"]) * vx + float(ce["y3"]) * vy
            if not (vmin_p - 4.0 <= v_ce <= vmax_p + 4.0):
                continue
            u1_e = float(ce["x1"]) * ux + float(ce["y1"]) * uy
            u2_e = float(ce["x2"]) * ux + float(ce["y2"]) * uy
            if u2_e < u1_e:
                u1_e, u2_e = u2_e, u1_e
            grp_e = ce.get("grupo") or ""
            encaixou = False
            for ln in linhas_ext:
                if abs(ln["v"] - v_ce) <= 2.0:
                    ln["itens"].append((u1_e, u2_e, grp_e))
                    encaixou = True
                    break
            if not encaixou:
                linhas_ext.append({"v": v_ce, "itens": [(u1_e, u2_e, grp_e)]})

        if not linhas_ext:
            return None

        # Prioriza a linha existente mais proxima de onde o usuario clicou
        linhas_ext.sort(key=lambda ln: abs(ln["v"] - v_pref))

        for ln in linhas_ext:
            vc = ln["v"]
            vao = _achar_vao_em_v(vc, u_click, ux, uy, vx, vy, perp_segs, bar_segs)
            if vao is None:
                continue
            ua, ub, _vc = vao
            span_n = ub - ua

            # Se ja existe uma cota cobrindo praticamente este mesmo vao nesta linha, nao duplica
            ja_coberto = False
            for u1_e, u2_e, _g in ln["itens"]:
                inter = min(ub, u2_e) - max(ua, u1_e)
                if inter >= 0.55 * span_n:
                    ja_coberto = True
                    break
            if ja_coberto:
                continue

            # Procura vizinho imediato a esquerda (u2_e <= ua) e a direita (u1_e >= ub)
            viz_esq = None
            for u1_e, u2_e, grp_e in ln["itens"]:
                gap = ua - u2_e
                if 6.0 <= gap <= 55.0:
                    if viz_esq is None or gap < viz_esq[0]:
                        viz_esq = (gap, u2_e, ua, grp_e)

            viz_dir = None
            for u1_e, u2_e, grp_e in ln["itens"]:
                gap = u1_e - ub
                if 6.0 <= gap <= 55.0:
                    if viz_dir is None or gap < viz_dir[0]:
                        viz_dir = (gap, ub, u1_e, grp_e)

            pontes = []
            grps = []
            if viz_esq is not None and _eh_viga_entre(viz_esq[1], viz_esq[2], vc, ux, uy, vx, vy):
                pontes.append((viz_esq[1], viz_esq[2]))
                if viz_esq[3]:
                    grps.append(viz_esq[3])
            if viz_dir is not None and _eh_viga_entre(viz_dir[1], viz_dir[2], vc, ux, uy, vx, vy):
                pontes.append((viz_dir[1], viz_dir[2]))
                if viz_dir[3] and viz_dir[3] not in grps:
                    grps.append(viz_dir[3])

            if pontes:
                grp_dest = grps[0] if grps else None
                return ua, ub, vc, pontes, grp_dest, grps

        return None

    cotas_out = []
    for suf, ang in (("u", fam_ang), ("v", (fam_ang + 90.0) % 180.0)):
        ux, uy, vx, vy, perp_segs, bar_segs = _preparar_segs_ang(ang)
        u_click = wx * ux + wy * uy
        v_pref = wx * vx + wy * vy

        # 1) Tenta alinhar e conectar com cadeia de laje vizinha ja cotada (cotando a viga divisoria)
        con = _tentar_conectar_existente(ang, v_pref, u_click, ux, uy, vx, vy, perp_segs, bar_segs)
        if con is not None:
            ua, ub, vc, pontes, grp_dest, grps_unif = con
            grp_nm = grp_dest or ("%s_%s" % (grupo_base, suf))
            for ga, gb in pontes:
                c_ponte = _criar_item_cota_interna(ga, gb, vc, ux, uy, vx, vy, ang, grp_nm, tag=tag)
                if len(grps_unif) > 1:
                    c_ponte["_unificar_grupos"] = list(grps_unif)
                cotas_out.append(c_ponte)
            c_vao = _criar_item_cota_interna(ua, ub, vc, ux, uy, vx, vy, ang, grp_nm, tag=tag)
            if len(grps_unif) > 1:
                c_vao["_unificar_grupos"] = list(grps_unif)
            cotas_out.append(c_vao)
            continue

        # 2) Caso nao haja vizinha alinhavel nesta direcao, cria cota normal do painel clicado
        vs_p = [px * vx + py * vy for px, py in pn["pts"]]
        vmin_p, vmax_p = min(vs_p), max(vs_p)
        cands_v = [v_pref] + [vmin_p + (vmax_p - vmin_p) * f for f in (0.50, 0.40, 0.60, 0.30, 0.70)]
        achou = None
        for vc in cands_v:
            achou = _achar_vao_em_v(vc, u_click, ux, uy, vx, vy, perp_segs, bar_segs)
            if achou is not None:
                break
        if achou is not None:
            ua, ub, vc = achou
            cotas_out.append(
                _criar_item_cota_interna(
                    ua, ub, vc, ux, uy, vx, vy, ang, "%s_%s" % (grupo_base, suf), tag=tag
                )
            )
    return cotas_out


def tem_cubetas_nivel_208(dwg):
    """Verifica rapidamente se o DWG possui cubetas de laje nervurada (Nivel 208)."""
    if TQSDwg is None:
        return False
    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if dwg.iterator.level == 208 and tipo in (TQSDwg.DWGTYPE_BLOCKBEGIN, TQSDwg.DWGTYPE_POLYLINE):
            return True
    return False


def cotar_interno(self, arredondar_valores=True):
    """
    Gera a cotagem interna da planta de formas:
      - Em lajes nervuradas com cubetas (Nivel 208): identifica automaticamente
        todos os capiteis/macicos internos ao redor dos pilares e cria as cadeias
        horizontais e verticais de capiteis + cotas locais dos pilares.
      - Em formas convencionais (quadradas, em L/U ou inclinadas a 45°/135°/etc.):
        gera cadeias internas continuas em todas as direcoes estruturais da planta
        incluindo vaos livres e espessuras das vigas internas atravessadas.
    """
    self.configurar_estilo()

    cubetas = []
    pilares_bbox = []
    pilares_polys = []
    vigas_segs = []
    textos_bg = []
    segs_vert = []   # (x, y_min, y_max)
    segs_horiz = []  # (y, x_min, x_max)

    in_208 = 0
    cur_pts_208 = []

    self.dwg.iterator.Begin()
    while True:
        tipo = self.dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        nivel = self.dwg.iterator.level

        # Coleta cubetas em blocos do nivel 208 (padrao TQS laje nervurada)
        if tipo == TQSDwg.DWGTYPE_BLOCKBEGIN and nivel == 208:
            in_208 += 1
            if in_208 == 1:
                cur_pts_208 = []
            continue
        elif tipo == TQSDwg.DWGTYPE_BLOCKEND and in_208 > 0:
            in_208 -= 1
            if in_208 == 0 and cur_pts_208:
                xs = [p[0] for p in cur_pts_208]
                ys = [p[1] for p in cur_pts_208]
                if (max(xs) - min(xs)) >= 15.0 and (max(ys) - min(ys)) >= 15.0:
                    cubetas.append((min(xs), min(ys), max(xs), max(ys)))
            continue
        elif in_208 > 0:
            if tipo == TQSDwg.DWGTYPE_POLYLINE:
                cur_pts_208.extend(
                    self.dwg.iterator.GetPolylinePt(i) for i in range(self.dwg.iterator.xySize)
                )
            elif tipo == TQSDwg.DWGTYPE_LINE:
                cur_pts_208.append((self.dwg.iterator.x1, self.dwg.iterator.y1))
                cur_pts_208.append((self.dwg.iterator.x2, self.dwg.iterator.y2))
            continue

        if self.dwg.iterator.inBlock != 0:
            if tipo == TQSDwg.DWGTYPE_POLYLINE and nivel == 208:
                pts = [self.dwg.iterator.GetPolylinePt(i) for i in range(self.dwg.iterator.xySize)]
                if pts:
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    if (max(xs) - min(xs)) >= 15.0 and (max(ys) - min(ys)) >= 15.0:
                        cubetas.append((min(xs), min(ys), max(xs), max(ys)))
            continue

        if tipo == TQSDwg.DWGTYPE_POLYLINE:
            pts = [self.dwg.iterator.GetPolylinePt(i) for i in range(self.dwg.iterator.xySize)]
            if not pts:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            dx_b = max(xs) - min(xs)
            dy_b = max(ys) - min(ys)
            if nivel == 208 and dx_b >= 15.0 and dy_b >= 15.0:
                cubetas.append((min(xs), min(ys), max(xs), max(ys)))
            elif nivel in (2, 3, 4, 5, 244) and len(pts) >= 3 and 8.0 <= dx_b <= 250.0 and 8.0 <= dy_b <= 250.0:
                if nivel in (3, 4, 5):
                    pilares_bbox.append((min(xs), min(ys), max(xs), max(ys)))
                pilares_polys.append(pts)
            elif nivel in (1, 2, 201):
                for k in range(len(pts) - 1):
                    x1, y1 = pts[k]
                    x2, y2 = pts[k + 1]
                    if math.hypot(x2 - x1, y2 - y1) >= 8.0:
                        vigas_segs.append((x1, y1, x2, y2))
                    dx = abs(x2 - x1)
                    dy = abs(y2 - y1)
                    if dy >= 25.0 and dx <= 0.15 * dy:
                        segs_vert.append((0.5 * (x1 + x2), min(y1, y2), max(y1, y2)))
                    elif dx >= 25.0 and dy <= 0.15 * dx:
                        segs_horiz.append((0.5 * (y1 + y2), min(x1, x2), max(x1, x2)))
        elif tipo == TQSDwg.DWGTYPE_LINE and nivel in (1, 2, 201):
            x1, y1 = self.dwg.iterator.x1, self.dwg.iterator.y1
            x2, y2 = self.dwg.iterator.x2, self.dwg.iterator.y2
            if math.hypot(x2 - x1, y2 - y1) >= 8.0:
                vigas_segs.append((x1, y1, x2, y2))
            dx = abs(x2 - x1)
            dy = abs(y2 - y1)
            if dy >= 25.0 and dx <= 0.15 * dy:
                segs_vert.append((0.5 * (x1 + x2), min(y1, y2), max(y1, y2)))
            elif dx >= 25.0 and dy <= 0.15 * dx:
                segs_horiz.append((0.5 * (y1 + y2), min(x1, x2), max(x1, x2)))
        elif tipo == TQSDwg.DWGTYPE_TEXT and nivel in (8, 9, 10, 11, 12, 13, 216, 226):
            txt = (self.dwg.iterator.text or "").strip()
            if txt:
                textos_bg.append((
                    float(self.dwg.iterator.x1),
                    float(self.dwg.iterator.y1),
                    float(self.dwg.iterator.textHeight or 12.0),
                    float(self.dwg.iterator.textAngle or 0.0),
                    txt,
                    "L",
                ))

    # Identifica capiteis/macicos internos a partir da abertura nas cubetas ao redor de cada pilar
    capiteis = []
    if cubetas and pilares_bbox:
        for px0, py0, px1, py1 in pilares_bbox:
            esq_cands = [c[2] for c in cubetas if c[1] < py1 + 20.0 and c[3] > py0 - 20.0 and c[2] <= px0 + 2.0 and (px0 - c[2]) <= 350.0]
            dir_cands = [c[0] for c in cubetas if c[1] < py1 + 20.0 and c[3] > py0 - 20.0 and c[0] >= px1 - 2.0 and (c[0] - px1) <= 350.0]
            inf_cands = [c[3] for c in cubetas if c[0] < px1 + 20.0 and c[2] > px0 - 20.0 and c[3] <= py0 + 2.0 and (py0 - c[3]) <= 350.0]
            sup_cands = [c[1] for c in cubetas if c[0] < px1 + 20.0 and c[2] > px0 - 20.0 and c[1] >= py1 - 2.0 and (c[1] - py1) <= 350.0]
            if not (esq_cands and dir_cands and inf_cands and sup_cands):
                continue
            cx0 = max(esq_cands)
            cx1 = min(dir_cands)
            cy0 = max(inf_cands)
            cy1 = min(sup_cands)
            if 60.0 <= (cx1 - cx0) <= 600.0 and 60.0 <= (cy1 - cy0) <= 600.0:
                capiteis.append({
                    "p": (px0, py0, px1, py1),
                    "c": (cx0, cy0, cx1, cy1),
                    "pcx": 0.5 * (px0 + px1),
                    "pcy": 0.5 * (py0 + py1),
                })

    # Se nao for laje nervurada com capiteis internos, usa o novo motor multi-angulo continuo
    if not capiteis:
        cotas_int = calcular_cotas_interno_automatico(
            pilares_polys, vigas_segs, textos_bg=textos_bg
        )
        total_criadas = 0
        for c in cotas_int:
            ori = c["orient"]
            x1, y1 = float(c["x1"]), float(c["y1"])
            x2, y2 = float(c["x2"]), float(c["y2"])
            x3, y3 = float(c["x3"]), float(c["y3"])
            if ori == "H":
                criar_dim_horizontal(self.dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar_valores)
            elif ori == "V":
                criar_dim_vertical(self.dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar_valores)
            else:
                criar_dim_alinhada(self.dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar_valores)
            total_criadas += 1
        if arredondar_valores and total_criadas > 0:
            aplicar_arredondamento_cotas(self.dwg)
        self.cotas_existentes = coletar_cotas_existentes(self.dwg)
        return total_criadas

    total_criadas = 0

    # -----------------------------------------------------------------
    # 1. LINHAS HORIZONTAIS DE CAPITEIS (CADEIA CONTINUA + LOCAL PILAR)
    # -----------------------------------------------------------------
    capiteis_y = sorted(capiteis, key=lambda d: d["pcy"], reverse=True)
    linhas_h = []
    for cap in capiteis_y:
        alocado = False
        for grupo in linhas_h:
            if abs(cap["pcy"] - grupo[0]["pcy"]) <= 60.0:
                grupo.append(cap)
                alocado = True
                break
        if not alocado:
            linhas_h.append([cap])

    for grupo in linhas_h:
        grupo.sort(key=lambda d: d["pcx"])
        y_ref_sup = min(d["c"][3] for d in grupo)
        y_pil_sup = max(d["p"][3] for d in grupo)
        y_loc = y_pil_sup + 22.0
        y_chain = max(y_loc + 32.0, y_ref_sup - 45.0)
        if y_chain > y_ref_sup - 12.0:
            y_chain = y_ref_sup - 18.0

        x_min_cap = grupo[0]["c"][0]
        x_max_cap = grupo[-1]["c"][2]

        # Coleta TODAS as faces verticais de vigas que cruzam y_chain (perimetro + vigas/juntas internas)
        vx_raw = sorted(x for (x, y0, y1) in segs_vert if y0 - 1.5 <= y_chain <= y1 + 1.5)
        vx_u = []
        for xv in vx_raw:
            if not vx_u or xv - vx_u[-1] >= 1.8:
                vx_u.append(xv)

        esq_vigas = [x for x in vx_u if x < x_min_cap - 5.0]
        dir_vigas = [x for x in vx_u if x > x_max_cap + 5.0]

        pts_chain_h = []
        if esq_vigas:
            # Inclui face interna da viga de perimetro esquerda + faces externas/juntas adjacentes (2..55 cm)
            ext_e = [esq_vigas[-1]]
            for k_e in range(len(esq_vigas) - 2, max(-1, len(esq_vigas) - 5), -1):
                if 2.0 <= (ext_e[-1] - esq_vigas[k_e]) <= 55.0:
                    ext_e.append(esq_vigas[k_e])
                else:
                    break
            pts_chain_h.extend(reversed(ext_e))
        for d in grupo:
            pts_chain_h.append(d["c"][0])
            pts_chain_h.append(d["c"][2])
        if dir_vigas:
            # Inclui face interna da viga de perimetro direita + faces externas/juntas adjacentes (2..55 cm)
            ext_d = [dir_vigas[0]]
            for k_d in range(1, min(len(dir_vigas), 4)):
                if 2.0 <= (dir_vigas[k_d] - ext_d[-1]) <= 55.0:
                    ext_d.append(dir_vigas[k_d])
                else:
                    break
            pts_chain_h.extend(ext_d)

        # Tambem inclui todas as faces de vigas/juntas internas atravessadas pela cadeia horizontal
        if len(pts_chain_h) >= 2:
            x_ini_c, x_fim_c = min(pts_chain_h), max(pts_chain_h)
            for xv in vx_u:
                if x_ini_c + 2.0 < xv < x_fim_c - 2.0:
                    if not any(abs(xv - xp) < 2.0 for xp in pts_chain_h):
                        pts_chain_h.append(xv)
            pts_chain_h.sort()

        total_criadas += cotar_cadeia_horizontal(
            self.dwg, pts_chain_h, y_chain, y_chain,
            self.cotas_existentes, arredondar_valores=arredondar_valores
        )

        for d in grupo:
            px0, py0, px1, py1 = d["p"]
            cx0, cy0, cx1, cy1 = d["c"]
            y_l = min(y_chain - 24.0, py1 + 22.0)
            if y_l <= py1 + 6.0:
                y_l = py1 + 14.0
            total_criadas += cotar_cadeia_horizontal(
                self.dwg, [cx0, px0, px1, cx1], y_l, y_l,
                self.cotas_existentes, arredondar_valores=arredondar_valores
            )

    # -----------------------------------------------------------------
    # 2. COLUNAS VERTICAIS DE CAPITEIS (CADEIA CONTINUA + LOCAL PILAR)
    # -----------------------------------------------------------------
    capiteis_x = sorted(capiteis, key=lambda d: d["pcx"])
    colunas_v = []
    for cap in capiteis_x:
        alocado = False
        for grupo in colunas_v:
            if abs(cap["pcx"] - grupo[0]["pcx"]) <= 60.0:
                grupo.append(cap)
                alocado = True
                break
        if not alocado:
            colunas_v.append([cap])

    for grupo in colunas_v:
        grupo.sort(key=lambda d: d["pcy"])
        x_ref_esq = max(d["c"][0] for d in grupo)
        x_pil_esq = min(d["p"][0] for d in grupo)
        x_loc = x_pil_esq - 27.0
        x_chain = min(x_loc - 36.0, x_ref_esq + 44.0)
        if x_chain < x_ref_esq + 12.0:
            x_chain = x_ref_esq + 18.0

        y_min_cap = grupo[0]["c"][1]
        y_max_cap = grupo[-1]["c"][3]

        # Coleta TODAS as faces horizontais de vigas que cruzam x_chain (perimetro + vigas/juntas internas)
        hy_raw = sorted(y for (y, x0, x1) in segs_horiz if x0 - 1.5 <= x_chain <= x1 + 1.5)
        hy_u = []
        for yv in hy_raw:
            if not hy_u or yv - hy_u[-1] >= 1.8:
                hy_u.append(yv)

        inf_vigas = [y for y in hy_u if y < y_min_cap - 5.0]
        sup_vigas = [y for y in hy_u if y > y_max_cap + 5.0]

        pts_chain_v = []
        if inf_vigas:
            ext_i = [inf_vigas[-1]]
            for k_i in range(len(inf_vigas) - 2, max(-1, len(inf_vigas) - 5), -1):
                if 2.0 <= (ext_i[-1] - inf_vigas[k_i]) <= 55.0:
                    ext_i.append(inf_vigas[k_i])
                else:
                    break
            pts_chain_v.extend(reversed(ext_i))
        for d in grupo:
            pts_chain_v.append(d["c"][1])
            pts_chain_v.append(d["c"][3])
        if sup_vigas:
            ext_s = [sup_vigas[0]]
            for k_s in range(1, min(len(sup_vigas), 4)):
                if 2.0 <= (sup_vigas[k_s] - ext_s[-1]) <= 55.0:
                    ext_s.append(sup_vigas[k_s])
                else:
                    break
            pts_chain_v.extend(ext_s)

        # Tambem inclui todas as faces de vigas/juntas internas atravessadas pela cadeia vertical
        if len(pts_chain_v) >= 2:
            y_ini_c, y_fim_c = min(pts_chain_v), max(pts_chain_v)
            for yv in hy_u:
                if y_ini_c + 2.0 < yv < y_fim_c - 2.0:
                    if not any(abs(yv - yp) < 2.0 for yp in pts_chain_v):
                        pts_chain_v.append(yv)
            pts_chain_v.sort()

        total_criadas += cotar_cadeia_vertical(
            self.dwg, pts_chain_v, x_chain, x_chain,
            self.cotas_existentes, arredondar_valores=arredondar_valores
        )

        for d in grupo:
            px0, py0, px1, py1 = d["p"]
            cx0, cy0, cx1, cy1 = d["c"]
            x_l = max(x_chain + 24.0, px0 - 27.0)
            if x_l >= px0 - 6.0:
                x_l = px0 - 14.0
            total_criadas += cotar_cadeia_vertical(
                self.dwg, [cy0, py0, py1, cy1], x_l, x_l,
                self.cotas_existentes, arredondar_valores=arredondar_valores
            )

    if arredondar_valores:
        aplicar_arredondamento_cotas(self.dwg)
    self.cotas_existentes = coletar_cotas_existentes(self.dwg)
    return total_criadas
