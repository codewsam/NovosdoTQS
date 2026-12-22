# -*- coding: utf-8 -*-
"""
Motor de Auditoria (Critique) de Cotas para Plantas de Formas TQS.

Inspirado na arquitetura Critique -> Refine de sistemas CAD modernos,
mas 100% calibrado para o dominio TQS (cm, IPOCOT, niveis estruturais,
regra de arredondamento G3 e legibilidade executiva em obra).
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .modelos import (
    BBox,
    CenaForma,
    ConfigEscala,
    CotaExistente,
    Obstaculo,
    ProblemaCota,
    RelatorioAuditoria,
    arredondar_valor_g3,
)

CATEGORIAS_TEXTO_ESTRUTURAL = {
    "texto_pilar",
    "texto_viga",
    "texto_laje",
    "bolinha",
}
CATEGORIAS_ZONA_PROIBIDA = {"pilar", "vazio"}


class IndiceEspacialGrade:
    """Indice espacial leve em grade 2D (zero dependencias externas)."""

    def __init__(self, tamanho_celula: float = 50.0):
        self.celula = max(5.0, float(tamanho_celula))
        self._buckets: Dict[Tuple[int, int], List[int]] = defaultdict(list)

    def _celulas(self, box: BBox) -> Iterable[Tuple[int, int]]:
        ix0 = int(math.floor(box.xmin / self.celula))
        ix1 = int(math.floor(box.xmax / self.celula))
        iy0 = int(math.floor(box.ymin / self.celula))
        iy1 = int(math.floor(box.ymax / self.celula))
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                yield (ix, iy)

    def inserir(self, idx: int, box: BBox) -> None:
        for c in self._celulas(box):
            self._buckets[c].append(idx)

    def consultar(self, box: BBox) -> Set[int]:
        achados: Set[int] = set()
        for c in self._celulas(box):
            if c in self._buckets:
                achados.update(self._buckets[c])
        return achados


def _parse_numero_cota(texto: str) -> Optional[float]:
    s = str(texto or "").strip().replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _checar_sobreposicao_cotas(
    cotas: List[CotaExistente], cfg: ConfigEscala
) -> List[ProblemaCota]:
    """Detecta pares de cotas cujos textos se sobrepoem (dim_overlap)."""
    problemas: List[ProblemaCota] = []
    if len(cotas) < 2:
        return problemas

    margem = cfg.tolerancia_sobreposicao_cm
    indice = IndiceEspacialGrade(tamanho_celula=max(40.0, cfg.altura_texto_cm * 5.0))
    for i, c in enumerate(cotas):
        indice.inserir(i, c.bbox_texto.expandida(margem))

    vistos: Set[Tuple[int, int]] = set()
    for i, c1 in enumerate(cotas):
        for j in indice.consultar(c1.bbox_texto.expandida(margem)):
            if j <= i or (i, j) in vistos:
                continue
            vistos.add((i, j))
            c2 = cotas[j]
            if c1.bbox_texto.colide(c2.bbox_texto, margem=margem):
                area = c1.bbox_texto.area_intersecao(c2.bbox_texto)
                cx = 0.5 * (c1.bbox_texto.centro[0] + c2.bbox_texto.centro[0])
                cy = 0.5 * (c1.bbox_texto.centro[1] + c2.bbox_texto.centro[1])
                problemas.append(
                    ProblemaCota(
                        codigo="dim_overlap",
                        severidade="alta",
                        mensagem=(
                            f"Sobreposicao entre textos de cota '{c1.texto}' ({c1.id}) "
                            f"e '{c2.texto}' ({c2.id})."
                        ),
                        cotas_ids=[c1.id, c2.id],
                        ponto_foco=(cx, cy),
                        penalidade=10.0,
                        dados={"area_cm2": round(area, 2)},
                    )
                )
    return problemas


def _checar_colisao_obstaculos(
    cotas: List[CotaExistente], obstaculos: List[Obstaculo], cfg: ConfigEscala
) -> List[ProblemaCota]:
    """
    Detecta:
      - dim_text_collision: texto de cota batendo em texto de pilar/viga/laje/bolinha
      - dim_concrete_collision: texto de cota em cima de pilar fisico (Nivel 4) ou vazio (X)
      - dim_line_crossing: linha principal da cota cortando texto estrutural
    """
    problemas: List[ProblemaCota] = []
    if not cotas or not obstaculos:
        return problemas

    margem = cfg.margem_texto_cm
    indice = IndiceEspacialGrade(tamanho_celula=60.0)
    for idx, obs in enumerate(obstaculos):
        indice.inserir(idx, obs.bbox.expandida(margem))

    for c in cotas:
        # 1) Texto da cota x obstaculos
        cands = indice.consultar(c.bbox_texto.expandida(margem))
        for oi in cands:
            obs = obstaculos[oi]
            if not c.bbox_texto.colide(obs.bbox, margem=margem):
                continue

            if obs.categoria in CATEGORIAS_TEXTO_ESTRUTURAL:
                problemas.append(
                    ProblemaCota(
                        codigo="dim_text_collision",
                        severidade="alta",
                        mensagem=(
                            f"Texto de cota '{c.texto}' ({c.id}) colide com "
                            f"{obs.categoria} '{obs.texto}' (nivel {obs.nivel})."
                        ),
                        cotas_ids=[c.id],
                        obstaculo_id=obs.id,
                        ponto_foco=c.bbox_texto.centro,
                        penalidade=8.0,
                        dados={"categoria": obs.categoria, "nivel": obs.nivel},
                    )
                )
            elif obs.categoria in CATEGORIAS_ZONA_PROIBIDA:
                problemas.append(
                    ProblemaCota(
                        codigo="dim_concrete_collision",
                        severidade="media",
                        mensagem=(
                            f"Texto de cota '{c.texto}' ({c.id}) sobreposto a "
                            f"{obs.categoria} (nivel {obs.nivel})."
                        ),
                        cotas_ids=[c.id],
                        obstaculo_id=obs.id,
                        ponto_foco=c.bbox_texto.centro,
                        penalidade=6.0,
                        dados={"categoria": obs.categoria, "nivel": obs.nivel},
                    )
                )

        # 2) Linha principal da cota cortando textos estruturais
        if c.linha_principal is not None:
            lx1, ly1, lx2, ly2 = c.linha_principal
            lbox = BBox(min(lx1, lx2), min(ly1, ly2), max(lx1, lx2), max(ly1, ly2))
            for oi in indice.consultar(lbox.expandida(1.5)):
                obs = obstaculos[oi]
                if obs.categoria not in CATEGORIAS_TEXTO_ESTRUTURAL:
                    continue
                if obs.bbox.intercepta_segmento(lx1, ly1, lx2, ly2, margem=1.0):
                    problemas.append(
                        ProblemaCota(
                            codigo="dim_line_crossing",
                            severidade="media",
                            mensagem=(
                                f"Linha da cota '{c.texto}' ({c.id}) corta "
                                f"{obs.categoria} '{obs.texto}'."
                            ),
                            cotas_ids=[c.id],
                            obstaculo_id=obs.id,
                            ponto_foco=obs.bbox.centro,
                            penalidade=4.5,
                            dados={"categoria": obs.categoria},
                        )
                    )

    return problemas


def _checar_redundancias(
    cotas: List[CotaExistente], cfg: ConfigEscala
) -> List[ProblemaCota]:
    """Detecta cotas duplicadas cobrindo o mesmo intervalo na mesma faixa."""
    problemas: List[ProblemaCota] = []
    tol_seg = cfg.tolerancia_duplicidade_cm
    tol_faixa = cfg.tolerancia_mesma_faixa_cm

    for i in range(len(cotas)):
        c1 = cotas[i]
        if c1.p1 is None or c1.p2 is None:
            continue
        a1, a2 = min(c1.p1, c1.p2), max(c1.p1, c1.p2)
        for j in range(i + 1, len(cotas)):
            c2 = cotas[j]
            if c1.orient != c2.orient or c2.p1 is None or c2.p2 is None:
                continue
            if abs(c1.pos_linha - c2.pos_linha) > tol_faixa:
                continue
            b1, b2 = min(c2.p1, c2.p2), max(c2.p1, c2.p2)
            if abs(a1 - b1) <= tol_seg and abs(a2 - b2) <= tol_seg:
                problemas.append(
                    ProblemaCota(
                        codigo="dim_redundant",
                        severidade="media",
                        mensagem=(
                            f"Cota redundante/duplicada: '{c1.texto}' ({c1.id}) e "
                            f"'{c2.texto}' ({c2.id}) no mesmo trecho [{a1:.1f}, {a2:.1f}]."
                        ),
                        cotas_ids=[c1.id, c2.id],
                        ponto_foco=c2.bbox_texto.centro,
                        penalidade=5.0,
                    )
                )
    return problemas


def _checar_estreitas_expulsas(
    cotas: List[CotaExistente], cfg: ConfigEscala
) -> List[ProblemaCota]:
    """
    Detecta cotas estreitas (< vao_estreito_limite_cm) cujo texto foi jogado
    pelo TQS para fora do intervalo [p1, p2].
    """
    problemas: List[ProblemaCota] = []
    for c in cotas:
        if c.orient not in ("H", "V") or c.p1 is None or c.p2 is None:
            continue
        a1, a2 = min(c.p1, c.p2), max(c.p1, c.p2)
        vao = a2 - a1
        if vao >= cfg.vao_estreito_limite_cm:
            continue

        cx, cy = c.bbox_texto.centro
        coord = cx if c.orient == "H" else cy
        if coord < a1 - 1.5 or coord > a2 + 1.5:
            problemas.append(
                ProblemaCota(
                    codigo="dim_narrow_kicked",
                    severidade="baixa",
                    mensagem=(
                        f"Cota estreita '{c.texto}' ({c.id}, vao {vao:.1f} cm) "
                        f"teve texto expulso para fora do segmento."
                    ),
                    cotas_ids=[c.id],
                    ponto_foco=(cx, cy),
                    penalidade=3.0,
                    dados={"vao_cm": round(vao, 2)},
                )
            )
    return problemas


def _checar_verdade_geometrica(
    cotas: List[CotaExistente], tolerancia_cm: float = 0.75
) -> List[ProblemaCota]:
    """
    Valida dim_truth: verifica se o texto exibido corresponde a distancia geometrica real
    (aceitando tanto o valor exato quanto o arredondamento oficial G3 de 0.5 cm).
    """
    problemas: List[ProblemaCota] = []
    for c in cotas:
        vao = c.vao
        val = _parse_numero_cota(c.texto)
        if vao is None or val is None:
            continue
        val_g3 = arredondar_valor_g3(vao)
        erro_exato = abs(val - vao)
        erro_g3 = abs(val - val_g3)
        if min(erro_exato, erro_g3) > tolerancia_cm:
            problemas.append(
                ProblemaCota(
                    codigo="dim_truth",
                    severidade="alta",
                    mensagem=(
                        f"Divergencia geometrica na cota {c.id}: texto='{c.texto}', "
                        f"medido={vao:.1f} cm (esperado G3={val_g3:.1f})."
                    ),
                    cotas_ids=[c.id],
                    ponto_foco=c.bbox_texto.centro,
                    penalidade=12.0,
                    dados={"texto_val": val, "medido_cm": round(vao, 2), "esperado_g3": val_g3},
                )
            )
    return problemas


def auditar_cena(cena: CenaForma) -> RelatorioAuditoria:
    """Executa todas as verificacoes de qualidade de cotas sobre uma CenaForma."""
    problemas: List[ProblemaCota] = []
    problemas.extend(_checar_sobreposicao_cotas(cena.cotas, cena.config))
    problemas.extend(_checar_colisao_obstaculos(cena.cotas, cena.obstaculos, cena.config))
    problemas.extend(_checar_redundancias(cena.cotas, cena.config))
    problemas.extend(_checar_estreitas_expulsas(cena.cotas, cena.config))
    problemas.extend(_checar_verdade_geometrica(cena.cotas))

    penalidade_total = sum(p.penalidade for p in problemas)
    # Score 0..100 normalizado pelo tamanho do desenho para nao punir injustamente plantas grandes
    fator_escala_planta = max(1.0, len(cena.cotas) / 15.0)
    score = max(0.0, 100.0 - (penalidade_total / fator_escala_planta))

    contagem: Dict[str, int] = defaultdict(int)
    for p in problemas:
        contagem[p.codigo] += 1

    return RelatorioAuditoria(
        total_cotas=len(cena.cotas),
        score=round(score, 2),
        penalidade_total=round(penalidade_total, 2),
        problemas=problemas,
        contagem_por_codigo=dict(contagem),
    )
