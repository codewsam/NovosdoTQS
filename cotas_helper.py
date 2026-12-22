# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - COTAS HELPER (FACHADA MODULAR PARA TQS EAG)
================================================================================
Fachada de compatibilidade que reexporta todos os modulos da pasta `cotas/`:
  - cotas.tqs_dim             : Estilo dwg.dim, leitura/criacao IPOCOT e cadeias
  - cotas.arredondar          : Regra G3 (.0/.5/+1.0) e arredondamento IPOCOT
  - cotas.geometria           : Extracao de geometria e corredores livres
  - cotas.textos_sobreposicao : Organizacao anti-sobreposicao de textos P/V/L
  - cotas.modo_externo        : 3 camadas externas, cotar_forma e pilares laterais
  - cotas.modo_capiteis       : Pilares em capiteis/quadrados amarelos (Nivel 207)
  - cotas.modo_interno        : Lajes nervuradas com cubetas (Nivel 208) e capiteis
  - cotas.modo_detalhes       : Ressaltos/degraus e detalhes geometricos
  - cotas.dialogo_ui          : Janela retangular G3 em processo pythonw isolado

Mantem 100% de compatibilidade com Formas.py, painel_lateral.py, acoes_corte.py,
detalhe_eixo_pilar.py, mudanca_secao_pilares.py, pilares_poligonais.py,
organizar.py, anti_sobreposicao.py e EAG.PYMEN.
================================================================================
"""

import os
import sys
import json

_DIR_ATUAL = os.path.dirname(os.path.abspath(__file__))
if _DIR_ATUAL not in sys.path:
    sys.path.insert(0, _DIR_ATUAL)

try:
    from TQS import TQSUtil, TQSDwg
    try:
        TQSUtil.LoadDll("IPOCOT.DLL")
    except Exception:
        pass
except Exception:
    TQSUtil = None
    TQSDwg = None

import cotas as _cotas_pkg

# Ao recarregar cotas_helper via importlib.reload no EAG, recarrega tambem os submodulos
if "_COTAS_HELPER_CARREGADO" in globals():
    try:
        _cotas_pkg.recarregar_submodulos()
    except Exception:
        pass
_COTAS_HELPER_CARREGADO = True

from cotas.arredondar import (
    arredondar_valor_cota,
    formatar_valor_cota,
    re_criar_cota_ipocot,
    aplicar_arredondamento_cotas,
)
from cotas.tqs_dim import (
    _garantir_ipocot_carregado,
    _normalizar_angulo,
    _bbox_texto,
    _boxes_colidem,
    configurar_estilo_cotas,
    filtrar_e_ordenar_pontos,
    coletar_cotas_existentes,
    _desativar_texto_manual_cota,
    criar_dim_horizontal,
    criar_dim_vertical,
    criar_dim_alinhada,
    _substituir_ipocot_por_primitivos,
    _organizar_cotas_apertadas,
    cota_ja_existe,
    _registrar_cota_em_memoria,
    cotar_cadeia_horizontal,
    cotar_cadeia_vertical,
)
from cotas.geometria import (
    extrair_geometria_forma,
    _escolher_x_livre_para_cota_vertical,
)
from cotas.textos_sobreposicao import (
    _desenhar_seta_chamada_pilar,
    organizar_textos_sem_sobreposicao,
)
from cotas.modo_externo import (
    cotar_lado_tres_camadas,
    cotar_forma as _cotar_forma_impl,
    cotar_pilares_laterais as _cotar_pilares_laterais_impl,
)
from cotas.modo_capiteis import (
    _faces_exatas_pilar as _faces_exatas_pilar_impl,
    cotar_pilares_quadrados as _cotar_pilares_quadrados_impl,
)
from cotas.modo_interno import (
    cotar_interno as _cotar_interno_impl,
)
from cotas.modo_detalhes import (
    cotar_detalhes as _cotar_detalhes_impl,
)
from cotas.modo_corte import (
    cotar_corte_vertical,
)
from cotas.visualizador.dialogo_ui import (
    _localizar_pythonw_cotas,
    _executar_dialogo_cotas_tk,
    pedir_modo_cotas,
)


class CotadorFormas(object):
    """
    Classe utilitaria orientada a objetos para gerenciamento completo
    de cotagem em plantas de formas no TQS EAG.
    """

    def __init__(self, dwg, carregar_existentes=True):
        self.dwg = dwg
        self.cotas_existentes = coletar_cotas_existentes(dwg) if carregar_existentes else []

    def configurar_estilo(self, **kwargs):
        """Aplica configuracoes visuais no dwg.dim."""
        configurar_estilo_cotas(self.dwg, **kwargs)

    def cotar_lado(
        self,
        lado,
        bbox_estrutura,
        pontos_parciais=None,
        pontos_eixos=None,
        incluir_total=True,
        offsets=(40.0, 64.0, 99.4),
        arredondar_valores=False,
    ):
        """Cota um lado completo da forma respeitando as 3 camadas."""
        return cotar_lado_tres_camadas(
            dwg=self.dwg,
            lado=lado,
            bbox_estrutura=bbox_estrutura,
            pontos_parciais=pontos_parciais,
            pontos_eixos=pontos_eixos,
            incluir_total=incluir_total,
            offsets=offsets,
            cotas_existentes=self.cotas_existentes,
            arredondar_valores=arredondar_valores,
        )

    def cotar_forma(self, organizar_textos=True, arredondar_valores=True, incluir_externas=True):
        return _cotar_forma_impl(
            self,
            organizar_textos=organizar_textos,
            arredondar_valores=arredondar_valores,
            incluir_externas=incluir_externas,
        )

    def cotar_interno(self, arredondar_valores=True):
        return _cotar_interno_impl(self, arredondar_valores=arredondar_valores)

    def cotar_forma_completa(self, organizar_textos=True, arredondar_valores=True):
        return self.cotar_forma(
            organizar_textos=organizar_textos,
            arredondar_valores=arredondar_valores,
            incluir_externas=True,
        )

    def cotar_pilares_quadrados(
        self,
        incluir_cadeia_horizontal=True,
        incluir_cotas_capitel=True,
        incluir_pilares_laterais=True,
        arredondar_valores=True,
    ):
        return _cotar_pilares_quadrados_impl(
            self,
            incluir_cadeia_horizontal=incluir_cadeia_horizontal,
            incluir_cotas_capitel=incluir_cotas_capitel,
            incluir_pilares_laterais=incluir_pilares_laterais,
            arredondar_valores=arredondar_valores,
        )

    def cotar_pilares_laterais(self, arredondar_valores=True):
        return _cotar_pilares_laterais_impl(self, arredondar_valores=arredondar_valores)

    @staticmethod
    def _faces_exatas_pilar(pts):
        return _faces_exatas_pilar_impl(pts)

    def cotar_detalhes(self, arredondar_valores=True):
        return _cotar_detalhes_impl(self, arredondar_valores=arredondar_valores)


def cmd_criar_cotas(eag, tqsjan):
    """
    Entry point do comando Criar Cotas para o EAG do TQS.
    Pergunta o modo de cotagem (Cotar Interno ou Cota de Pilar) e executa no DWG.
    """
    try:
        dwg = tqsjan.dwg
        preview_data = None
        try:
            from cotas.visualizador.preview_engine import gerar_dados_preview
            preview_data = gerar_dados_preview(dwg)
        except Exception:
            preview_data = None

        escolha = pedir_modo_cotas(preview_data=preview_data)
        if not escolha:
            return

        modo = escolha.get("modo", "geral")
        arredondar = bool(escolha.get("arredondar_valores", True))
        cotar_detalhe = bool(escolha.get("cotar_detalhe", False))
        cotador = CotadorFormas(dwg)

        if escolha.get("usar_preview") and isinstance(escolha.get("cotas_aprovadas"), list):
            from cotas.tqs_dim import criar_dim_alinhada, posicionar_texto_ultima_cota
            cotas_aprov = escolha.get("cotas_aprovadas") or []
            aplicou_org = False
            n_mv = n_cr = n_st = 0
            if escolha.get("aplicar_org_v2") and isinstance(escolha.get("org_v2_plano"), dict):
                from cotas.visualizador.organizar_v2 import aplicar_organizacao_v2
                n_mv, n_cr, n_st = aplicar_organizacao_v2(dwg, escolha["org_v2_plano"])
                aplicou_org = True
            if cotas_aprov:
                configurar_estilo_cotas(dwg, nivel=216)
                for c in cotas_aprov:
                    ori = c.get("orient", "H")
                    x1, y1 = float(c["x1"]), float(c["y1"])
                    x2, y2 = float(c["x2"]), float(c["y2"])
                    x3, y3 = float(c["x3"]), float(c["y3"])
                    if ori == "H":
                        criar_dim_horizontal(dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar)
                    elif ori == "V":
                        criar_dim_vertical(dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar)
                    else:
                        criar_dim_alinhada(dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar)
                    if "tx" in c and "ty" in c:
                        seta_alvo = None
                        if c.get("criar_seta") and "seta_px" in c and "seta_py" in c:
                            seta_alvo = (float(c["seta_px"]), float(c["seta_py"]))
                        posicionar_texto_ultima_cota(
                            dwg,
                            float(c["tx"]),
                            float(c["ty"]),
                            ang_alvo=c.get("ang_txt"),
                            forcar=bool(c.get("txt_movido", False)),
                            seta_alvo=seta_alvo,
                        )
            if cotas_aprov or aplicou_org:
                tqsjan.Regen()
                if cotas_aprov and aplicou_org:
                    eag.msg.Print(
                        "G3 Plugins: %d cota(s) + %d texto(s) ajustado(s) (%d criado(s), %d seta(s))!"
                        % (len(cotas_aprov), n_mv, n_cr, n_st)
                    )
                    eag.msg.PrintStatus("%d cota(s) + %d texto(s)!" % (len(cotas_aprov), n_mv + n_cr))
                elif aplicou_org:
                    eag.msg.Print(
                        "G3 Plugins: %d texto(s) movido(s), %d criado(s), %d seta(s) aplicada(s)!"
                        % (n_mv, n_cr, n_st)
                    )
                    eag.msg.PrintStatus("%d texto(s) ajustado(s)!" % (n_mv + n_cr))
                else:
                    eag.msg.Print("G3 Plugins: %d cota(s) aplicada(s) a partir da pre-visualizacao!" % len(cotas_aprov))
                    eag.msg.PrintStatus("%d cota(s) aplicada(s)!" % len(cotas_aprov))
            else:
                eag.msg.Print("G3 Plugins: Nenhuma acao ativa selecionada na pre-visualizacao.")
                eag.msg.PrintStatus("Nenhuma acao selecionada.")
        elif modo == "inverter_organizar":
            if escolha.get("usar_org_v2") and isinstance(escolha.get("org_v2_plano"), dict):
                from cotas.visualizador.organizar_v2 import aplicar_organizacao_v2
                n_mv, n_cr, n_st = aplicar_organizacao_v2(dwg, escolha["org_v2_plano"])
                tqsjan.Regen()
                eag.msg.Print(
                    "G3 Plugins (Organizar V2): %d movido(s), %d criado(s), %d seta(s) aplicada(s)!"
                    % (n_mv, n_cr, n_st)
                )
                eag.msg.PrintStatus("Organizar V2: %d ajuste(s)!" % (n_mv + n_cr))
            else:
                import Formas
                Formas.cmd_inverter_e_organizar(eag, tqsjan)
        elif modo == "completo":
            criadas = 0
            if escolha.get("comp_inverter", True):
                from cotas.visualizador.organizar_v2 import calcular_organizacao_v2, aplicar_organizacao_v2
                plano_v2 = calcular_organizacao_v2(dwg)
                if isinstance(plano_v2, dict) and plano_v2.get("ok"):
                    aplicar_organizacao_v2(dwg, plano_v2)
            if escolha.get("comp_exterior", True):
                from cotas.modo_perimetro import cotar_perimetro_automatico
                inc_g = bool(escolha.get("incluir_geral_perimetro", True))
                criadas += cotar_perimetro_automatico(dwg, arredondar_valores=arredondar, incluir_geral=inc_g)
            if escolha.get("comp_interior", True):
                criadas += cotador.cotar_interno(arredondar_valores=arredondar)
            if cotar_detalhe:
                criadas += cotador.cotar_detalhes(arredondar_valores=arredondar)
            if criadas > 0 or escolha.get("comp_inverter", True):
                tqsjan.Regen()
                eag.msg.Print("G3 Plugins (Tudo junto): %d cota(s) gerada(s)!" % criadas)
                eag.msg.PrintStatus("%d cota(s) criada(s)!" % criadas)
            else:
                eag.msg.Print("G3 Plugins: Nenhuma acao selecionada.")
                eag.msg.PrintStatus("Nenhuma acao selecionada.")
        elif modo == "perimetro_auto":
            from cotas.modo_perimetro import cotar_perimetro_automatico
            inc_g = bool(escolha.get("incluir_geral_perimetro", True))
            criadas = cotar_perimetro_automatico(dwg, arredondar_valores=arredondar, incluir_geral=inc_g)
            if cotar_detalhe:
                criadas += cotador.cotar_detalhes(arredondar_valores=arredondar)
            if criadas > 0:
                tqsjan.Regen()
                eag.msg.Print("G3 Plugins: %d cota(s) de perimetro gerada(s) automaticamente!" % criadas)
                eag.msg.PrintStatus("%d cota(s) de perimetro criada(s)!" % criadas)
            else:
                eag.msg.Print("G3 Plugins: Nenhuma cota de perimetro encontrada.")
                eag.msg.PrintStatus("Nenhuma cota de perimetro criada.")
        elif modo == "perimetro":
            from cotas.modo_perimetro import executar_cotagem_perimetro_interativa
            inc_g = bool(escolha.get("incluir_geral_perimetro", True))
            criadas, trechos = executar_cotagem_perimetro_interativa(
                eag,
                tqsjan,
                arredondar_valores=arredondar,
                incluir_geral=inc_g,
            )
            if cotar_detalhe:
                criadas += cotador.cotar_detalhes(arredondar_valores=arredondar)
            if criadas > 0:
                tqsjan.Regen()
                eag.msg.Print(
                    "G3 Plugins: %d cota(s) de perimetro gerada(s) em %d trecho(s)!"
                    % (criadas, trechos)
                )
                eag.msg.PrintStatus("%d cota(s) de perimetro criada(s)!" % criadas)
            else:
                eag.msg.Print("G3 Plugins: Cotagem de perimetro finalizada sem novas cotas.")
                eag.msg.PrintStatus("Nenhuma cota de perimetro criada.")
        elif modo == "pilar":
            inc_h = bool(escolha.get("cadeia_horizontal", True))
            inc_c = bool(escolha.get("cotas_capitel", True))
            inc_l = bool(escolha.get("pilares_laterais", True))
            criadas = cotador.cotar_pilares_quadrados(
                incluir_cadeia_horizontal=inc_h,
                incluir_cotas_capitel=inc_c,
                incluir_pilares_laterais=inc_l,
                arredondar_valores=arredondar,
            )
            detalhes_criadas = cotador.cotar_detalhes(arredondar_valores=arredondar) if cotar_detalhe else 0
            total_pilar = criadas + detalhes_criadas
            if total_pilar > 0:
                tqsjan.Regen()
                if criadas > 0:
                    eag.msg.Print("G3 Plugins: %d cota(s) de pilar e %d cota(s) de detalhe gerada(s)!" % (criadas, detalhes_criadas))
                    eag.msg.PrintStatus("%d cota(s) criada(s)!" % total_pilar)
                else:
                    eag.msg.Print("G3 Plugins: %d cota(s) de detalhe gerada(s) com sucesso!" % detalhes_criadas)
                    eag.msg.PrintStatus("%d cota(s) de detalhe criada(s)!" % detalhes_criadas)
            else:
                eag.msg.Print("G3 Plugins: Nenhuma cota nova de pilar, contorno lateral ou detalhe necessaria.")
                eag.msg.PrintStatus("Nenhuma cota nova necessaria.")
        else:
            criadas = cotador.cotar_interno(arredondar_valores=arredondar)
            if cotar_detalhe:
                criadas += cotador.cotar_detalhes(arredondar_valores=arredondar)
            if criadas > 0:
                tqsjan.Regen()
                eag.msg.Print("G3 Plugins: %d cota(s) interna(s) gerada(s) automaticamente na planta de formas!" % criadas)
                eag.msg.PrintStatus("%d cota(s) criada(s) com sucesso!" % criadas)
            else:
                eag.msg.Print("G3 Plugins: Todas as cotas internas da planta de formas ja existem (nenhuma cota duplicada).")
                eag.msg.PrintStatus("Nenhuma cota nova necessaria.")

    except Exception as e:
        try:
            TQSUtil.ShowException(e)
        except Exception:
            pass


def cmd_arredondar_cotas(eag, tqsjan):
    """Arredonda apenas cotas reais (IPOCOT) existentes no desenho (0..2->.0, 3..7->.5, 8..9->1.0)."""
    try:
        dwg = tqsjan.dwg
        cotas_ipocot = [
            c for c in coletar_cotas_existentes(dwg, nivel_cota=None)
            if c.get("tipo") == "IPOCOT"
        ]
        total = aplicar_arredondamento_cotas(dwg, cotas_alvo=cotas_ipocot)
        if total > 0:
            tqsjan.Regen()
            eag.msg.Print("G3 Plugins: Cotas arredondadas! (%d cota(s))" % total)
            eag.msg.PrintStatus("Cotas arredondadas! (%d)" % total)
            msg_popup = "Cotas arredondadas!\n\n%d cota(s) atualizada(s)." % total
        else:
            eag.msg.Print("G3 Plugins: Cotas arredondadas! (todas ja estavam no padrao)")
            eag.msg.PrintStatus("Cotas arredondadas!")
            msg_popup = "Cotas arredondadas!\n\nTodas as cotas já estavam no padrão."
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg_popup, "G3 Plugins - Cotas", 0x40040)
        except Exception:
            pass
    except Exception as e:
        try:
            TQSUtil.ShowException(e)
        except Exception:
            pass


def meucmd(eag, tqsjan):
    """Entry point padrao quando chamado diretamente."""
    cmd_criar_cotas(eag, tqsjan)


try:
    import g3_undo as _g3_undo
    cmd_arredondar_cotas = _g3_undo.wrap_comando("Arredondar Valor Cota", cmd_arredondar_cotas)
except Exception:
    pass


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--dialog-cotas":
        out_path = sys.argv[2]
        res = _executar_dialogo_cotas_tk()
        if res is not None:
            with open(out_path, "w", encoding="utf-8") as _f:
                json.dump(res, _f)
