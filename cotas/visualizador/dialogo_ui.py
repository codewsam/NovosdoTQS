# -*- coding: utf-8 -*-
"""
Interface minimalista (padrao visual G3) do comando Criar Cotas com
Pre-visualizacao 2D interativa ao lado direito:
  - Modos: Perimetro (Automatico), Perimetro (Por Area), Cotar Interno e Cota de Pilar
  - No modo Perimetro (Por Area), permite desenhar retangulos direto no visualizador
    OU selecionar manualmente no TQS.
  - Clique na cota: ocultar/reativar | Arraste: mover cadeia inteira da linha de cota
  - Scroll: zoom no cursor | Botao direito/meio: mover planta
Executada em processo pythonw.exe isolado (--dialog-cotas).
"""
import os
import sys
import json
import math
import shutil
import subprocess

_DIR_VIS = os.path.dirname(os.path.abspath(__file__))
_DIR_COTAS = os.path.dirname(_DIR_VIS)
_DIR_RAIZ = os.path.dirname(_DIR_COTAS)
if _DIR_RAIZ not in sys.path:
    sys.path.insert(0, _DIR_RAIZ)

from cotas.visualizador.fonte_tqs import medir_texto_tqs, desenhar_texto_tqs
from cotas.arredondar import arredondar_valor_cota, formatar_valor_cota


def _localizar_pythonw_cotas():
    """Localiza pythonw.exe para abrir o dialogo em processo isolado sem conflito Tcl/Tk."""
    candidatos = []
    for base in (getattr(sys, "base_prefix", ""), getattr(sys, "exec_prefix", ""), sys.prefix):
        if base:
            candidatos.append(os.path.join(base, "pythonw.exe"))
            candidatos.append(os.path.join(base, "python.exe"))
    if sys.executable and "python" in os.path.basename(sys.executable).lower():
        dir_exe = os.path.dirname(sys.executable)
        candidatos.append(os.path.join(dir_exe, "pythonw.exe"))
        candidatos.append(sys.executable)
    for nome in ("pythonw", "python"):
        w = shutil.which(nome)
        if w and "WindowsApps" not in w:
            candidatos.append(w)
    for c in candidatos:
        if c and os.path.exists(c):
            return c
    return None


def _executar_dialogo_cotas_tk(preview_data=None):
    """
    Janela minimalista com controles compactos a esquerda e pre-visualizacao 2D
    interativa a direita. Retorna dict com a escolha (+ cotas_aprovadas) ou None.
    """
    import tkinter as tk

    resultado = {"dados": None}
    tem_preview = isinstance(preview_data, dict) and bool(preview_data.get("fundo"))

    C_BG_TOP = "#e6f2ff"
    C_WHITE = "#ffffff"
    C_CARD = "#f8fbff"
    C_CARD_HOVER = "#eef6ff"
    C_CARD_SEL = "#eff6ff"
    C_BORDER = "#cfe4fc"
    C_BORDER_SEL = "#2563eb"
    C_ACCENT = "#2563eb"
    C_ACCENT_DARK = "#1d4ed8"
    C_TEXT = "#0f172a"
    C_MUTED = "#475569"
    C_SUBTLE = "#64748b"
    C_CANVAS_BG = "#080c14"

    root = tk.Tk()
    root.title("G3 Plugins - Criar Cotas")
    root.configure(bg=C_WHITE)
    root.resizable(True, True)
    root.attributes("-topmost", True)

    # Sistema leve de tooltip com atraso (~480 ms) ao pausar o mouse sobre botoes/modos
    _tt_state = {"after_id": None, "win": None}

    def _tt_hide(_ev=None):
        if _tt_state["after_id"] is not None:
            try:
                root.after_cancel(_tt_state["after_id"])
            except Exception:
                pass
            _tt_state["after_id"] = None
        if _tt_state["win"] is not None:
            try:
                _tt_state["win"].destroy()
            except Exception:
                pass
            _tt_state["win"] = None

    def _tt_show(widget, titulo, texto):
        _tt_hide()
        try:
            if not widget.winfo_exists() or not widget.winfo_ismapped():
                return
            wx = widget.winfo_rootx()
            wy = widget.winfo_rooty()
            ww = widget.winfo_width()
            wh = widget.winfo_height()
        except Exception:
            return

        tw = tk.Toplevel(root)
        tw.wm_overrideredirect(True)
        tw.attributes("-topmost", True)
        tw.configure(bg="#0f172a")
        _tt_state["win"] = tw

        box = tk.Frame(
            tw, bg="#0f172a", padx=10, pady=7,
            highlightthickness=1, highlightbackground="#334155"
        )
        box.pack()
        if titulo:
            tk.Label(
                box, text=titulo, bg="#0f172a", fg="#f8fafc",
                font=("Segoe UI", 8, "bold"), anchor="w", justify="left", wraplength=260
            ).pack(fill="x")
        tk.Label(
            box, text=texto, bg="#0f172a", fg="#cbd5e1",
            font=("Segoe UI", 8), anchor="w", justify="left", wraplength=260
        ).pack(fill="x", pady=(2 if titulo else 0, 0))

        tw.update_idletasks()
        pw = tw.winfo_reqwidth()
        ph = tw.winfo_reqheight()
        sw_t = root.winfo_screenwidth()
        sh_t = root.winfo_screenheight()

        # Posiciona abaixo do botao (ou acima se estiver perto da base da tela)
        px = wx + (ww - pw) // 2
        px = max(8, min(sw_t - pw - 8, px))
        if wy + wh + 8 + ph <= sh_t - 12:
            py = wy + wh + 6
        else:
            py = max(8, wy - ph - 6)
        tw.wm_geometry("+%d+%d" % (px, py))

    def _add_tooltip(widgets, titulo, texto, delay_ms=370):
        w_list = widgets if isinstance(widgets, (list, tuple)) else (widgets,)

        def _on_enter(_ev=None, ref_w=w_list[0]):
            _tt_hide()
            try:
                _tt_state["after_id"] = root.after(delay_ms, lambda: _tt_show(ref_w, titulo, texto))
            except Exception:
                pass

        for w_i in w_list:
            w_i.bind("<Enter>", _on_enter, add="+")
            w_i.bind("<Leave>", _tt_hide, add="+")
            w_i.bind("<ButtonPress>", _tt_hide, add="+")

    logo_img = None
    logo_path = os.path.join(_DIR_RAIZ, "logo_g3.png")
    if not os.path.exists(logo_path):
        logo_path = os.path.join(_DIR_COTAS, "logo_g3.png")
    if os.path.exists(logo_path):
        try:
            from PIL import Image, ImageTk
            im = Image.open(logo_path).convert("RGBA")
            im.thumbnail((26, 26), Image.LANCZOS)
            logo_img = ImageTk.PhotoImage(im, master=root)
        except Exception:
            logo_img = None

    # --- CABECALHO MINIMALISTA ---
    hdr = tk.Frame(root, bg=C_BG_TOP, padx=16, pady=9)
    hdr.pack(fill="x")

    if logo_img is not None:
        lbox = tk.Frame(hdr, bg=C_WHITE, padx=2, pady=2, highlightthickness=1, highlightbackground=C_BORDER)
        lbox.pack(side="left", padx=(0, 10))
        lbl_l = tk.Label(lbox, image=logo_img, bg=C_WHITE)
        lbl_l.image = logo_img
        lbl_l.pack()
    else:
        tk.Label(
            hdr, text="G3", bg=C_ACCENT, fg=C_WHITE,
            font=("Segoe UI", 9, "bold"), width=3, pady=3
        ).pack(side="left", padx=(0, 10))

    tbox = tk.Frame(hdr, bg=C_BG_TOP)
    tbox.pack(side="left", fill="x", expand=True)
    tk.Label(
        tbox, text="Criar Cotas", bg=C_BG_TOP, fg=C_TEXT,
        font=("Segoe UI", 11, "bold"), anchor="w"
    ).pack(fill="x")
    tk.Label(
        tbox,
        text="Pré-visualize e ajuste antes de aplicar" if tem_preview else "Escolha o modo de cotagem",
        bg=C_BG_TOP, fg=C_MUTED, font=("Segoe UI", 8), anchor="w"
    ).pack(fill="x")

    tk.Frame(root, bg=C_BORDER, height=1).pack(fill="x")

    # --- RODAPE FIXO NA BASE ---
    foot = tk.Frame(root, bg=C_BG_TOP, padx=16, pady=9)
    foot.pack(fill="x", side="bottom")
    tk.Frame(root, bg=C_BORDER, height=1).pack(fill="x", side="bottom")

    # --- CORPO PRINCIPAL ---
    body = tk.Frame(root, bg=C_WHITE, padx=14, pady=12)
    body.pack(fill="both", expand=True)

    # COLUNA ESQUERDA MINIMALISTA (268 px)
    col_ctrl = tk.Frame(body, bg=C_WHITE, width=268)
    col_ctrl.pack(side="left", fill="y", padx=(0, 14 if tem_preview else 0))
    if tem_preview:
        col_ctrl.pack_propagate(False)

    estado = {
        "modo": "perimetro_auto",
        "ferramenta_area": "caneta",
        "ferramenta_int": "linha_livre",
        "ferramenta_extra": None,
        "modo_ocultar": False,
        "modo_mover_texto": False,
        "ferramenta_texto_cota": None,   # None | "mover" | "mover_um" | "empilhar"
        "achar_sobrep": False,
        "seq_area": 0,
        "seq_int": 0,
    }
    var_horiz = tk.BooleanVar(master=root, value=True)
    var_capitel = tk.BooleanVar(master=root, value=True)
    var_lateral = tk.BooleanVar(master=root, value=False)
    var_perim_geral = tk.BooleanVar(master=root, value=True)
    var_detalhe = tk.BooleanVar(master=root, value=False)
    var_arredondar = tk.BooleanVar(master=root, value=True)
    # Filtros individuais de camadas no visualizador
    var_flt_pilares = tk.BooleanVar(master=root, value=True)
    var_flt_vigas = tk.BooleanVar(master=root, value=True)
    var_flt_lajes = tk.BooleanVar(master=root, value=True)
    var_flt_cortes = tk.BooleanVar(master=root, value=True)
    var_flt_exist = tk.BooleanVar(master=root, value=True)
    var_flt_chamada = tk.BooleanVar(master=root, value=True)
    # Tipos de sobreposicao a circular no botao "Achar sobreposicao" (Cotas)
    var_sob_cota = tk.BooleanVar(master=root, value=True)
    var_sob_texto = tk.BooleanVar(master=root, value=True)
    var_sob_pilar = tk.BooleanVar(master=root, value=True)
    var_sob_viga = tk.BooleanVar(master=root, value=True)
    var_sob_ln_pilar = tk.BooleanVar(master=root, value=True)
    # Tipos de sobreposicao especificos do modo "Inverter e Organizar"
    var_org_sob_txt = tk.BooleanVar(master=root, value=True)
    var_org_sob_pilar = tk.BooleanVar(master=root, value=True)
    var_org_sob_vl_viga = tk.BooleanVar(master=root, value=True)
    var_org_sob_p_viga = tk.BooleanVar(master=root, value=True)
    var_org_sob_corte = tk.BooleanVar(master=root, value=True)
    var_org_sob_cota = tk.BooleanVar(master=root, value=True)
    # Permite que "Resolver" mova blocos de pilares (> 2 cm, com seta TQS se longe) quando marcado
    var_sob_mover_pilar = tk.BooleanVar(master=root, value=False)
    # Opcoes do menu suspenso de "Linha livre"
    var_livre_esp = tk.BooleanVar(master=root, value=True)
    var_livre_grudar = tk.BooleanVar(master=root, value=True)
    var_livre_dir = tk.StringVar(master=root, value="livre")  # 'livre' | 'orto' | 'angulo2p'
    # Opcoes individuais do modo "Tudo junto" (Completo)
    var_comp_ext = tk.BooleanVar(master=root, value=True)
    var_comp_int = tk.BooleanVar(master=root, value=True)
    var_comp_inv = tk.BooleanVar(master=root, value=True)

    MODOS_GRUPOS = [
        ("EXTERIOR", [
            ("perimetro_auto", "Perímetro (Automático)"),
            ("perimetro", "Perímetro (Por Área)"),
        ]),
        ("INTERIOR", [
            ("interno", "Interno (Automático)"),
            ("interno_manual", "Interno (Manual)"),
            ("pilar", "Cota de Pilar"),
        ]),
        ("COMPLETO", [
            ("completo", "Tudo junto"),
        ]),
        ("INVERTER E ORGANIZAR", [
            ("inverter_organizar", "Inverter e Organizar"),
        ]),
    ]

    cards_modo = {}
    sub_pilar_frame = None
    chks_pilar = []
    sub_comp_frame = None
    chks_comp = []

    for idx_g, (grp_tit, grp_itens) in enumerate(MODOS_GRUPOS):
        tk.Label(
            col_ctrl, text=grp_tit, bg=C_WHITE, fg=C_SUBTLE,
            font=("Segoe UI", 8, "bold"), anchor="w"
        ).pack(fill="x", pady=(0 if idx_g == 0 else 6, 4))

        for m_key, m_tit in grp_itens:
            card = tk.Frame(
                col_ctrl, bg=C_CARD, padx=10, pady=6, cursor="hand2",
                highlightthickness=1, highlightbackground=C_BORDER
            )
            card.pack(fill="x", pady=(0, 5))

            row = tk.Frame(card, bg=C_CARD, cursor="hand2")
            row.pack(fill="x")
            dot = tk.Label(row, text="○", bg=C_CARD, fg=C_SUBTLE, font=("Segoe UI", 9, "bold"), cursor="hand2")
            dot.pack(side="left", padx=(0, 7))
            tit = tk.Label(row, text=m_tit, bg=C_CARD, fg=C_TEXT, font=("Segoe UI", 9, "bold"), anchor="w", cursor="hand2")
            tit.pack(side="left", fill="x", expand=True)

            extras = []
            if m_key == "pilar":
                sub_pilar_frame = tk.Frame(card, bg=C_CARD)
                tk.Frame(sub_pilar_frame, bg=C_BORDER, height=1).pack(fill="x", pady=(6, 4))
                for vc, tc in (
                    (var_horiz, "Horizontal contínua"),
                    (var_capitel, "Capitel / quadrado"),
                ):
                    cb = tk.Checkbutton(
                        sub_pilar_frame, text=tc, variable=vc,
                        bg=C_CARD, fg=C_MUTED, activebackground=C_CARD, activeforeground=C_ACCENT_DARK,
                        selectcolor=C_WHITE, font=("Segoe UI", 8), anchor="w", cursor="hand2",
                        bd=0, highlightthickness=0
                    )
                    cb.pack(fill="x", pady=1)
                    chks_pilar.append(cb)
                    extras.append(cb)
            elif m_key == "completo":
                sub_comp_frame = tk.Frame(card, bg=C_CARD)
                tk.Frame(sub_comp_frame, bg=C_BORDER, height=1).pack(fill="x", pady=(6, 4))
                for vc, tc, tt_d in (
                    (var_comp_ext, "Exterior", "Inclui ou oculta as cotas de perímetro externo."),
                    (var_comp_int, "Interior", "Inclui ou oculta as cotas internas de lajes e vigas."),
                    (var_comp_inv, "Inverter e Organizar", "Aplica a organização V2 de textos e inversões (pilares ≤ 2 cm)."),
                ):
                    cb = tk.Checkbutton(
                        sub_comp_frame, text=tc, variable=vc,
                        bg=C_CARD, fg=C_MUTED, activebackground=C_CARD, activeforeground=C_ACCENT_DARK,
                        selectcolor=C_WHITE, font=("Segoe UI", 8), anchor="w", cursor="hand2",
                        bd=0, highlightthickness=0
                    )
                    cb.pack(fill="x", pady=1)
                    _add_tooltip(cb, tc, tt_d)
                    chks_comp.append(cb)
                    extras.append(cb)

            cards_modo[m_key] = {"card": card, "row": row, "dot": dot, "tit": tit, "extras": extras}

    # --- OPCOES MINIMALISTAS ---
    tk.Label(
        col_ctrl, text="OPÇÕES", bg=C_WHITE, fg=C_SUBTLE,
        font=("Segoe UI", 8, "bold"), anchor="w"
    ).pack(fill="x", pady=(8, 5))

    opts_box = tk.Frame(
        col_ctrl, bg=C_CARD, padx=10, pady=8,
        highlightthickness=1, highlightbackground=C_BORDER
    )
    opts_box.pack(fill="x")

    cb_geral_p = tk.Checkbutton(
        opts_box, text="Cota geral (perímetro)", variable=var_perim_geral,
        bg=C_CARD, fg=C_TEXT, activebackground=C_CARD, activeforeground=C_ACCENT_DARK,
        selectcolor=C_WHITE, font=("Segoe UI", 8, "bold"), anchor="w", cursor="hand2",
        bd=0, highlightthickness=0
    )
    cb_geral_p.pack(fill="x", pady=1)

    cb_det = tk.Checkbutton(
        opts_box, text="Cotar detalhe", variable=var_detalhe,
        bg=C_CARD, fg=C_TEXT, activebackground=C_CARD, activeforeground=C_ACCENT_DARK,
        selectcolor=C_WHITE, font=("Segoe UI", 8, "bold"), anchor="w", cursor="hand2",
        bd=0, highlightthickness=0
    )
    cb_det.pack(fill="x", pady=2)

    cb_arr = tk.Checkbutton(
        opts_box, text="Arredondar valores", variable=var_arredondar,
        bg=C_CARD, fg=C_TEXT, activebackground=C_CARD, activeforeground=C_ACCENT_DARK,
        selectcolor=C_WHITE, font=("Segoe UI", 8, "bold"), anchor="w", cursor="hand2",
        bd=0, highlightthickness=0
    )
    cb_arr.pack(fill="x", pady=1)

    # Atalho para selecionar area manualmente direto no EAG (modo Perimetro Por Area)
    btn_manual_tqs = tk.Button(
        col_ctrl, text="Selecionar áreas no TQS (manual) ›",
        bg=C_WHITE, fg=C_ACCENT, activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
        relief="flat", bd=0, padx=8, pady=6, font=("Segoe UI", 8, "bold"), cursor="hand2",
        highlightthickness=1, highlightbackground="#93c5fd"
    )

    # ==========================================================================
    # COLUNA DIREITA: PRE-VISUALIZACAO 2D INTERATIVA
    # ==========================================================================
    def _init_cota_meta(cc):
        cc["x1_orig"] = cc["x1"]
        cc["y1_orig"] = cc["y1"]
        cc["x2_orig"] = cc["x2"]
        cc["y2_orig"] = cc["y2"]
        cc["x3_orig"] = cc["x3"]
        cc["y3_orig"] = cc["y3"]
        cc["txt_exato_orig"] = cc.get("txt_exato", "")
        cc["txt_arred_orig"] = cc.get("txt_arred", "")
        cc["tx_off_x"] = 0.0
        cc["tx_off_y"] = 0.0
        cc["txt_movido"] = False
        return cc

    cotas_todas = []
    next_id_ref = [0]
    if tem_preview:
        for c in (preview_data.get("cotas") or []):
            cc = dict(c)
            cc["id"] = next_id_ref[0]
            next_id_ref[0] += 1
            cc["ativo"] = True
            _init_cota_meta(cc)
            cotas_todas.append(cc)

    preview_api = {
        "redesenhar": lambda: None,
        "cotas_visiveis": lambda: [],
        "atualizar_toolbar": lambda: None,
        "garantir_inv_org": lambda: None,
        "org_v2_plano": lambda: None,
        "textos_movidos_plano": lambda: None,
        "iniciar_ang2p": lambda: None,
        "cancelar_ang2p": lambda: None,
        "get_ang_ref": lambda: None,
        "tratar_esc": lambda: False,
    }

    if tem_preview:
        col_prev = tk.Frame(body, bg=C_WHITE)
        col_prev.pack(side="left", fill="both", expand=True)

        prev_hdr = tk.Frame(col_prev, bg=C_WHITE)
        prev_hdr.pack(fill="x", pady=(0, 6))

        tk.Label(
            prev_hdr, text="PRÉ-VISUALIZAÇÃO", bg=C_WHITE, fg=C_SUBTLE,
            font=("Segoe UI", 8, "bold")
        ).pack(side="left")

        lbl_prev_info = tk.Label(
            prev_hdr, text="0 cotas", bg=C_BG_TOP, fg=C_ACCENT,
            font=("Segoe UI", 8, "bold"), padx=7, pady=1
        )
        lbl_prev_info.pack(side="left", padx=(8, 0))

        btn_zoom_reset = tk.Button(
            prev_hdr, text="Enquadrar", bg=C_WHITE, fg=C_MUTED,
            activebackground=C_CARD_HOVER, activeforeground=C_ACCENT,
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )
        btn_zoom_reset.pack(side="right")

        btn_undo_prev = tk.Button(
            prev_hdr, text="↶ Desfazer", bg=C_WHITE, fg=C_ACCENT,
            activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )
        btn_undo_prev.pack(side="right", padx=(0, 5))

        btn_restaurar = tk.Button(
            prev_hdr, text="Restaurar", bg=C_WHITE, fg=C_MUTED,
            activebackground=C_CARD_HOVER, activeforeground=C_ACCENT,
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )
        btn_restaurar.pack(side="right", padx=(0, 5))

        btn_ocultar_mode = tk.Button(
            prev_hdr, text="👁 Ocultar", bg=C_WHITE, fg=C_MUTED,
            activebackground="#fee2e2", activeforeground="#dc2626",
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )
        btn_ocultar_mode.pack(side="right", padx=(0, 5))

        btn_mover_txt_cota = tk.Button(
            prev_hdr, text="✋ Mover texto", bg=C_WHITE, fg=C_MUTED,
            activebackground=C_CARD_HOVER, activeforeground=C_ACCENT,
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )
        btn_mover_txt_cota.pack(side="right", padx=(0, 5))

        sobrep_grp = tk.Frame(prev_hdr, bg=C_WHITE, highlightthickness=1, highlightbackground=C_BORDER)
        sobrep_grp.pack(side="right", padx=(0, 5))

        btn_achar_sobrep = tk.Button(
            sobrep_grp, text="◎ Achar sobreposição", bg=C_WHITE, fg=C_MUTED,
            activebackground="#fff7ed", activeforeground="#ea580c",
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=0
        )
        btn_achar_sobrep.pack(side="left")

        sobrep_sep = tk.Frame(sobrep_grp, bg=C_BORDER, width=1)
        sobrep_sep.pack(side="left", fill="y", pady=2)

        btn_sobrep_drop = tk.Button(
            sobrep_grp, text="▾", bg=C_WHITE, fg=C_MUTED,
            activebackground="#fff7ed", activeforeground="#ea580c",
            relief="flat", bd=0, padx=5, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=0
        )
        btn_sobrep_drop.pack(side="left")

        btn_resolver_sobrep = tk.Button(
            prev_hdr, text="✦ Resolver", bg="#eff6ff", fg=C_ACCENT,
            activebackground="#dbeafe", activeforeground=C_ACCENT_DARK,
            relief="flat", bd=0, padx=8, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground="#93c5fd"
        )

        btn_circular_auto = tk.Button(
            prev_hdr, text="✎ Circular", bg=C_WHITE, fg=C_MUTED,
            activebackground=C_CARD_HOVER, activeforeground=C_ACCENT,
            relief="flat", bd=0, padx=8, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )

        btn_ver_antes = tk.Button(
            prev_hdr, text="⇄ Ver Antes", bg=C_WHITE, fg=C_ACCENT,
            activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
            relief="flat", bd=0, padx=8, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground="#93c5fd"
        )

        btn_lado_a_lado = tk.Button(
            prev_hdr, text="◫ Lado a lado", bg=C_WHITE, fg=C_MUTED,
            activebackground=C_CARD_HOVER, activeforeground=C_ACCENT,
            relief="flat", bd=0, padx=8, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )

        # Faixa secundaria limpa de desenho por area (Perimetro Por Area)
        area_bar = tk.Frame(col_prev, bg=C_WHITE)

        btn_tool_caneta = tk.Button(
            area_bar, text="✎ Caneta", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_tool_caneta.pack(side="left", padx=(0, 4))

        btn_tool_des = tk.Button(
            area_bar, text="▭ Retângulo", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_tool_des.pack(side="left", padx=(0, 4))

        btn_tool_adj = tk.Button(
            area_bar, text="✋ Ajustar", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_tool_adj.pack(side="left", padx=(0, 4))

        btn_limpar_areas = tk.Button(
            area_bar, text="Limpar áreas", bg=C_WHITE, fg="#dc2626",
            activebackground="#fee2e2", activeforeground="#b91c1c",
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground="#fecaca"
        )
        btn_limpar_areas.pack(side="left", padx=(6, 0))

        # Faixa secundaria de cotagem interna manual (Linha livre / Clicar laje / Ajustar)
        int_bar = tk.Frame(col_prev, bg=C_WHITE)

        int_livre_grp = tk.Frame(
            int_bar, bg=C_WHITE, highlightthickness=1, highlightbackground=C_BORDER
        )
        int_livre_grp.pack(side="left", padx=(0, 4))

        btn_int_livre = tk.Button(
            int_livre_grp, text="╱ Linha livre", relief="flat", bd=0, padx=7, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=0
        )
        btn_int_livre.pack(side="left")

        int_livre_sep = tk.Frame(int_livre_grp, bg=C_BORDER, width=1)
        int_livre_sep.pack(side="left", fill="y", pady=2)

        btn_int_livre_drop = tk.Button(
            int_livre_grp, text="▾", relief="flat", bd=0, padx=5, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=0
        )
        btn_int_livre_drop.pack(side="left")

        btn_int_laje = tk.Button(
            int_bar, text="✚ Clicar laje", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_int_laje.pack(side="left", padx=(0, 4))

        btn_int_adj = tk.Button(
            int_bar, text="✋ Ajustar", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_int_adj.pack(side="left", padx=(0, 4))

        btn_limpar_int = tk.Button(
            int_bar, text="Limpar internas", bg=C_WHITE, fg="#dc2626",
            activebackground="#fee2e2", activeforeground="#b91c1c",
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground="#fecaca"
        )
        btn_limpar_int.pack(side="left", padx=(6, 0))

        # Faixa compacta de complemento rapido (exibida em Interno Automatico e Tudo Junto)
        extra_bar = tk.Frame(col_prev, bg=C_WHITE)
        lbl_extra_tit = tk.Label(
            extra_bar, text="Adicionar:", bg=C_WHITE, fg=C_SUBTLE,
            font=("Segoe UI", 8, "bold")
        )
        lbl_extra_tit.pack(side="left", padx=(0, 6))

        btn_ext_circ = tk.Button(
            extra_bar, text="✎ Circular", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        ext_livre_grp = tk.Frame(
            extra_bar, bg=C_WHITE, highlightthickness=1, highlightbackground=C_BORDER
        )
        btn_ext_livre = tk.Button(
            ext_livre_grp, text="╱ Linha livre", relief="flat", bd=0, padx=7, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=0
        )
        btn_ext_livre.pack(side="left")

        ext_livre_sep = tk.Frame(ext_livre_grp, bg=C_BORDER, width=1)
        ext_livre_sep.pack(side="left", fill="y", pady=2)

        btn_ext_livre_drop = tk.Button(
            ext_livre_grp, text="▾", relief="flat", bd=0, padx=5, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=0
        )
        btn_ext_livre_drop.pack(side="left")
        btn_ext_laje = tk.Button(
            extra_bar, text="✚ Clicar laje", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )

        extra_sep_txt = tk.Frame(extra_bar, bg=C_BORDER, width=1)
        lbl_extra_txt = tk.Label(
            extra_bar, text="Textos:", bg=C_WHITE, fg=C_SUBTLE,
            font=("Segoe UI", 8, "bold")
        )
        btn_ext_mover_um = tk.Button(
            extra_bar, text="☝ Mover 1 texto", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_ext_linhas = tk.Button(
            extra_bar, text="▤ 1 / 2 linhas", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )

        # Faixa de suporte interativo do Inverter e Organizar V2
        org_bar = tk.Frame(col_prev, bg=C_WHITE)

        btn_org_mover = tk.Button(
            org_bar, text="✋ Mover bloco", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_org_mover.pack(side="left", padx=(0, 4))

        btn_org_mover_um = tk.Button(
            org_bar, text="☝ Mover 1 texto", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_org_mover_um.pack(side="left", padx=(0, 4))

        btn_org_lado = tk.Button(
            org_bar, text="⇄ Trocar lado", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_org_lado.pack(side="left", padx=(0, 4))

        btn_org_linhas = tk.Button(
            org_bar, text="▤ 1 / 2 linhas", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_org_linhas.pack(side="left", padx=(0, 4))

        btn_org_reset = tk.Button(
            org_bar, text="↺ Resetar item", relief="flat", bd=0, padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2", highlightthickness=1
        )
        btn_org_reset.pack(side="left", padx=(0, 4))

        lbl_pilar_lock = tk.Label(
            org_bar, text="🔒 Pilares ≤ 2 cm", bg="#f1f5f9", fg="#475569",
            font=("Segoe UI", 7, "bold"), padx=6, pady=2
        )
        lbl_pilar_lock.pack(side="right")

        prev_frame = tk.Frame(col_prev, bg=C_CANVAS_BG, highlightthickness=1, highlightbackground=C_BORDER)
        prev_frame.pack(fill="both", expand=True)

        canvas = tk.Canvas(prev_frame, bg=C_CANVAS_BG, highlightthickness=0, bd=0, cursor="crosshair")
        canvas.pack(side="left", fill="both", expand=True)

        split_sep = tk.Frame(prev_frame, bg="#334155", width=2)
        canvas_depois = tk.Canvas(prev_frame, bg=C_CANVAS_BG, highlightthickness=0, bd=0, cursor="crosshair")

        # Quadrado flutuante de filtros no canto inferior direito do visualizador
        flt_aberto = [True]
        flt_card = tk.Frame(
            prev_frame, bg="#111827", padx=9, pady=7,
            highlightthickness=1, highlightbackground="#334155"
        )
        flt_card.place(relx=1.0, rely=1.0, x=-10, y=-10, anchor="se")

        flt_hdr = tk.Frame(flt_card, bg="#111827", cursor="hand2")
        flt_hdr.pack(fill="x")
        lbl_flt_tit = tk.Label(
            flt_hdr, text="Filtros", bg="#111827", fg="#e2e8f0",
            font=("Segoe UI", 8, "bold"), anchor="w", cursor="hand2"
        )
        lbl_flt_tit.pack(side="left", padx=(0, 14))
        lbl_flt_ico = tk.Label(
            flt_hdr, text="▾", bg="#111827", fg="#38bdf8",
            font=("Segoe UI", 8, "bold"), cursor="hand2"
        )
        lbl_flt_ico.pack(side="right")

        flt_body = tk.Frame(flt_card, bg="#111827")
        flt_body.pack(fill="x", pady=(4, 0))
        tk.Frame(flt_body, bg="#1e293b", height=1).pack(fill="x", pady=(0, 4))

        for rot_f, cor_dot, var_f in (
            ("Pilares", "#4ade80", var_flt_pilares),
            ("Vigas", "#86efac", var_flt_vigas),
            ("Lajes", "#94a3b8", var_flt_lajes),
            ("Cortes", "#facc15", var_flt_cortes),
            ("Cotas exist.", "#22c55e", var_flt_exist),
            ("Linha auxiliar", "#38bdf8", var_flt_chamada),
        ):
            r_f = tk.Frame(flt_body, bg="#111827")
            r_f.pack(fill="x", pady=1)
            tk.Label(r_f, text="●", bg="#111827", fg=cor_dot, font=("Segoe UI", 7)).pack(side="left", padx=(0, 3))
            cb_f = tk.Checkbutton(
                r_f, text=rot_f, variable=var_f,
                bg="#111827", fg="#cbd5e1", activebackground="#111827", activeforeground="#ffffff",
                selectcolor="#0f172a", font=("Segoe UI", 8), anchor="w", cursor="hand2",
                bd=0, highlightthickness=0, command=lambda: preview_api["redesenhar"]()
            )
            cb_f.pack(side="left", fill="x", expand=True)

        def _toggle_flt(_ev=None):
            flt_aberto[0] = not flt_aberto[0]
            if flt_aberto[0]:
                flt_body.pack(fill="x", pady=(4, 0))
                lbl_flt_ico.configure(text="▾")
            else:
                flt_body.pack_forget()
                lbl_flt_ico.configure(text="▴")

        for wf in (flt_hdr, lbl_flt_tit, lbl_flt_ico):
            wf.bind("<Button-1>", _toggle_flt)

        # Menu suspenso (dropdown) do botao "Achar sobreposicao" para escolher tipos de colisao
        sobrep_drop_aberto = [False]
        sobrep_pop = tk.Frame(
            prev_frame, bg="#111827", padx=10, pady=8,
            highlightthickness=1, highlightbackground="#334155"
        )
        lbl_sobrep_tit = tk.Label(
            sobrep_pop, text="SOBREPOSIÇÕES (COTAS)", bg="#111827", fg="#94a3b8",
            font=("Segoe UI", 7, "bold"), anchor="w"
        )
        lbl_sobrep_tit.pack(fill="x", pady=(0, 4))
        tk.Frame(sobrep_pop, bg="#1e293b", height=1).pack(fill="x", pady=(0, 4))

        def _atualizar_badge_pilar_lock():
            if bool(var_sob_mover_pilar.get()):
                lbl_pilar_lock.configure(text="🔓 Pilares livres", bg="#fef3c7", fg="#92400e")
            else:
                lbl_pilar_lock.configure(text="🔒 Pilares ≤ 2 cm", bg="#f1f5f9", fg="#475569")

        def _on_sob_opt_change():
            estado["achar_sobrep"] = True
            _atualizar_badge_pilar_lock()
            preview_api["redesenhar"]()

        sobrep_cotas_box = tk.Frame(sobrep_pop, bg="#111827")
        for rot_s, cor_s, var_s in (
            ("Cota × Cota", "#38bdf8", var_sob_cota),
            ("Cota × Textos", "#4ade80", var_sob_texto),
            ("Cota × Pilar", "#ef4444", var_sob_pilar),
            ("Cota × Viga", "#cbd5e1", var_sob_viga),
            ("Linha × Pilar", "#fbbf24", var_sob_ln_pilar),
        ):
            r_s = tk.Frame(sobrep_cotas_box, bg="#111827")
            r_s.pack(fill="x", pady=1)
            tk.Label(r_s, text="●", bg="#111827", fg=cor_s, font=("Segoe UI", 7)).pack(side="left", padx=(0, 4))
            tk.Checkbutton(
                r_s, text=rot_s, variable=var_s,
                bg="#111827", fg="#e2e8f0", activebackground="#111827", activeforeground="#ffffff",
                selectcolor="#0f172a", font=("Segoe UI", 8), anchor="w", cursor="hand2",
                bd=0, highlightthickness=0, command=_on_sob_opt_change
            ).pack(side="left", fill="x", expand=True)

        sobrep_org_box = tk.Frame(sobrep_pop, bg="#111827")
        for rot_s, cor_s, var_s in (
            ("Texto × Texto", "#f43f5e", var_org_sob_txt),
            ("Texto × Pilar (hachura)", "#ef4444", var_org_sob_pilar),
            ("Viga/Laje × Linha Viga", "#38bdf8", var_org_sob_vl_viga),
            ("Pilar × Linha Viga", "#f59e0b", var_org_sob_p_viga),
            ("Texto × Linha Corte", "#facc15", var_org_sob_corte),
            ("Texto × Cota exist.", "#94a3b8", var_org_sob_cota),
        ):
            r_s = tk.Frame(sobrep_org_box, bg="#111827")
            r_s.pack(fill="x", pady=1)
            tk.Label(r_s, text="●", bg="#111827", fg=cor_s, font=("Segoe UI", 7)).pack(side="left", padx=(0, 4))
            tk.Checkbutton(
                r_s, text=rot_s, variable=var_s,
                bg="#111827", fg="#e2e8f0", activebackground="#111827", activeforeground="#ffffff",
                selectcolor="#0f172a", font=("Segoe UI", 8), anchor="w", cursor="hand2",
                bd=0, highlightthickness=0, command=_on_sob_opt_change
            ).pack(side="left", fill="x", expand=True)

        sobrep_cotas_box.pack(fill="x")

        sobrep_sep_pil = tk.Frame(sobrep_pop, bg="#1e293b", height=1)
        sobrep_sep_pil.pack(fill="x", pady=(5, 4))
        sobrep_pil_row = tk.Frame(sobrep_pop, bg="#111827")
        sobrep_pil_row.pack(fill="x", pady=1)
        tk.Label(sobrep_pil_row, text="●", bg="#111827", fg="#a855f7", font=("Segoe UI", 7)).pack(side="left", padx=(0, 4))
        tk.Checkbutton(
            sobrep_pil_row, text="Pode mover pilar?", variable=var_sob_mover_pilar,
            bg="#111827", fg="#fde68a", activebackground="#111827", activeforeground="#ffffff",
            selectcolor="#0f172a", font=("Segoe UI", 8, "bold"), anchor="w", cursor="hand2",
            bd=0, highlightthickness=0, command=_on_sob_opt_change
        ).pack(side="left", fill="x", expand=True)

        def _atualizar_conteudo_sobrep_drop():
            eh_org = (estado["modo"] == "inverter_organizar")
            sobrep_cotas_box.pack_forget()
            sobrep_org_box.pack_forget()
            if eh_org:
                lbl_sobrep_tit.configure(text="SOBREPOSIÇÕES (ORGANIZAR)")
                sobrep_org_box.pack(fill="x", before=sobrep_sep_pil)
            else:
                lbl_sobrep_tit.configure(text="SOBREPOSIÇÕES (COTAS)")
                sobrep_cotas_box.pack(fill="x", before=sobrep_sep_pil)
            _atualizar_badge_pilar_lock()

        def _fechar_sobrep_drop():
            if sobrep_drop_aberto[0]:
                sobrep_drop_aberto[0] = False
                sobrep_pop.place_forget()
                btn_sobrep_drop.configure(text="▾")

        # Menu suspenso (dropdown) da ferramenta "Linha livre"
        livre_drop_aberto = [False]
        livre_pop = tk.Frame(
            prev_frame, bg="#111827", padx=10, pady=8,
            highlightthickness=1, highlightbackground="#334155"
        )
        tk.Label(
            livre_pop, text="OPÇÕES — LINHA LIVRE", bg="#111827", fg="#94a3b8",
            font=("Segoe UI", 7, "bold"), anchor="w"
        ).pack(fill="x", pady=(0, 4))
        tk.Frame(livre_pop, bg="#1e293b", height=1).pack(fill="x", pady=(0, 4))

        def _on_livre_opt_change():
            # Garante ferramenta Linha livre ativa ao marcar/desmarcar opcao
            if estado["modo"] == "interno_manual":
                estado["ferramenta_int"] = "linha_livre"
            elif estado["modo"] in ("interno", "completo"):
                estado["ferramenta_extra"] = "linha_livre"
            estado["modo_ocultar"] = False
            estado["modo_mover_texto"] = False
            estado["ferramenta_texto_cota"] = None
            preview_api["atualizar_toolbar"]()
            preview_api["redesenhar"]()

        def _on_livre_dir_change():
            _on_livre_opt_change()
            if var_livre_dir.get() == "angulo2p":
                if preview_api["get_ang_ref"]() is None:
                    _fechar_livre_drop()
                    preview_api["iniciar_ang2p"]()
                else:
                    preview_api["cancelar_ang2p"]()
            else:
                preview_api["cancelar_ang2p"]()
            preview_api["atualizar_toolbar"]()
            preview_api["redesenhar"]()

        def _on_btn_pick_ang2p():
            _fechar_livre_drop()
            var_livre_dir.set("angulo2p")
            _on_livre_opt_change()
            preview_api["iniciar_ang2p"]()

        for rot_l, cor_l, var_l in (
            ("Cotar espessuras no caminho", "#38bdf8", var_livre_esp),
            ("Grudar em cota existente", "#c084fc", var_livre_grudar),
        ):
            r_l = tk.Frame(livre_pop, bg="#111827")
            r_l.pack(fill="x", pady=1)
            tk.Label(r_l, text="●", bg="#111827", fg=cor_l, font=("Segoe UI", 7)).pack(side="left", padx=(0, 4))
            tk.Checkbutton(
                r_l, text=rot_l, variable=var_l,
                bg="#111827", fg="#e2e8f0", activebackground="#111827", activeforeground="#ffffff",
                selectcolor="#0f172a", font=("Segoe UI", 8), anchor="w", cursor="hand2",
                bd=0, highlightthickness=0, command=_on_livre_opt_change
            ).pack(side="left", fill="x", expand=True)

        tk.Frame(livre_pop, bg="#1e293b", height=1).pack(fill="x", pady=(6, 4))
        tk.Label(
            livre_pop, text="DIREÇÃO DA LINHA", bg="#111827", fg="#94a3b8",
            font=("Segoe UI", 7, "bold"), anchor="w"
        ).pack(fill="x", pady=(0, 3))

        for rot_d, val_d, cor_d in (
            ("Livre (qualquer ângulo)", "livre", "#38bdf8"),
            ("Ortogonal (0° / 90°)", "orto", "#22c55e"),
            ("Alinhar por 2 pontos", "angulo2p", "#f59e0b"),
        ):
            r_d = tk.Frame(livre_pop, bg="#111827")
            r_d.pack(fill="x", pady=1)
            tk.Label(r_d, text="●", bg="#111827", fg=cor_d, font=("Segoe UI", 7)).pack(side="left", padx=(0, 4))
            tk.Radiobutton(
                r_d, text=rot_d, variable=var_livre_dir, value=val_d,
                bg="#111827", fg="#e2e8f0", activebackground="#111827", activeforeground="#ffffff",
                selectcolor="#0f172a", font=("Segoe UI", 8), anchor="w", cursor="hand2",
                bd=0, highlightthickness=0, command=_on_livre_dir_change
            ).pack(side="left", fill="x", expand=True)

        btn_livre_pick_ang = tk.Button(
            livre_pop, text="⌖ Escolher 2 pontos no desenho",
            bg="#1e293b", fg="#fbbf24", activebackground="#334155", activeforeground="#fde68a",
            relief="flat", bd=0, padx=8, pady=4, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground="#475569",
            command=_on_btn_pick_ang2p
        )
        btn_livre_pick_ang.pack(fill="x", pady=(6, 0))

        def _atualizar_btn_pick_ang():
            ang_r = preview_api["get_ang_ref"]()
            if ang_r is None:
                btn_livre_pick_ang.configure(text="⌖ Escolher 2 pontos no desenho")
            else:
                a_txt = ("%d°" % int(round(ang_r))) if abs(ang_r - round(ang_r)) < 0.05 else ("%.1f°" % ang_r)
                btn_livre_pick_ang.configure(text="⌖ Redefinir 2 pontos (∠ %s)" % a_txt)

        def _fechar_livre_drop():
            if livre_drop_aberto[0]:
                livre_drop_aberto[0] = False
                livre_pop.place_forget()
                btn_int_livre_drop.configure(text="▾")
                btn_ext_livre_drop.configure(text="▾")

        def _toggle_livre_drop(ancora_grp):
            _fechar_sobrep_drop()
            if livre_drop_aberto[0]:
                _fechar_livre_drop()
            else:
                _atualizar_btn_pick_ang()
                livre_drop_aberto[0] = True
                btn_int_livre_drop.configure(text="▴")
                btn_ext_livre_drop.configure(text="▴")
                try:
                    root.update_idletasks()
                    x_rel = ancora_grp.winfo_rootx() - prev_frame.winfo_rootx()
                    larg_pop = max(225, livre_pop.winfo_reqwidth() + 8)
                    max_x = max(8, prev_frame.winfo_width() - larg_pop)
                    x_pos = max(8, min(x_rel, max_x))
                    livre_pop.place(x=x_pos, y=6, anchor="nw")
                except Exception:
                    livre_pop.place(x=12, y=6, anchor="nw")
                livre_pop.lift()

        def _toggle_sobrep_drop():
            _fechar_livre_drop()
            if sobrep_drop_aberto[0]:
                _fechar_sobrep_drop()
            else:
                _atualizar_conteudo_sobrep_drop()
                sobrep_drop_aberto[0] = True
                btn_sobrep_drop.configure(text="▴")
                # Posiciona o dropdown alinhado exatamente abaixo do botao "Achar sobreposicao"
                try:
                    root.update_idletasks()
                    x_rel = sobrep_grp.winfo_rootx() - prev_frame.winfo_rootx()
                    larg_pop = max(185, sobrep_pop.winfo_reqwidth() + 8)
                    max_x = max(8, prev_frame.winfo_width() - larg_pop)
                    x_pos = max(8, min(x_rel, max_x))
                    sobrep_pop.place(x=x_pos, y=6, anchor="nw")
                except Exception:
                    sobrep_pop.place(relx=1.0, y=6, x=-10, anchor="ne")
                sobrep_pop.lift()

        lbl_hint = tk.Label(
            col_prev, text="", bg=C_WHITE, fg=C_SUBTLE, font=("Segoe UI", 8), anchor="w"
        )
        lbl_hint.pack(fill="x", pady=(5, 0))

        fundo = preview_data.get("fundo") or {}
        dwg_path_orig = str(preview_data.get("dwg_path") or "")
        org_v2_raw = preview_data.get("org_v2") if isinstance(preview_data.get("org_v2"), dict) else None
        org_itens = []
        orig_text_itens = []
        org_apagar_addrs = []
        org_bolinhas_rest = []
        if org_v2_raw and org_v2_raw.get("ok"):
            org_apagar_addrs = list(org_v2_raw.get("apagar_addrs") or [])
            org_bolinhas_rest = list(org_v2_raw.get("bolinhas_restantes") or [])
            for raw_it in (org_v2_raw.get("itens") or []):
                it_c = dict(raw_it)
                it_c["x_v2"] = it_c["x"]
                it_c["y_v2"] = it_c["y"]
                it_c["ang_v2"] = it_c["ang"]
                it_c["alt_v2"] = bool(it_c.get("alterado", False))
                it_c["seta_v2"] = list(it_c["seta_alvo"]) if isinstance(it_c.get("seta_alvo"), (list, tuple)) else None
                it_c["empilhado"] = False
                org_itens.append(it_c)
                if not raw_it.get("novo"):
                    it_o = dict(raw_it)
                    it_o["x"] = it_o["x_orig"]
                    it_o["y"] = it_o["y_orig"]
                    it_o["ang"] = it_o["ang_orig"]
                    it_o["alterado"] = False
                    it_o["seta_alvo"] = None
                    it_o["empilhado"] = False
                    orig_text_itens.append(it_o)

        inv_org = {
            "estado": "pronto" if org_itens else "erro",
            "ver_antes": False,
            "lado_a_lado": False,
            "ferramenta": "mover",   # "mover" | "mover_um" | "trocar_lado" | "empilhar" | "resetar"
            "erro": "" if org_itens else "Sem dados de textos para organizar.",
            "hover_id": None,
            "hover_seta_id": None,
            "drag_item": None,
            "drag_seta_item": None,
            "drag_seta_snap_pilar": None,
            "drag_grupo": [],
            "drag_snap": [],
            "drag_moved": False,
            "drag_sx": 0,
            "drag_sy": 0,
            "drag_wx0": 0.0,
            "drag_wy0": 0.0,
        }
        pilares_bg = fundo.get("pilares") or []
        vigas_bg = fundo.get("vigas") or []
        cubetas_bg = fundo.get("cubetas") or []
        cortes_bg = fundo.get("cortes_linhas") or []
        bolinhas_bg = fundo.get("bolinhas") or []
        exist_bg = fundo.get("cotas_existentes") or []
        textos_bg = fundo.get("textos") or []
        dim_est = fundo.get("dim_estilo") or {"h_txt": 10.0, "tick": 12.5, "exe": 12.5, "exo": 12.5, "dle": 12.5}
        bbox_bg = fundo.get("bbox") or [0.0, 0.0, 500.0, 500.0]
        centro_planta = (0.5 * (bbox_bg[0] + bbox_bg[2]), 0.5 * (bbox_bg[1] + bbox_bg[3]))

        # --- Motor rapido de colisao 2D (OBB / segmento / poligono) para "Achar sobreposicao" ---
        def _criar_obb(cx, cy, hx, hy, ang_deg):
            rad = math.radians(ang_deg)
            ux, uy = math.cos(rad), math.sin(rad)
            vx, vy = -uy, ux
            ex = abs(ux) * hx + abs(vx) * hy
            ey = abs(uy) * hx + abs(vy) * hy
            return (cx, cy, hx, hy, ux, uy, (cx - ex, cy - ey, cx + ex, cy + ey))

        def _aabb_colide(a, b):
            return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])

        def _obb_colide_obb(o1, o2):
            if not _aabb_colide(o1[6], o2[6]):
                return False
            c1x, c1y, h1x, h1y, u1x, u1y, _ = o1
            c2x, c2y, h2x, h2y, u2x, u2y, _ = o2
            v1x, v1y = -u1y, u1x
            v2x, v2y = -u2y, u2x
            dx, dy = c2x - c1x, c2y - c1y
            for ax, ay in ((u1x, u1y), (v1x, v1y), (u2x, u2y), (v2x, v2y)):
                dist_proj = abs(dx * ax + dy * ay)
                r1 = h1x * abs(u1x * ax + u1y * ay) + h1y * abs(v1x * ax + v1y * ay)
                r2 = h2x * abs(u2x * ax + u2y * ay) + h2y * abs(v2x * ax + v2y * ay)
                if dist_proj > r1 + r2:
                    return False
            return True

        def _seg_colide_obb(x1, y1, x2, y2, saabb, obb):
            if not _aabb_colide(saabb, obb[6]):
                return False
            cx, cy, hx, hy, ux, uy, _ = obb
            vx, vy = -uy, ux
            # Converte segmento para o referencial local da OBB [-hx, hx] x [-hy, hy]
            dx1, dy1 = x1 - cx, y1 - cy
            dx2, dy2 = x2 - cx, y2 - cy
            lx1, ly1 = dx1 * ux + dy1 * uy, dx1 * vx + dy1 * vy
            lx2, ly2 = dx2 * ux + dy2 * uy, dx2 * vx + dy2 * vy
            dlx, dly = lx2 - lx1, ly2 - ly1
            t0, t1 = 0.0, 1.0
            for p_val, q_val in (
                (-dlx, lx1 + hx),
                (dlx, hx - lx1),
                (-dly, ly1 + hy),
                (dly, hy - ly1),
            ):
                if abs(p_val) < 1e-9:
                    if q_val < 0.0:
                        return False
                else:
                    r = q_val / p_val
                    if p_val < 0.0:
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

        def _ponto_no_poligono(px, py, pts):
            dentro = False
            n = len(pts)
            j = n - 1
            for i in range(n):
                xi, yi = pts[i]
                xj, yj = pts[j]
                if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi):
                    dentro = not dentro
                j = i
            return dentro

        def _seg_cruza_seg(ax, ay, bx, by, cx, cy, dx, dy):
            def _ccw(px, py, qx, qy, rx, ry):
                return (ry - py) * (qx - px) - (qy - py) * (rx - px)
            d1 = _ccw(cx, cy, dx, dy, ax, ay)
            d2 = _ccw(cx, cy, dx, dy, bx, by)
            d3 = _ccw(ax, ay, bx, by, cx, cy)
            d4 = _ccw(ax, ay, bx, by, dx, dy)
            if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
                return True
            return False

        def _poly_colide_obb(pts, paabb, obb):
            if not _aabb_colide(paabb, obb[6]):
                return False
            cx, cy, hx, hy, ux, uy, _ = obb
            if _ponto_no_poligono(cx, cy, pts):
                return True
            vx, vy = -uy, ux
            for px, py in pts:
                dx, dy = px - cx, py - cy
                if abs(dx * ux + dy * uy) <= hx and abs(dx * vx + dy * vy) <= hy:
                    return True
            n = len(pts)
            for i in range(n):
                p1x, p1y = pts[i]
                p2x, p2y = pts[(i + 1) % n]
                eaabb = (min(p1x, p2x), min(p1y, p2y), max(p1x, p2x), max(p1y, p2y))
                if _seg_colide_obb(p1x, p1y, p2x, p2y, eaabb, obb):
                    return True
            return False

        def _seg_colide_poly(x1, y1, x2, y2, saabb, pts, paabb):
            if not _aabb_colide(saabb, paabb):
                return False
            if _ponto_no_poligono(0.5 * (x1 + x2), 0.5 * (y1 + y2), pts):
                return True
            if _ponto_no_poligono(x1, y1, pts) or _ponto_no_poligono(x2, y2, pts):
                return True
            n = len(pts)
            for i in range(n):
                p1x, p1y = pts[i]
                p2x, p2y = pts[(i + 1) % n]
                if _seg_cruza_seg(x1, y1, x2, y2, p1x, p1y, p2x, p2y):
                    return True
            return False

        # Pre-computa estruturas de colisao do fundo uma unica vez (execucao < 3 ms por frame)
        pilares_col = []
        for pts in pilares_bg:
            if len(pts) >= 3:
                xs_p = [p[0] for p in pts]
                ys_p = [p[1] for p in pts]
                paabb = (min(xs_p), min(ys_p), max(xs_p), max(ys_p))
                pilares_col.append((pts, paabb, 0.5 * (paabb[0] + paabb[2]), 0.5 * (paabb[1] + paabb[3])))

        vigas_col = []
        for x1, y1, x2, y2 in vigas_bg:
            vigas_col.append((x1, y1, x2, y2, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))))

        cortes_col = []
        for x1, y1, x2, y2 in cortes_bg:
            cortes_col.append((x1, y1, x2, y2, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))))

        textos_col = []
        textos_bg_extras = []
        textos_bg_extras_col = []
        for tx, ty, th, tang, tstr, tcat in textos_bg:
            if not tstr:
                continue
            w_t, _ = medir_texto_tqs(tstr, th)
            w_t = max(th * 0.5, w_t)
            rad_t = math.radians(tang)
            ux_t, uy_t = math.cos(rad_t), math.sin(rad_t)
            cx_t = tx + 0.5 * w_t * ux_t - 0.5 * th * uy_t
            cy_t = ty + 0.5 * w_t * uy_t + 0.5 * th * ux_t
            obb_t = _criar_obb(cx_t, cy_t, 0.48 * w_t, 0.46 * th, tang)
            textos_col.append((obb_t, tcat))
            # Guarda textos originais que nao estao em orig_text_itens (ex: numeros dentro das bolinhas de inversao/rebaixo e letras de corte)
            em_orig = False
            for _it_o in orig_text_itens:
                if _it_o["txt"] == tstr and math.hypot(_it_o["x_orig"] - tx, _it_o["y_orig"] - ty) <= 2.0:
                    em_orig = True
                    break
            if not em_orig:
                textos_bg_extras.append((tx, ty, th, tang, tstr, tcat))
                textos_bg_extras_col.append((obb_t, tcat))

        exist_txt_col = []
        for ce in exist_bg:
            tstr = ce.get("txt") or ""
            if not tstr:
                continue
            th = float(ce.get("h", 10.0) or 10.0)
            tang = float(ce.get("ang", 0.0) or 0.0)
            w_t, _ = medir_texto_tqs(tstr, th)
            w_t = max(th * 0.5, w_t)
            rad_t = math.radians(tang)
            ux_t, uy_t = math.cos(rad_t), math.sin(rad_t)
            cx_t = float(ce["x"]) + 0.5 * w_t * ux_t - 0.5 * th * uy_t
            cy_t = float(ce["y"]) + 0.5 * w_t * uy_t + 0.5 * th * ux_t
            exist_txt_col.append(_criar_obb(cx_t, cy_t, 0.48 * w_t, 0.46 * th, tang))

        # Pre-computa vertices e arestas para OSNAP magnetico (Linha livre e esticar pontas)
        snap_verts_set = set()
        snap_segs = []
        for x1, y1, x2, y2 in vigas_bg:
            snap_verts_set.add((round(x1, 1), round(y1, 1)))
            snap_verts_set.add((round(x2, 1), round(y2, 1)))
            snap_segs.append((x1, y1, x2, y2))
        for pts in pilares_bg:
            n_p = len(pts)
            for i in range(n_p):
                p1x, p1y = pts[i]
                p2x, p2y = pts[(i + 1) % n_p]
                snap_verts_set.add((round(p1x, 1), round(p1y, 1)))
                if math.hypot(p2x - p1x, p2y - p1y) >= 2.0:
                    snap_segs.append((p1x, p1y, p2x, p2y))
        for cx1, cy1, cx2, cy2 in cubetas_bg:
            snap_verts_set.add((round(cx1, 1), round(cy1, 1)))
            snap_verts_set.add((round(cx2, 1), round(cy1, 1)))
            snap_verts_set.add((round(cx2, 1), round(cy2, 1)))
            snap_verts_set.add((round(cx1, 1), round(cy2, 1)))
        snap_verts = list(snap_verts_set)

        cam = {
            "scale": 1.0,
            "ox": 0.0,
            "oy": 0.0,
            "iniciada": False,
            "hover_id": None,
            "hover_alvo": None,   # "linha", "texto", "p1" ou "p2"
            "sel_id": None,
            "last_mx": None,
            "last_my": None,
            "drag_cota": None,
            "drag_alvo": None,    # "linha", "texto", "p1" ou "p2"
            "drag_grupo": [],
            "drag_moved": False,
            "drag_sx": 0,
            "drag_sy": 0,
            "drag_wx0": 0.0,
            "drag_wy0": 0.0,
            "drag_tx_off0": (0.0, 0.0),
            "drag_resize0": None,
            "box_ativo": False,
            "box_sx0": 0,
            "box_sy0": 0,
            "box_sx1": 0,
            "box_sy1": 0,
            "caneta_ativo": False,
            "caneta_pts": [],
            "linha_ativo": False,
            "linha_sx0": 0,
            "linha_sy0": 0,
            "linha_sx1": 0,
            "linha_sy1": 0,
            "livre_ativo": False,
            "livre_dois_cliques": False,
            "livre_sx0": 0,
            "livre_sy0": 0,
            "livre_w0": (0.0, 0.0),
            "livre_w0_eff": (0.0, 0.0),
            "livre_w1": (0.0, 0.0),
            "livre_cota0": None,
            "livre_cota1": None,
            "livre_guia": None,
            "livre_eixo_guia": None,
            "livre_ang_ref": None,
            "ang2p_fase": 0,
            "ang2p_p0": None,
            "ang2p_p1_cur": None,
            "snap_cur": None,
            "pan_ativo": False,
            "pan_sx": 0,
            "pan_sy": 0,
            "pan_ox": 0.0,
            "pan_oy": 0.0,
        }

        def _enquadrar():
            cw = max(200, canvas.winfo_width())
            ch = max(200, canvas.winfo_height())
            xmin, ymin, xmax, ymax = bbox_bg
            bw = max(10.0, xmax - xmin)
            bh = max(10.0, ymax - ymin)
            margem = 36.0
            sc = min((cw - 2 * margem) / bw, (ch - 2 * margem) / bh)
            cam["scale"] = max(0.02, sc)
            cam["ox"] = (cw - bw * cam["scale"]) * 0.5 - xmin * cam["scale"]
            cam["oy"] = (ch + bh * cam["scale"]) * 0.5 + ymin * cam["scale"]
            cam["iniciada"] = True

        def _w2s(wx, wy):
            return (wx * cam["scale"] + cam["ox"], -wy * cam["scale"] + cam["oy"])

        def _s2w(sx, sy):
            return ((sx - cam["ox"]) / cam["scale"], -(sy - cam["oy"]) / cam["scale"])

        def _cotas_do_modo_atual():
            m = estado["modo"]
            inc_g = bool(var_perim_geral.get())
            tags_on = set()
            if m == "completo":
                if var_comp_ext.get():
                    tags_on.add("perim_auto")
                    tags_on.add("perim_area")
                if var_comp_int.get():
                    tags_on.add("interno")
                    tags_on.add("interno_manual")
            elif m == "perimetro_auto":
                tags_on.add("perim_auto")
            elif m == "perimetro":
                tags_on.add("perim_area")
            elif m == "interno":
                tags_on.add("interno")
            elif m == "interno_manual":
                tags_on.add("interno_manual")
            elif m == "pilar":
                if var_horiz.get():
                    tags_on.add("pilar_horiz")
                if var_capitel.get():
                    tags_on.add("pilar_capitel")
                if var_lateral.get():
                    tags_on.add("pilar_lateral")
            if var_detalhe.get() and m in ("completo", "pilar", "interno", "interno_manual", "perimetro_auto", "perimetro"):
                tags_on.add("detalhe")

            res = []
            for c in cotas_todas:
                if c.get("tag") not in tags_on:
                    continue
                if c.get("eh_geral") and not inc_g:
                    continue
                res.append(c)
            return res

        def _pontos_linha_cota_mundo(c):
            ori = c["orient"]
            x1, y1, x2, y2, x3, y3 = c["x1"], c["y1"], c["x2"], c["y2"], c["x3"], c["y3"]
            if ori == "H":
                return (x1, y3), (x2, y3), 0.0, 1.0
            if ori == "V":
                return (x3, y1), (x3, y2), 1.0, 0.0
            dx, dy = x2 - x1, y2 - y1
            comp = math.hypot(dx, dy)
            if comp < 1e-6:
                return (x1, y1), (x2, y2), 0.0, 1.0
            ux, uy = dx / comp, dy / comp
            nx, ny = -uy, ux
            off = (x3 - x1) * nx + (y3 - y1) * ny
            return (x1 + off * nx, y1 + off * ny), (x2 + off * nx, y2 + off * ny), nx, ny

        def _dist_ponto_seg(px, py, ax, ay, bx, by):
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            if l2 < 1e-6:
                return math.hypot(px - ax, py - ay)
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            return math.hypot(px - (ax + t * dx), py - (ay + t * dy))

        def _centro_texto_cota_mundo(c):
            """Retorna (tx_w, ty_w, ang_txt) exatos onde o valor da cota aparece no preview e no TQS."""
            p1a, p2a, _nx, _ny = _pontos_linha_cota_mundo(c)
            ax, ay = p1a
            bx, by = p2a
            dx_l, dy_l = bx - ax, by - ay
            comp_w = math.hypot(dx_l, dy_l)
            if comp_w < 1e-4:
                return ax, ay, 0.0
            ux_l, uy_l = dx_l / comp_w, dy_l / comp_w
            ang_deg = math.degrees(math.atan2(uy_l, ux_l)) % 360.0
            if 90.0 < ang_deg <= 270.0:
                ang_txt = (ang_deg - 180.0) % 360.0
                tx_ux, tx_uy = -ux_l, -uy_l
            else:
                ang_txt = ang_deg
                tx_ux, tx_uy = ux_l, uy_l
            up_x, up_y = -tx_uy, tx_ux
            h_txt_w = float(dim_est.get("h_txt", 10.0))
            mx_w = 0.5 * (ax + bx) + up_x * (h_txt_w * 0.80) + float(c.get("tx_off_x", 0.0))
            my_w = 0.5 * (ay + by) + up_y * (h_txt_w * 0.80) + float(c.get("tx_off_y", 0.0))
            return mx_w, my_w, ang_txt

        def _snappar_ponto_mundo(wx, wy, max_px=13.0, incluir_cotas=True):
            """
            OSNAP magnetico para:
              1) Pontas de cotas existentes ('cota', prioridade maxima quando Grudar ativo)
              2) Cantos de pilares e vigas ('vert')
              3) Faces de pilares e vigas ('edge')
            Retorna (x, y, tipo).
            """
            tol_w = min(20.0, max_px / max(0.02, cam["scale"]))
            if incluir_cotas and bool(var_livre_grudar.get()):
                tol_c = min(24.0, (max_px + 3.0) / max(0.02, cam["scale"]))
                melhor_c = None
                melhor_dc = tol_c
                for c in _cotas_do_modo_atual():
                    if not c.get("ativo", True) or c.get("eh_geral"):
                        continue
                    p1a, p2a, _nx, _ny = _pontos_linha_cota_mundo(c)
                    for px_c, py_c in (p1a, p2a):
                        if abs(px_c - wx) <= melhor_dc and abs(py_c - wy) <= melhor_dc:
                            d = math.hypot(px_c - wx, py_c - wy)
                            if d < melhor_dc:
                                melhor_dc = d
                                melhor_c = (px_c, py_c)
                if melhor_c is not None:
                    return round(melhor_c[0], 2), round(melhor_c[1], 2), "cota"

            melhor_v = None
            melhor_dv = tol_w
            for vx, vy in snap_verts:
                if abs(vx - wx) <= melhor_dv and abs(vy - wy) <= melhor_dv:
                    d = math.hypot(vx - wx, vy - wy)
                    if d < melhor_dv:
                        melhor_dv = d
                        melhor_v = (vx, vy)
            if melhor_v is not None:
                return melhor_v[0], melhor_v[1], "vert"

            tol_e = tol_w * 0.75
            melhor_e = None
            melhor_de = tol_e
            for ax, ay, bx, by in snap_segs:
                if wx < min(ax, bx) - melhor_de or wx > max(ax, bx) + melhor_de:
                    continue
                if wy < min(ay, by) - melhor_de or wy > max(ay, by) + melhor_de:
                    continue
                dx, dy = bx - ax, by - ay
                l2 = dx * dx + dy * dy
                if l2 < 1e-6:
                    continue
                t = max(0.0, min(1.0, ((wx - ax) * dx + (wy - ay) * dy) / l2))
                px, py = ax + t * dx, ay + t * dy
                d = math.hypot(wx - px, wy - py)
                if d < melhor_de:
                    melhor_de = d
                    melhor_e = (round(px, 2), round(py, 2))
            if melhor_e is not None:
                return melhor_e[0], melhor_e[1], "edge"
            return round(wx, 2), round(wy, 2), None

        def _achar_cota_ancora_em(wx, wy, tol_w=3.5):
            """Retorna (cota, ponto_ancora, ux, uy) de uma cota ativa cuja ponta esta em (wx, wy)."""
            melhor = None
            melhor_d = tol_w
            for c in _cotas_do_modo_atual():
                if not c.get("ativo", True) or c.get("eh_geral"):
                    continue
                p1a, p2a, _nx, _ny = _pontos_linha_cota_mundo(c)
                comp = math.hypot(p2a[0] - p1a[0], p2a[1] - p1a[1])
                if comp < 1e-4:
                    continue
                ux_c, uy_c = (p2a[0] - p1a[0]) / comp, (p2a[1] - p1a[1]) / comp
                for pa in (p1a, p2a):
                    d = math.hypot(pa[0] - wx, pa[1] - wy)
                    if d < melhor_d:
                        melhor_d = d
                        melhor = (c, pa, ux_c, uy_c)
            return melhor

        def _cortar_espessuras_linha_livre(wx0, wy0, wx1, wy1):
            """
            Segmenta a linha livre (wx0,wy0)->(wx1,wy1) em todos os cruzamentos transversais
            com faces de vigas e pilares, retornando lista de sub-trechos [(u_a, u_b), ...].
            """
            dx1, dy1 = wx1 - wx0, wy1 - wy0
            comp = math.hypot(dx1, dy1)
            if comp < 5.0:
                return []
            hits = []
            for ax, ay, bx, by in snap_segs:
                dx2, dy2 = bx - ax, by - ay
                c2 = math.hypot(dx2, dy2)
                if c2 < 4.0:
                    continue
                denom = dx1 * dy2 - dy1 * dx2
                # Ignora arestas quase paralelas a linha (< ~11 graus)
                if abs(denom) < 0.19 * comp * c2:
                    continue
                t = ((ax - wx0) * dy2 - (ay - wy0) * dx2) / denom
                s = ((ax - wx0) * dy1 - (ay - wy0) * dx1) / denom
                if 0.0 < t < 1.0 and -0.01 <= s <= 1.01:
                    u_h = t * comp
                    if 3.0 < u_h < comp - 3.0:
                        hits.append(u_h)
            if not hits:
                return [(0.0, comp)]
            hits.sort()
            mh = [hits[0]]
            for hv in hits[1:]:
                if hv - mh[-1] >= 2.5:
                    mh.append(hv)
            pts_u = [0.0] + mh + [comp]
            trechos = []
            for i in range(len(pts_u) - 1):
                ua, ub = pts_u[i], pts_u[i + 1]
                if ub - ua >= 4.0:
                    trechos.append((ua, ub))
                elif trechos:
                    # Absorve lasca minuscula (< 4 cm) no trecho anterior para manter continuidade
                    trechos[-1] = (trechos[-1][0], ub)
            return trechos if trechos else [(0.0, comp)]

        def _montar_cota_segmento_livre(px0, py0, px1, py1, grp_f, tag_dest, orient_forcada=None):
            dx_s, dy_s = px1 - px0, py1 - py0
            span_s = math.hypot(dx_s, dy_s)
            eh_h = (orient_forcada == "H") or (orient_forcada is None and abs(dy_s) <= 0.5)
            eh_v = (orient_forcada == "V") or (orient_forcada is None and abs(dx_s) <= 0.5)
            if eh_h:
                xa, xb = (px0, px1) if px0 <= px1 else (px1, px0)
                ym = 0.5 * (py0 + py1)
                nc = {
                    "orient": "H",
                    "x1": round(xa, 2), "y1": round(ym, 2),
                    "x2": round(xb, 2), "y2": round(ym, 2),
                    "x3": round(0.5 * (xa + xb), 2), "y3": round(ym, 2),
                }
            elif eh_v:
                ya, yb = (py0, py1) if py0 <= py1 else (py1, py0)
                xm = 0.5 * (px0 + px1)
                nc = {
                    "orient": "V",
                    "x1": round(xm, 2), "y1": round(ya, 2),
                    "x2": round(xm, 2), "y2": round(yb, 2),
                    "x3": round(xm, 2), "y3": round(0.5 * (ya + yb), 2),
                }
            else:
                nc = {
                    "orient": "A",
                    "x1": round(px0, 2), "y1": round(py0, 2),
                    "x2": round(px1, 2), "y2": round(py1, 2),
                    "x3": round(0.5 * (px0 + px1), 2), "y3": round(0.5 * (py0 + py1), 2),
                }
            nc["txt_exato"] = formatar_valor_cota(round(span_s, 1))
            nc["txt_arred"] = formatar_valor_cota(arredondar_valor_cota(span_s))
            nc["eh_geral"] = False
            nc["grupo"] = grp_f
            nc["tag"] = tag_dest
            nc["ativo"] = True
            return nc

        def _achar_alvo_sob_mouse(sx, sy, raio_linha=9.0):
            """
            Retorna (cota, 'p1' | 'p2' | 'texto' | 'linha') sob o cursor.
            Prioriza as pontas (grips) para esticar/encolher, depois o texto e a linha!
            """
            h_txt_w = float(dim_est.get("h_txt", 10.0))
            arred = bool(var_arredondar.get())
            sc = cam["scale"]
            vis_m = _cotas_do_modo_atual()

            # 1) Pontas da cota (p1 / p2) para redimensionar comprimento
            if not estado["modo_ocultar"]:
                melhor_p = None
                melhor_pa = None
                melhor_dp = 9.0
                for c in vis_m:
                    if not c.get("ativo", True):
                        continue
                    p1a, p2a, _nx, _ny = _pontos_linha_cota_mundo(c)
                    s1 = _w2s(p1a[0], p1a[1])
                    s2 = _w2s(p2a[0], p2a[1])
                    d1 = math.hypot(sx - s1[0], sy - s1[1])
                    if d1 < melhor_dp:
                        melhor_dp = d1
                        melhor_p = c
                        melhor_pa = "p1"
                    d2 = math.hypot(sx - s2[0], sy - s2[1])
                    if d2 < melhor_dp:
                        melhor_dp = d2
                        melhor_p = c
                        melhor_pa = "p2"
                if melhor_p is not None:
                    return melhor_p, melhor_pa

            # 2) Numero/texto da cota
            melhor_t = None
            melhor_dt = 1e9
            for c in vis_m:
                if (not c.get("ativo", True)) and (not estado["modo_ocultar"]):
                    continue
                tx_w, ty_w, ang_t = _centro_texto_cota_mundo(c)
                ts_x, ts_y = _w2s(tx_w, ty_w)
                txt = c["txt_arred"] if arred else c["txt_exato"]
                w_txt_w, _ = medir_texto_tqs(txt, h_txt_w)
                rx = max(12.0, 0.58 * w_txt_w * sc)
                ry = max(9.0, 0.65 * h_txt_w * sc)
                rad = math.radians(ang_t)
                dx_s, dy_s = sx - ts_x, -(sy - ts_y)
                lx = dx_s * math.cos(rad) + dy_s * math.sin(rad)
                ly = -dx_s * math.sin(rad) + dy_s * math.cos(rad)
                if abs(lx) <= rx and abs(ly) <= ry:
                    d = math.hypot(lx, ly)
                    if d < melhor_dt:
                        melhor_dt = d
                        melhor_t = c
            if melhor_t is not None:
                return melhor_t, "texto"

            # 3) Linha principal da cota
            melhor = None
            melhor_d = raio_linha
            for c in vis_m:
                if (not c.get("ativo", True)) and (not estado["modo_ocultar"]):
                    continue
                p1a, p2a, _nx, _ny = _pontos_linha_cota_mundo(c)
                sa = _w2s(p1a[0], p1a[1])
                sb = _w2s(p2a[0], p2a[1])
                d = _dist_ponto_seg(sx, sy, sa[0], sa[1], sb[0], sb[1])
                if d < melhor_d:
                    melhor_d = d
                    melhor = c
            if melhor is not None:
                return melhor, "linha"
            return None, None

        def _precisa_seta_cota(c, ax, ay, bx, by, mx_w, my_w):
            """
            Retorna True quando o numero foi arrastado longe da linha de cota
            (fora da faixa normal) e deve gerar a seta oficial do TQS (DimNote).
            """
            if not c.get("txt_movido", False):
                return False
            h_txt_w = float(dim_est.get("h_txt", 10.0))
            dist_seg = _dist_ponto_seg(mx_w, my_w, ax, ay, bx, by)
            return dist_seg >= max(15.5, h_txt_w * 1.55)

        def _detectar_sobreposicoes(visiveis):
            """
            Detecta sobreposicoes nas cotas ativas do preview:
              - numero de cota x numero de cota
              - numero de cota x texto da forma / cota existente
              - numero de cota x pilar
              - numero de cota x viga
              - linha de cota x pilar
              - numero de cota x linha de outra cota
            Agrupa ocorrencias proximas em circulos limpos [(cx, cy, raio), ...].
            """
            h_txt_w = float(dim_est.get("h_txt", 10.0))
            arred = bool(var_arredondar.get())
            cats_on = set()
            if var_flt_pilares.get():
                cats_on.add("P")
            if var_flt_vigas.get():
                cats_on.add("V")
            if var_flt_lajes.get():
                cats_on.add("L")
            if var_flt_cortes.get():
                cats_on.add("O")
            check_exist = bool(var_flt_exist.get())

            itens = []
            for c in visiveis:
                if not c.get("ativo", True):
                    continue
                p1a, p2a, _nx, _ny = _pontos_linha_cota_mundo(c)
                ax, ay = p1a
                bx, by = p2a
                if math.hypot(bx - ax, by - ay) < 1e-4:
                    continue
                mx_w, my_w, ang_txt = _centro_texto_cota_mundo(c)
                txt = c["txt_arred"] if arred else c["txt_exato"]
                w_txt, _ = medir_texto_tqs(txt, h_txt_w)
                w_txt = max(0.5 * h_txt_w, w_txt)
                obb = _criar_obb(mx_w, my_w, 0.48 * w_txt, 0.46 * h_txt_w, ang_txt)
                saabb = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
                itens.append((c, ax, ay, bx, by, saabb, mx_w, my_w, obb))

            pontos_col = []
            n_it = len(itens)
            chk_cota = bool(var_sob_cota.get())
            chk_texto = bool(var_sob_texto.get())
            chk_pilar = bool(var_sob_pilar.get())
            chk_viga = bool(var_sob_viga.get())
            chk_ln_pilar = bool(var_sob_ln_pilar.get())

            # 1) Texto x Texto de cota e Texto x Linha de outra cota
            if chk_cota:
                for i in range(n_it):
                    _ci, _ax1, _ay1, _bx1, _by1, _sa1, mx1, my1, obb1 = itens[i]
                    for j in range(i + 1, n_it):
                        _cj, ax2, ay2, bx2, by2, sa2, mx2, my2, obb2 = itens[j]
                        if _obb_colide_obb(obb1, obb2):
                            pontos_col.append((0.5 * (mx1 + mx2), 0.5 * (my1 + my2)))
                    for j in range(n_it):
                        if i == j:
                            continue
                        _cj, ax2, ay2, bx2, by2, sa2, _mx2, _my2, _obb2 = itens[j]
                        if _seg_colide_obb(ax2, ay2, bx2, by2, sa2, obb1):
                            pontos_col.append((mx1, my1))
                            break

            # 2) Texto x Textos da forma / Cotas existentes / Pilares / Vigas + Linha x Pilares
            lista_tx_sob = _lista_textos_interativos()
            if lista_tx_sob:
                usando_sim_sob = (lista_tx_sob is org_itens)
                textos_col_cur = [(_org_obb(x, folga=0.0), x["cat"]) for x in lista_tx_sob]
                for _obb_ex, _cat_ex in textos_bg_extras_col:
                    if (not usando_sim_sob) or (_cat_ex == "O"):
                        textos_col_cur.append((_obb_ex, _cat_ex))
            else:
                textos_col_cur = textos_col
            for _ci, ax, ay, bx, by, saabb, mx, my, obb in itens:
                bateu_txt = False
                if chk_texto and cats_on:
                    for tobb, tcat in textos_col_cur:
                        if tcat in cats_on and _obb_colide_obb(obb, tobb):
                            pontos_col.append((mx, my))
                            bateu_txt = True
                            break
                if chk_texto and (not bateu_txt) and check_exist:
                    for eobb in exist_txt_col:
                        if _obb_colide_obb(obb, eobb):
                            pontos_col.append((mx, my))
                            bateu_txt = True
                            break
                if chk_pilar and (not bateu_txt):
                    for pts, paabb, _pcx, _pcy in pilares_col:
                        if _poly_colide_obb(pts, paabb, obb):
                            pontos_col.append((mx, my))
                            bateu_txt = True
                            break
                if chk_viga and (not bateu_txt):
                    for vx1, vy1, vx2, vy2, vaabb in vigas_col:
                        if _seg_colide_obb(vx1, vy1, vx2, vy2, vaabb, obb):
                            pontos_col.append((mx, my))
                            break
                # Linha de cota atravessando pilar
                if chk_ln_pilar:
                    for pts, paabb, pcx, pcy in pilares_col:
                        if _seg_colide_poly(ax, ay, bx, by, saabb, pts, paabb):
                            pontos_col.append((pcx, pcy))

            # Agrupa pontos proximos para nao empilhar circulos no mesmo lugar
            raio_agrup = max(26.0, h_txt_w * 2.6)
            raio_base = max(18.0, h_txt_w * 1.9)
            grupos = []
            for px, py in pontos_col:
                enc = False
                for g in grupos:
                    if math.hypot(px - g[0], py - g[1]) <= raio_agrup:
                        n_g = g[3] + 1
                        g[0] = (g[0] * g[3] + px) / n_g
                        g[1] = (g[1] * g[3] + py) / n_g
                        g[2] = min(raio_base * 1.85, max(g[2], math.hypot(px - g[0], py - g[1]) + h_txt_w * 1.1))
                        g[3] = n_g
                        enc = True
                        break
                if not enc:
                    grupos.append([px, py, raio_base, 1])
            return [(g[0], g[1], g[2]) for g in grupos]

        undo_stack = []

        def _ferramenta_texto_ativa():
            """Retorna ferramenta de edicao de texto ativa ('mover'|'mover_um'|'trocar_lado'|'empilhar'|'resetar') ou None."""
            if estado["modo"] == "inverter_organizar":
                return inv_org["ferramenta"]
            return estado["ferramenta_texto_cota"]

        def _ferramenta_ativa():
            """Retorna ferramenta de criacao ativa ('caneta'|'retangulo'|'linha'|'linha_livre'|'laje') ou None."""
            if estado["modo_ocultar"] or estado["modo_mover_texto"]:
                return None
            m = estado["modo"]
            if m == "perimetro":
                f = estado["ferramenta_area"]
                if f == "caneta":
                    return "caneta"
                if f == "desenhar":
                    return "retangulo"
                return None
            if m == "interno_manual":
                f = estado["ferramenta_int"]
                return f if f in ("linha_livre", "laje") else None
            if m == "perimetro_auto":
                return "caneta" if estado["ferramenta_extra"] == "circular" else None
            if m == "interno":
                f = estado["ferramenta_extra"]
                return f if f in ("linha_livre", "laje") else None
            if m == "completo":
                f = estado["ferramenta_extra"]
                if f == "circular":
                    return "caneta"
                return f if f in ("linha_livre", "laje") else None
            return None

        def _garantir_sim_inv_org():
            """Organizar V2 ja vem pre-calculado em memoria (< 90 ms); apenas atualiza a tela."""
            _atualizar_toolbar_area()
            _redesenhar()

        def _org_obb(it, folga=1.0):
            wt, _ = medir_texto_tqs(it["txt"], it["h"])
            wt = max(it["h"] * 0.5, wt)
            rad = math.radians(it["ang"])
            ux, uy = math.cos(rad), math.sin(rad)
            vx, vy = -uy, ux
            cx = it["x"] + 0.5 * wt * ux + 0.5 * it["h"] * vx
            cy = it["y"] + 0.5 * wt * uy + 0.5 * it["h"] * vy
            return _criar_obb(cx, cy, 0.5 * wt + folga, 0.5 * it["h"] + folga, it["ang"])

        def _org_cats_ativas():
            cats_on = set()
            if var_flt_pilares.get():
                cats_on.add("P")
            if var_flt_vigas.get():
                cats_on.add("V")
            if var_flt_lajes.get():
                cats_on.add("L")
            if var_flt_cortes.get():
                cats_on.add("O")
            return cats_on

        def _lista_textos_interativos(mostrar_sim=None):
            if mostrar_sim is None:
                mostrar_sim = (
                    estado["modo"] == "inverter_organizar"
                    or (estado["modo"] == "completo" and bool(var_comp_inv.get()))
                )
            if mostrar_sim and org_itens:
                return org_itens
            return orig_text_itens

        def _achar_item_org_sob_mouse(sx, sy, lista=None):
            cats_on = _org_cats_ativas()
            wx, wy = _s2w(sx, sy)
            tol_w = max(2.0, 6.0 / max(0.02, cam["scale"]))
            melhor = None
            melhor_d = 1e9
            for it in (lista if lista is not None else _lista_textos_interativos()):
                if it["cat"] not in cats_on:
                    continue
                obb = _org_obb(it, folga=tol_w)
                cx, cy, hx, hy, ux, uy, aabb = obb
                if wx < aabb[0] or wx > aabb[2] or wy < aabb[1] or wy > aabb[3]:
                    continue
                dx, dy = wx - cx, wy - cy
                lx = dx * ux + dy * uy
                ly = -dx * uy + dy * ux
                if abs(lx) <= hx and abs(ly) <= hy:
                    d = math.hypot(lx, ly)
                    if d < melhor_d:
                        melhor_d = d
                        melhor = it
            return melhor

        def _grupo_org_item(it, apenas_um=False, lista=None):
            if it is None:
                return []
            if apenas_um or not it.get("grupo"):
                return [it]
            grp = it["grupo"]
            alvo_l = lista if lista is not None else _lista_textos_interativos()
            return [x for x in alvo_l if x.get("grupo") == grp]

        def _achar_ponta_seta_sob_mouse(sx, sy, lista=None):
            """Retorna o item cuja ponta da seta (seta_alvo) esta sob o cursor (<= 13 px)."""
            cats_on = _org_cats_ativas()
            melhor = None
            melhor_d = 13.5
            for it in (lista if lista is not None else _lista_textos_interativos()):
                if it["cat"] not in cats_on:
                    continue
                sa = it.get("seta_alvo")
                if not (isinstance(sa, (list, tuple)) and len(sa) == 2):
                    continue
                ax_s, ay_s = _w2s(sa[0], sa[1])
                d = math.hypot(sx - ax_s, sy - ay_s)
                if d < melhor_d:
                    melhor_d = d
                    melhor = it
            return melhor

        def _snappar_ponta_seta_mundo(wx, wy):
            """Snappa a ponta da seta ao pilar mais proximo (ou face de viga) para trocar o pilar alvo."""
            sc_cur = max(0.02, cam["scale"])
            tol_p = max(20.0, 14.0 / sc_cur)
            melhor_p = None
            melhor_dp = tol_p
            for pts, paabb, pcx, pcy in pilares_col:
                # Se cursor esta dentro da AABB do pilar (com pequena folga), gruda imediatamente
                if (paabb[0] - 6.0 <= wx <= paabb[2] + 6.0 and paabb[1] - 6.0 <= wy <= paabb[3] + 6.0):
                    return round(pcx, 2), round(pcy, 2), pts
                d = math.hypot(wx - pcx, wy - pcy)
                if d < melhor_dp:
                    melhor_dp = d
                    melhor_p = (pcx, pcy, pts)
            if melhor_p is not None:
                return round(melhor_p[0], 2), round(melhor_p[1], 2), melhor_p[2]

            tol_v = max(10.0, 9.0 / sc_cur)
            melhor_v = None
            melhor_dv = tol_v
            for vx1, vy1, vx2, vy2, vaabb in vigas_col:
                if wx < vaabb[0] - tol_v or wx > vaabb[2] + tol_v or wy < vaabb[1] - tol_v or wy > vaabb[3] + tol_v:
                    continue
                dxv, dyv = vx2 - vx1, vy2 - vy1
                l2 = dxv * dxv + dyv * dyv
                t = max(0.0, min(1.0, ((wx - vx1) * dxv + (wy - vy1) * dyv) / l2)) if l2 > 1e-9 else 0.0
                qx, qy = vx1 + t * dxv, vy1 + t * dyv
                d = math.hypot(wx - qx, wy - qy)
                if d < melhor_dv:
                    melhor_dv = d
                    melhor_v = (qx, qy)
            if melhor_v is not None:
                return round(melhor_v[0], 2), round(melhor_v[1], 2), None
            return round(wx, 2), round(wy, 2), None

        def _snap_org_grupo(grp):
            return [
                (
                    x, x["x"], x["y"], x["ang"], bool(x.get("alterado", False)),
                    list(x["seta_alvo"]) if isinstance(x.get("seta_alvo"), (list, tuple)) else None,
                    bool(x.get("empilhado", False)),
                    bool(x.get("seta_manual", False)),
                )
                for x in grp
            ]

        def _org_trocar_lado_viga(it):
            grp = _grupo_org_item(it, apenas_um=False)
            vf = None
            for x in grp:
                if isinstance(x.get("viga_info"), dict):
                    vf = x["viga_info"]
                    break
            if vf is None:
                lbl_hint.configure(text="Trocar lado funciona em textos de viga (Nome / Seção / INVERTIDA)")
                return
            undo_stack.append({"tipo": "org_snap", "itens": _snap_org_grupo(grp)})
            ux, uy = vf["ux"], vf["uy"]
            nx, ny = vf["nx"], vf["ny"]
            v_c = vf["v_center"]
            for x in grp:
                obb = _org_obb(x, folga=0.0)
                v_mid = obb[0] * nx + obb[1] * ny
                lado_at = 1.0 if v_mid >= v_c else -1.0
                lado_nv = -lado_at
                v_borda = vf["v_face"] if lado_nv == vf["lado_orig"] else vf["v_oposta"]
                dist_extra = max(4.5, abs(v_mid - (vf["v_face"] if lado_at == vf["lado_orig"] else vf["v_oposta"])) - 0.5 * x["h"])
                u_cur = x["x"] * ux + x["y"] * uy
                v_base = (v_borda + dist_extra) if lado_nv > 0 else (v_borda - dist_extra - x["h"])
                x["x"] = round(u_cur * ux + v_base * nx, 2)
                x["y"] = round(u_cur * uy + v_base * ny, 2)
                x["ang"] = vf["ang"]
                x["alterado"] = True
                x["seta_alvo"] = None
            _redesenhar()

        def _org_alternar_linhas_viga(it):
            grp = _grupo_org_item(it, apenas_um=False)
            if len(grp) < 2:
                lbl_hint.configure(text="1 / 2 linhas requer um bloco de viga com 2 ou mais textos (ex.: 15/80 + INVERTIDA)")
                return
            vf = None
            for x in grp:
                if isinstance(x.get("viga_info"), dict):
                    vf = x["viga_info"]
                    break
            if vf is None:
                lbl_hint.configure(text="1 / 2 linhas funciona em blocos de viga")
                return
            undo_stack.append({"tipo": "org_snap", "itens": _snap_org_grupo(grp)})
            ordem_p = {"viga_nome": 0, "viga_sec": 1, "viga_inv": 2}
            grp_ord = sorted(grp, key=lambda x: (ordem_p.get(x.get("papel", ""), 3), x["id"]))
            novo_emp = not any(x.get("empilhado", False) for x in grp_ord)
            ux, uy = vf["ux"], vf["uy"]
            nx, ny = vf["nx"], vf["ny"]
            v_c = vf["v_center"]
            obb0 = _org_obb(grp_ord[0], folga=0.0)
            lado = 1.0 if (obb0[0] * nx + obb0[1] * ny) >= v_c else -1.0
            v_borda = vf["v_face"] if lado == vf["lado_orig"] else vf["v_oposta"]
            u_start = min(x["x"] * ux + x["y"] * uy for x in grp_ord)
            folga_v = 4.5

            if not novo_emp:
                cur_u = u_start
                for x in grp_ord:
                    wt_i, _ = medir_texto_tqs(x["txt"], x["h"])
                    v_base = (v_borda + folga_v) if lado > 0 else (v_borda - folga_v - x["h"])
                    x["x"] = round(cur_u * ux + v_base * nx, 2)
                    x["y"] = round(cur_u * uy + v_base * ny, 2)
                    x["ang"] = vf["ang"]
                    x["alterado"] = True
                    x["empilhado"] = False
                    x["seta_alvo"] = None
                    cur_u += wt_i + max(8.0, x["h"] * 0.75)
            else:
                invs = [x for x in grp_ord if x.get("papel") == "viga_inv"]
                outros = [x for x in grp_ord if x.get("papel") != "viga_inv"]
                linhas = (outros, invs) if (invs and outros) else ([grp_ord[0]], grp_ord[1:])
                h1 = max(x["h"] for x in linhas[0])
                gap_l = 5.0
                for idx_l, lin in enumerate(linhas):
                    cur_u = u_start
                    for x in lin:
                        wt_i, _ = medir_texto_tqs(x["txt"], x["h"])
                        if lado > 0:
                            v_base = v_borda + folga_v + (0.0 if idx_l == 0 else (h1 + gap_l))
                        else:
                            v_base = v_borda - folga_v - x["h"] - (0.0 if idx_l == 0 else (h1 + gap_l))
                        x["x"] = round(cur_u * ux + v_base * nx, 2)
                        x["y"] = round(cur_u * uy + v_base * ny, 2)
                        x["ang"] = vf["ang"]
                        x["alterado"] = True
                        x["empilhado"] = True
                        x["seta_alvo"] = None
                        cur_u += wt_i + max(7.0, x["h"] * 0.70)
            _redesenhar()

        def _org_resetar_item(it):
            grp = _grupo_org_item(it, apenas_um=False)
            undo_stack.append({"tipo": "org_snap", "itens": _snap_org_grupo(grp)})
            for x in grp:
                x["x"] = x["x_orig"]
                x["y"] = x["y_orig"]
                x["ang"] = x["ang_orig"]
                x["alterado"] = bool(x.get("novo", False))
                x["seta_alvo"] = None
                x["seta_manual"] = False
                x["empilhado"] = False
            _redesenhar()

        def _detectar_sobreposicoes_org():
            """Detecta colisoes especificas do modo Inverter e Organizar respeitando cada filtro."""
            cats_on = _org_cats_ativas()
            chk_txt = bool(var_org_sob_txt.get())
            chk_pil = bool(var_org_sob_pilar.get())
            chk_vl_vig = bool(var_org_sob_vl_viga.get())
            chk_p_vig = bool(var_org_sob_p_viga.get())
            chk_corte = bool(var_org_sob_corte.get()) and bool(var_flt_cortes.get())
            chk_cota = bool(var_org_sob_cota.get()) and bool(var_flt_exist.get())

            vis_it = [it for it in org_itens if it["cat"] in cats_on]
            obbs = [_org_obb(it, folga=0.6) for it in vis_it]
            obbs_justo = [_org_obb(it, folga=0.0) for it in vis_it]
            pontos_col = []
            n_v = len(vis_it)

            # 1) Texto x Texto (usa OBB justa dentro do mesmo bloco TQS para evitar falso positivo em linhas empilhadas)
            if chk_txt:
                for i in range(n_v):
                    gi = vis_it[i].get("grupo")
                    for j in range(i + 1, n_v):
                        mesmo_grp = bool(gi and gi == vis_it[j].get("grupo"))
                        colidiu = _obb_colide_obb(obbs_justo[i], obbs_justo[j]) if mesmo_grp else _obb_colide_obb(obbs[i], obbs[j])
                        if colidiu:
                            pontos_col.append((0.5 * (obbs[i][0] + obbs[j][0]), 0.5 * (obbs[i][1] + obbs[j][1])))

            # 2) Texto x Pilar (hachura), Viga/Laje x Linha Viga, Pilar x Linha Viga, Corte e Cota existente
            for i, it in enumerate(vis_it):
                o = obbs[i]
                cat_i = it.get("cat", "O")
                bateu = False
                if chk_pil:
                    for pts, paabb, _pcx, _pcy in pilares_col:
                        if _poly_colide_obb(pts, paabb, o):
                            pontos_col.append((o[0], o[1]))
                            bateu = True
                            break
                if not bateu:
                    testar_viga = (chk_p_vig if cat_i == "P" else chk_vl_vig)
                    if testar_viga:
                        for vx1, vy1, vx2, vy2, vaabb in vigas_col:
                            if _seg_colide_obb(vx1, vy1, vx2, vy2, vaabb, o):
                                pontos_col.append((o[0], o[1]))
                                bateu = True
                                break
                if not bateu and chk_corte and cortes_col:
                    for cx1, cy1, cx2, cy2, caabb in cortes_col:
                        if _seg_colide_obb(cx1, cy1, cx2, cy2, caabb, o):
                            pontos_col.append((o[0], o[1]))
                            bateu = True
                            break
                if not bateu and chk_cota and exist_txt_col:
                    for eobb in exist_txt_col:
                        if _obb_colide_obb(o, eobb):
                            pontos_col.append((o[0], o[1]))
                            break

            grupos = []
            for px, py in pontos_col:
                enc = False
                for g in grupos:
                    if math.hypot(px - g[0], py - g[1]) <= 28.0:
                        ng = g[3] + 1
                        g[0] = (g[0] * g[3] + px) / ng
                        g[1] = (g[1] * g[3] + py) / ng
                        g[2] = min(38.0, max(g[2], math.hypot(px - g[0], py - g[1]) + 12.0))
                        g[3] = ng
                        enc = True
                        break
                if not enc:
                    grupos.append([px, py, 20.0, 1])
            return [(g[0], g[1], g[2]) for g in grupos]

        def _set_ferr_org(f_nm):
            inv_org["ferramenta"] = f_nm
            _atualizar_toolbar_area()
            _redesenhar()

        def _toggle_ver_antes():
            inv_org["lado_a_lado"] = False
            inv_org["ver_antes"] = not inv_org["ver_antes"]
            _atualizar_toolbar_area()
            root.update_idletasks()
            _enquadrar()
            _redesenhar()

        def _toggle_lado_a_lado():
            inv_org["lado_a_lado"] = not inv_org["lado_a_lado"]
            if inv_org["lado_a_lado"]:
                inv_org["ver_antes"] = False
            _atualizar_toolbar_area()
            root.update_idletasks()
            _enquadrar()
            _redesenhar()

        def _formatar_ang_curto(ang_deg):
            a = float(ang_deg) % 180.0
            if abs(a - round(a)) < 0.05:
                return "%d°" % (int(round(a)) % 180)
            return "%.1f°" % a

        def _cancelar_ang2p_e_2c(cancelar_2c=True):
            mudou = False
            if cam["ang2p_fase"] != 0 or cam["ang2p_p0"] is not None or cam["ang2p_p1_cur"] is not None:
                cam["ang2p_fase"] = 0
                cam["ang2p_p0"] = None
                cam["ang2p_p1_cur"] = None
                mudou = True
            if cancelar_2c and cam["livre_dois_cliques"]:
                cam["livre_dois_cliques"] = False
                cam["livre_ativo"] = False
                cam["livre_cota0"] = None
                cam["livre_cota1"] = None
                cam["livre_guia"] = None
                cam["livre_eixo_guia"] = None
                mudou = True
            return mudou

        def _iniciar_pick_angulo_2p():
            cam["livre_ativo"] = False
            cam["livre_dois_cliques"] = False
            cam["livre_cota0"] = None
            cam["livre_cota1"] = None
            cam["livre_guia"] = None
            cam["livre_eixo_guia"] = None
            cam["ang2p_fase"] = 1
            cam["ang2p_p0"] = None
            cam["ang2p_p1_cur"] = None
            _atualizar_toolbar_area()
            _redesenhar()

        def _aplicar_trava_direcao_livre(w0x, w0y, sx_w, sy_w, shift_pressed=False):
            """Aplica trava Ortogonal (0/90) ou Alinhar por 2 pontos (theta / theta+90) na Linha livre."""
            dir_m = var_livre_dir.get()
            if dir_m == "orto" or (dir_m == "livre" and shift_pressed):
                axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 90.0))
                cor_g = "#22c55e"
                pref = "Orto "
            elif dir_m == "angulo2p" and cam["livre_ang_ref"] is not None:
                a0 = float(cam["livre_ang_ref"]) % 180.0
                a1 = (a0 + 90.0) % 180.0
                r0 = math.radians(a0)
                axes = ((math.cos(r0), math.sin(r0), a0), (-math.sin(r0), math.cos(r0), a1))
                cor_g = "#f59e0b"
                pref = "∠ "
            else:
                return (sx_w, sy_w), None

            dx = sx_w - w0x
            dy = sy_w - w0y
            p0 = dx * axes[0][0] + dy * axes[0][1]
            p1 = dx * axes[1][0] + dy * axes[1][1]
            if abs(p0) >= abs(p1):
                ux, uy, ang_ax = axes[0]
                proj = p0
            else:
                ux, uy, ang_ax = axes[1]
                proj = p1
            w1x = round(w0x + proj * ux, 2)
            w1y = round(w0y + proj * uy, 2)
            rot_g = "%s%s" % (pref, _formatar_ang_curto(ang_ax))
            return (w1x, w1y), (ux, uy, rot_g, cor_g)

        def _atualizar_rotulo_btn_livre():
            if cam["ang2p_fase"] in (1, 2):
                rot_b = "⌖ 2 pontos..."
            elif var_livre_dir.get() == "orto":
                rot_b = "╱ Linha · Orto"
            elif var_livre_dir.get() == "angulo2p" and cam["livre_ang_ref"] is not None:
                rot_b = "╱ Linha · %s" % _formatar_ang_curto(cam["livre_ang_ref"])
            else:
                rot_b = "╱ Linha livre"
            btn_int_livre.configure(text=rot_b)
            btn_ext_livre.configure(text=rot_b)

        def _atualizar_toolbar_area():
            _atualizar_conteudo_sobrep_drop()
            if estado["modo"] not in ("interno_manual", "interno", "completo"):
                _fechar_livre_drop()
            area_bar.pack_forget()
            int_bar.pack_forget()
            extra_bar.pack_forget()
            org_bar.pack_forget()
            btn_circular_auto.pack_forget()
            btn_ver_antes.pack_forget()
            btn_lado_a_lado.pack_forget()
            btn_ext_circ.pack_forget()
            ext_livre_grp.pack_forget()
            btn_ext_laje.pack_forget()
            lbl_extra_tit.pack_forget()
            extra_sep_txt.pack_forget()
            lbl_extra_txt.pack_forget()
            btn_ext_mover_um.pack_forget()
            btn_ext_linhas.pack_forget()

            oc = bool(estado["modo_ocultar"])
            f_at = _ferramenta_ativa()
            m = estado["modo"]

            def _estilizar_btn(btn, ativo):
                btn.configure(
                    bg=C_ACCENT if ativo else C_WHITE,
                    fg=C_WHITE if ativo else C_MUTED,
                    activebackground=C_ACCENT_DARK if ativo else C_CARD_HOVER,
                    activeforeground=C_WHITE if ativo else C_ACCENT,
                    highlightbackground=C_ACCENT if ativo else C_BORDER,
                )

            def _estilizar_split(grp, btn, sep, btn_d, ativo):
                bg_s = C_ACCENT if ativo else C_WHITE
                fg_s = C_WHITE if ativo else C_MUTED
                act_bg = C_ACCENT_DARK if ativo else C_CARD_HOVER
                act_fg = C_WHITE if ativo else C_ACCENT
                sep_c = "#60a5fa" if ativo else C_BORDER
                grp.configure(bg=bg_s, highlightbackground=C_ACCENT if ativo else C_BORDER)
                sep.configure(bg=sep_c)
                btn.configure(bg=bg_s, fg=fg_s, activebackground=act_bg, activeforeground=act_fg)
                btn_d.configure(bg=bg_s, fg=fg_s, activebackground=act_bg, activeforeground=act_fg)

            mostrar_split = (m == "inverter_organizar" and inv_org["estado"] == "pronto" and bool(inv_org["lado_a_lado"]))
            if mostrar_split:
                if not split_sep.winfo_ismapped():
                    split_sep.pack(side="left", fill="y")
                if not canvas_depois.winfo_ismapped():
                    canvas_depois.pack(side="left", fill="both", expand=True)
                flt_card.lift()
            else:
                if split_sep.winfo_ismapped():
                    split_sep.pack_forget()
                if canvas_depois.winfo_ismapped():
                    canvas_depois.pack_forget()

            # Modo Inverter e Organizar V2: ferramentas interativas + Lado a lado + Sobreposicao + Desfazer
            if m == "inverter_organizar":
                btn_ocultar_mode.pack_forget()
                btn_mover_txt_cota.pack_forget()
                if inv_org["ver_antes"] or not estado["achar_sobrep"]:
                    btn_resolver_sobrep.pack_forget()
                if not btn_undo_prev.winfo_ismapped():
                    btn_undo_prev.pack(side="right", padx=(0, 5))
                if not btn_restaurar.winfo_ismapped():
                    btn_restaurar.pack(side="right", padx=(0, 5))
                if not sobrep_grp.winfo_ismapped():
                    sobrep_grp.pack(side="right", padx=(0, 5))
                if inv_org["estado"] == "pronto":
                    btn_ver_antes.pack(side="right", padx=(0, 5))
                    btn_lado_a_lado.pack(side="right", padx=(0, 5))
                    va = bool(inv_org["ver_antes"])
                    ll = bool(inv_org["lado_a_lado"])
                    btn_ver_antes.configure(
                        text="⇄ Ver Depois" if va else "⇄ Ver Antes",
                        bg=C_ACCENT if va else C_WHITE,
                        fg=C_WHITE if va else C_ACCENT,
                        highlightbackground=C_ACCENT if va else "#93c5fd",
                    )
                    _estilizar_btn(btn_lado_a_lado, ll)
                    if not va:
                        org_bar.pack(fill="x", pady=(0, 6), before=prev_frame)
                        fo = inv_org["ferramenta"]
                        _estilizar_btn(btn_org_mover, fo == "mover")
                        _estilizar_btn(btn_org_mover_um, fo == "mover_um")
                        _estilizar_btn(btn_org_lado, fo == "trocar_lado")
                        _estilizar_btn(btn_org_linhas, fo == "empilhar")
                        _estilizar_btn(btn_org_reset, fo == "resetar")

                if inv_org["estado"] == "erro":
                    lbl_hint.configure(text="Aviso: %s" % inv_org["erro"])
                elif inv_org["ver_antes"]:
                    lbl_hint.configure(text="Visualizando ANTES (original)  •  Clique em '⇄ Ver Depois' ou '◫ Lado a lado'")
                elif inv_org["ferramenta"] == "mover_um":
                    lbl_hint.configure(text="Mover 1 texto: arraste apenas o texto clicado (ex.: só V901 ou só INVERTIDA) para aproximar e organizar  •  Ctrl+Z: desfazer")
                elif inv_org["ferramenta"] == "trocar_lado":
                    lbl_hint.configure(text="Trocar lado: clique num texto de viga para espelhar para a face oposta  •  Ctrl+Z: desfazer")
                elif inv_org["ferramenta"] == "empilhar":
                    lbl_hint.configure(text="1 / 2 linhas: clique num bloco de viga para empilhar ou juntar em 1 linha  •  Ctrl+Z: desfazer")
                elif inv_org["ferramenta"] == "resetar":
                    lbl_hint.configure(text="Resetar item: clique num texto para voltar à posição original do TQS  •  Ctrl+Z: desfazer")
                else:
                    lbl_hint.configure(
                        text="Mover bloco: arraste o bloco inteiro (use '☝ Mover 1 texto' ou Shift para mexer só 1)  •  Botão direito: mover planta"
                    )
                canvas.configure(cursor="crosshair")
                canvas_depois.configure(cursor="crosshair")
                return

            # Garante botoes de cotagem visiveis nos demais modos
            if not btn_undo_prev.winfo_ismapped():
                btn_undo_prev.pack(side="right", padx=(0, 5))
            if not btn_restaurar.winfo_ismapped():
                btn_restaurar.pack(side="right", padx=(0, 5))
            if not btn_ocultar_mode.winfo_ismapped():
                btn_ocultar_mode.pack(side="right", padx=(0, 5))
            if not btn_mover_txt_cota.winfo_ismapped():
                btn_mover_txt_cota.pack(side="right", padx=(0, 5))
            if not sobrep_grp.winfo_ismapped():
                sobrep_grp.pack(side="right", padx=(0, 5))

            mv_tx = bool(estado["modo_mover_texto"])
            ft_c = estado["ferramenta_texto_cota"]
            btn_ocultar_mode.configure(
                bg="#dc2626" if oc else C_WHITE,
                fg=C_WHITE if oc else C_MUTED,
                highlightbackground="#dc2626" if oc else C_BORDER,
            )
            _estilizar_btn(btn_mover_txt_cota, ft_c == "mover")

            if m == "perimetro_auto":
                btn_circular_auto.pack(side="right", padx=(0, 5))
                _estilizar_btn(btn_circular_auto, f_at == "caneta")
                if ft_c in ("mover", "mover_um") and bool(_lista_textos_interativos()):
                    extra_bar.pack(fill="x", pady=(0, 6), before=prev_frame)
                    lbl_extra_txt.pack(side="left", padx=(0, 6))
                    btn_ext_mover_um.pack(side="left", padx=(0, 4))
                    _estilizar_btn(btn_ext_mover_um, ft_c == "mover_um")
            elif m == "perimetro":
                area_bar.pack(fill="x", pady=(0, 6), before=prev_frame)
                _estilizar_btn(btn_tool_caneta, f_at == "caneta")
                _estilizar_btn(btn_tool_des, f_at == "retangulo")
                _estilizar_btn(btn_tool_adj, (not oc) and (not mv_tx) and (f_at is None))
            elif m == "interno_manual":
                int_bar.pack(fill="x", pady=(0, 6), before=prev_frame)
                _atualizar_rotulo_btn_livre()
                _estilizar_split(int_livre_grp, btn_int_livre, int_livre_sep, btn_int_livre_drop, f_at == "linha_livre")
                _estilizar_btn(btn_int_laje, f_at == "laje")
                _estilizar_btn(btn_int_adj, (not oc) and (not mv_tx) and (f_at is None))
            elif m in ("interno", "completo"):
                tem_ext_c = (m == "completo" and bool(var_comp_ext.get()))
                tem_int_c = (m == "interno") or (m == "completo" and bool(var_comp_int.get()))
                tem_txt_comp = (m == "completo") and bool(_lista_textos_interativos())
                tem_txt_int = (m == "interno") and (ft_c in ("mover", "mover_um")) and bool(_lista_textos_interativos())
                if tem_ext_c or tem_int_c or tem_txt_comp or tem_txt_int:
                    extra_bar.pack(fill="x", pady=(0, 6), before=prev_frame)
                    if tem_ext_c or tem_int_c:
                        lbl_extra_tit.pack(side="left", padx=(0, 6))
                    if tem_ext_c:
                        btn_ext_circ.pack(side="left", padx=(0, 4))
                        _estilizar_btn(btn_ext_circ, f_at == "caneta")
                    if tem_int_c:
                        _atualizar_rotulo_btn_livre()
                        ext_livre_grp.pack(side="left", padx=(0, 4))
                        btn_ext_laje.pack(side="left", padx=(0, 4))
                        _estilizar_split(ext_livre_grp, btn_ext_livre, ext_livre_sep, btn_ext_livre_drop, f_at == "linha_livre")
                        _estilizar_btn(btn_ext_laje, f_at == "laje")
                    if tem_txt_comp or tem_txt_int:
                        if tem_ext_c or tem_int_c:
                            extra_sep_txt.pack(side="left", fill="y", padx=(6, 8), pady=2)
                        lbl_extra_txt.pack(side="left", padx=(0, 6))
                        btn_ext_mover_um.pack(side="left", padx=(0, 4))
                        _estilizar_btn(btn_ext_mover_um, ft_c == "mover_um")
                        if tem_txt_comp:
                            btn_ext_linhas.pack(side="left", padx=(0, 4))
                            _estilizar_btn(btn_ext_linhas, ft_c == "empilhar")

            if ft_c == "mover_um":
                lbl_hint.configure(
                    text="Mover 1 texto ativo: arraste apenas o texto clicado (ex.: só V901 ou só INVERTIDA)  •  Clique em '☝ Mover 1 texto' para sair"
                )
                canvas.configure(cursor="crosshair")
            elif ft_c == "empilhar":
                lbl_hint.configure(
                    text="1 / 2 linhas ativo: clique num bloco de viga para empilhar ou juntar em 1 linha  •  Ctrl+Z: desfazer  •  Clique em '▤ 1 / 2 linhas' para sair"
                )
                canvas.configure(cursor="hand2")
            elif mv_tx:
                lbl_hint.configure(
                    text="Modo Mover texto ativo: arraste o bloco (use '☝ Mover 1 texto' ou Shift para só 1 • longe = seta TQS)  •  Clique em '✋ Mover texto' para sair"
                )
                canvas.configure(cursor="crosshair")
            elif oc:
                lbl_hint.configure(text="Modo Ocultar ativo: clique nas cotas para ocultar/reativar  •  Clique em '👁 Ocultar' para sair")
                canvas.configure(cursor="crosshair")
            elif f_at == "caneta":
                lbl_hint.configure(text="Circule a área com a caneta  •  Del: apagar cota  •  Ctrl+Z: desfazer")
                canvas.configure(cursor="pencil")
            elif f_at == "retangulo":
                lbl_hint.configure(text="Arraste um retângulo na planta  •  Del: apagar cota  •  Ctrl+Z: desfazer")
                canvas.configure(cursor="crosshair")
            elif f_at == "linha_livre":
                if cam["ang2p_fase"] == 1:
                    lbl_hint.configure(text="Definir ângulo (passo 1/2): clique no 1º ponto de referência no desenho  •  Esc: cancelar")
                elif cam["ang2p_fase"] == 2:
                    lbl_hint.configure(text="Definir ângulo (passo 2/2): clique no 2º ponto para travar a direção  •  Esc: cancelar")
                elif cam["livre_dois_cliques"]:
                    lbl_hint.configure(text="Clique no 2º ponto para criar a linha de cota  •  Esc: cancelar  •  Scroll/Meio: zoom/mover")
                else:
                    dir_m = var_livre_dir.get()
                    esp_txt = "espessuras ON" if var_livre_esp.get() else "trecho único"
                    gru_txt = " • grudar ON" if var_livre_grudar.get() else ""
                    if dir_m == "orto":
                        lbl_hint.configure(
                            text="Linha ortogonal 0°/90° (%s%s): clique 2 pontos ou arraste  •  Del: apagar" % (esp_txt, gru_txt)
                        )
                    elif dir_m == "angulo2p" and cam["livre_ang_ref"] is not None:
                        a_ref = _formatar_ang_curto(cam["livre_ang_ref"])
                        a_perp = _formatar_ang_curto(cam["livre_ang_ref"] + 90.0)
                        lbl_hint.configure(
                            text="Linha alinhada %s / %s (%s%s): clique 2 pontos ou arraste  •  Del: apagar"
                            % (a_ref, a_perp, esp_txt, gru_txt)
                        )
                    else:
                        lbl_hint.configure(
                            text="Linha livre (%s%s): clique 2 pontos ou arraste (Shift = ortogonal)  •  Del: apagar" % (esp_txt, gru_txt)
                        )
                canvas.configure(cursor="crosshair")
            elif f_at == "laje":
                lbl_hint.configure(text="Clique dentro de qualquer laje ou vazio para cotar nos 2 sentidos  •  Del: apagar  •  Ctrl+Z: desfazer")
                canvas.configure(cursor="tcross")
            else:
                lbl_hint.configure(
                    text="Arraste linha/ponta/número  •  Clique + Delete (ou aponte + Delete): apagar cota  •  Ctrl+Z: desfazer"
                )
                canvas.configure(cursor="crosshair")

        def _desenhar_fundo_em(cv, mostrar_sim_inv=False, badge_txt=None, badge_cor="#94a3b8"):
            cv.delete("all")
            sc = cam["scale"]
            cw = max(200, cv.winfo_width())
            ch = max(200, cv.winfo_height())

            # 1) Vigas / contornos de concreto
            for x1, y1, x2, y2 in vigas_bg:
                sx1, sy1 = _w2s(x1, y1)
                sx2, sy2 = _w2s(x2, y2)
                cv.create_line(sx1, sy1, sx2, sy2, fill="#94a3b8", width=1)

            # 1.2) Cubetas de laje nervurada (Nivel 208 — azul TQS, respeita filtro Lajes)
            if var_flt_lajes.get() and cubetas_bg:
                for cx1, cy1, cx2, cy2 in cubetas_bg:
                    sx1, sy1 = _w2s(cx1, cy2)
                    sx2, sy2 = _w2s(cx2, cy1)
                    if sx2 < -4 or sx1 > cw + 4 or sy2 < -4 or sy1 > ch + 4:
                        continue
                    cv.create_rectangle(sx1, sy1, sx2, sy2, outline="#2563eb", width=1)

            # 1.5) Linhas de corte (Nivel 205)
            if var_flt_cortes.get() and cortes_bg:
                for x1, y1, x2, y2 in cortes_bg:
                    sx1, sy1 = _w2s(x1, y1)
                    sx2, sy2 = _w2s(x2, y2)
                    cv.create_line(sx1, sy1, sx2, sy2, fill="#ca8a04", width=1, dash=(8, 4, 2, 4))

            # 2) Pilares preenchidos (vermelho EAG)
            for pts in pilares_bg:
                flat = []
                for px, py in pts:
                    sx, sy = _w2s(px, py)
                    flat.extend([sx, sy])
                if len(flat) >= 6:
                    cv.create_polygon(flat, fill="#b91c1c", outline="#ef4444", width=1)

            # 2.2) Cotas IPOCOT ja existentes no DWG
            if var_flt_exist.get() and exist_bg:
                for ce in exist_bg:
                    for lx1, ly1, lx2, ly2 in ce.get("lines") or []:
                        sx1, sy1 = _w2s(lx1, ly1)
                        sx2, sy2 = _w2s(lx2, ly2)
                        cv.create_line(sx1, sy1, sx2, sy2, fill="#166534", width=1)
                    if ce.get("txt"):
                        h_e = float(ce.get("h", 10.0) or 10.0)
                        ang_e = float(ce.get("ang", 0.0) or 0.0)
                        if not desenhar_texto_tqs(
                            cv, float(ce["x"]), float(ce["y"]), h_e, ang_e,
                            ce["txt"], "#22c55e", _w2s, sc, anchor="sw", line_width=1.0, cw=cw, ch=ch
                        ):
                            h_px_e = h_e * sc
                            if h_px_e >= 3.5:
                                tx_s, ty_s = _w2s(ce["x"], ce["y"])
                                px_f = max(4, int(round(h_px_e * 1.25)))
                                cv.create_text(
                                    tx_s, ty_s, text=ce["txt"], fill="#22c55e",
                                    font=("Consolas", -px_f), angle=ang_e, anchor="sw"
                                )

            # 2.3) Circulos de inversao/rebaixo de vigas (N11) e lajes (N13)
            lista_bol = org_bolinhas_rest if (mostrar_sim_inv and org_itens) else bolinhas_bg
            if lista_bol:
                show_v = bool(var_flt_vigas.get())
                show_l = bool(var_flt_lajes.get())
                for xc_b, yc_b, r_b, lvl_b in lista_bol:
                    if lvl_b == 11 and not show_v:
                        continue
                    if lvl_b == 13 and not show_l:
                        continue
                    sx_b, sy_b = _w2s(xc_b, yc_b)
                    r_px_b = max(2.0, r_b * sc)
                    cor_b = "#86efac" if lvl_b == 11 else "#94a3b8"
                    cv.create_oval(
                        sx_b - r_px_b, sy_b - r_px_b, sx_b + r_px_b, sy_b + r_px_b,
                        outline=cor_b, width=1
                    )

            # 2.5) Textos da forma em escala 1:1 real (FONTEIN.DAT) + setas oficiais V2
            cats_on = _org_cats_ativas()
            cores_cat = {
                "P": "#4ade80",
                "V": "#86efac",
                "L": "#94a3b8",
                "O": "#facc15",
            }
            lista_tx_bg = _lista_textos_interativos(mostrar_sim=mostrar_sim_inv)
            ferr_tx_hl = _ferramenta_texto_ativa()
            pode_destacar_tx = (estado["modo"] == "inverter_organizar" and mostrar_sim_inv) or bool(estado["modo_mover_texto"])
            so_um_hl = (ferr_tx_hl == "mover_um")
            if lista_tx_bg:
                grp_hov = None
                if pode_destacar_tx and not so_um_hl:
                    if inv_org["drag_item"] is not None:
                        grp_hov = inv_org["drag_item"].get("grupo") or None
                    elif inv_org["hover_id"] is not None:
                        for _x in lista_tx_bg:
                            if _x["id"] == inv_org["hover_id"]:
                                grp_hov = _x.get("grupo") or None
                                break

                for it in lista_tx_bg:
                    if it["cat"] not in cats_on:
                        continue
                    eh_hov = pode_destacar_tx and (
                        it["id"] == inv_org["hover_id"]
                        or it in inv_org["drag_grupo"]
                        or (grp_hov is not None and it.get("grupo") == grp_hov and inv_org["drag_item"] is None)
                    )
                    alt_inv = bool(it.get("alterado", False))
                    if eh_hov:
                        cor_t = "#f0abfc"
                        lw_t = 1.6
                    elif alt_inv:
                        cor_t = "#38bdf8"
                        lw_t = 1.35
                    else:
                        cor_t = cores_cat.get(it["cat"], "#94a3b8")
                        lw_t = 1.0

                    # Desenha seta oficial (DimNote preview) quando o texto tem seta_alvo
                    sa = it.get("seta_alvo")
                    if isinstance(sa, (list, tuple)) and len(sa) == 2:
                        obb_s = _org_obb(it, folga=0.0)
                        cs_x, cs_y = _w2s(obb_s[0], obb_s[1])
                        as_x, as_y = _w2s(sa[0], sa[1])
                        vx_a, vy_a = as_x - cs_x, as_y - cs_y
                        d_a = math.hypot(vx_a, vy_a)
                        seta_ativa = pode_destacar_tx and (
                            it["id"] == inv_org["hover_seta_id"]
                            or it is inv_org["drag_seta_item"]
                        )
                        if d_a >= 10.0:
                            rec = min(max(8.0, it["h"] * sc * 0.8), d_a * 0.45)
                            cor_st = "#fbbf24" if seta_ativa else ("#f0abfc" if eh_hov else "#38bdf8")
                            cv.create_line(
                                cs_x + (vx_a / d_a) * rec, cs_y + (vy_a / d_a) * rec, as_x, as_y,
                                fill=cor_st,
                                width=2.0 if seta_ativa else 1.4,
                                arrow=tk.LAST, arrowshape=(8, 10, 3.5)
                            )
                        if pode_destacar_tx:
                            if seta_ativa:
                                cv.create_oval(
                                    as_x - 5.5, as_y - 5.5, as_x + 5.5, as_y + 5.5,
                                    fill="#fbbf24", outline="#ffffff", width=1.8
                                )
                            else:
                                cor_alca = "#fbbf24" if it.get("seta_manual") else "#38bdf8"
                                cv.create_oval(
                                    as_x - 3.8, as_y - 3.8, as_x + 3.8, as_y + 3.8,
                                    fill="#0f172a", outline=cor_alca, width=1.4
                                )

                    if not desenhar_texto_tqs(
                        cv, it["x"], it["y"], it["h"], it["ang"], it["txt"], cor_t, _w2s, sc,
                        anchor="sw", line_width=lw_t, cw=cw, ch=ch
                    ):
                        sx, sy = _w2s(it["x"], it["y"])
                        h_px = it["h"] * sc
                        if h_px >= 3.5:
                            px_f = max(4, int(round(h_px * 1.25)))
                            cv.create_text(
                                sx, sy, text=it["txt"], fill=cor_t,
                                font=("Consolas", -px_f), angle=it["ang"], anchor="sw"
                            )
                # Desenha textos extras originais (ex: numeros dentro das bolinhas de inversao/rebaixo e letras de corte)
                if textos_bg_extras and cats_on:
                    usando_sim_bg = bool(mostrar_sim_inv and org_itens)
                    for tx, ty, th, tang, tstr, tcat in textos_bg_extras:
                        if tcat not in cats_on:
                            continue
                        if usando_sim_bg and tcat != "O":
                            continue
                        cor_t = cores_cat.get(tcat, "#94a3b8")
                        if not desenhar_texto_tqs(
                            cv, tx, ty, th, tang, tstr, cor_t, _w2s, sc,
                            anchor="sw", line_width=1.0, cw=cw, ch=ch
                        ):
                            sx, sy = _w2s(tx, ty)
                            h_px = th * sc
                            if h_px >= 3.5:
                                px_f = max(4, int(round(h_px * 1.25)))
                                cv.create_text(
                                    sx, sy, text=tstr, fill=cor_t,
                                    font=("Consolas", -px_f), angle=tang, anchor="sw"
                                )
                # Destaque dourado no pilar-alvo enquanto arrasta a ponta de uma seta para reconectar
                if pode_destacar_tx and inv_org["drag_seta_snap_pilar"] is not None:
                    flat_sp = []
                    for spx, spy in inv_org["drag_seta_snap_pilar"]:
                        spx_s, spy_s = _w2s(spx, spy)
                        flat_sp.extend((spx_s, spy_s))
                    if len(flat_sp) >= 6:
                        cv.create_polygon(flat_sp, fill="", outline="#fbbf24", width=2.8)
            elif textos_bg and cats_on:
                for item_t in textos_bg:
                    tx, ty, th, tang, tstr, tcat = item_t[0], item_t[1], item_t[2], item_t[3], item_t[4], item_t[5]
                    if tcat not in cats_on:
                        continue
                    cor_t = cores_cat.get(tcat, "#94a3b8")
                    if not desenhar_texto_tqs(
                        cv, tx, ty, th, tang, tstr, cor_t, _w2s, sc,
                        anchor="sw", line_width=1.0, cw=cw, ch=ch
                    ):
                        sx, sy = _w2s(tx, ty)
                        h_px = th * sc
                        if h_px >= 3.5:
                            px_f = max(4, int(round(h_px * 1.25)))
                            cv.create_text(
                                sx, sy, text=tstr, fill=cor_t,
                                font=("Consolas", -px_f), angle=tang, anchor="sw"
                            )
                        else:
                            comp_w, _ = medir_texto_tqs(tstr, th)
                            rad = math.radians(tang)
                            ex, ey = _w2s(tx + comp_w * math.cos(rad), ty + comp_w * math.sin(rad))
                            cv.create_line(sx, sy, ex, ey, fill=cor_t, width=max(1, int(round(h_px))))

            if badge_txt:
                w_bg = max(112, len(badge_txt) * 7 + 18)
                cv.create_rectangle(10, 10, 10 + w_bg, 32, fill="#111827", outline="#334155", width=1)
                cv.create_text(
                    19, 21, text=badge_txt, fill=badge_cor,
                    font=("Segoe UI", 8, "bold"), anchor="w"
                )
            return sc, cw, ch

        def _desenhar_sobreps_org_em(cv):
            sc = cam["scale"]
            if estado["achar_sobrep"]:
                sobreps = _detectar_sobreposicoes_org()
                for cx_o, cy_o, r_o in sobreps:
                    sx_o, sy_o = _w2s(cx_o, cy_o)
                    r_px = max(14.0, r_o * sc)
                    cv.create_oval(
                        sx_o - r_px, sy_o - r_px, sx_o + r_px, sy_o + r_px,
                        outline="#ef4444", width=2.2, dash=(6, 3)
                    )
                    r_in = max(10.0, r_px - 3.0)
                    cv.create_oval(
                        sx_o - r_in, sy_o - r_in, sx_o + r_in, sy_o + r_in,
                        outline="#fbbf24", width=1.0
                    )
                if len(sobreps) > 0:
                    bg_s, fg_s, act_s, sep_s = "#dc2626", C_WHITE, "#b91c1c", "#f87171"
                    txt_s = "◎ Sobreposições (%d)" % len(sobreps)
                    if (not inv_org["ver_antes"]) and (not btn_resolver_sobrep.winfo_ismapped()):
                        btn_resolver_sobrep.pack(side="right", padx=(0, 5), after=sobrep_grp)
                    elif inv_org["ver_antes"]:
                        btn_resolver_sobrep.pack_forget()
                else:
                    bg_s, fg_s, act_s, sep_s = "#16a34a", C_WHITE, "#15803d", "#4ade80"
                    txt_s = "✓ 0 sobreposições"
                    btn_resolver_sobrep.pack_forget()
                sobrep_grp.configure(bg=bg_s, highlightbackground=bg_s)
                sobrep_sep.configure(bg=sep_s)
                btn_achar_sobrep.configure(text=txt_s, bg=bg_s, fg=fg_s, activebackground=act_s, activeforeground=fg_s)
                btn_sobrep_drop.configure(bg=bg_s, fg=fg_s, activebackground=act_s, activeforeground=fg_s)
            else:
                btn_resolver_sobrep.pack_forget()
                sobrep_grp.configure(bg=C_WHITE, highlightbackground=C_BORDER)
                sobrep_sep.configure(bg=C_BORDER)
                btn_achar_sobrep.configure(
                    text="◎ Achar sobreposição", bg=C_WHITE, fg=C_MUTED,
                    activebackground="#fff7ed", activeforeground="#ea580c",
                )
                btn_sobrep_drop.configure(
                    bg=C_WHITE, fg=C_MUTED,
                    activebackground="#fff7ed", activeforeground="#ea580c",
                )

        def _redesenhar():
            if not cam["iniciada"]:
                _enquadrar()

            eh_modo_inv_org = (estado["modo"] == "inverter_organizar")
            if eh_modo_inv_org and inv_org["estado"] == "pronto" and inv_org["lado_a_lado"]:
                _desenhar_fundo_em(canvas, mostrar_sim_inv=False, badge_txt="ANTES (Original)", badge_cor="#cbd5e1")
                _desenhar_fundo_em(canvas_depois, mostrar_sim_inv=True, badge_txt="DEPOIS (Organizar V2)", badge_cor="#38bdf8")
                _desenhar_sobreps_org_em(canvas_depois)
                n_alt_i = sum(1 for x in org_itens if x.get("alterado"))
                lbl_prev_info.configure(text="Lado a lado • %d ajuste(s)" % n_alt_i)
                return

            mostrar_sim_inv = (
                (eh_modo_inv_org and (inv_org["estado"] == "pronto") and (not inv_org["ver_antes"]))
                or (estado["modo"] == "completo" and bool(var_comp_inv.get()) and (inv_org["estado"] == "pronto"))
            )
            sc, cw, ch = _desenhar_fundo_em(canvas, mostrar_sim_inv=mostrar_sim_inv)

            if eh_modo_inv_org:
                if mostrar_sim_inv:
                    _desenhar_sobreps_org_em(canvas)
                if inv_org["estado"] == "erro":
                    lbl_prev_info.configure(text="Indisponível")
                elif inv_org["ver_antes"]:
                    lbl_prev_info.configure(text="Original (Antes)")
                else:
                    n_alt_i = sum(1 for x in org_itens if x.get("alterado"))
                    n_set_i = sum(1 for x in org_itens if x.get("seta_alvo") is not None)
                    if n_alt_i > 0:
                        lbl_prev_info.configure(
                            text="V2 • %d ajuste(s)%s" % (n_alt_i, " • %d seta(s)" % n_set_i if n_set_i > 0 else "")
                        )
                    else:
                        lbl_prev_info.configure(text="V2 • Planta já organizada")
                return

            # 3) Cotas simuladas do modo atual — RENDERIZACAO 1:1 FIEL AO TQS (escala, tick, chamada e rotacao reais)
            visiveis = _cotas_do_modo_atual()
            arred = bool(var_arredondar.get())
            mostrar_chamada = bool(var_flt_chamada.get())
            h_txt_w = float(dim_est.get("h_txt", 10.0))
            tick_half_w = 0.5 * float(dim_est.get("tick", 12.5))
            exe_w = float(dim_est.get("exe", 12.5))
            exo_w = float(dim_est.get("exo", 12.5))
            dle_w = float(dim_est.get("dle", 12.5))

            n_ativas = 0
            n_ocultas = 0

            for c in visiveis:
                ativo = bool(c.get("ativo", True))
                if ativo:
                    n_ativas += 1
                else:
                    n_ocultas += 1
                    if not estado["modo_ocultar"]:
                        continue

                eh_sel = (cam["sel_id"] == c["id"] and ativo)
                eh_hover_txt = (
                    (cam["hover_id"] == c["id"] and cam["hover_alvo"] == "texto")
                    or (cam["drag_cota"] is c and cam["drag_alvo"] == "texto")
                )
                eh_hover_p1 = (
                    (cam["hover_id"] == c["id"] and cam["hover_alvo"] == "p1")
                    or (cam["drag_cota"] is c and cam["drag_alvo"] == "p1")
                )
                eh_hover_p2 = (
                    (cam["hover_id"] == c["id"] and cam["hover_alvo"] == "p2")
                    or (cam["drag_cota"] is c and cam["drag_alvo"] == "p2")
                )
                eh_hover_ponta = eh_hover_p1 or eh_hover_p2
                eh_hover = (
                    (cam["hover_id"] == c["id"] and cam["hover_alvo"] == "linha")
                    or (cam["drag_alvo"] == "linha" and c in cam["drag_grupo"])
                    or eh_hover_ponta
                )
                p1a, p2a, _nx, _ny = _pontos_linha_cota_mundo(c)
                ax, ay = p1a
                bx, by = p2a
                dx_l, dy_l = bx - ax, by - ay
                comp_w = math.hypot(dx_l, dy_l)
                if comp_w < 1e-4:
                    continue
                ux_l, uy_l = dx_l / comp_w, dy_l / comp_w
                mx_w, my_w, ang_txt = _centro_texto_cota_mundo(c)

                if eh_sel:
                    cor_ln, cor_tx, larg, dash = "#fb7185", "#ffe4e6", 2.2, ()
                elif eh_hover:
                    cor_ln, cor_tx, larg, dash = "#fbbf24", "#fde68a", 2, ()
                elif eh_hover_txt:
                    cor_ln, cor_tx, larg, dash = "#38bdf8", "#f0abfc", 1.6, ()
                elif ativo:
                    if c.get("eh_geral"):
                        cor_ln, cor_tx, larg, dash = "#22c55e", "#dcfce7", 1.6, ()
                    elif c.get("tag") == "detalhe":
                        cor_ln, cor_tx, larg, dash = "#34d399", "#d1fae5", 1.4, ()
                    else:
                        cor_ln, cor_tx, larg, dash = "#38bdf8", "#f0f9ff", 1.4, ()
                else:
                    cor_ln, cor_tx, larg, dash = "#475569", "#64748b", 1, (3, 3)

                # Linhas de chamada 1:1 (com folga real 'exo' e sobra 'exe' alem da linha de cota)
                if mostrar_chamada and (ativo or eh_hover or eh_hover_txt):
                    c_ext = "#334155" if not eh_hover else "#b45309"
                    for (ox, oy), (lx, ly) in (((c["x1"], c["y1"]), (ax, ay)), ((c["x2"], c["y2"]), (bx, by))):
                        ex_dx, ex_dy = lx - ox, ly - oy
                        ex_len = math.hypot(ex_dx, ex_dy)
                        if ex_len > 1.0:
                            eux, euy = ex_dx / ex_len, ex_dy / ex_len
                            folga = min(exo_w, ex_len * 0.4)
                            p_ini = _w2s(ox + eux * folga, oy + euy * folga)
                            p_fim = _w2s(lx + eux * exe_w, ly + euy * exe_w)
                            canvas.create_line(p_ini[0], p_ini[1], p_fim[0], p_fim[1], fill=c_ext, width=1)

                # Linha principal da cota 1:1 (com extensao real 'dle' alem dos ticks)
                sa_ext = _w2s(ax - ux_l * dle_w, ay - uy_l * dle_w)
                sb_ext = _w2s(bx + ux_l * dle_w, by + uy_l * dle_w)
                canvas.create_line(sa_ext[0], sa_ext[1], sb_ext[0], sb_ext[1], fill=cor_ln, width=larg, dash=dash)

                # Ticks arquitetonicos 1:1 (traco a 45 deg em coordenadas reais do mundo)
                rad_tk = math.radians(ang_txt + 45.0)
                tkx, tky = math.cos(rad_tk) * tick_half_w, math.sin(rad_tk) * tick_half_w
                for (px, py) in ((ax, ay), (bx, by)):
                    ta = _w2s(px - tkx, py - tky)
                    tb = _w2s(px + tkx, py + tky)
                    canvas.create_line(ta[0], ta[1], tb[0], tb[1], fill=cor_ln, width=larg)

                # Alcas (grips) nas duas pontas da cota para esticar/encolher o comprimento
                if (eh_hover or eh_hover_txt) and ativo and (not estado["modo_ocultar"]):
                    for eh_p, (px, py) in ((eh_hover_p1, (ax, ay)), (eh_hover_p2, (bx, by))):
                        gx_s, gy_s = _w2s(px, py)
                        r_g = 5.0 if eh_p else 3.8
                        fill_g = "#22c55e" if eh_p else "#fbbf24"
                        canvas.create_rectangle(
                            gx_s - r_g, gy_s - r_g, gx_s + r_g, gy_s + r_g,
                            fill=fill_g, outline="#ffffff", width=1.2
                        )

                # Texto da cota 1:1 na posicao exata (padrao ou arrastada pelo usuario)
                h_px_c = h_txt_w * sc
                if h_px_c >= 3.2 or eh_hover or eh_hover_txt:
                    txt = c["txt_arred"] if arred else c["txt_exato"]
                    mx_s, my_s = _w2s(mx_w, my_w)
                    # Se o numero foi deslocado da posicao original, desenha seta apontando
                    # para o meio da sua linha de cota. Quando afastado demais, a seta vira
                    # solida indicando que a seta oficial do TQS (DimNote) sera criada no DWG.
                    off_tot = math.hypot(float(c.get("tx_off_x", 0.0)), float(c.get("tx_off_y", 0.0)))
                    vai_criar_seta = _precisa_seta_cota(c, ax, ay, bx, by, mx_w, my_w)
                    if (ativo or eh_hover_txt) and (vai_criar_seta or off_tot >= 8.0):
                        mid_w_x, mid_w_y = 0.5 * (ax + bx), 0.5 * (ay + by)
                        mid_s_x, mid_s_y = _w2s(mid_w_x, mid_w_y)
                        vx_a, vy_a = mid_s_x - mx_s, mid_s_y - my_s
                        d_a = math.hypot(vx_a, vy_a)
                        if d_a >= 10.0:
                            recuo = min(max(7.0, h_px_c * 0.75), d_a * 0.45)
                            ini_x = mx_s + (vx_a / d_a) * recuo
                            ini_y = my_s + (vy_a / d_a) * recuo
                            if vai_criar_seta:
                                cor_seta = "#f0abfc" if eh_hover_txt else ("#fbbf24" if eh_hover else "#38bdf8")
                                canvas.create_line(
                                    ini_x, ini_y, mid_s_x, mid_s_y,
                                    fill=cor_seta, width=1.6 if eh_hover_txt else 1.4,
                                    arrow=tk.LAST, arrowshape=(8, 10, 3.5)
                                )
                            else:
                                cor_seta = "#f0abfc" if eh_hover_txt else "#94a3b8"
                                canvas.create_line(
                                    ini_x, ini_y, mid_s_x, mid_s_y,
                                    fill=cor_seta, width=1.1, dash=(3, 3),
                                    arrow=tk.LAST, arrowshape=(6, 8, 2.5)
                                )
                    lw_txt = 1.6 if (eh_hover or eh_hover_txt) else 1.2
                    if not desenhar_texto_tqs(
                        canvas, mx_w, my_w, h_txt_w, ang_txt, txt, cor_tx, _w2s, sc,
                        anchor="center", line_width=lw_txt, cw=cw, ch=ch
                    ):
                        px_f = max(5 if (eh_hover or eh_hover_txt) else 4, int(round(h_px_c * 1.25)))
                        canvas.create_text(
                            mx_s, my_s, text=txt, fill=cor_tx,
                            font=("Consolas", -px_f, "bold"), angle=ang_txt, anchor="center"
                        )

            # 4) Circulos de destaque de sobreposicoes ("Achar sobreposicao")
            if estado["achar_sobrep"]:
                sobreps = _detectar_sobreposicoes(visiveis)
                for cx_o, cy_o, r_o in sobreps:
                    sx_o, sy_o = _w2s(cx_o, cy_o)
                    r_px = max(14.0, r_o * sc)
                    canvas.create_oval(
                        sx_o - r_px, sy_o - r_px, sx_o + r_px, sy_o + r_px,
                        outline="#ef4444", width=2.2, dash=(6, 3)
                    )
                    r_in = max(10.0, r_px - 3.0)
                    canvas.create_oval(
                        sx_o - r_in, sy_o - r_in, sx_o + r_in, sy_o + r_in,
                        outline="#fbbf24", width=1.0
                    )
                if len(sobreps) > 0:
                    bg_s, fg_s, act_s, sep_s = "#dc2626", C_WHITE, "#b91c1c", "#f87171"
                    txt_s = "◎ Sobreposições (%d)" % len(sobreps)
                    if not btn_resolver_sobrep.winfo_ismapped():
                        btn_resolver_sobrep.pack(side="right", padx=(0, 5), after=sobrep_grp)
                else:
                    bg_s, fg_s, act_s, sep_s = "#16a34a", C_WHITE, "#15803d", "#4ade80"
                    txt_s = "✓ 0 sobreposições"
                    btn_resolver_sobrep.pack_forget()
                sobrep_grp.configure(bg=bg_s, highlightbackground=bg_s)
                sobrep_sep.configure(bg=sep_s)
                btn_achar_sobrep.configure(text=txt_s, bg=bg_s, fg=fg_s, activebackground=act_s, activeforeground=fg_s)
                btn_sobrep_drop.configure(bg=bg_s, fg=fg_s, activebackground=act_s, activeforeground=fg_s)
            else:
                btn_resolver_sobrep.pack_forget()
                sobrep_grp.configure(bg=C_WHITE, highlightbackground=C_BORDER)
                sobrep_sep.configure(bg=C_BORDER)
                btn_achar_sobrep.configure(
                    text="◎ Achar sobreposição", bg=C_WHITE, fg=C_MUTED,
                    activebackground="#fff7ed", activeforeground="#ea580c",
                )
                btn_sobrep_drop.configure(
                    bg=C_WHITE, fg=C_MUTED,
                    activebackground="#fff7ed", activeforeground="#ea580c",
                )

            # Retangulo, traco de caneta livre ou risco interno (com snap angular ao vivo)
            if cam["box_ativo"]:
                canvas.create_rectangle(
                    cam["box_sx0"], cam["box_sy0"], cam["box_sx1"], cam["box_sy1"],
                    outline="#38bdf8", width=2, dash=(5, 3), fill="#1d4ed8", stipple="gray25"
                )
            elif cam["caneta_ativo"] and len(cam["caneta_pts"]) >= 1:
                sx0, sy0 = cam["caneta_pts"][0]
                canvas.create_oval(sx0 - 3.5, sy0 - 3.5, sx0 + 3.5, sy0 + 3.5, fill="#38bdf8", outline="#f0f9ff", width=1)
                if len(cam["caneta_pts"]) >= 2:
                    flat_c = [coord for pt in cam["caneta_pts"] for coord in pt]
                    canvas.create_line(
                        flat_c, fill="#38bdf8", width=2.5, smooth=True,
                        capstyle="round", joinstyle="round"
                    )
            elif cam["linha_ativo"]:
                lx0, ly0 = cam["linha_sx0"], cam["linha_sy0"]
                lx1, ly1 = cam["linha_sx1"], cam["linha_sy1"]
                if math.hypot(lx1 - lx0, ly1 - ly0) >= 6.0:
                    try:
                        from cotas.modo_interno import snappar_angulo_interno
                        wx0_l, wy0_l = _s2w(lx0, ly0)
                        wx1_l, wy1_l = _s2w(lx1, ly1)
                        ang_sn = snappar_angulo_interno(vigas_bg, wx1_l - wx0_l, wy1_l - wy0_l, tol_snap=18.0)
                        rad_sn = math.radians(ang_sn)
                        ux_sn, uy_sn = math.cos(rad_sn), math.sin(rad_sn)
                        proj_sn = (wx1_l - wx0_l) * ux_sn + (wy1_l - wy0_l) * uy_sn
                        lx1, ly1 = _w2s(wx0_l + proj_sn * ux_sn, wy0_l + proj_sn * uy_sn)
                    except Exception:
                        pass
                canvas.create_line(lx0, ly0, lx1, ly1, fill="#38bdf8", width=2.2, dash=(6, 3))
                canvas.create_oval(lx0 - 3.5, ly0 - 3.5, lx0 + 3.5, ly0 + 3.5, fill="#38bdf8", outline="#f0f9ff", width=1)
                canvas.create_oval(lx1 - 3.5, ly1 - 3.5, lx1 + 3.5, ly1 + 3.5, fill="#38bdf8", outline="#f0f9ff", width=1)
            elif cam["ang2p_fase"] == 2 and cam["ang2p_p0"] is not None and cam["ang2p_p1_cur"] is not None:
                ax0, ay0 = cam["ang2p_p0"]
                ax1, ay1 = cam["ang2p_p1_cur"]
                sa0 = _w2s(ax0, ay0)
                sa1 = _w2s(ax1, ay1)
                da = math.hypot(ax1 - ax0, ay1 - ay0)
                if da >= 1.0:
                    uxa, uya = (ax1 - ax0) / da, (ay1 - ay0) / da
                    # Guia perpendicular suave (+90°) a partir do 1º ponto
                    comp_perp = max(120.0, da * 0.45)
                    pa_s = _w2s(ax0 - uya * comp_perp, ay0 + uxa * comp_perp)
                    pb_s = _w2s(ax0 + uya * comp_perp, ay0 - uxa * comp_perp)
                    canvas.create_line(pa_s[0], pa_s[1], pb_s[0], pb_s[1], fill="#92400e", width=1.2, dash=(4, 4))
                canvas.create_line(sa0[0], sa0[1], sa1[0], sa1[1], fill="#f59e0b", width=2.2, dash=(6, 3))
                canvas.create_oval(sa0[0] - 4.5, sa0[1] - 4.5, sa0[0] + 4.5, sa0[1] + 4.5, fill="#f59e0b", outline="#ffffff", width=1.4)
                canvas.create_oval(sa1[0] - 4.0, sa1[1] - 4.0, sa1[0] + 4.0, sa1[1] + 4.0, fill="#fde68a", outline="#f59e0b", width=1.4)
                if da >= 2.0:
                    ang_live = math.degrees(math.atan2(ay1 - ay0, ax1 - ax0)) % 180.0
                    rot_a = "∠ %s" % _formatar_ang_curto(ang_live)
                    mx_s, my_s = 0.5 * (sa0[0] + sa1[0]), 0.5 * (sa0[1] + sa1[1]) - 16
                    canvas.create_rectangle(mx_s - 30, my_s - 9, mx_s + 30, my_s + 9, fill="#0f172a", outline="#f59e0b", width=1.2)
                    canvas.create_text(mx_s, my_s, text=rot_a, fill="#fde68a", font=("Segoe UI", 8, "bold"))
            elif cam["livre_ativo"]:
                wx0_f, wy0_f = cam["livre_w0_eff"]
                wx1_f, wy1_f = cam["livre_w1"]
                sx0_f, sy0_f = _w2s(wx0_f, wy0_f)
                sx1_f, sy1_f = _w2s(wx1_f, wy1_f)
                eh_grudado = cam["livre_guia"] is not None
                eixo_g = cam["livre_eixo_guia"]
                cor_ln_f = "#c084fc" if eh_grudado else (eixo_g[3] if eixo_g is not None else "#38bdf8")
                if eh_grudado:
                    p1g, p2g, _nxg, _nyg = _pontos_linha_cota_mundo(cam["livre_guia"])
                    g1s, g2s = _w2s(p1g[0], p1g[1]), _w2s(p2g[0], p2g[1])
                    canvas.create_line(g1s[0], g1s[1], g2s[0], g2s[1], fill="#c084fc", width=2.4, dash=(4, 2))
                elif eixo_g is not None:
                    ux_g, uy_g, rot_g, cor_g = eixo_g
                    # Linha-guia suave do eixo travado (Ortogonal ou 2 pontos)
                    ext_w = max(400.0, math.hypot(wx1_f - wx0_f, wy1_f - wy0_f) * 1.5)
                    ga_s = _w2s(wx0_f - ux_g * ext_w, wy0_f - uy_g * ext_w)
                    gb_s = _w2s(wx0_f + ux_g * ext_w, wy0_f + uy_g * ext_w)
                    canvas.create_line(ga_s[0], ga_s[1], gb_s[0], gb_s[1], fill=cor_g, width=1.0, dash=(3, 5))
                    bx_g, by_g = sx0_f + 38, sy0_f - 16
                    canvas.create_rectangle(bx_g - 28, by_g - 9, bx_g + 28, by_g + 9, fill="#0f172a", outline=cor_g, width=1.0)
                    canvas.create_text(bx_g, by_g, text=rot_g, fill=cor_g, font=("Segoe UI", 7, "bold"))
                canvas.create_line(sx0_f, sy0_f, sx1_f, sy1_f, fill=cor_ln_f, width=2.0)
                span_f = math.hypot(wx1_f - wx0_f, wy1_f - wy0_f)
                if span_f >= 2.0:
                    ux_f, uy_f = (wx1_f - wx0_f) / span_f, (wy1_f - wy0_f) / span_f
                    ang_f = math.degrees(math.atan2(uy_f, ux_f)) % 360.0
                    if 90.0 < ang_f <= 270.0:
                        ang_ft = (ang_f - 180.0) % 360.0
                        upx_f, upy_f = uy_f, -ux_f
                    else:
                        ang_ft = ang_f
                        upx_f, upy_f = -uy_f, ux_f
                    rad_tf = math.radians(ang_ft + 45.0)
                    tkx_f, tky_f = math.cos(rad_tf) * tick_half_w, math.sin(rad_tf) * tick_half_w
                    trechos_p = _cortar_espessuras_linha_livre(wx0_f, wy0_f, wx1_f, wy1_f) if (bool(var_livre_esp.get()) and span_f >= 5.0) else [(0.0, span_f)]
                    us_ticks = []
                    for ua_t, ub_t in trechos_p:
                        if not us_ticks or abs(ua_t - us_ticks[-1]) > 0.5:
                            us_ticks.append(ua_t)
                        us_ticks.append(ub_t)
                    for u_tk in us_ticks:
                        px = wx0_f + ux_f * u_tk
                        py = wy0_f + uy_f * u_tk
                        ta = _w2s(px - tkx_f, py - tky_f)
                        tb = _w2s(px + tkx_f, py + tky_f)
                        canvas.create_line(ta[0], ta[1], tb[0], tb[1], fill=cor_ln_f, width=1.8)
                    for ua_t, ub_t in trechos_p:
                        sp_t = ub_t - ua_t
                        val_f = formatar_valor_cota(arredondar_valor_cota(sp_t) if arred else round(sp_t, 1))
                        um_t = 0.5 * (ua_t + ub_t)
                        mfx = wx0_f + ux_f * um_t + upx_f * (h_txt_w * 0.80)
                        mfy = wy0_f + uy_f * um_t + upy_f * (h_txt_w * 0.80)
                        if not desenhar_texto_tqs(
                            canvas, mfx, mfy, h_txt_w, ang_ft, val_f, "#f0f9ff", _w2s, sc,
                            anchor="center", line_width=1.4, cw=cw, ch=ch
                        ):
                            mfsx, mfsy = _w2s(mfx, mfy)
                            canvas.create_text(mfsx, mfsy, text=val_f, fill="#f0f9ff", font=("Consolas", 9, "bold"), angle=ang_ft)
                canvas.create_oval(sx0_f - 3.5, sy0_f - 3.5, sx0_f + 3.5, sy0_f + 3.5, fill=cor_ln_f, outline="#ffffff", width=1)
                canvas.create_oval(sx1_f - 3.5, sy1_f - 3.5, sx1_f + 3.5, sy1_f + 3.5, fill="#22c55e", outline="#ffffff", width=1)

            # Indicador visual de OSNAP magnetico (cota = losango roxo, canto = quadrado verde, face = circulo ciano)
            if cam["snap_cur"] is not None:
                snx_w, sny_w, sntp = cam["snap_cur"]
                snx_s, sny_s = _w2s(snx_w, sny_w)
                if sntp == "cota":
                    canvas.create_polygon(
                        snx_s, sny_s - 7, snx_s + 7, sny_s, snx_s, sny_s + 7, snx_s - 7, sny_s,
                        fill="", outline="#c084fc", width=2.2
                    )
                    canvas.create_oval(
                        snx_s - 3, sny_s - 3, snx_s + 3, sny_s + 3,
                        fill="#f0abfc", outline="#ffffff", width=1
                    )
                elif sntp == "vert":
                    canvas.create_rectangle(
                        snx_s - 5, sny_s - 5, snx_s + 5, sny_s + 5,
                        outline="#22c55e", width=2
                    )
                elif sntp == "edge":
                    canvas.create_oval(
                        snx_s - 4.5, sny_s - 4.5, snx_s + 4.5, sny_s + 4.5,
                        outline="#38bdf8", width=1.8
                    )

            if n_ocultas > 0:
                lbl_prev_info.configure(text="%d ativas • %d oculta(s)" % (n_ativas, n_ocultas))
            elif estado["modo"] == "perimetro" and n_ativas == 0:
                lbl_prev_info.configure(text="Desenhe uma área")
            elif estado["modo"] == "interno_manual" and n_ativas == 0:
                lbl_prev_info.configure(text="Use Linha livre ou clique na laje")
            elif estado["modo"] == "completo" and bool(var_comp_inv.get()) and inv_org["estado"] == "pronto":
                lbl_prev_info.configure(text="%d cota(s) • Organizar V2" % n_ativas)
            else:
                lbl_prev_info.configure(text="%d cota(s)" % n_ativas)

        def _grupo_cadeia_cota(c_alvo):
            """Retorna todas as cotas que compartilham a mesma linha/cadeia de c_alvo para mover junto."""
            vis = _cotas_do_modo_atual()
            grp = c_alvo.get("grupo") or ""
            eh_g = bool(c_alvo.get("eh_geral"))
            if grp:
                return [c for c in vis if (c.get("grupo") == grp and bool(c.get("eh_geral")) == eh_g)]
            ori = c_alvo["orient"]
            if ori == "H":
                return [c for c in vis if c["orient"] == "H" and abs(c["y3"] - c_alvo["y3"]) <= 2.0 and c.get("tag") == c_alvo.get("tag")]
            if ori == "V":
                return [c for c in vis if c["orient"] == "V" and abs(c["x3"] - c_alvo["x3"]) <= 2.0 and c.get("tag") == c_alvo.get("tag")]
            return [c_alvo]

        def _org_interativo_ativo(eh_canvas_dir=False):
            if estado["modo"] != "inverter_organizar":
                return (not eh_canvas_dir) and bool(estado["modo_mover_texto"]) and bool(_lista_textos_interativos())
            if inv_org["estado"] != "pronto":
                return False
            if inv_org["ver_antes"]:
                return False
            if inv_org["lado_a_lado"]:
                return bool(eh_canvas_dir)
            return not bool(eh_canvas_dir)

        def _org_ancora_seta(it):
            """Calcula ponto-alvo natural da seta oficial (face da viga, pilar ou centro original)."""
            vf = it.get("viga_info")
            obb = _org_obb(it, folga=0.0)
            cx, cy = obb[0], obb[1]
            if isinstance(vf, dict):
                ux, uy = vf["ux"], vf["uy"]
                nx, ny = vf["nx"], vf["ny"]
                u_c = cx * ux + cy * uy
                if "u_min" in vf and "u_max" in vf:
                    u_c = max(vf["u_min"], min(vf["u_max"], u_c))
                else:
                    u0 = it["x_orig"] * ux + it["y_orig"] * uy
                    wt0, _ = medir_texto_tqs(it["txt"], it["h"])
                    u_c = max(u0 - 60.0, min(u0 + wt0 + 60.0, u_c))
                v_c = vf["v_center"]
                return [round(u_c * ux + v_c * nx, 2), round(u_c * uy + v_c * ny, 2)]
            if it.get("cat") == "P" and pilares_col:
                melhor_p = None
                melhor_d = 120.0
                for _pts, _paabb, pcx, pcy in pilares_col:
                    d = math.hypot(pcx - it["x_orig"], pcy - it["y_orig"])
                    if d < melhor_d:
                        melhor_d = d
                        melhor_p = (pcx, pcy)
                if melhor_p is not None:
                    return [round(melhor_p[0], 2), round(melhor_p[1], 2)]
            wt, _ = medir_texto_tqs(it["txt"], it["h"])
            rad = math.radians(it["ang_orig"])
            ux0, uy0 = math.cos(rad), math.sin(rad)
            cx0 = it["x_orig"] + 0.5 * wt * ux0 - 0.5 * it["h"] * uy0
            cy0 = it["y_orig"] + 0.5 * wt * uy0 + 0.5 * it["h"] * ux0
            return [round(cx0, 2), round(cy0, 2)]

        def _on_org_move(ev, cv_alvo, eh_canvas_dir=False):
            if inv_org["drag_item"] is not None or inv_org["drag_seta_item"] is not None or cam["pan_ativo"]:
                return
            if not _org_interativo_ativo(eh_canvas_dir):
                if inv_org["hover_id"] is not None or inv_org["hover_seta_id"] is not None:
                    inv_org["hover_id"] = None
                    inv_org["hover_seta_id"] = None
                    _redesenhar()
                cv_alvo.configure(cursor="fleur" if estado["modo"] == "inverter_organizar" else "crosshair")
                return
            ferr = _ferramenta_texto_ativa() or "mover"
            it_seta = _achar_ponta_seta_sob_mouse(ev.x, ev.y) if ferr in ("mover", "mover_um") else None
            if it_seta is not None:
                novo_sid = it_seta["id"]
                novo_id = it_seta["id"]
                cv_alvo.configure(cursor="hand2")
            else:
                novo_sid = None
                it = _achar_item_org_sob_mouse(ev.x, ev.y)
                novo_id = it["id"] if it is not None else None
                if it is not None:
                    cv_alvo.configure(cursor="fleur" if ferr in ("mover", "mover_um") else "hand2")
                else:
                    cv_alvo.configure(cursor="crosshair")
            if novo_id != inv_org["hover_id"] or novo_sid != inv_org["hover_seta_id"]:
                inv_org["hover_id"] = novo_id
                inv_org["hover_seta_id"] = novo_sid
                _redesenhar()

        def _on_org_down(ev, eh_canvas_dir=False):
            _fechar_sobrep_drop()
            _fechar_livre_drop()
            if not _org_interativo_ativo(eh_canvas_dir):
                _on_pan_down(ev)
                return
            ferr = _ferramenta_texto_ativa() or "mover"
            if ferr in ("mover", "mover_um"):
                it_seta = _achar_ponta_seta_sob_mouse(ev.x, ev.y)
                if it_seta is not None:
                    inv_org["drag_seta_item"] = it_seta
                    inv_org["drag_seta_snap_pilar"] = None
                    inv_org["drag_snap"] = _snap_org_grupo([it_seta])
                    inv_org["drag_moved"] = False
                    inv_org["drag_sx"] = ev.x
                    inv_org["drag_sy"] = ev.y
                    return
            it = _achar_item_org_sob_mouse(ev.x, ev.y)
            if it is None:
                _on_pan_down(ev)
                return
            if ferr == "trocar_lado":
                _org_trocar_lado_viga(it)
                return
            if ferr == "empilhar":
                _org_alternar_linhas_viga(it)
                return
            if ferr == "resetar":
                _org_resetar_item(it)
                return
            # Ferramenta "mover_um" ou Shift arrasta apenas 1 linha; "mover" arrasta o bloco completo
            apenas_um = (ferr == "mover_um") or bool(ev.state & 0x0001)
            grp = _grupo_org_item(it, apenas_um=apenas_um)
            inv_org["drag_item"] = it
            inv_org["drag_grupo"] = grp
            inv_org["drag_snap"] = _snap_org_grupo(grp)
            inv_org["drag_moved"] = False
            inv_org["drag_sx"] = ev.x
            inv_org["drag_sy"] = ev.y
            wx, wy = _s2w(ev.x, ev.y)
            inv_org["drag_wx0"] = wx
            inv_org["drag_wy0"] = wy
            for x in grp:
                x["_ox"] = x["x"]
                x["_oy"] = x["y"]

        def _on_org_drag(ev):
            if cam["pan_ativo"]:
                _on_pan_drag(ev)
                return
            # Arrastando a ponta da seta para trocar o pilar/alvo ao qual o texto aponta
            it_s = inv_org["drag_seta_item"]
            if it_s is not None:
                if not inv_org["drag_moved"] and math.hypot(ev.x - inv_org["drag_sx"], ev.y - inv_org["drag_sy"]) >= 2.0:
                    inv_org["drag_moved"] = True
                if inv_org["drag_moved"]:
                    wx, wy = _s2w(ev.x, ev.y)
                    nx_s, ny_s, snap_pts = _snappar_ponta_seta_mundo(wx, wy)
                    it_s["seta_alvo"] = [nx_s, ny_s]
                    it_s["seta_manual"] = True
                    it_s["alterado"] = True
                    inv_org["drag_seta_snap_pilar"] = snap_pts
                    _redesenhar()
                return
            it = inv_org["drag_item"]
            if it is None:
                return
            if not inv_org["drag_moved"] and math.hypot(ev.x - inv_org["drag_sx"], ev.y - inv_org["drag_sy"]) >= 3.0:
                inv_org["drag_moved"] = True
            if inv_org["drag_moved"]:
                wx, wy = _s2w(ev.x, ev.y)
                dwx = wx - inv_org["drag_wx0"]
                dwy = wy - inv_org["drag_wy0"]
                for x in inv_org["drag_grupo"]:
                    x["x"] = round(x["_ox"] + dwx, 2)
                    x["y"] = round(x["_oy"] + dwy, 2)
                    x["alterado"] = True
                    if x is not it and not x.get("seta_manual"):
                        x["seta_alvo"] = None
                # Se a ponta da seta ja foi conectada manualmente a um pilar/alvo, mantem fixa la;
                # caso contrario calcula seta oficial automatica quando arrasta longe da origem (>= 28 cm)
                if not it.get("seta_manual"):
                    anc = _org_ancora_seta(it)
                    obb_it = _org_obb(it, folga=0.0)
                    dist_anc = math.hypot(obb_it[0] - anc[0], obb_it[1] - anc[1])
                    if dist_anc >= 28.0:
                        it["seta_alvo"] = anc
                    elif dist_anc < 24.0:
                        it["seta_alvo"] = None
                _redesenhar()

        def _on_org_up(ev):
            if cam["pan_ativo"]:
                _on_pan_up(ev)
                return
            if inv_org["drag_seta_item"] is not None:
                if inv_org["drag_moved"] and inv_org["drag_snap"]:
                    undo_stack.append({"tipo": "org_snap", "itens": inv_org["drag_snap"]})
                inv_org["drag_seta_item"] = None
                inv_org["drag_seta_snap_pilar"] = None
                inv_org["drag_snap"] = []
                inv_org["drag_moved"] = False
                _redesenhar()
                return
            if inv_org["drag_item"] is not None:
                if inv_org["drag_moved"] and inv_org["drag_snap"]:
                    undo_stack.append({"tipo": "org_snap", "itens": inv_org["drag_snap"]})
                inv_org["drag_item"] = None
                inv_org["drag_grupo"] = []
                inv_org["drag_snap"] = []
                inv_org["drag_moved"] = False
                _redesenhar()

        def _atualizar_ponto_final_livre(ev_x, ev_y, shift_pressed=False):
            wx_l, wy_l = _s2w(ev_x, ev_y)
            sx_w, sy_w, sn_tp = _snappar_ponto_mundo(wx_l, wy_l, max_px=13.0, incluir_cotas=True)
            c1_anc = _achar_cota_ancora_em(sx_w, sy_w) if sn_tp == "cota" else None
            c0_anc = cam["livre_cota0"]
            w0x, w0y = cam["livre_w0"]
            w0_eff = (w0x, w0y)
            w1_eff = (sx_w, sy_w)
            guia_c = None
            eixo_g = None

            colin_ok = False
            if bool(var_livre_grudar.get()):
                # Caso A: comecou grudado em uma cota -> iman colinear projeta ponta final na mesma reta
                if c0_anc is not None and c1_anc is None:
                    c_ref, p_ref, uxc, uyc = c0_anc
                    vx_d, vy_d = sx_w - w0x, sy_w - w0y
                    d_d = math.hypot(vx_d, vy_d)
                    if d_d >= 10.0:
                        proj = vx_d * uxc + vy_d * uyc
                        perp = abs(-vx_d * uyc + vy_d * uxc)
                        if abs(proj) > 1e-4 and math.degrees(math.atan2(perp, abs(proj))) <= 8.0:
                            w1_eff = (round(w0x + proj * uxc, 2), round(w0y + proj * uyc, 2))
                            guia_c = c_ref
                            colin_ok = True
                # Caso B: terminou grudado em uma cota -> iman colinear alinha ponta inicial na reta dela!
                elif c1_anc is not None and c0_anc is None:
                    c_ref, p_ref, uxc, uyc = c1_anc
                    vx_d, vy_d = w0x - sx_w, w0y - sy_w
                    d_d = math.hypot(vx_d, vy_d)
                    if d_d >= 10.0:
                        proj = vx_d * uxc + vy_d * uyc
                        perp = abs(-vx_d * uyc + vy_d * uxc)
                        if abs(proj) > 1e-4 and math.degrees(math.atan2(perp, abs(proj))) <= 8.0:
                            w0_eff = (round(sx_w + proj * uxc, 2), round(sy_w + proj * uyc, 2))
                            guia_c = c_ref
                            colin_ok = True
                elif c0_anc is not None and c1_anc is not None:
                    guia_c = c0_anc[0]
                    colin_ok = True

            if not colin_ok:
                w1_eff, eixo_g = _aplicar_trava_direcao_livre(w0_eff[0], w0_eff[1], sx_w, sy_w, shift_pressed=shift_pressed)

            cam["livre_w0_eff"] = w0_eff
            cam["livre_w1"] = w1_eff
            cam["livre_cota1"] = c1_anc
            cam["livre_guia"] = guia_c
            cam["livre_eixo_guia"] = eixo_g
            cam["snap_cur"] = (w1_eff[0], w1_eff[1], sn_tp) if sn_tp is not None else None
            _redesenhar()

        def _finalizar_linha_livre():
            cam["livre_ativo"] = False
            cam["livre_dois_cliques"] = False
            cam["snap_cur"] = None
            wx0, wy0 = cam["livre_w0_eff"]
            wx1, wy1 = cam["livre_w1"]
            c0_anc = cam["livre_cota0"]
            c1_anc = cam["livre_cota1"]
            cam["livre_cota0"] = None
            cam["livre_cota1"] = None
            cam["livre_guia"] = None
            cam["livre_eixo_guia"] = None
            dx_f, dy_f = wx1 - wx0, wy1 - wy0
            span_f = math.hypot(dx_f, dy_f)
            if span_f >= 5.0:
                ux_f, uy_f = dx_f / span_f, dy_f / span_f
                estado["seq_int"] += 1
                grp_f = "int_livre_%d" % estado["seq_int"]
                tag_dest = "interno_manual" if estado["modo"] == "interno_manual" else "interno"
                vis_at = _cotas_do_modo_atual()
                grps_colin = []
                orient_colin = None
                ponte_ini = None
                ponte_fim = None

                if bool(var_livre_grudar.get()):
                    # 1) Verifica cotas grudadas diretamente nas pontas p0 / p1 e se sao colineares
                    for anc in (c0_anc, c1_anc):
                        if anc is None:
                            continue
                        c_ref, _p_ref, uxc, uyc = anc
                        cos_a = abs(ux_f * uxc + uy_f * uyc)
                        if cos_a >= math.cos(math.radians(5.0)):
                            g_r = c_ref.get("grupo") or ""
                            if g_r and g_r not in grps_colin:
                                grps_colin.append(g_r)
                            if orient_colin is None:
                                orient_colin = c_ref.get("orient")
                    # 2) Tambem detecta cota colinear logo apos uma viga divisoria (6..55 cm) nas pontas!
                    for ce in vis_at:
                        if not ce.get("ativo", True) or ce.get("eh_geral"):
                            continue
                        p1e, p2e, _nxe, _nye = _pontos_linha_cota_mundo(ce)
                        ce_comp = math.hypot(p2e[0] - p1e[0], p2e[1] - p1e[1])
                        if ce_comp < 5.0:
                            continue
                        uxc, uyc = (p2e[0] - p1e[0]) / ce_comp, (p2e[1] - p1e[1]) / ce_comp
                        if abs(ux_f * uxc + uy_f * uyc) < math.cos(math.radians(4.0)):
                            continue
                        # Distancia perpendicular das pontas ate a reta de ce
                        d_perp = abs(-(wx0 - p1e[0]) * uyc + (wy0 - p1e[1]) * uxc)
                        if d_perp > 3.5:
                            continue
                        u_e1 = (p1e[0] - wx0) * ux_f + (p1e[1] - wy0) * uy_f
                        u_e2 = (p2e[0] - wx0) * ux_f + (p2e[1] - wy0) * uy_f
                        u_elo, u_ehi = (u_e1, u_e2) if u_e1 <= u_e2 else (u_e2, u_e1)
                        g_r = ce.get("grupo") or ""
                        # Encostando diretamente (<= 3.5 cm)
                        if abs(u_ehi) <= 3.5 or abs(u_elo - span_f) <= 3.5:
                            if g_r and g_r not in grps_colin:
                                grps_colin.append(g_r)
                            if orient_colin is None:
                                orient_colin = ce.get("orient")
                        # Separado por uma viga divisoria (6..55 cm)
                        elif bool(var_livre_esp.get()):
                            if -55.0 <= u_ehi <= -6.0 and (ponte_ini is None or abs(u_ehi) < abs(ponte_ini[0])):
                                ponte_ini = (u_ehi, 0.0, g_r, ce.get("orient"))
                            elif 6.0 <= (u_elo - span_f) <= 55.0 and (ponte_fim is None or (u_elo - span_f) < (ponte_fim[1] - span_f)):
                                ponte_fim = (span_f, u_elo, g_r, ce.get("orient"))

                if ponte_ini is not None and ponte_ini[2] and ponte_ini[2] not in grps_colin:
                    grps_colin.append(ponte_ini[2])
                    if orient_colin is None:
                        orient_colin = ponte_ini[3]
                if ponte_fim is not None and ponte_fim[2] and ponte_fim[2] not in grps_colin:
                    grps_colin.append(ponte_fim[2])
                    if orient_colin is None:
                        orient_colin = ponte_fim[3]

                if grps_colin:
                    grp_f = grps_colin[0]

                trechos = _cortar_espessuras_linha_livre(wx0, wy0, wx1, wy1) if bool(var_livre_esp.get()) else [(0.0, span_f)]
                if ponte_ini is not None:
                    trechos = [(ponte_ini[0], ponte_ini[1])] + trechos
                if ponte_fim is not None:
                    trechos = trechos + [(ponte_fim[0], ponte_fim[1])]

                grp_ant = []
                if len(grps_colin) > 1:
                    outros_g = set(grps_colin[1:])
                    for ce in vis_at:
                        if ce.get("grupo") in outros_g:
                            grp_ant.append((ce, ce.get("grupo")))
                            ce["grupo"] = grp_f

                ids_novos = []
                for ua_t, ub_t in trechos:
                    if ub_t - ua_t < 4.0:
                        continue
                    px0_t = wx0 + ux_f * ua_t
                    py0_t = wy0 + uy_f * ua_t
                    px1_t = wx0 + ux_f * ub_t
                    py1_t = wy0 + uy_f * ub_t
                    nc = _montar_cota_segmento_livre(
                        px0_t, py0_t, px1_t, py1_t, grp_f, tag_dest, orient_forcada=orient_colin
                    )
                    nc["id"] = next_id_ref[0]
                    next_id_ref[0] += 1
                    _init_cota_meta(nc)
                    cotas_todas.append(nc)
                    ids_novos.append(nc["id"])
                if ids_novos:
                    undo_stack.append({"tipo": "add_ids", "ids": set(ids_novos), "grp_ant": grp_ant})
            _atualizar_toolbar_area()
            _redesenhar()

        def _on_mouse_move(ev):
            cam["last_mx"] = ev.x
            cam["last_my"] = ev.y
            if estado["modo"] == "inverter_organizar" or estado["modo_mover_texto"]:
                _on_org_move(ev, canvas, eh_canvas_dir=False)
                return
            if cam["ang2p_fase"] in (1, 2):
                if not cam["pan_ativo"]:
                    wx_m, wy_m = _s2w(ev.x, ev.y)
                    sx_w, sy_w, sn_tp = _snappar_ponto_mundo(wx_m, wy_m, max_px=13.0, incluir_cotas=True)
                    cam["snap_cur"] = (sx_w, sy_w, sn_tp) if sn_tp is not None else None
                    if cam["ang2p_fase"] == 2:
                        cam["ang2p_p1_cur"] = (sx_w, sy_w)
                    canvas.configure(cursor="crosshair")
                    _redesenhar()
                return
            if cam["livre_ativo"] and cam["livre_dois_cliques"]:
                if not cam["pan_ativo"]:
                    _atualizar_ponto_final_livre(ev.x, ev.y, shift_pressed=bool(ev.state & 0x0001))
                return
            if cam["drag_cota"] is not None or cam["pan_ativo"] or cam["box_ativo"] or cam["caneta_ativo"] or cam["linha_ativo"] or cam["livre_ativo"]:
                return
            f_at = _ferramenta_ativa()
            if f_at is not None:
                precisa_red = False
                if cam["hover_id"] is not None:
                    cam["hover_id"] = None
                    cam["hover_alvo"] = None
                    precisa_red = True
                if f_at == "linha_livre":
                    wx_m, wy_m = _s2w(ev.x, ev.y)
                    sx_w, sy_w, sn_tp = _snappar_ponto_mundo(wx_m, wy_m, max_px=13.0)
                    novo_sn = (sx_w, sy_w, sn_tp) if sn_tp is not None else None
                    if novo_sn != cam["snap_cur"]:
                        cam["snap_cur"] = novo_sn
                        precisa_red = True
                elif cam["snap_cur"] is not None:
                    cam["snap_cur"] = None
                    precisa_red = True
                if precisa_red:
                    _redesenhar()
                if f_at == "caneta":
                    canvas.configure(cursor="pencil")
                elif f_at == "laje":
                    canvas.configure(cursor="tcross")
                else:
                    canvas.configure(cursor="crosshair")
                return
            if cam["snap_cur"] is not None:
                cam["snap_cur"] = None
                _redesenhar()
            c, alvo = _achar_alvo_sob_mouse(ev.x, ev.y)
            novo_id = c["id"] if c is not None else None
            if novo_id != cam["hover_id"] or alvo != cam["hover_alvo"]:
                cam["hover_id"] = novo_id
                cam["hover_alvo"] = alvo
                if alvo in ("p1", "p2") and c is not None:
                    ori_c = c.get("orient", "H")
                    if ori_c == "H":
                        canvas.configure(cursor="sb_h_double_arrow")
                    elif ori_c == "V":
                        canvas.configure(cursor="sb_v_double_arrow")
                    else:
                        canvas.configure(cursor="sizing")
                elif alvo == "texto":
                    canvas.configure(cursor="fleur")
                elif alvo == "linha":
                    canvas.configure(cursor="hand2")
                else:
                    canvas.configure(cursor="crosshair")
                _redesenhar()

        def _on_left_down(ev):
            _fechar_sobrep_drop()
            _fechar_livre_drop()
            if estado["modo"] == "inverter_organizar" or estado["modo_mover_texto"]:
                _on_org_down(ev, eh_canvas_dir=False)
                return
            f_at = _ferramenta_ativa()
            if f_at == "caneta":
                cam["caneta_ativo"] = True
                cam["caneta_pts"] = [(ev.x, ev.y)]
                _redesenhar()
                return
            if f_at == "retangulo":
                cam["box_ativo"] = True
                cam["box_sx0"] = ev.x
                cam["box_sy0"] = ev.y
                cam["box_sx1"] = ev.x
                cam["box_sy1"] = ev.y
                _redesenhar()
                return
            if f_at == "linha":
                cam["linha_ativo"] = True
                cam["linha_sx0"] = ev.x
                cam["linha_sy0"] = ev.y
                cam["linha_sx1"] = ev.x
                cam["linha_sy1"] = ev.y
                _redesenhar()
                return
            if f_at == "linha_livre":
                wx_l, wy_l = _s2w(ev.x, ev.y)
                sx_w, sy_w, sn_tp = _snappar_ponto_mundo(wx_l, wy_l, max_px=13.0, incluir_cotas=True)
                if cam["ang2p_fase"] == 1:
                    cam["ang2p_p0"] = (sx_w, sy_w)
                    cam["ang2p_p1_cur"] = (sx_w, sy_w)
                    cam["ang2p_fase"] = 2
                    cam["snap_cur"] = (sx_w, sy_w, sn_tp) if sn_tp is not None else None
                    _atualizar_toolbar_area()
                    _redesenhar()
                    return
                if cam["ang2p_fase"] == 2 and cam["ang2p_p0"] is not None:
                    dx_a = sx_w - cam["ang2p_p0"][0]
                    dy_a = sy_w - cam["ang2p_p0"][1]
                    if math.hypot(dx_a, dy_a) >= 3.0:
                        ang_a = math.degrees(math.atan2(dy_a, dx_a)) % 180.0
                        if ang_a < 0.15 or ang_a > 179.85:
                            ang_a = 0.0
                        elif abs(ang_a - 90.0) < 0.15:
                            ang_a = 90.0
                        cam["livre_ang_ref"] = round(ang_a, 2)
                        cam["ang2p_fase"] = 0
                        cam["ang2p_p0"] = None
                        cam["ang2p_p1_cur"] = None
                        var_livre_dir.set("angulo2p")
                        _atualizar_toolbar_area()
                        _redesenhar()
                    return
                if cam["livre_ativo"] and cam["livre_dois_cliques"]:
                    _atualizar_ponto_final_livre(ev.x, ev.y, shift_pressed=bool(ev.state & 0x0001))
                    _finalizar_linha_livre()
                    return
                cam["livre_ativo"] = True
                cam["livre_dois_cliques"] = False
                cam["livre_sx0"] = ev.x
                cam["livre_sy0"] = ev.y
                cam["livre_w0"] = (sx_w, sy_w)
                cam["livre_w0_eff"] = (sx_w, sy_w)
                cam["livre_w1"] = (sx_w, sy_w)
                cam["livre_cota0"] = _achar_cota_ancora_em(sx_w, sy_w) if sn_tp == "cota" else None
                cam["livre_cota1"] = None
                cam["livre_guia"] = cam["livre_cota0"][0] if cam["livre_cota0"] is not None else None
                cam["livre_eixo_guia"] = None
                cam["snap_cur"] = (sx_w, sy_w, sn_tp) if sn_tp is not None else None
                _redesenhar()
                return
            if f_at == "laje":
                wx, wy = _s2w(ev.x, ev.y)
                try:
                    from cotas.modo_interno import calcular_cotas_clique_laje
                    estado["seq_int"] += 1
                    grp_b = "int_laje_%d" % estado["seq_int"]
                    tag_dest = "interno_manual" if estado["modo"] == "interno_manual" else "interno"
                    vis_at = _cotas_do_modo_atual()
                    novas = calcular_cotas_clique_laje(
                        pilares_bg, vigas_bg, wx, wy, bbox=bbox_bg,
                        grupo_base=grp_b, tag=tag_dest, cotas_existentes=vis_at
                    )
                    ids_novos = []
                    grp_ant = []
                    for nc in novas:
                        grps_u = nc.pop("_unificar_grupos", None)
                        if grps_u and len(grps_u) > 1:
                            g_alvo = grps_u[0]
                            outros_g = set(grps_u[1:])
                            for ce in vis_at:
                                if ce.get("grupo") in outros_g:
                                    grp_ant.append((ce, ce.get("grupo")))
                                    ce["grupo"] = g_alvo
                        nc["id"] = next_id_ref[0]
                        next_id_ref[0] += 1
                        _init_cota_meta(nc)
                        cotas_todas.append(nc)
                        ids_novos.append(nc["id"])
                    if ids_novos:
                        undo_stack.append({"tipo": "add_ids", "ids": set(ids_novos), "grp_ant": grp_ant})
                except Exception:
                    pass
                _redesenhar()
                return
            c, alvo = _achar_alvo_sob_mouse(ev.x, ev.y)
            cam["drag_cota"] = c
            cam["drag_alvo"] = alvo
            cam["drag_grupo"] = _grupo_cadeia_cota(c) if (c is not None and alvo == "linha") else []
            cam["drag_moved"] = False
            cam["drag_sx"] = ev.x
            cam["drag_sy"] = ev.y
            wx, wy = _s2w(ev.x, ev.y)
            cam["drag_wx0"] = wx
            cam["drag_wy0"] = wy
            if c is not None and alvo == "texto":
                cam["drag_tx_off0"] = (float(c.get("tx_off_x", 0.0)), float(c.get("tx_off_y", 0.0)), bool(c.get("txt_movido", False)))
            elif c is not None and alvo in ("p1", "p2"):
                cam["drag_resize0"] = (
                    c["x1"], c["y1"], c["x2"], c["y2"], c["x3"], c["y3"],
                    c.get("txt_exato", ""), c.get("txt_arred", "")
                )
            for ci in cam["drag_grupo"]:
                ci["_dx3"] = ci["x3"]
                ci["_dy3"] = ci["y3"]

        def _on_left_drag(ev):
            if estado["modo"] == "inverter_organizar" or estado["modo_mover_texto"]:
                _on_org_drag(ev)
                return
            if cam["ang2p_fase"] in (1, 2):
                return
            if cam["livre_ativo"]:
                _atualizar_ponto_final_livre(ev.x, ev.y, shift_pressed=bool(ev.state & 0x0001))
                return
            if cam["linha_ativo"]:
                cam["linha_sx1"] = ev.x
                cam["linha_sy1"] = ev.y
                _redesenhar()
                return
            if cam["caneta_ativo"]:
                if not cam["caneta_pts"] or math.hypot(ev.x - cam["caneta_pts"][-1][0], ev.y - cam["caneta_pts"][-1][1]) >= 4.0:
                    cam["caneta_pts"].append((ev.x, ev.y))
                    _redesenhar()
                return
            if cam["box_ativo"]:
                cam["box_sx1"] = ev.x
                cam["box_sy1"] = ev.y
                _redesenhar()
                return
            c = cam["drag_cota"]
            if c is None:
                return
            if not cam["drag_moved"] and math.hypot(ev.x - cam["drag_sx"], ev.y - cam["drag_sy"]) >= 4.0:
                cam["drag_moved"] = True
            if cam["drag_moved"]:
                wx, wy = _s2w(ev.x, ev.y)
                dwx = wx - cam["drag_wx0"]
                dwy = wy - cam["drag_wy0"]
                if cam["drag_alvo"] == "texto":
                    ox0, oy0, _m0 = cam["drag_tx_off0"]
                    c["tx_off_x"] = round(ox0 + dwx, 2)
                    c["tx_off_y"] = round(oy0 + dwy, 2)
                    c["txt_movido"] = True
                    c["ativo"] = True
                elif cam["drag_alvo"] in ("p1", "p2") and cam["drag_resize0"] is not None:
                    sx_w, sy_w, sn_tp = _snappar_ponto_mundo(wx, wy, max_px=11.0)
                    cam["snap_cur"] = (sx_w, sy_w, sn_tp) if sn_tp is not None else None
                    ox1, oy1, ox2, oy2, ox3, oy3, _te, _ta = cam["drag_resize0"]
                    ori_c = c.get("orient", "H")
                    if ori_c == "H":
                        if cam["drag_alvo"] == "p1":
                            nx1 = sx_w
                            if ox1 <= ox2:
                                nx1 = min(nx1, ox2 - 5.0)
                            else:
                                nx1 = max(nx1, ox2 + 5.0)
                            c["x1"] = round(nx1, 2)
                            c["x2"] = ox2
                        else:
                            nx2 = sx_w
                            if ox2 >= ox1:
                                nx2 = max(nx2, ox1 + 5.0)
                            else:
                                nx2 = min(nx2, ox1 - 5.0)
                            c["x1"] = ox1
                            c["x2"] = round(nx2, 2)
                        c["x3"] = round(0.5 * (c["x1"] + c["x2"]), 2)
                        span_n = abs(c["x2"] - c["x1"])
                    elif ori_c == "V":
                        if cam["drag_alvo"] == "p1":
                            ny1 = sy_w
                            if oy1 <= oy2:
                                ny1 = min(ny1, oy2 - 5.0)
                            else:
                                ny1 = max(ny1, oy2 + 5.0)
                            c["y1"] = round(ny1, 2)
                            c["y2"] = oy2
                        else:
                            ny2 = sy_w
                            if oy2 >= oy1:
                                ny2 = max(ny2, oy1 + 5.0)
                            else:
                                ny2 = min(ny2, oy1 - 5.0)
                            c["y1"] = oy1
                            c["y2"] = round(ny2, 2)
                        c["y3"] = round(0.5 * (c["y1"] + c["y2"]), 2)
                        span_n = abs(c["y2"] - c["y1"])
                    else:
                        comp0 = math.hypot(ox2 - ox1, oy2 - oy1)
                        if comp0 > 1e-4:
                            ux_a, uy_a = (ox2 - ox1) / comp0, (oy2 - oy1) / comp0
                            if cam["drag_alvo"] == "p1":
                                proj = (ox2 - sx_w) * ux_a + (oy2 - sy_w) * uy_a
                                novo_c = max(5.0, proj)
                                nx1 = ox2 - novo_c * ux_a
                                ny1 = oy2 - novo_c * uy_a
                                c["x1"], c["y1"] = round(nx1, 2), round(ny1, 2)
                                c["x2"], c["y2"] = ox2, oy2
                                c["x3"] = round(ox3 + 0.5 * (nx1 - ox1), 2)
                                c["y3"] = round(oy3 + 0.5 * (ny1 - oy1), 2)
                                span_n = novo_c
                            else:
                                proj = (sx_w - ox1) * ux_a + (sy_w - oy1) * uy_a
                                novo_c = max(5.0, proj)
                                nx2 = ox1 + novo_c * ux_a
                                ny2 = oy1 + novo_c * uy_a
                                c["x1"], c["y1"] = ox1, oy1
                                c["x2"], c["y2"] = round(nx2, 2), round(ny2, 2)
                                c["x3"] = round(ox3 + 0.5 * (nx2 - ox2), 2)
                                c["y3"] = round(oy3 + 0.5 * (ny2 - oy2), 2)
                                span_n = novo_c
                        else:
                            span_n = 5.0
                    c["txt_exato"] = formatar_valor_cota(round(span_n, 1))
                    c["txt_arred"] = formatar_valor_cota(arredondar_valor_cota(span_n))
                    c["ativo"] = True
                else:
                    for ci in cam["drag_grupo"]:
                        if ci["orient"] == "H":
                            ci["y3"] = round(ci["_dy3"] + dwy, 2)
                        elif ci["orient"] == "V":
                            ci["x3"] = round(ci["_dx3"] + dwx, 2)
                        else:
                            _p1, _p2, nx, ny = _pontos_linha_cota_mundo(ci)
                            proj = dwx * nx + dwy * ny
                            ci["x3"] = round(ci["_dx3"] + proj * nx, 2)
                            ci["y3"] = round(ci["_dy3"] + proj * ny, 2)
                        ci["ativo"] = True
                _redesenhar()

        def _on_left_up(ev):
            if estado["modo"] == "inverter_organizar" or estado["modo_mover_texto"]:
                _on_org_up(ev)
                return
            if cam["ang2p_fase"] in (1, 2):
                return
            if cam["livre_ativo"]:
                if cam["livre_dois_cliques"]:
                    return
                if math.hypot(ev.x - cam["livre_sx0"], ev.y - cam["livre_sy0"]) < 8.0:
                    cam["livre_dois_cliques"] = True
                    _atualizar_toolbar_area()
                    _redesenhar()
                    return
                _finalizar_linha_livre()
                return

            if cam["linha_ativo"]:
                cam["linha_ativo"] = False
                sx0, sy0, sx1, sy1 = cam["linha_sx0"], cam["linha_sy0"], ev.x, ev.y
                if math.hypot(sx1 - sx0, sy1 - sy0) >= 8.0:
                    wx0, wy0 = _s2w(sx0, sy0)
                    wx1, wy1 = _s2w(sx1, sy1)
                    try:
                        from cotas.modo_interno import calcular_cotas_linha_interna
                        estado["seq_int"] += 1
                        grp_nm = "int_lin_%d" % estado["seq_int"]
                        tag_dest = "interno_manual" if estado["modo"] == "interno_manual" else "interno"
                        novas = calcular_cotas_linha_interna(
                            pilares_bg, vigas_bg, wx0, wy0, wx1, wy1,
                            bbox=bbox_bg, grupo=grp_nm, tag=tag_dest
                        )
                        ids_novos = []
                        for nc in novas:
                            nc["id"] = next_id_ref[0]
                            next_id_ref[0] += 1
                            _init_cota_meta(nc)
                            cotas_todas.append(nc)
                            ids_novos.append(nc["id"])
                        if ids_novos:
                            undo_stack.append({"tipo": "add_ids", "ids": set(ids_novos)})
                    except Exception:
                        pass
                _redesenhar()
                return

            if cam["caneta_ativo"]:
                cam["caneta_ativo"] = False
                pts_tela = list(cam["caneta_pts"])
                cam["caneta_pts"] = []
                if len(pts_tela) >= 3:
                    poly_w = [_s2w(px, py) for px, py in pts_tela]
                    try:
                        from cotas.modo_perimetro import calcular_cotas_laco_geometria
                        estado["seq_area"] += 1
                        grp_nm = "caneta_%d" % estado["seq_area"]
                        novas, _ang = calcular_cotas_laco_geometria(
                            pilares_bg,
                            vigas_bg,
                            poly_w,
                            x_cota=None, y_cota=None,
                            centro_global=centro_planta,
                            incluir_geral=True,
                            grupo=grp_nm,
                        )
                        ids_novos = []
                        tag_dest = "perim_auto" if estado["modo"] in ("perimetro_auto", "completo") else "perim_area"
                        for nc in novas:
                            nc["id"] = next_id_ref[0]
                            next_id_ref[0] += 1
                            nc["tag"] = tag_dest
                            nc["x3_orig"] = nc["x3"]
                            nc["y3_orig"] = nc["y3"]
                            nc["tx_off_x"] = 0.0
                            nc["tx_off_y"] = 0.0
                            nc["txt_movido"] = False
                            cotas_todas.append(nc)
                            ids_novos.append(nc["id"])
                        if ids_novos:
                            undo_stack.append({"tipo": "add_ids", "ids": set(ids_novos)})
                    except Exception:
                        pass
                _redesenhar()
                return

            if cam["box_ativo"]:
                cam["box_ativo"] = False
                sx0, sy0, sx1, sy1 = cam["box_sx0"], cam["box_sy0"], ev.x, ev.y
                if abs(sx1 - sx0) >= 8 and abs(sy1 - sy0) >= 8:
                    wx0, wy0 = _s2w(sx0, sy0)
                    wx1, wy1 = _s2w(sx1, sy1)
                    try:
                        from cotas.modo_perimetro import calcular_cotas_trecho_geometria
                        estado["seq_area"] += 1
                        grp_nm = "area_%d" % estado["seq_area"]
                        novas, _ang = calcular_cotas_trecho_geometria(
                            pilares_bg,
                            vigas_bg,
                            wx0, wy0, wx1, wy1,
                            x_cota=None, y_cota=None,
                            centro_global=centro_planta,
                            incluir_geral=True,
                            grupo=grp_nm,
                        )
                        ids_novos = []
                        tag_dest = "perim_auto" if estado["modo"] in ("perimetro_auto", "completo") else "perim_area"
                        for nc in novas:
                            nc["id"] = next_id_ref[0]
                            next_id_ref[0] += 1
                            nc["tag"] = tag_dest
                            nc["x3_orig"] = nc["x3"]
                            nc["y3_orig"] = nc["y3"]
                            nc["tx_off_x"] = 0.0
                            nc["tx_off_y"] = 0.0
                            nc["txt_movido"] = False
                            cotas_todas.append(nc)
                            ids_novos.append(nc["id"])
                        if ids_novos:
                            undo_stack.append({"tipo": "add_ids", "ids": set(ids_novos)})
                    except Exception:
                        pass
                _redesenhar()
                return

            c = cam["drag_cota"]
            alvo_drag = cam["drag_alvo"]
            grp_drag = list(cam["drag_grupo"])
            foi_drag = cam["drag_moved"]
            res0 = cam["drag_resize0"]
            cam["drag_cota"] = None
            cam["drag_alvo"] = None
            cam["drag_grupo"] = []
            cam["drag_moved"] = False
            cam["drag_resize0"] = None
            if cam["snap_cur"] is not None:
                cam["snap_cur"] = None
                _redesenhar()
            if c is not None:
                if foi_drag and alvo_drag == "texto":
                    ox0, oy0, m0 = cam["drag_tx_off0"]
                    undo_stack.append({"tipo": "move_txt", "cota": c, "ox": ox0, "oy": oy0, "mov": m0})
                elif foi_drag and alvo_drag in ("p1", "p2") and res0 is not None:
                    undo_stack.append({"tipo": "resize", "cota": c, "orig": res0})
                elif foi_drag and grp_drag:
                    snap_pos = [(ci, ci.get("_dx3", ci["x3"]), ci.get("_dy3", ci["y3"])) for ci in grp_drag]
                    undo_stack.append({"tipo": "move", "itens": snap_pos})
                elif (not foi_drag) and estado["modo_ocultar"]:
                    ant = bool(c.get("ativo", True))
                    c["ativo"] = not ant
                    undo_stack.append({"tipo": "toggle", "cota": c, "anterior": ant})
                    _redesenhar()
                elif not foi_drag:
                    cam["sel_id"] = None if cam["sel_id"] == c["id"] else c["id"]
                    _redesenhar()
            else:
                if cam["sel_id"] is not None:
                    cam["sel_id"] = None
                    _redesenhar()

        def _on_pan_down(ev):
            cam["pan_ativo"] = True
            cam["pan_sx"] = ev.x
            cam["pan_sy"] = ev.y
            cam["pan_ox"] = cam["ox"]
            cam["pan_oy"] = cam["oy"]
            canvas.configure(cursor="fleur")

        def _on_pan_drag(ev):
            if not cam["pan_ativo"]:
                return
            cam["ox"] = cam["pan_ox"] + (ev.x - cam["pan_sx"])
            cam["oy"] = cam["pan_oy"] + (ev.y - cam["pan_sy"])
            _redesenhar()

        def _on_pan_up(ev):
            cam["pan_ativo"] = False
            canvas.configure(cursor="crosshair")

        def _on_wheel(ev):
            fator = 1.18 if ev.delta > 0 else (1.0 / 1.18)
            novo_sc = max(0.02, min(15.0, cam["scale"] * fator))
            wx, wy = _s2w(ev.x, ev.y)
            cam["scale"] = novo_sc
            cam["ox"] = ev.x - wx * novo_sc
            cam["oy"] = ev.y + wy * novo_sc
            _redesenhar()

        def _desfazer_passo(_evt=None):
            if not undo_stack:
                return
            acao = undo_stack.pop()
            tp = acao.get("tipo")
            if tp == "add_ids":
                ids_rem = acao["ids"]
                cotas_todas[:] = [c for c in cotas_todas if c["id"] not in ids_rem]
                for ci, og in (acao.get("grp_ant") or []):
                    ci["grupo"] = og
            elif tp == "toggle":
                acao["cota"]["ativo"] = acao["anterior"]
            elif tp == "move":
                for ci, ox3, oy3 in acao["itens"]:
                    ci["x3"] = ox3
                    ci["y3"] = oy3
            elif tp == "move_txt":
                acao["cota"]["tx_off_x"] = acao["ox"]
                acao["cota"]["tx_off_y"] = acao["oy"]
                acao["cota"]["txt_movido"] = acao["mov"]
            elif tp == "resize":
                ox1, oy1, ox2, oy2, ox3, oy3, te, ta = acao["orig"]
                ci = acao["cota"]
                ci["x1"], ci["y1"], ci["x2"], ci["y2"] = ox1, oy1, ox2, oy2
                ci["x3"], ci["y3"] = ox3, oy3
                ci["txt_exato"], ci["txt_arred"] = te, ta
            elif tp == "clear_areas":
                cotas_todas.extend(acao["removidas"])
            elif tp == "batch_resolver":
                for ci, ox3, oy3, tox, toy, tmov in acao["itens"]:
                    ci["x3"] = ox3
                    ci["y3"] = oy3
                    ci["tx_off_x"] = tox
                    ci["tx_off_y"] = toy
                    ci["txt_movido"] = tmov
                for row_o in (acao.get("org_itens") or []):
                    xi, ox, oy, oang, oalt, oseta, oemp = row_o[:7]
                    osman = row_o[7] if len(row_o) > 7 else False
                    xi["x"] = ox
                    xi["y"] = oy
                    xi["ang"] = oang
                    xi["alterado"] = oalt
                    xi["seta_alvo"] = list(oseta) if isinstance(oseta, (list, tuple)) else None
                    xi["empilhado"] = oemp
                    xi["seta_manual"] = osman
            elif tp == "org_snap":
                for row_o in acao["itens"]:
                    xi, ox, oy, oang, oalt, oseta, oemp = row_o[:7]
                    osman = row_o[7] if len(row_o) > 7 else False
                    xi["x"] = ox
                    xi["y"] = oy
                    xi["ang"] = oang
                    xi["alterado"] = oalt
                    xi["seta_alvo"] = list(oseta) if isinstance(oseta, (list, tuple)) else None
                    xi["empilhado"] = oemp
                    xi["seta_manual"] = osman
            _redesenhar()

        def _restaurar_todas():
            if estado["modo"] == "inverter_organizar":
                for x in org_itens:
                    x["x"] = x["x_v2"]
                    x["y"] = x["y_v2"]
                    x["ang"] = x["ang_v2"]
                    x["alterado"] = x["alt_v2"]
                    x["seta_alvo"] = list(x["seta_v2"]) if isinstance(x.get("seta_v2"), (list, tuple)) else None
                    x["seta_manual"] = False
                    x["empilhado"] = False
                inv_org["hover_id"] = None
                inv_org["hover_seta_id"] = None
                undo_stack.clear()
                _redesenhar()
                return
            for c in cotas_todas:
                c["ativo"] = True
                if "x1_orig" in c:
                    c["x1"] = c["x1_orig"]
                    c["y1"] = c["y1_orig"]
                    c["x2"] = c["x2_orig"]
                    c["y2"] = c["y2_orig"]
                    c["txt_exato"] = c.get("txt_exato_orig", c.get("txt_exato", ""))
                    c["txt_arred"] = c.get("txt_arred_orig", c.get("txt_arred", ""))
                c["x3"] = c["x3_orig"]
                c["y3"] = c["y3_orig"]
                c["tx_off_x"] = 0.0
                c["tx_off_y"] = 0.0
                c["txt_movido"] = False
            for x in orig_text_itens:
                x["x"] = x["x_orig"]
                x["y"] = x["y_orig"]
                x["ang"] = x["ang_orig"]
                x["alterado"] = False
                x["seta_alvo"] = None
                x["seta_manual"] = False
                x["empilhado"] = False
            inv_org["hover_id"] = None
            inv_org["hover_seta_id"] = None
            undo_stack.clear()
            _redesenhar()

        def _limpar_areas():
            rem = [c for c in cotas_todas if c.get("tag") == "perim_area"]
            if rem:
                undo_stack.append({"tipo": "clear_areas", "removidas": rem})
                cotas_todas[:] = [c for c in cotas_todas if c.get("tag") != "perim_area"]
                _redesenhar()

        def _limpar_internas():
            rem = [c for c in cotas_todas if c.get("tag") == "interno_manual"]
            if rem:
                undo_stack.append({"tipo": "clear_areas", "removidas": rem})
                cotas_todas[:] = [c for c in cotas_todas if c.get("tag") != "interno_manual"]
                _redesenhar()

        def _set_ferr_area(f_nm):
            estado["modo_ocultar"] = False
            estado["modo_mover_texto"] = False
            estado["ferramenta_texto_cota"] = None
            estado["ferramenta_area"] = f_nm
            _atualizar_toolbar_area()
            _redesenhar()

        def _set_ferr_int(f_nm):
            _cancelar_ang2p_e_2c()
            estado["modo_ocultar"] = False
            estado["modo_mover_texto"] = False
            estado["ferramenta_texto_cota"] = None
            estado["ferramenta_int"] = f_nm
            _atualizar_toolbar_area()
            _redesenhar()

        def _toggle_modo_ocultar():
            _cancelar_ang2p_e_2c()
            estado["modo_ocultar"] = not estado["modo_ocultar"]
            if estado["modo_ocultar"]:
                estado["modo_mover_texto"] = False
                estado["ferramenta_texto_cota"] = None
                estado["ferramenta_extra"] = None
            _atualizar_toolbar_area()
            _redesenhar()

        def _toggle_ferr_texto_cota(f_txt):
            _cancelar_ang2p_e_2c()
            if estado["ferramenta_texto_cota"] == f_txt:
                estado["ferramenta_texto_cota"] = None
                estado["modo_mover_texto"] = False
                inv_org["hover_id"] = None
                inv_org["hover_seta_id"] = None
            else:
                estado["ferramenta_texto_cota"] = f_txt
                estado["modo_mover_texto"] = True
                estado["modo_ocultar"] = False
                estado["ferramenta_extra"] = None
            _atualizar_toolbar_area()
            _redesenhar()

        def _toggle_modo_mover_texto():
            _toggle_ferr_texto_cota("mover")

        def _toggle_extra(f_nm):
            _cancelar_ang2p_e_2c()
            if estado["ferramenta_extra"] == f_nm:
                estado["ferramenta_extra"] = None
            else:
                estado["ferramenta_extra"] = f_nm
                estado["modo_ocultar"] = False
                estado["modo_mover_texto"] = False
                estado["ferramenta_texto_cota"] = None
            _atualizar_toolbar_area()
            _redesenhar()

        def _toggle_achar_sobrep():
            estado["achar_sobrep"] = not estado["achar_sobrep"]
            _redesenhar()

        def _resolver_sobreposicoes_org():
            """
            Tenta resolver cada sobreposicao ativa do modo Inverter e Organizar movendo
            o bloco/texto apenas poucos cm (respeitando os filtros marcados no dropdown
            e a trava absoluta de <= 2 cm nos pilares).
            Se nao houver espaco livre proximo, deixa intacto para ajuste manual.
            Suporta desfazer inteiro via Ctrl+Z.
            """
            _fechar_sobrep_drop()
            if inv_org["estado"] != "pronto" or inv_org["ver_antes"] or not org_itens:
                return

            cats_on = _org_cats_ativas()
            chk_txt = bool(var_org_sob_txt.get())
            chk_pil = bool(var_org_sob_pilar.get())
            chk_vl_vig = bool(var_org_sob_vl_viga.get())
            chk_p_vig = bool(var_org_sob_p_viga.get())
            chk_corte = bool(var_org_sob_corte.get()) and bool(var_flt_cortes.get())
            chk_cota = bool(var_org_sob_cota.get()) and bool(var_flt_exist.get())

            vis_it = [it for it in org_itens if it["cat"] in cats_on]
            if not vis_it:
                return

            def _obb_em(it, px, py, ang_p, folga=0.6):
                wt, _ = medir_texto_tqs(it["txt"], it["h"])
                wt = max(it["h"] * 0.5, wt)
                rad = math.radians(ang_p)
                ux, uy = math.cos(rad), math.sin(rad)
                vx, vy = -uy, ux
                cx = px + 0.5 * wt * ux + 0.5 * it["h"] * vx
                cy = py + 0.5 * wt * uy + 0.5 * it["h"] * vy
                return _criar_obb(cx, cy, 0.5 * wt + folga, 0.5 * it["h"] + folga, ang_p)

            obbs_map = {it["id"]: _obb_em(it, it["x"], it["y"], it["ang"], 0.6) for it in vis_it}
            obbs_j_map = {it["id"]: _obb_em(it, it["x"], it["y"], it["ang"], 0.0) for it in vis_it}

            def _item_colide(it, obb, obb_j, ids_ignorar):
                cat_i = it.get("cat", "O")
                if chk_txt:
                    gi = it.get("grupo")
                    for outro in vis_it:
                        oid = outro["id"]
                        if oid in ids_ignorar:
                            continue
                        mesmo_grp = bool(gi and gi == outro.get("grupo"))
                        if mesmo_grp:
                            if _obb_colide_obb(obb_j, obbs_j_map[oid]):
                                return True
                        else:
                            if _obb_colide_obb(obb, obbs_map[oid]):
                                return True
                if chk_pil:
                    for pts, paabb, _pcx, _pcy in pilares_col:
                        if _poly_colide_obb(pts, paabb, obb):
                            return True
                testar_viga = (chk_p_vig if cat_i == "P" else chk_vl_vig)
                if testar_viga:
                    for vx1, vy1, vx2, vy2, vaabb in vigas_col:
                        if _seg_colide_obb(vx1, vy1, vx2, vy2, vaabb, obb):
                            return True
                if chk_corte and cortes_col:
                    for cx1, cy1, cx2, cy2, caabb in cortes_col:
                        if _seg_colide_obb(cx1, cy1, cx2, cy2, caabb, obb):
                            return True
                if chk_cota and exist_txt_col:
                    for eobb in exist_txt_col:
                        if _obb_colide_obb(obb, eobb):
                            return True
                return False

            def _grupo_livre_em(pos_list, ids_g):
                obbs_cand = []
                obbs_j_cand = []
                for xi, px, py, ang_p in pos_list:
                    o = _obb_em(xi, px, py, ang_p, 0.6)
                    oj = _obb_em(xi, px, py, ang_p, 0.0)
                    if _item_colide(xi, o, oj, ids_g):
                        return False, None, None
                    obbs_cand.append((xi, o))
                    obbs_j_cand.append((xi, oj))
                # Garante que os membros do proprio bloco tambem nao colidem entre si
                if chk_txt and len(obbs_j_cand) > 1:
                    for i in range(len(obbs_j_cand)):
                        for j in range(i + 1, len(obbs_j_cand)):
                            if _obb_colide_obb(obbs_j_cand[i][1], obbs_j_cand[j][1]):
                                return False, None, None
                return True, obbs_cand, obbs_j_cand

            # Agrupa itens visiveis em blocos logicos
            blocos_ord = []
            vistos_grp = set()
            for it in vis_it:
                gkey = it.get("grupo") or ("__solo_%d" % it["id"])
                if gkey in vistos_grp:
                    continue
                vistos_grp.add(gkey)
                grp = [x for x in vis_it if (x.get("grupo") or ("__solo_%d" % x["id"])) == gkey]
                blocos_ord.append(grp)

            # Resolve vigas e lajes primeiro (mais liberdade), depois pilares (<= 2 cm)
            ordem_cat = {"V": 0, "L": 1, "O": 2, "P": 3}
            blocos_ord.sort(key=lambda g: ordem_cat.get(g[0].get("cat", "O"), 2))

            snap_antes = _snap_org_grupo(vis_it)
            resolvidos = 0
            dirs_8 = [
                (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0),
                (0.707, 0.707), (-0.707, 0.707), (0.707, -0.707), (-0.707, -0.707),
            ]
            dirs_16 = dirs_8 + [
                (0.924, 0.383), (-0.924, 0.383), (0.924, -0.383), (-0.924, -0.383),
                (0.383, 0.924), (-0.383, 0.924), (0.383, -0.924), (-0.383, -0.924),
            ]

            def _aplicar_pos(pos_list, obbs_c, obbs_jc):
                for xi, px, py, ang_p in pos_list:
                    xi["x"] = round(px, 2)
                    xi["y"] = round(py, 2)
                    xi["ang"] = round(ang_p, 2)
                    xi["alterado"] = True
                for xi, o in obbs_c:
                    obbs_map[xi["id"]] = o
                for xi, oj in obbs_jc:
                    obbs_j_map[xi["id"]] = oj

            for grp in blocos_ord:
                ids_g = {x["id"] for x in grp}
                # Checa se algum item deste bloco tem sobreposicao ativa
                itens_col = [
                    x for x in grp
                    if _item_colide(x, obbs_map[x["id"]], obbs_j_map[x["id"]], {x["id"]})
                ]
                if not itens_col:
                    continue

                cat_g = grp[0].get("cat", "O")
                achou = False

                if cat_g == "P":
                    pode_mv_pil = bool(var_sob_mover_pilar.get())
                    if not pode_mv_pil:
                        # Trava padrao de pilares: maximo 2.0 cm da posicao original do TQS!
                        for d_cm in (1.0, 2.0):
                            for dx_u, dy_u in dirs_8:
                                dx, dy = dx_u * d_cm, dy_u * d_cm
                                if any(
                                    math.hypot((x["x"] + dx) - x["x_orig"], (x["y"] + dy) - x["y_orig"]) > 2.01
                                    for x in grp
                                ):
                                    continue
                                cand = [(x, x["x"] + dx, x["y"] + dy, x["ang"]) for x in grp]
                                ok, oc, ojc = _grupo_livre_em(cand, ids_g)
                                if ok:
                                    _aplicar_pos(cand, oc, ojc)
                                    achou = True
                                    break
                            if achou:
                                break
                    else:
                        # Opcao "Pode mover pilar?" ativa: libera busca ao redor do pilar e cria seta oficial se afastar >= 28 cm
                        for d_cm in (4.0, 8.0, 12.0, 16.0, 22.0, 28.0, 36.0, 46.0, 58.0, 72.0):
                            for dx_u, dy_u in dirs_16:
                                dx, dy = dx_u * d_cm, dy_u * d_cm
                                cand = [(x, x["x"] + dx, x["y"] + dy, x["ang"]) for x in grp]
                                ok, oc, ojc = _grupo_livre_em(cand, ids_g)
                                if ok:
                                    _aplicar_pos(cand, oc, ojc)
                                    it_p0 = grp[0]
                                    if not it_p0.get("seta_manual"):
                                        anc_p = _org_ancora_seta(it_p0)
                                        obb_p = _org_obb(it_p0, folga=0.0)
                                        if math.hypot(obb_p[0] - anc_p[0], obb_p[1] - anc_p[1]) >= 28.0:
                                            it_p0["seta_alvo"] = anc_p
                                            for x_o in grp[1:]:
                                                if not x_o.get("seta_manual"):
                                                    x_o["seta_alvo"] = None
                                    achou = True
                                    break
                            if achou:
                                break
                elif cat_g == "V":
                    vf = None
                    for x in grp:
                        if isinstance(x.get("viga_info"), dict):
                            vf = x["viga_info"]
                            break
                    if vf is not None:
                        ux, uy = vf["ux"], vf["uy"]
                        nx, ny = vf["nx"], vf["ny"]
                        # 1) Pequeno deslize do bloco ao longo da viga + leve ajuste perpendicular (<= 28 cm)
                        desl_cands = []
                        for du in (0.0, 6.0, -6.0, 12.0, -12.0, 18.0, -18.0, 26.0, -26.0):
                            for dv in (0.0, 4.0, -4.0, 8.0, -8.0):
                                if du == 0.0 and dv == 0.0:
                                    continue
                                if math.hypot(du, dv) <= 28.5:
                                    desl_cands.append((math.hypot(du, dv) + 0.4 * abs(dv), du, dv))
                        desl_cands.sort(key=lambda t: t[0])
                        for _sc, du, dv in desl_cands:
                            dx = du * ux + dv * nx
                            dy = du * uy + dv * ny
                            cand = [(x, x["x"] + dx, x["y"] + dy, x["ang"]) for x in grp]
                            ok, oc, ojc = _grupo_livre_em(cand, ids_g)
                            if ok:
                                _aplicar_pos(cand, oc, ojc)
                                achou = True
                                break
                        # 2) Se ainda nao coube no mesmo lado, tenta face oposta da mesma viga com leve deslize
                        if not achou:
                            v_c = vf["v_center"]
                            for du in (0.0, 8.0, -8.0, 16.0, -16.0):
                                cand = []
                                for x in grp:
                                    obb_x = obbs_map[x["id"]]
                                    v_mid = obb_x[0] * nx + obb_x[1] * ny
                                    lado_at = 1.0 if v_mid >= v_c else -1.0
                                    lado_nv = -lado_at
                                    v_borda = vf["v_face"] if lado_nv == vf["lado_orig"] else vf["v_oposta"]
                                    dist_ex = max(4.5, abs(v_mid - (vf["v_face"] if lado_at == vf["lado_orig"] else vf["v_oposta"])) - 0.5 * x["h"])
                                    u_cur = x["x"] * ux + x["y"] * uy + du
                                    v_base = (v_borda + dist_ex) if lado_nv > 0 else (v_borda - dist_ex - x["h"])
                                    cand.append((x, u_cur * ux + v_base * nx, u_cur * uy + v_base * ny, vf["ang"]))
                                ok, oc, ojc = _grupo_livre_em(cand, ids_g)
                                if ok:
                                    _aplicar_pos(cand, oc, ojc)
                                    achou = True
                                    break
                    else:
                        # Texto de viga sem geometria associada: busca suave radial <= 24 cm
                        for d_cm in (5.0, 10.0, 16.0, 22.0):
                            for dx_u, dy_u in dirs_16:
                                dx, dy = dx_u * d_cm, dy_u * d_cm
                                cand = [(x, x["x"] + dx, x["y"] + dy, x["ang"]) for x in grp]
                                ok, oc, ojc = _grupo_livre_em(cand, ids_g)
                                if ok:
                                    _aplicar_pos(cand, oc, ojc)
                                    achou = True
                                    break
                            if achou:
                                break
                    # 3) Ultimo recurso suave: tenta mover apenas o(s) item(ns) colidente(s) poucos cm
                    if not achou and len(grp) > 1:
                        mov_solo = False
                        for xi in itens_col:
                            for d_cm in (5.0, 10.0, 16.0, 22.0):
                                ach_i = False
                                for dx_u, dy_u in dirs_16:
                                    dx, dy = dx_u * d_cm, dy_u * d_cm
                                    cand = [(xi, xi["x"] + dx, xi["y"] + dy, xi["ang"])]
                                    ok, oc, ojc = _grupo_livre_em(cand, {xi["id"]})
                                    if ok:
                                        _aplicar_pos(cand, oc, ojc)
                                        ach_i = True
                                        mov_solo = True
                                        break
                                if ach_i:
                                    break
                        if mov_solo:
                            achou = True
                else:
                    # Lajes e outros textos: pequeno deslocamento do bloco (<= 26 cm)
                    for d_cm in (6.0, 12.0, 18.0, 26.0):
                        for dx_u, dy_u in dirs_16:
                            dx, dy = dx_u * d_cm, dy_u * d_cm
                            cand = [(x, x["x"] + dx, x["y"] + dy, x["ang"]) for x in grp]
                            ok, oc, ojc = _grupo_livre_em(cand, ids_g)
                            if ok:
                                _aplicar_pos(cand, oc, ojc)
                                achou = True
                                break
                        if achou:
                            break

                if achou:
                    resolvidos += 1

            if resolvidos > 0:
                # Salva no undo apenas os itens efetivamente alterados nesta passada
                alterados_snap = []
                for tup in snap_antes:
                    xi, ox, oy, oang = tup[0], tup[1], tup[2], tup[3]
                    if math.hypot(xi["x"] - ox, xi["y"] - oy) > 0.05 or abs(xi["ang"] - oang) > 0.1:
                        alterados_snap.append(tup)
                if alterados_snap:
                    undo_stack.append({"tipo": "org_snap", "itens": alterados_snap})
                _redesenhar()
                lbl_hint.configure(
                    text="Resolver: %d bloco(s) ajustado(s) sem sobreposição  •  Ctrl+Z para desfazer" % resolvidos
                )
            else:
                lbl_hint.configure(
                    text="Resolver: sem espaço livre a poucos cm (pilares travados ≤ 2 cm) — ajuste os círculos restantes manualmente"
                )

        def _resolver_sobreposicoes():
            """
            Tenta resolver cada sobreposicao ativa movendo a cota apenas poucos cm
            (respeitando exatamente os filtros marcados no dropdown).
            Se nao encontrar espaco livre proximo, deixa a cota intacta para ajuste manual.
            Suporta desfazer inteiro via Ctrl+Z.
            """
            if estado["modo"] == "inverter_organizar":
                _resolver_sobreposicoes_org()
                return
            _fechar_sobrep_drop()
            vis = [c for c in _cotas_do_modo_atual() if c.get("ativo", True)]
            if not vis:
                return

            h_txt_w = float(dim_est.get("h_txt", 10.0))
            arred = bool(var_arredondar.get())
            cats_on = set()
            if var_flt_pilares.get():
                cats_on.add("P")
            if var_flt_vigas.get():
                cats_on.add("V")
            if var_flt_lajes.get():
                cats_on.add("L")
            if var_flt_cortes.get():
                cats_on.add("O")
            check_exist = bool(var_flt_exist.get())
            chk_cota = bool(var_sob_cota.get())
            chk_texto = bool(var_sob_texto.get())
            chk_pilar = bool(var_sob_pilar.get())
            chk_viga = bool(var_sob_viga.get())
            chk_ln_pilar = bool(var_sob_ln_pilar.get())

            # Snapshot completo para 1 unico Ctrl+Z desfazer tudo
            snap = [
                (
                    c,
                    c["x3"],
                    c["y3"],
                    float(c.get("tx_off_x", 0.0)),
                    float(c.get("tx_off_y", 0.0)),
                    bool(c.get("txt_movido", False)),
                )
                for c in vis
            ]

            def _montar_item(c):
                p1a, p2a, nx_l, ny_l = _pontos_linha_cota_mundo(c)
                ax, ay = p1a
                bx, by = p2a
                comp = math.hypot(bx - ax, by - ay)
                mx_w, my_w, ang_t = _centro_texto_cota_mundo(c)
                txt = c["txt_arred"] if arred else c["txt_exato"]
                w_t, _ = medir_texto_tqs(txt, h_txt_w)
                w_t = max(0.5 * h_txt_w, w_t)
                obb = _criar_obb(mx_w, my_w, 0.48 * w_t, 0.46 * h_txt_w, ang_t)
                saabb = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
                return [c, ax, ay, bx, by, saabb, mx_w, my_w, ang_t, w_t, comp, obb, nx_l, ny_l]

            lista_tx_res = _lista_textos_interativos()
            if lista_tx_res:
                usando_sim_res = (lista_tx_res is org_itens)
                textos_col_res = [(_org_obb(x, folga=0.0), x["cat"]) for x in lista_tx_res]
                for _obb_ex, _cat_ex in textos_bg_extras_col:
                    if (not usando_sim_res) or (_cat_ex == "O"):
                        textos_col_res.append((_obb_ex, _cat_ex))
            else:
                textos_col_res = textos_col

            def _obb_colide_algo(idx_self, obb_test, itens_cur):
                if chk_cota:
                    for j, it_j in enumerate(itens_cur):
                        if j == idx_self:
                            continue
                        if _obb_colide_obb(obb_test, it_j[11]):
                            return True
                        if _seg_colide_obb(it_j[1], it_j[2], it_j[3], it_j[4], it_j[5], obb_test):
                            return True
                if chk_texto and cats_on:
                    for tobb, tcat in textos_col_res:
                        if tcat in cats_on and _obb_colide_obb(obb_test, tobb):
                            return True
                if chk_texto and check_exist:
                    for eobb in exist_txt_col:
                        if _obb_colide_obb(obb_test, eobb):
                            return True
                if chk_pilar:
                    for pts, paabb, _pcx, _pcy in pilares_col:
                        if _poly_colide_obb(pts, paabb, obb_test):
                            return True
                if chk_viga:
                    for vx1, vy1, vx2, vy2, vaabb in vigas_col:
                        if _seg_colide_obb(vx1, vy1, vx2, vy2, vaabb, obb_test):
                            return True
                return False

            def _linha_colide_pilar(it):
                if not chk_ln_pilar:
                    return False
                for pts, paabb, _pcx, _pcy in pilares_col:
                    if _seg_colide_poly(it[1], it[2], it[3], it[4], it[5], pts, paabb):
                        return True
                return False

            itens = [_montar_item(c) for c in vis]
            resolvidas = 0

            # Fase 1: Se a linha de cota atravessa pilar, tenta deslocar a cadeia poucos cm (<= 30 cm)
            if chk_ln_pilar:
                grupos_tentados = set()
                for i, it in enumerate(itens):
                    if not _linha_colide_pilar(it):
                        continue
                    c = it[0]
                    grp = _grupo_cadeia_cota(c)
                    g_key = tuple(sorted(ci["id"] for ci in grp))
                    if g_key in grupos_tentados:
                        continue
                    grupos_tentados.add(g_key)
                    idxs_g = [k for k, it_k in enumerate(itens) if it_k[0] in grp]
                    salvo = [(ci, ci["x3"], ci["y3"]) for ci in grp]
                    col_antes = sum(1 for k in idxs_g if _linha_colide_pilar(itens[k]))
                    achou_d = False
                    for delta in (14.0, -14.0, 22.0, -22.0, 30.0, -30.0):
                        for ci, ox3, oy3 in salvo:
                            if ci["orient"] == "H":
                                ci["y3"] = round(oy3 + delta, 2)
                            elif ci["orient"] == "V":
                                ci["x3"] = round(ox3 + delta, 2)
                            else:
                                _p1, _p2, nxl, nyl = _pontos_linha_cota_mundo(ci)
                                ci["x3"] = round(ox3 + delta * nxl, 2)
                                ci["y3"] = round(oy3 + delta * nyl, 2)
                        novos_g = {k: _montar_item(itens[k][0]) for k in idxs_g}
                        col_dep = sum(1 for it_n in novos_g.values() if _linha_colide_pilar(it_n))
                        if col_dep < col_antes:
                            for k, it_n in novos_g.items():
                                itens[k] = it_n
                            resolvidas += (col_antes - col_dep)
                            achou_d = True
                            break
                    if not achou_d:
                        for ci, ox3, oy3 in salvo:
                            ci["x3"] = ox3
                            ci["y3"] = oy3

            # Fase 2: Para cada numero sobreposto, testa pequenos deslocamentos (cm) na ordem do menor para o maior
            for i, it in enumerate(itens):
                if not _obb_colide_algo(i, it[11], itens):
                    continue
                c = it[0]
                mx0, my0, ang_t, w_t, comp = it[6], it[7], it[8], it[9], it[10]
                rad_t = math.radians(ang_t)
                tx_ux, tx_uy = math.cos(rad_t), math.sin(rad_t)
                up_x, up_y = -tx_uy, tx_ux

                # Candidatos (du ao longo da linha, dv perpendicular a linha) em cm — sempre o menor movimento possivel
                cands = [
                    (0.0, -16.0),  # espelho limpo logo abaixo da linha de cota (sem seta!)
                    (0.0, 9.0),
                    (0.0, -11.0),
                    (0.0, 14.0),
                    (0.0, -21.0),
                ]
                # Se o vao for largo, tenta deslizar um pouco ao longo da propria linha de cota (sem seta!)
                folga_u = max(0.0, 0.5 * (comp - w_t) - 4.0)
                if folga_u >= 10.0:
                    for du_s in (12.0, -12.0, 22.0, -22.0):
                        if abs(du_s) <= folga_u:
                            cands.append((du_s, 0.0))
                    for du_s in (12.0, -12.0):
                        if abs(du_s) <= folga_u:
                            cands.append((du_s, -16.0))
                # Pequeno deslocamento fora da linha (<= 30 cm — cria seta oficial se afastar >= 15.5 cm)
                cands.extend([
                    (14.0, 10.0), (-14.0, 10.0),
                    (14.0, -18.0), (-14.0, -18.0),
                    (0.0, 22.0), (0.0, -26.0),
                    (22.0, 14.0), (-22.0, 14.0),
                    (22.0, -22.0), (-22.0, -22.0),
                    (0.0, 30.0),
                ])

                ox_orig = float(c.get("tx_off_x", 0.0))
                oy_orig = float(c.get("tx_off_y", 0.0))
                for du, dv in cands:
                    dx_w = du * tx_ux + dv * up_x
                    dy_w = du * tx_uy + dv * up_y
                    obb_try = _criar_obb(mx0 + dx_w, my0 + dy_w, 0.48 * w_t, 0.46 * h_txt_w, ang_t)
                    if not _obb_colide_algo(i, obb_try, itens):
                        c["tx_off_x"] = round(ox_orig + dx_w, 2)
                        c["tx_off_y"] = round(oy_orig + dy_w, 2)
                        c["txt_movido"] = True
                        itens[i] = _montar_item(c)
                        resolvidas += 1
                        break

            # Fase 3 (opcional): Se "Pode mover pilar?" estiver ativo, tenta mover blocos de pilares
            # que ainda estejam colidindo com cotas (ou entre si em conflito proximo), criando seta oficial se longe!
            snap_org_pil = []
            if bool(var_sob_mover_pilar.get()) and lista_tx_res and ("P" in cats_on):
                dirs_p16 = [
                    (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0),
                    (0.707, 0.707), (-0.707, 0.707), (0.707, -0.707), (-0.707, -0.707),
                    (0.924, 0.383), (-0.924, 0.383), (0.924, -0.383), (-0.924, -0.383),
                    (0.383, 0.924), (-0.383, 0.924), (0.383, -0.924), (-0.383, -0.924),
                ]
                pil_blocos = []
                vistos_pb = set()
                for xp in lista_tx_res:
                    if xp.get("cat") != "P":
                        continue
                    gk = xp.get("grupo") or ("__solo_%d" % xp["id"])
                    if gk in vistos_pb:
                        continue
                    vistos_pb.add(gk)
                    pil_blocos.append([x for x in lista_tx_res if (x.get("grupo") or ("__solo_%d" % x["id"])) == gk])

                def _pil_obb_em(xi, px, py):
                    wt_p, _ = medir_texto_tqs(xi["txt"], xi["h"])
                    wt_p = max(xi["h"] * 0.5, wt_p)
                    rad_p = math.radians(xi["ang"])
                    ux_p, uy_p = math.cos(rad_p), math.sin(rad_p)
                    vx_p, vy_p = -uy_p, ux_p
                    cx_p = px + 0.5 * wt_p * ux_p + 0.5 * xi["h"] * vx_p
                    cy_p = py + 0.5 * wt_p * uy_p + 0.5 * xi["h"] * vy_p
                    return _criar_obb(cx_p, cy_p, 0.5 * wt_p + 0.6, 0.5 * xi["h"] + 0.6, xi["ang"])

                def _pil_bloco_colide_em(grp_p, dx_p, dy_p):
                    ids_p = {x["id"] for x in grp_p}
                    for xi in grp_p:
                        o_p = _pil_obb_em(xi, xi["x"] + dx_p, xi["y"] + dy_p)
                        for it_c in itens:
                            if _obb_colide_obb(o_p, it_c[11]) or _seg_colide_obb(it_c[1], it_c[2], it_c[3], it_c[4], it_c[5], o_p):
                                return True
                        for outro in lista_tx_res:
                            if outro["id"] in ids_p or outro.get("cat") not in cats_on:
                                continue
                            if _obb_colide_obb(o_p, _org_obb(outro, folga=0.4)):
                                return True
                        for pts_p, paabb_p, _pcx, _pcy in pilares_col:
                            if _poly_colide_obb(pts_p, paabb_p, o_p):
                                return True
                        for vx1, vy1, vx2, vy2, vaabb in vigas_col:
                            if _seg_colide_obb(vx1, vy1, vx2, vy2, vaabb, o_p):
                                return True
                    return False

                for grp_p in pil_blocos:
                    precisa_mv = False
                    ids_p = {x["id"] for x in grp_p}
                    for xi in grp_p:
                        o0 = _org_obb(xi, folga=0.4)
                        if chk_texto:
                            if any(_obb_colide_obb(o0, it_c[11]) for it_c in itens):
                                precisa_mv = True
                                break
                            if any(
                                outro["id"] not in ids_p and outro.get("cat") in cats_on and _obb_colide_obb(o0, _org_obb(outro, folga=0.2))
                                for outro in lista_tx_res
                            ):
                                precisa_mv = True
                                break
                    if not precisa_mv:
                        continue
                    for d_cm in (6.0, 12.0, 18.0, 24.0, 32.0, 42.0, 56.0, 72.0):
                        achou_p = False
                        for dx_u, dy_u in dirs_p16:
                            dx_p, dy_p = dx_u * d_cm, dy_u * d_cm
                            if not _pil_bloco_colide_em(grp_p, dx_p, dy_p):
                                snap_org_pil.extend(_snap_org_grupo(grp_p))
                                for xi in grp_p:
                                    xi["x"] = round(xi["x"] + dx_p, 2)
                                    xi["y"] = round(xi["y"] + dy_p, 2)
                                    xi["alterado"] = True
                                it_p0 = grp_p[0]
                                if not it_p0.get("seta_manual"):
                                    anc_p = _org_ancora_seta(it_p0)
                                    obb_p = _org_obb(it_p0, folga=0.0)
                                    if math.hypot(obb_p[0] - anc_p[0], obb_p[1] - anc_p[1]) >= 28.0:
                                        it_p0["seta_alvo"] = anc_p
                                        for xo in grp_p[1:]:
                                            if not xo.get("seta_manual"):
                                                xo["seta_alvo"] = None
                                resolvidas += 1
                                achou_p = True
                                break
                        if achou_p:
                            break

            if resolvidas > 0:
                undo_stack.append({"tipo": "batch_resolver", "itens": snap, "org_itens": snap_org_pil})
                _redesenhar()
                lbl_hint.configure(
                    text="Resolver: %d sobreposição(ões) ajustada(s)  •  Ctrl+Z para desfazer" % resolvidas
                )
            else:
                lbl_hint.configure(
                    text="Resolver: sem espaço livre a poucos cm — ajuste os círculos restantes manualmente"
                )

        def _apagar_cota_teclado(_evt=None):
            """Apaga a cota selecionada ou sob o cursor ao pressionar Delete / BackSpace (como no TQS)."""
            if estado["modo"] == "inverter_organizar":
                return
            vis_m = _cotas_do_modo_atual()
            c_alvo = None
            if cam["sel_id"] is not None:
                c_alvo = next((c for c in vis_m if c["id"] == cam["sel_id"] and c.get("ativo", True)), None)
            if c_alvo is None and cam["hover_id"] is not None:
                c_alvo = next((c for c in vis_m if c["id"] == cam["hover_id"] and c.get("ativo", True)), None)
            if c_alvo is None and cam["last_mx"] is not None and cam["last_my"] is not None:
                c_hit, _al = _achar_alvo_sob_mouse(cam["last_mx"], cam["last_my"], raio_linha=11.0)
                if c_hit is not None and c_hit.get("ativo", True):
                    c_alvo = c_hit
            if c_alvo is None:
                return
            c_alvo["ativo"] = False
            undo_stack.append({"tipo": "toggle", "cota": c_alvo, "anterior": True})
            cam["sel_id"] = None
            cam["hover_id"] = None
            cam["hover_alvo"] = None
            _redesenhar()
            lbl_hint.configure(text="Cota apagada (Delete)  •  Ctrl+Z para desfazer")

        def _limpar_sel_teclado(_evt=None):
            consumiu = False
            if sobrep_drop_aberto[0]:
                _fechar_sobrep_drop()
                consumiu = True
            if livre_drop_aberto[0]:
                _fechar_livre_drop()
                consumiu = True
            tinha_ang2p = cam["ang2p_fase"] in (1, 2)
            mudou_l = _cancelar_ang2p_e_2c()
            if tinha_ang2p and cam["livre_ang_ref"] is None:
                var_livre_dir.set("livre")
            if mudou_l:
                _atualizar_toolbar_area()
                _redesenhar()
                consumiu = True
            if cam["sel_id"] is not None:
                cam["sel_id"] = None
                _redesenhar()
                consumiu = True
            return consumiu

        btn_tool_caneta.configure(command=lambda: _set_ferr_area("caneta"))
        btn_tool_des.configure(command=lambda: _set_ferr_area("desenhar"))
        btn_tool_adj.configure(command=lambda: _set_ferr_area("ajustar"))
        btn_int_livre.configure(command=lambda: _set_ferr_int("linha_livre"))
        btn_int_livre_drop.configure(command=lambda: _toggle_livre_drop(int_livre_grp))
        btn_int_laje.configure(command=lambda: _set_ferr_int("laje"))
        btn_int_adj.configure(command=lambda: _set_ferr_int("ajustar"))
        btn_limpar_int.configure(command=_limpar_internas)
        btn_ocultar_mode.configure(command=_toggle_modo_ocultar)
        btn_mover_txt_cota.configure(command=_toggle_modo_mover_texto)
        btn_circular_auto.configure(command=lambda: _toggle_extra("circular"))
        btn_ext_circ.configure(command=lambda: _toggle_extra("circular"))
        btn_ext_livre.configure(command=lambda: _toggle_extra("linha_livre"))
        btn_ext_livre_drop.configure(command=lambda: _toggle_livre_drop(ext_livre_grp))
        btn_ext_laje.configure(command=lambda: _toggle_extra("laje"))
        btn_ext_mover_um.configure(command=lambda: _toggle_ferr_texto_cota("mover_um"))
        btn_ext_linhas.configure(command=lambda: _toggle_ferr_texto_cota("empilhar"))
        btn_achar_sobrep.configure(command=_toggle_achar_sobrep)
        btn_sobrep_drop.configure(command=_toggle_sobrep_drop)
        btn_resolver_sobrep.configure(command=_resolver_sobreposicoes)
        btn_ver_antes.configure(command=_toggle_ver_antes)
        btn_lado_a_lado.configure(command=_toggle_lado_a_lado)
        btn_org_mover.configure(command=lambda: _set_ferr_org("mover"))
        btn_org_mover_um.configure(command=lambda: _set_ferr_org("mover_um"))
        btn_org_lado.configure(command=lambda: _set_ferr_org("trocar_lado"))
        btn_org_linhas.configure(command=lambda: _set_ferr_org("empilhar"))
        btn_org_reset.configure(command=lambda: _set_ferr_org("resetar"))
        btn_limpar_areas.configure(command=_limpar_areas)
        btn_undo_prev.configure(command=_desfazer_passo)
        btn_zoom_reset.configure(command=lambda: (_enquadrar(), _redesenhar()))
        btn_restaurar.configure(command=_restaurar_todas)

        # Tooltips com atraso (~480 ms) nos botoes da barra de pre-visualizacao
        _add_tooltip(btn_tool_caneta, "Caneta (laço livre)", "Segure o botão esquerdo e circule o trecho do perímetro que quer cotar.")
        _add_tooltip(btn_tool_des, "Retângulo", "Arraste um retângulo sobre a área do perímetro que deseja cotar.")
        _add_tooltip(btn_tool_adj, "Ajustar cotas", "Volta para mexer nas cotas: arraste a linha (cadeia), a ponta (tamanho) ou o número.")
        _add_tooltip(btn_limpar_areas, "Limpar áreas", "Apaga de uma vez todas as áreas desenhadas no modo Por Área (Ctrl+Z desfaz).")
        _add_tooltip(btn_int_livre, "Linha livre", "Clique 2 pontos ou arraste para cotar (suporta Livre, Ortogonal 0°/90° e Ângulo por 2 pontos na setinha).")
        _add_tooltip(btn_int_livre_drop, "Opções da Linha livre", "Escolha espessuras, grudar em cota, direção Ortogonal (0°/90°) ou alinhar o ângulo por 2 pontos.")
        _add_tooltip(btn_int_laje, "Clicar laje", "1 clique dentro da laje, vazio ou poço de elevador cria as 2 cotas e já conecta lajes vizinhas.")
        _add_tooltip(btn_int_adj, "Ajustar cotas", "Volta para mover linhas, esticar pontas ou reposicionar números de cota.")
        _add_tooltip(btn_limpar_int, "Limpar internas", "Apaga de uma vez todas as cotas internas manuais (Ctrl+Z desfaz).")
        _add_tooltip(btn_ext_circ, "Circular área extra", "Contorne qualquer trecho extra à mão livre para adicionar cotas de perímetro ali.")
        _add_tooltip(btn_ext_livre, "Linha livre", "Clique 2 pontos ou arraste para cotar (Livre, Ortogonal 0°/90° ou Ângulo por 2 pontos na setinha).")
        _add_tooltip(btn_ext_livre_drop, "Opções da Linha livre", "Escolha espessuras, grudar em cota, direção Ortogonal (0°/90°) ou alinhar o ângulo por 2 pontos.")
        _add_tooltip(btn_ext_laje, "Clicar laje", "1 clique dentro de qualquer laje, vazio ou elevador para complementar o automático.")
        _add_tooltip(btn_ext_mover_um, "Mover só 1 texto", "Arraste apenas a linha clicada (ex.: só V901 ou só INVERTIDA 77CM) sem puxar o resto do bloco.")
        _add_tooltip(btn_ext_linhas, "1 / 2 linhas", "Clique num bloco de viga para alternar entre 1 linha e 2 linhas empilhadas (Ctrl+Z desfaz).")
        _add_tooltip(btn_circular_auto, "Circular área extra", "Contorne qualquer trecho extra à mão livre para adicionar cotas externas ali.")
        _add_tooltip(btn_achar_sobrep, "Achar sobreposição", "Circula em vermelho onde há conflitos usando a fonte real do TQS.")
        _add_tooltip(btn_sobrep_drop, "Filtros de sobreposição", "Escolha exatamente quais tipos de colisão deseja circular.")
        _add_tooltip(btn_resolver_sobrep, "Resolver automaticamente", "Tenta mover cada item em conflito só uns centímetros para sair da sobreposição (Ctrl+Z desfaz).")
        _add_tooltip(btn_ocultar_mode, "Modo Ocultar", "Clique nas cotas para esconder ou trazer de volta. Dica: também dá para apontar e apertar Delete.")
        _add_tooltip(btn_mover_txt_cota, "Mover texto da fôrma", "Arraste qualquer texto de pilar, viga ou laje direto no modo de cotas (Shift = só 1 linha; longe cria seta TQS).")
        _add_tooltip(btn_restaurar, "Restaurar", "Volta todas as cotas ou textos para a posição inicial calculada.")
        _add_tooltip(btn_undo_prev, "Desfazer (Ctrl+Z)", "Desfaz a última ação passo a passo.")
        _add_tooltip(btn_zoom_reset, "Enquadrar", "Centraliza toda a planta na janela de visualização.")
        _add_tooltip(btn_ver_antes, "Ver Antes / Depois", "Alterna rapidamente entre o desenho original do TQS e a versão organizada.")
        _add_tooltip(btn_lado_a_lado, "Comparar lado a lado", "Divide a tela em ANTES (esquerda) e DEPOIS (direita) com zoom sincronizado.")
        _add_tooltip(btn_org_mover, "Mover bloco", "Arraste o bloco inteiro junto (use '☝ Mover 1 texto' ou Shift para mexer só 1 linha; longe cria seta TQS).")
        _add_tooltip(btn_org_mover_um, "Mover só 1 texto", "Arraste apenas o texto clicado (ex.: só V901 ou só INVERTIDA) para aproximar e organizar sem puxar o resto.")
        _add_tooltip(btn_org_lado, "Trocar lado", "Clique num texto de viga para jogar o bloco para a face oposta em 1 clique.")
        _add_tooltip(btn_org_linhas, "1 / 2 linhas", "Clique num bloco de viga para alternar entre 1 linha e 2 linhas empilhadas.")
        _add_tooltip(btn_org_reset, "Resetar item", "Clique num texto para voltar exatamente à posição original do TQS.")

        root.bind("<Control-z>", _desfazer_passo)
        root.bind("<Control-Z>", _desfazer_passo)
        root.bind("<Delete>", _apagar_cota_teclado)
        root.bind("<BackSpace>", _apagar_cota_teclado)
        root.bind("<Escape>", _limpar_sel_teclado)

        canvas.bind("<Configure>", lambda e: (_enquadrar() if not cam["iniciada"] else None, _redesenhar()))
        canvas.bind("<Motion>", _on_mouse_move)
        canvas.bind("<Button-1>", _on_left_down)
        canvas.bind("<B1-Motion>", _on_left_drag)
        canvas.bind("<ButtonRelease-1>", _on_left_up)
        canvas.bind("<Button-3>", _on_pan_down)
        canvas.bind("<B3-Motion>", _on_pan_drag)
        canvas.bind("<ButtonRelease-3>", _on_pan_up)
        canvas.bind("<Button-2>", _on_pan_down)
        canvas.bind("<B2-Motion>", _on_pan_drag)
        canvas.bind("<ButtonRelease-2>", _on_pan_up)
        canvas.bind("<MouseWheel>", _on_wheel)

        # Eventos sincronizados na metade direita (modo Lado a lado — interativo no DEPOIS!)
        canvas_depois.bind("<Configure>", lambda e: _redesenhar())
        canvas_depois.bind("<Motion>", lambda e: _on_org_move(e, canvas_depois, eh_canvas_dir=True))
        canvas_depois.bind("<Button-1>", lambda e: _on_org_down(e, eh_canvas_dir=True))
        canvas_depois.bind("<B1-Motion>", _on_org_drag)
        canvas_depois.bind("<ButtonRelease-1>", _on_org_up)
        canvas_depois.bind("<Button-3>", _on_pan_down)
        canvas_depois.bind("<B3-Motion>", _on_pan_drag)
        canvas_depois.bind("<ButtonRelease-3>", _on_pan_up)
        canvas_depois.bind("<Button-2>", _on_pan_down)
        canvas_depois.bind("<B2-Motion>", _on_pan_drag)
        canvas_depois.bind("<ButtonRelease-2>", _on_pan_up)
        canvas_depois.bind("<MouseWheel>", _on_wheel)

        def _exportar_cotas_visiveis():
            out = []
            for c in _cotas_do_modo_atual():
                if not c.get("ativo", True):
                    continue
                p1a, p2a, _nx, _ny = _pontos_linha_cota_mundo(c)
                tx_w, ty_w, ang_t = _centro_texto_cota_mundo(c)
                criar_seta = _precisa_seta_cota(c, p1a[0], p1a[1], p2a[0], p2a[1], tx_w, ty_w)
                item = {
                    "orient": c["orient"],
                    "x1": c["x1"], "y1": c["y1"],
                    "x2": c["x2"], "y2": c["y2"],
                    "x3": c["x3"], "y3": c["y3"],
                    "tx": round(tx_w, 2),
                    "ty": round(ty_w, 2),
                    "ang_txt": round(ang_t, 2),
                    "txt_movido": bool(c.get("txt_movido", False)),
                }
                if criar_seta:
                    item["criar_seta"] = True
                    item["seta_px"] = round(0.5 * (p1a[0] + p2a[0]), 2)
                    item["seta_py"] = round(0.5 * (p1a[1] + p2a[1]), 2)
                out.append(item)
            return out

        def _exportar_org_v2_plano():
            itens_out = []
            for x in org_itens:
                itens_out.append({
                    "id": x["id"],
                    "addr": x.get("addr"),
                    "novo": bool(x.get("novo", False)),
                    "txt": x["txt"],
                    "x": round(float(x["x"]), 2),
                    "y": round(float(x["y"]), 2),
                    "x_orig": round(float(x["x_orig"]), 2),
                    "y_orig": round(float(x["y_orig"]), 2),
                    "h": round(float(x["h"]), 2),
                    "ang": round(float(x["ang"]), 2),
                    "ang_orig": round(float(x["ang_orig"]), 2),
                    "nivel": int(x["nivel"]),
                    "cat": x["cat"],
                    "papel": x.get("papel", ""),
                    "alterado": bool(x.get("alterado", False)),
                    "seta_alvo": list(x["seta_alvo"]) if isinstance(x.get("seta_alvo"), (list, tuple)) else None,
                })
            return {
                "itens": itens_out,
                "apagar_addrs": list(org_apagar_addrs),
            }

        def _exportar_textos_movidos_plano():
            movidos = []
            for x in orig_text_itens:
                mudou = math.hypot(float(x["x"]) - float(x["x_orig"]), float(x["y"]) - float(x["y_orig"])) > 0.1
                tem_seta = isinstance(x.get("seta_alvo"), (list, tuple)) and len(x["seta_alvo"]) == 2
                if not (mudou or tem_seta):
                    continue
                movidos.append({
                    "id": x["id"],
                    "addr": x.get("addr"),
                    "novo": False,
                    "txt": x["txt"],
                    "x": round(float(x["x"]), 2),
                    "y": round(float(x["y"]), 2),
                    "x_orig": round(float(x["x_orig"]), 2),
                    "y_orig": round(float(x["y_orig"]), 2),
                    "h": round(float(x["h"]), 2),
                    "ang": round(float(x["ang"]), 2),
                    "ang_orig": round(float(x["ang_orig"]), 2),
                    "nivel": int(x["nivel"]),
                    "cat": x["cat"],
                    "papel": x.get("papel", ""),
                    "alterado": True,
                    "seta_alvo": list(x["seta_alvo"]) if tem_seta else None,
                })
            if not movidos:
                return None
            return {"itens": movidos, "apagar_addrs": []}

        preview_api["redesenhar"] = _redesenhar
        preview_api["atualizar_toolbar"] = _atualizar_toolbar_area
        preview_api["cotas_visiveis"] = _exportar_cotas_visiveis
        preview_api["org_v2_plano"] = _exportar_org_v2_plano
        preview_api["textos_movidos_plano"] = _exportar_textos_movidos_plano
        preview_api["garantir_inv_org"] = _garantir_sim_inv_org
        preview_api["iniciar_ang2p"] = _iniciar_pick_angulo_2p
        preview_api["cancelar_ang2p"] = _cancelar_ang2p_e_2c
        preview_api["get_ang_ref"] = lambda: cam["livre_ang_ref"]
        preview_api["tratar_esc"] = _limpar_sel_teclado

    # --- ATUALIZACAO DE ESTILOS ---
    def _atualizar_estilos():
        m_ativo = estado["modo"]
        for m_key, w in cards_modo.items():
            sel = (m_key == m_ativo)
            bg = C_CARD_SEL if sel else C_CARD
            w["card"].configure(
                bg=bg,
                highlightthickness=2 if sel else 1,
                highlightbackground=C_BORDER_SEL if sel else C_BORDER,
            )
            w["row"].configure(bg=bg)
            w["dot"].configure(text="●" if sel else "○", bg=bg, fg=C_ACCENT if sel else C_SUBTLE)
            w["tit"].configure(bg=bg, fg=C_TEXT if sel else C_MUTED)
            for ex in w["extras"]:
                ex.configure(bg=bg, activebackground=bg)

        if sub_pilar_frame is not None:
            if m_ativo == "pilar":
                sub_pilar_frame.configure(bg=C_CARD_SEL)
                sub_pilar_frame.pack(fill="x", padx=(14, 0))
            else:
                sub_pilar_frame.pack_forget()

        if sub_comp_frame is not None:
            if m_ativo == "completo":
                sub_comp_frame.configure(bg=C_CARD_SEL)
                sub_comp_frame.pack(fill="x", padx=(14, 0))
            else:
                sub_comp_frame.pack_forget()

        eh_perim = (m_ativo in ("perimetro_auto", "perimetro")) or (m_ativo == "completo" and bool(var_comp_ext.get()))
        cb_geral_p.configure(state="normal" if eh_perim else "disabled")

        btn_manual_tqs.pack_forget()
        if m_ativo == "perimetro":
            btn_manual_tqs.pack(fill="x", pady=(10, 0))

        preview_api["atualizar_toolbar"]()
        preview_api["redesenhar"]()

    for cb_live in list(chks_pilar) + [cb_geral_p, cb_det, cb_arr]:
        cb_live.configure(command=lambda: preview_api["redesenhar"]())
    for cb_c in chks_comp:
        cb_c.configure(command=_atualizar_estilos)

    def _selecionar(modo):
        preview_api["cancelar_ang2p"]()
        estado["modo"] = modo
        estado["ferramenta_extra"] = None
        estado["modo_mover_texto"] = False
        estado["ferramenta_texto_cota"] = None
        if modo == "inverter_organizar":
            preview_api["garantir_inv_org"]()
        _atualizar_estilos()

    def _confirmar(_evt=None, forcar_manual_tqs=False):
        m = estado["modo"]
        dados_out = {
            "modo": m,
            "cadeia_horizontal": bool(var_horiz.get()),
            "cotas_capitel": bool(var_capitel.get()),
            "pilares_laterais": bool(var_lateral.get()),
            "incluir_geral_perimetro": bool(var_perim_geral.get()),
            "cotar_detalhe": bool(var_detalhe.get()),
            "arredondar_valores": bool(var_arredondar.get()),
            "comp_exterior": bool(var_comp_ext.get()),
            "comp_interior": bool(var_comp_int.get()),
            "comp_inverter": bool(var_comp_inv.get()),
        }
        if tem_preview and not forcar_manual_tqs:
            if m == "inverter_organizar":
                dados_out["usar_org_v2"] = True
                dados_out["org_v2_plano"] = preview_api["org_v2_plano"]()
            else:
                aprov = preview_api["cotas_visiveis"]()
                # No modo Por Area, se o usuario desenhou areas no preview -> aplica elas;
                # se nao desenhou nenhuma area no preview -> abre selecao manual no TQS!
                if m != "perimetro" or len(aprov) > 0:
                    dados_out["usar_preview"] = True
                    dados_out["cotas_aprovadas"] = aprov
                if m == "completo" and bool(var_comp_inv.get()):
                    plano_v2 = preview_api["org_v2_plano"]()
                    if isinstance(plano_v2, dict) and plano_v2.get("itens"):
                        dados_out["aplicar_org_v2"] = True
                        dados_out["org_v2_plano"] = plano_v2
                else:
                    plano_mov = preview_api["textos_movidos_plano"]()
                    if isinstance(plano_mov, dict) and plano_mov.get("itens"):
                        dados_out["usar_preview"] = True
                        dados_out["cotas_aprovadas"] = aprov
                        dados_out["aplicar_org_v2"] = True
                        dados_out["org_v2_plano"] = plano_mov
        resultado["dados"] = dados_out
        root.destroy()

    def _cancelar(_evt=None):
        resultado["dados"] = None
        root.destroy()

    btn_manual_tqs.configure(command=lambda: _confirmar(forcar_manual_tqs=True))

    for m_key, w in cards_modo.items():
        for wid in (w["card"], w["row"], w["dot"], w["tit"]):
            wid.bind("<Button-1>", lambda e, k=m_key: _selecionar(k))

    def _abrir_ajuda(_evt=None):
        m_at = estado["modo"]
        if m_at in ("perimetro_auto", "perimetro"):
            sec = "exterior"
        elif m_at in ("interno", "interno_manual", "pilar"):
            sec = "interior"
        elif m_at == "completo":
            sec = "completo"
        elif m_at == "inverter_organizar":
            sec = "organizar"
        else:
            sec = "exterior"
        try:
            from cotas.visualizador.ajuda_cotas import abrir_ajuda_cotas
            abrir_ajuda_cotas(root, secao_inicial=sec)
        except Exception:
            pass

    ajuda_wrap = tk.Frame(
        foot, bg=C_WHITE, padx=8, pady=4, cursor="hand2",
        highlightthickness=1, highlightbackground=C_BORDER
    )
    ajuda_wrap.pack(side="left")

    lbl_aj_ico = tk.Label(
        ajuda_wrap, text="?", bg=C_ACCENT, fg=C_WHITE,
        font=("Segoe UI", 8, "bold"), width=2, cursor="hand2"
    )
    lbl_aj_ico.pack(side="left", padx=(0, 6))

    lbl_aj_txt = tk.Label(
        ajuda_wrap, text="Ajuda", bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9, "bold"), cursor="hand2"
    )
    lbl_aj_txt.pack(side="left")

    def _aj_enter(_e=None):
        ajuda_wrap.configure(bg=C_CARD_HOVER, highlightbackground=C_ACCENT)
        lbl_aj_txt.configure(bg=C_CARD_HOVER, fg=C_ACCENT)

    def _aj_leave(_e=None):
        ajuda_wrap.configure(bg=C_WHITE, highlightbackground=C_BORDER)
        lbl_aj_txt.configure(bg=C_WHITE, fg=C_TEXT)

    for w_aj in (ajuda_wrap, lbl_aj_ico, lbl_aj_txt):
        w_aj.bind("<Button-1>", _abrir_ajuda)
        w_aj.bind("<Enter>", _aj_enter)
        w_aj.bind("<Leave>", _aj_leave)

    btn_ok = tk.Button(
        foot, text="Aplicar no TQS ▸" if tem_preview else "Gerar Cotas ▸", command=_confirmar,
        bg=C_ACCENT, fg=C_WHITE, activebackground=C_ACCENT_DARK, activeforeground=C_WHITE,
        relief="flat", bd=0, padx=16, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2"
    )
    btn_ok.pack(side="right")

    btn_cancel = tk.Button(
        foot, text="Cancelar", command=_cancelar,
        bg=C_WHITE, fg=C_MUTED, activebackground=C_CARD_HOVER, activeforeground=C_TEXT,
        relief="flat", bd=0, padx=13, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2",
        highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_cancel.pack(side="right", padx=(0, 8))

    # Tooltips nos modos da coluna esquerda, opcoes e rodape
    _MODOS_TT = {
        "perimetro_auto": ("Perímetro (Automático)", "Identifica todo o contorno da fôrma sozinho (inclusive lados inclinados) e gera as cotas externas."),
        "perimetro": ("Perímetro (Por Área)", "Escolha só os trechos do perímetro que quer cotar usando Caneta (laço livre) ou Retângulo."),
        "interno": ("Interno (Automático)", "Mapeia lajes, vazios e elevadores em qualquer ângulo e gera cadeias contínuas (vão | viga | vão)."),
        "interno_manual": ("Interno (Manual)", "Começa limpo para você criar suas próprias cotas internas com Linha livre ou Clicar laje."),
        "pilar": ("Cota de Pilar", "Gera as cotas de posição de pilares (Horizontal contínua e Capitel/quadrado)."),
        "completo": ("Tudo junto", "Combina Exterior, Interior e Inverter e Organizar na mesma tela — desmarque o que não quiser aplicar."),
        "inverter_organizar": ("Inverter e Organizar", "Converte bolinhas em INVERTIDA xCM e organiza textos mantendo pilares travados (≤ 2 cm)."),
    }
    for m_k, (tt_t, tt_d) in _MODOS_TT.items():
        if m_k in cards_modo:
            w_m = cards_modo[m_k]
            _add_tooltip((w_m["card"], w_m["row"], w_m["dot"], w_m["tit"]), tt_t, tt_d)

    _add_tooltip(cb_geral_p, "Cota geral (perímetro)", "Liga ou desliga a cota externa com o comprimento total de cada lado.")
    _add_tooltip(cb_det, "Cotar detalhe", "Inclui cotas menores de detalhes do contorno da fôrma.")
    _add_tooltip(cb_arr, "Arredondar valores", "Alterna entre medidas arredondadas (padrão de obra) e medidas exatas com decimal.")
    _add_tooltip(btn_manual_tqs, "Seleção manual no TQS", "Fecha a prévia e abre a seleção de áreas direto no Editor Gráfico do TQS.")
    _add_tooltip((ajuda_wrap, lbl_aj_ico, lbl_aj_txt), "Ajuda interativa", "Abre o guia visual organizado por seção com imagens clicáveis.")
    _add_tooltip(btn_cancel, "Cancelar", "Fecha a janela sem alterar nada no desenho.")
    _add_tooltip(btn_ok, "Aplicar no TQS", "Aplica no DWG exatamente o que está aprovado na pré-visualização.")

    _atualizar_estilos()
    root.update_idletasks()
    w = 1120 if tem_preview else 340
    h = 650 if tem_preview else max(500, root.winfo_reqheight() + 12)
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    w = min(w, sw - 60)
    h = min(h, sh - 80)
    root.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, (sh - h) // 2))

    def _on_escape(_evt=None):
        if preview_api["tratar_esc"]():
            return
        _cancelar()

    root.bind("<Return>", _confirmar)
    root.bind("<Escape>", _on_escape)
    root.protocol("WM_DELETE_WINDOW", _cancelar)
    try:
        root.lift()
        root.focus_force()
    except Exception:
        pass
    try:
        root.mainloop()
    finally:
        try:
            tk._default_root = None
        except Exception:
            pass
    return resultado["dados"]


def pedir_modo_cotas(preview_data=None):
    """
    Abre a janela minimalista de Criar Cotas (com pre-visualizacao 2D ao lado)
    em processo pythonw isolado para evitar conflitos de Tcl/Tk no EAG.
    """
    py_exe = _localizar_pythonw_cotas()
    script_path = os.path.abspath(__file__)
    if py_exe and os.path.exists(script_path):
        pasta_temp = os.environ.get("TEMP", os.path.dirname(script_path))
        json_out = os.path.join(pasta_temp, "g3_modo_cotas_res_%d.json" % os.getpid())
        json_prev = os.path.join(pasta_temp, "g3_modo_cotas_prev_%d.json" % os.getpid())
        for p in (json_out, json_prev):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
        try:
            cmd = [py_exe, script_path, "--dialog-cotas", json_out]
            if isinstance(preview_data, dict):
                with open(json_prev, "w", encoding="utf-8") as fp:
                    json.dump(preview_data, fp)
                cmd.append(json_prev)
            creationflags = 0x08000000  # CREATE_NO_WINDOW
            subprocess.run(
                cmd,
                cwd=os.path.dirname(script_path),
                creationflags=creationflags,
                check=False,
            )
            if os.path.exists(json_out):
                with open(json_out, "r", encoding="utf-8") as f:
                    dados = json.load(f)
                return dados if isinstance(dados, dict) else None
            return None
        except Exception:
            pass
        finally:
            for p in (json_out, json_prev):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass

    return _executar_dialogo_cotas_tk(preview_data=preview_data)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--dialog-cotas":
        out_path = sys.argv[2]
        prev_data = None
        if len(sys.argv) >= 4 and os.path.exists(sys.argv[3]):
            try:
                with open(sys.argv[3], "r", encoding="utf-8") as _fp:
                    prev_data = json.load(_fp)
            except Exception:
                prev_data = None
        res = _executar_dialogo_cotas_tk(preview_data=prev_data)
        if res is not None:
            with open(out_path, "w", encoding="utf-8") as _f:
                json.dump(res, _f)
