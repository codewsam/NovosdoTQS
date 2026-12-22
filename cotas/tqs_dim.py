# -*- coding: utf-8 -*-
"""
Camada de baixo nivel com TQSDwg / IPOCOT.DLL:
  - configuracao de estilo dwg.dim
  - leitura de cotas existentes (IPOCOT e textos soltos)
  - criacao de cotas horizontais, verticais e cadeias
  - ajuste de cotas em vaos estreitos (< 40 cm)
"""
try:
    from TQS import TQSUtil, TQSDwg
    try:
        TQSUtil.LoadDll("IPOCOT.DLL")
    except Exception:
        pass
except Exception:
    TQSUtil = None
    TQSDwg = None

from .arredondar import arredondar_valor_cota, formatar_valor_cota


def _garantir_ipocot_carregado():
    """Garante que IPOCOT.DLL esteja carregada para que dwg.iterator leia objetos IPOCOT."""
    try:
        TQSUtil.LoadDll("IPOCOT.DLL")
    except Exception:
        pass


def _normalizar_angulo(ang):
    a = ang % 360.0
    if a < 0:
        a += 360.0
    if abs(a - 0.0) < 5.0 or abs(a - 360.0) < 5.0 or abs(a - 180.0) < 5.0:
        return 0.0
    if abs(a - 90.0) < 5.0 or abs(a - 270.0) < 5.0:
        return 90.0
    return round(a, 2)


def _bbox_texto(x1, y1, h, ang, texto_str):
    """
    Calcula o bounding box (xmin, ymin, xmax, ymax) de um texto no TQS.
    No TQS, cada caractere ocupa ~1.0 * h de largura na fonte padrao.
    """
    comp = len(texto_str) * h * 1.0
    a = _normalizar_angulo(ang)
    if a == 90.0:
        return (x1 - h * 1.15, y1, x1 + h * 0.25, y1 + comp)
    else:
        return (x1, y1 - h * 0.25, x1 + comp, y1 + h * 1.15)


def _boxes_colidem(b1, b2, margem=2.0):
    """Verifica se dois bounding boxes (xmin, ymin, xmax, ymax) se sobrepoem com margem."""
    return not (
        b1[2] + margem < b2[0] or
        b1[0] - margem > b2[2] or
        b1[3] + margem < b2[1] or
        b1[1] - margem > b2[3]
    )


def configurar_estilo_cotas(
    dwg,
    altura_texto=0.20,
    bloco="TICK",
    nivel=216,
    extensao_linha=0.25,
    extensao_chamada=0.25,
    folga_chamada=0.25,
    tamanho_tick=0.25,
    arredondar_5=False,
    fator_comprimento=1.0
):
    """
    Define as variaveis globais de aparencia de cotagem no objeto dwg.dim do TQS.
    Por padrao utiliza o estilo nativo de plantas de formas do TQS:
      - altura_texto = 0.20 (10cm na escala 1:50)
      - bloco = 'TICK'
      - nivel = 216 (textos/pontos de cota em 216, linhas de cota/chamada em 221)
    """
    dwg.dim.dimblk = str(bloco)
    dwg.dim.dimtxt = float(altura_texto)
    dwg.dim.dimtsz = float(tamanho_tick)
    dwg.dim.dimdle = float(extensao_linha)
    dwg.dim.dimexe = float(extensao_chamada)
    dwg.dim.dimexo = float(folga_chamada)
    dwg.dim.dimlfc = float(fator_comprimento)
    dwg.dim.idmniv = int(nivel)
    dwg.dim.idmnic = 221
    dwg.dim.idmnil = 221
    dwg.dim.idmnib = 221
    dwg.dim.idmar5 = 1 if arredondar_5 else 0


def filtrar_e_ordenar_pontos(lista_pontos, tolerancia=0.5):
    """
    Remove pontos repetidos ou excessivamente proximos (menores que a tolerancia)
    e retorna a lista ordenada de forma crescente.
    """
    if not lista_pontos:
        return []

    ordenados = sorted(float(p) for p in lista_pontos)
    filtrados = [ordenados[0]]

    for p in ordenados[1:]:
        if abs(p - filtrados[-1]) >= tolerancia:
            filtrados.append(p)

    return filtrados


def coletar_cotas_existentes(dwg, nivel_cota=216):
    """
    Varre o DWG coletando todas as cotas inteligentes (IPOCOT) e textos de cota
    ja existentes para evitar sobreposicoes e identificar linhas de cota ativas.
    """
    _garantir_ipocot_carregado()
    cotas = []
    try:
        dwg.iterator.Begin()
        cur_obj = None
        while True:
            tipo = dwg.iterator.Next()
            if tipo == TQSDwg.DWGTYPE_EOF:
                break

            if tipo == TQSDwg.DWGTYPE_OBJECT and dwg.iterator.objectName == "IPOCOT":
                cur_obj = {
                    "addr": dwg.iterator.GetElementReadPosition(),
                    "level": dwg.iterator.level,
                    "lines": [],
                    "text": None,
                }
            elif tipo == TQSDwg.DWGTYPE_OBJECTEND and cur_obj is not None:
                if cur_obj["text"] is not None:
                    txt_info = cur_obj["text"]
                    ang = txt_info["ang"]
                    orient = "V" if (abs(ang - 90.0) < 10.0 or abs(ang - 270.0) < 10.0) else "H"

                    pts_orig = [
                        ln for ln in cur_obj["lines"]
                        if abs(ln[1] - ln[3]) < 0.05 and abs(ln[2] - ln[4]) < 0.05
                    ]
                    linhas_221 = [
                        ln for ln in cur_obj["lines"]
                        if abs(ln[1] - ln[3]) >= 0.05 or abs(ln[2] - ln[4]) >= 0.05
                    ]

                    p1 = None
                    p2 = None
                    pos_linha = txt_info["y"] if orient == "H" else txt_info["x"]

                    if len(pts_orig) >= 2:
                        if orient == "H":
                            xs = sorted([pts_orig[0][1], pts_orig[1][1]])
                            p1, p2 = xs[0], xs[1]
                        else:
                            ys = sorted([pts_orig[0][2], pts_orig[1][2]])
                            p1, p2 = ys[0], ys[1]

                    if linhas_221:
                        ln0 = linhas_221[0]
                        if orient == "H" and abs(ln0[2] - ln0[4]) < 0.5:
                            pos_linha = 0.5 * (ln0[2] + ln0[4])
                        elif orient == "V" and abs(ln0[1] - ln0[3]) < 0.5:
                            pos_linha = 0.5 * (ln0[1] + ln0[3])

                    cotas.append({
                        "tipo": "IPOCOT",
                        "orient": orient,
                        "p1": p1,
                        "p2": p2,
                        "pos_linha": pos_linha,
                        "x": txt_info["x"],
                        "y": txt_info["y"],
                        "h": txt_info["h"],
                        "ang": txt_info["ang"],
                        "texto": txt_info["texto"],
                        "addr_txt": txt_info.get("addr_txt"),
                        "bbox_texto": _bbox_texto(
                            txt_info["x"], txt_info["y"], txt_info["h"], txt_info["ang"], txt_info["texto"]
                        ),
                        "lines": cur_obj["lines"],
                        "addr": cur_obj["addr"],
                    })
                cur_obj = None
            elif cur_obj is not None:
                if tipo == TQSDwg.DWGTYPE_TEXT:
                    cur_obj["text"] = {
                        "texto": dwg.iterator.text.strip(),
                        "x": dwg.iterator.x1,
                        "y": dwg.iterator.y1,
                        "h": dwg.iterator.textHeight,
                        "ang": dwg.iterator.textAngle % 360.0,
                        "addr_txt": dwg.iterator.GetElementReadPosition(),
                    }
                elif tipo == TQSDwg.DWGTYPE_LINE:
                    cur_obj["lines"].append((
                        dwg.iterator.level,
                        dwg.iterator.x1,
                        dwg.iterator.y1,
                        dwg.iterator.x2,
                        dwg.iterator.y2,
                    ))
            elif tipo == TQSDwg.DWGTYPE_TEXT:
                if nivel_cota is not None and dwg.iterator.level == nivel_cota:
                    ang = dwg.iterator.textAngle % 360.0
                    orient = "V" if (abs(ang - 90.0) < 10.0 or abs(ang - 270.0) < 10.0) else "H"
                    tx1 = dwg.iterator.x1
                    ty1 = dwg.iterator.y1
                    th = dwg.iterator.textHeight
                    tstr = dwg.iterator.text.strip()
                    addr = dwg.iterator.GetElementReadPosition()
                    cotas.append({
                        "tipo": "TEXT",
                        "orient": orient,
                        "p1": None,
                        "p2": None,
                        "pos_linha": (ty1 - 3.0) if orient == "H" else (tx1 + 3.0),
                        "x": tx1,
                        "y": ty1,
                        "h": th,
                        "ang": ang,
                        "texto": tstr,
                        "bbox_texto": _bbox_texto(tx1, ty1, th, ang, tstr),
                        "lines": [],
                        "addr": addr,
                    })
    except Exception:
        pass

    return cotas


def _desativar_texto_manual_cota(dwg):
    """Desativa o modo de texto manual (COTETX) no TQS para nao abrir o popup em cotagens futuras."""
    try:
        dwg.m_mdwg.COTDTX()
    except Exception:
        pass


def criar_dim_horizontal(dwg, x1, y1, x2, y2, x3, y3, arredondar=False):
    """
    Cria uma cota horizontal IPOCOT REAL no TQS.
    Se arredondar=True, calcula o valor arredondado pela regra (0.1..0.2->0, 0.3..0.7->0.5, 0.8..0.9->1.0)
    e define em dwg.dim.dimtxu, garantindo que o objeto continue sendo uma COTA REAL associativa do TQS
    e nao linhas/textos soltos.
    """
    if arredondar:
        fator = float(getattr(dwg.dim, "dimlfc", 1.0) or 1.0)
        dist = abs(x2 - x1) * fator
        val_arr = arredondar_valor_cota(dist)
        dwg.dim.dimtxu = formatar_valor_cota(val_arr)
    else:
        _desativar_texto_manual_cota(dwg)
    try:
        dwg.dim.DimHorizontal(x1, y1, x2, y2, x3, y3)
    finally:
        _desativar_texto_manual_cota(dwg)


def criar_dim_vertical(dwg, x1, y1, x2, y2, x3, y3, arredondar=False):
    """
    Cria uma cota vertical IPOCOT REAL no TQS.
    Se arredondar=True, calcula o valor arredondado pela regra (0.1..0.2->0, 0.3..0.7->0.5, 0.8..0.9->1.0)
    e define em dwg.dim.dimtxu, garantindo que o objeto continue sendo uma COTA REAL associativa do TQS
    e nao linhas/textos soltos.
    """
    if arredondar:
        fator = float(getattr(dwg.dim, "dimlfc", 1.0) or 1.0)
        dist = abs(y2 - y1) * fator
        val_arr = arredondar_valor_cota(dist)
        dwg.dim.dimtxu = formatar_valor_cota(val_arr)
    else:
        _desativar_texto_manual_cota(dwg)
    try:
        dwg.dim.DimVertical(x1, y1, x2, y2, x3, y3)
    finally:
        _desativar_texto_manual_cota(dwg)


def criar_dim_alinhada(dwg, x1, y1, x2, y2, x3, y3, arredondar=False):
    """
    Cria uma cota alinhada (inclinada em qualquer angulo) IPOCOT REAL no TQS.
    Se os pontos forem exatamente horizontais ou verticais, delega para
    criar_dim_horizontal / criar_dim_vertical para manter o padrao nativo do EAG.
    """
    import math
    dx = x2 - x1
    dy = y2 - y1
    if abs(dy) < 0.05:
        return criar_dim_horizontal(dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar)
    if abs(dx) < 0.05:
        return criar_dim_vertical(dwg, x1, y1, x2, y2, x3, y3, arredondar=arredondar)

    if arredondar:
        fator = float(getattr(dwg.dim, "dimlfc", 1.0) or 1.0)
        dist = math.hypot(dx, dy) * fator
        val_arr = arredondar_valor_cota(dist)
        dwg.dim.dimtxu = formatar_valor_cota(val_arr)
    else:
        _desativar_texto_manual_cota(dwg)
    try:
        dwg.dim.DimAligned(x1, y1, x2, y2, x3, y3)
    finally:
        _desativar_texto_manual_cota(dwg)


def _substituir_ipocot_por_primitivos(dwg, cota_dict, novo_x, novo_y, estender_linha=True):
    """
    Substitui APENAS o objeto IPOCOT estreito especifico (cujo texto foi jogado
    para fora pelo TQS por ter vao < 40 cm) pelas suas linhas/ticks exatos
    no nivel 221 e pelo texto no nivel 216 na nova posicao (novo_x, novo_y),
    mantendo-o limpo dentro do vao sem sobrepor cotas vizinhas.
    NUNCA toca nem explode a cota vizinha (ex: 115, 50, etc.), preservando-a como IPOCOT real.
    """
    if cota_dict.get("tipo") != "IPOCOT" or not cota_dict.get("addr"):
        return False

    try:
        dwg.edit.Erase(cota_dict["addr"])
    except Exception:
        return False

    old_lvl = dwg.draw.level
    old_col = dwg.draw.color

    try:
        orient = cota_dict.get("orient", "H")
        h = float(cota_dict.get("h", 10.0))
        texto = str(cota_dict.get("texto", ""))
        larg_txt = max(h * 0.7, len(texto) * h * 0.65)

        for idx, (lvl, lx1, ly1, lx2, ly2) in enumerate(cota_dict.get("lines", [])):
            dwg.draw.level = int(lvl)
            dwg.draw.color = -1
            if estender_linha and idx == 0 and int(lvl) == 221:
                if orient == "H" and abs(ly1 - ly2) < 0.5:
                    xmin_l = min(lx1, lx2, novo_x - 1.0)
                    xmax_l = max(lx1, lx2, novo_x + larg_txt + 1.0)
                    lx1, lx2 = xmin_l, xmax_l
                elif orient == "V" and abs(lx1 - lx2) < 0.5:
                    ymin_l = min(ly1, ly2, novo_y - 1.0)
                    ymax_l = max(ly1, ly2, novo_y + larg_txt + 1.0)
                    ly1, ly2 = ymin_l, ymax_l
            dwg.draw.Line(float(lx1), float(ly1), float(lx2), float(ly2))

        dwg.draw.level = 216
        dwg.draw.color = 3
        dwg.draw.Text(float(novo_x), float(novo_y), h, float(cota_dict.get("ang", 0.0)), texto)
    finally:
        dwg.draw.level = old_lvl
        dwg.draw.color = old_col

    cota_dict["tipo"] = "TEXT"
    cota_dict["x"] = float(novo_x)
    cota_dict["y"] = float(novo_y)
    cota_dict["bbox_texto"] = _bbox_texto(
        float(novo_x), float(novo_y), float(cota_dict.get("h", 10.0)), float(cota_dict.get("ang", 0.0)), str(cota_dict.get("texto", ""))
    )
    return True


def desenhar_seta_cota_oficial(dwg, x_ponta, y_ponta, tx_centro, ty_centro, h_txt=10.0, w_txt=20.0, ang_txt=0.0):
    """
    Desenha uma seta oficial de nota/cota do TQS (dwg.dim.DimNote, bloco ARROW,
    nivel 221) saindo da borda mais proxima do texto deslocado ate (x_ponta, y_ponta)
    na linha de cota, restaurando o estilo de cota anterior (TICK/216) em seguida.
    """
    import math
    vx = float(x_ponta) - float(tx_centro)
    vy = float(y_ponta) - float(ty_centro)
    dist = math.hypot(vx, vy)
    if dist < 2.0:
        return False

    # Calcula o ponto de saida exatamente na borda da caixa do texto (evitando cruzar os digitos)
    rad = math.radians(float(ang_txt or 0.0))
    ux, uy = math.cos(rad), math.sin(rad)
    lx = vx * ux + vy * uy
    ly = -vx * uy + vy * ux
    h_u = max(2.0, float(h_txt or 10.0))
    w_u = max(h_u, float(w_txt or 20.0))
    hx = 0.5 * w_u + 0.25 * h_u
    hy = 0.5 * h_u + 0.25 * h_u
    tx_hit = (hx / abs(lx)) if abs(lx) > 1e-6 else 1e9
    ty_hit = (hy / abs(ly)) if abs(ly) > 1e-6 else 1e9
    t_exit = min(tx_hit, ty_hit)
    if t_exit >= 0.85:
        t_exit = 0.45
    x_saida = float(tx_centro) + t_exit * vx
    y_saida = float(ty_centro) + t_exit * vy

    _garantir_ipocot_carregado()
    old_lvl = dwg.draw.level
    old_col = dwg.draw.color
    old_sty = dwg.draw.style
    old_dimblk = None
    old_idmniv = None
    old_idmnic = None
    old_idmnil = None
    old_idmnib = None
    try:
        old_dimblk = dwg.dim.dimblk
        old_idmniv = dwg.dim.idmniv
        old_idmnic = dwg.dim.idmnic
        old_idmnil = dwg.dim.idmnil
        old_idmnib = dwg.dim.idmnib
    except Exception:
        pass

    try:
        dwg.dim.idmniv = 221
        dwg.dim.idmnic = 221
        dwg.dim.idmnil = 221
        dwg.dim.idmnib = 221
        dwg.dim.dimblk = "ARROW"
        dwg.draw.level = 221
        dwg.draw.color = -1
        dwg.draw.style = 0
        dwg.draw.PolyStart()
        dwg.draw.PolyEnterPoint(float(x_ponta), float(y_ponta))
        dwg.draw.PolyEnterPoint(float(x_saida), float(y_saida))
        dwg.dim.DimNote()
        return True
    except Exception:
        return False
    finally:
        dwg.draw.level = old_lvl
        dwg.draw.color = old_col
        dwg.draw.style = old_sty
        try:
            dwg.dim.dimblk = old_dimblk if old_dimblk is not None else "TICK"
            dwg.dim.idmniv = old_idmniv if old_idmniv is not None else 216
            dwg.dim.idmnic = old_idmnic if old_idmnic is not None else 221
            dwg.dim.idmnil = old_idmnil if old_idmnil is not None else 221
            dwg.dim.idmnib = old_idmnib if old_idmnib is not None else 221
        except Exception:
            pass


def posicionar_texto_ultima_cota(dwg, tx_centro, ty_centro, ang_alvo=None, forcar=False, tol_desvio=4.0, seta_alvo=None):
    """
    Garante que o texto da ultima cota IPOCOT criada fique EXATAMENTE no centro
    (tx_centro, ty_centro) mostrado no pre-visualizador:
      - Se o TQS manteve o texto no centro (desvio <= tol_desvio) e forcar=False,
        preserva o objeto IPOCOT 100% nativo.
      - Se o TQS jogou o texto para o lado (vao estreito, ex: 12, 15, 25.5) OU
        o usuario arrastou o valor manualmente no preview (forcar=True),
        reposiciona o texto no ponto exato mantendo linhas/ticks no nivel 221
        e texto no nivel 216.
      - Se seta_alvo=(sx, sy) for informado (texto afastado demais da linha de cota),
        desenha a seta oficial do TQS (dwg.dim.DimNote) apontando do texto ate (sx, sy).
    """
    import math
    cotas = coletar_cotas_existentes(dwg, nivel_cota=None)
    ultimo = None
    for c in reversed(cotas):
        if c.get("tipo") == "IPOCOT" and c.get("addr"):
            ultimo = c
            break
    if ultimo is None:
        return False

    txt = str(ultimo.get("texto", "") or "")
    h = float(ultimo.get("h", 10.0) or 10.0)
    ang_real = float(ultimo.get("ang", 0.0) or 0.0)
    ang_usar = float(ang_alvo) if ang_alvo is not None else ang_real

    # Calcula o centro real onde o TQS colocou o texto (ancora SW do texto no TQS)
    try:
        from .visualizador.fonte_tqs import medir_texto_tqs
        w_txt, _ = medir_texto_tqs(txt, h)
        if w_txt <= 0.0:
            w_txt = max(0.8 * h, (len(txt) - 0.2) * h)
    except Exception:
        w_txt = max(0.8 * h, (len(txt) - 0.2) * h)
    rad_r = math.radians(ang_real)
    ux_r, uy_r = math.cos(rad_r), math.sin(rad_r)
    cx_real = float(ultimo["x"]) + 0.5 * w_txt * ux_r - 0.5 * h * uy_r
    cy_real = float(ultimo["y"]) + 0.5 * w_txt * uy_r + 0.5 * h * ux_r

    desvio = math.hypot(cx_real - float(tx_centro), cy_real - float(ty_centro))
    precisa_seta = seta_alvo is not None and len(seta_alvo) == 2
    if not forcar and not precisa_seta and desvio <= float(tol_desvio):
        return False

    # Converte o centro alvo (tx_centro, ty_centro) na ancora SW exata do texto no TQS
    rad_u = math.radians(ang_usar)
    ux_u, uy_u = math.cos(rad_u), math.sin(rad_u)
    novo_x = float(tx_centro) - 0.5 * w_txt * ux_u + 0.5 * h * uy_u
    novo_y = float(ty_centro) - 0.5 * w_txt * uy_u - 0.5 * h * ux_u

    try:
        dwg.edit.Erase(ultimo["addr"])
    except Exception:
        return False

    old_lvl = dwg.draw.level
    old_col = dwg.draw.color
    try:
        for lvl, lx1, ly1, lx2, ly2 in ultimo.get("lines", []):
            dwg.draw.level = int(lvl)
            dwg.draw.color = -1
            dwg.draw.Line(float(lx1), float(ly1), float(lx2), float(ly2))
        dwg.draw.level = 216
        dwg.draw.color = 3
        dwg.draw.Text(float(novo_x), float(novo_y), h, ang_usar, txt)
    finally:
        dwg.draw.level = old_lvl
        dwg.draw.color = old_col

    if precisa_seta:
        desenhar_seta_cota_oficial(
            dwg,
            float(seta_alvo[0]),
            float(seta_alvo[1]),
            float(tx_centro),
            float(ty_centro),
            h_txt=h,
            w_txt=w_txt,
            ang_txt=ang_usar,
        )
    return True


def _organizar_cotas_apertadas(dwg):
    """
    Corrige a posicao do texto de cotas em vaos estreitos (< 40 cm, ex: 8.5, 12.5),
    onde o TQS joga o texto para fora/esquerda em cima da cota vizinha (ex: 115 ou 75).
    Posiciona o texto exatamente dentro do espacinho da cota (ou logo apos o primeiro tick),
    preservando 100% a cota vizinha maior como cota IPOCOT real e interativa.
    """
    cotas = coletar_cotas_existentes(dwg, nivel_cota=216)
    if not cotas:
        return 0

    ajustadas = 0
    for c in cotas:
        if c.get("tipo") != "IPOCOT":
            continue
        p1 = c.get("p1")
        p2 = c.get("p2")
        if p1 is None or p2 is None:
            continue
        span = abs(p2 - p1)
        if span >= 40.0:
            continue

        orient = c.get("orient", "H")
        kicked_out = False
        if orient == "H":
            if c["x"] < (p1 - 1.0) or c["x"] > (p2 + 1.0):
                kicked_out = True
        else:
            if c["y"] < (p1 - 1.0) or c["y"] > (p2 + 1.0):
                kicked_out = True

        if not kicked_out:
            continue

        txt = str(c.get("texto", ""))
        h = float(c.get("h", 10.0))
        larg_txt = max(h * 0.6, (len(txt) - 0.2) * h * 0.5)
        meio = 0.5 * (p1 + p2)

        if orient == "H":
            # No vao estreito, posiciona o texto no espacinho entre p1 e p2
            # garantindo que nao invada a cota a esquerda (>= p1 + 0.8)
            if span <= larg_txt:
                novo_x = p1 + 0.8
            else:
                novo_x = meio - 0.5 * larg_txt
            novo_y = c["y"]
        else:
            if span <= larg_txt:
                novo_y = p1 + 0.8
            else:
                novo_y = meio - 0.5 * larg_txt
            novo_x = c["x"]

        if _substituir_ipocot_por_primitivos(dwg, c, novo_x, novo_y, estender_linha=True):
            ajustadas += 1

    return ajustadas


def cota_ja_existe(
    p1,
    p2,
    cotas_existentes,
    tolerancia=2.0,
    orient=None,
    pos_linha=None,
    tol_linha=25.0
):
    """
    Verifica se ja existe uma cota cobrindo aproximadamente o mesmo intervalo [p1, p2].
    Se pos_linha for informado, verifica apenas cotas na mesma faixa/camada (dentro de tol_linha).
    """
    if not cotas_existentes:
        return False

    a1, a2 = min(p1, p2), max(p1, p2)
    comp_alvo = a2 - a1
    meio_alvo = 0.5 * (a1 + a2)

    for c in cotas_existentes:
        if orient is not None and c.get("orient") and c["orient"] != orient:
            continue
        if pos_linha is not None and c.get("pos_linha") is not None:
            if abs(c["pos_linha"] - pos_linha) > tol_linha:
                continue

        if c.get("p1") is not None and c.get("p2") is not None:
            if abs(c["p1"] - a1) <= tolerancia and abs(c["p2"] - a2) <= tolerancia:
                return True
        elif c.get("texto"):
            try:
                val = float(c["texto"].replace(",", "."))
                if abs(val - comp_alvo) <= tolerancia:
                    coord_meio = c["x"] if c.get("orient") != "V" else c["y"]
                    if abs(coord_meio - meio_alvo) <= max(25.0, tolerancia * 8.0):
                        return True
            except ValueError:
                continue

    return False


def _registrar_cota_em_memoria(cotas_existentes, orient, p1, p2, pos_linha):
    """Registra uma cota recem-criada na lista em memoria para evitar duplicidade no mesmo comando."""
    if cotas_existentes is None:
        return
    a1, a2 = min(p1, p2), max(p1, p2)
    meio = 0.5 * (a1 + a2)
    cotas_existentes.append({
        "tipo": "IPOCOT",
        "orient": orient,
        "p1": a1,
        "p2": a2,
        "pos_linha": pos_linha,
        "x": meio if orient == "H" else pos_linha,
        "y": pos_linha if orient == "H" else meio,
        "h": 10.0,
        "ang": 0.0 if orient == "H" else 90.0,
        "texto": "%g" % round(a2 - a1, 1),
        "lines": [],
    })


def cotar_cadeia_horizontal(dwg, pontos_x, y_ref, y_cota, cotas_existentes=None, tolerancia=0.5, arredondar_valores=False):
    """
    Gera uma sequencia continua de cotas horizontais entre os pontos de pontos_x.
    """
    pts = filtrar_e_ordenar_pontos(pontos_x, tolerancia=tolerancia)
    if len(pts) < 2:
        return 0

    criadas = 0
    for i in range(len(pts) - 1):
        x1 = pts[i]
        x2 = pts[i + 1]

        if cotas_existentes is not None and cota_ja_existe(
            x1, x2, cotas_existentes, orient="H", pos_linha=y_cota
        ):
            continue

        criar_dim_horizontal(dwg, x1, y_ref, x2, y_ref, 0.5 * (x1 + x2), y_cota, arredondar=arredondar_valores)
        _registrar_cota_em_memoria(cotas_existentes, "H", x1, x2, y_cota)
        criadas += 1

    return criadas


def cotar_cadeia_vertical(dwg, pontos_y, x_ref, x_cota, cotas_existentes=None, tolerancia=0.5, arredondar_valores=False):
    """
    Gera uma sequencia continua de cotas verticais entre os pontos de pontos_y.
    """
    pts = filtrar_e_ordenar_pontos(pontos_y, tolerancia=tolerancia)
    if len(pts) < 2:
        return 0

    criadas = 0
    for i in range(len(pts) - 1):
        y1 = pts[i]
        y2 = pts[i + 1]

        if cotas_existentes is not None and cota_ja_existe(
            y1, y2, cotas_existentes, orient="V", pos_linha=x_cota
        ):
            continue

        criar_dim_vertical(dwg, x_ref, y1, x_ref, y2, x_cota, 0.5 * (y1 + y2), arredondar=arredondar_valores)
        _registrar_cota_em_memoria(cotas_existentes, "V", y1, y2, x_cota)
        criadas += 1

    return criadas

