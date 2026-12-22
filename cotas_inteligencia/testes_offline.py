# -*- coding: utf-8 -*-
"""
Suite de testes offline do motor cotas_inteligencia (roda sem abrir o TQS).

Execute com:
    python C:\\TQSW\\EXEC\\PYTHON\\cotas_inteligencia\\testes_offline.py
"""

from __future__ import annotations

import os
import sys

# Garante importacao do pacote mesmo rodando diretamente este arquivo
RAIZ_PYTHON = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ_PYTHON not in sys.path:
    sys.path.insert(0, RAIZ_PYTHON)

from cotas_inteligencia import (
    BBox,
    CenaForma,
    ConfigEscala,
    CotaExistente,
    CotaIntent,
    Obstaculo,
    alocar_cadeias_externas,
    alocar_cotas_por_niveis,
    auditar_cena,
    escolher_melhor_corredor,
    estimar_bbox_texto_tqs,
    exportar_diagnostico_svg,
    refinar_cena,
)


def _cota_h(cid: str, x1: float, x2: float, y: float, texto: str, x_txt: float | None = None) -> CotaExistente:
    h = 10.0
    xt = x_txt if x_txt is not None else (0.5 * (x1 + x2) - 0.4 * len(texto) * h)
    yt = y + 2.0
    return CotaExistente(
        id=cid,
        tipo="IPOCOT",
        orient="H",
        p1=min(x1, x2),
        p2=max(x1, x2),
        pos_linha=y,
        x_texto=xt,
        y_texto=yt,
        h_texto=h,
        ang_texto=0.0,
        texto=texto,
        bbox_texto=estimar_bbox_texto_tqs(xt, yt, h, 0.0, texto),
        pt1=(x1, y),
        pt2=(x2, y),
        linha_principal=(x1, y, x2, y),
    )


def criar_cena_demo() -> CenaForma:
    """Cria uma planta de formas simulada com problemas tipicos de cotas."""
    cena = CenaForma(
        bbox_estrutura=BBox(0.0, 0.0, 800.0, 500.0),
        config=ConfigEscala(escala=50.0),
        nome_desenho="demo_forma_problemas",
        obstaculos=[
            Obstaculo("P1", "pilar", 4, BBox(0.0, 0.0, 25.0, 40.0)),
            Obstaculo("P2", "pilar", 4, BBox(380.0, 0.0, 405.0, 40.0)),
            Obstaculo("P3", "pilar", 4, BBox(775.0, 0.0, 800.0, 40.0)),
            Obstaculo("P4", "pilar", 4, BBox(0.0, 460.0, 25.0, 500.0)),
            Obstaculo("P5", "pilar", 4, BBox(380.0, 460.0, 405.0, 500.0)),
            Obstaculo("P6", "pilar", 4, BBox(775.0, 460.0, 800.0, 500.0)),
            Obstaculo("V101_txt", "texto_viga", 8, estimar_bbox_texto_tqs(180.0, 240.0, 10.0, 0.0, "V101 14/60"), "V101 14/60"),
            Obstaculo("L101_txt", "texto_laje", 10, estimar_bbox_texto_tqs(180.0, 320.0, 10.0, 0.0, "L101 h=12"), "L101 h=12"),
            Obstaculo("OBS_TOPO", "corte", 200, BBox(350.0, 525.0, 450.0, 548.0), "CORTE A-A"),
        ],
        cotas=[
            # 1) Cota normal
            _cota_h("C1", 0.0, 380.0, 535.0, "380"),
            # 2) Sobreposicao direta com C1 (dim_overlap + dim_redundant)
            _cota_h("C2", 0.0, 380.0, 536.0, "380"),
            # 3) Cota estreita expulsa para fora do vao
            _cota_h("C3", 380.0, 405.0, 535.0, "25", x_txt=350.0),
            # 4) Cota interna colidindo com texto da viga V101
            _cota_h("C4", 25.0, 380.0, 240.0, "355"),
            # 5) Cota com divergencia geometrica (dim_truth: real=370, texto=410)
            _cota_h("C5", 405.0, 775.0, 535.0, "410"),
        ],
    )
    return cena


def rodar_testes() -> None:
    # Teste 1: Auditor detecta todos os tipos de problemas esperados
    cena = criar_cena_demo()
    rel = auditar_cena(cena)
    codigos = set(rel.contagem_por_codigo.keys())
    assert "dim_overlap" in codigos, f"Esperava dim_overlap, veio {codigos}"
    assert "dim_redundant" in codigos, f"Esperava dim_redundant, veio {codigos}"
    assert "dim_narrow_kicked" in codigos, f"Esperava dim_narrow_kicked, veio {codigos}"
    assert "dim_text_collision" in codigos, f"Esperava dim_text_collision, veio {codigos}"
    assert "dim_truth" in codigos, f"Esperava dim_truth, veio {codigos}"
    print("[OK] Teste 1 (Auditor):", rel.resumo_ascii())

    # Teste 2: Refinador melhora score sem piorar nada (Do No Harm)
    res = refinar_cena(cena, max_rodadas=3)
    assert res.relatorio_final.penalidade_total < res.relatorio_inicial.penalidade_total
    assert res.relatorio_final.score > res.relatorio_inicial.score
    assert len(res.acoes_aplicadas) >= 2
    print(
        f"[OK] Teste 2 (Refinador): score {res.relatorio_inicial.score:.1f} -> "
        f"{res.relatorio_final.score:.1f} em {res.rodadas} rodada(s), "
        f"{len(res.acoes_aplicadas)} acao(oes)."
    )

    # Teste 3: Cadeias externas suprimem camada duplicada e desviam de obstaculo no TOPO
    cena_limpa = CenaForma(
        bbox_estrutura=BBox(0.0, 0.0, 800.0, 500.0),
        config=ConfigEscala(escala=50.0),
        obstaculos=[Obstaculo("CORTE", "corte", 200, BBox(300.0, 528.0, 500.0, 545.0), "CORTE")],
    )
    intents = alocar_cadeias_externas(
        cena_limpa,
        lado="TOPO",
        pontos_parciais=[0.0, 380.0, 405.0, 800.0],
        pontos_eixos=[0.0, 380.0, 405.0, 800.0],  # identica a parcial -> deve ser suprimida!
        incluir_total=True,
    )
    camadas_geradas = {i.camada for i in intents}
    assert len(camadas_geradas) == 2, f"Camada duplicada nao foi suprimida: {camadas_geradas}"
    # Primeiro nivel deve ter desviado do obstaculo em Y=528..545 (500 + 35 = 535 colidiria!)
    ys_parciais = [i.pos_linha for i in intents if i.camada != "total"]
    assert all(y > 545.0 for y in ys_parciais), f"Nao desviou do obstaculo no topo: {ys_parciais}"
    print(f"[OK] Teste 3 (Cadeias externas): {len(intents)} cotas, camadas={sorted(camadas_geradas)}, y_faixa1={ys_parciais[0]}")

    # Teste 4: Alocador por niveis empilha cotas conflitantes em faixas distintas
    conflitantes = [
        CotaIntent("H", 100.0, 200.0, 0.0, 540.0, camada="detalhe", lado="TOPO", nivel_alocado=0),
        CotaIntent("H", 120.0, 180.0, 0.0, 540.0, camada="detalhe", lado="TOPO", nivel_alocado=0),
    ]
    alocadas = alocar_cotas_por_niveis(conflitantes, ConfigEscala(escala=50.0), sinal=+1.0)
    assert alocadas[0].nivel_alocado != alocadas[1].nivel_alocado
    assert alocadas[0].pos_linha != alocadas[1].pos_linha
    print(f"[OK] Teste 4 (Empilhamento por niveis): posicoes={[a.pos_linha for a in alocadas]}")

    # Teste 5: Buscador de corredor interno desvia de texto da viga e da laje
    cena_corr = criar_cena_demo()
    cena_corr.cotas = []
    melhor_y, custo = escolher_melhor_corredor(
        cena_corr,
        orient="H",
        pontos_cadeia=[0.0, 25.0, 380.0, 405.0, 775.0, 800.0],
        faixa_min=150.0,
        faixa_max=380.0,
        preferido=240.0,  # em cima de V101_txt!
    )
    assert abs(melhor_y - 240.0) > 10.0, f"Corredor ficou em cima de V101: y={melhor_y}"
    print(f"[OK] Teste 5 (Corredor interno): preferido=240.0 (colidia) -> escolhido y={melhor_y:.1f} (custo={custo})")

    # Teste 6: Exportacao de diagnostico SVG antes e depois
    pasta_saida = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_saidas_diagnostico")
    cena_antes = criar_cena_demo()
    rel_antes = auditar_cena(cena_antes)
    svg_antes = exportar_diagnostico_svg(cena_antes, rel_antes, os.path.join(pasta_saida, "demo_antes.svg"))
    svg_depois = exportar_diagnostico_svg(cena, res.relatorio_final, os.path.join(pasta_saida, "demo_depois.svg"))
    assert os.path.isfile(svg_antes) and os.path.isfile(svg_depois)
    print(f"[OK] Teste 6 (SVG): gerados em {pasta_saida}")


if __name__ == "__main__":
    rodar_testes()
