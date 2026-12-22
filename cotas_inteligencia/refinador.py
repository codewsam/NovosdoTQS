# -*- coding: utf-8 -*-
"""
Motor de Refinamento em Loop Fechado (Critique -> Repair -> Re-Critique).

Aplica correcoes deterministicas para eliminar colisoes de cotas apos a criacao,
com trava de seguranca 'Do No Harm': um reparo so e aceito se reduzir a
penalidade total da auditoria sem introduzir novos conflitos graves.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from .auditor import auditar_cena
from .modelos import CenaForma, CotaExistente, ProblemaCota, RelatorioAuditoria


@dataclass
class AcaoReparo:
    """Descricao executavel de um reparo deterministico em uma cota."""

    tipo: str  # "mover_cota_perpendicular", "centralizar_texto_estreito", "remover_redundante"
    cota_id: str
    dx: float = 0.0
    dy: float = 0.0
    motivo: str = ""
    cota_addr: Optional[int] = None


@dataclass
class ResultadoRefinamento:
    rodadas: int
    relatorio_inicial: RelatorioAuditoria
    relatorio_final: RelatorioAuditoria
    acoes_aplicadas: List[AcaoReparo] = field(default_factory=list)


def _aplicar_acao_em_memoria(cena: CenaForma, acao: AcaoReparo) -> bool:
    """Simula a aplicacao de uma AcaoReparo sobre a CenaForma em memoria."""
    if acao.tipo == "remover_redundante":
        antes = len(cena.cotas)
        cena.cotas = [c for c in cena.cotas if c.id != acao.cota_id]
        return len(cena.cotas) < antes

    for c in cena.cotas:
        if c.id != acao.cota_id:
            continue
        if acao.tipo == "mover_cota_perpendicular":
            c.x_texto += acao.dx
            c.y_texto += acao.dy
            c.bbox_texto = c.bbox_texto.transladada(acao.dx, acao.dy)
            if c.orient == "H":
                c.pos_linha += acao.dy
            elif c.orient == "V":
                c.pos_linha += acao.dx
            if c.linha_principal is not None:
                lx1, ly1, lx2, ly2 = c.linha_principal
                c.linha_principal = (lx1 + acao.dx, ly1 + acao.dy, lx2 + acao.dx, ly2 + acao.dy)
            return True
        if acao.tipo == "centralizar_texto_estreito":
            c.x_texto += acao.dx
            c.y_texto += acao.dy
            c.bbox_texto = c.bbox_texto.transladada(acao.dx, acao.dy)
            return True
    return False


def _propor_candidatos_para_problema(
    cena: CenaForma, prob: ProblemaCota
) -> List[AcaoReparo]:
    mapa = {c.id: c for c in cena.cotas}
    cfg = cena.config
    passo = max(12.0, cfg.altura_texto_cm * 1.4)

    if prob.codigo == "dim_redundant" and len(prob.cotas_ids) >= 2:
        alvo = mapa.get(prob.cotas_ids[-1])
        if alvo is not None:
            return [
                AcaoReparo(
                    tipo="remover_redundante",
                    cota_id=alvo.id,
                    cota_addr=alvo.addr,
                    motivo=prob.mensagem,
                )
            ]

    if prob.codigo == "dim_narrow_kicked" and prob.cotas_ids:
        alvo = mapa.get(prob.cotas_ids[0])
        if alvo is not None and alvo.p1 is not None and alvo.p2 is not None:
            meio = 0.5 * (alvo.p1 + alvo.p2)
            cx, cy = alvo.bbox_texto.centro
            if alvo.orient == "H":
                return [
                    AcaoReparo(
                        tipo="centralizar_texto_estreito",
                        cota_id=alvo.id,
                        dx=meio - cx,
                        dy=0.0,
                        cota_addr=alvo.addr,
                        motivo="Centraliza texto de cota estreita dentro do vao.",
                    ),
                    AcaoReparo(
                        tipo="centralizar_texto_estreito",
                        cota_id=alvo.id,
                        dx=meio - cx,
                        dy=passo * 0.85,
                        cota_addr=alvo.addr,
                        motivo="Centraliza e eleva texto de cota estreita acima da linha.",
                    ),
                ]
            if alvo.orient == "V":
                return [
                    AcaoReparo(
                        tipo="centralizar_texto_estreito",
                        cota_id=alvo.id,
                        dx=0.0,
                        dy=meio - cy,
                        cota_addr=alvo.addr,
                        motivo="Centraliza texto vertical de cota estreita dentro do vao.",
                    ),
                    AcaoReparo(
                        tipo="centralizar_texto_estreito",
                        cota_id=alvo.id,
                        dx=-passo * 0.85,
                        dy=meio - cy,
                        cota_addr=alvo.addr,
                        motivo="Centraliza e desloca texto vertical de cota estreita.",
                    ),
                ]

    if prob.codigo in ("dim_overlap", "dim_text_collision", "dim_concrete_collision", "dim_line_crossing"):
        alvo_id = prob.cotas_ids[-1] if prob.cotas_ids else None
        alvo = mapa.get(alvo_id) if alvo_id else None
        if alvo is None:
            return []
        candidatos: List[AcaoReparo] = []
        for mult in (1.0, -1.0, 2.0, -2.0):
            desloc = passo * mult
            if alvo.orient == "H":
                dx, dy = 0.0, desloc
            else:
                dx, dy = desloc, 0.0
            candidatos.append(
                AcaoReparo(
                    tipo="mover_cota_perpendicular",
                    cota_id=alvo.id,
                    dx=dx,
                    dy=dy,
                    cota_addr=alvo.addr,
                    motivo=f"Deslocamento anti-colisao ({prob.codigo}) de {desloc:+.1f} cm.",
                )
            )
        return candidatos

    return []


def refinar_cena(
    cena: CenaForma,
    max_rodadas: int = 3,
    executor_real: Optional[Callable[[AcaoReparo], bool]] = None,
) -> ResultadoRefinamento:
    """
    Executa loop fechado Critique -> Repair -> Re-Critique com trava 'Do No Harm'.

    - Se executor_real for None: opera em modo simulacao pura sobre a CenaForma.
    - Se executor_real for fornecido: so chama executor_real(acao) depois de confirmar
      em simulacao que a acao reduz a penalidade total da auditoria!
    """
    rel_inicial = auditar_cena(cena)
    rel_atual = rel_inicial
    acoes_aplicadas: List[AcaoReparo] = []
    rodadas_executadas = 0

    for rodada in range(1, max(1, max_rodadas) + 1):
        if not rel_atual.problemas:
            break
        rodadas_executadas = rodada
        houve_melhora = False

        # Ordena problemas por maior penalidade primeiro
        probs = sorted(rel_atual.problemas, key=lambda p: p.penalidade, reverse=True)
        cotas_ja_mexidas_na_rodada: set[str] = set()

        for prob in probs:
            candidatos = _propor_candidatos_para_problema(cena, prob)
            if not candidatos:
                continue
            alvo_id = candidatos[0].cota_id
            if alvo_id in cotas_ja_mexidas_na_rodada:
                continue

            melhor_acao: Optional[AcaoReparo] = None
            melhor_rel: Optional[RelatorioAuditoria] = None
            melhor_penalidade = rel_atual.penalidade_total

            for acao in candidatos:
                teste = copy.deepcopy(cena)
                if not _aplicar_acao_em_memoria(teste, acao):
                    continue
                rel_teste = auditar_cena(teste)
                if rel_teste.penalidade_total < melhor_penalidade - 1e-6:
                    melhor_penalidade = rel_teste.penalidade_total
                    melhor_acao = acao
                    melhor_rel = rel_teste

            if melhor_acao is not None and melhor_rel is not None:
                if executor_real is not None:
                    ok = executor_real(melhor_acao)
                    if not ok:
                        continue
                _aplicar_acao_em_memoria(cena, melhor_acao)
                rel_atual = melhor_rel
                acoes_aplicadas.append(melhor_acao)
                cotas_ja_mexidas_na_rodada.add(alvo_id)
                houve_melhora = True

        if not houve_melhora:
            break

    return ResultadoRefinamento(
        rodadas=rodadas_executadas,
        relatorio_inicial=rel_inicial,
        relatorio_final=rel_atual,
        acoes_aplicadas=acoes_aplicadas,
    )
