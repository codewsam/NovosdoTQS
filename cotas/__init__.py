# -*- coding: utf-8 -*-
"""
Pacote modular de cotagem automatica para plantas de formas no TQS EAG (G3 Plugins).
"""
import importlib

from . import (
    arredondar,
    tqs_dim,
    geometria,
    textos_sobreposicao,
    modo_externo,
    modo_capiteis,
    modo_interno,
    modo_detalhes,
    modo_corte,
    modo_perimetro,
    visualizador,
)
from .visualizador import (
    fonte_tqs,
    organizar_v2,
    preview_engine,
    ajuda_cotas,
    dialogo_ui,
)


def recarregar_submodulos():
    """Recarrega todos os submodulos na ordem de dependencia (usado por importlib.reload)."""
    for mod in (
        arredondar,
        tqs_dim,
        geometria,
        textos_sobreposicao,
        modo_externo,
        modo_capiteis,
        modo_interno,
        modo_detalhes,
        modo_corte,
        modo_perimetro,
    ):
        importlib.reload(mod)
    visualizador.recarregar_submodulos()
    importlib.reload(visualizador)
