# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - COTAGEM INTELIGENTE DE CORTES (MODO CORTE)
================================================================================
Logica pensada para leitura direta na obra ("visao do pedreiro"):
  Entrega todas as alturas essenciais sem exigir contas de cabeca e sem poluir
  o desenho com cotas repetidas ou sobrepostas:
    1. Pe-direito total (base dos pilares -> topo da laje) na lateral direita.
    2. Alturas livres sob cada viga distinta em vista (base -> fundo da viga)
       encadeadas com a altura total da viga (fundo da viga -> topo da laje)
       no maior vao livre, desviando de pilares e textos P/V/L.
    3. Alturas de vigas cortadas (secao amarela Nivel 88) cujas alturas sejam
       diferentes das ja cotadas (ex: vigas de extremidade/balanco).
    4. Ressaltos de vigas invertidas / platibandas acima do topo da laje
       (uma cota por altura distinta, ao lado do ressalto).
    5. Espessura da laje (uma unica cota limpa em trecho livre de textos).

Reutiliza os utilitarios da pasta `cotas/` (`tqs_dim`, `arredondar`).
================================================================================
"""

from .tqs_dim import (
    _boxes_colidem,
    configurar_estilo_cotas,
)

NIVEL_COTA_CORTE = 221  # Nivel oficial de cotagem do TQS ('Cotagem (novo)')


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


def _agrupar_valores(vals, tol=1.5):
    if not vals:
        return []
    s = sorted(float(v) for v in vals)
    grupos = [[s[0]]]
    for v in s[1:]:
        if abs(v - grupos[-1][-1]) <= tol:
            grupos[-1].append(v)
        else:
            grupos.append([v])
    return [sum(g) / float(len(g)) for g in grupos]


def _mesclar_intervalos_1d(spans, tol=2.0):
    """Mescla intervalos 1D (u0, u1) que se tocam ou sobrepoem."""
    if not spans:
        return []
    ord_s = sorted((min(a, b), max(a, b)) for a, b in spans)
    res = [list(ord_s[0])]
    for a, b in ord_s[1:]:
        if a <= res[-1][1] + tol:
            res[-1][1] = max(res[-1][1], b)
        else:
            res.append([a, b])
    return [(x[0], x[1]) for x in res]


def _mesclar_clusters_u(itens, tol_u=5.0):
    """Agrupa retangulos (u0, u1, v0, v1) contiguos ao longo de u."""
    if not itens:
        return []
    ord_it = sorted(itens, key=lambda x: x[0])
    res = [list(ord_it[0])]
    for u0, u1, v0, v1 in ord_it[1:]:
        if u0 <= res[-1][1] + tol_u:
            res[-1][1] = max(res[-1][1], u1)
            res[-1][2] = min(res[-1][2], v0)
            res[-1][3] = max(res[-1][3], v1)
        else:
            res.append([u0, u1, v0, v1])
    return [tuple(c) for c in res]


def _bbox_cota_local(u_line, va, vb, h_txt=10.0):
    """
    Bounding box real em (u, v) de uma cota vertical DimAligned no TQS:
      - Para vaos >= 40 cm: texto fica centrado em v_mid, deslocado a esquerda da linha (~1.8*h).
      - Para vaos estreitos (< 40 cm, ex: 13 cm da laje): o TQS expulsa o texto ~25-32 cm
        para baixo de va (em [va - 34, va]), alem da propria linha [va, vb].
    """
    v_low, v_high = min(va, vb), max(va, vb)
    span = v_high - v_low
    if span < 40.0:
        return (u_line - h_txt * 2.0, v_low - h_txt * 3.4, u_line + h_txt * 1.2, v_high + h_txt * 1.2)
    v_mid = 0.5 * (v_low + v_high)
    meio_v = max(0.5 * span, h_txt * 1.8)
    return (u_line - h_txt * 2.0, v_mid - meio_v, u_line + h_txt * 1.2, v_mid + meio_v)


def _bbox_texto_cota_local(u_line, va, vb, h_txt=10.0):
    """Zona exata ocupada pelo numero da cota em (u, v) no TQS."""
    v_low, v_high = min(va, vb), max(va, vb)
    span = v_high - v_low
    if span < 40.0:
        # TQS expulsa texto de cota estreita para [v_low - 32, v_low]
        return (u_line - h_txt * 1.8, v_low - h_txt * 3.2, u_line + h_txt * 0.8, v_low + h_txt * 0.4)
    v_mid = 0.5 * (v_low + v_high)
    return (u_line - h_txt * 1.8, v_mid - h_txt * 1.8, u_line + h_txt * 0.8, v_mid + h_txt * 1.8)


def _custo_posicao_u(u_line, va, vb, caixas_textos, caixas_cotas, h_txt=10.0):
    """Calcula custo de sobreposicao de uma cota vertical em u_line entre va e vb."""
    box = _bbox_cota_local(u_line, va, vb, h_txt=h_txt)
    box_txt = _bbox_texto_cota_local(u_line, va, vb, h_txt=h_txt)
    custo = 0.0
    for tb in caixas_textos:
        if _boxes_colidem(box_txt, tb, margem=8.0):
            custo += 120.0
        elif _boxes_colidem(box, tb, margem=4.0):
            custo += 25.0
    for cb in caixas_cotas:
        if _boxes_colidem(box_txt, cb, margem=8.0):
            custo += 180.0
        elif _boxes_colidem(box, cb, margem=4.0):
            custo += 40.0
    return custo


def _gerar_candidatos_u(u0, u1, passo=12.0, margem=14.0):
    """Gera posicoes candidatas em [u0 + margem, u1 - margem] priorizando o centro."""
    a = u0 + margem
    b = u1 - margem
    if b < a:
        return [0.5 * (u0 + u1)]
    mid = 0.5 * (a + b)
    cands = [mid]
    d = passo
    while (mid - d) >= a - 1e-6 or (mid + d) <= b + 1e-6:
        if (mid - d) >= a - 1e-6:
            cands.append(mid - d)
        if (mid + d) <= b + 1e-6:
            cands.append(mid + d)
        d += passo
    return cands


def cotar_corte_vertical(
    dwg,
    to_loc,
    to_world,
    l18,
    p30,
    p88,
    faces_azuis_loc,
    txts_existentes_loc=None,
    txts_obstaculos_loc=None,
    escala=50.0,
    nivel_cota=NIVEL_COTA_CORTE,
):
    """
    Executa a cotagem vertical completa de um corte estrutural (visao de obra).

    Parametros:
      dwg                : objeto TQSDwg.Dwg aberto
      to_loc(x, y)       : conversao mundo -> local (u, v) do corte
      to_world(u, v)     : conversao local (u, v) -> mundo
      l18, p30, p88      : geometria do corte (ja em coordenadas mundo atuais)
      faces_azuis_loc    : lista de poligonos (u, v) pintados (pilares/vigas em vista)
      txts_existentes_loc: lista de dicts {"txt", "u", "v"} em niveis 216/221 (idempotencia)
      txts_obstaculos_loc: lista de BBoxes (u0, v0, u1, v1) de textos P/V/L para desviar
      escala             : escala do desenho (padrao 50.0)
      nivel_cota         : nivel TQS das cotas (padrao 221)

    Retorna:
      (qtd_criadas, detalhes_lista) onde detalhes_lista contem (categoria, valor_cm, u_line).
    """
    txts_existentes_loc = txts_existentes_loc or []
    caixas_textos = list(txts_obstaculos_loc or [])
    h_txt = max(8.0, 0.20 * float(escala or 50.0))

    p88_loc = [[to_loc(p[0], p[1]) for p in poly] for poly in p88]
    p30_loc = [[to_loc(p[0], p[1]) for p in poly] for poly in p30]
    l18_loc = [(to_loc(a[0], a[1]), to_loc(b[0], b[1])) for a, b in l18]

    # Filtra eventual linha de base longa criada anteriormente para nao distorcer u_min/u_max
    pts_ref = [p for poly in p88_loc for p in poly] or [p for poly in p30_loc for p in poly]
    if not pts_ref:
        return 0, []
    u_span_ref = max(p[0] for p in pts_ref) - min(p[0] for p in pts_ref)
    v_min_ref = min([p[1] for seg in l18_loc for p in seg] + [p[1] for p in pts_ref])

    l18_limpo = []
    for al, bl in l18_loc:
        du = abs(bl[0] - al[0])
        dv = abs(bl[1] - al[1])
        vm = 0.5 * (al[1] + bl[1])
        if u_span_ref > 50.0 and dv <= 1.0 and abs(vm - v_min_ref) <= 2.0 and du >= (u_span_ref + 20.0):
            continue
        l18_limpo.append((al, bl))

    all_pts = [p for seg in l18_limpo for p in seg] + [p for poly in p30_loc for p in poly] + pts_ref
    u_min = min(p[0] for p in all_pts)
    u_max = max(p[0] for p in all_pts)
    v_base = min(p[1] for p in all_pts)
    v_max_all = max(p[1] for p in all_pts)

    # Idempotencia: se ja existem cotas numericas de altura (>= 80 cm) neste corte, nao duplica
    for t_it in txts_existentes_loc:
        tx_num = str(t_it.get("txt", "")).strip().replace(",", ".")
        if tx_num.startswith("+") or tx_num.startswith("-") or tx_num == "0.00":
            continue
        try:
            val_n = float(tx_num)
        except Exception:
            continue
        if val_n >= 80.0:
            ut, vt = float(t_it["u"]), float(t_it["v"])
            if (u_min - 110.0) <= ut <= (u_max + 130.0) and (v_base - 30.0) <= vt <= (v_max_all + 40.0):
                return 0, []

    # Configura estilo nativo de cotagem no Nivel 221
    try:
        configurar_estilo_cotas(dwg, nivel=nivel_cota, arredondar_5=False)
    except Exception:
        pass

    # --------------------------------------------------------------------------
    # IDENTIFICACAO DOS NIVEIS ESTRUTURAIS DO CORTE
    # --------------------------------------------------------------------------
    peso_v_p30 = {}
    spans_p30 = {}
    for pts_l in p30_loc:
        for k in range(len(pts_l) - 1):
            du = abs(pts_l[k + 1][0] - pts_l[k][0])
            dv = abs(pts_l[k + 1][1] - pts_l[k][1])
            if du >= 15.0 and dv <= 1.0:
                kv = round(0.5 * (pts_l[k][1] + pts_l[k + 1][1]), 1)
                peso_v_p30[kv] = peso_v_p30.get(kv, 0.0) + du
                spans_p30.setdefault(kv, []).append((min(pts_l[k][0], pts_l[k + 1][0]), max(pts_l[k][0], pts_l[k + 1][0])))

    peso_v_l18 = {}
    spans_l18 = {}
    for al, bl in l18_limpo:
        du = abs(bl[0] - al[0])
        dv = abs(bl[1] - al[1])
        if du >= 15.0 and dv <= 1.0:
            kv = round(0.5 * (al[1] + bl[1]), 1)
            peso_v_l18[kv] = peso_v_l18.get(kv, 0.0) + du
            spans_l18.setdefault(kv, []).append((min(al[0], bl[0]), max(al[0], bl[0])))

    if peso_v_p30:
        ord_p30 = sorted(peso_v_p30.items(), key=lambda x: x[1], reverse=True)
        v_dom = [ord_p30[0][0]]
        for v_c, _w in ord_p30[1:]:
            if 5.0 <= abs(v_c - v_dom[0]) <= 60.0:
                v_dom.append(v_c)
                break
        v_laje_sup = max(v_dom)
        v_laje_inf = min(v_dom) if len(v_dom) > 1 else (v_laje_sup - 12.0)
    else:
        v_laje_sup = v_max_all
        v_laje_inf = v_max_all - 12.0

    esp_laje = v_laje_sup - v_laje_inf

    # Clusters da secao amarela (Nivel 88) acima e abaixo da laje
    raw_acima = []
    raw_abaixo = []
    for poly in p88_loc:
        if not poly:
            continue
        us = [p[0] for p in poly]
        vs = [p[1] for p in poly]
        u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
        if v1 > v_laje_sup + 3.0:
            raw_acima.append((u0, u1, v0, v1))
        if v0 < v_laje_inf - 3.0:
            raw_abaixo.append((u0, u1, v0, v1))

    clusters_invertidas = _mesclar_clusters_u(raw_acima, tol_u=6.0)
    clusters_vigas_cortadas = [
        cl for cl in _mesclar_clusters_u(raw_abaixo, tol_u=6.0)
        # Ignora pilar/parede cortada que desce ate a base inteira
        if (cl[2] - v_base) > 15.0
    ]

    # Niveis distintos de fundo de vigas em vista (l18 abaixo da laje e acima da base)
    v_vigas_cands = [
        v_c for v_c, w_c in peso_v_l18.items()
        if (v_base + 25.0) < v_c < (v_laje_inf - 3.0) and w_c >= 30.0
    ]
    v_vigas_uniq = _agrupar_valores(v_vigas_cands, tol=2.0)

    # Controle de colisoes e deduplicacao
    caixas_cotas = []
    criadas = 0
    detalhes = []

    def _emitir_dim(u_ref, u_line, va, vb, categoria):
        nonlocal criadas
        if abs(vb - va) < 2.0:
            return False
        p1 = to_world(u_ref, va)
        p2 = to_world(u_ref, vb)
        p3 = to_world(u_line, 0.5 * (va + vb))
        try:
            dwg.dim.DimAligned(p1[0], p1[1], p2[0], p2[1], p3[0], p3[1])
            criadas += 1
            caixas_cotas.append(_bbox_cota_local(u_line, va, vb, h_txt=h_txt))
            detalhes.append((categoria, round(abs(vb - va), 1), round(u_line, 1)))
            return True
        except Exception:
            return False

    def _coluna_livre_pilares(u_test, v_ini, v_fim):
        if v_fim <= v_ini + 10.0:
            return False
        for frac in (0.20, 0.40, 0.60, 0.80):
            vt = v_ini + frac * (v_fim - v_ini)
            if any(_ponto_no_poligono(u_test, vt, fc) for fc in faces_azuis_loc):
                return False
        return True

    # Verifica se ha viga cortada exatamente na borda direita (para reservar faixa interna)
    tem_viga_borda_dir = any(cl[1] >= (u_max - 22.0) for cl in clusters_vigas_cortadas)

    # --------------------------------------------------------------------------
    # GRUPO 1: PE-DIREITO TOTAL (BASE -> TOPO DA LAJE) NA LATERAL DIREITA
    # --------------------------------------------------------------------------
    if (v_laje_sup - v_base) >= 30.0:
        u_pd_line = u_max + (62.0 if tem_viga_borda_dir else 42.0)
        _emitir_dim(u_max, u_pd_line, v_base, v_laje_sup, "pe_direito")

    # --------------------------------------------------------------------------
    # GRUPO 2: ALTURA LIVRE SOB VIGAS + ALTURA TOTAL DA VIGA (ENCADEADAS NO VAO LIVRE)
    # --------------------------------------------------------------------------
    alturas_vigas_ja_cotadas = []
    us_vigas = []
    for v_vg in v_vigas_uniq:
        if (v_vg - v_base) < 25.0:
            continue
        cand_spans = []
        for kv, sp_list in spans_l18.items():
            if abs(kv - v_vg) <= 2.5:
                cand_spans.extend(sp_list)
        cand_spans = _mesclar_intervalos_1d(cand_spans, tol=3.0)

        melhor_u = None
        melhor_custo = float("inf")
        for u0, u1 in sorted(cand_spans, key=lambda s: (s[1] - s[0]), reverse=True):
            larg = u1 - u0
            if larg < 22.0:
                continue
            mid_sp = 0.5 * (u0 + u1)
            for u_cand in _gerar_candidatos_u(u0, u1, passo=6.0, margem=8.0):
                if any(abs(u_cand - uu) < 35.0 for uu in us_vigas):
                    continue
                if not _coluna_livre_pilares(u_cand, v_base, v_vg):
                    continue
                c_liv = _custo_posicao_u(u_cand, v_base, v_vg, caixas_textos, caixas_cotas, h_txt=h_txt)
                c_vig = _custo_posicao_u(u_cand, v_vg, v_laje_sup, caixas_textos, caixas_cotas, h_txt=h_txt)
                c_tot = c_liv + c_vig + abs(u_cand - mid_sp) * 0.005 - min(larg, 300.0) * 0.002
                if c_tot < melhor_custo:
                    melhor_custo = c_tot
                    melhor_u = u_cand
            if melhor_u is not None and melhor_custo < 1.0:
                break

        if melhor_u is None:
            continue

        us_vigas.append(melhor_u)
        u_ref = melhor_u - 12.0
        # 2a) Altura livre: base -> fundo da viga (ex: 200, 210, 225)
        _emitir_dim(u_ref, melhor_u, v_base, v_vg, "livre_sob_viga")

        # 2b) Altura total da viga (fundo da viga -> topo da laje):
        #     so encadeia na mesma linha se nao colidir com texto V/L; caso contrario,
        #     procura uma posicao 100% livre no trecho da viga (ou delega para viga cortada externa
        #     se existir uma viga de borda com exatamente a mesma altura!).
        h_viga = v_laje_sup - v_vg
        if h_viga >= 15.0:
            u_vig_line = melhor_u
            c_mesma = _custo_posicao_u(melhor_u, v_vg, v_laje_sup, caixas_textos, caixas_cotas, h_txt=h_txt)
            melhor_cv = c_mesma
            if c_mesma >= 25.0:
                melhor_uv = melhor_u
                for u0, u1 in sorted(cand_spans, key=lambda s: (s[1] - s[0]), reverse=True):
                    if (u1 - u0) < 18.0:
                        continue
                    for u_cand in _gerar_candidatos_u(u0, u1, passo=5.0, margem=3.0):
                        if not _coluna_livre_pilares(u_cand, v_base, v_vg):
                            continue
                        cv = _custo_posicao_u(u_cand, v_vg, v_laje_sup, caixas_textos, caixas_cotas, h_txt=h_txt)
                        if cv < melhor_cv:
                            melhor_cv = cv
                            melhor_uv = u_cand
                u_vig_line = melhor_uv

            # Se mesmo buscando nao achou vao 100% livre interno, mas ha viga cortada de borda
            # com essa exata altura, deixa o Grupo 3 cota-la limpa do lado externo (zero colisao!)
            tem_borda_mesma_h = any(
                abs((cl[3] - cl[2]) - h_viga) <= 2.0
                and (cl[0] <= (u_min + 22.0) or cl[1] >= (u_max - 22.0))
                for cl in clusters_vigas_cortadas
            )
            if not (melhor_cv >= 25.0 and tem_borda_mesma_h):
                _emitir_dim(u_vig_line - 12.0, u_vig_line, v_vg, v_laje_sup, "altura_viga")
                alturas_vigas_ja_cotadas.append(h_viga)

    # --------------------------------------------------------------------------
    # GRUPO 3: VIGAS CORTADAS AMARELAS (NIVEL 88) COM ALTURA AINDA NAO COTADA
    # --------------------------------------------------------------------------
    for u0, u1, v0, v1 in clusters_vigas_cortadas:
        h_vc = v1 - v0
        if h_vc < 15.0:
            continue
        # Nao repete se uma viga com a mesma altura ja foi cotada (tol = 2 cm)
        if any(abs(h_vc - hj) <= 2.0 for hj in alturas_vigas_ja_cotadas):
            continue

        if u0 <= (u_min + 22.0):
            # Viga de extremidade esquerda -> cota limpa do lado esquerdo externo
            u_ref = u0
            u_line = u_min - 26.0
        elif u1 >= (u_max - 22.0):
            # Viga de extremidade direita -> faixa interna antes do pe-direito total
            u_ref = u1
            u_line = u_max + 24.0
        else:
            # Viga cortada intermediaria -> escolhe lado esquerdo ou direito de menor custo
            c_esq = _custo_posicao_u(u0 - 22.0, v0, v1, caixas_textos, caixas_cotas, h_txt=h_txt)
            c_dir = _custo_posicao_u(u1 + 22.0, v0, v1, caixas_textos, caixas_cotas, h_txt=h_txt)
            if c_esq <= c_dir:
                u_ref, u_line = u0, u0 - 22.0
            else:
                u_ref, u_line = u1, u1 + 22.0

        if _emitir_dim(u_ref, u_line, v0, v1, "viga_cortada"):
            alturas_vigas_ja_cotadas.append(h_vc)

    # --------------------------------------------------------------------------
    # GRUPO 4: VIGAS INVERTIDAS / RESSALTOS ACIMA DA LAJE (1 COTA POR ALTURA DISTINTA)
    # --------------------------------------------------------------------------
    ressaltos_cotados = []
    for u0, u1, _v0, v1 in clusters_invertidas:
        res_h = v1 - v_laje_sup
        if res_h < 5.0:
            continue
        if any(abs(res_h - hr) <= 2.0 for hr in ressaltos_cotados):
            continue

        c_esq = _custo_posicao_u(u0 - 22.0, v_laje_sup, v1, caixas_textos, caixas_cotas, h_txt=h_txt)
        c_dir = _custo_posicao_u(u1 + 22.0, v_laje_sup, v1, caixas_textos, caixas_cotas, h_txt=h_txt)
        if c_dir <= c_esq:
            u_ref, u_line = u1, u1 + 22.0
        else:
            u_ref, u_line = u0, u0 - 22.0

        if _emitir_dim(u_ref, u_line, v_laje_sup, v1, "viga_invertida"):
            ressaltos_cotados.append(res_h)

    # --------------------------------------------------------------------------
    # GRUPO 5: ESPESSURA DA LAJE (1 UNICA COTA LIMPA EM TRECHO 100% LIVRE)
    # --------------------------------------------------------------------------
    if 5.0 <= esp_laje <= 45.0:
        spans_laje = []
        for kv, sp_list in spans_p30.items():
            if abs(kv - v_laje_sup) <= 2.0 or abs(kv - v_laje_inf) <= 2.0:
                spans_laje.extend(sp_list)
        spans_laje = _mesclar_intervalos_1d(spans_laje, tol=5.0)
        if not spans_laje:
            spans_laje = [(u_min + 30.0, u_max - 30.0)]

        melhor_u_laje = None
        melhor_custo_l = float("inf")
        for u0, u1 in sorted(spans_laje, key=lambda s: (s[1] - s[0]), reverse=True):
            larg = u1 - u0
            if larg < 20.0:
                continue
            for u_cand in _gerar_candidatos_u(u0, u1, passo=8.0, margem=12.0):
                # Evita ficar em cima de uma viga invertida
                if any((cl[0] - 25.0) <= u_cand <= (cl[1] + 25.0) for cl in clusters_invertidas):
                    continue
                c_l = _custo_posicao_u(u_cand, v_laje_inf, v_laje_sup, caixas_textos, caixas_cotas, h_txt=h_txt)
                # Penaliza proximidade com linhas de cotas de vigas ja usadas
                if any(abs(u_cand - uu) < 42.0 for uu in us_vigas):
                    c_l += 45.0
                if c_l < melhor_custo_l:
                    melhor_custo_l = c_l
                    melhor_u_laje = u_cand
            if melhor_u_laje is not None and melhor_custo_l < 1.0:
                break

        if melhor_u_laje is not None:
            _emitir_dim(melhor_u_laje - 12.0, melhor_u_laje, v_laje_inf, v_laje_sup, "espessura_laje")

    return criadas, detalhes
