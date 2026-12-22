# -*- coding: utf-8 -*-
"""
Subpacote dedicado ao Visualizador Interativo de Cotas do TQS EAG (G3 Plugins):
  - dialogo_ui     : Janela Tkinter 1:1 com ferramentas manuais, sobreposicoes e Resolver
  - preview_engine : Extracao da planta (pilares, vigas, cubetas N208) e dry-run das cotas
  - fonte_tqs      : Leitura e renderizacao vetorial exata da FONTEIN.DAT do TQS
  - organizar_v2   : Motor Inverter e Organizar V2 integrado ao visualizador
  - ajuda_cotas    : Guia visual interativo com imagens clicaveis (ajuda_imgs/)
"""
import importlib

from . import (
    fonte_tqs,
    organizar_v2,
    preview_engine,
    ajuda_cotas,
    dialogo_ui,
)


def recarregar_submodulos():
    """Recarrega os submodulos do visualizador na ordem de dependencia."""
    for mod in (
        fonte_tqs,
        organizar_v2,
        preview_engine,
        ajuda_cotas,
        dialogo_ui,
    ):
        importlib.reload(mod)
