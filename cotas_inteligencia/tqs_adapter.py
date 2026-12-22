# -*- coding: utf-8 -*-
"""
Adaptador seguro entre o motor puro (cotas_inteligencia) e a API TQSDwg/IPOCOT.

Regras G3 seguidas rigorosamente:
  - Sempre carrega IPOCOT.DLL antes de iterar cotas.
  - Modo de auditoria e 100% somente leitura (nao modifica o DWG).
  - Ao inspecionar arquivos .DWG pelo caminho em disco, abre sempre uma copia
    em diretorio temporario (nunca altera o arquivo original do projeto).
  - Mensagens formatadas em ASCII/latin-1 seguro para eag.msg.Print.
"""

from __future__ import annotations

import math
import os
import shutil
import tempfile
from typing import List, Optional, Tuple

from .auditor import auditar_cena
from .modelos import (
    BBox,
    CenaForma,
    ConfigEscala,
    CotaExistente,
    Obstaculo,
    RelatorioAuditoria,
    estimar_bbox_texto_tqs,
)
from .refinador import AcaoReparo, ResultadoRefinamento, refinar_cena

try:
    from TQS import TQSDwg, TQSUtil
except Exception:
    TQSDwg = None
    TQSUtil = None


def _garantir_ipocot() -> None:
    if TQSUtil is None:
        return
    try:
        TQSUtil.LoadDll("IPOCOT.DLL")
    except Exception:
        pass


def _categoria_texto_nivel(nivel: int) -> str:
    if nivel in (9, 12):
        return "texto_pilar"
    if nivel in (8, 11):
        return "texto_viga"
    if nivel in (10, 13):
        return "texto_laje"
    return "outro"


def _detectar_escala_dwg(dwg) -> float:
    try:
        esc = float(getattr(dwg.settings, "scale", 50.0) or 50.0)
        if 5.0 <= esc <= 500.0:
            return esc
    except Exception:
        pass
    return 50.0


def capturar_cena_dwg(dwg, nome_desenho: str = "forma") -> CenaForma:
    """
    Faz uma fotografia somente leitura do DWG-TQS para o formato CenaForma.
    Le pilares (4), vigas/bordas (1, 2, 201), vazios (210, 241), cortes (200, 205),
    textos estruturais (8, 9, 10, 11, 12, 13), bolinhas (11, 13) e cotas (IPOCOT / 216).
    """
    if TQSDwg is None:
        raise RuntimeError("Biblioteca TQS (TQSDwg) nao esta disponivel neste ambiente.")

    _garantir_ipocot()
    escala = _detectar_escala_dwg(dwg)
    cfg = ConfigEscala(escala=escala)

    xs_est: List[float] = []
    ys_est: List[float] = []
    obstaculos: List[Obstaculo] = []
    cotas: List[CotaExistente] = []

    idx_obs = 0
    idx_cota = 0
    cur_ipocot = None

    dwg.iterator.Begin()
    while True:
        tipo = dwg.iterator.Next()
        if tipo == TQSDwg.DWGTYPE_EOF:
            break

        # 1) Objetos IPOCOT (cotas nativas TQS)
        if tipo == TQSDwg.DWGTYPE_OBJECT and dwg.iterator.objectName == "IPOCOT":
            cur_ipocot = {
                "addr": dwg.iterator.GetElementReadPosition(),
                "level": dwg.iterator.level,
                "lines": [],
                "text": None,
            }
            continue

        if tipo == TQSDwg.DWGTYPE_OBJECTEND and cur_ipocot is not None:
            txt = cur_ipocot["text"]
            if txt is not None:
                idx_cota += 1
                ang = float(txt["ang"]) % 360.0
                ang_mod = ang % 180.0
                if min(ang_mod, 180.0 - ang_mod) <= 10.0:
                    orient = "H"
                elif abs(ang_mod - 90.0) <= 10.0:
                    orient = "V"
                else:
                    orient = "I"

                pts_orig = [
                    ln
                    for ln in cur_ipocot["lines"]
                    if abs(ln[1] - ln[3]) < 0.05 and abs(ln[2] - ln[4]) < 0.05
                ]
                linhas_221 = [
                    ln
                    for ln in cur_ipocot["lines"]
                    if abs(ln[1] - ln[3]) >= 0.05 or abs(ln[2] - ln[4]) >= 0.05
                ]

                p1: Optional[float] = None
                p2: Optional[float] = None
                pt1: Optional[Tuple[float, float]] = None
                pt2: Optional[Tuple[float, float]] = None
                if len(pts_orig) >= 2:
                    pt1 = (float(pts_orig[0][1]), float(pts_orig[0][2]))
                    pt2 = (float(pts_orig[1][1]), float(pts_orig[1][2]))
                    if orient == "H":
                        p1, p2 = sorted([pt1[0], pt2[0]])
                    elif orient == "V":
                        p1, p2 = sorted([pt1[1], pt2[1]])

                pos_linha = float(txt["y"]) if orient == "H" else float(txt["x"])
                linha_principal = None
                melhor_comp = -1.0
                for ln in linhas_221:
                    comp = math.hypot(ln[3] - ln[1], ln[4] - ln[2])
                    if orient == "H" and abs(ln[2] - ln[4]) < 0.5 and comp > melhor_comp:
                        melhor_comp = comp
                        pos_linha = 0.5 * (ln[2] + ln[4])
                        linha_principal = (float(ln[1]), float(ln[2]), float(ln[3]), float(ln[4]))
                    elif orient == "V" and abs(ln[1] - ln[3]) < 0.5 and comp > melhor_comp:
                        melhor_comp = comp
                        pos_linha = 0.5 * (ln[1] + ln[3])
                        linha_principal = (float(ln[1]), float(ln[2]), float(ln[3]), float(ln[4]))

                cotas.append(
                    CotaExistente(
                        id=f"C{idx_cota}",
                        tipo="IPOCOT",
                        orient=orient,
                        p1=p1,
                        p2=p2,
                        pos_linha=pos_linha,
                        x_texto=float(txt["x"]),
                        y_texto=float(txt["y"]),
                        h_texto=float(txt["h"]),
                        ang_texto=ang,
                        texto=str(txt["texto"]),
                        bbox_texto=estimar_bbox_texto_tqs(
                            float(txt["x"]),
                            float(txt["y"]),
                            float(txt["h"]),
                            ang,
                            str(txt["texto"]),
                        ),
                        pt1=pt1,
                        pt2=pt2,
                        linha_principal=linha_principal,
                        linhas=list(cur_ipocot["lines"]),
                        addr=cur_ipocot["addr"],
                    )
                )
            cur_ipocot = None
            continue

        if cur_ipocot is not None:
            if tipo == TQSDwg.DWGTYPE_TEXT:
                cur_ipocot["text"] = {
                    "texto": dwg.iterator.text.strip(),
                    "x": dwg.iterator.x1,
                    "y": dwg.iterator.y1,
                    "h": dwg.iterator.textHeight,
                    "ang": dwg.iterator.textAngle % 360.0,
                }
            elif tipo == TQSDwg.DWGTYPE_LINE:
                cur_ipocot["lines"].append(
                    (
                        int(dwg.iterator.level),
                        float(dwg.iterator.x1),
                        float(dwg.iterator.y1),
                        float(dwg.iterator.x2),
                        float(dwg.iterator.y2),
                    )
                )
            continue

        if dwg.iterator.inBlock != 0:
            continue

        nivel = int(dwg.iterator.level)
        addr = dwg.iterator.GetElementReadPosition()

        # 2) Cotas soltas em texto (nivel 216)
        if tipo == TQSDwg.DWGTYPE_TEXT and nivel == 216:
            idx_cota += 1
            ang = float(dwg.iterator.textAngle) % 360.0
            orient = "V" if (abs(ang - 90.0) < 10.0 or abs(ang - 270.0) < 10.0) else "H"
            tx = float(dwg.iterator.x1)
            ty = float(dwg.iterator.y1)
            th = float(dwg.iterator.textHeight)
            tstr = dwg.iterator.text.strip()
            cotas.append(
                CotaExistente(
                    id=f"T{idx_cota}",
                    tipo="TEXT",
                    orient=orient,
                    p1=None,
                    p2=None,
                    pos_linha=(ty - 3.0) if orient == "H" else (tx + 3.0),
                    x_texto=tx,
                    y_texto=ty,
                    h_texto=th,
                    ang_texto=ang,
                    texto=tstr,
                    bbox_texto=estimar_bbox_texto_tqs(tx, ty, th, ang, tstr),
                    addr=addr,
                )
            )
            continue

        # 3) Textos estruturais (vigas, pilares, lajes)
        if tipo == TQSDwg.DWGTYPE_TEXT and nivel in (8, 9, 10, 11, 12, 13):
            idx_obs += 1
            tx = float(dwg.iterator.x1)
            ty = float(dwg.iterator.y1)
            th = float(dwg.iterator.textHeight)
            ang = float(dwg.iterator.textAngle) % 360.0
            tstr = dwg.iterator.text.strip()
            obstaculos.append(
                Obstaculo(
                    id=f"O{idx_obs}",
                    categoria=_categoria_texto_nivel(nivel),
                    nivel=nivel,
                    bbox=estimar_bbox_texto_tqs(tx, ty, th, ang, tstr),
                    texto=tstr,
                    addr=addr,
                )
            )
            continue

        # 4) Bolinhas (circulos de desnivel/inversao)
        if tipo == TQSDwg.DWGTYPE_CIRCLE and nivel in (11, 13):
            idx_obs += 1
            cx = float(dwg.iterator.x1)
            cy = float(dwg.iterator.y1)
            r = float(dwg.iterator.radius)
            obstaculos.append(
                Obstaculo(
                    id=f"O{idx_obs}",
                    categoria="bolinha",
                    nivel=nivel,
                    bbox=BBox(cx - r, cy - r, cx + r, cy + r),
                    addr=addr,
                )
            )
            continue

        # 5) Polilinhas estruturais (pilares, vigas, vazios)
        if tipo == TQSDwg.DWGTYPE_POLYLINE and nivel in (1, 2, 4, 201, 210, 241):
            pts = [dwg.iterator.GetPolylinePt(i) for i in range(dwg.iterator.xySize)]
            if not pts:
                continue
            pxs = [float(p[0]) for p in pts]
            pys = [float(p[1]) for p in pts]
            box = BBox(min(pxs), min(pys), max(pxs), max(pys))
            if nivel in (1, 2, 4, 201):
                xs_est.extend(pxs)
                ys_est.extend(pys)
            idx_obs += 1
            cat = "pilar" if nivel == 4 else ("vazio" if nivel in (210, 241) else "viga")
            obstaculos.append(
                Obstaculo(
                    id=f"O{idx_obs}",
                    categoria=cat,
                    nivel=nivel,
                    bbox=box,
                    addr=addr,
                )
            )
            continue

        # 6) Linhas de vazios ou cortes
        if tipo == TQSDwg.DWGTYPE_LINE and nivel in (1, 2, 200, 201, 205, 210, 241):
            x1, y1 = float(dwg.iterator.x1), float(dwg.iterator.y1)
            x2, y2 = float(dwg.iterator.x2), float(dwg.iterator.y2)
            if nivel in (1, 2, 201):
                xs_est.extend([x1, x2])
                ys_est.extend([y1, y2])
            idx_obs += 1
            if nivel in (200, 205):
                cat = "corte"
            elif nivel in (210, 241):
                cat = "vazio"
            else:
                cat = "viga"
            obstaculos.append(
                Obstaculo(
                    id=f"O{idx_obs}",
                    categoria=cat,
                    nivel=nivel,
                    bbox=BBox(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
                    segmento=(x1, y1, x2, y2),
                    addr=addr,
                )
            )

    if xs_est and ys_est:
        bbox_est = BBox(min(xs_est), min(ys_est), max(xs_est), max(ys_est))
    else:
        bbox_est = BBox(0.0, 0.0, 1000.0, 1000.0)

    return CenaForma(
        bbox_estrutura=bbox_est,
        cotas=cotas,
        obstaculos=obstaculos,
        config=cfg,
        nome_desenho=nome_desenho,
    )


def auditar_dwg(dwg, nome_desenho: str = "forma") -> Tuple[CenaForma, RelatorioAuditoria]:
    """Audita um objeto dwg aberto no TQS sem alterar nenhuma entidade."""
    cena = capturar_cena_dwg(dwg, nome_desenho=nome_desenho)
    relatorio = auditar_cena(cena)
    return cena, relatorio


def auditar_arquivo_dwg(
    caminho_dwg: str,
    gerar_svg_em: Optional[str] = None,
) -> Tuple[CenaForma, RelatorioAuditoria]:
    """
    Abre uma COPIA TEMPORARIA de um arquivo .DWG do TQS (nunca modifica o original),
    executa a auditoria de cotas e opcionalmente gera um mapa visual SVG.
    """
    if TQSDwg is None:
        raise RuntimeError("Biblioteca TQS (TQSDwg) nao esta disponivel neste ambiente.")
    if not os.path.isfile(caminho_dwg):
        raise FileNotFoundError(f"Arquivo DWG nao encontrado: {caminho_dwg}")

    nome_base = os.path.splitext(os.path.basename(caminho_dwg))[0]
    with tempfile.TemporaryDirectory(prefix="g3_cotas_audit_") as tmp_dir:
        copia = os.path.join(tmp_dir, os.path.basename(caminho_dwg))
        shutil.copy2(caminho_dwg, copia)
        dwg = TQSDwg.Dwg()
        if dwg.file.Open(os.path.splitext(copia)[0]) != 0:
            raise RuntimeError(f"Nao foi possivel abrir o DWG-TQS: {caminho_dwg}")
        try:
            cena, rel = auditar_dwg(dwg, nome_desenho=nome_base)
        finally:
            try:
                dwg.file.Close()
            except Exception:
                pass

    if gerar_svg_em:
        from .diagnostico_svg import exportar_diagnostico_svg

        exportar_diagnostico_svg(cena, rel, gerar_svg_em)

    return cena, rel


def executar_refinamento_dwg(dwg, max_rodadas: int = 3) -> ResultadoRefinamento:
    """
    Aplica o refinamento Critique -> Repair diretamente no dwg aberto no TQS.
    Observacao: so aplica acoes que melhoram comprovadamente o score da auditoria.
    """
    cena = capturar_cena_dwg(dwg)
    mapa_cotas = {c.id: c for c in cena.cotas}

    def _executor(acao: AcaoReparo) -> bool:
        c = mapa_cotas.get(acao.cota_id)
        if c is None or c.addr is None:
            return False
        try:
            if acao.tipo == "remover_redundante":
                dwg.edit.Erase(c.addr)
                return True
            if acao.tipo == "mover_cota_perpendicular":
                dwg.edit.Move(c.addr, float(acao.dx), float(acao.dy))
                return True
        except Exception:
            return False
        return False

    return refinar_cena(cena, max_rodadas=max_rodadas, executor_real=_executor)
