# -*- coding: utf-8 -*-
"""
Modo de cotagem externa da forma:
  - cotar_lado_tres_camadas (Parciais/Faces, Eixos e Total)
  - cotar_forma (cotagem externa + completamento de cadeias)
  - cotar_pilares_laterais (cadeias encadeadas dos pilares do contorno externo)
"""
import math

try:
    from TQS import TQSDwg
except Exception:
    TQSDwg = None

from .arredondar import aplicar_arredondamento_cotas
from .geometria import (
    _escolher_x_livre_para_cota_vertical,
    extrair_geometria_forma,
)
from .textos_sobreposicao import organizar_textos_sem_sobreposicao
from .tqs_dim import (
    _bbox_texto,
    _boxes_colidem,
    _organizar_cotas_apertadas,
    _registrar_cota_em_memoria,
    coletar_cotas_existentes,
    cota_ja_existe,
    cotar_cadeia_horizontal,
    cotar_cadeia_vertical,
    criar_dim_horizontal,
    criar_dim_vertical,
)


def cotar_lado_tres_camadas(
    dwg,
    lado,
    bbox_estrutura,
    pontos_parciais=None,
    pontos_eixos=None,
    incluir_total=True,
    offsets=(40.0, 64.0, 99.4),
    cotas_existentes=None,
    arredondar_valores=False
):
    """
    Cria a hierarquia de cotas em 3 camadas para um dos lados da forma:
      - Camada 1: Cotas parciais de faces de vigas, pilares e vaos de laje.
      - Camada 2: Cotas entre eixos ou faces principais de pilares.
      - Camada 3: Cota total acumulada da estrutura de ponta a ponta.
    """
    x_min, y_min, x_max, y_max = bbox_estrutura
    lado_upper = lado.upper()
    off1, off2, off3 = offsets

    total_criadas = 0

    if lado_upper == "TOPO":
        y_ref = y_max
        if pontos_parciais:
            total_criadas += cotar_cadeia_horizontal(dwg, pontos_parciais, y_ref, y_max + off1, cotas_existentes, arredondar_valores=arredondar_valores)
        if pontos_eixos:
            total_criadas += cotar_cadeia_horizontal(dwg, pontos_eixos, y_ref, y_max + off2, cotas_existentes, arredondar_valores=arredondar_valores)
        if incluir_total:
            y_tot = y_max + off3
            if not (cotas_existentes is not None and cota_ja_existe(x_min, x_max, cotas_existentes, orient="H", pos_linha=y_tot)):
                criar_dim_horizontal(dwg, x_min, y_ref, x_max, y_ref, 0.5 * (x_min + x_max), y_tot, arredondar=arredondar_valores)
                _registrar_cota_em_memoria(cotas_existentes, "H", x_min, x_max, y_tot)
                total_criadas += 1

    elif lado_upper == "BASE":
        y_ref = y_min
        if pontos_parciais:
            total_criadas += cotar_cadeia_horizontal(dwg, pontos_parciais, y_ref, y_min - off1, cotas_existentes, arredondar_valores=arredondar_valores)
        if pontos_eixos:
            total_criadas += cotar_cadeia_horizontal(dwg, pontos_eixos, y_ref, y_min - off2, cotas_existentes, arredondar_valores=arredondar_valores)
        if incluir_total:
            y_tot = y_min - off3
            if not (cotas_existentes is not None and cota_ja_existe(x_min, x_max, cotas_existentes, orient="H", pos_linha=y_tot)):
                criar_dim_horizontal(dwg, x_min, y_ref, x_max, y_ref, 0.5 * (x_min + x_max), y_tot, arredondar=arredondar_valores)
                _registrar_cota_em_memoria(cotas_existentes, "H", x_min, x_max, y_tot)
                total_criadas += 1

    elif lado_upper == "ESQUERDA":
        x_ref = x_min
        if pontos_parciais:
            total_criadas += cotar_cadeia_vertical(dwg, pontos_parciais, x_ref, x_min - off1, cotas_existentes, arredondar_valores=arredondar_valores)
        if pontos_eixos:
            total_criadas += cotar_cadeia_vertical(dwg, pontos_eixos, x_ref, x_min - off2, cotas_existentes, arredondar_valores=arredondar_valores)
        if incluir_total:
            x_tot = x_min - off3
            if not (cotas_existentes is not None and cota_ja_existe(y_min, y_max, cotas_existentes, orient="V", pos_linha=x_tot)):
                criar_dim_vertical(dwg, x_ref, y_min, x_ref, y_max, x_tot, 0.5 * (y_min + y_max), arredondar=arredondar_valores)
                _registrar_cota_em_memoria(cotas_existentes, "V", y_min, y_max, x_tot)
                total_criadas += 1

    elif lado_upper == "DIREITA":
        x_ref = x_max
        if pontos_parciais:
            total_criadas += cotar_cadeia_vertical(dwg, pontos_parciais, x_ref, x_max + off1, cotas_existentes, arredondar_valores=arredondar_valores)
        if pontos_eixos:
            total_criadas += cotar_cadeia_vertical(dwg, pontos_eixos, x_ref, x_max + off2, cotas_existentes, arredondar_valores=arredondar_valores)
        if incluir_total:
            x_tot = x_max + off3
            if not (cotas_existentes is not None and cota_ja_existe(y_min, y_max, cotas_existentes, orient="V", pos_linha=x_tot)):
                criar_dim_vertical(dwg, x_ref, y_min, x_ref, y_max, x_tot, 0.5 * (y_min + y_max), arredondar=arredondar_valores)
                _registrar_cota_em_memoria(cotas_existentes, "V", y_min, y_max, x_tot)
                total_criadas += 1

    return total_criadas


def cotar_forma(self, organizar_textos=True, arredondar_valores=True, incluir_externas=True):
    """
    Executa a cotagem automatica completa da planta de formas:
      1. Extrai a geometria da estrutura (vigas, pilares, lajes e bordas).
      2. Completa as cadeias de cotas internas existentes (horizontal e vertical)
         ate as faces externas das vigas de borda.
      3. Adiciona cadeia vertical interna esquerda e cotas das vigas de borda
         nas extremidades dos balancos, escolhendo posicoes livres de textos de laje.
      4. Gera as cotas externas nos 4 lados (TOPO, BASE, ESQUERDA, DIREITA)
         seguindo o padrao de camadas sem duplicar cotas existentes.
      5. Reorganiza automaticamente textos de pilares (com seta DimNote quando
         necessario), vigas e lajes para eliminar sobreposicoes para leitura em obra.
    """
    geo = extrair_geometria_forma(self.dwg)
    if not geo:
        return 0

    self.configurar_estilo()

    bbox = geo["bbox"]
    x_min, y_min, x_max, y_max = bbox
    pts_x_todos = geo["pontos_x_todos"]
    pts_y_todos = geo["pontos_y_todos"]
    pts_x_pilares = geo["pontos_x_pilares"]
    pts_y_bordas = geo["pontos_y_bordas"]

    total_criadas = 0

    # ---------------------------------------------------------------------
    # 1. COMPLETAR CADEIAS INTERNAS EXISTENTES (HORIZONTAL E VERTICAL)
    # ---------------------------------------------------------------------
    cotas_h_internas = [
        c for c in self.cotas_existentes
        if c.get("orient") == "H" and (y_min + 20.0) < c.get("pos_linha", 0.0) < (y_max - 20.0)
    ]
    if cotas_h_internas:
        y_linha_h = cotas_h_internas[0]["pos_linha"]
    else:
        y_linha_h = y_min + 0.78 * (y_max - y_min)

    total_criadas += cotar_cadeia_horizontal(
        self.dwg, pts_x_todos, y_linha_h, y_linha_h, self.cotas_existentes, arredondar_valores=arredondar_valores
    )

    cotas_v_internas = [
        c for c in self.cotas_existentes
        if c.get("orient") == "V" and (x_min + 20.0) < c.get("pos_linha", 0.0) < (x_max - 20.0)
    ]
    if cotas_v_internas:
        x_linha_v_dir = cotas_v_internas[0]["pos_linha"]
    else:
        x_linha_v_dir = x_min + 0.76 * (x_max - x_min)

    total_criadas += cotar_cadeia_vertical(
        self.dwg, pts_y_todos, x_linha_v_dir, x_linha_v_dir, self.cotas_existentes, arredondar_valores=arredondar_valores
    )

    # ---------------------------------------------------------------------
    # 2. CADEIA VERTICAL INTERNA ESQUERDA (JUNTO AO 1o PILAR INTERNO)
    # ---------------------------------------------------------------------
    if len(pts_x_pilares) >= 4:
        x_pilar_esq_int = pts_x_pilares[2]  # face direita do pilar esquerdo (ex: 150.5)
        x_linha_v_esq = x_pilar_esq_int + 32.4  # ex: 182.9
        if abs(x_linha_v_esq - x_linha_v_dir) > 60.0:
            total_criadas += cotar_cadeia_vertical(
                self.dwg, pts_y_todos, x_linha_v_esq, x_linha_v_esq, self.cotas_existentes, arredondar_valores=arredondar_valores
            )

    # ---------------------------------------------------------------------
    # 3. COTAS VERTICAIS DE BALANCO / BORDAS ESQUERDA E DIREITA (14 | 710 | 14)
    # ---------------------------------------------------------------------
    if len(pts_y_bordas) >= 3:
        # Balanco esquerdo (entre borda externa esquerda e 1o pilar)
        if len(pts_x_pilares) >= 2 and (pts_x_pilares[1] - x_min) >= 60.0:
            x_bal_esq = _escolher_x_livre_para_cota_vertical(
                self.dwg,
                x_min + 59.1,
                x_min + 22.0,
                pts_x_pilares[1] - 18.0,
                y_min,
                y_max
            )
            total_criadas += cotar_cadeia_vertical(
                self.dwg, pts_y_bordas, x_bal_esq, x_bal_esq, self.cotas_existentes, arredondar_valores=arredondar_valores
            )

        # Balanco direito (entre ultimo pilar e borda externa direita)
        if len(pts_x_pilares) >= 2 and (x_max - pts_x_pilares[-2]) >= 60.0:
            x_bal_dir = _escolher_x_livre_para_cota_vertical(
                self.dwg,
                pts_x_pilares[-2] + 21.9,
                pts_x_pilares[-2] + 18.0,
                x_max - 22.0,
                y_min,
                y_max
            )
            total_criadas += cotar_cadeia_vertical(
                self.dwg, pts_y_bordas, x_bal_dir, x_bal_dir, self.cotas_existentes, arredondar_valores=arredondar_valores
            )

    # ---------------------------------------------------------------------
    # 4. COTAS EXTERNAS NOS 4 LADOS (TOPO, BASE, ESQUERDA, DIREITA)
    # ---------------------------------------------------------------------
    if incluir_externas:
        total_criadas += self.cotar_lado(
            lado="TOPO",
            bbox_estrutura=bbox,
            pontos_parciais=None,
            pontos_eixos=pts_x_pilares if len(pts_x_pilares) > 2 else None,
            incluir_total=True,
            offsets=(35.0, 64.1, 99.4),
            arredondar_valores=arredondar_valores
        )

        total_criadas += self.cotar_lado(
            lado="BASE",
            bbox_estrutura=bbox,
            pontos_parciais=None,
            pontos_eixos=None,
            incluir_total=True,
            offsets=(25.0, 35.0, 48.6),
            arredondar_valores=arredondar_valores
        )

        total_criadas += self.cotar_lado(
            lado="ESQUERDA",
            bbox_estrutura=bbox,
            pontos_parciais=None,
            pontos_eixos=None,
            incluir_total=True,
            offsets=(25.0, 40.0, 56.5),
            arredondar_valores=arredondar_valores
        )

        total_criadas += self.cotar_lado(
            lado="DIREITA",
            bbox_estrutura=bbox,
            pontos_parciais=None,
            pontos_eixos=None,
            incluir_total=True,
            offsets=(25.0, 40.0, 50.4),
            arredondar_valores=arredondar_valores
        )

    # ---------------------------------------------------------------------
    # 5. REORGANIZAR COTAS APERTADAS E TEXTOS PARA ELIMINAR SOBREPOSICOES
    # ---------------------------------------------------------------------
    _organizar_cotas_apertadas(self.dwg)
    if arredondar_valores:
        aplicar_arredondamento_cotas(self.dwg)
    self.cotas_existentes = coletar_cotas_existentes(self.dwg)
    if organizar_textos:
        organizar_textos_sem_sobreposicao(self.dwg, geo=geo, cotas=self.cotas_existentes)

    return total_criadas


def cotar_pilares_laterais(self, arredondar_valores=True):
    """
    Gera cadeias encadeadas de cotas externas para todos os pilares do contorno
    exterior da planta (esquerda, direita, topo e base), alternando a medida do
    proprio pilar e o vao livre ate o proximo pilar em sequencia.
    Funciona em qualquer planta de formas (com ou sem quadrados/capiteis) e
    calcula automaticamente um afastamento externo livre de sobreposicoes.
    """
    self.configurar_estilo()
    self.cotas_existentes = coletar_cotas_existentes(self.dwg)

    # 1. Identifica eventual quadro de "DETALHE MUDANCA DE SECAO DE PILARES" para ignora-lo
    titulos_det = []
    quadros_200 = []
    self.dwg.iterator.Begin()
    while True:
        tipo = self.dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if self.dwg.iterator.inBlock != 0:
            continue
        lvl = self.dwg.iterator.level
        if tipo == TQSDwg.DWGTYPE_TEXT:
            s = (self.dwg.iterator.text or "").strip().upper()
            if "DETALHE MUDANCA DE SECAO DE PILARES" in s:
                titulos_det.append((self.dwg.iterator.x1, self.dwg.iterator.y1))
        elif tipo == TQSDwg.DWGTYPE_POLYLINE and lvl == 200:
            pts = [self.dwg.iterator.GetPolylinePt(i) for i in range(self.dwg.iterator.xySize)]
            if len(pts) >= 4:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                quadros_200.append((min(xs), min(ys), max(xs), max(ys)))

    caixas_ignorar = []
    for tx, ty in titulos_det:
        for qx1, qy1, qx2, qy2 in quadros_200:
            if (qx1 - 20.0) <= tx <= (qx2 + 20.0) and (qy1 - 20.0) <= ty <= (qy2 + 20.0):
                caixas_ignorar.append((qx1 - 10.0, qy1 - 10.0, qx2 + 10.0, qy2 + 10.0))

    def _dentro_ignorar(x, y):
        return any(ix1 <= x <= ix2 and iy1 <= y <= iy2 for ix1, iy1, ix2, iy2 in caixas_ignorar)

    # 2. Coleta pilares, segmentos de concreto/laje, textos e blocos de corte
    pilares_raw = []
    segs_concreto = []
    boxes_pilares = []
    boxes_textos = []

    self.dwg.iterator.Begin()
    while True:
        tipo = self.dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if self.dwg.iterator.inBlock != 0:
            continue
        lvl = self.dwg.iterator.level

        if tipo == TQSDwg.DWGTYPE_POLYLINE:
            pts = [self.dwg.iterator.GetPolylinePt(i) for i in range(self.dwg.iterator.xySize)]
            if not pts:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            bx = (min(xs), min(ys), max(xs), max(ys))
            if _dentro_ignorar(0.5 * (bx[0] + bx[2]), 0.5 * (bx[1] + bx[3])):
                continue
            dx_b = bx[2] - bx[0]
            dy_b = bx[3] - bx[1]
            if lvl in (2, 3, 4, 5) and len(pts) >= 4 and 8.0 <= dx_b <= 450.0 and 8.0 <= dy_b <= 450.0:
                faces = self._faces_exatas_pilar(pts)
                pilares_raw.append(faces)
                boxes_pilares.append(faces)
            if lvl in (1, 2, 3, 4, 5, 201, 237) and len(pts) >= 2:
                for k in range(len(pts) - 1):
                    segs_concreto.append((pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1]))
        elif tipo == TQSDwg.DWGTYPE_LINE and lvl in (1, 2, 201, 237):
            x1, y1, x2, y2 = self.dwg.iterator.x1, self.dwg.iterator.y1, self.dwg.iterator.x2, self.dwg.iterator.y2
            if not _dentro_ignorar(0.5 * (x1 + x2), 0.5 * (y1 + y2)):
                segs_concreto.append((x1, y1, x2, y2))
        elif tipo == TQSDwg.DWGTYPE_TEXT:
            txt = (self.dwg.iterator.text or "").strip()
            if txt and lvl != 216:
                tx, ty = self.dwg.iterator.x1, self.dwg.iterator.y1
                if not _dentro_ignorar(tx, ty):
                    boxes_textos.append(
                        _bbox_texto(tx, ty, self.dwg.iterator.textHeight, self.dwg.iterator.textAngle, txt)
                    )
        elif tipo == TQSDwg.DWGTYPE_BLOCK:
            bname = (self.dwg.iterator.blockName or "").upper()
            if "CORTE" in bname or "LINCOR" in bname:
                bx_c, by_c = self.dwg.iterator.xc, self.dwg.iterator.yc
                if not _dentro_ignorar(bx_c, by_c):
                    boxes_textos.append((bx_c - 30.0, by_c - 30.0, bx_c + 30.0, by_c + 30.0))

    # Deduplica poligonos de pilares sobrepostos (ex: pilar de mudanca de secao)
    pilares = []
    for pb in pilares_raw:
        if not any(
            abs(pb[0] - u[0]) < 2.0 and abs(pb[1] - u[1]) < 2.0
            and abs(pb[2] - u[2]) < 2.0 and abs(pb[3] - u[3]) < 2.0
            for u in pilares
        ):
            pilares.append(pb)

    if len(pilares) < 2:
        return 0

    def _seg_cruza_box(x1, y1, x2, y2, box):
        bx1, by1, bx2, by2 = box
        if max(x1, x2) < bx1 or min(x1, x2) > bx2 or max(y1, y2) < by1 or min(y1, y2) > by2:
            return False
        # Se algum ponto esta dentro, ou cruza a caixa (amostragem + clipping exato)
        if (bx1 <= x1 <= bx2 and by1 <= y1 <= by2) or (bx1 <= x2 <= bx2 and by1 <= y2 <= by2):
            return True
        dx = x2 - x1
        dy = y2 - y1
        t0, t1 = 0.0, 1.0
        for p_v, q_v in (
            (-dx, x1 - bx1),
            (dx, bx2 - x1),
            (-dy, y1 - by1),
            (dy, by2 - y1),
        ):
            if abs(p_v) < 1e-9:
                if q_v < 0.0:
                    return False
            else:
                r = q_v / p_v
                if p_v < 0.0:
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

    def _cota_ja_existe_lado_ext(a, b, orient, borda_ref, direcao):
        pmin, pmax = min(a, b), max(a, b)
        for c in self.cotas_existentes:
            if c.get("orient") != orient:
                continue
            if c.get("p1") is None or c.get("p2") is None:
                continue
            cmin = min(c["p1"], c["p2"])
            cmax = max(c["p1"], c["p2"])
            if abs(cmin - pmin) <= 2.5 and abs(cmax - pmax) <= 2.5:
                delta = (c["pos_linha"] - borda_ref) * direcao
                if -15.0 <= delta <= 400.0:
                    return True
        return False

    def _escolher_pos_externa(orient, direcao, borda_ref, s_min, s_max):
        # Distancia confortavel inicial: 55 cm para fora da borda externa local
        extras = (0.0, 20.0, 40.0, 65.0, 90.0, 120.0, 155.0, 195.0, 240.0, 290.0)
        candidatos = [borda_ref + direcao * (55.0 + d) for d in extras]

        melhor_pos = candidatos[0]
        menor_penalidade = float("inf")

        for pos_c in candidatos:
            if orient == "V":
                # Texto da cota vertical fica a esquerda da linha (h=10 cm)
                box_band = (pos_c - 15.0, s_min - 14.0, pos_c + 5.0, s_max + 14.0)
                box_band_cota = (pos_c - 20.0, s_min - 14.0, pos_c + 14.0, s_max + 14.0)
            else:
                # Texto da cota horizontal fica acima da linha (h=10 cm)
                box_band = (s_min - 14.0, pos_c - 5.0, s_max + 14.0, pos_c + 15.0)
                box_band_cota = (s_min - 14.0, pos_c - 14.0, s_max + 14.0, pos_c + 20.0)

            pen = 0
            for pb in boxes_pilares:
                if _boxes_colidem(box_band, pb, margem=5.0):
                    pen += 100
            for x1, y1, x2, y2 in segs_concreto:
                if _seg_cruza_box(x1, y1, x2, y2, box_band):
                    # Se for uma viga perpendicular de outra ala em L que se estende >300 cm para fora,
                    # nao empurra a cota indefinidamente para longe
                    if orient == "V":
                        ext_out = (max(x1, x2) - borda_ref) * direcao if direcao > 0 else (borda_ref - min(x1, x2))
                        eh_ala_perp = abs(y2 - y1) <= 15.0 and ext_out > 300.0
                    else:
                        ext_out = (max(y1, y2) - borda_ref) * direcao if direcao > 0 else (borda_ref - min(y1, y2))
                        eh_ala_perp = abs(x2 - x1) <= 15.0 and ext_out > 300.0
                    pen += 1 if eh_ala_perp else 50
            for tb in boxes_textos:
                if _boxes_colidem(box_band, tb, margem=4.0):
                    pen += 20
            for c in self.cotas_existentes:
                btxt = c.get("bbox_texto")
                if btxt and _boxes_colidem(box_band, btxt, margem=4.0):
                    pen += 25
                for ln in c.get("lines", []):
                    _, lx1, ly1, lx2, ly2 = ln
                    if abs(lx1 - lx2) < 0.05 and abs(ly1 - ly2) < 0.05:
                        continue
                    if _seg_cruza_box(lx1, ly1, lx2, ly2, box_band_cota):
                        pen += 30
                if c.get("orient") == orient and c.get("p1") is not None and c.get("p2") is not None:
                    cmin = min(c["p1"], c["p2"])
                    cmax = max(c["p1"], c["p2"])
                    if not (cmax < s_min - 10.0 or cmin > s_max + 10.0):
                        if abs(c["pos_linha"] - pos_c) < 28.0:
                            pen += 30

            if pen == 0:
                return pos_c
            if pen < menor_penalidade:
                menor_penalidade = pen
                melhor_pos = pos_c

        return melhor_pos

    total_criadas = 0
    tol_alin = 120.0

    configs_lados = (
        # (nome, orient, direcao, reverse_ext)
        ("ESQ", "V", -1.0, False),
        ("DIR", "V", 1.0, True),
        ("SUP", "H", 1.0, True),
        ("INF", "H", -1.0, False),
    )

    for lado, orient, direcao, reverse_ext in configs_lados:
        if lado == "ESQ":
            key_ext = lambda p: p[0]
            span_fn = lambda p: (p[1], p[3])
        elif lado == "DIR":
            key_ext = lambda p: p[2]
            span_fn = lambda p: (p[1], p[3])
        elif lado == "SUP":
            key_ext = lambda p: p[3]
            span_fn = lambda p: (p[0], p[2])
        else:
            key_ext = lambda p: p[1]
            span_fn = lambda p: (p[0], p[2])

        ordenados = sorted(pilares, key=key_ext, reverse=reverse_ext)
        grupos = []
        for p in ordenados:
            v = key_ext(p)
            alocado = False
            for g in grupos:
                if abs(v - g["ref"]) <= tol_alin:
                    g["pilares"].append(p)
                    alocado = True
                    break
            if not alocado:
                grupos.append({"ref": v, "pilares": [p]})

        # Varredura de sombra do mais externo para o mais interno (filtra apenas contorno)
        sombras = []
        cadeias = []
        for g in grupos:
            visiveis = []
            for p in g["pilares"]:
                a, b = span_fn(p)
                mid = 0.5 * (a + b)
                if not any((smin - 5.0) <= mid <= (smax + 5.0) for smin, smax in sombras):
                    visiveis.append(p)

            novas = []
            if len(visiveis) >= 2:
                visiveis.sort(key=lambda p: span_fn(p)[0])
                # Remove pilares paralelos no mesmo trecho (ex: junta de dilatacao lado a lado no outro eixo),
                # mantendo o mais externo
                vis_seq = []
                for p in visiveis:
                    a_p, b_p = span_fn(p)
                    if vis_seq:
                        a_ant, b_ant = span_fn(vis_seq[-1])
                        if a_p < b_ant - 2.0 and b_p > a_ant + 2.0:
                            # Sobrepoe longitudinalmente -> mantem apenas o mais externo
                            if (key_ext(p) - key_ext(vis_seq[-1])) * direcao > 0.0:
                                vis_seq[-1] = p
                            continue
                    vis_seq.append(p)

                if len(vis_seq) >= 2:
                    sub = [vis_seq[0]]
                    for p in vis_seq[1:]:
                        meio_vao = 0.5 * (span_fn(sub[-1])[1] + span_fn(p)[0])
                        if any((smin + 10.0) < meio_vao < (smax - 10.0) for smin, smax in sombras):
                            if len(sub) >= 2:
                                novas.append(sub)
                            sub = [p]
                        else:
                            sub.append(p)
                    if len(sub) >= 2:
                        novas.append(sub)

                for c in novas:
                    cadeias.append(c)
                    sombras.append((min(span_fn(p)[0] for p in c), max(span_fn(p)[1] for p in c)))
                if not novas and len(vis_seq) == 1:
                    a, b = span_fn(vis_seq[0])
                    sombras.append((a, b))
            elif len(visiveis) == 1:
                a, b = span_fn(visiveis[0])
                sombras.append((a, b))

        # Para cada cadeia externa do contorno, posiciona por fora e gera as cotas encadeadas
        for cadeia in cadeias:
            s_min = min(span_fn(p)[0] for p in cadeia)
            s_max = max(span_fn(p)[1] for p in cadeia)
            if direcao < 0:
                face_ext = min(key_ext(p) for p in cadeia)
            else:
                face_ext = max(key_ext(p) for p in cadeia)

            # Considera balancos/sacadas/vigas ate 250 cm fora da face dos pilares desta cadeia
            borda_local = face_ext
            for x1, y1, x2, y2 in segs_concreto:
                if orient == "V":
                    seg_s1, seg_s2 = min(y1, y2), max(y1, y2)
                    ov = min(seg_s2, s_max) - max(seg_s1, s_min)
                    if ov < 25.0:
                        continue
                    val_ext = min(x1, x2) if direcao < 0 else max(x1, x2)
                else:
                    seg_s1, seg_s2 = min(x1, x2), max(x1, x2)
                    ov = min(seg_s2, s_max) - max(seg_s1, s_min)
                    if ov < 25.0:
                        continue
                    val_ext = min(y1, y2) if direcao < 0 else max(y1, y2)

                dist_fora = (val_ext - face_ext) * direcao
                if 0.0 < dist_fora <= 250.0:
                    if (val_ext - borda_local) * direcao > 0.0:
                        borda_local = val_ext

            pos_c = _escolher_pos_externa(orient, direcao, borda_local, s_min, s_max)

            # Gera cadeia continua: pilar_0 -> vao_0_1 -> pilar_1 -> ... -> pilar_n
            for idx, p in enumerate(cadeia):
                a_i, b_i = span_fn(p)
                ref_i = key_ext(p)

                # 1) Medida do proprio pilar
                if (b_i - a_i) >= 3.0 and not _cota_ja_existe_lado_ext(a_i, b_i, orient, borda_local, direcao):
                    if orient == "V":
                        criar_dim_vertical(
                            self.dwg, ref_i, a_i, ref_i, b_i, pos_c, 0.5 * (a_i + b_i),
                            arredondar=arredondar_valores,
                        )
                        boxes_textos.append((pos_c - 14.0, a_i, pos_c + 2.0, b_i))
                    else:
                        criar_dim_horizontal(
                            self.dwg, a_i, ref_i, b_i, ref_i, 0.5 * (a_i + b_i), pos_c,
                            arredondar=arredondar_valores,
                        )
                        boxes_textos.append((a_i, pos_c - 2.0, b_i, pos_c + 14.0))
                    _registrar_cota_em_memoria(self.cotas_existentes, orient, a_i, b_i, pos_c)
                    total_criadas += 1

                # 2) Distancia livre ate o proximo pilar (ignora fresta < 5 cm de junta de dilatacao)
                if idx + 1 < len(cadeia):
                    p_next = cadeia[idx + 1]
                    a_next, _ = span_fn(p_next)
                    ref_next = key_ext(p_next)
                    if (a_next - b_i) >= 5.0 and not _cota_ja_existe_lado_ext(b_i, a_next, orient, borda_local, direcao):
                        if orient == "V":
                            criar_dim_vertical(
                                self.dwg, ref_i, b_i, ref_next, a_next, pos_c, 0.5 * (b_i + a_next),
                                arredondar=arredondar_valores,
                            )
                            boxes_textos.append((pos_c - 14.0, b_i, pos_c + 2.0, a_next))
                        else:
                            criar_dim_horizontal(
                                self.dwg, b_i, ref_i, a_next, ref_next, 0.5 * (b_i + a_next), pos_c,
                                arredondar=arredondar_valores,
                            )
                            boxes_textos.append((b_i, pos_c - 2.0, a_next, pos_c + 14.0))
                        _registrar_cota_em_memoria(self.cotas_existentes, orient, b_i, a_next, pos_c)
                        total_criadas += 1

    self.cotas_existentes = coletar_cotas_existentes(self.dwg)
    return total_criadas

