# -*- coding: utf-8 -*-
"""
Motor unificado de cotagem de perimetro (Manual no TQS, Por Area no Preview e Automatico):
  - Pure-Python (zero dependencia de TQSDwg no calculo geometrico), permitindo rodar:
      1) Direto no DWG (modo Automatico e modo Manual por retangulo no EAG)
      2) Ao vivo dentro do Canvas de Pre-visualizacao (dialogo_ui.py)
  - Detecta automaticamente a direcao dominante de cada lado (horizontal, vertical,
    45 graus ou qualquer angulo inclinado).
  - Prioriza faces de pilares (Niveis 2, 3, 4, 244) e vigas transversais reais (10-35 cm),
    mesclando mudancas de secao e eliminando micro-cotas (< 10 cm).
  - Gera 2 linhas paralelas: Linha 1 (parciais face-a-face) + Linha 2 (cota geral por fora).
"""
import math

try:
    from TQS import TQSDwg, TQSEag
except Exception:
    TQSDwg = None
    TQSEag = None

from .arredondar import arredondar_valor_cota, formatar_valor_cota
from .tqs_dim import (
    configurar_estilo_cotas,
    criar_dim_alinhada,
    criar_dim_horizontal,
    criar_dim_vertical,
)


def _clip_segmento_retangulo(ax, ay, bx, by, rxmin, rymin, rxmax, rymax):
    """Recorta segmento (ax,ay)-(bx,by) ao retangulo (Liang-Barsky). Retorna (cx1,cy1,cx2,cy2) ou None."""
    dx = bx - ax
    dy = by - ay
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, ax - rxmin),
        (dx, rxmax - ax),
        (-dy, ay - rymin),
        (dy, rymax - ay),
    ):
        if abs(p) < 1e-9:
            if q < 0.0:
                return None
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return None
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return None
                if r < t1:
                    t1 = r
    return (ax + t0 * dx, ay + t0 * dy, ax + t1 * dx, ay + t1 * dy)


def _poligono_toca_retangulo(pts, rxmin, rymin, rxmax, rymax):
    """Retorna True se o poligono tiver vertice dentro do retangulo ou aresta cruzando-o."""
    if not pts:
        return False
    pxs = [p[0] for p in pts]
    pys = [p[1] for p in pts]
    if max(pxs) < rxmin or min(pxs) > rxmax or max(pys) < rymin or min(pys) > rymax:
        return False
    for px, py in pts:
        if rxmin <= px <= rxmax and rymin <= py <= rymax:
            return True
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if _clip_segmento_retangulo(x1, y1, x2, y2, rxmin, rymin, rxmax, rymax) is not None:
            return True
    return False


def _extrair_toda_geometria_dwg(dwg):
    """
    Extrai TODOS os pilares (Niveis 2, 3, 4, 244) e segmentos de vigas/bordas
    (Niveis 1, 2, 3, 201) da planta de formas.
    Retorna (pilares, segmentos_brutos) onde:
      - pilares: lista de poligonos [[(x,y), ...], ...]
      - segmentos_brutos: lista de (ax, ay, bx, by)
    """
    pilares = []
    segmentos = []

    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if dwg.iterator.inBlock != 0:
            continue

        nivel = dwg.iterator.level
        if nivel not in (1, 2, 3, 4, 201, 244):
            continue

        if tipo == TQSDwg.DWGTYPE_LINE and nivel in (1, 2, 3, 201):
            ax, ay = float(dwg.iterator.x1), float(dwg.iterator.y1)
            bx, by = float(dwg.iterator.x2), float(dwg.iterator.y2)
            if math.hypot(bx - ax, by - ay) >= 3.0:
                segmentos.append((ax, ay, bx, by))

        elif tipo == TQSDwg.DWGTYPE_POLYLINE:
            npts = dwg.iterator.xySize
            if npts < 2:
                continue
            pts = [tuple(map(float, dwg.iterator.GetPolylinePt(i))) for i in range(npts)]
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
                pilares.append(pts)
            else:
                for k in range(npts - 1):
                    ax, ay = pts[k]
                    bx, by = pts[k + 1]
                    if math.hypot(bx - ax, by - ay) >= 3.0:
                        segmentos.append((ax, ay, bx, by))

    return pilares, segmentos


def _filtrar_elementos_na_area(pilares_todos, segmentos_todos, rxmin, rymin, rxmax, rymax):
    """Filtra pilares e segmentos brutos que interceptam o retangulo (rxmin,rymin,rxmax,rymax)."""
    pilares = [pts for pts in pilares_todos if _poligono_toca_retangulo(pts, rxmin, rymin, rxmax, rymax)]
    segmentos = []
    for seg in segmentos_todos:
        ax, ay, bx, by = float(seg[0]), float(seg[1]), float(seg[2]), float(seg[3])
        clipped = _clip_segmento_retangulo(ax, ay, bx, by, rxmin, rymin, rxmax, rymax)
        if clipped is not None:
            segmentos.append((ax, ay, bx, by, clipped))
    return pilares, segmentos


def _determinar_eixo_dominante(pilares, segmentos, rxmin, rymin, rxmax, rymax):
    """
    Calcula o vetor unitario (ux, uy) da direcao dominante do trecho de perimetro selecionado.
    Funciona para trechos horizontais, verticais ou inclinados em qualquer angulo.
    """
    bins = [0.0] * 180
    amostras = []
    for ax, ay, bx, by, clipped in segmentos:
        cx1, cy1, cx2, cy2 = clipped
        comp_clip = math.hypot(cx2 - cx1, cy2 - cy1)
        if comp_clip < 8.0:
            continue
        ang = math.degrees(math.atan2(by - ay, bx - ax)) % 180.0
        b = int(round(ang)) % 180
        bins[b] += comp_clip
        bins[(b - 1) % 180] += comp_clip * 0.35
        bins[(b + 1) % 180] += comp_clip * 0.35
        amostras.append((ang, comp_clip))

    melhor_ang = None
    if amostras:
        b_top = max(range(180), key=lambda i: bins[i])
        if bins[b_top] >= 15.0:
            s2 = 0.0
            c2 = 0.0
            for ang, w in amostras:
                diff = abs((ang - b_top + 90.0) % 180.0 - 90.0)
                if diff <= 4.0:
                    rad2 = math.radians(2.0 * ang)
                    s2 += w * math.sin(rad2)
                    c2 += w * math.cos(rad2)
            if math.hypot(s2, c2) > 1e-6:
                melhor_ang = (0.5 * math.degrees(math.atan2(s2, c2))) % 180.0

    if melhor_ang is None and len(pilares) >= 2:
        centros = [
            (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
            for pts in pilares
        ]
        best_d = 0.0
        best_pair = None
        for i in range(len(centros)):
            for j in range(i + 1, len(centros)):
                d = math.hypot(centros[j][0] - centros[i][0], centros[j][1] - centros[i][1])
                if d > best_d:
                    best_d = d
                    best_pair = (centros[i], centros[j])
        if best_pair and best_d >= 10.0:
            melhor_ang = math.degrees(math.atan2(
                best_pair[1][1] - best_pair[0][1],
                best_pair[1][0] - best_pair[0][0]
            )) % 180.0

    if melhor_ang is None:
        melhor_ang = 0.0 if (rxmax - rxmin) >= (rymax - rymin) else 90.0

    if melhor_ang <= 0.8 or melhor_ang >= 179.2:
        return (1.0, 0.0)
    if abs(melhor_ang - 90.0) <= 0.8:
        return (0.0, 1.0)

    rad = math.radians(melhor_ang)
    return (math.cos(rad), math.sin(rad))


def _agrupar_pontos_u(valores_u, tolerancia=1.8):
    """Ordena e agrupa coordenadas u muito proximas."""
    if not valores_u:
        return []
    ordenados = sorted(float(u) for u in valores_u)
    grupos = [[ordenados[0]]]
    for u in ordenados[1:]:
        if abs(u - grupos[-1][-1]) <= tolerancia:
            grupos[-1].append(u)
        else:
            grupos.append([u])
    return [sum(g) / len(g) for g in grupos]


def _mesclar_intervalos_sobrepostos(intervalos, folga=2.0):
    """Mescla intervalos [u_lo, u_hi] sobrepostos ou encostados (ex: pilar com mudanca de secao)."""
    if not intervalos:
        return []
    ord_int = sorted((float(a), float(b)) for a, b in intervalos)
    res = [list(ord_int[0])]
    for a, b in ord_int[1:]:
        if a <= res[-1][1] + folga:
            if b > res[-1][1]:
                res[-1][1] = b
        else:
            res.append([a, b])
    return [(a, b) for a, b in res]


def _filtrar_pontos_com_prioridade(pontos_prioritarios, pontos_secundarios, min_vao=10.0, tol_mescla=2.5):
    """Prioriza faces de pilares/bordas e descarta micro-cotas/rebarbas (< min_vao)."""
    pri = _agrupar_pontos_u(pontos_prioritarios, tolerancia=tol_mescla)
    if len(pri) >= 3:
        limpos = [pri[0]]
        for u in pri[1:-1]:
            if (u - limpos[-1]) >= 8.0 and (pri[-1] - u) >= 8.0:
                limpos.append(u)
        limpos.append(pri[-1])
        pri = limpos

    sec = _agrupar_pontos_u(pontos_secundarios, tolerancia=tol_mescla)
    finais = list(pri)
    for us in sec:
        if all(abs(us - up) >= min_vao for up in finais):
            finais.append(us)
    finais.sort()
    return finais


def _construir_cotas_no_eixo(
    pilares,
    segmentos,
    ux,
    uy,
    nx,
    ny,
    v_cota1,
    incluir_geral=True,
    espacamento_geral=36.0,
    rbox=None,
    grupo="",
):
    """
    Nucleo geometrico puro: dado pilares, segmentos recortados, eixo (ux, uy), normal externa (nx, ny)
    e coordenada v_cota1 da 1a linha de cota, retorna a lista de dicts de cotas (parciais + geral).
    """
    pts_todos = []
    for pts in pilares:
        pts_todos.extend(pts)
    for _ax, _ay, _bx, _by, clipped in segmentos:
        pts_todos.append((clipped[0], clipped[1]))
        pts_todos.append((clipped[2], clipped[3]))
    if not pts_todos:
        return []

    v_ext = max(p[0] * nx + p[1] * ny for p in pts_todos)
    v_cota2 = float(v_cota1) + float(espacamento_geral)

    # 1) Pilares visiveis no perimetro (aceita degraus/descidas; remove pilares escondidos atras de outro)
    cand_pilares = []
    for pts in pilares:
        vs_p = [p[0] * nx + p[1] * ny for p in pts]
        us_p = [p[0] * ux + p[1] * uy for p in pts]
        u_lo, u_hi = min(us_p), max(us_p)
        if (u_hi - u_lo) >= 8.0:
            cand_pilares.append((u_lo, u_hi, max(vs_p)))

    intervalos_pilares_v = []
    for idx_a, (ua_lo, ua_hi, va_max) in enumerate(cand_pilares):
        escondido = False
        for idx_b, (ub_lo, ub_hi, vb_max) in enumerate(cand_pilares):
            if idx_a == idx_b:
                continue
            ov = min(ua_hi, ub_hi) - max(ua_lo, ub_lo)
            if ov >= 6.0 and vb_max > (va_max + 25.0):
                escondido = True
                break
        if not escondido:
            intervalos_pilares_v.append((ua_lo, ua_hi, va_max))

    intervalos_pilares = _mesclar_intervalos_sobrepostos(
        [(a, b) for a, b, _v in intervalos_pilares_v], folga=3.0
    )

    pontos_prioritarios = []
    for u_lo, u_hi in intervalos_pilares:
        pontos_prioritarios.append(u_lo)
        pontos_prioritarios.append(u_hi)

    def _v_local_perimetro(u_val):
        if not intervalos_pilares_v:
            return v_ext
        melhor_v = v_ext
        melhor_d = 1e9
        for a, b, vm in intervalos_pilares_v:
            d = 0.0 if a <= u_val <= b else min(abs(u_val - a), abs(u_val - b))
            if d < melhor_d:
                melhor_d = d
                melhor_v = vm
        return melhor_v

    # 2) Vigas transversais reais chegando no perimetro (pares de faces 10..35 cm)
    faces_transv_u = []
    extremos_long_u = []
    for ax, ay, bx, by, clipped in segmentos:
        dx = bx - ax
        dy = by - ay
        comp = math.hypot(dx, dy)
        if comp < 8.0:
            continue
        cos_a = abs((dx * ux + dy * uy) / comp)
        cx1, cy1, cx2, cy2 = clipped
        comp_clip = math.hypot(cx2 - cx1, cy2 - cy1)
        v_max_seg = max(cx1 * nx + cy1 * ny, cx2 * nx + cy2 * ny)

        if cos_a <= 0.18:
            u_med = 0.5 * ((cx1 + cx2) * ux + (cy1 + cy2) * uy)
            v_loc = _v_local_perimetro(u_med)
            if comp_clip >= 12.0 and v_max_seg >= (v_loc - 45.0):
                if not any((u_lo - 4.0) <= u_med <= (u_hi + 4.0) for u_lo, u_hi in intervalos_pilares):
                    faces_transv_u.append(u_med)
        elif cos_a >= 0.97:
            u_med = 0.5 * ((cx1 + cx2) * ux + (cy1 + cy2) * uy)
            v_loc = _v_local_perimetro(u_med)
            if v_max_seg >= (v_loc - 30.0):
                if rbox is None:
                    extremos_long_u.append(cx1 * ux + cy1 * uy)
                    extremos_long_u.append(cx2 * ux + cy2 * uy)
                else:
                    rxmin, rymin, rxmax, rymax = rbox
                    if rxmin <= ax <= rxmax and rymin <= ay <= rymax:
                        extremos_long_u.append(ax * ux + ay * uy)
                    if rxmin <= bx <= rxmax and rymin <= by <= rymax:
                        extremos_long_u.append(bx * ux + by * uy)

    faces_transv_u = _agrupar_pontos_u(faces_transv_u, tolerancia=1.5)
    pontos_secundarios = []
    i = 0
    while i < len(faces_transv_u) - 1:
        larg = faces_transv_u[i + 1] - faces_transv_u[i]
        if 10.0 <= larg <= 35.0:
            pontos_secundarios.append(faces_transv_u[i])
            pontos_secundarios.append(faces_transv_u[i + 1])
            i += 2
        else:
            i += 1

    if extremos_long_u:
        u_ext_min = min(extremos_long_u)
        u_ext_max = max(extremos_long_u)
        if not pontos_prioritarios:
            pontos_prioritarios.extend([u_ext_min, u_ext_max])
        else:
            if u_ext_min < min(pontos_prioritarios) - 12.0:
                pontos_prioritarios.append(u_ext_min)
            if u_ext_max > max(pontos_prioritarios) + 12.0:
                pontos_prioritarios.append(u_ext_max)

    u_finais = _filtrar_pontos_com_prioridade(
        pontos_prioritarios, pontos_secundarios, min_vao=10.0, tol_mescla=2.5
    )
    if len(u_finais) < 2:
        return []

    eh_horiz = (abs(uy) < 1e-6)
    eh_vert = (abs(ux) < 1e-6)
    eh_ortogonal = (eh_horiz or eh_vert)
    ori = "H" if eh_horiz else ("V" if eh_vert else "A")

    def _montar_cota(ua, ub, v_linha, eh_geral_flag):
        va = _v_local_perimetro(ua) if eh_ortogonal else v_ext
        vb = _v_local_perimetro(ub) if eh_ortogonal else v_ext
        x1 = ua * ux + va * nx
        y1 = ua * uy + va * ny
        x2 = ub * ux + vb * nx
        y2 = ub * uy + vb * ny
        xm = 0.5 * (ua + ub) * ux + v_linha * nx
        ym = 0.5 * (ua + ub) * uy + v_linha * ny
        dist = abs(ub - ua)
        return {
            "orient": ori,
            "x1": round(x1, 2),
            "y1": round(y1, 2),
            "x2": round(x2, 2),
            "y2": round(y2, 2),
            "x3": round(xm, 2),
            "y3": round(ym, 2),
            "ux": round(ux, 6),
            "uy": round(uy, 6),
            "nx": round(nx, 6),
            "ny": round(ny, 6),
            "dist": round(dist, 2),
            "txt_exato": formatar_valor_cota(round(dist, 1)),
            "txt_arred": formatar_valor_cota(arredondar_valor_cota(dist)),
            "eh_geral": bool(eh_geral_flag),
            "grupo": str(grupo or ""),
            "ativo": True,
        }

    cotas_out = []
    for i in range(len(u_finais) - 1):
        ua, ub = u_finais[i], u_finais[i + 1]
        if (ub - ua) < 5.0:
            continue
        cotas_out.append(_montar_cota(ua, ub, v_cota1, False))

    if incluir_geral and len(cotas_out) >= 2:
        cotas_out.append(_montar_cota(u_finais[0], u_finais[-1], v_cota2, True))

    return cotas_out


def calcular_cotas_trecho_geometria(
    pilares_todos,
    segmentos_todos,
    x1_sel,
    y1_sel,
    x2_sel,
    y2_sel,
    x_cota=None,
    y_cota=None,
    centro_global=None,
    incluir_geral=True,
    espacamento_geral=36.0,
    offset_auto=48.0,
    grupo="",
):
    """
    Calcula cotas (parciais + geral) para um retangulo de area em geometria pura Python.
    Se x_cota/y_cota forem None (ex: desenho direto no visualizador), orienta automaticamente
    para fora da planta usando centro_global e posiciona a 1a linha a 'offset_auto' cm.
    """
    rxmin, rxmax = min(float(x1_sel), float(x2_sel)), max(float(x1_sel), float(x2_sel))
    rymin, rymax = min(float(y1_sel), float(y2_sel)), max(float(y1_sel), float(y2_sel))
    if (rxmax - rxmin) < 2.0 and (rymax - rymin) < 2.0:
        return [], 0.0

    pilares, segmentos = _filtrar_elementos_na_area(pilares_todos, segmentos_todos, rxmin, rymin, rxmax, rymax)
    if not pilares and not segmentos:
        return [], 0.0

    ux, uy = _determinar_eixo_dominante(pilares, segmentos, rxmin, rymin, rxmax, rymax)
    nx, ny = -uy, ux

    pts_todos = [p for pol in pilares for p in pol]
    for _ax, _ay, _bx, _by, cl in segmentos:
        pts_todos.append((cl[0], cl[1]))
        pts_todos.append((cl[2], cl[3]))
    cx = sum(p[0] for p in pts_todos) / len(pts_todos)
    cy = sum(p[1] for p in pts_todos) / len(pts_todos)

    if x_cota is not None and y_cota is not None:
        if ((float(x_cota) - cx) * nx + (float(y_cota) - cy) * ny) < 0.0:
            nx, ny = -nx, -ny
        v_cota1 = float(x_cota) * nx + float(y_cota) * ny
    else:
        # Orientacao automatica para fora do centro global da planta
        if centro_global is not None:
            gx, gy = float(centro_global[0]), float(centro_global[1])
            if ((cx - gx) * nx + (cy - gy) * ny) < 0.0:
                nx, ny = -nx, -ny
        v_ext = max(p[0] * nx + p[1] * ny for p in pts_todos)
        v_cota1 = v_ext + float(offset_auto)

    cotas = _construir_cotas_no_eixo(
        pilares,
        segmentos,
        ux,
        uy,
        nx,
        ny,
        v_cota1,
        incluir_geral=incluir_geral,
        espacamento_geral=espacamento_geral,
        rbox=(rxmin, rymin, rxmax, rymax),
        grupo=grupo,
    )
    ang = round(math.degrees(math.atan2(uy, ux)) % 180.0, 1)
    return cotas, ang


def _ponto_no_poligono(px, py, poly):
    """Teste ray-casting: retorna True se (px, py) esta dentro do poligono."""
    dentro = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)):
            x_int = (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi
            if px < x_int:
                dentro = not dentro
        j = i
    return dentro


def _intersecao_param_seg(ax, ay, bx, by, cx, cy, dx, dy):
    """Se os segmentos AB e CD se cruzam, retorna parametro t em [0, 1] ao longo de AB; senao None."""
    r_x, r_y = bx - ax, by - ay
    s_x, s_y = dx - cx, dy - cy
    denom = r_x * s_y - r_y * s_x
    if abs(denom) < 1e-9:
        return None
    qp_x, qp_y = cx - ax, cy - ay
    t = (qp_x * s_y - qp_y * s_x) / denom
    u = (qp_x * r_y - qp_y * r_x) / denom
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return t
    return None


def _clip_segmento_poligono(ax, ay, bx, by, poly, pbbox):
    """
    Recorta segmento AB ao interior de um poligono arbitrario (laco livre).
    Retorna lista de sub-segmentos (cx1, cy1, cx2, cy2) contidos no poligono.
    """
    pxmin, pymin, pxmax, pymax = pbbox
    if max(ax, bx) < pxmin or min(ax, bx) > pxmax or max(ay, by) < pymin or min(ay, by) > pymax:
        return []
    ts = [0.0, 1.0]
    n = len(poly)
    for i in range(n):
        cx, cy = poly[i]
        dx, dy = poly[(i + 1) % n]
        t = _intersecao_param_seg(ax, ay, bx, by, cx, cy, dx, dy)
        if t is not None:
            ts.append(t)
    ts.sort()
    res = []
    for k in range(len(ts) - 1):
        ta, tb = ts[k], ts[k + 1]
        if (tb - ta) < 1e-4:
            continue
        tm = 0.5 * (ta + tb)
        mx = ax + tm * (bx - ax)
        my = ay + tm * (by - ay)
        if _ponto_no_poligono(mx, my, poly):
            res.append((
                ax + ta * (bx - ax), ay + ta * (by - ay),
                ax + tb * (bx - ax), ay + tb * (by - ay),
            ))
    return res


def _poligono_toca_laco(pts, poly, pbbox):
    """Retorna True se o poligono (pilar) tem centro/vertice dentro do laco ou cruza suas bordas."""
    if not pts:
        return False
    pxmin, pymin, pxmax, pymax = pbbox
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    if max(xs) < pxmin or min(xs) > pxmax or max(ys) < pymin or min(ys) > pymax:
        return False
    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)
    if _ponto_no_poligono(cx, cy, poly):
        return True
    for px, py in pts:
        if _ponto_no_poligono(px, py, poly):
            return True
    n = len(pts)
    m = len(poly)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        for j in range(m):
            c_x, c_y = poly[j]
            d_x, d_y = poly[(j + 1) % m]
            if _intersecao_param_seg(ax, ay, bx, by, c_x, c_y, d_x, d_y) is not None:
                return True
    return False


def calcular_cotas_laco_geometria(
    pilares_todos,
    segmentos_todos,
    poligono_laco,
    x_cota=None,
    y_cota=None,
    centro_global=None,
    incluir_geral=True,
    espacamento_geral=36.0,
    offset_auto=48.0,
    grupo="",
):
    """
    Calcula cotas (parciais + geral) para um poligono de laco livre [(x,y), ...].
    Ideal para trechos em diagonal (45 deg), inclinados ou contornos irregulares
    sem capturar vigas internas indesejadas.
    """
    if not poligono_laco or len(poligono_laco) < 3:
        return [], 0.0
    poly = [(float(p[0]), float(p[1])) for p in poligono_laco]
    lxs = [p[0] for p in poly]
    lys = [p[1] for p in poly]
    pbbox = (min(lxs), min(lys), max(lxs), max(lys))
    if (pbbox[2] - pbbox[0]) < 2.0 and (pbbox[3] - pbbox[1]) < 2.0:
        return [], 0.0

    pilares = [pts for pts in pilares_todos if _poligono_toca_laco(pts, poly, pbbox)]
    segmentos = []
    for seg in segmentos_todos:
        ax, ay, bx, by = float(seg[0]), float(seg[1]), float(seg[2]), float(seg[3])
        for clipped in _clip_segmento_poligono(ax, ay, bx, by, poly, pbbox):
            segmentos.append((ax, ay, bx, by, clipped))

    if not pilares and not segmentos:
        return [], 0.0

    ux, uy = _determinar_eixo_dominante(pilares, segmentos, pbbox[0], pbbox[1], pbbox[2], pbbox[3])
    nx, ny = -uy, ux

    pts_todos = [p for pol in pilares for p in pol]
    for _ax, _ay, _bx, _by, cl in segmentos:
        pts_todos.append((cl[0], cl[1]))
        pts_todos.append((cl[2], cl[3]))
    cx = sum(p[0] for p in pts_todos) / len(pts_todos)
    cy = sum(p[1] for p in pts_todos) / len(pts_todos)

    if x_cota is not None and y_cota is not None:
        if ((float(x_cota) - cx) * nx + (float(y_cota) - cy) * ny) < 0.0:
            nx, ny = -nx, -ny
        v_cota1 = float(x_cota) * nx + float(y_cota) * ny
    else:
        if centro_global is not None:
            gx, gy = float(centro_global[0]), float(centro_global[1])
            if ((cx - gx) * nx + (cy - gy) * ny) < 0.0:
                nx, ny = -nx, -ny
        v_ext = max(p[0] * nx + p[1] * ny for p in pts_todos)
        v_cota1 = v_ext + float(offset_auto)

    cotas = _construir_cotas_no_eixo(
        pilares,
        segmentos,
        ux,
        uy,
        nx,
        ny,
        v_cota1,
        incluir_geral=incluir_geral,
        espacamento_geral=espacamento_geral,
        rbox=None,
        grupo=grupo,
    )
    ang = round(math.degrees(math.atan2(uy, ux)) % 180.0, 1)
    return cotas, ang


def _clip_segmento_circulo(ax, ay, bx, by, cx, cy, raio):
    """
    Recorta segmento AB ao interior do circulo (cx, cy, raio).
    Retorna (cx1, cy1, cx2, cy2) ou None se estiver fora.
    """
    dx = bx - ax
    dy = by - ay
    fx = ax - cx
    fy = ay - cy
    a = dx * dx + dy * dy
    if a < 1e-9:
        return None
    b = 2.0 * (fx * dx + fy * dy)
    c = (fx * fx + fy * fy) - raio * raio
    disc = b * b - 4.0 * a * c
    if disc < 0.0:
        return None
    sq = math.sqrt(disc)
    t1 = (-b - sq) / (2.0 * a)
    t2 = (-b + sq) / (2.0 * a)
    t_lo = max(0.0, t1)
    t_hi = min(1.0, t2)
    if t_hi <= t_lo + 1e-4:
        return None
    return (ax + t_lo * dx, ay + t_lo * dy, ax + t_hi * dx, ay + t_hi * dy)


def _poligono_toca_circulo(pts, cx, cy, raio):
    """Retorna True se o poligono (pilar) tiver vertice/centro dentro do circulo ou aresta cruzando-o."""
    if not pts:
        return False
    r2 = raio * raio
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    if max(xs) < (cx - raio) or min(xs) > (cx + raio) or max(ys) < (cy - raio) or min(ys) > (cy + raio):
        return False
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    if (mx - cx) ** 2 + (my - cy) ** 2 <= r2:
        return True
    for px, py in pts:
        if (px - cx) ** 2 + (py - cy) ** 2 <= r2:
            return True
    n = len(pts)
    for i in range(n):
        if _clip_segmento_circulo(pts[i][0], pts[i][1], pts[(i + 1) % n][0], pts[(i + 1) % n][1], cx, cy, raio) is not None:
            return True
    return False


def calcular_cotas_circulo_geometria(
    pilares_todos,
    segmentos_todos,
    cx_circ,
    cy_circ,
    raio,
    x_cota=None,
    y_cota=None,
    centro_global=None,
    incluir_geral=True,
    espacamento_geral=36.0,
    offset_auto=48.0,
    grupo="",
):
    """
    Calcula cotas (parciais + geral) para uma selecao circular (centro + raio).
    """
    cx_c, cy_c, r = float(cx_circ), float(cy_circ), float(raio)
    if r < 4.0:
        return [], 0.0

    pilares = [pts for pts in pilares_todos if _poligono_toca_circulo(pts, cx_c, cy_c, r)]
    segmentos = []
    for seg in segmentos_todos:
        ax, ay, bx, by = float(seg[0]), float(seg[1]), float(seg[2]), float(seg[3])
        cl = _clip_segmento_circulo(ax, ay, bx, by, cx_c, cy_c, r)
        if cl is not None:
            segmentos.append((ax, ay, bx, by, cl))

    if not pilares and not segmentos:
        return [], 0.0

    ux, uy = _determinar_eixo_dominante(pilares, segmentos, cx_c - r, cy_c - r, cx_c + r, cy_c + r)
    nx, ny = -uy, ux

    pts_todos = [p for pol in pilares for p in pol]
    for _ax, _ay, _bx, _by, cl in segmentos:
        pts_todos.append((cl[0], cl[1]))
        pts_todos.append((cl[2], cl[3]))
    cx = sum(p[0] for p in pts_todos) / len(pts_todos)
    cy = sum(p[1] for p in pts_todos) / len(pts_todos)

    if x_cota is not None and y_cota is not None:
        if ((float(x_cota) - cx) * nx + (float(y_cota) - cy) * ny) < 0.0:
            nx, ny = -nx, -ny
        v_cota1 = float(x_cota) * nx + float(y_cota) * ny
    else:
        if centro_global is not None:
            gx, gy = float(centro_global[0]), float(centro_global[1])
            if ((cx - gx) * nx + (cy - gy) * ny) < 0.0:
                nx, ny = -nx, -ny
        v_ext = max(p[0] * nx + p[1] * ny for p in pts_todos)
        v_cota1 = v_ext + float(offset_auto)

    cotas = _construir_cotas_no_eixo(
        pilares,
        segmentos,
        ux,
        uy,
        nx,
        ny,
        v_cota1,
        incluir_geral=incluir_geral,
        espacamento_geral=espacamento_geral,
        rbox=None,
        grupo=grupo,
    )
    ang = round(math.degrees(math.atan2(uy, ux)) % 180.0, 1)
    return cotas, ang


def _fecho_convexo(pontos):
    """Andrew's monotone chain: retorna vertices do fecho convexo em ordem anti-horaria."""
    pts = sorted(set((round(float(x), 2), round(float(y), 2)) for x, y in pontos))
    if len(pts) <= 2:
        return pts

    def _cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0.0:
            lower.pop()
        lower.append(p)

    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0.0:
            upper.pop()
        upper.append(p)

    return lower[:-1] + upper[:-1]


def _simplificar_fecho(hull, tol_ang_graus=3.5):
    """Mescla arestas quase colineares do fecho convexo em lados limpos do perimetro."""
    if len(hull) < 3:
        return hull
    pts = list(hull)
    mudou = True
    while mudou and len(pts) >= 4:
        mudou = False
        n = len(pts)
        for i in range(n):
            p_prev = pts[(i - 1) % n]
            p_curr = pts[i]
            p_next = pts[(i + 1) % n]
            v1x, v1y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
            v2x, v2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
            l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
            if l1 < 1e-3 or l2 < 1e-3:
                pts.pop(i)
                mudou = True
                break
            cos_a = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (l1 * l2)))
            ang = math.degrees(math.acos(cos_a))
            if ang <= tol_ang_graus:
                pts.pop(i)
                mudou = True
                break
    return pts


def _raio_cruza_segmento(ox, oy, dx, dy, ax, ay, bx, by, t_min=28.0):
    """Retorna True se o raio (o + t*d, t >= t_min) intercepta o segmento AB."""
    sx, sy = bx - ax, by - ay
    denom = dx * sy - dy * sx
    if abs(denom) < 1e-9:
        return False
    qpx, qpy = ax - ox, ay - oy
    t = (qpx * sy - qpy * sx) / denom
    if t < t_min:
        return False
    u = (qpx * dy - qpy * dx) / denom
    return -1e-4 <= u <= 1.0001


def _segmento_eh_externo(ax, ay, bx, by, nx, ny, segmentos_todos):
    """
    Verifica se o lado 'n=(nx,ny)' do segmento AB da para fora da edificacao
    (dispara 3 raios ao longo do segmento; se >= 2 nao encontrarem nenhuma viga a frente,
    e uma borda externa real — funciona em formas concavas, diagonais 45 deg e inclinadas).
    """
    livres = 0
    for frac in (0.25, 0.50, 0.75):
        ox = ax + frac * (bx - ax)
        oy = ay + frac * (by - ay)
        bateu = False
        for sx1, sy1, sx2, sy2 in segmentos_todos:
            if _raio_cruza_segmento(ox, oy, nx, ny, sx1, sy1, sx2, sy2, t_min=32.0):
                bateu = True
                break
        if not bateu:
            livres += 1
    return livres >= 2


def calcular_cotas_perimetro_automatico(
    pilares_todos,
    segmentos_todos,
    incluir_geral=True,
    espacamento_geral=36.0,
    offset_auto=48.0,
):
    """
    Detecta automaticamente TODAS as fachadas externas da planta (retas, concavas,
    diagonais 45 deg ou inclinadas em qualquer angulo):
      1) Identifica segmentos de viga/borda cuja normal aponta para o espaco livre externo
      2) Agrupa segmentos colineares da mesma fachada (mesmo angulo, mesma normal e v proximo)
      3) Aplica a mesma logica precisa do cotador manual em cada fachada externa encontrada
         (gerando parciais face-a-face + cota geral por fora).
    """
    segs_validos = []
    for seg in segmentos_todos:
        ax, ay, bx, by = float(seg[0]), float(seg[1]), float(seg[2]), float(seg[3])
        if math.hypot(bx - ax, by - ay) >= 15.0:
            segs_validos.append((ax, ay, bx, by))

    if not segs_validos:
        return []

    # 1) Descobre todos os segmentos externos e a respectiva normal externa (nx, ny)
    bordas_ext = []
    for ax, ay, bx, by in segs_validos:
        comp = math.hypot(bx - ax, by - ay)
        if comp < 28.0:
            continue
        ux, uy = (bx - ax) / comp, (by - ay) / comp
        ang = math.degrees(math.atan2(uy, ux)) % 180.0
        if ang <= 0.8 or ang >= 179.2:
            ux, uy, ang = 1.0, 0.0, 0.0
        elif abs(ang - 90.0) <= 0.8:
            ux, uy, ang = 0.0, 1.0, 90.0
        else:
            # Canoniza sentido do eixo para u crescente consistente (ang em [0, 180))
            if uy < 0.0 or (abs(uy) < 1e-9 and ux < 0.0):
                ux, uy = -ux, -uy

        for sn in (1.0, -1.0):
            nx, ny = -uy * sn, ux * sn
            if _segmento_eh_externo(ax, ay, bx, by, nx, ny, segs_validos):
                u1 = ax * ux + ay * uy
                u2 = bx * ux + by * uy
                v_med = 0.5 * ((ax + bx) * nx + (ay + by) * ny)
                bordas_ext.append({
                    "ang": ang,
                    "ux": ux, "uy": uy,
                    "nx": nx, "ny": ny,
                    "u_lo": min(u1, u2),
                    "u_hi": max(u1, u2),
                    "v": v_med,
                    "comp": comp,
                })

    if not bordas_ext:
        return []

    # 2) Agrupa segmentos externos colineares da mesma fachada
    #    (mesmo angulo +-2.5 deg, mesma normal externa, mesma linha v +-35 cm e proximos em u)
    bordas_ext.sort(key=lambda b: (-b["comp"],))
    fachadas = []

    for b in bordas_ext:
        melhor_f = None
        for f in fachadas:
            diff_ang = abs((b["ang"] - f["ang"] + 90.0) % 180.0 - 90.0)
            if diff_ang > 2.5:
                continue
            if (b["nx"] * f["nx"] + b["ny"] * f["ny"]) < 0.98:
                continue
            # Projeta b no eixo de f
            v_f = b["v"]
            if abs(v_f - f["v_ref"]) > 38.0:
                continue
            # Verifica proximidade ao longo de u (evita juntar duas alas separadas por um vao enorme)
            gap_u = max(0.0, max(f["u_lo"] - b["u_hi"], b["u_lo"] - f["u_hi"]))
            if gap_u <= 260.0:
                melhor_f = f
                break

        if melhor_f is not None:
            melhor_f["u_lo"] = min(melhor_f["u_lo"], b["u_lo"])
            melhor_f["u_hi"] = max(melhor_f["u_hi"], b["u_hi"])
            melhor_f["v_max"] = max(melhor_f["v_max"], b["v"])
            melhor_f["v_min"] = min(melhor_f["v_min"], b["v"])
            melhor_f["comp_soma"] += b["comp"]
        else:
            fachadas.append({
                "ang": b["ang"],
                "ux": b["ux"], "uy": b["uy"],
                "nx": b["nx"], "ny": b["ny"],
                "u_lo": b["u_lo"],
                "u_hi": b["u_hi"],
                "v_ref": b["v"],
                "v_min": b["v"],
                "v_max": b["v"],
                "comp_soma": b["comp"],
            })

    # Segunda passada de fusao (caso fragmentos intermediarios tenham conectado duas metades)
    mudou = True
    while mudou:
        mudou = False
        for i in range(len(fachadas)):
            for j in range(i + 1, len(fachadas)):
                fa, fb = fachadas[i], fachadas[j]
                diff_ang = abs((fa["ang"] - fb["ang"] + 90.0) % 180.0 - 90.0)
                if diff_ang > 2.5:
                    continue
                if (fa["nx"] * fb["nx"] + fa["ny"] * fb["ny"]) < 0.98:
                    continue
                if abs(fa["v_max"] - fb["v_max"]) > 38.0:
                    continue
                gap_u = max(0.0, max(fa["u_lo"] - fb["u_hi"], fb["u_lo"] - fa["u_hi"]))
                if gap_u <= 260.0:
                    fa["u_lo"] = min(fa["u_lo"], fb["u_lo"])
                    fa["u_hi"] = max(fa["u_hi"], fb["u_hi"])
                    fa["v_max"] = max(fa["v_max"], fb["v_max"])
                    fa["v_min"] = min(fa["v_min"], fb["v_min"])
                    fa["comp_soma"] += fb["comp_soma"]
                    fachadas.pop(j)
                    mudou = True
                    break
            if mudou:
                break

    # 3) Para cada fachada relevante (comprimento >= 100 cm), aplica a mesma logica
    #    precisa do cotador manual (inclui inclinadas, diagonais 45 deg e ortogonais!)
    cotas_totais = []
    idx_grp = 0

    for f in fachadas:
        span_u = f["u_hi"] - f["u_lo"]
        if span_u < 95.0 or f["comp_soma"] < 75.0:
            continue

        ux, uy = f["ux"], f["uy"]
        nx, ny = f["nx"], f["ny"]
        u_min_e = f["u_lo"] - 28.0
        u_max_e = f["u_hi"] + 28.0
        v_min_strip = f["v_min"] - 70.0
        v_max_strip = f["v_max"] + 25.0

        pil_lado = []
        for pol in pilares_todos:
            us = [p[0] * ux + p[1] * uy for p in pol]
            vs = [p[0] * nx + p[1] * ny for p in pol]
            if max(us) >= u_min_e and min(us) <= u_max_e and max(vs) >= v_min_strip and min(vs) <= v_max_strip:
                pil_lado.append(pol)

        seg_lado = []
        for sx1, sy1, sx2, sy2 in segs_validos:
            u1, v1 = sx1 * ux + sy1 * uy, sx1 * nx + sy1 * ny
            u2, v2 = sx2 * ux + sy2 * uy, sx2 * nx + sy2 * ny
            cl_uv = _clip_segmento_retangulo(u1, v1, u2, v2, u_min_e, v_min_strip, u_max_e, v_max_strip)
            if cl_uv is not None:
                cu1, cv1, cu2, cv2 = cl_uv
                cx1 = cu1 * ux + cv1 * nx
                cy1 = cu1 * uy + cv1 * ny
                cx2 = cu2 * ux + cv2 * nx
                cy2 = cu2 * uy + cv2 * ny
                seg_lado.append((sx1, sy1, sx2, sy2, (cx1, cy1, cx2, cy2)))

        if not pil_lado and not seg_lado:
            continue

        pts_l = [p for pol in pil_lado for p in pol]
        for _a, _b, _c, _d, cl in seg_lado:
            pts_l.append((cl[0], cl[1]))
            pts_l.append((cl[2], cl[3]))
        v_ext_l = max(p[0] * nx + p[1] * ny for p in pts_l)
        v_cota1 = v_ext_l + float(offset_auto)

        cotas_lado = _construir_cotas_no_eixo(
            pil_lado,
            seg_lado,
            ux,
            uy,
            nx,
            ny,
            v_cota1,
            incluir_geral=incluir_geral,
            espacamento_geral=espacamento_geral,
            rbox=None,
            grupo="perim_lado_%d" % idx_grp,
        )
        if cotas_lado:
            cotas_totais.extend(cotas_lado)
            idx_grp += 1

    return cotas_totais


def _desenhar_cotas_lista(dwg, cotas_lista, arredondar_valores=True):
    """Desenha uma lista de dicts de cota como IPOCOT reais no DWG."""
    if not cotas_lista:
        return 0
    configurar_estilo_cotas(dwg, nivel=216)
    criadas = 0
    for c in cotas_lista:
        ori = c.get("orient", "A")
        x1, y1 = float(c["x1"]), float(c["y1"])
        x2, y2 = float(c["x2"]), float(c["y2"])
        x3, y3 = float(c["x3"]), float(c["y3"])
        if ori == "H":
            criar_dim_horizontal(dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar_valores)
        elif ori == "V":
            criar_dim_vertical(dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar_valores)
        else:
            criar_dim_alinhada(dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar_valores)
        criadas += 1
    return criadas


def cotar_perimetro_automatico(dwg, arredondar_valores=True, incluir_geral=True, espacamento_geral=36.0):
    """Extrai a geometria do DWG e cota automaticamente todos os lados do perimetro."""
    pilares, segmentos = _extrair_toda_geometria_dwg(dwg)
    cotas = calcular_cotas_perimetro_automatico(
        pilares, segmentos, incluir_geral=incluir_geral, espacamento_geral=espacamento_geral
    )
    return _desenhar_cotas_lista(dwg, cotas, arredondar_valores=arredondar_valores)


def cotar_trecho_perimetro(
    dwg,
    x1_sel,
    y1_sel,
    x2_sel,
    y2_sel,
    x_cota,
    y_cota,
    arredondar_valores=True,
    incluir_geral=True,
    espacamento_geral=36.0,
):
    """
    Cota um trecho do perimetro definido pelo retangulo (x1_sel,y1_sel)-(x2_sel,y2_sel),
    posicionando a linha de parciais passando por (x_cota, y_cota) e a cota geral logo atras.
    """
    pilares, segmentos = _extrair_toda_geometria_dwg(dwg)
    cotas, ang = calcular_cotas_trecho_geometria(
        pilares,
        segmentos,
        x1_sel,
        y1_sel,
        x2_sel,
        y2_sel,
        x_cota=x_cota,
        y_cota=y_cota,
        incluir_geral=incluir_geral,
        espacamento_geral=espacamento_geral,
    )
    criadas = _desenhar_cotas_lista(dwg, cotas, arredondar_valores=arredondar_valores)
    n_geral = sum(1 for c in cotas if c.get("eh_geral"))
    n_parciais = len(cotas) - n_geral
    valores = [round(c["dist"], 1) for c in cotas if not c.get("eh_geral")]
    return {
        "criadas": criadas,
        "parciais": n_parciais,
        "geral": n_geral,
        "angulo": ang,
        "valores": valores,
    }


def executar_cotagem_perimetro_interativa(
    eag,
    tqsjan,
    arredondar_valores=True,
    incluir_geral=True,
    espacamento_geral=36.0,
):
    """
    Loop interativo manual no EAG:
      1) Clique 1 + Clique 2 -> abre retangulo de selecao nativo (EAG_RUBRETANG)
      2) Clique 3 -> define lado e distancia da 1a linha de cota
      3) Gera cotas em pedacos + cota geral imediatamente e volta para o proximo lado
         ate o usuario pressionar <Esc>.
    """
    dwg = tqsjan.dwg
    total_criadas = 0
    trechos = 0

    eag.msg.Print("G3 Plugins [Cotar Perimetro]: Abra o retangulo em um trecho do perimetro (ou <Esc> para sair).")

    while True:
        try:
            icod1, x1, y1 = eag.locate.GetPoint(
                tqsjan,
                "Perimetro (%d trecho(s)): 1o canto da area (ou <Esc> para encerrar)" % trechos
            )
        except Exception:
            break
        if icod1 != 1:
            break

        try:
            icod2, x2, y2 = eag.locate.GetSecondPoint(
                tqsjan,
                x1,
                y1,
                TQSEag.EAG_RUBRETANG,
                TQSEag.EAG_RUBRET_JANW,
                "Perimetro: 2o canto da area"
            )
        except Exception:
            break
        if icod2 != 1:
            break

        try:
            icod3, xc, yc = eag.locate.GetPoint(
                tqsjan,
                "Perimetro: Clique onde deseja posicionar a linha de cota"
            )
        except Exception:
            break
        if icod3 != 1:
            break

        snap_trecho = None
        g3_undo_mod = None
        try:
            import g3_undo as g3_undo_mod
            snap_trecho = g3_undo_mod.capturar_snapshot(dwg)
        except Exception:
            g3_undo_mod = None

        res = cotar_trecho_perimetro(
            dwg,
            x1,
            y1,
            x2,
            y2,
            xc,
            yc,
            arredondar_valores=arredondar_valores,
            incluir_geral=incluir_geral,
            espacamento_geral=espacamento_geral,
        )
        if res["criadas"] > 0:
            total_criadas += res["criadas"]
            trechos += 1
            if g3_undo_mod is not None and snap_trecho is not None:
                try:
                    g3_undo_mod.registrar_diff(dwg, tqsjan, snap_trecho, "Cotar Perimetro")
                except Exception:
                    pass
            try:
                tqsjan.Regen()
            except Exception:
                pass
            eag.msg.Print(
                "  Trecho %d: %d cota(s) parcial(is)%s (ang=%.1f deg)"
                % (
                    trechos,
                    res["parciais"],
                    " + 1 cota geral" if res["geral"] else "",
                    res["angulo"],
                )
            )
            eag.msg.PrintStatus("Trecho %d cotado (%d cotas). Selecione o proximo ou <Esc>." % (trechos, res["criadas"]))
        else:
            eag.msg.Print("  AVISO: Nenhum pilar ou viga de contorno encontrado dentro da area selecionada.")
            eag.msg.PrintStatus("Nenhum elemento encontrado na area. Tente novamente ou <Esc>.")

    return total_criadas, trechos
