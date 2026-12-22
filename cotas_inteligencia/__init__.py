# -*- coding: utf-8 -*-
"""
Pacote G3 - Inteligencia de Cotas para TQS EAG.

Arquitetura em camadas puras + adaptador TQS:
  - modelos.py:         estruturas de dados 2D e regras de escala/arredondamento G3
  - auditor.py:         auditoria espacial (dim_overlap, colisoes, redundancias, dim_truth)
  - layout.py:          alocacao anti-colisao por niveis, cadeias externas e corredores internos
  - refinador.py:       loop Critique -> Repair -> Re-Critique com trava 'Do No Harm'
  - diagnostico_svg.py: mapa visual SVG para inspecao rapida de colisoes
  - tqs_adapter.py:     ponte somente-leitura e execucao segura sobre TQSDwg / IPOCOT
"""

from .auditor import auditar_cena
from .diagnostico_svg import exportar_diagnostico_svg
from .layout import (
    alocar_cadeias_externas,
    alocar_cotas_por_niveis,
    escolher_melhor_corredor,
    filtrar_redundancias,
)
from .modelos import (
    BBox,
    CenaForma,
    ConfigEscala,
    CotaExistente,
    CotaIntent,
    Obstaculo,
    ProblemaCota,
    RelatorioAuditoria,
    arredondar_valor_g3,
    estimar_bbox_texto_tqs,
)
from .refinador import AcaoReparo, ResultadoRefinamento, refinar_cena

__all__ = [
    "AcaoReparo",
    "BBox",
    "CenaForma",
    "ConfigEscala",
    "CotaExistente",
    "CotaIntent",
    "Obstaculo",
    "ProblemaCota",
    "RelatorioAuditoria",
    "ResultadoRefinamento",
    "alocar_cadeias_externas",
    "alocar_cotas_por_niveis",
    "arredondar_valor_g3",
    "auditar_cena",
    "escolher_melhor_corredor",
    "estimar_bbox_texto_tqs",
    "exportar_diagnostico_svg",
    "filtrar_redundancias",
    "refinar_cena",
]
