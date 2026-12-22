# -*- coding: utf-8 -*-
"""
Modelos de dados puros para o motor de inteligencia de cotas TQS.

Todos os objetos aqui sao independentes da API TQSDwg, permitindo testar,
simular, auditar e otimizar layouts de cotas offline (sem abrir o TQS)
e depois emitir objetos IPOCOT reais atraves do tqs_adapter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class BBox:
    """Caixa delimitadora 2D em coordenadas do modelo TQS (cm)."""

    xmin: float
    ymin: float
    xmax: float
    ymax: float

    @property
    def largura(self) -> float:
        return max(0.0, self.xmax - self.xmin)

    @property
    def altura(self) -> float:
        return max(0.0, self.ymax - self.ymin)

    @property
    def centro(self) -> Tuple[float, float]:
        return (0.5 * (self.xmin + self.xmax), 0.5 * (self.ymin + self.ymax))

    def expandida(self, margem: float) -> "BBox":
        return BBox(
            self.xmin - margem,
            self.ymin - margem,
            self.xmax + margem,
            self.ymax + margem,
        )

    def transladada(self, dx: float, dy: float) -> "BBox":
        return BBox(
            self.xmin + dx,
            self.ymin + dy,
            self.xmax + dx,
            self.ymax + dy,
        )

    def colide(self, outra: "BBox", margem: float = 0.0) -> bool:
        return not (
            self.xmax + margem <= outra.xmin
            or self.xmin - margem >= outra.xmax
            or self.ymax + margem <= outra.ymin
            or self.ymin - margem >= outra.ymax
        )

    def area_intersecao(self, outra: "BBox") -> float:
        ix = min(self.xmax, outra.xmax) - max(self.xmin, outra.xmin)
        iy = min(self.ymax, outra.ymax) - max(self.ymin, outra.ymin)
        if ix <= 0.0 or iy <= 0.0:
            return 0.0
        return ix * iy

    def intercepta_segmento(
        self, x1: float, y1: float, x2: float, y2: float, margem: float = 0.0
    ) -> bool:
        """Teste exato de intersecao segmento x retangulo (Liang-Barsky)."""
        xmin = self.xmin - margem
        ymin = self.ymin - margem
        xmax = self.xmax + margem
        ymax = self.ymax + margem

        dx = x2 - x1
        dy = y2 - y1
        t0, t1 = 0.0, 1.0

        for p, q in (
            (-dx, x1 - xmin),
            (dx, xmax - x1),
            (-dy, y1 - ymin),
            (dy, ymax - y1),
        ):
            if abs(p) < 1e-12:
                if q < 0.0:
                    return False
            else:
                r = q / p
                if p < 0.0:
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


@dataclass(frozen=True)
class ConfigEscala:
    """
    Parametros metricos proporcionais a escala de plotagem do TQS (unidades em cm).
    Exemplo em 1:50: 1 mm no papel = 5 cm no modelo.
    """

    escala: float = 50.0
    primeiro_offset_papel_mm: float = 7.0    # 35 cm em 1:50
    passo_camada_papel_mm: float = 6.5       # 32.5 cm em 1:50
    altura_texto_papel_mm: float = 2.0       # 10 cm em 1:50 (dimtxt = 0.20)
    margem_texto_papel_mm: float = 0.5       # 2.5 cm em 1:50
    tolerancia_sobreposicao_cm: float = 1.5
    tolerancia_duplicidade_cm: float = 2.0
    tolerancia_mesma_faixa_cm: float = 20.0
    vao_estreito_limite_cm: float = 40.0

    @property
    def mm_para_cm(self) -> float:
        return self.escala / 10.0

    @property
    def primeiro_offset_cm(self) -> float:
        return self.primeiro_offset_papel_mm * self.mm_para_cm

    @property
    def passo_camada_cm(self) -> float:
        return self.passo_camada_papel_mm * self.mm_para_cm

    @property
    def altura_texto_cm(self) -> float:
        return self.altura_texto_papel_mm * self.mm_para_cm

    @property
    def margem_texto_cm(self) -> float:
        return self.margem_texto_papel_mm * self.mm_para_cm


@dataclass
class Obstaculo:
    """Qualquer entidade fixa ou movel da planta que uma cota deve respeitar."""

    id: str
    categoria: str  # "pilar", "viga", "vazio", "corte", "texto_pilar", "texto_viga", "texto_laje", "bolinha", "outro"
    nivel: int
    bbox: BBox
    texto: str = ""
    segmento: Optional[Tuple[float, float, float, float]] = None
    addr: Optional[int] = None


@dataclass
class CotaExistente:
    """Representacao normalizada de uma cota ja presente no DWG (IPOCOT ou TEXT)."""

    id: str
    tipo: str  # "IPOCOT" ou "TEXT"
    orient: str  # "H", "V" ou "I" (inclinada)
    p1: Optional[float]
    p2: Optional[float]
    pos_linha: float
    x_texto: float
    y_texto: float
    h_texto: float
    ang_texto: float
    texto: str
    bbox_texto: BBox
    pt1: Optional[Tuple[float, float]] = None
    pt2: Optional[Tuple[float, float]] = None
    linha_principal: Optional[Tuple[float, float, float, float]] = None
    linhas: List[Tuple[int, float, float, float, float]] = field(default_factory=list)
    addr: Optional[int] = None

    @property
    def vao(self) -> Optional[float]:
        if self.p1 is not None and self.p2 is not None:
            return abs(self.p2 - self.p1)
        if self.pt1 is not None and self.pt2 is not None:
            dx = self.pt2[0] - self.pt1[0]
            dy = self.pt2[1] - self.pt1[1]
            return (dx * dx + dy * dy) ** 0.5
        return None


@dataclass
class CotaIntent:
    """Intencao declarativa de cota antes de ser emitida no TQS."""

    orient: str  # "H" ou "V"
    p1: float
    p2: float
    ref_perpendicular: float  # y_ref (se H) ou x_ref (se V)
    pos_linha: float          # y_cota (se H) ou x_cota (se V)
    camada: str = "parcial"   # "parcial", "eixos", "total", "interna", "capitel", "detalhe"
    lado: str = "INTERNO"     # "TOPO", "BASE", "ESQUERDA", "DIREITA", "INTERNO"
    nivel_alocado: int = 0
    prioridade: int = 1       # menor = mais prioritario
    origem: str = ""

    @property
    def intervalo(self) -> Tuple[float, float]:
        return (min(self.p1, self.p2), max(self.p1, self.p2))

    @property
    def vao(self) -> float:
        return abs(self.p2 - self.p1)

    @property
    def meio(self) -> float:
        return 0.5 * (self.p1 + self.p2)


@dataclass
class ProblemaCota:
    """Problema objetivo detectado pelo auditor de cotas."""

    codigo: str         # dim_overlap, dim_text_collision, dim_concrete_collision, dim_line_crossing, dim_redundant, dim_narrow_kicked, dim_truth
    severidade: str     # "alta", "media", "baixa"
    mensagem: str
    cotas_ids: List[str] = field(default_factory=list)
    obstaculo_id: Optional[str] = None
    ponto_foco: Optional[Tuple[float, float]] = None
    penalidade: float = 5.0
    dados: Dict[str, object] = field(default_factory=dict)


@dataclass
class RelatorioAuditoria:
    """Resultado completo de uma auditoria de cotas."""

    total_cotas: int
    score: float  # 0.0 a 100.0
    penalidade_total: float
    problemas: List[ProblemaCota] = field(default_factory=list)
    contagem_por_codigo: Dict[str, int] = field(default_factory=dict)

    def resumo_ascii(self) -> str:
        """Resumo seguro em ASCII/latin-1 (compativel com eag.msg.Print do TQS)."""
        partes = [
            f"Auditoria de Cotas | Cotas: {self.total_cotas} | Score: {self.score:.1f}/100 | Problemas: {len(self.problemas)}"
        ]
        if self.contagem_por_codigo:
            det = ", ".join(
                f"{k}={v}" for k, v in sorted(self.contagem_por_codigo.items())
            )
            partes.append(f"Detalhe: {det}")
        return " | ".join(partes)


@dataclass
class CenaForma:
    """Fotografia completa de uma planta de formas TQS em memoria pura."""

    bbox_estrutura: BBox
    cotas: List[CotaExistente] = field(default_factory=list)
    obstaculos: List[Obstaculo] = field(default_factory=list)
    config: ConfigEscala = field(default_factory=ConfigEscala)
    nome_desenho: str = "forma"

    def obstaculos_por_categoria(self, *categorias: str) -> List[Obstaculo]:
        cats = set(categorias)
        return [o for o in self.obstaculos if o.categoria in cats]


def estimar_bbox_texto_tqs(
    x: float,
    y: float,
    h: float,
    ang: float,
    texto: str,
    fator_largura: float = 0.85,
) -> BBox:
    """
    Estima o bounding box de um texto no TQS (compativel com fonte vetorial padrao).
    """
    larg = max(h * 0.7, len(str(texto).strip()) * h * fator_largura)
    a = ang % 360.0
    if abs(a - 90.0) < 10.0 or abs(a - 270.0) < 10.0:
        return BBox(x - h * 1.1, y, x + h * 0.2, y + larg)
    return BBox(x, y - h * 0.2, x + larg, y + h * 1.1)


def arredondar_valor_g3(valor: float) -> float:
    """
    Regra oficial G3 Engenharia de arredondamento de cotas:
      - .00 .. .25 -> .0
      - .26 .. .75 -> .5
      - .76 .. .99 -> +1.0
    """
    v = round(float(valor), 2)
    sinal = -1.0 if v < 0 else 1.0
    v = abs(v)
    inteiro = int(v + 1e-7)
    dec = round(v - inteiro, 2)
    if dec <= 0.25:
        res = float(inteiro)
    elif dec <= 0.75:
        res = float(inteiro) + 0.5
    else:
        res = float(inteiro + 1)
    return sinal * res
