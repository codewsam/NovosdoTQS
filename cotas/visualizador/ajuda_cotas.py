# -*- coding: utf-8 -*-
"""
G3 Plugins - Guia Visual Interativo ("Ajuda") da tela Criar Cotas.
Sidebar separada por grupos (COTAS / INVERTER E ORGANIZAR),
com imagens interativas: clique nos baloes numerados para ver cada funcao.
"""

import os
import tkinter as tk

_DIR_VIS = os.path.dirname(os.path.abspath(__file__))
_DIR_COTAS = os.path.dirname(_DIR_VIS)
_DIR_RAIZ = os.path.dirname(_DIR_COTAS)
_DIR_IMGS = os.path.join(_DIR_VIS, "ajuda_imgs")


GRUPOS_AJUDA = [
    (
        "COTAS",
        [
            {
                "id": "exterior",
                "icone": "📐",
                "titulo": "Exterior",
                "blocos": [
                    {
                        "titulo": "Visão Geral — Perímetro (Automático)",
                        "imagem": "exterior_inicio.png",
                        "itens": [
                            {
                                "num": "1", "cor": "#3b82f6",
                                "titulo": "Modos Exterior (Automático / Por Área)",
                                "desc": (
                                    "• Perímetro (Automático): identifica o contorno todo da fôrma sozinho (inclusive lados inclinados) e já gera as cotas externas.\n"
                                    "• Perímetro (Por Área): você escolhe só os trechos que quer cotar usando a Caneta ou o Retângulo."
                                ),
                                "hotspots": [(350, 146, 716, 184), (14, 116, 282, 200)],
                            },
                            {
                                "num": "2", "cor": "#38bdf8",
                                "titulo": "Opções de Perímetro",
                                "desc": (
                                    "• Cota geral (perímetro): liga ou desliga a cota externa com o tamanho total de cada lado.\n"
                                    "• Cotar detalhe: acrescenta cotas menores dos detalhes do contorno.\n"
                                    "• Arredondar valores: troca entre medidas arredondadas (padrão de obra) e medidas exatas."
                                ),
                                "hotspots": [(350, 544, 657, 582), (14, 520, 282, 606)],
                            },
                            {
                                "num": "3", "cor": "#a78bfa",
                                "titulo": "Circular área extra (✎ Circular)",
                                "desc": (
                                    "Mesmo no modo Automático, se faltar algum trecho, clique em '✎ Circular' e contorne a região "
                                    "com o mouse que ele gera as cotas extras ali."
                                ),
                                "hotspots": [(1116, 196, 1404, 234), (1364, 96, 1435, 126)],
                            },
                            {
                                "num": "4", "cor": "#fb7185",
                                "titulo": "Achar sobreposição e Ocultar",
                                "desc": (
                                    "• ◎ Achar sobreposição ▾: circula onde tem cota batendo em texto, pilar ou viga e libera o botão '✦ Resolver' (mais detalhes na aba 🎯 Sobreposições).\n"
                                    "• 👁 Ocultar: deixa clicar nas cotas para esconder ou trazer de volta. Se preferir, basta apontar o mouse e apertar Delete no teclado."
                                ),
                                "hotspots": [(1412, 261, 1696, 299), (1442, 96, 1666, 126)],
                            },
                            {
                                "num": "5", "cor": "#fbbf24",
                                "titulo": "Restaurar, Desfazer e Enquadrar",
                                "desc": (
                                    "• Restaurar: volta todas as cotas para a posição inicial.\n"
                                    "• ↶ Desfazer (Ctrl+Z): volta um passo por vez.\n"
                                    "• Enquadrar: centraliza a planta toda na tela de novo."
                                ),
                                "hotspots": [(1603, 196, 1907, 234), (1672, 96, 1906, 126)],
                            },
                            {
                                "num": "6", "cor": "#34d399",
                                "titulo": "Filtros de camadas",
                                "desc": (
                                    "Liga ou desliga Pilares, Vigas, Lajes, Cortes, Cotas existentes e Linha auxiliar "
                                    "para deixar o visual mais limpo enquanto confere as cotas."
                                ),
                                "hotspots": [(1465, 841, 1700, 879), (1760, 774, 1892, 946)],
                            },
                            {
                                "num": "7", "cor": "#2563eb",
                                "titulo": "Aplicar no TQS ▸",
                                "desc": (
                                    "Depois que tudo estiver do jeito que você quer na prévia, clique aqui para mandar "
                                    "exatamente esse resultado para o DWG no TQS."
                                ),
                                "hotspots": [(1372, 903, 1665, 941), (1768, 992, 1908, 1032)],
                            },
                        ],
                    },
                    {
                        "titulo": "Perímetro (Por Área) — Usando a Caneta",
                        "imagem": "exterior_caneta.png",
                        "itens": [
                            {
                                "num": "1", "cor": "#3b82f6",
                                "titulo": "Ative 'Perímetro (Por Área)'",
                                "desc": (
                                    "Use esse modo quando quiser cotar só algumas fachadas ou trechos específicos "
                                    "em vez da fôrma inteira."
                                ),
                                "hotspots": [(312, 230, 566, 266), (12, 169, 282, 206)],
                            },
                            {
                                "num": "2", "cor": "#38bdf8",
                                "titulo": "Caneta, Retângulo ou Ajustar",
                                "desc": (
                                    "• ✎ Caneta: você desenha livremente em volta dos pilares e vigas que quer cotar.\n"
                                    "• ▭ Retângulo: puxa um quadrado simples na região.\n"
                                    "• ✋ Ajustar: volta para mexer nas cotas (mover linha, esticar ponta ou arrastar número)."
                                ),
                                "hotspots": [(465, 182, 729, 218), (294, 130, 526, 157)],
                            },
                            {
                                "num": "3", "cor": "#a78bfa",
                                "titulo": "Contorne o trecho e solte",
                                "desc": (
                                    "Segure o botão esquerdo do mouse, circule o trecho que quer cotar "
                                    "(como a V101 de P2 a P4 aí no print) e solte — as cotas em pedaços e a geral aparecem na hora."
                                ),
                                "hotspots": [(374, 430, 706, 466), (440, 310, 995, 415)],
                            },
                            {
                                "num": "4", "cor": "#fb7185",
                                "titulo": "Limpar áreas (ou Ctrl+Z)",
                                "desc": (
                                    "Apaga todas as áreas que você circulou de uma vez. Se quiser tirar só a última, "
                                    "é só dar Ctrl+Z."
                                ),
                                "hotspots": [(775, 182, 1005, 218), (531, 130, 626, 157)],
                            },
                        ],
                    },
                ],
            },
            {
                "id": "sobreposicoes",
                "icone": "🎯",
                "titulo": "Sobreposições",
                "blocos": [
                    {
                        "titulo": "Detectar, Filtrar e Resolver",
                        "imagem": "cotas_sobreposicoes.png",
                        "itens": [
                            {
                                "num": "1", "cor": "#fb7185",
                                "titulo": "◎ Achar sobreposição / Sobreposições (N)",
                                "desc": (
                                    "Ativa a conferência de sobreposições usando a fonte real do TQS e já mostra quantas encontrou. "
                                    "Quando zerar tudo, o botão fica verde."
                                ),
                                "hotspots": [(1636, 140, 1895, 176), (1442, 95, 1597, 127)],
                            },
                            {
                                "num": "2", "cor": "#38bdf8",
                                "titulo": "Menu ▾ (Tipos de sobreposição)",
                                "desc": (
                                    "Clique na setinha ▾ para escolher o que realmente te incomoda circular: "
                                    "Cota × Cota, Cota × Textos, Cota × Pilar, Cota × Viga ou Linha × Pilar."
                                ),
                                "hotspots": [(1648, 210, 1895, 246), (1442, 131, 1586, 272)],
                            },
                            {
                                "num": "3", "cor": "#3b82f6",
                                "titulo": "✦ Resolver (ajuste automático)",
                                "desc": (
                                    "Aparece sozinho quando há alguma sobreposição. Ele tenta mover a cota só uns centímetros "
                                    "para tirar do conflito — se não achar espaço livre perto, deixa parada para você ajeitar na mão. "
                                    "Ctrl+Z desfaz tudo."
                                ),
                                "hotspots": [(918, 167, 1235, 203), (1361, 95, 1437, 127)],
                            },
                            {
                                "num": "4", "cor": "#fbbf24",
                                "titulo": "Círculos vermelhos na planta",
                                "desc": (
                                    "Cada círculo aponta direto onde tem conflito de acordo com o que está marcado no filtro. "
                                    "Assim que você move ou apaga a cota, o círculo some na hora."
                                ),
                                "hotspots": [(440, 252, 794, 288), (785, 300, 920, 410)],
                            },
                            {
                                "num": "5", "cor": "#34d399",
                                "titulo": "Filtros de camadas",
                                "desc": (
                                    "Esconda ou mostre Pilares, Vigas, Lajes, Cortes, Cotas existentes e Linha auxiliar — "
                                    "o aviso de sobreposição também respeita só o que estiver ligado aqui."
                                ),
                                "hotspots": [(1479, 842, 1712, 878), (1764, 774, 1894, 948)],
                            },
                        ],
                    },
                ],
            },
            {
                "id": "interior",
                "icone": "📏",
                "titulo": "Interior",
                "blocos": [
                    {
                        "titulo": "Interno (Automático)",
                        "imagem": "interior_auto.png",
                        "itens": [
                            {
                                "num": "1", "cor": "#3b82f6",
                                "titulo": "Interno (Automático)",
                                "desc": (
                                    "Mapeia sozinho todas as lajes, vazios e poços de elevador (pilares em U) em qualquer ângulo "
                                    "e já gera as cotas internas de uma vez."
                                ),
                                "hotspots": [(335, 231, 696, 269), (14, 231, 282, 268)],
                            },
                            {
                                "num": "2", "cor": "#38bdf8",
                                "titulo": "Complemento rápido (Linha livre e Clicar laje)",
                                "desc": (
                                    "Se quiser acrescentar mais alguma cota interna sem perder o que o automático gerou, "
                                    "é só clicar em '╱ Linha livre ▾' ou '✚ Clicar laje' direto nessa barrinha."
                                ),
                                "hotspots": [(645, 159, 1020, 197), (354, 122, 545, 148)],
                            },
                            {
                                "num": "3", "cor": "#34d399",
                                "titulo": "Cadeias contínuas (vão | viga | vão)",
                                "desc": (
                                    "As cotas já saem alinhadas em cadeias contínuas cotando o vão da laje e a espessura "
                                    "de cada viga no caminho, respeitando tanto 0°/90° quanto trechos inclinados."
                                ),
                                "hotspots": [(1410, 341, 1736, 379), (1050, 290, 1220, 440)],
                            },
                            {
                                "num": "4", "cor": "#fbbf24",
                                "titulo": "Ajustar na mão ou apagar com Delete",
                                "desc": (
                                    "• Arraste a linha para mover a cadeia inteira, a ponta para esticar/encolher, ou o número para mudar só o texto.\n"
                                    "• Para apagar qualquer cota, aponte o mouse e aperte Delete no teclado (Ctrl+Z traz de volta)."
                                ),
                                "hotspots": [(1410, 601, 1750, 639), (830, 560, 1000, 670)],
                            },
                        ],
                    },
                    {
                        "titulo": "Interno (Manual) — Clicar na Laje",
                        "imagem": "interior_clicar_laje.png",
                        "itens": [
                            {
                                "num": "1", "cor": "#3b82f6",
                                "titulo": "Interno (Manual)",
                                "desc": (
                                    "Começa com a planta limpa para você montar só as cotas internas que quiser, "
                                    "usando '✚ Clicar laje' ou '╱ Linha livre'."
                                ),
                                "hotspots": [(335, 271, 714, 309), (14, 271, 282, 308)],
                            },
                            {
                                "num": "2", "cor": "#34d399",
                                "titulo": "✚ Clicar laje",
                                "desc": (
                                    "Com 1 clique dentro de qualquer laje, vazio ou poço de elevador (pilar em U), "
                                    "ele já cria as 2 cotas ortogonais no ângulo certo daquela laje."
                                ),
                                "hotspots": [(555, 176, 926, 214), (409, 121, 492, 147)],
                            },
                            {
                                "num": "3", "cor": "#38bdf8",
                                "titulo": "Conecta lajes vizinhas + espessura da viga",
                                "desc": (
                                    "Quando você clica numa laje vizinha (como L105 e L113 aí no print), o plugin alinha "
                                    "as duas na mesma reta, já cota a viga divisória (12) e junta tudo numa cadeia contínua."
                                ),
                                "hotspots": [(1345, 371, 1666, 409), (790, 405, 880, 485)],
                            },
                            {
                                "num": "4", "cor": "#fb7185",
                                "titulo": "✋ Ajustar e Limpar internas",
                                "desc": (
                                    "• ✋ Ajustar: volta para mover linhas, esticar pontas ou reposicionar números.\n"
                                    "• Limpar internas: apaga de uma vez as cotas manuais (ou use Ctrl+Z para voltar 1 clique)."
                                ),
                                "hotspots": [(1120, 176, 1382, 214), (496, 121, 678, 147)],
                            },
                        ],
                    },
                    {
                        "titulo": "Linha Livre — Grudando em cota existente",
                        "imagem": "interior_linha_grudar.png",
                        "itens": [
                            {
                                "num": "1", "cor": "#3b82f6",
                                "titulo": "╱ Linha livre",
                                "desc": (
                                    "Permite puxar uma cota de ponto a ponto em qualquer ângulo ou direção, "
                                    "com snap automático em cantos de pilares, faces de vigas e pontas de cotas."
                                ),
                                "hotspots": [(465, 171, 810, 209), (296, 121, 404, 147)],
                            },
                            {
                                "num": "2", "cor": "#a78bfa",
                                "titulo": "Imã na ponta + alinhamento colinear (losango roxo)",
                                "desc": (
                                    "Ao encostar perto da ponta de uma cota que já existe, aparece o losango roxo: "
                                    "ele gruda exatamente no ponto e, se você puxar na mesma direção, trava a linha toda na mesma reta."
                                ),
                                "hotspots": [(1365, 436, 1726, 474), (995, 465, 1085, 545)],
                            },
                            {
                                "num": "3", "cor": "#38bdf8",
                                "titulo": "Prévia ao vivo com espessuras",
                                "desc": (
                                    "Enquanto você arrasta, a linha já vai mostrando os tracinhos e os valores de cada vão e viga "
                                    "que ela atravessa (como 53.5 | 12 | 303), antes mesmo de soltar o mouse."
                                ),
                                "hotspots": [(1365, 631, 1685, 669), (790, 620, 910, 725)],
                            },
                        ],
                    },
                    {
                        "titulo": "Linha Livre — Opções e Resultado",
                        "imagem": "interior_linha_opcoes.png",
                        "itens": [
                            {
                                "num": "1", "cor": "#38bdf8",
                                "titulo": "Opções da Linha livre (setinha ▾)",
                                "desc": (
                                    "• Cotar espessuras no caminho: corta automaticamente nas vigas que a linha atravessar. Desmarque se quiser uma cota única de ponta a ponta.\n"
                                    "• Grudar em cota existente: liga o imã roxo nas pontas para continuar uma cadeia que já existe."
                                ),
                                "hotspots": [(575, 177, 981, 215), (310, 152, 518, 240)],
                            },
                            {
                                "num": "2", "cor": "#34d399",
                                "titulo": "Cadeia unificada pronta",
                                "desc": (
                                    "Ao soltar o mouse, a nova cota se junta com a anterior (53.5 | 12 | 303 | 12 | 458) "
                                    "num único bloco alinhado — se precisar mover depois, vai tudo junto."
                                ),
                                "hotspots": [(1350, 496, 1718, 534), (975, 455, 1105, 555)],
                            },
                        ],
                    },
                ],
            },
            {
                "id": "completo",
                "icone": "🧩",
                "titulo": "Tudo junto",
                "blocos": [],
            },
        ],
    ),
    (
        "INVERTER E ORGANIZAR",
        [
            {
                "id": "organizar",
                "icone": "✨",
                "titulo": "Inverter e Organizar",
                "blocos": [],
            },
        ],
    ),
]

SECOES_AJUDA = [sec for _grp, secs in GRUPOS_AJUDA for sec in secs]


def _montar_canvas_interativo(parent, img_path, itens, max_w, max_h, img_refs=None):
    """
    Monta um Canvas interativo com a imagem anotada:
      - Hover sobre qualquer balao ou botao destacado acende um anel luminoso;
      - Clique abre um balao flutuante moderno com a explicacao da funcao (e Anterior/Proximo).
    """
    from PIL import Image, ImageTk

    im = Image.open(img_path)
    iw, ih = im.size
    escala = min(max_w / float(iw), max_h / float(ih), 1.0)
    nw, nh = max(240, int(round(iw * escala))), max(140, int(round(ih * escala)))
    tk_im = ImageTk.PhotoImage(im.resize((nw, nh), Image.LANCZOS))
    if img_refs is not None:
        img_refs.append(tk_im)

    wrap = tk.Frame(
        parent, bg="#0b1120", padx=2, pady=2,
        highlightthickness=1, highlightbackground="#cbd5e1"
    )
    wrap.pack(anchor="w")

    cv = tk.Canvas(wrap, width=nw, height=nh, bg="#080c14", highlightthickness=0, bd=0)
    cv.pack()
    cv.create_image(0, 0, image=tk_im, anchor="nw")
    cv._tk_im = tk_im

    hotspots_px = []
    for it in itens:
        rects = []
        for x0, y0, x1, y1 in (it.get("hotspots") or []):
            rects.append((x0 * escala, y0 * escala, x1 * escala, y1 * escala))
        hotspots_px.append(rects)

    estado_cv = {"hover": None, "sel": None}

    pop = tk.Frame(
        cv, bg="#0f172a", padx=12, pady=10,
        highlightthickness=2, highlightbackground="#38bdf8"
    )
    pop_hdr = tk.Frame(pop, bg="#0f172a")
    pop_hdr.pack(fill="x")

    pop_badge = tk.Label(
        pop_hdr, text="1", bg="#3b82f6", fg="#ffffff",
        font=("Segoe UI", 8, "bold"), width=2, pady=1
    )
    pop_badge.pack(side="left", padx=(0, 8))

    pop_tit = tk.Label(
        pop_hdr, text="", bg="#0f172a", fg="#f8fafc",
        font=("Segoe UI", 9, "bold"), anchor="w", justify="left", wraplength=275
    )
    pop_tit.pack(side="left", fill="x", expand=True)

    pop_desc = tk.Label(
        pop, text="", bg="#0f172a", fg="#cbd5e1",
        font=("Segoe UI", 8), anchor="w", justify="left", wraplength=315
    )
    pop_desc.pack(fill="x", pady=(6, 8))

    pop_foot = tk.Frame(pop, bg="#0f172a")
    pop_foot.pack(fill="x")

    def _fechar_pop():
        pop.place_forget()
        estado_cv["sel"] = None
        _redesenhar_aneis()

    def _navegar(delta):
        if not itens:
            return
        cur = 0 if estado_cv["sel"] is None else estado_cv["sel"]
        _selecionar((cur + delta) % len(itens))

    tk.Button(
        pop_hdr, text="✕", command=_fechar_pop,
        bg="#0f172a", fg="#94a3b8", activebackground="#1e293b", activeforeground="#ffffff",
        relief="flat", bd=0, padx=4, pady=0, font=("Segoe UI", 8, "bold"), cursor="hand2"
    ).pack(side="right", padx=(6, 0))

    tk.Button(
        pop_foot, text="◀ Anterior", command=lambda: _navegar(-1),
        bg="#1e293b", fg="#e2e8f0", activebackground="#334155", activeforeground="#ffffff",
        relief="flat", bd=0, padx=8, pady=2, font=("Segoe UI", 8, "bold"), cursor="hand2"
    ).pack(side="left")

    pop_cnt = tk.Label(
        pop_foot, text="", bg="#0f172a", fg="#64748b",
        font=("Segoe UI", 8, "bold")
    )
    pop_cnt.pack(side="left", expand=True)

    tk.Button(
        pop_foot, text="Próximo ▶", command=lambda: _navegar(1),
        bg="#2563eb", fg="#ffffff", activebackground="#1d4ed8", activeforeground="#ffffff",
        relief="flat", bd=0, padx=8, pady=2, font=("Segoe UI", 8, "bold"), cursor="hand2"
    ).pack(side="right")

    def _achar_idx_em(mx, my):
        for ordem in (0, 1):
            for idx, rects in enumerate(hotspots_px):
                if ordem < len(rects):
                    x0, y0, x1, y1 = rects[ordem]
                    if (x0 - 4) <= mx <= (x1 + 4) and (y0 - 4) <= my <= (y1 + 4):
                        return idx
        return None

    def _redesenhar_aneis():
        cv.delete("hs_ring")
        for idx_alvo, eh_sel in ((estado_cv["hover"], False), (estado_cv["sel"], True)):
            if idx_alvo is None or idx_alvo >= len(hotspots_px):
                continue
            cor_it = itens[idx_alvo].get("cor", "#38bdf8")
            for x0, y0, x1, y1 in hotspots_px[idx_alvo]:
                pad = 3 if eh_sel else 2
                cv.create_rectangle(
                    x0 - pad, y0 - pad, x1 + pad, y1 + pad,
                    outline="#ffffff" if eh_sel else cor_it,
                    width=2.6 if eh_sel else 2.0,
                    dash=() if eh_sel else (4, 2),
                    tags="hs_ring"
                )

    def _posicionar_pop(idx):
        it = itens[idx]
        cor_it = it.get("cor", "#38bdf8")
        pop.configure(highlightbackground=cor_it)
        pop_badge.configure(text=it["num"], bg=cor_it)
        pop_tit.configure(text=it["titulo"])
        pop_desc.configure(text=it["desc"])
        pop_cnt.configure(text="%d / %d" % (idx + 1, len(itens)))

        pop.update_idletasks()
        pw = max(315, pop.winfo_reqwidth())
        ph = max(120, pop.winfo_reqheight())
        rects = hotspots_px[idx]
        if rects:
            rx0, ry0, rx1, ry1 = rects[0]
            if ry1 + ph + 14 <= nh:
                py = ry1 + 8
            elif ry0 - ph - 14 >= 0:
                py = ry0 - ph - 8
            else:
                py = max(8, min(nh - ph - 8, 0.5 * (ry0 + ry1) - 0.5 * ph))
            px = 0.5 * (rx0 + rx1) - 0.5 * pw
            px = max(8, min(nw - pw - 8, px))
        else:
            px, py = max(8, (nw - pw) * 0.5), max(8, (nh - ph) * 0.5)

        pop.place(x=int(px), y=int(py), anchor="nw")
        pop.lift()

    def _selecionar(idx):
        if idx is None or idx < 0 or idx >= len(itens):
            _fechar_pop()
            return
        estado_cv["sel"] = idx
        _redesenhar_aneis()
        _posicionar_pop(idx)

    def _on_move(ev):
        idx = _achar_idx_em(ev.x, ev.y)
        if idx != estado_cv["hover"]:
            estado_cv["hover"] = idx
            cv.configure(cursor="hand2" if idx is not None else "arrow")
            _redesenhar_aneis()

    def _on_leave(_ev):
        if estado_cv["hover"] is not None:
            estado_cv["hover"] = None
            cv.configure(cursor="arrow")
            _redesenhar_aneis()

    def _on_click(ev):
        idx = _achar_idx_em(ev.x, ev.y)
        if idx is None:
            if estado_cv["sel"] is not None:
                _fechar_pop()
            return
        if estado_cv["sel"] == idx and pop.winfo_ismapped():
            _fechar_pop()
        else:
            _selecionar(idx)

    cv.bind("<Motion>", _on_move)
    cv.bind("<Leave>", _on_leave)
    cv.bind("<Button-1>", _on_click)
    return wrap, _selecionar


def _abrir_imagem_zoom(parent, img_path, titulo, itens=None):
    """Abre a imagem anotada limpa em tela cheia — 100% interativa ao clicar nos baloes."""
    if not os.path.exists(img_path):
        return
    try:
        from PIL import Image
    except Exception:
        return

    top = tk.Toplevel(parent)
    top.title(titulo)
    top.configure(bg="#080c14")
    top.transient(parent)
    top.attributes("-topmost", True)

    sw = top.winfo_screenwidth()
    sh = top.winfo_screenheight()
    mw = int(sw * 0.90)
    mh = int(sh * 0.86)

    body_z = tk.Frame(top, bg="#080c14", padx=6, pady=6)
    body_z.pack()

    refs_z = []
    _montar_canvas_interativo(
        body_z, img_path, itens or [], max_w=mw, max_h=mh, img_refs=refs_z
    )
    top._refs = refs_z
    top.bind("<Escape>", lambda _e: top.destroy())

    top.update_idletasks()
    w = top.winfo_reqwidth()
    h = top.winfo_reqheight()
    top.geometry("%dx%d+%d+%d" % (w, h, max(10, (sw - w) // 2), max(10, (sh - h) // 2)))


def abrir_ajuda_cotas(parent_root, secao_inicial="exterior"):
    """
    Abre a janela de Ajuda organizada por grupos e secoes sobre a janela Criar Cotas.
    Se ja houver uma janela de ajuda aberta, apenas traz para frente na secao pedida.
    """
    C_BG_TOP = "#e6f2ff"
    C_WHITE = "#ffffff"
    C_SIDE = "#f8fbff"
    C_CARD = "#f8fafc"
    C_CARD_SEL = "#eff6ff"
    C_BORDER = "#dbeafe"
    C_BORDER_SUB = "#e2e8f0"
    C_ACCENT = "#2563eb"
    C_TEXT = "#0f172a"
    C_MUTED = "#475569"
    C_SUBTLE = "#64748b"

    win_exist = getattr(parent_root, "_g3_ajuda_win", None)
    if win_exist is not None:
        try:
            if win_exist.winfo_exists():
                win_exist.lift()
                win_exist.focus_force()
                fn_sel = getattr(win_exist, "_selecionar_secao", None)
                if callable(fn_sel):
                    fn_sel(secao_inicial)
                return
        except Exception:
            pass

    win = tk.Toplevel(parent_root)
    parent_root._g3_ajuda_win = win
    win.title("G3 Plugins — Ajuda: Criar Cotas")
    win.configure(bg=C_WHITE)
    win.transient(parent_root)
    win.attributes("-topmost", True)
    win.minsize(820, 560)

    # --- CABECALHO ---
    hdr = tk.Frame(win, bg=C_BG_TOP, padx=18, pady=11)
    hdr.pack(fill="x")

    tk.Label(
        hdr, text="?", bg=C_ACCENT, fg=C_WHITE,
        font=("Segoe UI", 11, "bold"), width=2, pady=1
    ).pack(side="left", padx=(0, 10))

    tbox = tk.Frame(hdr, bg=C_BG_TOP)
    tbox.pack(side="left", fill="x", expand=True)
    tk.Label(
        tbox, text="Ajuda — Criar Cotas", bg=C_BG_TOP, fg=C_TEXT,
        font=("Segoe UI", 11, "bold"), anchor="w"
    ).pack(fill="x")
    tk.Label(
        tbox, text="Guia visual interativo organizado por seção",
        bg=C_BG_TOP, fg=C_MUTED, font=("Segoe UI", 8), anchor="w"
    ).pack(fill="x")

    tk.Frame(win, bg=C_BORDER, height=1).pack(fill="x")

    # --- CORPO: BARRA LATERAL SEPARADA POR GRUPOS + CONTEUDO ROLAVEL ---
    body = tk.Frame(win, bg=C_WHITE)
    body.pack(fill="both", expand=True)

    sidebar = tk.Frame(body, bg=C_SIDE, width=220, padx=10, pady=14)
    sidebar.pack(side="left", fill="y")
    sidebar.pack_propagate(False)

    tk.Frame(body, bg=C_BORDER_SUB, width=1).pack(side="left", fill="y")

    right_wrap = tk.Frame(body, bg=C_WHITE)
    right_wrap.pack(side="left", fill="both", expand=True)

    sc_canvas = tk.Canvas(right_wrap, bg=C_WHITE, highlightthickness=0, bd=0)
    sc_bar = tk.Scrollbar(right_wrap, orient="vertical", command=sc_canvas.yview)
    sc_canvas.configure(yscrollcommand=sc_bar.set)
    sc_bar.pack(side="right", fill="y")
    sc_canvas.pack(side="left", fill="both", expand=True)

    content = tk.Frame(sc_canvas, bg=C_WHITE, padx=22, pady=18)
    content_win = sc_canvas.create_window((0, 0), window=content, anchor="nw")

    def _on_content_cfg(_e=None):
        sc_canvas.configure(scrollregion=sc_canvas.bbox("all"))

    def _on_canvas_cfg(ev):
        sc_canvas.itemconfigure(content_win, width=ev.width)

    content.bind("<Configure>", _on_content_cfg)
    sc_canvas.bind("<Configure>", _on_canvas_cfg)

    def _on_wheel(ev):
        if sc_canvas.winfo_exists():
            sc_canvas.yview_scroll(int(-1 * (ev.delta / 120)), "units")

    win.bind("<MouseWheel>", _on_wheel)
    win.bind("<Escape>", lambda _e: win.destroy())

    nav_btns = {}
    img_refs = []

    def _render_secao(sec_id):
        sec = next((s for s in SECOES_AJUDA if s["id"] == sec_id), SECOES_AJUDA[0])

        for sid, widgets in nav_btns.items():
            ativo = (sid == sec["id"])
            bg_i = C_CARD_SEL if ativo else C_SIDE
            widgets["card"].configure(
                bg=bg_i,
                highlightbackground=C_ACCENT if ativo else C_SIDE,
                highlightthickness=1,
            )
            widgets["bar"].configure(bg=C_ACCENT if ativo else bg_i)
            widgets["lbl"].configure(
                bg=bg_i, fg=C_ACCENT if ativo else C_TEXT,
                font=("Segoe UI", 9, "bold") if ativo else ("Segoe UI", 9),
            )

        for ch in content.winfo_children():
            ch.destroy()
        img_refs.clear()

        blocos = sec.get("blocos") or []
        tem_alguma_img = any(
            b.get("imagem") and os.path.exists(os.path.join(_DIR_IMGS, b["imagem"]))
            for b in blocos
        )

        # Titulo da secao + orientacao em negrito logo abaixo
        tk.Label(
            content, text="%s  %s" % (sec["icone"], sec["titulo"]),
            bg=C_WHITE, fg=C_TEXT, font=("Segoe UI", 14, "bold"), anchor="w"
        ).pack(fill="x")

        if tem_alguma_img:
            hint_row = tk.Frame(content, bg=C_WHITE)
            hint_row.pack(fill="x", pady=(3, 14))
            tk.Label(
                hint_row, text="👆  Clique em qualquer balão numerado na imagem para ver o que a função faz",
                bg=C_WHITE, fg=C_TEXT, font=("Segoe UI", 8, "bold"), anchor="w"
            ).pack(side="left")
            tk.Label(
                hint_row, text="  •  Use '🔍 Ampliar' para tela cheia",
                bg=C_WHITE, fg=C_SUBTLE, font=("Segoe UI", 8), anchor="w"
            ).pack(side="left")

        for idx_b, bloco in enumerate(blocos):
            if idx_b > 0:
                tk.Frame(content, bg=C_BORDER_SUB, height=1).pack(fill="x", pady=(18, 16))

            itens_b = bloco.get("itens") or []
            img_nome = bloco.get("imagem")
            img_path = os.path.join(_DIR_IMGS, img_nome) if img_nome else None
            tem_img = bool(img_path and os.path.exists(img_path))

            hdr_b = tk.Frame(content, bg=C_WHITE)
            hdr_b.pack(fill="x", pady=(0, 8))

            if bloco.get("titulo"):
                tk.Label(
                    hdr_b, text=bloco["titulo"],
                    bg=C_WHITE, fg=C_TEXT, font=("Segoe UI", 10, "bold"), anchor="w"
                ).pack(side="left")

            if tem_img:
                tit_z = "%s — %s" % (sec["titulo"], bloco.get("titulo") or "")
                tk.Button(
                    hdr_b, text="🔍 Ampliar",
                    command=lambda p=img_path, t=tit_z, it=itens_b: _abrir_imagem_zoom(win, p, t, it),
                    bg=C_CARD_SEL, fg=C_ACCENT, activebackground="#dbeafe", activeforeground="#1d4ed8",
                    relief="flat", bd=0, padx=9, pady=2, font=("Segoe UI", 8, "bold"),
                    cursor="hand2", highlightthickness=1, highlightbackground="#93c5fd"
                ).pack(side="right")

                try:
                    _montar_canvas_interativo(
                        content, img_path, itens_b, max_w=730, max_h=470, img_refs=img_refs
                    )
                except Exception:
                    pass
            else:
                for it in itens_b:
                    card = tk.Frame(
                        content, bg=C_CARD, padx=14, pady=10,
                        highlightthickness=1, highlightbackground=C_BORDER_SUB
                    )
                    card.pack(fill="x", pady=(0, 8))

                    row_top = tk.Frame(card, bg=C_CARD)
                    row_top.pack(fill="x")

                    tk.Label(
                        row_top, text=it["num"], bg=it["cor"], fg=C_WHITE,
                        font=("Segoe UI", 8, "bold"), width=2, pady=1
                    ).pack(side="left", padx=(0, 9))

                    tk.Label(
                        row_top, text=it["titulo"], bg=C_CARD, fg=C_TEXT,
                        font=("Segoe UI", 9, "bold"), anchor="w"
                    ).pack(side="left", fill="x", expand=True)

                    tk.Label(
                        card, text=it["desc"], bg=C_CARD, fg=C_MUTED,
                        font=("Segoe UI", 8), anchor="w", justify="left", wraplength=640
                    ).pack(fill="x", padx=(29, 0), pady=(4, 0))

        sc_canvas.yview_moveto(0.0)

    # Sidebar separada por grupos (COTAS / INVERTER E ORGANIZAR)
    for idx_g, (grp_tit, grp_secs) in enumerate(GRUPOS_AJUDA):
        if idx_g > 0:
            tk.Frame(sidebar, bg=C_BORDER_SUB, height=1).pack(fill="x", padx=4, pady=(10, 10))
        tk.Label(
            sidebar, text=grp_tit, bg=C_SIDE, fg=C_SUBTLE,
            font=("Segoe UI", 7, "bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(0, 6))

        for sec in grp_secs:
            sid = sec["id"]
            c_nav = tk.Frame(sidebar, bg=C_SIDE, cursor="hand2")
            c_nav.pack(fill="x", pady=(0, 4))

            bar_nav = tk.Frame(c_nav, bg=C_SIDE, width=3)
            bar_nav.pack(side="left", fill="y")

            lbl_nav = tk.Label(
                c_nav, text=" %s  %s" % (sec["icone"], sec["titulo"]),
                bg=C_SIDE, fg=C_TEXT, font=("Segoe UI", 9), anchor="w", padx=8, pady=7, cursor="hand2"
            )
            lbl_nav.pack(side="left", fill="x", expand=True)

            nav_btns[sid] = {"card": c_nav, "bar": bar_nav, "lbl": lbl_nav}
            for wid in (c_nav, bar_nav, lbl_nav):
                wid.bind("<Button-1>", lambda _e, k=sid: _render_secao(k))

    win._selecionar_secao = _render_secao
    _render_secao(secao_inicial)

    win.update_idletasks()
    w, h = 1010, 660
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+%d+%d" % (w, h, max(10, (sw - w) // 2), max(10, (sh - h) // 2)))
