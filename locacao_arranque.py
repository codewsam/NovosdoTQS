# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - PAREDE DE CONCRETO: LOCACAO DE ARRANQUE
================================================================================
Distribui automaticamente bolinhas de arranque ao longo do eixo central de
todas as PAREDES DE CONCRETO do desenho (Nivel 240 sem hachura de alvenaria
do Nivel 246):
  - Trechos retos: bolinhas no Nivel 244 (Cor: Por nivel, Estilo: -1, r=2.5 cm)
  - Interseccoes (L, T, +): bolinhas no Nivel 245 (Cor: Por nivel, Estilo: -1, r=2.5 cm)

Fluxo:
  1. Abre dialogo limpo (em processo pythonw isolado) perguntando o espacamento (cm).
  2. Permite marcar os vaos de porta usando janela retangular nativa do TQS
     (rubberband GetSecondPoint). Ao pressionar <Esc>, <Enter> ou Botao Direito,
     executa imediatamente.
  3. Integrado ao Desfazer universal (g3_undo).
================================================================================
"""
import os
import sys
import json
import math
import shutil
import ctypes
import traceback
import subprocess

try:
    from TQS import TQSDwg, TQSEag, TQSUtil
except Exception:
    TQSDwg = None
    TQSEag = None
    TQSUtil = None

NIVEL_PAREDE = 240
NIVEL_VAO_255 = 255
NIVEL_ALVENARIA = 246
NIVEL_HACHURA_EXCLUIR = 249
NIVEL_ARRANQUE = 244
NIVEL_INTERSECCAO = 245
COR_POR_NIVEL = -1       # Por nivel
ESTILO_POR_NIVEL = -1    # -1: Por nivel
RAIO_ARRANQUE = 2.5

ESPESSURA_MIN_CM = 6.0
ESPESSURA_MAX_CM = 40.0


# ==============================================================================
# INTERFACE G3 PARA INFORMAR O ESPACAMENTO (PROCESSO ISOLADO)
# ==============================================================================
def _localizar_pythonw():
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


def _executar_dialogo_espacamento_tk(valor_padrao=30.0):
    """Abre dialogo limpo no padrao visual G3 para informar o espacamento em cm."""
    import tkinter as tk

    resultado = {"valor": None}

    C_BG_TOP = "#e6f2ff"
    C_WHITE = "#ffffff"
    C_CARD = "#f8fbff"
    C_BORDER = "#cfe4fc"
    C_ACCENT = "#2563eb"
    C_ACCENT_DARK = "#1d4ed8"
    C_TEXT = "#0f172a"
    C_MUTED = "#475569"

    root = tk.Tk()
    root.title("G3 Plugins - Locação de Arranque")
    root.configure(bg=C_WHITE)
    root.resizable(False, False)
    root.attributes("-topmost", True)

    w, h = 420, 274
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    root.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, (sh - h) // 2))

    # Cabecalho suave
    top = tk.Frame(root, bg=C_BG_TOP, padx=18, pady=14)
    top.pack(fill="x")
    tk.Label(
        top, text="Locação de Arranque", bg=C_BG_TOP, fg=C_TEXT,
        font=("Segoe UI", 12, "bold"), anchor="w"
    ).pack(fill="x")
    tk.Label(
        top, text="Paredes de Concreto  •  Nível 244 (trechos) e Nível 245 (intersecções)",
        bg=C_BG_TOP, fg=C_MUTED, font=("Segoe UI", 8), anchor="w"
    ).pack(fill="x", pady=(2, 0))
    tk.Frame(root, bg=C_BORDER, height=1).pack(fill="x")

    # Corpo
    body = tk.Frame(root, bg=C_WHITE, padx=18, pady=14)
    body.pack(fill="both", expand=True)

    row = tk.Frame(body, bg=C_WHITE)
    row.pack(fill="x")
    tk.Label(
        row, text="Espaçamento entre arranques (cm):", bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9, "bold"), anchor="w"
    ).pack(side="left")

    var_esp = tk.StringVar(master=root, value=("%g" % valor_padrao))
    ent = tk.Entry(
        row, textvariable=var_esp, width=10, justify="center",
        font=("Segoe UI", 10, "bold"), fg=C_TEXT, bg=C_CARD,
        relief="flat", highlightthickness=1, highlightbackground=C_BORDER,
        highlightcolor=C_ACCENT
    )
    ent.pack(side="right", ipady=4)

    lbl_erro = tk.Label(
        body, text="", bg=C_WHITE, fg="#dc2626",
        font=("Segoe UI", 8), anchor="w"
    )
    lbl_erro.pack(fill="x", pady=(4, 0))

    dica = tk.Frame(
        body, bg=C_CARD, padx=10, pady=8,
        highlightthickness=1, highlightbackground=C_BORDER
    )
    dica.pack(fill="x", pady=(6, 0))
    tk.Label(
        dica,
        text="Próximo passo: selecione com janela retangular (2 cliques) os trechos\n"
             "do Nível 255 (janelas) ONDE PODE TER arranque. Ao terminar, pressione\n"
             "<Esc>, <Enter> ou botão direito para gerar em todas as paredes + selecionados.",
        bg=C_CARD, fg=C_MUTED, font=("Segoe UI", 8),
        justify="left", anchor="w"
    ).pack(fill="x")

    # Rodape com botoes
    foot = tk.Frame(root, bg=C_WHITE, padx=18, pady=12)
    foot.pack(fill="x", side="bottom")

    def _confirmar(_evt=None):
        txt = (var_esp.get() or "").strip().replace(",", ".")
        try:
            v = float(txt)
            if v <= 0 or v > 500:
                raise ValueError("fora da faixa")
        except Exception:
            lbl_erro.configure(text="Informe um espaçamento válido em cm (ex: 15, 20 ou 30).")
            ent.focus_set()
            ent.select_range(0, "end")
            return
        resultado["valor"] = v
        root.destroy()

    def _cancelar(_evt=None):
        resultado["valor"] = None
        root.destroy()

    btn_ok = tk.Button(
        foot, text="Continuar ▸", command=_confirmar,
        bg=C_ACCENT, fg=C_WHITE, activebackground=C_ACCENT_DARK, activeforeground=C_WHITE,
        relief="flat", bd=0, padx=16, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2"
    )
    btn_ok.pack(side="right")

    btn_cancel = tk.Button(
        foot, text="Cancelar", command=_cancelar,
        bg=C_WHITE, fg=C_MUTED, activebackground=C_CARD, activeforeground=C_TEXT,
        relief="flat", bd=0, padx=12, pady=6, font=("Segoe UI", 9), cursor="hand2",
        highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_cancel.pack(side="right", padx=(0, 8))

    root.bind("<Return>", _confirmar)
    root.bind("<Escape>", _cancelar)
    root.protocol("WM_DELETE_WINDOW", _cancelar)
    try:
        root.lift()
        root.focus_force()
    except Exception:
        pass
    ent.focus_set()
    ent.select_range(0, "end")
    try:
        root.mainloop()
    finally:
        try:
            tk._default_root = None
        except Exception:
            pass
    return resultado["valor"]


def _perguntar_espacamento(valor_padrao=30.0):
    """Abre o dialogo de espacamento em processo pythonw isolado (zero conflito Tcl/Tk)."""
    py_exe = _localizar_pythonw()
    script_path = os.path.abspath(__file__)
    if py_exe and os.path.exists(script_path):
        pasta_temp = os.environ.get("TEMP", os.path.dirname(script_path))
        json_out = os.path.join(pasta_temp, "g3_arranque_esp_%d.json" % os.getpid())
        if os.path.exists(json_out):
            try:
                os.remove(json_out)
            except Exception:
                pass
        try:
            creationflags = 0x08000000  # CREATE_NO_WINDOW
            subprocess.run(
                [py_exe, script_path, "--dialog-arranque", json_out, str(valor_padrao)],
                cwd=os.path.dirname(script_path),
                creationflags=creationflags,
                check=False,
            )
            if os.path.exists(json_out):
                try:
                    with open(json_out, "r", encoding="utf-8") as f:
                        d = json.load(f)
                    v = d.get("espacamento")
                    return float(v) if v is not None else None
                finally:
                    try:
                        os.remove(json_out)
                    except Exception:
                        pass
            return None
        except Exception:
            pass

    return _executar_dialogo_espacamento_tk(valor_padrao=valor_padrao)


# ==============================================================================
# GEOMETRIA DE PAREDES DE CONCRETO, EIXOS E INTERSECCOES
# ==============================================================================
def _limpar_poligono(pts, tol=0.2):
    out = []
    for x, y in pts:
        if not out or math.hypot(x - out[-1][0], y - out[-1][1]) > tol:
            out.append((float(x), float(y)))
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()

    mudou = True
    while mudou and len(out) >= 3:
        mudou = False
        novo = []
        n = len(out)
        for i in range(n):
            p0 = out[(i - 1) % n]
            p1 = out[i]
            p2 = out[(i + 1) % n]
            v1 = (p1[0] - p0[0], p1[1] - p0[1])
            v2 = (p2[0] - p1[0], p2[1] - p1[1])
            l1 = math.hypot(*v1)
            l2 = math.hypot(*v2)
            if l1 < tol or l2 < tol:
                mudou = True
                continue
            cross = abs(v1[0] * v2[1] - v1[1] * v2[0]) / (l1 * l2)
            dot = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
            if cross < 0.005 and dot > 0:
                mudou = True
                continue
            novo.append(p1)
        out = novo
    return out


def _ponto_no_poligono(px, py, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _bbox_poligono(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (min(xs), min(ys), max(xs), max(ys))


def _dist_bboxes(b1, b2):
    dx = max(0.0, max(b1[0] - b2[2], b2[0] - b1[2]))
    dy = max(0.0, max(b1[1] - b2[3], b2[1] - b1[3]))
    return math.hypot(dx, dy)


def detectar_paredes_concreto(dwg, regioes_255=None):
    """
    Retorna (paredes_concreto, todos_255, existentes, qtd_255_selecionados):
      - paredes_concreto: TODOS os poligonos limpos do nivel 240 sem hachura de
        alvenaria (nivel 246) + os poligonos do nivel 255 (janelas/vaos) que
        interceptarem alguma das regioes selecionadas pelo usuario.
      - todos_255: todos os poligonos do nivel 255 (usados tambem para detectar
        interseccoes T/L precisas quando uma parede encontra uma janela/porta).
      - existentes: lista de (xc, yc) dos circulos ja existentes nos niveis 244 e 245.
    """
    regioes_255 = regioes_255 or []
    poligonos_240 = []
    poligonos_255 = []
    medios_excluir = []
    insts_249 = []
    existentes = []

    it = dwg.iterator
    it.Begin()
    while True:
        t = it.Next()
        if t == TQSDwg.DWGTYPE_EOF:
            break
        lvl = it.level
        if lvl == NIVEL_PAREDE and t == TQSDwg.DWGTYPE_POLYLINE:
            poly = _limpar_poligono(list(it.xy))
            if len(poly) >= 4:
                poligonos_240.append(poly)
        elif lvl == NIVEL_VAO_255 and t == TQSDwg.DWGTYPE_POLYLINE:
            poly = _limpar_poligono(list(it.xy))
            if len(poly) >= 4:
                poligonos_255.append(poly)
        elif lvl in (NIVEL_ALVENARIA, NIVEL_HACHURA_EXCLUIR) and t == TQSDwg.DWGTYPE_LINE:
            medios_excluir.append(((it.x1 + it.x2) * 0.5, (it.y1 + it.y2) * 0.5))
        elif lvl == NIVEL_HACHURA_EXCLUIR and t == TQSDwg.DWGTYPE_POLYLINE:
            xs = [p[0] for p in it.xy]
            ys = [p[1] for p in it.xy]
            if xs:
                medios_excluir.append(((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5))
        elif lvl == NIVEL_HACHURA_EXCLUIR and t == TQSDwg.DWGTYPE_BLOCKBEGIN:
            bname = getattr(it, "blockName", "") or ""
            if bname:
                insts_249.append((bname, float(it.x1), float(it.y1)))
        elif lvl in (NIVEL_ARRANQUE, NIVEL_INTERSECCAO) and t == TQSDwg.DWGTYPE_CIRCLE:
            existentes.append((float(it.xc), float(it.yc)))

    # Resolve centros das hachuras em bloco do Nivel 249 (paredes/guarda-corpos sem arranque)
    if insts_249:
        base_pt = {}
        for bname, ox, oy in insts_249:
            if bname not in base_pt:
                base_pt[bname] = (ox, oy)
        blk_bbs = {}
        for bname in base_pt:
            try:
                xs, ys = [], []
                it.SetBlockPosition(bname)
                while True:
                    t = it.Next()
                    if t in (TQSDwg.DWGTYPE_EOF, TQSDwg.DWGTYPE_BLOCKEND):
                        break
                    if t == TQSDwg.DWGTYPE_LINE:
                        xs.extend([it.x1, it.x2])
                        ys.extend([it.y1, it.y2])
                    elif t == TQSDwg.DWGTYPE_POLYLINE:
                        for px, py in it.xy:
                            xs.append(px)
                            ys.append(py)
                if xs:
                    blk_bbs[bname] = (min(xs), min(ys), max(xs), max(ys))
            except Exception:
                pass
        for bname, ox, oy in insts_249:
            if bname in blk_bbs:
                bx0, by0, bx1, by1 = blk_bbs[bname]
                ox0, oy0 = base_pt[bname]
                dx, dy = ox - ox0, oy - oy0
                medios_excluir.append((0.5 * (bx0 + bx1) + dx, 0.5 * (by0 + by1) + dy))

    def _estritamente_dentro(px, py, poly, marg=1.5):
        if not _ponto_no_poligono(px, py, poly):
            return False
        n_p = len(poly)
        for i in range(n_p):
            if _dist_ponto_seg(px, py, poly[i], poly[(i + 1) % n_p]) < marg:
                return False
        return True

    alvenarias_bb = []
    candidatas_concreto = []

    for poly in poligonos_240:
        bb = _bbox_poligono(poly)
        x0, y0, x1, y1 = bb
        # Exige que o ponto da hachura (246/249) esteja ESTRITAMENTE dentro do poligono
        # (a pelo menos 1.5 cm de qualquer aresta) para que linhas de hachura na aresta
        # compartilhada (mesmo em paredes em L) nunca excluam uma parede de concreto vizinha!
        marg = 1.5
        tem_hachura_excl = False
        for mx, my in medios_excluir:
            if (x0 + marg) <= mx <= (x1 - marg) and (y0 + marg) <= my <= (y1 - marg):
                if _estritamente_dentro(mx, my, poly, marg=marg):
                    tem_hachura_excl = True
                    break
        if tem_hachura_excl:
            alvenarias_bb.append(bb)
        else:
            candidatas_concreto.append((poly, bb))

    # Filtra pequenos tocos isolados (< 40 cm) colados em paredes de alvenaria
    paredes_240 = []
    for poly, bb in candidatas_concreto:
        larg_max = max(bb[2] - bb[0], bb[3] - bb[1])
        if larg_max < 40.0 and any(_dist_bboxes(bb, abb) <= 15.0 for abb in alvenarias_bb):
            continue
        paredes_240.append(poly)

    # Inclui apenas os poligonos do Nivel 255 que o usuario selecionou (janelas)
    paredes_concreto = list(paredes_240)
    qtd_255_sel = 0
    if regioes_255:
        for poly in poligonos_255:
            bb = _bbox_poligono(poly)
            selecionado = False
            for rx0, ry0, rx1, ry1 in regioes_255:
                if bb[2] >= rx0 and bb[0] <= rx1 and bb[3] >= ry0 and bb[1] <= ry1:
                    selecionado = True
                    break
            if selecionado:
                paredes_concreto.append(poly)
                qtd_255_sel += 1

    return paredes_concreto, paredes_240, poligonos_255, existentes, qtd_255_sel


def extrair_eixos_parede(poly, min_thk=ESPESSURA_MIN_CM, max_thk=ESPESSURA_MAX_CM):
    """
    Extrai os segmentos de eixo central de um poligono de parede de concreto,
    pareando faces paralelas opostas e estendendo cantos (L/T/U) ate o encontro.
    Rejeita pares falsos de topos (end-caps) menores que a espessura.
    Retorna lista de ((x1, y1), (x2, y2), espessura).
    """
    n = len(poly)
    if n < 4:
        return []

    edges = []
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        L = math.hypot(dx, dy)
        if L >= 1.5:
            edges.append((a, b, dx / L, dy / L, L))

    candidatos = []
    for i in range(len(edges)):
        a1, b1, ux1, uy1, L1 = edges[i]
        nx1, ny1 = -uy1, ux1
        for j in range(i + 1, len(edges)):
            a2, b2, ux2, uy2, L2 = edges[j]
            if ux1 * ux2 + uy1 * uy2 > -0.995:
                continue
            d_perp = (a2[0] - a1[0]) * nx1 + (a2[1] - a1[1]) * ny1
            thk = abs(d_perp)
            if thk < min_thk or thk > max_thk:
                continue
            # Evita parear dois topos curtos (end-caps) como se fossem faces de parede
            if max(L1, L2) < thk * 0.95:
                continue

            t2_a = (a2[0] - a1[0]) * ux1 + (a2[1] - a1[1]) * uy1
            t2_b = (b2[0] - a1[0]) * ux1 + (b2[1] - a1[1]) * uy1
            t2_0, t2_1 = min(t2_a, t2_b), max(t2_a, t2_b)
            ov0 = max(0.0, t2_0)
            ov1 = min(L1, t2_1)
            if ov1 - ov0 < 1.5:
                continue

            ox = nx1 * (d_perp * 0.5)
            oy = ny1 * (d_perp * 0.5)
            dentro = True
            for frac in (0.25, 0.50, 0.75):
                tf = ov0 + (ov1 - ov0) * frac
                if not _ponto_no_poligono(a1[0] + ux1 * tf + ox, a1[1] + uy1 * tf + oy, poly):
                    dentro = False
                    break
            if not dentro:
                continue

            p_ini = (a1[0] + ux1 * ov0 + ox, a1[1] + uy1 * ov0 + oy)
            p_fim = (a1[0] + ux1 * ov1 + ox, a1[1] + uy1 * ov1 + oy)

            ext_ini = (p_ini[0] - ux1 * (thk * 0.5), p_ini[1] - uy1 * (thk * 0.5))
            if _ponto_no_poligono(ext_ini[0], ext_ini[1], poly):
                p_ini = ext_ini
            ext_fim = (p_fim[0] + ux1 * (thk * 0.5), p_fim[1] + uy1 * (thk * 0.5))
            if _ponto_no_poligono(ext_fim[0], ext_fim[1], poly):
                p_fim = ext_fim

            candidatos.append((p_ini, p_fim, thk))

    return candidatos


def _dist_ponto_seg(px, py, a, b):
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 < 1e-9:
        return math.hypot(px - a[0], py - a[1])
    t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / l2))
    proj_x = a[0] + t * dx
    proj_y = a[1] + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def detectar_interseccoes(segmentos_240, segmentos_255_aux=None, poligonos_240=None):
    """
    Detecta todos os pontos de interseccao (L, T, +) entre segmentos de eixo
    nao paralelos, incluindo encontros em T com vaos do nivel 255, garantindo
    que o ponto caia efetivamente dentro de uma parede de concreto (nivel 240).
    """
    segmentos_255_aux = segmentos_255_aux or []
    poligonos_240 = poligonos_240 or []
    bbs_240 = [(_bbox_poligono(p), p) for p in poligonos_240]

    def _dentro_algum_240(px, py):
        if not bbs_240:
            return True
        for bb, poly in bbs_240:
            if bb[0] - 2.0 <= px <= bb[2] + 2.0 and bb[1] - 2.0 <= py <= bb[3] + 2.0:
                if _ponto_no_poligono(px, py, poly):
                    return True
        return False

    todos = [(s[0], s[1], s[2], True) for s in segmentos_240] + [
        (s[0], s[1], s[2], False) for s in segmentos_255_aux
    ]

    brutos = []
    n = len(todos)
    for i in range(n):
        a1, b1, t1, eh240_1 = todos[i]
        dx1, dy1 = b1[0] - a1[0], b1[1] - a1[1]
        l1 = math.hypot(dx1, dy1)
        if l1 < 1.0:
            continue
        ux1, uy1 = dx1 / l1, dy1 / l1
        for j in range(i + 1, n):
            a2, b2, t2, eh240_2 = todos[j]
            if not (eh240_1 or eh240_2):
                continue
            dx2, dy2 = b2[0] - a2[0], b2[1] - a2[1]
            l2 = math.hypot(dx2, dy2)
            if l2 < 1.0:
                continue
            ux2, uy2 = dx2 / l2, dy2 / l2
            cross = ux1 * uy2 - uy1 * ux2
            if abs(cross) < 0.34:  # paralelos (< ~20 graus)
                continue
            rx, ry = a2[0] - a1[0], a2[1] - a1[1]
            s = (rx * uy2 - ry * ux2) / cross
            r = (rx * uy1 - ry * ux1) / cross
            ext = max(25.0, max(t1, t2) * 1.5 + 8.0)
            if -ext <= s <= l1 + ext and -ext <= r <= l2 + ext:
                ix = a1[0] + s * ux1
                iy = a1[1] + s * uy1
                if _dentro_algum_240(ix, iy):
                    brutos.append((ix, iy))

    # Deduplica interseccoes proximas (< 10 cm)
    unicas = []
    for px, py in brutos:
        if not any(math.hypot(px - ox, py - oy) < 10.0 for ox, oy in unicas):
            unicas.append((px, py))
    return unicas


def gerar_pontos_arranque(segmentos, espacamento, existentes=None, interseccoes_pre=None):
    """
    Retorna (pontos_244, pontos_245):
      - pontos_245: bolinhas de interseccao (cantos L, encontros T e cruzamentos +).
      - pontos_244: bolinhas uniformemente distribuidas ao longo de cada sub-trecho
        reto entre interseccoes/pontas livres.
    Nao duplica bolinhas onde ja existem arranques (nivel 244/245).
    """
    existentes = existentes or []

    def _perto_de(px, py, lista, tol):
        for ox, oy in lista:
            if abs(px - ox) < tol and abs(py - oy) < tol:
                if math.hypot(px - ox, py - oy) < tol:
                    return True
        return False

    # 1. Interseccoes (Nivel 245)
    interseccoes_todas = interseccoes_pre if interseccoes_pre is not None else detectar_interseccoes(segmentos)

    tol_exist = max(6.0, espacamento * 0.65)
    tol_inter_dup = max(6.0, espacamento * 0.40)
    tol_novo = max(3.5, min(RAIO_ARRANQUE * 1.6, espacamento * 0.35))

    pontos_245 = []
    for ix, iy in interseccoes_todas:
        if _perto_de(ix, iy, existentes, tol_exist):
            continue
        if not _perto_de(ix, iy, pontos_245, 8.0):
            pontos_245.append((ix, iy))

    # 2. Distribui bolinhas do Nivel 244 em cada sub-trecho entre interseccoes/pontas
    brutos_244 = []
    for a, b, thk in segmentos:
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 1.0:
            continue
        ux, uy = dx / L, dy / L
        ext = thk + 6.0

        # Projeta interseccoes que pertencem a este segmento para dividir em sub-trechos limpos
        quebras = []
        for ix, iy in interseccoes_todas:
            vx, vy = ix - a[0], iy - a[1]
            proj = vx * ux + vy * uy
            perp = abs(-vx * uy + vy * ux)
            if perp <= max(thk * 0.6, 8.0) and -ext <= proj <= L + ext:
                quebras.append(proj)

        quebras.sort()
        # Agrupa quebras muito proximas
        quebras_limpas = []
        for q in quebras:
            if not quebras_limpas or abs(q - quebras_limpas[-1]) > 8.0:
                quebras_limpas.append(q)

        recuo = min(thk * 0.5, 6.0)
        # Define inicio e fim efetivos do segmento
        nos = []
        tem_ini_inter = bool(quebras_limpas and quebras_limpas[0] <= recuo + 8.0)
        tem_fim_inter = bool(quebras_limpas and quebras_limpas[-1] >= L - recuo - 8.0)

        if not tem_ini_inter:
            nos.append((recuo, False))
        for q in quebras_limpas:
            nos.append((q, True))
        if not tem_fim_inter:
            nos.append((L - recuo, False))

        nos.sort(key=lambda item: item[0])

        # Se so ha 1 no (parede curtissima), coloca no meio se nao for interseccao
        if len(nos) < 2:
            if len(nos) == 1 and not nos[0][1]:
                mid_d = 0.5 * L
                brutos_244.append((a[0] + ux * mid_d, a[1] + uy * mid_d))
            continue

        for k_seg in range(len(nos) - 1):
            d0, eh_inter0 = nos[k_seg]
            d1, eh_inter1 = nos[k_seg + 1]
            L_sub = d1 - d0
            if L_sub <= 1.0:
                continue
            n_esp = max(1, int(math.ceil(L_sub / espacamento)))
            passo = L_sub / float(n_esp)
            for k in range(n_esp + 1):
                if k == 0 and eh_inter0:
                    continue
                if k == n_esp and eh_inter1:
                    continue
                dist = d0 + k * passo
                if dist < -1.0 or dist > L + 1.0:
                    continue
                brutos_244.append((a[0] + ux * dist, a[1] + uy * dist))

    # 3. Filtra existentes, proximidade de interseccoes 245 e duplicatas
    pontos_244 = []
    for px, py in brutos_244:
        if _perto_de(px, py, existentes, tol_exist):
            continue
        if _perto_de(px, py, interseccoes_todas, tol_inter_dup):
            continue
        if not _perto_de(px, py, pontos_244, tol_novo):
            pontos_244.append((px, py))

    return pontos_244, pontos_245


# ==============================================================================
# MARCACAO INTERATIVA DAS REGIOES PERMITIDAS (RUBBERBAND RETANGULAR NATIVO)
# ==============================================================================
def _desenhar_retangulo_temporario(dwg, x0, y0, x1, y1):
    """Desenha um retangulo temporario verde tracejado (estilo 1, cor 3) para sinalizar a regiao."""
    dwg.draw.level = NIVEL_ARRANQUE
    dwg.draw.color = 3
    dwg.draw.style = 1
    dwg.draw.PolyStart()
    dwg.draw.PolyEnterPoint(x0, y0)
    dwg.draw.PolyEnterPoint(x1, y0)
    dwg.draw.PolyEnterPoint(x1, y1)
    dwg.draw.PolyEnterPoint(x0, y1)
    dwg.draw.PolyEnterPoint(x0, y0)
    dwg.draw.Polyline()


def _marcar_regioes_interativo(eag, tqsjan, dwg):
    """
    Loop interativo estavel no EAG usando janela retangular nativa (GetSecondPoint):
      - Clique 1: 1o canto da regiao ONDE PODE TER arranque (ou <Esc>/<Enter>/Botao Dir. = EXECUTAR).
      - Clique 2: arrasta o retangulo azul nativo do TQS e clica o 2o canto.
        (Se cancelar no clique 2, cancela apenas aquela regiao e continua marcando.)
    Remove todos os retangulos temporarios antes de retornar.
    """
    regioes = []
    tem_marcador = False

    eag.msg.Print(
        "Locacao de Arranque: selecione com janela retangular (2 cliques) os Niveis 255 (janelas) ONDE PODE TER arranque. "
        "Pressione <Esc>, <Enter> ou Botao Direito quando terminar para EXECUTAR."
    )

    try:
        while True:
            idx = len(regioes) + 1
            icod1, x1, y1 = eag.locate.GetPoint(
                tqsjan,
                "Selecao %d (N255 onde PODE ter): 1o canto (<Esc>/<Enter>/Botao Dir. = EXECUTAR)" % idx
            )
            if icod1 != 1:
                break

            try:
                icod2, x2, y2 = eag.locate.GetSecondPoint(
                    tqsjan,
                    float(x1), float(y1),
                    TQSEag.EAG_RUBRETANG,
                    TQSEag.EAG_RUBRET_JANW,
                    "Selecao %d: clique o 2o canto (<Esc> cancela esta selecao)" % idx
                )
            except Exception:
                icod2, x2, y2 = eag.locate.GetPoint(
                    tqsjan,
                    "Selecao %d: 2o canto (<Esc> cancela esta selecao)" % idx
                )

            if icod2 != 1:
                eag.msg.Print("  Selecao %d cancelada. Selecione novamente ou <Esc>/<Enter> para EXECUTAR." % idx)
                continue

            x0, xf = min(float(x1), float(x2)), max(float(x1), float(x2))
            y0, yf = min(float(y1), float(y2)), max(float(y1), float(y2))
            if abs(xf - x0) < 1.0 and abs(yf - y0) < 1.0:
                continue

            # Margem de 3 cm para garantir captura do eixo mesmo clicando na face da parede
            regioes.append((x0 - 3.0, y0 - 3.0, xf + 3.0, yf + 3.0))

            _desenhar_retangulo_temporario(dwg, x0, y0, xf, yf)
            tem_marcador = True
            try:
                tqsjan.Regen()
            except Exception:
                pass
            eag.msg.Print("  Regiao %d marcada! Marque outra ou <Esc>/<Enter>/Botao Dir. para EXECUTAR." % idx)
    finally:
        # Remove todos os retangulos temporarios (nivel 244, cor 3, estilo 1)
        if tem_marcador:
            pos_apagar = []
            dwg.iterator.Begin()
            while True:
                t = dwg.iterator.Next()
                if t == TQSDwg.DWGTYPE_EOF:
                    break
                if (
                    dwg.iterator.inBlock == 0
                    and dwg.iterator.level == NIVEL_ARRANQUE
                    and dwg.iterator.color == 3
                    and dwg.iterator.style == 1
                    and t == TQSDwg.DWGTYPE_POLYLINE
                ):
                    pos_apagar.append(int(dwg.iterator.GetElementReadPosition()))
            for p in sorted(pos_apagar, reverse=True):
                try:
                    dwg.edit.Erase(p)
                except Exception:
                    pass
            try:
                tqsjan.Regen()
            except Exception:
                pass

    return regioes


# ==============================================================================
# EXECUCAO PRINCIPAL DO PLUGIN
# ==============================================================================
def _mesclar_segmentos_colineares(segmentos, tol_perp=3.0, tol_gap=4.0):
    """
    Mescla segmentos colineares que se encostam ou se sobrepoem (ex: parede N240 +
    janela N255 selecionada + parede N240) em um unico eixo continuo, para que o
    espacamento siga uniforme sem acumular bolinhas nas emendas.
    Portas (N255 nao selecionadas) deixam vao > tol_gap e permanecem separadas.
    """
    itens = []
    for a, b, thk in segmentos:
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 1.0:
            continue
        ux, uy = dx / L, dy / L
        # Padroniza direcao canonica (ux > 0, ou ux == 0 e uy > 0)
        if ux < -1e-6 or (abs(ux) <= 1e-6 and uy < 0):
            ux, uy = -ux, -uy
            a, b = b, a
        itens.append((a, b, ux, uy, thk))

    grupos = []
    for a, b, ux, uy, thk in itens:
        colocado = False
        for g in grupos:
            g_ux, g_uy, g_orig = g["u"][0], g["u"][1], g["orig"]
            if abs(ux * g_uy - uy * g_ux) > 0.03:
                continue
            perp = abs(-(a[0] - g_orig[0]) * g_uy + (a[1] - g_orig[1]) * g_ux)
            if perp <= tol_perp:
                t0 = (a[0] - g_orig[0]) * g_ux + (a[1] - g_orig[1]) * g_uy
                t1 = (b[0] - g_orig[0]) * g_ux + (b[1] - g_orig[1]) * g_uy
                g["ints"].append((min(t0, t1), max(t0, t1), thk))
                colocado = True
                break
        if not colocado:
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            grupos.append({"u": (ux, uy), "orig": a, "ints": [(0.0, L, thk)]})

    mesclados = []
    for g in grupos:
        ux, uy = g["u"]
        ox, oy = g["orig"]
        ints = sorted(g["ints"], key=lambda x: x[0])
        cur_t0, cur_t1, cur_thk = ints[0]
        for t0, t1, thk in ints[1:]:
            if t0 <= cur_t1 + tol_gap:
                cur_t1 = max(cur_t1, t1)
                cur_thk = min(cur_thk, thk)
            else:
                p0 = (ox + ux * cur_t0, oy + uy * cur_t0)
                p1 = (ox + ux * cur_t1, oy + uy * cur_t1)
                mesclados.append((p0, p1, cur_thk))
                cur_t0, cur_t1, cur_thk = t0, t1, thk
        p0 = (ox + ux * cur_t0, oy + uy * cur_t0)
        p1 = (ox + ux * cur_t1, oy + uy * cur_t1)
        mesclados.append((p0, p1, cur_thk))

    return mesclados


def executar_locacao_arranque(dwg, espacamento, regioes_255=None):
    """
    Executa a deteccao de paredes de concreto (Nivel 240) + vaos do Nivel 255
    selecionados pelo usuario e desenha:
      - Nivel 244 (por nivel, r=2.5 cm) nos trechos retos
      - Nivel 245 (por nivel, r=2.5 cm) nas interseccoes L, T, +
    Retorna (qtd_244, qtd_245, qtd_paredes, qtd_255_sel).
    """
    paredes, paredes_240, todos_255, existentes, qtd_255_sel = detectar_paredes_concreto(
        dwg, regioes_255=regioes_255
    )
    if not paredes:
        return 0, 0, 0, 0

    segs_240 = []
    for poly in paredes_240:
        segs_240.extend(extrair_eixos_parede(poly))

    segs_255_aux = []
    for poly in todos_255:
        segs_255_aux.extend(extrair_eixos_parede(poly))

    interseccoes = detectar_interseccoes(
        segs_240, segmentos_255_aux=segs_255_aux, poligonos_240=paredes_240
    )

    todos_segmentos = []
    for poly in paredes:
        todos_segmentos.extend(extrair_eixos_parede(poly))
    todos_segmentos = _mesclar_segmentos_colineares(todos_segmentos)

    pontos_244, pontos_245 = gerar_pontos_arranque(
        todos_segmentos, espacamento, existentes=existentes, interseccoes_pre=interseccoes
    )

    if pontos_244:
        dwg.draw.level = NIVEL_ARRANQUE
        dwg.draw.color = COR_POR_NIVEL
        dwg.draw.style = ESTILO_POR_NIVEL
        for px, py in pontos_244:
            dwg.draw.Circle(px, py, RAIO_ARRANQUE)

    if pontos_245:
        dwg.draw.level = NIVEL_INTERSECCAO
        dwg.draw.color = COR_POR_NIVEL
        dwg.draw.style = ESTILO_POR_NIVEL
        for px, py in pontos_245:
            dwg.draw.Circle(px, py, RAIO_ARRANQUE)

    return len(pontos_244), len(pontos_245), len(paredes), qtd_255_sel


def meucmd(eag, tqsjan):
    """Ponto de entrada chamado pelo TQS EAG / Painel Lateral G3."""
    try:
        dwg = tqsjan.dwg

        # 1. Pergunta o espacamento (processo pythonw isolado)
        espacamento = _perguntar_espacamento(valor_padrao=30.0)
        if espacamento is None:
            eag.msg.Print("G3 Plugins: Locacao de Arranque cancelada.")
            return

        # 2. Pede para selecionar os Niveis 255 (janelas) ONDE PODE TER arranque
        regioes_255 = _marcar_regioes_interativo(eag, tqsjan, dwg)

        # 3. Inicia rastreamento de Undo universal (so as bolinhas finais)
        try:
            import g3_undo
            snap_antes = g3_undo.capturar_snapshot(dwg)
        except Exception:
            g3_undo = None
            snap_antes = None

        qtd_244, qtd_245, qtd_paredes, qtd_255_sel = executar_locacao_arranque(
            dwg, espacamento, regioes_255=regioes_255
        )
        total = qtd_244 + qtd_245

        if g3_undo is not None and snap_antes is not None and total > 0:
            try:
                g3_undo.registrar_diff(dwg, tqsjan, snap_antes, "Locação de Arranque")
            except Exception:
                pass

        try:
            tqsjan.Regen()
        except Exception:
            pass

        if qtd_paredes == 0:
            msg = "Nenhuma parede de concreto (Nível 240 sem alvenaria) encontrada neste desenho."
            eag.msg.Print("G3 Plugins: " + msg)
            ctypes.windll.user32.MessageBoxW(0, msg, "G3 Plugins - Locação de Arranque", 0x40)
            return

        eag.msg.Print(
            "G3 Plugins: Locacao de Arranque concluida! %d trechos (N244) + %d interseccoes (N245) "
            "em %d parede(s) (%d N255 incluidos, esp=%g cm)."
            % (qtd_244, qtd_245, qtd_paredes, qtd_255_sel, espacamento)
        )
        eag.msg.PrintStatus("Locacao de Arranque: %d (N244) + %d (N245)!" % (qtd_244, qtd_245))

    except Exception as e:
        traceback.print_exc()
        try:
            if TQSUtil is not None:
                TQSUtil.ShowException(e)
        except Exception:
            pass


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--dialog-arranque":
        out_path = sys.argv[2]
        padrao = float(sys.argv[3]) if len(sys.argv) >= 4 else 30.0
        val = _executar_dialogo_espacamento_tk(valor_padrao=padrao)
        if val is not None:
            with open(out_path, "w", encoding="utf-8") as _f:
                json.dump({"espacamento": val}, _f)
