# -*- coding: utf-8 -*-
"""
Exportador visual de diagnostico em SVG (zero dependencias externas).

Gera um arquivo .svg leve (abre em qualquer navegador) mostrando a planta
esquematica (pilares, vigas, vazios, textos estruturais e cotas) com todos os
problemas de cotagem destacados em vermelho/laranja e o painel de Score.
"""

from __future__ import annotations

import html
import os
from typing import List, Tuple

from .modelos import CenaForma, RelatorioAuditoria


def exportar_diagnostico_svg(
    cena: CenaForma,
    relatorio: RelatorioAuditoria,
    caminho_saida: str,
    largura_px: int = 1280,
    altura_px: int = 860,
) -> str:
    """Salva um mapa visual SVG da CenaForma e dos problemas encontrados."""
    xs = [cena.bbox_estrutura.xmin, cena.bbox_estrutura.xmax]
    ys = [cena.bbox_estrutura.ymin, cena.bbox_estrutura.ymax]
    for c in cena.cotas:
        xs.extend([c.bbox_texto.xmin, c.bbox_texto.xmax])
        ys.extend([c.bbox_texto.ymin, c.bbox_texto.ymax])
        if c.linha_principal:
            xs.extend([c.linha_principal[0], c.linha_principal[2]])
            ys.extend([c.linha_principal[1], c.linha_principal[3]])
    for o in cena.obstaculos:
        xs.extend([o.bbox.xmin, o.bbox.xmax])
        ys.extend([o.bbox.ymin, o.bbox.ymax])

    xmin, xmax = min(xs) - 80.0, max(xs) + 80.0
    ymin, ymax = min(ys) - 80.0, max(ys) + 80.0
    span_x = max(10.0, xmax - xmin)
    span_y = max(10.0, ymax - ymin)

    pad_top = 72
    pad = 24
    usable_w = largura_px - 2 * pad
    usable_h = altura_px - pad_top - pad
    escala = min(usable_w / span_x, usable_h / span_y)

    def to_px(x: float, y: float) -> Tuple[float, float]:
        px = pad + (x - xmin) * escala
        py = pad_top + (ymax - y) * escala
        return (round(px, 2), round(py, 2))

    def rect_svg(xmin_m, ymin_m, xmax_m, ymax_m, fill, stroke, stroke_w=1.0, opacity=1.0, dash=""):
        x0, y0 = to_px(xmin_m, ymax_m)
        x1, y1 = to_px(xmax_m, ymin_m)
        w = max(1.5, x1 - x0)
        h = max(1.5, y1 - y0)
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        return (
            f'<rect x="{x0}" y="{y0}" width="{w:.2f}" height="{h:.2f}" '
            f'fill="{fill}" fill-opacity="{opacity}" stroke="{stroke}" '
            f'stroke-width="{stroke_w}"{dash_attr} rx="2" />'
        )

    linhas: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura_px}" height="{altura_px}" '
        f'viewBox="0 0 {largura_px} {altura_px}" style="background:#0f172a;font-family:Segoe UI,Arial,sans-serif;">'
    ]

    # Cabecalho limpo
    cor_score = "#22c55e" if relatorio.score >= 85 else ("#f59e0b" if relatorio.score >= 60 else "#ef4444")
    titulo = html.escape(f"Diagnostico de Cotas TQS - {cena.nome_desenho}")
    sub = html.escape(relatorio.resumo_ascii())
    linhas.append(f'<rect x="0" y="0" width="{largura_px}" height="62" fill="#1e293b" />')
    linhas.append(f'<text x="20" y="26" fill="#f8fafc" font-size="16" font-weight="600">{titulo}</text>')
    linhas.append(f'<text x="20" y="47" fill="#94a3b8" font-size="12">{sub}</text>')
    linhas.append(
        f'<rect x="{largura_px - 150}" y="14" width="130" height="34" rx="8" fill="{cor_score}" fill-opacity="0.18" stroke="{cor_score}" />'
    )
    linhas.append(
        f'<text x="{largura_px - 85}" y="36" text-anchor="middle" fill="{cor_score}" font-size="14" font-weight="700">'
        f'Score {relatorio.score:.0f}/100</text>'
    )

    # Contorno geral da estrutura
    bb = cena.bbox_estrutura
    linhas.append(rect_svg(bb.xmin, bb.ymin, bb.xmax, bb.ymax, "none", "#334155", 1.2, 1.0, "6,4"))

    # Obstaculos
    for o in cena.obstaculos:
        if o.categoria == "pilar":
            linhas.append(rect_svg(o.bbox.xmin, o.bbox.ymin, o.bbox.xmax, o.bbox.ymax, "#ef4444", "#fca5a5", 1.2, 0.35))
        elif o.categoria == "vazio":
            linhas.append(rect_svg(o.bbox.xmin, o.bbox.ymin, o.bbox.xmax, o.bbox.ymax, "#a855f7", "#d8b4fe", 1.0, 0.15, "4,3"))
        elif o.categoria == "viga":
            if o.segmento:
                x0, y0 = to_px(o.segmento[0], o.segmento[1])
                x1, y1 = to_px(o.segmento[2], o.segmento[3])
                linhas.append(f'<line x1="{x0}" y1="{y0}" x2="{x1}" y2="{y1}" stroke="#64748b" stroke-width="1.2" />')
            else:
                linhas.append(rect_svg(o.bbox.xmin, o.bbox.ymin, o.bbox.xmax, o.bbox.ymax, "none", "#64748b", 1.0, 0.15))
        elif o.categoria in ("texto_pilar", "texto_viga", "texto_laje", "bolinha"):
            linhas.append(rect_svg(o.bbox.xmin, o.bbox.ymin, o.bbox.xmax, o.bbox.ymax, "#38bdf8", "#38bdf8", 0.8, 0.14))
            if o.texto:
                cx, cy = to_px(*o.bbox.centro)
                linhas.append(
                    f'<text x="{cx}" y="{cy + 3}" text-anchor="middle" fill="#7dd3fc" font-size="9">'
                    f'{html.escape(o.texto)}</text>'
                )

    # Cotas
    ids_com_erro = {cid for p in relatorio.problemas for cid in p.cotas_ids}
    for c in cena.cotas:
        com_erro = c.id in ids_com_erro
        cor_l = "#f97316" if com_erro else "#22c55e"
        cor_t = "#fde047" if com_erro else "#bbf7d0"
        if c.linha_principal:
            x0, y0 = to_px(c.linha_principal[0], c.linha_principal[1])
            x1, y1 = to_px(c.linha_principal[2], c.linha_principal[3])
            linhas.append(f'<line x1="{x0}" y1="{y0}" x2="{x1}" y2="{y1}" stroke="{cor_l}" stroke-width="1.3" />')
        linhas.append(
            rect_svg(
                c.bbox_texto.xmin,
                c.bbox_texto.ymin,
                c.bbox_texto.xmax,
                c.bbox_texto.ymax,
                cor_l,
                cor_l,
                1.0,
                0.22 if com_erro else 0.12,
            )
        )
        cx, cy = to_px(*c.bbox_texto.centro)
        linhas.append(
            f'<text x="{cx}" y="{cy + 3}" text-anchor="middle" fill="{cor_t}" font-size="10" font-weight="600">'
            f'{html.escape(c.texto)}</text>'
        )

    # Marcadores de problemas
    for p in relatorio.problemas:
        if p.ponto_foco is None:
            continue
        px, py = to_px(p.ponto_foco[0], p.ponto_foco[1])
        cor = "#ef4444" if p.severidade == "alta" else ("#f59e0b" if p.severidade == "media" else "#38bdf8")
        linhas.append(
            f'<circle cx="{px}" cy="{py}" r="9" fill="{cor}" fill-opacity="0.22" stroke="{cor}" stroke-width="2">'
            f'<title>{html.escape(p.codigo + ": " + p.mensagem)}</title></circle>'
        )

    linhas.append("</svg>")

    os.makedirs(os.path.dirname(os.path.abspath(caminho_saida)), exist_ok=True)
    with open(caminho_saida, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas))
    return caminho_saida
