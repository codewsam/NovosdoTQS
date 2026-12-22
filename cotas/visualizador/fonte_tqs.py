# -*- coding: utf-8 -*-
"""
Leitor e renderizador 1:1 da fonte vetorial nativa do TQS (FONTEIN.DAT).

Decodifica diretamente os vetores de traco (formato SHX/SHP de 16 direcoes)
de C:\\TQSW\\SUPORTE\\NGE\\FONTEIN.DAT, garantindo:
  - aparencia identica ao EAG do TQS (incluindo '{' -> simbolo de diametro)
  - largura, espacamento e altura exatos (escala h / 6.0)
  - caixas de colisao (OBB) 100% fieis ao desenho real para detectar sobreposicoes
"""
import os
import math
import struct
import unicodedata

# Vetores unitarios da rosa dos ventos de 16 direcoes (padrao SHX/TQS)
_DIRS_16 = (
    (1.0, 0.0),    # 0: E
    (1.0, 0.5),    # 1: ENE
    (1.0, 1.0),    # 2: NE
    (0.5, 1.0),    # 3: NNE
    (0.0, 1.0),    # 4: N
    (-0.5, 1.0),   # 5: NNW
    (-1.0, 1.0),   # 6: NW
    (-1.0, 0.5),   # 7: WNW
    (-1.0, 0.0),   # 8: W
    (-1.0, -0.5),  # 9: WSW
    (-1.0, -1.0),  # 10: SW
    (-0.5, -1.0),  # 11: SSW
    (0.0, -1.0),   # 12: S
    (0.5, -1.0),   # 13: SSE
    (1.0, -1.0),   # 14: SE
    (1.0, -0.5),   # 15: ESE
)

_CACHE_FONTE = {"carregada": False, "glyphs": None}


def _localizar_fontein():
    """Localiza FONTEIN.DAT na instalacao ativa do TQS (qualquer unidade)."""
    candidatos = []
    # Relativo a C:\TQSW\EXEC\PYTHON\cotas\visualizador\fonte_tqs.py -> C:\TQSW\SUPORTE\NGE\FONTEIN.DAT
    here = os.path.dirname(os.path.abspath(__file__))
    tqs_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(here))))
    candidatos.append(os.path.join(tqs_root, "SUPORTE", "NGE", "FONTEIN.DAT"))
    candidatos.append(r"C:\TQSW\SUPORTE\NGE\FONTEIN.DAT")
    candidatos.append(r"D:\TQSW\SUPORTE\NGE\FONTEIN.DAT")
    for p in candidatos:
        if p and os.path.exists(p):
            return p
    return None


def carregar_fonte_tqs(caminho=None):
    """
    Carrega e decodifica todos os glifos de FONTEIN.DAT uma unica vez.
    Retorna dict {ord_char: (polylines, avanco, max_x_tinta)} ou None.
    """
    if caminho is None and _CACHE_FONTE["carregada"]:
        return _CACHE_FONTE["glyphs"]

    arq = caminho or _localizar_fontein()
    if not arq or not os.path.exists(arq):
        if caminho is None:
            _CACHE_FONTE["carregada"] = True
            _CACHE_FONTE["glyphs"] = None
        return None

    try:
        with open(arq, "rb") as f:
            data = f.read()
        if len(data) < 2052:
            raise ValueError("FONTEIN.DAT truncado")
        npts = struct.unpack("<i", data[0:4])[0]
        if npts <= 0 or len(data) < 2052 + 2 * npts:
            raise ValueError("FONTEIN.DAT invalido")

        starts = struct.unpack("<256i", data[4:1028])
        counts = struct.unpack("<256i", data[1028:2052])
        lens_arr = struct.unpack("<%db" % npts, data[2052:2052 + npts])
        dirs_arr = struct.unpack("<%db" % npts, data[2052 + npts:2052 + 2 * npts])

        glyphs = {}
        for o in range(1, 256):
            s = starts[o - 1]
            cnt = counts[o - 1]
            if s <= 0 or cnt <= 0:
                continue
            x, y = 0.0, 0.0
            pen = True
            stk = []
            pls = []
            cur = None
            i = s - 1
            end = min(npts, s - 1 + cnt)
            while i < end:
                l = lens_arr[i]
                d = dirs_arr[i]
                if l == 0:
                    if d == 0:
                        break
                    elif d == 1:
                        pen = True
                        cur = [(x, y)]
                        pls.append(cur)
                    elif d == 2:
                        pen = False
                        cur = None
                    elif d == 5:
                        stk.append((x, y))
                    elif d == 6:
                        if stk:
                            x, y = stk.pop()
                        cur = None
                    elif d == 8:
                        i += 1
                        if i < end:
                            ox, oy = x, y
                            x += float(lens_arr[i])
                            y += float(dirs_arr[i])
                            if pen:
                                if cur is None:
                                    cur = [(ox, oy)]
                                    pls.append(cur)
                                cur.append((x, y))
                    elif d == 9:
                        i += 1
                        while i < end:
                            dx = float(lens_arr[i])
                            dy = float(dirs_arr[i])
                            if dx == 0.0 and dy == 0.0:
                                break
                            ox, oy = x, y
                            x += dx
                            y += dy
                            if pen:
                                if cur is None:
                                    cur = [(ox, oy)]
                                    pls.append(cur)
                                cur.append((x, y))
                            i += 1
                    i += 1
                    continue
                dx, dy = _DIRS_16[d & 15]
                ox, oy = x, y
                x += l * dx
                y += l * dy
                if pen:
                    if cur is None:
                        cur = [(ox, oy)]
                        pls.append(cur)
                    cur.append((x, y))
                i += 1

            pls = [tuple(p) for p in pls if len(p) >= 2]
            adv = x if x > 0.0 else 6.0
            if pls:
                max_x = max(pt[0] for p in pls for pt in p)
            else:
                max_x = 0.0
            glyphs[o] = (tuple(pls), adv, max_x)

        if caminho is None:
            _CACHE_FONTE["carregada"] = True
            _CACHE_FONTE["glyphs"] = glyphs
        return glyphs
    except Exception:
        if caminho is None:
            _CACHE_FONTE["carregada"] = True
            _CACHE_FONTE["glyphs"] = None
        return None


def _resolver_glifo(glyphs, ch):
    """Retorna (polylines, avanco, max_x) para um caractere, com fallback seguro para acentos."""
    o = ord(ch)
    g = glyphs.get(o)
    if g is not None:
        return g
    if ch in ("Ø", "ø"):
        g = glyphs.get(123)  # '{' = simbolo de diametro no FONTEIN.DAT do TQS
        if g is not None:
            return g
    # Remove acento (ex: 'É' -> 'E', 'Ç' -> 'C') caso o codigo Unicode nao esteja na tabela
    norm = unicodedata.normalize("NFKD", ch)
    for c2 in norm:
        g = glyphs.get(ord(c2))
        if g is not None:
            return g
    return glyphs.get(32, ((), 6.0, 0.0))


def medir_texto_tqs(txt, h):
    """
    Calcula a largura exata (em unidades do mundo, ex: cm) de um texto desenhado
    pelo TQS com altura 'h' usando as metricas reais de FONTEIN.DAT (h / 6.0).
    Retorna (largura_tinta, avanco_total).
    """
    if not txt:
        return 0.0, 0.0
    h = float(h or 10.0)
    glyphs = carregar_fonte_tqs()
    if not glyphs:
        w_fb = max(0.8 * h, (len(txt) - 0.2) * h)
        return w_fb, len(txt) * h

    esc = h / 6.0
    cur_x = 0.0
    max_tinta = 0.0
    for ch in txt:
        _pls, adv, max_x = _resolver_glifo(glyphs, ch)
        if max_x > 0.0:
            t = cur_x + max_x
            if t > max_tinta:
                max_tinta = t
        cur_x += adv
    if max_tinta <= 0.0:
        max_tinta = cur_x
    return max_tinta * esc, cur_x * esc


def desenhar_texto_tqs(
    canvas,
    x_w,
    y_w,
    h_w,
    ang_deg,
    txt,
    fill,
    w2s,
    scale,
    anchor="sw",
    line_width=1.0,
    cw=2000,
    ch=2000,
):
    """
    Desenha um texto na fonte vetorial exata do TQS (FONTEIN.DAT) no Canvas Tkinter.
      - anchor='sw': (x_w, y_w) e o ponto inferior esquerdo da linha de base (padrao TQS).
      - anchor='center': (x_w, y_w) e o centro exato da caixa do texto.
    Inclui culling de viewport e LOD automatico para manter 60 FPS mesmo com centenas de textos.
    Retorna True se desenhou via FONTEIN.DAT, False se precisar de fallback TTF.
    """
    if not txt:
        return True
    glyphs = carregar_fonte_tqs()
    if not glyphs:
        return False

    h_w = float(h_w or 10.0)
    h_px = h_w * scale
    esc_w = h_w / 6.0
    w_tinta, _w_adv = medir_texto_tqs(txt, h_w)

    rad = math.radians(float(ang_deg or 0.0))
    ca = math.cos(rad)
    sa = math.sin(rad)

    # Origem SW no mundo (ponto inferior esquerdo da caixa de tinta)
    if anchor == "center":
        ox_w = x_w - 0.5 * w_tinta * ca + 0.5 * h_w * sa
        oy_w = y_w - 0.5 * w_tinta * sa - 0.5 * h_w * ca
    else:
        ox_w = x_w
        oy_w = y_w

    # Viewport culling rapido (verifica se a caixa do texto intercepta a tela)
    sx0, sy0 = w2s(ox_w, oy_w)
    ex_w = w_tinta * ca
    ey_w = w_tinta * sa
    hx_w = -h_w * sa
    hy_w = h_w * ca
    p1x, p1y = sx0 + ex_w * scale, sy0 - ey_w * scale
    p2x, p2y = sx0 + hx_w * scale, sy0 - hy_w * scale
    p3x, p3y = p1x + hx_w * scale, p1y - hy_w * scale
    if (
        max(sx0, p1x, p2x, p3x) < -24.0
        or min(sx0, p1x, p2x, p3x) > cw + 24.0
        or max(sy0, p1y, p2y, p3y) < -24.0
        or min(sy0, p1y, p2y, p3y) > ch + 24.0
    ):
        return True

    # LOD: quando muito pequeno na tela (< 3.8 px), desenha barra fina com largura exata do TQS
    if h_px < 3.8:
        mx0 = sx0 + 0.5 * hx_w * scale
        my0 = sy0 - 0.5 * hy_w * scale
        mx1 = mx0 + ex_w * scale
        my1 = my0 - ey_w * scale
        canvas.create_line(mx0, my0, mx1, my1, fill=fill, width=max(1, int(round(h_px * 0.5))))
        return True

    # Transformacao linear direta: gx, gy (unidades 0..6) -> tela (sx, sy)
    esc_s = esc_w * scale
    ax_s = ca * esc_s
    ay_s = -sa * esc_s
    bx_s = -sa * esc_s
    by_s = -ca * esc_s

    cur_g = 0.0
    create_line = canvas.create_line
    for ch_i in txt:
        pls, adv, _mx = _resolver_glifo(glyphs, ch_i)
        if pls:
            base_sx = sx0 + cur_g * ax_s
            base_sy = sy0 + cur_g * ay_s
            for pl in pls:
                flat = []
                for gx, gy in pl:
                    flat.append(base_sx + gx * ax_s + gy * bx_s)
                    flat.append(base_sy + gx * ay_s + gy * by_s)
                create_line(flat, fill=fill, width=line_width, capstyle="round", joinstyle="round")
        cur_g += adv
    return True
