# -*- coding: utf-8 -*-
"""
Motor leve de extracao e simulacao (dry-run) para a pre-visualizacao 2D
da tela Criar Cotas (sem alterar nenhuma entidade do DWG real).
"""
import math

try:
    from TQS import TQSDwg
except Exception:
    TQSDwg = None

from ..arredondar import arredondar_valor_cota, formatar_valor_cota


class _DryRunDim(object):
    """Proxy de dwg.dim que registra as cotas criadas em memoria sem desenhar no DWG."""

    def __init__(self, real_dim, registro, tag_atual_ref):
        self._real = real_dim
        self._reg = registro
        self._tag_ref = tag_atual_ref
        self.dimlfc = float(getattr(real_dim, "dimlfc", 1.0) or 1.0)
        self.dimtxu = ""
        self.dimblk = getattr(real_dim, "dimblk", "TICK")
        self.dimtxt = float(getattr(real_dim, "dimtxt", 0.20) or 0.20)
        self.dimtsz = float(getattr(real_dim, "dimtsz", 0.25) or 0.25)
        self.dimdle = float(getattr(real_dim, "dimdle", 0.25) or 0.25)
        self.dimexe = float(getattr(real_dim, "dimexe", 0.25) or 0.25)
        self.dimexo = float(getattr(real_dim, "dimexo", 0.25) or 0.25)
        self.idmniv = int(getattr(real_dim, "idmniv", 216) or 216)
        self.idmnic = int(getattr(real_dim, "idmnic", 221) or 221)
        self.idmnil = int(getattr(real_dim, "idmnil", 221) or 221)
        self.idmnib = int(getattr(real_dim, "idmnib", 221) or 221)
        self.idmar5 = int(getattr(real_dim, "idmar5", 0) or 0)

    def _add(self, orient, x1, y1, x2, y2, x3, y3):
        fator = float(self.dimlfc or 1.0)
        if orient == "H":
            dist = abs(float(x2) - float(x1)) * fator
        elif orient == "V":
            dist = abs(float(y2) - float(y1)) * fator
        else:
            dist = math.hypot(float(x2) - float(x1), float(y2) - float(y1)) * fator
        if dist < 0.5:
            return
        self._reg.append({
            "id": len(self._reg),
            "orient": orient,
            "x1": round(float(x1), 2),
            "y1": round(float(y1), 2),
            "x2": round(float(x2), 2),
            "y2": round(float(y2), 2),
            "x3": round(float(x3), 2),
            "y3": round(float(y3), 2),
            "dist": round(dist, 2),
            "txt_exato": formatar_valor_cota(round(dist, 1)),
            "txt_arred": formatar_valor_cota(arredondar_valor_cota(dist)),
            "tag": self._tag_ref[0],
            "ativo": True,
        })

    def DimHorizontal(self, x1, y1, x2, y2, x3, y3):
        self._add("H", x1, y1, x2, y2, x3, y3)

    def DimVertical(self, x1, y1, x2, y2, x3, y3):
        self._add("V", x1, y1, x2, y2, x3, y3)

    def DimAligned(self, x1, y1, x2, y2, x3, y3):
        self._add("A", x1, y1, x2, y2, x3, y3)

    def __getattr__(self, name):
        return getattr(self._real, name)


class _DryRunNoOp(object):
    """Proxy de escrita (draw / edit / m_mdwg) que ignora mutacoes durante o preview."""

    def __init__(self, real_obj=None):
        self._real = real_obj
        self.level = int(getattr(real_obj, "level", 0) or 0) if real_obj is not None else 0
        self.color = int(getattr(real_obj, "color", -1) or -1) if real_obj is not None else -1
        self.style = int(getattr(real_obj, "style", -1) or -1) if real_obj is not None else -1

    def __getattr__(self, name):
        return lambda *args, **kwargs: 0


class _DryRunDwg(object):
    """Proxy somente-leitura sobre TQSDwg.Dwg para simular cotas sem tocar no desenho."""

    def __init__(self, real_dwg, registro, tag_atual_ref):
        self._real = real_dwg
        self.iterator = real_dwg.iterator
        self.file = real_dwg.file
        self.settings = getattr(real_dwg, "settings", None)
        self.dim = _DryRunDim(real_dwg.dim, registro, tag_atual_ref)
        self.draw = _DryRunNoOp(getattr(real_dwg, "draw", None))
        self.edit = _DryRunNoOp(getattr(real_dwg, "edit", None))
        self.m_mdwg = _DryRunNoOp(None)

    def __getattr__(self, name):
        return getattr(self._real, name)


def _extrair_fundo_planta(dwg):
    """
    Extrai geometria leve da planta de formas (pilares, vigas, textos de pilares/vigas/lajes,
    linhas de corte N205, cotas existentes e escala real do desenho) para renderizacao 1:1.
    """
    pilares = []
    vigas = []
    cubetas_raw = []
    cortes_linhas = []
    bolinhas_raw = []
    cotas_exist = []
    textos_raw = []
    xs_planta = []
    ys_planta = []

    escala = 50.0
    try:
        esc_raw = float(getattr(getattr(dwg, "settings", None), "scale", 50.0) or 50.0)
        if 5.0 <= esc_raw <= 500.0:
            escala = esc_raw
    except Exception:
        escala = 50.0

    em_bloco_208 = False
    cub_xs = []
    cub_ys = []

    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        nivel = dwg.iterator.level

        # Captura cubetas de laje nervurada (Nivel 208 em blocos ou polilinhas)
        if tipo == TQSDwg.DWGTYPE_BLOCKBEGIN and nivel == 208:
            em_bloco_208 = True
            cub_xs = []
            cub_ys = []
            continue
        if em_bloco_208:
            if tipo == TQSDwg.DWGTYPE_BLOCKEND:
                em_bloco_208 = False
                if cub_xs and cub_ys:
                    cx1, cx2 = min(cub_xs), max(cub_xs)
                    cy1, cy2 = min(cub_ys), max(cub_ys)
                    if (cx2 - cx1) >= 10.0 and (cy2 - cy1) >= 10.0:
                        cubetas_raw.append([round(cx1, 1), round(cy1, 1), round(cx2, 1), round(cy2, 1)])
            elif tipo == TQSDwg.DWGTYPE_LINE:
                cub_xs.extend((float(dwg.iterator.x1), float(dwg.iterator.x2)))
                cub_ys.extend((float(dwg.iterator.y1), float(dwg.iterator.y2)))
            elif tipo == TQSDwg.DWGTYPE_POLYLINE:
                for i_c in range(dwg.iterator.xySize):
                    pc = dwg.iterator.GetPolylinePt(i_c)
                    cub_xs.append(float(pc[0]))
                    cub_ys.append(float(pc[1]))
            continue

        if dwg.iterator.inBlock != 0:
            continue

        if tipo == TQSDwg.DWGTYPE_POLYLINE and nivel == 208 and dwg.iterator.xySize >= 3:
            pts_c = [dwg.iterator.GetPolylinePt(i) for i in range(dwg.iterator.xySize)]
            cxs = [float(p[0]) for p in pts_c]
            cys = [float(p[1]) for p in pts_c]
            if (max(cxs) - min(cxs)) >= 10.0 and (max(cys) - min(cys)) >= 10.0:
                cubetas_raw.append([round(min(cxs), 1), round(min(cys), 1), round(max(cxs), 1), round(max(cys), 1)])
            continue

        if tipo == TQSDwg.DWGTYPE_TEXT and nivel in (8, 9, 10, 11, 12, 13, 216, 226):
            txt = str(dwg.iterator.text or "").strip()
            if txt:
                x1 = float(dwg.iterator.x1)
                y1 = float(dwg.iterator.y1)
                h = max(4.0, float(dwg.iterator.textHeight or 10.0))
                ang = float(dwg.iterator.textAngle or 0.0) % 360.0
                if nivel in (9, 12):
                    cat = "P"
                elif nivel in (8, 11):
                    cat = "V"
                elif nivel in (10, 13):
                    cat = "L"
                else:
                    cat = "O"
                textos_raw.append([round(x1, 1), round(y1, 1), round(h, 1), round(ang, 1), txt, cat])
            continue

        if tipo == TQSDwg.DWGTYPE_CIRCLE and nivel in (11, 13):
            r_c = float(getattr(dwg.iterator, "radius", 0.0) or 0.0)
            if 2.0 <= r_c <= 80.0:
                bolinhas_raw.append([
                    round(float(dwg.iterator.xc), 1),
                    round(float(dwg.iterator.yc), 1),
                    round(r_c, 1),
                    int(nivel),
                ])
            continue

        if tipo == TQSDwg.DWGTYPE_LINE and nivel == 205:
            x1, y1 = float(dwg.iterator.x1), float(dwg.iterator.y1)
            x2, y2 = float(dwg.iterator.x2), float(dwg.iterator.y2)
            if math.hypot(x2 - x1, y2 - y1) >= 10.0:
                cortes_linhas.append([round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)])
            continue

        if nivel not in (1, 2, 3, 4, 201, 244):
            continue

        if tipo == TQSDwg.DWGTYPE_LINE and nivel in (1, 2, 3, 201):
            x1, y1 = float(dwg.iterator.x1), float(dwg.iterator.y1)
            x2, y2 = float(dwg.iterator.x2), float(dwg.iterator.y2)
            if math.hypot(x2 - x1, y2 - y1) >= 4.0:
                vigas.append([round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)])
                xs_planta.extend([x1, x2])
                ys_planta.extend([y1, y2])

        elif tipo == TQSDwg.DWGTYPE_POLYLINE:
            npts = dwg.iterator.xySize
            if npts < 2:
                continue
            pts = [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in (dwg.iterator.GetPolylinePt(i) for i in range(npts))]
            eh_pilar = False
            if nivel in (4, 244):
                eh_pilar = True
            elif nivel in (2, 3) and npts >= 4:
                pxs = [p[0] for p in pts]
                pys = [p[1] for p in pts]
                fechado = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1.0
                if fechado and (max(pxs) - min(pxs)) <= 160.0 and (max(pys) - min(pys)) <= 160.0:
                    eh_pilar = True

            if eh_pilar:
                pilares.append(pts)
                for px, py in pts:
                    xs_planta.append(px)
                    ys_planta.append(py)
            else:
                for k in range(npts - 1):
                    x1, y1 = pts[k]
                    x2, y2 = pts[k + 1]
                    if math.hypot(x2 - x1, y2 - y1) >= 4.0:
                        vigas.append([x1, y1, x2, y2])
                        xs_planta.extend([x1, x2])
                        ys_planta.extend([y1, y2])

    # Bbox focado nos pilares (evita que cortes distantes estiquem demais o zoom inicial)
    if pilares:
        pxs = [p[0] for pol in pilares for p in pol]
        pys = [p[1] for pol in pilares for p in pol]
        bbox = [min(pxs) - 120.0, min(pys) - 120.0, max(pxs) + 120.0, max(pys) + 120.0]
    elif xs_planta and ys_planta:
        bbox = [min(xs_planta) - 80.0, min(ys_planta) - 80.0, max(xs_planta) + 80.0, max(ys_planta) + 80.0]
    else:
        bbox = [0.0, 0.0, 500.0, 500.0]

    bx0, by0, bx1, by1 = bbox[0] - 200.0, bbox[1] - 200.0, bbox[2] + 200.0, bbox[3] + 200.0
    textos = [t for t in textos_raw if bx0 <= t[0] <= bx1 and by0 <= t[1] <= by1]
    bolinhas = [b for b in bolinhas_raw if bx0 <= b[0] <= bx1 and by0 <= b[1] <= by1]
    cubetas = [c for c in cubetas_raw if bx0 <= c[2] and c[0] <= bx1 and by0 <= c[3] and c[1] <= by1]
    if len(cubetas) > 4000:
        cubetas = cubetas[:4000]
    if len(textos) > 1200:
        textos = textos[:1200]

    # Coleta linhas de cotas IPOCOT ja existentes dentro da area da planta
    try:
        from ..tqs_dim import coletar_cotas_existentes
        for c in coletar_cotas_existentes(dwg, nivel_cota=None):
            if c.get("tipo") != "IPOCOT":
                continue
            cx_t, cy_t = float(c.get("x", 0.0)), float(c.get("y", 0.0))
            if not (bx0 <= cx_t <= bx1 and by0 <= cy_t <= by1):
                continue
            lns = [[round(float(lx1), 1), round(float(ly1), 1), round(float(lx2), 1), round(float(ly2), 1)]
                   for (_lv, lx1, ly1, lx2, ly2) in (c.get("lines") or [])]
            cotas_exist.append({
                "lines": lns,
                "x": round(cx_t, 1),
                "y": round(cy_t, 1),
                "h": round(float(c.get("h", 10.0) or 10.0), 1),
                "ang": round(float(c.get("ang", 0.0) or 0.0), 1),
                "txt": str(c.get("texto") or ""),
            })
    except Exception:
        pass

    if len(vigas) > 4500:
        vigas = vigas[:4500]

    # Dimensoes reais de cotagem em unidades do mundo (cm) para renderizacao 1:1 fiel ao TQS
    dimtxt = float(getattr(getattr(dwg, "dim", None), "dimtxt", 0.20) or 0.20)
    dimtsz = float(getattr(getattr(dwg, "dim", None), "dimtsz", 0.25) or 0.25)
    dimexe = float(getattr(getattr(dwg, "dim", None), "dimexe", 0.25) or 0.25)
    dimexo = float(getattr(getattr(dwg, "dim", None), "dimexo", 0.25) or 0.25)
    dimdle = float(getattr(getattr(dwg, "dim", None), "dimdle", 0.25) or 0.25)

    return {
        "pilares": pilares,
        "vigas": vigas,
        "cubetas": cubetas,
        "cortes_linhas": cortes_linhas,
        "bolinhas": bolinhas,
        "cotas_existentes": cotas_exist,
        "textos": textos,
        "escala": round(escala, 1),
        "dim_estilo": {
            "h_txt": round(max(5.0, dimtxt * escala), 2),
            "tick": round(max(4.0, dimtsz * escala), 2),
            "exe": round(max(3.0, dimexe * escala), 2),
            "exo": round(max(3.0, dimexo * escala), 2),
            "dle": round(max(3.0, dimdle * escala), 2),
        },
        "bbox": [round(v, 1) for v in bbox],
    }


def gerar_dados_preview(dwg):
    """
    Extrai o fundo da planta e simula (em dry-run) as cotas dos modos:
      - pilar (subdividido em cadeia_horizontal, cotas_capitel, pilares_laterais)
      - interno
      - detalhe
    Retorna um dict pronto para serializar em JSON para o dialogo Tkinter.
    """
    import cotas_helper

    fundo = _extrair_fundo_planta(dwg)
    cotas_sim = []
    tag_ref = [""]
    dry_dwg = _DryRunDwg(dwg, cotas_sim, tag_ref)
    cot = cotas_helper.CotadorFormas(dry_dwg)

    # 1) Modo Pilar (3 sub-opcoes independentes para toggle ao vivo no preview)
    for tag, kw in (
        ("pilar_horiz", {"incluir_cadeia_horizontal": True, "incluir_cotas_capitel": False, "incluir_pilares_laterais": False}),
        ("pilar_capitel", {"incluir_cadeia_horizontal": False, "incluir_cotas_capitel": True, "incluir_pilares_laterais": False}),
        ("pilar_lateral", {"incluir_cadeia_horizontal": False, "incluir_cotas_capitel": False, "incluir_pilares_laterais": True}),
    ):
        tag_ref[0] = tag
        try:
            cot.cotar_pilares_quadrados(arredondar_valores=False, **kw)
        except Exception:
            pass

    # 2) Modo Interno (preserva cubetas N208 quando houver; senao usa motor multi-angulo com grupos)
    tag_ref[0] = "interno"
    try:
        from ..modo_interno import tem_cubetas_nivel_208, calcular_cotas_interno_automatico
        if tem_cubetas_nivel_208(dwg):
            cot.cotar_interno(arredondar_valores=False)
        else:
            cotas_int = calcular_cotas_interno_automatico(
                fundo.get("pilares") or [],
                fundo.get("vigas") or [],
                textos_bg=fundo.get("textos") or [],
                bbox=fundo.get("bbox"),
            )
            for ci in cotas_int:
                ci["id"] = len(cotas_sim)
                ci["tag"] = "interno"
                cotas_sim.append(ci)
    except Exception:
        pass

    # 3) Opcao adicional: Cotar Detalhe
    tag_ref[0] = "detalhe"
    try:
        cot.cotar_detalhes(arredondar_valores=False)
    except Exception:
        pass

    # 4) Perimetro Automatico (calculo geometrico puro reutilizando os dados ja extraidos)
    try:
        from ..modo_perimetro import calcular_cotas_perimetro_automatico
        cotas_perim = calcular_cotas_perimetro_automatico(
            fundo.get("pilares") or [],
            fundo.get("vigas") or [],
            incluir_geral=True,
        )
        for cp in cotas_perim:
            cp["id"] = len(cotas_sim)
            cp["tag"] = "perim_auto"
            cotas_sim.append(cp)
    except Exception:
        pass

    dwg_path = ""
    try:
        import os as _os
        nm_f = str(dwg.file.Name() or "").strip()
        if nm_f:
            if _os.path.exists(nm_f):
                dwg_path = nm_f
            elif _os.path.exists(nm_f + ".DWG"):
                dwg_path = nm_f + ".DWG"
            elif _os.path.exists(nm_f + ".dwg"):
                dwg_path = nm_f + ".dwg"
            else:
                dwg_path = nm_f
    except Exception:
        dwg_path = ""

    # 5) Inverter e Organizar V2 (calculo read-only rapido em memoria, sem alterar o DWG)
    org_v2 = None
    try:
        from .organizar_v2 import calcular_organizacao_v2
        org_v2 = calcular_organizacao_v2(dwg)
    except Exception:
        org_v2 = None

    return {
        "dwg_path": dwg_path,
        "fundo": fundo,
        "cotas": cotas_sim,
        "org_v2": org_v2,
    }


def _coletar_linhas_nivel_221(dwg, bbox):
    """Coleta segmentos de setas/notas no nivel 221 (DimNote e polilinhas) dentro da planta."""
    if TQSDwg is None:
        return []
    try:
        from TQS import TQSUtil
        TQSUtil.LoadDll("IPOCOT.DLL")
    except Exception:
        pass
    bx0, by0, bx1, by1 = bbox[0] - 200.0, bbox[1] - 200.0, bbox[2] + 200.0, bbox[3] + 200.0
    segs = []
    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break
        if dwg.iterator.level != 221:
            continue
        if tipo == TQSDwg.DWGTYPE_LINE:
            x1, y1, x2, y2 = dwg.iterator.x1, dwg.iterator.y1, dwg.iterator.x2, dwg.iterator.y2
            if bx0 <= x1 <= bx1 and by0 <= y1 <= by1 and math.hypot(x2 - x1, y2 - y1) >= 1.5:
                segs.append([round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)])
        elif tipo == TQSDwg.DWGTYPE_POLYLINE:
            n = dwg.iterator.xySize
            if n >= 2:
                pts = [dwg.iterator.GetPolylinePt(i) for i in range(n)]
                for i in range(n - 1):
                    x1, y1 = pts[i]
                    x2, y2 = pts[i + 1]
                    if bx0 <= x1 <= bx1 and by0 <= y1 <= by1 and math.hypot(x2 - x1, y2 - y1) >= 1.5:
                        segs.append([round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)])
    return segs


def simular_inverter_e_organizar_arquivo(dwg_path):
    """
    Executa Inverter e Organizar em uma copia temporaria do DWG (sem alterar o original)
    e retorna os textos organizados (marcando o que moveu/foi criado) e as novas setas N221.
    """
    import os
    import sys
    import shutil
    import tempfile

    if dwg_path and not os.path.exists(dwg_path):
        if os.path.exists(dwg_path + ".DWG"):
            dwg_path = dwg_path + ".DWG"
        elif os.path.exists(dwg_path + ".dwg"):
            dwg_path = dwg_path + ".dwg"
    if not dwg_path or not os.path.exists(dwg_path):
        return {"ok": False, "erro": "Arquivo DWG nao encontrado no disco."}

    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if raiz not in sys.path:
        sys.path.insert(0, raiz)

    import inversoes
    import organizar

    msgs = []

    class _SimMsg:
        def Print(self, txt):
            msgs.append(str(txt))

        def PrintStatus(self, _txt):
            pass

    class _SimEag:
        msg = _SimMsg()

    class _SimJan:
        def __init__(self, d):
            self.dwg = d

        def Regen(self):
            pass

    td = tempfile.mkdtemp(prefix="g3_sim_invorg_")
    dst = os.path.join(td, os.path.basename(dwg_path))
    try:
        shutil.copy2(dwg_path, dst)
        dwg = TQSDwg.Dwg()
        dwg.file.Open(dst)

        fundo_antes = _extrair_fundo_planta(dwg)
        bbox = fundo_antes["bbox"]
        antes_set = set()
        for t in fundo_antes["textos"]:
            antes_set.add((round(t[0], 1), round(t[1], 1), str(t[4])))
        setas_antes = {tuple(s) for s in _coletar_linhas_nivel_221(dwg, bbox)}

        old_lim = os.environ.get("G3_MAX_DESLOC_PILAR")
        os.environ["G3_MAX_DESLOC_PILAR"] = "75.0"
        try:
            inversoes.cmd_inversoes(_SimEag(), _SimJan(dwg))
            n_org = int(organizar.executar_organizar_tudo(dwg) or 0)
        finally:
            if old_lim is None:
                os.environ.pop("G3_MAX_DESLOC_PILAR", None)
            else:
                os.environ["G3_MAX_DESLOC_PILAR"] = old_lim

        fundo_depois = _extrair_fundo_planta(dwg)
        setas_depois = _coletar_linhas_nivel_221(dwg, bbox)
        setas_novas = [s for s in setas_depois if tuple(s) not in setas_antes]

        textos_out = []
        n_alt = 0
        for t in fundo_depois["textos"]:
            chave = (round(t[0], 1), round(t[1], 1), str(t[4]))
            alt = chave not in antes_set
            if alt:
                n_alt += 1
            textos_out.append([t[0], t[1], t[2], t[3], t[4], t[5], alt])

        return {
            "ok": True,
            "textos": textos_out,
            "bolinhas": fundo_depois.get("bolinhas") or [],
            "setas_221": setas_novas,
            "n_org": n_org,
            "n_alterados": n_alt,
            "msgs": msgs,
        }
    except Exception as e:
        return {"ok": False, "erro": str(e)}
    finally:
        try:
            shutil.rmtree(td, ignore_errors=True)
        except Exception:
            pass


if __name__ == "__main__":
    import os
    import sys
    import json

    if len(sys.argv) >= 4 and sys.argv[1] == "--sim-inv-org":
        dwg_p = sys.argv[2]
        out_p = sys.argv[3]
        # Import relativo funciona quando executado via caminho absoluto garantindo raiz no sys.path
        _dir_v = os.path.dirname(os.path.abspath(__file__))
        _dir_r = os.path.dirname(os.path.dirname(_dir_v))
        if _dir_r not in sys.path:
            sys.path.insert(0, _dir_r)
        res = simular_inverter_e_organizar_arquivo(dwg_p)
        with open(out_p, "w", encoding="utf-8") as _fp:
            json.dump(res, _fp)
            _fp.flush()
        os._exit(0)
