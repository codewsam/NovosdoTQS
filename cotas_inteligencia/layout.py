# -*- coding: utf-8 -*-
"""
Motor de Planejamento e Layout Anti-Colisao de Cotas para TQS.

Combina tres algoritmos comprovados de CAD tecnico adaptados ao TQS (cm):
  1. Cadeias externas por escala + supressao de camadas identicas (estilo arch/dimension)
  2. Empilhamento anti-colisao por niveis/faixas de intervalo (estilo mech/dimension)
  3. Buscador de corredor interno de menor custo (evitando pilares, vigas, vazios e textos)
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

from .modelos import (
    BBox,
    CenaForma,
    ConfigEscala,
    CotaExistente,
    CotaIntent,
    Obstaculo,
    estimar_bbox_texto_tqs,
)


def filtrar_pontos_proximos(pontos: Sequence[float], tol_cm: float = 0.5) -> List[float]:
    if not pontos:
        return []
    ordenados = sorted(float(p) for p in pontos)
    saida = [ordenados[0]]
    for p in ordenados[1:]:
        if abs(p - saida[-1]) >= tol_cm:
            saida.append(p)
    return saida


def _assinatura_cadeia(pontos: Sequence[float], tol_cm: float = 1.5) -> Tuple[int, ...]:
    """Assinatura discretizada para detectar se duas cadeias sao identicas."""
    passo = max(0.5, tol_cm)
    return tuple(int(round(p / passo)) for p in filtrar_pontos_proximos(pontos, tol_cm=0.5))


def cota_ja_coberta(
    intent: CotaIntent,
    cotas_existentes: Sequence[CotaExistente],
    cfg: ConfigEscala,
) -> bool:
    """Verifica se a intencao ja existe no DWG dentro da tolerancia geometrica."""
    a1, a2 = intent.intervalo
    for c in cotas_existentes:
        if c.orient != intent.orient:
            continue
        if abs(c.pos_linha - intent.pos_linha) > cfg.tolerancia_mesma_faixa_cm:
            continue
        if c.p1 is not None and c.p2 is not None:
            b1, b2 = min(c.p1, c.p2), max(c.p1, c.p2)
            if (
                abs(a1 - b1) <= cfg.tolerancia_duplicidade_cm
                and abs(a2 - b2) <= cfg.tolerancia_duplicidade_cm
            ):
                return True
    return False


def filtrar_redundancias(
    intents: Sequence[CotaIntent],
    cotas_existentes: Sequence[CotaExistente],
    cfg: ConfigEscala,
) -> List[CotaIntent]:
    """Remove intencoes duplicadas entre si ou ja presentes no DWG."""
    aprovadas: List[CotaIntent] = []
    for it in sorted(intents, key=lambda x: (x.prioridade, x.lado, x.nivel_alocado)):
        if it.vao < 0.5:
            continue
        if cota_ja_coberta(it, cotas_existentes, cfg):
            continue

        a1, a2 = it.intervalo
        duplicada = False
        for prev in aprovadas:
            if prev.orient != it.orient:
                continue
            if abs(prev.pos_linha - it.pos_linha) > cfg.tolerancia_mesma_faixa_cm:
                continue
            b1, b2 = prev.intervalo
            if (
                abs(a1 - b1) <= cfg.tolerancia_duplicidade_cm
                and abs(a2 - b2) <= cfg.tolerancia_duplicidade_cm
            ):
                duplicada = True
                break
        if not duplicada:
            aprovadas.append(it)
    return aprovadas


def _faixa_colide_obstaculos(
    orient: str,
    p_min: float,
    p_max: float,
    pos_linha: float,
    meia_largura_faixa: float,
    obstaculos: Sequence[Obstaculo],
    cotas_existentes: Sequence[CotaExistente],
) -> bool:
    if orient == "H":
        faixa = BBox(p_min, pos_linha - meia_largura_faixa, p_max, pos_linha + meia_largura_faixa)
    else:
        faixa = BBox(pos_linha - meia_largura_faixa, p_min, pos_linha + meia_largura_faixa, p_max)

    for obs in obstaculos:
        if obs.categoria in ("texto_pilar", "texto_viga", "texto_laje", "bolinha", "pilar", "corte", "outro"):
            if faixa.colide(obs.bbox, margem=1.5):
                return True

    for c in cotas_existentes:
        if faixa.colide(c.bbox_texto, margem=1.5):
            return True

    return False


def alocar_cadeias_externas(
    cena: CenaForma,
    lado: str,
    pontos_parciais: Optional[Sequence[float]] = None,
    pontos_eixos: Optional[Sequence[float]] = None,
    incluir_total: bool = True,
    evitar_obstaculos: bool = True,
    max_desvios_faixa: int = 8,
) -> List[CotaIntent]:
    """
    Planeja as camadas externas de um lado da planta (TOPO, BASE, ESQUERDA, DIREITA):
      - Calcula offsets dinamicamente pela escala (ConfigEscala)
      - Suprime camadas identicas (ex: se 'parciais' == 'eixos' ou == 'total', nao repete!)
      - Empurra a faixa para fora se houver obstaculos/textos/cotas existentes no caminho
    """
    cfg = cena.config
    bb = cena.bbox_estrutura
    lado_u = lado.upper()

    if lado_u in ("TOPO", "BASE"):
        orient = "H"
        p_total = [bb.xmin, bb.xmax]
        ref_borda = bb.ymax if lado_u == "TOPO" else bb.ymin
        sinal = +1.0 if lado_u == "TOPO" else -1.0
    elif lado_u in ("ESQUERDA", "DIREITA"):
        orient = "V"
        p_total = [bb.ymin, bb.ymax]
        ref_borda = bb.xmax if lado_u == "DIREITA" else bb.xmin
        sinal = +1.0 if lado_u == "DIREITA" else -1.0
    else:
        raise ValueError(f"Lado invalido: {lado}")

    camadas_brutas: List[Tuple[str, List[float]]] = []
    if pontos_parciais:
        pts = filtrar_pontos_proximos(pontos_parciais)
        if len(pts) >= 2:
            camadas_brutas.append(("parcial", pts))
    if pontos_eixos:
        pts = filtrar_pontos_proximos(pontos_eixos)
        if len(pts) >= 2:
            camadas_brutas.append(("eixos", pts))
    if incluir_total:
        camadas_brutas.append(("total", p_total))

    # Supressao inteligente de camadas identicas (mantem sempre a camada mais externa/significativa)
    assinaturas_vistas: set[Tuple[int, ...]] = set()
    camadas_unicas: List[Tuple[str, List[float]]] = []
    for nome, pts in reversed(camadas_brutas):
        sig = _assinatura_cadeia(pts, tol_cm=cfg.tolerancia_duplicidade_cm)
        if sig in assinaturas_vistas:
            continue
        assinaturas_vistas.add(sig)
        camadas_unicas.append((nome, pts))
    camadas_unicas.reverse()

    intents: List[CotaIntent] = []
    offset_atual = cfg.primeiro_offset_cm
    meia_faixa = cfg.altura_texto_cm * 0.85

    for idx_camada, (nome_camada, pts) in enumerate(camadas_unicas):
        p_min, p_max = pts[0], pts[-1]
        pos = ref_borda + sinal * offset_atual

        if evitar_obstaculos:
            desvios = 0
            while desvios < max_desvios_faixa and _faixa_colide_obstaculos(
                orient=orient,
                p_min=p_min,
                p_max=p_max,
                pos_linha=pos,
                meia_largura_faixa=meia_faixa,
                obstaculos=cena.obstaculos,
                cotas_existentes=cena.cotas,
            ):
                offset_atual += cfg.passo_camada_cm * 0.5
                pos = ref_borda + sinal * offset_atual
                desvios += 1

        for i in range(len(pts) - 1):
            intents.append(
                CotaIntent(
                    orient=orient,
                    p1=pts[i],
                    p2=pts[i + 1],
                    ref_perpendicular=ref_borda,
                    pos_linha=round(pos, 2),
                    camada=nome_camada,
                    lado=lado_u,
                    nivel_alocado=idx_camada,
                    prioridade=idx_camada + 1,
                    origem=f"externa_{lado_u.lower()}_{nome_camada}",
                )
            )
        offset_atual += cfg.passo_camada_cm

    return filtrar_redundancias(intents, cena.cotas, cfg)


def alocar_cotas_por_niveis(
    intents: Sequence[CotaIntent],
    cfg: ConfigEscala,
    sinal: float = 1.0,
) -> List[CotaIntent]:
    """
    Empilhador anti-colisao por niveis (inspirado em layout_dimensions):
    Se duas cotas paralelas competirem pela mesma faixa, promove a segunda
    para o menor nivel livre onde o intervalo do seu texto nao colide com nenhuma
    cota ja alocada em occupied[(orient, lado, nivel)].
    """
    ocupados: Dict[Tuple[str, str, int], List[Tuple[float, float]]] = defaultdict(list)
    passo = cfg.passo_camada_cm
    folga_along = cfg.altura_texto_cm * 1.2
    resultado: List[CotaIntent] = []

    for it in sorted(intents, key=lambda x: (x.prioridade, x.vao)):
        texto_est = f"{it.vao:.1f}"
        larg_txt = max(cfg.altura_texto_cm * 1.4, len(texto_est) * cfg.altura_texto_cm * 0.85)
        span_efetivo = max(it.vao, larg_txt + folga_along)
        ini = it.meio - 0.5 * span_efetivo
        fim = it.meio + 0.5 * span_efetivo

        nivel = it.nivel_alocado
        while True:
            chave = (it.orient, it.lado, nivel)
            colide = any(not (fim <= a or ini >= b) for (a, b) in ocupados[chave])
            if not colide:
                ocupados[chave].append((ini, fim))
                delta_nivel = nivel - it.nivel_alocado
                novo_pos = it.pos_linha + sinal * delta_nivel * passo
                resultado.append(
                    CotaIntent(
                        orient=it.orient,
                        p1=it.p1,
                        p2=it.p2,
                        ref_perpendicular=it.ref_perpendicular,
                        pos_linha=round(novo_pos, 2),
                        camada=it.camada,
                        lado=it.lado,
                        nivel_alocado=nivel,
                        prioridade=it.prioridade,
                        origem=it.origem,
                    )
                )
                break
            nivel += 1

    return resultado


def escolher_melhor_corredor(
    cena: CenaForma,
    orient: str,
    pontos_cadeia: Sequence[float],
    faixa_min: float,
    faixa_max: float,
    preferido: Optional[float] = None,
    passo_busca_cm: float = 5.0,
) -> Tuple[float, float]:
    """
    Varre posicoes candidatas dentro de [faixa_min, faixa_max] para uma cadeia
    interna (H ou V) e escolhe a coordenada de menor custo contra pilares, vazios,
    textos estruturais, bolinhas e cotas existentes.

    Retorna: (melhor_coord, custo_minimo).
    """
    pts = filtrar_pontos_proximos(pontos_cadeia)
    if len(pts) < 2 or faixa_max <= faixa_min:
        coord = preferido if preferido is not None else 0.5 * (faixa_min + faixa_max)
        return (coord, 0.0)

    cfg = cena.config
    p_ini, p_fim = pts[0], pts[-1]
    h_txt = cfg.altura_texto_cm

    candidatos: List[float] = []
    if preferido is not None and faixa_min <= preferido <= faixa_max:
        candidatos.append(float(preferido))
    cur = faixa_min
    while cur <= faixa_max + 1e-6:
        candidatos.append(round(cur, 2))
        cur += max(2.0, passo_busca_cm)

    melhor_coord = candidatos[0]
    melhor_custo = float("inf")

    for cand in candidatos:
        custo = 0.0
        # Penalidade leve por se afastar da posicao preferida (desempate estavel)
        if preferido is not None:
            custo += abs(cand - preferido) * 0.01

        # Segmento da linha da cadeia
        if orient == "H":
            lx1, ly1, lx2, ly2 = p_ini, cand, p_fim, cand
        else:
            lx1, ly1, lx2, ly2 = cand, p_ini, cand, p_fim

        # Caixas previstas dos textos da cadeia
        caixas_texto: List[BBox] = []
        for i in range(len(pts) - 1):
            meio = 0.5 * (pts[i] + pts[i + 1])
            txt = f"{abs(pts[i + 1] - pts[i]):.0f}"
            if orient == "H":
                caixas_texto.append(estimar_bbox_texto_tqs(meio - h_txt, cand + 2.0, h_txt, 0.0, txt))
            else:
                caixas_texto.append(estimar_bbox_texto_tqs(cand - 2.0, meio - h_txt, h_txt, 90.0, txt))

        # Avaliar contra obstaculos
        for obs in cena.obstaculos:
            if obs.categoria in ("texto_pilar", "texto_viga", "texto_laje", "bolinha"):
                if obs.bbox.intercepta_segmento(lx1, ly1, lx2, ly2, margem=2.0):
                    custo += 15.0
                for tb in caixas_texto:
                    if tb.colide(obs.bbox, margem=2.5):
                        custo += 25.0
            elif obs.categoria in ("pilar", "vazio"):
                if obs.bbox.intercepta_segmento(lx1, ly1, lx2, ly2, margem=1.5):
                    custo += 20.0
                for tb in caixas_texto:
                    if tb.colide(obs.bbox, margem=2.0):
                        custo += 30.0

        # Avaliar contra cotas ja existentes
        for c in cena.cotas:
            if c.bbox_texto.intercepta_segmento(lx1, ly1, lx2, ly2, margem=1.5):
                custo += 18.0
            for tb in caixas_texto:
                if tb.colide(c.bbox_texto, margem=2.0):
                    custo += 30.0

        if custo < melhor_custo:
            melhor_custo = custo
            melhor_coord = cand

    return (melhor_coord, round(melhor_custo, 2))
