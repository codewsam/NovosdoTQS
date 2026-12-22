# -*- coding: utf-8 -*-
"""
Montar Prancha (Opcao A - Nativo Editor de Plantas / EAGEDP) - G3 Engenharia
----------------------------------------------------------------------------
Gera arquivos de Layout de Plantas (.DWG, sistema IEDOUT=1, subsistema 4)
100% compativeis com o Editor de Plantas do TQS (Gerais > Impressao > Editar Plantas):
  - Le formatos, margens, carimbo e tabela diretamente do PLANTAS.DAT do edificio.
  - Escaneia desenhos (.DWG) do edificio lendo limites reais e escala via TQSDwg.
  - Empacota desenhos em grade de pranchas (PL1, PL2, ...) usando MaxRects 2D,
    respeitando margens internas, area do carimbo e (opcionalmente) tabela de ferros.
  - Grava blocos nativos ($<FORMATO>, $TAB, $XREFnnnn) com metadados no Nivel 1
    desligado, prontos para 'Visualizar planta', 'Extrair tabela' e 'Plotar' no TQS.
  - Interface grafica em processo pythonw.exe isolado com preview ao vivo da grade.
"""

import os
import re
import sys
import json
import math
import shutil
import traceback
import subprocess
import unicodedata
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Tuple, Dict

# Garante que os modulos TQS estejam no path quando executado standalone
_TQS_PY_DIR = r"C:\TQSW\EXEC\PYTHON"
if _TQS_PY_DIR not in sys.path:
    sys.path.insert(0, _TQS_PY_DIR)

_DIR_ATUAL = os.path.dirname(os.path.abspath(__file__))
if _DIR_ATUAL not in sys.path:
    sys.path.insert(0, _DIR_ATUAL)

try:
    from TQS import TQSDwg, TQSUtil
except Exception:
    TQSDwg = None
    TQSUtil = None


# =============================================================================
# 1. Modelos de Dados
# =============================================================================

@dataclass
class FormatoPrancha:
    nome: str
    largura: float          # cm
    altura: float           # cm
    margem_dir: float = 1.0
    margem_esq: float = 2.5
    margem_sup: float = 1.0
    margem_inf: float = 1.0
    moldura_dwg: str = ""


@dataclass
class ConfigPlantasDat:
    formatos: Dict[str, FormatoPrancha] = field(default_factory=dict)
    carimbo_w: float = 18.5
    carimbo_h: float = 27.0
    tabela_w: float = 11.0
    tabela_h: float = 40.0
    formato_padrao: str = "A0"


@dataclass
class DesenhoInfo:
    caminho_abs: str        # sem .DWG
    rel_path: str           # ex: ..\Cintamento\FOR0003
    pasta: str              # ex: Cintamento, GERAIS, PILAR
    nome: str               # ex: FOR0003
    descricao: str          # ex: FOR0003 / Planta de formas - Cintamento
    categoria: str          # Formas, Vigas, Pilares, Lajes, Fundacoes, Detalhes Gerais, Outros
    scale: float
    sys_id: int
    sub_id: int
    xmin: float
    ymin: float
    w_dwg: float            # largura em unidades do DWG
    h_dwg: float            # altura em unidades do DWG
    w_papel: float          # largura em cm no papel (w_dwg / scale)
    h_papel: float          # altura em cm no papel (h_dwg / scale)
    tem_armacao: bool = False


@dataclass
class DesenhoAlocado:
    desenho: DesenhoInfo
    x: float                # coordenada local na prancha (cm)
    y: float                # coordenada local na prancha (cm)
    rotacionado: bool = False
    alerta_excede: bool = False


@dataclass
class PranchaMontada:
    numero: int
    formato: FormatoPrancha
    grupo: str
    incluir_tabela: bool = False
    desenhos: List[DesenhoAlocado] = field(default_factory=list)
    aproveitamento_pct: float = 0.0
    nao_utilizar: bool = False
    texto_central: str = ""


def parse_nao_utilizar(texto: str) -> set:
    """Converte texto como '2, 3, 5-7' em conjunto de numeros de prancha (>= 1)."""
    nums = set()
    if not texto:
        return nums
    for parte in str(texto).replace(";", ",").split(","):
        p = parte.strip()
        if not p:
            continue
        if "-" in p:
            pedacos = p.split("-", 1)
            try:
                a = int(pedacos[0].strip())
                b = int(pedacos[1].strip())
                if a > b:
                    a, b = b, a
                for n in range(max(1, a), min(500, b) + 1):
                    nums.add(n)
            except ValueError:
                pass
        else:
            try:
                n = int(p)
                if 1 <= n <= 500:
                    nums.add(n)
            except ValueError:
                pass
    return nums


def formatar_nao_utilizar(nums: set) -> str:
    """Formata conjunto de numeros de prancha em texto curto (ex: '2, 3')."""
    if not nums:
        return ""
    return ", ".join(str(n) for n in sorted(nums))


def pranchas_para_dict(pranchas: List[PranchaMontada]) -> List[dict]:
    """Serializa lista de PranchaMontada (incluindo ajustes manuais) para JSON."""
    out = []
    for p in pranchas:
        out.append({
            "numero": int(p.numero),
            "formato": asdict(p.formato),
            "grupo": p.grupo,
            "incluir_tabela": bool(p.incluir_tabela),
            "aproveitamento_pct": float(p.aproveitamento_pct),
            "nao_utilizar": bool(p.nao_utilizar),
            "texto_central": p.texto_central,
            "desenhos": [
                {
                    "desenho": asdict(a.desenho),
                    "x": float(a.x),
                    "y": float(a.y),
                    "rotacionado": bool(a.rotacionado),
                    "alerta_excede": bool(a.alerta_excede),
                }
                for a in p.desenhos
            ],
        })
    return out


def pranchas_de_dict(itens: List[dict]) -> List[PranchaMontada]:
    """Reconstroi lista de PranchaMontada a partir de JSON serializado."""
    res: List[PranchaMontada] = []
    for it in (itens or []):
        fmt = FormatoPrancha(**it["formato"])
        alocs = [
            DesenhoAlocado(
                desenho=DesenhoInfo(**a["desenho"]),
                x=float(a["x"]),
                y=float(a["y"]),
                rotacionado=bool(a.get("rotacionado", False)),
                alerta_excede=bool(a.get("alerta_excede", False)),
            )
            for a in (it.get("desenhos") or [])
        ]
        res.append(
            PranchaMontada(
                numero=int(it["numero"]),
                formato=fmt,
                grupo=str(it.get("grupo", "")),
                incluir_tabela=bool(it.get("incluir_tabela", False)),
                desenhos=alocs,
                aproveitamento_pct=float(it.get("aproveitamento_pct", 0.0)),
                nao_utilizar=bool(it.get("nao_utilizar", False)),
                texto_central=str(it.get("texto_central", "")),
            )
        )
    return res


# =============================================================================
# 2. Helpers de Caminho / Edificio / Pythonw
# =============================================================================

def _safe_latin1(txt: str) -> str:
    """Garante string segura para eag.msg.Print (TQS usa latin-1)."""
    if not txt:
        return ""
    s = (
        str(txt)
        .replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2022", "-")
        .replace("\u2713", "OK")
        .replace("\u00d7", "x")
    )
    return s.encode("latin-1", errors="replace").decode("latin-1")


def _localizar_pythonw() -> Optional[str]:
    """Encontra pythonw.exe mesmo quando chamado de dentro do Python embutido do TQS EAG."""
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


def _obter_caminho_dwg_aberto(dwg, tqsjan=None) -> str:
    for getter in (
        lambda: dwg.file.Name() if (dwg is not None and callable(getattr(dwg.file, "Name", None))) else None,
        lambda: getattr(dwg.file, "name", None) if dwg is not None else None,
        lambda: getattr(tqsjan, "name", None) if tqsjan is not None else None,
    ):
        try:
            raw = getter()
            if raw:
                v = str(raw).strip()
                if v and v.lower() != "none":
                    if not v.lower().endswith(".dwg") and os.path.exists(v + ".dwg"):
                        return v + ".dwg"
                    return v
        except Exception:
            pass
    return ""


def _localizar_raiz_edificio(caminho_inicial: str) -> str:
    """Sobe ate 6 niveis buscando a pasta raiz do edificio (PLANTAS.DAT / EDIFICIO.DAT / RESEST.DAT)."""
    if caminho_inicial:
        atual = os.path.abspath(caminho_inicial)
        if os.path.isfile(atual) or not os.path.isdir(atual):
            atual = os.path.dirname(atual)

        melhor = ""
        for _ in range(7):
            for marcador in ("RESEST.DAT", "EDIFICIO.BDE", "PLANTAS.DAT", "EDIFICIO.DAT"):
                if os.path.isfile(os.path.join(atual, marcador)):
                    if marcador in ("RESEST.DAT", "EDIFICIO.BDE", "PLANTAS.DAT"):
                        return atual
                    melhor = atual
            pai = os.path.dirname(atual)
            if not pai or pai == atual:
                break
            atual = pai
        if melhor:
            return melhor

    # Fallback via TQSBuild.BuildingContext()
    try:
        from TQS import TQSBuild
        ctx = TQSBuild.BuildingContext()
        for attr in ("pasta", "root", "folder", "dir", "buildingFolder"):
            val = getattr(ctx, attr, None)
            if callable(val):
                val = val()
            if isinstance(val, str) and os.path.isdir(val):
                return val
    except Exception:
        pass

    if caminho_inicial:
        p = os.path.abspath(caminho_inicial)
        return os.path.dirname(p) if not os.path.isdir(p) else p
    return r"C:\TQS" if os.path.isdir(r"C:\TQS") else os.getcwd()


# =============================================================================
# 3. Leitor de PLANTAS.DAT
# =============================================================================

def ler_plantas_dat(pasta_edificio: str) -> ConfigPlantasDat:
    """Le formatos, carimbo e tabela de ferros do PLANTAS.DAT do edificio."""
    cfg = ConfigPlantasDat()
    arq = os.path.join(pasta_edificio, "PLANTAS.DAT")
    if not os.path.isfile(arq):
        arq = r"C:\TQSW\SUPORTE\NGE\PLANTAS.DAT"

    if not os.path.isfile(arq):
        cfg.formatos["A0"] = FormatoPrancha("A0", 118.9, 84.1, 1.0, 2.5, 1.0, 1.0, "A0-G3")
        cfg.formatos["A1"] = FormatoPrancha("A1", 84.1, 59.4, 1.0, 2.5, 1.0, 1.0, "A1-G3")
        cfg.formatos["A1L"] = FormatoPrancha("A1L", 118.9, 59.4, 1.0, 2.5, 1.0, 1.0, "A1L-G3")
        cfg.formatos["A0L"] = FormatoPrancha("A0L", 155.0, 84.1, 1.0, 2.5, 1.0, 1.0, "A0L-G3")
        return cfg

    with open(arq, "r", encoding="latin-1", errors="ignore") as f:
        linhas = [l.rstrip("\r\n") for l in f]

    if linhas:
        cfg.formato_padrao = linhas[0].strip() or "A0"

    i = 0
    ultimo_bloco_idx = -1
    while i < len(linhas):
        if linhas[i].strip() == "----" and i + 3 < len(linhas):
            nome = linhas[i + 1].strip()
            partes = linhas[i + 2].split()
            mold = linhas[i + 3].strip()
            if nome and len(partes) >= 5:
                try:
                    w = float(partes[0])
                    h = float(partes[1])
                    m_dir = float(partes[2])
                    m_esq = float(partes[3])
                    m_vert = float(partes[4])
                    cfg.formatos[nome] = FormatoPrancha(
                        nome=nome,
                        largura=w,
                        altura=h,
                        margem_dir=m_dir,
                        margem_esq=m_esq,
                        margem_sup=m_vert,
                        margem_inf=m_vert,
                        moldura_dwg=mold,
                    )
                    ultimo_bloco_idx = i + 3
                    i += 4
                    continue
                except ValueError:
                    pass
        i += 1

    if ultimo_bloco_idx >= 0:
        idx_tab = ultimo_bloco_idx + 2
        if idx_tab < len(linhas):
            p = linhas[idx_tab].split()
            if len(p) >= 3:
                try:
                    tw, th = float(p[1]), float(p[2])
                    if 4.0 <= tw <= 40.0 and 10.0 <= th <= 100.0:
                        cfg.tabela_w = tw
                        cfg.tabela_h = th
                except ValueError:
                    pass

        idx_car = ultimo_bloco_idx + 9
        if idx_car < len(linhas):
            p = linhas[idx_car].split()
            if len(p) >= 2:
                try:
                    cw, ch = float(p[0]), float(p[1])
                    if 5.0 <= cw <= 50.0 and 5.0 <= ch <= 60.0:
                        cfg.carimbo_w = cw
                        cfg.carimbo_h = ch
                except ValueError:
                    pass

    if not cfg.formatos:
        cfg.formatos["A0"] = FormatoPrancha("A0", 118.9, 84.1, 1.0, 2.5, 1.0, 1.0, "A0-G3")

    if cfg.formato_padrao not in cfg.formatos:
        cfg.formato_padrao = next(iter(cfg.formatos.keys()))

    return cfg


# =============================================================================
# 4. Scanner de Desenhos (.DWG) do Edificio
# =============================================================================

# Pastas ignoradas (comparacao normalizada sem acentos e em minusculas)
_PASTAS_IGNORAR_NORM = {
    "arquitetura", "arquiteturas", "documentos", "memoria", "memorias",
    "memoria de calculo", "revit", "pre-formas", "pre formas", "preformas",
    "plantas", "espacial", "antigo", "antigos", "backup", "backups", "bkp",
    "_g3_backup_lote", "tmp", "temp", "relatorios",
}

_ARQUIVOS_IGNORAR_NORM = {
    "modelo", "rascunho", "metalcheck", "gre", "resest",
    "porlid", "carpil", "cortea", "corteb", "edificio", "resdesdwg",
}


def _norm_sem_acento(txt: str) -> str:
    """Remove acentos e converte para minusculas para comparacao robusta."""
    s = unicodedata.normalize("NFKD", str(txt or "").strip().lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _classificar_desenho(pasta: str, nome: str, sys_id: int, sub_id: int) -> Tuple[str, str, bool]:
    """
    Retorna (categoria, rotulo_tipo, tem_armacao).
    Reconhece tambem desenhos finais salvos em GERAIS (FORMA DO..., ARPA/ARNA, PUN-..., LOCCARGAS...).
    """
    up = nome.upper()
    norm = _norm_sem_acento(nome)
    pasta_norm = _norm_sem_acento(pasta)

    if pasta_norm == "gerais":
        # Detalhes e cortes padrao (sempre sem tabela de ferros)
        if norm.startswith(("det ", "det_", "det-", "corte", "notas", "convencao")):
            return ("Detalhes Gerais", "Detalhes gerais", False)
        # Puncao (PUN-TER-P1, PUN-SUP-P12, PUNCAO...)
        if norm.startswith(("pun-", "pun_", "pun ", "puncao")):
            return ("Puncao", "Armacao de puncao", True)
        # Armacao de lajes salvas em GERAIS (ARPA_..., ARNA_..., ARPA TERREO...)
        if norm.startswith(("arpa", "arna", "arc_", "art_", "arm_laje", "arm laje")):
            return ("Lajes", "Armacao de lajes", True)
        # Formas finais salvas em GERAIS (FORMA DO SUBSOLO..., FORMA DO TIPO 1...)
        if norm.startswith(("forma ", "forma_", "forma-", "for0", "for1", "for2")):
            return ("Formas", "Planta de formas", False)
        # Locacao de cargas / mosaico de blocos
        if "loccarga" in norm or "locacao" in norm or norm.startswith(("mosaico", "cargas")):
            return ("Locacao", "Locacao e cargas", False)
        # Escadas
        if norm.startswith(("escada", "arm_esc", "arm esc")):
            return ("Escadas", "Armacao de escada", True)
        # Vigas / Pilares finais salvos em GERAIS
        if norm.startswith(("viga", "arm_vig", "arm vig")):
            return ("Vigas", "Armacao de vigas", True)
        if norm.startswith(("pilar", "arm_pil", "arm pil")):
            return ("Pilares", "Armacao de pilares", True)
        return ("Detalhes Gerais", "Planta de formas", False)

    if sys_id == 7 or "vigas" in pasta_norm:
        return ("Vigas", "Armacao de vigas", True)
    if sys_id == 8 or pasta_norm == "pilar":
        return ("Pilares", "Armacao de pilares", True)
    if sys_id == 3 or up.startswith(("ARN", "ARP", "ARC", "ART")):
        return ("Lajes", "Armacao de lajes", True)
    if norm.startswith(("pun-", "pun_", "pun ", "puncao")):
        return ("Puncao", "Armacao de puncao", True)
    if sys_id == 9 or "fund" in pasta_norm:
        return ("Fundacoes", "Fundacoes", True)
    if up.startswith("FOR") or (sys_id == 2 and sub_id == 2):
        return ("Formas", "Planta de formas", False)
    return ("Outros", "Desenho", False)


def _eh_dwg_tqs_valido(caminho_dwg: str) -> bool:
    """Verifica rapidamente no disco se o arquivo existe, nao esta vazio e e DWG TQS (AC1006)."""
    try:
        if not os.path.isfile(caminho_dwg):
            return False
        if os.path.getsize(caminho_dwg) < 100:
            return False
        with open(caminho_dwg, "rb") as f:
            hdr = f.read(6)
        # TQS usa formato DWG R10 (AC1006). Arquivos AutoCAD modernos (AC1015..AC1032) ou corrompidos
        # fazem o TQSDwg abrir janela de erro EDITW e falhar.
        return hdr.startswith(b"AC100")
    except Exception:
        return False


def ler_info_dwg(caminho_dwg: str, pasta_edificio: str) -> Optional[DesenhoInfo]:
    """Abre um DWG somente leitura via TQSDwg e extrai limites, escala e metadados."""
    if TQSDwg is None:
        return None

    caminho_real = caminho_dwg if caminho_dwg.lower().endswith(".dwg") else (caminho_dwg + ".DWG")
    if not _eh_dwg_tqs_valido(caminho_real):
        return None

    sem_ext = caminho_real[:-4]
    nome = os.path.basename(sem_ext)
    up = nome.upper()
    norm_nm = _norm_sem_acento(nome)

    # Ignora carimbos, tabelas, pranchas geradas, exportacoes DXF e arquivos internos do TQS
    if up.startswith(("CR", "TB", "PL", "G3_TESTE", "G3_PRANCHA")):
        if not up.startswith("PLANTA"):
            return None
    if norm_nm in _ARQUIVOS_IGNORAR_NORM or up.startswith("GRE0"):
        return None
    if norm_nm.startswith("visualizacao de plantas") or norm_nm.endswith("-dxf"):
        return None

    dwg = TQSDwg.Dwg()
    aberto = False
    try:
        ret = dwg.file.Open(sem_ext)
        if ret != 0:
            return None
        aberto = True

        sys_id = int(dwg.settings.systemId)
        sub_id = int(dwg.settings.subSystemId)

        # Ignora arquivos que ja sao Layouts de Plantas (IEDOUT=1, sub=4)
        if sys_id == TQSDwg.IEDOUT and sub_id == 4:
            return None

        scale = float(dwg.settings.scale)
        if scale <= 0.0:
            scale = 1.0

        xmin, ymin, xmax, ymax = dwg.limits.DwgLimits()
        w_dwg = xmax - xmin
        h_dwg = ymax - ymin

        # Ignora desenhos vazios ou degenerados
        if w_dwg <= 1e-3 or h_dwg <= 1e-3 or w_dwg > 1e8 or h_dwg > 1e8:
            return None

        w_papel = w_dwg / scale
        h_papel = h_dwg / scale

        # Caminho relativo a partir da pasta do edificio -> prefixo "..\" (padrao GERAIS)
        rel_edf = os.path.relpath(sem_ext, pasta_edificio)
        rel_path = "..\\" + rel_edf
        partes_rel = rel_edf.split(os.sep)
        pasta_topo = partes_rel[0] if len(partes_rel) > 1 else "RAIZ"
        pasta_exib = os.path.dirname(rel_edf) or "RAIZ"

        categoria, tipo_txt, tem_arm = _classificar_desenho(pasta_exib, nome, sys_id, sub_id)
        comment = (dwg.settings.comment or "").strip()
        if comment:
            descricao = f"{nome} / {comment} - {pasta_topo}"
        else:
            descricao = f"{nome} / {tipo_txt} - {pasta_topo}"

        return DesenhoInfo(
            caminho_abs=sem_ext,
            rel_path=rel_path,
            pasta=pasta_topo,
            nome=nome,
            descricao=descricao,
            categoria=categoria,
            scale=scale,
            sys_id=sys_id,
            sub_id=sub_id,
            xmin=xmin,
            ymin=ymin,
            w_dwg=w_dwg,
            h_dwg=h_dwg,
            w_papel=w_papel,
            h_papel=h_papel,
            tem_armacao=tem_arm,
        )
    except Exception:
        return None
    finally:
        if aberto:
            try:
                dwg.file.Close()
            except Exception:
                pass


def escanear_edificio(
    pasta_edificio: str,
    pastas_filtro: Optional[List[str]] = None,
    incluir_gerais: bool = True,
) -> List[DesenhoInfo]:
    """Escaneia o edificio e retorna todos os desenhos validos para pranchas."""
    resultados: List[DesenhoInfo] = []
    if not pasta_edificio or not os.path.isdir(pasta_edificio):
        return resultados

    filtro_lower = {p.lower() for p in pastas_filtro} if pastas_filtro else None

    for root, dirs, files in os.walk(pasta_edificio):
        rel_root = os.path.relpath(root, pasta_edificio)
        if rel_root == ".":
            dirs[:] = [
                d for d in sorted(dirs)
                if _norm_sem_acento(d) not in _PASTAS_IGNORAR_NORM
                and not d.startswith(".")
                and (filtro_lower is None or d.lower() in filtro_lower or (incluir_gerais and d.lower() == "gerais"))
            ]
            continue

        profundidade = rel_root.count(os.sep) + 1
        if profundidade >= 2:
            dirs[:] = []
        else:
            dirs[:] = [d for d in sorted(dirs) if _norm_sem_acento(d) not in _PASTAS_IGNORAR_NORM and not d.startswith(".")]

        for fn in sorted(files):
            if not fn.lower().endswith(".dwg"):
                continue
            full = os.path.join(root, fn)
            info = ler_info_dwg(full, pasta_edificio)
            if info is not None:
                resultados.append(info)

    return resultados


# =============================================================================
# 5. Motor de Empacotamento 2D (MaxRects respeitando Carimbo e Tabela)
# =============================================================================

@dataclass
class _Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def x2(self) -> float:
        return self.x + self.w

    @property
    def y2(self) -> float:
        return self.y + self.h


def _intersecta(a: _Rect, b: _Rect, eps: float = 1e-6) -> bool:
    return not (a.x2 <= b.x + eps or b.x2 <= a.x + eps or a.y2 <= b.y + eps or b.y2 <= a.y + eps)


def _contido(a: _Rect, b: _Rect, eps: float = 1e-6) -> bool:
    return (a.x >= b.x - eps and a.y >= b.y - eps and a.x2 <= b.x2 + eps and a.y2 <= b.y2 + eps)


class _EmpacotadorFolha:
    """Empacotador MaxRects 2D para uma unica folha, com reservas de carimbo/tabela."""

    def __init__(
        self,
        formato: FormatoPrancha,
        carimbo_w: float,
        carimbo_h: float,
        tabela_w: float,
        tabela_h: float,
        incluir_tabela: bool = False,
        folga: float = 1.5,
    ):
        self.formato = formato
        self.folga = folga
        self.incluir_tabela = incluir_tabela

        ux0 = formato.margem_esq + folga
        uy0 = formato.margem_inf + folga
        ux1 = formato.largura - formato.margem_dir - folga
        uy1 = formato.altura - formato.margem_sup - folga
        self.area_util = _Rect(ux0, uy0, max(1.0, ux1 - ux0), max(1.0, uy1 - uy0))
        self.livres: List[_Rect] = [self.area_util]
        self.alocados: List[DesenhoAlocado] = []

        # Recorta zona proibida do Carimbo (canto inferior direito)
        car_rect = _Rect(
            formato.largura - carimbo_w - folga,
            0.0,
            carimbo_w + folga,
            carimbo_h + folga,
        )
        self._subtrair_obstaculo(car_rect)

        # Recorta zona proibida da Tabela de Ferros (canto superior direito)
        if incluir_tabela:
            tab_x1 = formato.largura - formato.margem_dir - 0.5
            tab_y1 = formato.altura - formato.margem_sup - 0.5
            tab_rect = _Rect(
                tab_x1 - tabela_w - folga,
                tab_y1 - tabela_h - folga,
                tabela_w + folga + 5.0,
                tabela_h + folga + 5.0,
            )
            self._subtrair_obstaculo(tab_rect)

        self.area_liquida = (
            self.area_util.w * self.area_util.h
            - carimbo_w * carimbo_h
            - (tabela_w * tabela_h if incluir_tabela else 0.0)
        )
        if self.area_liquida <= 1.0:
            self.area_liquida = self.area_util.w * self.area_util.h

    def _subtrair_obstaculo(self, obs: _Rect):
        novos: List[_Rect] = []
        for r in self.livres:
            if not _intersecta(r, obs):
                novos.append(r)
                continue
            if obs.x > r.x + 1e-4:
                novos.append(_Rect(r.x, r.y, obs.x - r.x, r.h))
            if obs.x2 < r.x2 - 1e-4:
                novos.append(_Rect(obs.x2, r.y, r.x2 - obs.x2, r.h))
            if obs.y > r.y + 1e-4:
                novos.append(_Rect(r.x, r.y, r.w, obs.y - r.y))
            if obs.y2 < r.y2 - 1e-4:
                novos.append(_Rect(r.x, obs.y2, r.w, r.y2 - obs.y2))

        filtrados: List[_Rect] = []
        for i, a in enumerate(novos):
            if a.w < 0.5 or a.h < 0.5:
                continue
            redundante = False
            for j, b in enumerate(novos):
                if i != j and _contido(a, b):
                    if _contido(b, a) and i < j:
                        continue
                    redundante = True
                    break
            if not redundante:
                filtrados.append(a)
        self.livres = filtrados

    def tentar_inserir(self, des: DesenhoInfo) -> bool:
        """Tenta encaixar o desenho preferindo topo-esquerda (visual natural de prancha)."""
        w_req = des.w_papel + self.folga
        h_req = des.h_papel + self.folga

        melhor_pos: Optional[Tuple[float, float]] = None
        melhor_score: Optional[Tuple[float, float, float]] = None

        for r in self.livres:
            if des.w_papel <= r.w + 1e-4 and des.h_papel <= r.h + 1e-4:
                px = r.x
                py = r.y2 - des.h_papel
                dist_topo = self.area_util.y2 - r.y2
                sobra = min(r.w - des.w_papel, r.h - des.h_papel)
                score = (round(dist_topo, 2), round(px, 2), round(sobra, 2))
                if melhor_score is None or score < melhor_score:
                    melhor_score = score
                    melhor_pos = (px, py)

        if melhor_pos is None:
            return False

        px, py = melhor_pos
        self.alocados.append(DesenhoAlocado(desenho=des, x=px, y=py))
        ocupado = _Rect(
            px - self.folga * 0.5,
            py - self.folga * 0.5,
            w_req,
            h_req,
        )
        self._subtrair_obstaculo(ocupado)
        return True

    def aproveitamento(self) -> float:
        soma = sum(a.desenho.w_papel * a.desenho.h_papel for a in self.alocados)
        return min(100.0, 100.0 * soma / max(1.0, self.area_liquida))


def _chave_ordem_natural(texto: str):
    """Chave de ordenacao natural: V1 < V2 < V10, 00040001 < 00040002, P1 < P10."""
    partes = re.split(r"(\d+)", str(texto or "").lower())
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in partes)


class _EmpacotadorSequencialFolha:
    """
    Empacotador sequencial em fileiras (esquerda -> direita, topo -> base)
    para manter ordem numerica estrita (V1, V2, V3... / P1, P2, P3...),
    respeitando margens internas, carimbo e tabela de ferros ($TAB).
    """

    def __init__(
        self,
        formato: FormatoPrancha,
        carimbo_w: float,
        carimbo_h: float,
        tabela_w: float,
        tabela_h: float,
        incluir_tabela: bool = False,
        folga: float = 1.5,
    ):
        self.formato = formato
        self.folga = folga
        self.incluir_tabela = incluir_tabela
        self.alocados: List[DesenhoAlocado] = []

        self.x_min = formato.margem_esq + folga
        self.x_max_total = formato.largura - formato.margem_dir - folga
        self.y_topo = formato.altura - formato.margem_sup - folga
        self.y_base = formato.margem_inf + folga

        # Limites das zonas proibidas a direita
        self.car_x_min = formato.largura - carimbo_w - folga
        self.car_y_max = carimbo_h + folga

        tab_x1 = formato.largura - formato.margem_dir - 0.5
        tab_y1 = formato.altura - formato.margem_sup - 0.5
        self.tab_x_min = tab_x1 - tabela_w - folga
        self.tab_y_min = tab_y1 - tabela_h - folga

        # Cursor da fileira atual (inicia no topo esquerdo)
        self.cur_x = self.x_min
        self.cur_y_top = self.y_topo
        self.row_h = 0.0

        self.area_liquida = (
            max(1.0, self.x_max_total - self.x_min) * max(1.0, self.y_topo - self.y_base)
            - carimbo_w * carimbo_h
            - (tabela_w * tabela_h if incluir_tabela else 0.0)
        )
        if self.area_liquida <= 1.0:
            self.area_liquida = max(1.0, formato.largura * formato.altura)

    def _x_max_para_faixa(self, y_inf: float, y_sup: float) -> float:
        lim = self.x_max_total
        if y_inf < self.car_y_max - 1e-4:
            lim = min(lim, self.car_x_min)
        if self.incluir_tabela and y_sup > self.tab_y_min + 1e-4:
            lim = min(lim, self.tab_x_min)
        return lim

    def tentar_inserir(self, des: DesenhoInfo) -> bool:
        w = des.w_papel
        h = des.h_papel

        # 1) Tenta continuar na fileira atual (esquerda -> direita)
        y_inf = self.cur_y_top - h
        if y_inf >= self.y_base - 1e-4:
            x_lim = self._x_max_para_faixa(y_inf, self.cur_y_top)
            if self.cur_x + w <= x_lim + 1e-4:
                self.alocados.append(DesenhoAlocado(desenho=des, x=self.cur_x, y=y_inf))
                self.cur_x += w + self.folga
                if h > self.row_h:
                    self.row_h = h
                return True

        # 2) Se a fileira atual ja tinha desenhos, desce para a proxima fileira
        if self.row_h > 0.0:
            prox_y_top = self.cur_y_top - self.row_h - self.folga
            prox_y_inf = prox_y_top - h
            if prox_y_inf >= self.y_base - 1e-4:
                x_lim = self._x_max_para_faixa(prox_y_inf, prox_y_top)
                if self.x_min + w <= x_lim + 1e-4:
                    self.alocados.append(DesenhoAlocado(desenho=des, x=self.x_min, y=prox_y_inf))
                    self.cur_y_top = prox_y_top
                    self.cur_x = self.x_min + w + self.folga
                    self.row_h = h
                    return True

        return False

    def aproveitamento(self) -> float:
        soma = sum(a.desenho.w_papel * a.desenho.h_papel for a in self.alocados)
        return min(100.0, 100.0 * soma / max(1.0, self.area_liquida))


def resolver_formato_prancha(
    cfg: ConfigPlantasDat,
    nome_formato: str = "A0",
    largura_custom: Optional[float] = None,
    altura_custom: Optional[float] = None,
) -> FormatoPrancha:
    """Resolve o FormatoPrancha: usa formato predefinido ou cria um personalizado (W x H em cm)."""
    if largura_custom is not None and altura_custom is not None:
        w = max(25.0, min(500.0, float(largura_custom)))
        h = max(20.0, min(300.0, float(altura_custom)))
        # Se as dimensoes digitadas coincidirem com um formato predefinido do PLANTAS.DAT, reutiliza-o
        if nome_formato != "Personalizado":
            fmt_pre = cfg.formatos.get(nome_formato)
            if fmt_pre and abs(fmt_pre.largura - w) < 0.05 and abs(fmt_pre.altura - h) < 0.05:
                return fmt_pre
        for fmt_pre in cfg.formatos.values():
            if abs(fmt_pre.largura - w) < 0.05 and abs(fmt_pre.altura - h) < 0.05:
                return fmt_pre
        nm_cust = f"P{int(round(w))}x{int(round(h))}"
        return FormatoPrancha(
            nome=nm_cust,
            largura=w,
            altura=h,
            margem_dir=1.0,
            margem_esq=2.5,
            margem_sup=1.0,
            margem_inf=1.0,
            moldura_dwg="",
        )

    return cfg.formatos.get(nome_formato) or next(iter(cfg.formatos.values()))


def _formatos_ordenados_por_area(cfg: ConfigPlantasDat) -> List[FormatoPrancha]:
    """Retorna os formatos do PLANTAS.DAT ordenados da menor folha para a maior (ex: A1 -> A1L -> A0 -> A0L)."""
    return sorted(cfg.formatos.values(), key=lambda f: (f.largura * f.altura, f.largura))


def _formato_base_g3(cfg: ConfigPlantasDat) -> FormatoPrancha:
    """Formato principal de trabalho da G3 (A0G3 ou A0; fallback para o mais proximo de A0)."""
    for pref in ("A0G3", "A0"):
        if pref in cfg.formatos:
            return cfg.formatos[pref]
    fmts = _formatos_ordenados_por_area(cfg)
    return fmts[len(fmts) // 2] if fmts else FormatoPrancha("A0", 118.9, 84.1)


def reempacotar_uma_prancha(
    desenhos_itens: List[DesenhoInfo],
    formato: FormatoPrancha,
    cfg: ConfigPlantasDat,
    incluir_tabela: bool = False,
    folga: float = 2.0,
    ordenacao: str = "sequencial",
) -> Tuple[List[DesenhoAlocado], float, bool]:
    """
    Tenta empacotar uma lista de desenhos dentro de uma unica folha do formato informado.
    Retorna (alocados, aproveitamento_pct, todos_couberam).
    """
    cls_folha = _EmpacotadorSequencialFolha if ordenacao != "otimizar" else _EmpacotadorFolha
    folha = cls_folha(
        formato=formato,
        carimbo_w=cfg.carimbo_w,
        carimbo_h=cfg.carimbo_h,
        tabela_w=cfg.tabela_w,
        tabela_h=cfg.tabela_h,
        incluir_tabela=incluir_tabela,
        folga=folga,
    )
    todos_ok = True
    for des in desenhos_itens:
        if not folha.tentar_inserir(des):
            todos_ok = False
            px = max(formato.margem_esq + 1.0, (formato.largura - des.w_papel) * 0.5)
            py = max(formato.margem_inf + 1.0, (formato.altura - des.h_papel) * 0.5)
            folha.alocados.append(DesenhoAlocado(desenho=des, x=px, y=py, alerta_excede=True))
    return folha.alocados, folha.aproveitamento(), todos_ok


def empacotar_pranchas(
    desenhos: List[DesenhoInfo],
    cfg: ConfigPlantasDat,
    nome_formato: str = "A0",
    folga: float = 2.0,
    agrupar_por: str = "pasta",     # "pasta", "categoria", "nenhum"
    tabela_em_armacao: bool = True,
    largura_custom: Optional[float] = None,
    altura_custom: Optional[float] = None,
    nao_utilizar: Optional[set] = None,
    ordenacao: str = "sequencial",  # "sequencial" (01->02->03) | "otimizar" (maiores primeiro)
) -> List[PranchaMontada]:
    """
    Distribui desenhos em pranchas respeitando ordem numerica, agrupamento, carimbo,
    tabela, NAO UTILIZAR e modo 'AUTO' (menor folha do PLANTAS.DAT que comporte cada prancha).
    """
    if not desenhos:
        return []

    fmt_padrao = resolver_formato_prancha(
        cfg, nome_formato, largura_custom, altura_custom
    )
    slots_bloqueados = set(nao_utilizar or set())

    grupos: Dict[str, List[DesenhoInfo]] = {}
    for d in desenhos:
        if agrupar_por == "pasta":
            chave = f"{d.pasta} ({d.categoria})"
        elif agrupar_por == "categoria":
            chave = d.categoria
        else:
            chave = "Geral"
        grupos.setdefault(chave, []).append(d)

    ordem_cat = {
        "Locacao": 1, "Formas": 2, "Fundacoes": 3, "Pilares": 4,
        "Vigas": 5, "Lajes": 6, "Puncao": 7, "Escadas": 8,
        "Detalhes Gerais": 9, "Outros": 10,
    }
    chaves_ord = sorted(
        grupos.keys(),
        key=lambda k: (min(ordem_cat.get(d.categoria, 9) for d in grupos[k]), _chave_ordem_natural(k)),
    )

    usar_sequencial = (ordenacao != "otimizar")
    cls_folha = _EmpacotadorSequencialFolha if usar_sequencial else _EmpacotadorFolha

    pranchas_conteudo: List[PranchaMontada] = []
    for chave in chaves_ord:
        itens = grupos[chave]
        if usar_sequencial:
            itens_ord = sorted(itens, key=lambda d: (_chave_ordem_natural(d.pasta), _chave_ordem_natural(d.nome)))
        else:
            itens_ord = sorted(itens, key=lambda d: (d.w_papel * d.h_papel, d.h_papel), reverse=True)
        precisa_tab = tabela_em_armacao and any(d.tem_armacao for d in itens_ord)

        folhas_grupo = []
        for des in itens_ord:
            encaixou = False
            if usar_sequencial:
                if folhas_grupo and folhas_grupo[-1].tentar_inserir(des):
                    encaixou = True
            else:
                for folha in folhas_grupo:
                    if folha.tentar_inserir(des):
                        encaixou = True
                        break

            if not encaixou:
                nova = cls_folha(
                    formato=fmt_padrao,
                    carimbo_w=cfg.carimbo_w,
                    carimbo_h=cfg.carimbo_h,
                    tabela_w=cfg.tabela_w,
                    tabela_h=cfg.tabela_h,
                    incluir_tabela=precisa_tab,
                    folga=folga,
                )
                if not nova.tentar_inserir(des):
                    px = max(fmt_padrao.margem_esq + 1.0, (fmt_padrao.largura - des.w_papel) * 0.5)
                    py = max(fmt_padrao.margem_inf + 1.0, (fmt_padrao.altura - des.h_papel) * 0.5)
                    nova.alocados.append(DesenhoAlocado(desenho=des, x=px, y=py, alerta_excede=True))
                folhas_grupo.append(nova)

        for folha in folhas_grupo:
            pranchas_conteudo.append(
                PranchaMontada(
                    numero=0,
                    formato=folha.formato,
                    grupo=chave,
                    incluir_tabela=folha.incluir_tabela,
                    desenhos=folha.alocados,
                    aproveitamento_pct=folha.aproveitamento(),
                )
            )

    # Intercala pranchas marcadas como "NAO UTILIZAR" mantendo numeracao continua PL1, PL2, ...
    pranchas_out: List[PranchaMontada] = []
    idx_c = 0
    max_bloq = max(slots_bloqueados) if slots_bloqueados else 0
    slot = 1
    while idx_c < len(pranchas_conteudo) or slot <= max_bloq:
        if slot in slots_bloqueados:
            pranchas_out.append(
                PranchaMontada(
                    numero=slot,
                    formato=fmt_padrao,
                    grupo="NAO UTILIZAR",
                    incluir_tabela=False,
                    desenhos=[],
                    aproveitamento_pct=0.0,
                    nao_utilizar=True,
                    texto_central="N\u00c3O UTILIZAR",
                )
            )
        elif idx_c < len(pranchas_conteudo):
            pr = pranchas_conteudo[idx_c]
            pr.numero = slot
            pranchas_out.append(pr)
            idx_c += 1
        else:
            pranchas_out.append(
                PranchaMontada(
                    numero=slot,
                    formato=fmt_padrao,
                    grupo="Vazia",
                    incluir_tabela=False,
                    desenhos=[],
                    aproveitamento_pct=0.0,
                )
            )
        slot += 1

    return pranchas_out


# =============================================================================
# 6. Gerador de Layout .DWG 100% Nativo do Editor de Plantas (EAGEDP)
# =============================================================================

def _desenhar_retangulo_poly(dwg, x0: float, y0: float, x1: float, y1: float):
    dwg.draw.PolyStart()
    dwg.draw.PolyEnterPoint(x0, y0)
    dwg.draw.PolyEnterPoint(x1, y0)
    dwg.draw.PolyEnterPoint(x1, y1)
    dwg.draw.PolyEnterPoint(x0, y1)
    dwg.draw.PolyEnterPoint(x0, y0)
    dwg.draw.Polyline()


def _definir_bloco_formato(dwg, fmt: FormatoPrancha, car_w: float, car_h: float):
    bname = "$" + fmt.nome
    if dwg.blockstable.IsDefined(bname):
        return bname

    dwg.draw.BlockOpen(bname, 0.0, 0.0)
    dwg.draw.level = 0
    dwg.draw.color = 7
    dwg.draw.style = 0

    _desenhar_retangulo_poly(dwg, 0.0, 0.0, fmt.largura, fmt.altura)
    _desenhar_retangulo_poly(
        dwg,
        fmt.margem_esq,
        fmt.margem_inf,
        fmt.largura - fmt.margem_dir,
        fmt.altura - fmt.margem_sup,
    )
    _desenhar_retangulo_poly(
        dwg,
        fmt.largura - car_w,
        0.0,
        fmt.largura,
        car_h,
    )
    dwg.draw.BlockClose()
    return bname


def _definir_bloco_tabela(dwg, tab_w: float, tab_h: float):
    bname = "$TAB"
    if dwg.blockstable.IsDefined(bname):
        return bname

    dwg.draw.BlockOpen(bname, 0.0, 0.0)
    dwg.draw.level = 0
    dwg.draw.color = 7
    dwg.draw.style = 0
    _desenhar_retangulo_poly(dwg, -tab_w, -tab_h, 0.0, 0.0)
    dwg.draw.Text(-tab_w + 1.0, -tab_h + 1.0, 1.0, 0.0, "TABELA")
    dwg.draw.BlockClose()
    return bname


def _definir_bloco_xref(dwg, idx: int, des: DesenhoInfo) -> str:
    """Cria bloco $XREFnnnn identico ao padrao nativo do EAGEDP."""
    bname = f"$XREF{idx:04d}"
    dwg.draw.BlockOpen(bname, 0.0, 0.0)

    dwg.draw.level = 1
    dwg.draw.color = 7
    dwg.draw.style = 0

    linha_num = (
        f"{des.scale:20.4f}"
        f"{des.sys_id:5d}"
        f"{des.sub_id:5d}"
        f"{des.w_dwg:20.2f}"
        f"{des.h_dwg:20.2f}"
        f"{des.xmin:20.2f}"
        f"{des.ymin:20.2f}"
    )
    linha_jan = f"{0.0:20.2f}{0.0:20.2f}{0.0:20.2f}{0.0:20.2f}"

    dwg.draw.Text(0.0, 7.5, 0.6, 0.0, "TQSWA0")
    dwg.draw.Text(0.0, 1.5, 0.6, 0.0, linha_num)
    dwg.draw.Text(0.0, 3.0, 0.6, 0.0, _safe_latin1(des.rel_path))
    dwg.draw.Text(0.0, 4.5, 0.6, 0.0, linha_jan)
    dwg.draw.Text(0.0, 6.0, 0.6, 0.0, _safe_latin1(des.descricao))
    dwg.draw.Text(0.0, 0.0, 0.6, 0.0, _safe_latin1(des.pasta))

    dwg.draw.level = 0
    dwg.draw.color = 7
    dwg.draw.style = 0
    _desenhar_retangulo_poly(dwg, 0.0, 0.0, des.w_dwg, des.h_dwg)

    h_txt = 0.22 * des.scale
    desc_safe = _safe_latin1(des.descricao)
    max_h_larg = (des.w_dwg * 0.90) / max(1, len(desc_safe) * 0.85)
    max_h_alt = des.h_dwg * 0.12
    h_txt = max(0.05 * des.scale, min(h_txt, max_h_larg, max_h_alt))
    dwg.draw.Text(h_txt * 0.5, h_txt * 1.5, h_txt, 0.0, desc_safe)

    dwg.draw.BlockClose()
    return bname


def gerar_layout_dwg(
    caminho_saida: str,
    pranchas: List[PranchaMontada],
    cfg: ConfigPlantasDat,
    cols_grade: int = 10,
    linhas_grade: int = 10,
    cell_w_min: float = 160.0,
    cell_h_min: float = 100.0,
) -> str:
    """
    Gera o arquivo Layout .DWG (EAGEDP) no padrao de grade fixa da G3 Engenharia:
      - Grade padrao 10x10 celulas de 160 x 100 cm (expande automaticamente se
        a folha personalizada ultrapassar 155 x 85 cm ou houver mais de 100 pranchas).
      - Pranchas marcadas como NAO UTILIZAR recebem moldura + PLn + texto centralizado
        'NAO UTILIZAR' no nivel 221 (altura 7.0 cm), identico ao padrao manual da G3.
    """
    if not pranchas:
        raise ValueError("Nenhuma prancha para gerar.")
    if TQSDwg is None:
        raise RuntimeError("Modulo TQS.TQSDwg nao disponivel.")

    sem_ext = caminho_saida[:-4] if caminho_saida.lower().endswith(".dwg") else caminho_saida

    dwg = TQSDwg.Dwg()
    dwg.file.New()
    dwg.settings.systemId = TQSDwg.IEDOUT
    dwg.settings.subSystemId = 4
    dwg.settings.scale = 1.0
    dwg.file.LoadColors()

    dwg.levelstable.TurnOn(0, 1)
    dwg.levelstable.TurnOn(1, 0)
    dwg.levelstable.TurnOn(221, 1)
    dwg.levelstable.SetColor(221, 7)

    max_w = max(p.formato.largura for p in pranchas)
    max_h = max(p.formato.altura for p in pranchas)
    cell_w = max(cell_w_min, max_w + 5.0)
    cell_h = max(cell_h_min, max_h + 15.0)

    cols = max(1, int(cols_grade))
    rows_nec = int(math.ceil(len(pranchas) / float(cols)))
    rows = max(max(1, int(linhas_grade)), rows_nec)

    for p in pranchas:
        _definir_bloco_formato(dwg, p.formato, cfg.carimbo_w, cfg.carimbo_h)
        if p.incluir_tabela and not p.nao_utilizar:
            _definir_bloco_tabela(dwg, cfg.tabela_w, cfg.tabela_h)

    xref_map: Dict[Tuple[int, int], str] = {}
    xref_seq = 1
    for pi, p in enumerate(pranchas):
        if p.nao_utilizar:
            continue
        for di, aloc in enumerate(p.desenhos):
            bname = _definir_bloco_xref(dwg, xref_seq, aloc.desenho)
            xref_map[(pi, di)] = bname
            xref_seq += 1

    # Grade completa (cols x rows celulas de 160x100 cm, nivel 0, cor 7)
    dwg.draw.level = 0
    dwg.draw.color = 7
    dwg.draw.style = 0

    x_min_g = 0.0
    x_max_g = cols * cell_w
    y_top_g = cell_h
    y_bot_g = -(rows - 1) * cell_h

    for c in range(cols + 1):
        xg = c * cell_w
        dwg.draw.Line(xg, y_top_g, xg, y_bot_g)
    for r in range(rows + 1):
        yg = cell_h - r * cell_h
        dwg.draw.Line(x_max_g, yg, x_min_g, yg)

    for pi, p in enumerate(pranchas):
        c = pi % cols
        r = pi // cols
        ox = c * cell_w
        oy = -r * cell_h

        fmt = p.formato
        bname_fmt = "$" + fmt.nome

        dwg.draw.level = 0
        dwg.draw.color = 7
        dwg.draw.style = 0

        dwg.draw.BlockInsert(bname_fmt, ox, oy, 1.0, 1.0, 0.0)
        dwg.draw.Text(ox + fmt.largura - 9.0, oy + 3.0, 2.0, 0.0, f"PL{p.numero}")

        if p.nao_utilizar or p.texto_central:
            txt_c = _safe_latin1(p.texto_central or "N\u00c3O UTILIZAR")
            h_nu = min(7.0, fmt.largura * 0.06, fmt.altura * 0.12)
            larg_est = len(txt_c) * h_nu * 0.85
            if larg_est > (fmt.largura - fmt.margem_esq - fmt.margem_dir - 4.0):
                h_nu = (fmt.largura - fmt.margem_esq - fmt.margem_dir - 4.0) / max(1.0, len(txt_c) * 0.85)
                larg_est = len(txt_c) * h_nu * 0.85
            tx_c = ox + max(fmt.margem_esq + 2.0, (fmt.largura - larg_est) * 0.5)
            ty_c = oy + (fmt.altura - h_nu) * 0.5
            dwg.draw.level = 221
            dwg.draw.color = 7
            dwg.draw.style = 0
            dwg.draw.Text(tx_c, ty_c, h_nu, 0.0, txt_c)
            dwg.draw.level = 0
            continue

        if p.incluir_tabela:
            tx = ox + fmt.largura - fmt.margem_dir - 0.5
            ty = oy + fmt.altura - fmt.margem_sup - 0.5
            dwg.draw.BlockInsert("$TAB", tx, ty, 1.0, 1.0, 0.0)

        for di, aloc in enumerate(p.desenhos):
            bname_xref = xref_map[(pi, di)]
            sc_inv = 1.0 / aloc.desenho.scale
            dwg.draw.BlockInsert(bname_xref, ox + aloc.x, oy + aloc.y, sc_inv, sc_inv, 0.0)

    ret = dwg.file.SaveAs(sem_ext)
    dwg.file.Close()
    arq_dwg = sem_ext + ".DWG"
    if (ret not in (None, 0)) or not os.path.isfile(arq_dwg):
        raise RuntimeError(f"Erro ao salvar layout DWG (codigo {ret}): {arq_dwg}")
    return arq_dwg


# =============================================================================
# 7. Interface Grafica G3 (Processo pythonw.exe Isolado + Preview da Grade)
# =============================================================================

def _executar_dialogo_montar_tk(pasta_inicial: str = "") -> Optional[dict]:
    """Abre dialogo visual G3 para selecionar desenhos, configurar e visualizar a grade."""
    import tkinter as tk
    from tkinter import filedialog, ttk

    # Paleta G3 (Azul Claro & Branco)
    C_BG_TOP = "#e6f2ff"
    C_WHITE = "#ffffff"
    C_CARD = "#f8fbff"
    C_CARD_HOVER = "#eef6ff"
    C_CARD_SEL = "#e6f1ff"
    C_BORDER = "#cfe4fc"
    C_BORDER_SEL = "#3b82f6"
    C_ACCENT = "#2563eb"
    C_ACCENT_DARK = "#1d4ed8"
    C_TEXT = "#0f172a"
    C_MUTED = "#475569"
    C_SUBTLE = "#64748b"
    C_CANVAS_BG = "#0b1220"

    root = tk.Tk()
    root.title("G3 Plugins - Montar Prancha (Editor de Plantas)")
    root.configure(bg=C_WHITE)
    root.minsize(920, 620)

    resultado = {"dados": None}
    estado = {
        "raiz": "",
        "cfg": ConfigPlantasDat(),
        "desenhos": [],
        "sel": {},              # caminho_abs -> bool
        "cards": {},            # caminho_abs -> dict de widgets
        "pranchas": [],
        "modo_ferramenta": "mover",   # "mover" | "nao_utilizar"
        "painel_personalizar": False,
        "editado_manual": False,
        # Camera interativa do preview (zoom centrado no mouse + pan)
        "zoom": 1.0,
        "pan_x": 0.0,
        "pan_y": 0.0,
        "view_meta": None,      # (cols, rows, cell_w, cell_h, tot_w, tot_h, sc, ox0, oy0)
        "cell_hitboxes": [],    # (x1, y1, x2, y2, slot_num)
        "des_hitboxes": [],     # (x1, y1, x2, y2, pr_idx, aloc_idx)
        "drag": None,           # estado do arraste atual (pan ou desenho)
        "sel_des": None,        # (pr_idx, aloc_idx) destacado no preview
        # Estado do menu esquerdo (filtro visual, busca e grupos colapsaveis)
        "filtro_cat": "Todos",  # "Todos" | "Formas" | "Vigas" | "Pilares" | "Lajes" | "Puncao" | "Gerais" | "Marcados"
        "grupos_abertos": {},   # chave_grupo -> bool
        "grupos_widgets": {},   # chave_grupo -> dict de widgets do cabecalho/container
        "chips_widgets": {},    # nome_chip -> Button
    }

    var_busca = tk.StringVar(value="")
    var_nome = tk.StringVar(value="G3_PRANCHAS")
    var_formato = tk.StringVar(value="A0")
    var_largura = tk.StringVar(value="118.9")
    var_altura = tk.StringVar(value="84.1")
    var_agrupar = tk.StringVar(value="Pasta e Disciplina")
    var_ordem = tk.StringVar(value="Sequencial (01, 02...)")
    var_folga = tk.StringVar(value="2.0")
    var_cols = tk.StringVar(value="10")
    var_linhas = tk.StringVar(value="10")
    var_nao_utilizar = tk.StringVar(value="")
    var_tabela = tk.BooleanVar(value=True)

    _MAPA_AGRUPAR = {
        "Pasta e Disciplina": "pasta",
        "Disciplina": "categoria",
        "Otimizar tudo junto": "nenhum",
    }
    _MAPA_ORDEM = {
        "Sequencial (01, 02...)": "sequencial",
        "Otimizar espaco": "otimizar",
    }

    # --- CABECALHO ---
    hdr = tk.Frame(root, bg=C_BG_TOP, padx=18, pady=12)
    hdr.pack(fill="x")
    tk.Frame(root, bg=C_BORDER, height=1).pack(fill="x")

    hdr_l = tk.Frame(hdr, bg=C_BG_TOP)
    hdr_l.pack(side="left", fill="x", expand=True)

    tk.Label(
        hdr_l, text="Montar Prancha  (Editor de Plantas)",
        bg=C_BG_TOP, fg=C_TEXT, font=("Segoe UI", 12, "bold"), anchor="w"
    ).pack(fill="x")

    lbl_edf = tk.Label(
        hdr_l, text="Carregando edificio...",
        bg=C_BG_TOP, fg=C_ACCENT, font=("Segoe UI", 8), anchor="w"
    )
    lbl_edf.pack(fill="x", pady=(2, 0))

    btn_trocar = tk.Button(
        hdr, text="Trocar Edificio...",
        bg=C_WHITE, fg=C_ACCENT, activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
        relief="flat", bd=0, padx=12, pady=6, font=("Segoe UI", 9, "bold"),
        cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_trocar.pack(side="right")

    # --- RODAPE (fixo embaixo) ---
    foot = tk.Frame(root, bg=C_BG_TOP, padx=18, pady=10)
    foot.pack(side="bottom", fill="x")
    tk.Frame(root, bg=C_BORDER, height=1).pack(side="bottom", fill="x")

    lbl_dest = tk.Label(
        foot, text="", bg=C_BG_TOP, fg=C_MUTED, font=("Segoe UI", 8), anchor="w"
    )
    lbl_dest.pack(side="left", fill="x", expand=True)

    btn_gerar = tk.Button(
        foot, text="Gerar Pranchas (.DWG)",
        bg="#cbd5e1", fg="#f8fafc", activebackground=C_ACCENT_DARK, activeforeground=C_WHITE,
        relief="flat", bd=0, padx=18, pady=7, font=("Segoe UI", 9, "bold"),
        cursor="hand2", state="disabled"
    )
    btn_gerar.pack(side="right")

    btn_cancel = tk.Button(
        foot, text="Cancelar",
        bg=C_WHITE, fg=C_MUTED, activebackground=C_CARD_HOVER, activeforeground=C_TEXT,
        relief="flat", bd=0, padx=14, pady=7, font=("Segoe UI", 9),
        cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_cancel.pack(side="right", padx=(0, 8))

    # --- CORPO EM 2 COLUNAS ---
    body = tk.Frame(root, bg=C_WHITE, padx=16, pady=12)
    body.pack(fill="both", expand=True)

    # Coluna Esquerda: Navegador de Desenhos (Busca + Chips de Filtro + Arvore Colapsavel)
    col_esq = tk.Frame(body, bg=C_CARD, highlightthickness=1, highlightbackground=C_BORDER, width=385)
    col_esq.pack(side="left", fill="both", padx=(0, 12))
    col_esq.pack_propagate(False)

    # Cabecalho da lista com contador vivo
    esq_top = tk.Frame(col_esq, bg=C_CARD, padx=10, pady=8)
    esq_top.pack(fill="x")

    lbl_lista_tit = tk.Label(
        esq_top, text="DESENHOS DO EDIFICIO",
        bg=C_CARD, fg=C_SUBTLE, font=("Segoe UI", 8, "bold"), anchor="w"
    )
    lbl_lista_tit.pack(side="left")

    lbl_sel_badge = tk.Label(
        esq_top, text="0 / 0 sel.",
        bg="#dbeafe", fg=C_ACCENT_DARK, font=("Segoe UI", 8, "bold"),
        padx=7, pady=1
    )
    lbl_sel_badge.pack(side="right")

    # Barra de busca instantanea
    busca_wrap = tk.Frame(
        col_esq, bg=C_WHITE, padx=6, pady=3,
        highlightthickness=1, highlightbackground=C_BORDER
    )
    busca_wrap.pack(fill="x", padx=10, pady=(0, 6))

    tk.Label(busca_wrap, text="Buscar:", bg=C_WHITE, fg=C_SUBTLE, font=("Segoe UI", 8)).pack(side="left", padx=(2, 4))
    ent_busca = tk.Entry(
        busca_wrap, textvariable=var_busca, bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9), relief="flat", bd=0
    )
    ent_busca.pack(side="left", fill="x", expand=True, ipady=2)

    btn_limpar_busca = tk.Button(
        busca_wrap, text="✕",
        bg=C_WHITE, fg=C_SUBTLE, activebackground=C_CARD_HOVER, activeforeground=C_TEXT,
        relief="flat", bd=0, padx=4, pady=0, font=("Segoe UI", 8, "bold"), cursor="hand2"
    )
    btn_limpar_busca.pack(side="right")

    # Chips de filtro visual (NAO apagam selecao de outras disciplinas!)
    filtros_f = tk.Frame(col_esq, bg=C_CARD, padx=10, pady=2)
    filtros_f.pack(fill="x")

    def _criar_chip_filtro(parent, chave, rotulo):
        b = tk.Button(
            parent, text=rotulo,
            bg=C_WHITE, fg=C_MUTED, activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
            relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )
        b.pack(side="left", padx=(0, 4), pady=2)
        estado["chips_widgets"][chave] = b
        return b

    filtros_row1 = tk.Frame(filtros_f, bg=C_CARD)
    filtros_row1.pack(fill="x")
    filtros_row2 = tk.Frame(filtros_f, bg=C_CARD)
    filtros_row2.pack(fill="x")

    # Barra de acoes rapidas sobre os itens visiveis
    acoes_esq = tk.Frame(col_esq, bg="#eef6ff", padx=10, pady=5)
    acoes_esq.pack(fill="x", pady=(4, 0))

    btn_marcar_vis = tk.Button(
        acoes_esq, text="✓ Marcar visiveis",
        bg=C_WHITE, fg=C_ACCENT, activebackground=C_CARD_SEL, activeforeground=C_ACCENT_DARK,
        relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8, "bold"),
        cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_marcar_vis.pack(side="left", padx=(0, 4))

    btn_desmarcar_vis = tk.Button(
        acoes_esq, text="✕ Limpar visiveis",
        bg=C_WHITE, fg=C_MUTED, activebackground="#fee2e2", activeforeground="#b91c1c",
        relief="flat", bd=0, padx=7, pady=2, font=("Segoe UI", 8),
        cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_desmarcar_vis.pack(side="left")

    btn_expand_all = tk.Button(
        acoes_esq, text="▾ Abrir todos",
        bg="#eef6ff", fg=C_ACCENT, activebackground=C_CARD_SEL, activeforeground=C_ACCENT_DARK,
        relief="flat", bd=0, padx=6, pady=2, font=("Segoe UI", 8, "bold"),
        cursor="hand2"
    )
    btn_expand_all.pack(side="right")

    tk.Frame(col_esq, bg=C_BORDER, height=1).pack(fill="x")

    # Area rolavel de grupos colapsaveis
    list_wrap = tk.Frame(col_esq, bg=C_CARD)
    list_wrap.pack(fill="both", expand=True)

    list_cv = tk.Canvas(list_wrap, bg=C_CARD, highlightthickness=0, bd=0)
    list_sb = tk.Scrollbar(list_wrap, orient="vertical", command=list_cv.yview)
    list_inner = tk.Frame(list_cv, bg=C_CARD, padx=8, pady=6)

    list_win = list_cv.create_window((0, 0), window=list_inner, anchor="nw")
    list_cv.configure(yscrollcommand=list_sb.set)
    list_sb.pack(side="right", fill="y")
    list_cv.pack(side="left", fill="both", expand=True)

    list_inner.bind("<Configure>", lambda e: list_cv.configure(scrollregion=list_cv.bbox("all")))
    list_cv.bind("<Configure>", lambda e: list_cv.itemconfigure(list_win, width=e.width))

    def _on_mousewheel(ev):
        list_cv.yview_scroll(int(-1 * (ev.delta / 120)), "units")

    list_cv.bind("<Enter>", lambda e: list_cv.bind_all("<MouseWheel>", _on_mousewheel))
    list_cv.bind("<Leave>", lambda e: list_cv.unbind_all("<MouseWheel>"))

    # Coluna Direita: Configuracoes + Preview da Grade
    col_dir = tk.Frame(body, bg=C_WHITE)
    col_dir.pack(side="left", fill="both", expand=True)

    # Card de Configuracoes (limpo com Progressive Disclosure)
    cfg_card = tk.Frame(col_dir, bg=C_CARD, padx=14, pady=10, highlightthickness=1, highlightbackground=C_BORDER)
    cfg_card.pack(fill="x", pady=(0, 10))

    cfg_top = tk.Frame(cfg_card, bg=C_CARD)
    cfg_top.pack(fill="x", pady=(0, 8))

    tk.Label(
        cfg_top, text="CONFIGURACAO DA PRANCHA",
        bg=C_CARD, fg=C_SUBTLE, font=("Segoe UI", 8, "bold"), anchor="w"
    ).pack(side="left")

    lbl_cfg_info = tk.Label(
        cfg_top, text="A0  |  118.9 x 84.1 cm  |  Grade 10x10",
        bg=C_CARD, fg=C_ACCENT, font=("Segoe UI", 8), anchor="e"
    )
    lbl_cfg_info.pack(side="right")

    grid_cfg = tk.Frame(cfg_card, bg=C_CARD)
    grid_cfg.pack(fill="x")

    # Linha principal limpa: Nome | Formato + Botao Personalizar | Agrupar por
    tk.Label(grid_cfg, text="Nome do layout (em GERAIS):", bg=C_CARD, fg=C_MUTED, font=("Segoe UI", 8)).grid(row=0, column=0, sticky="w", padx=(0, 10))
    tk.Label(grid_cfg, text="Formato da folha:", bg=C_CARD, fg=C_MUTED, font=("Segoe UI", 8)).grid(row=0, column=1, columnspan=2, sticky="w", padx=(0, 10))
    tk.Label(grid_cfg, text="Agrupar por:", bg=C_CARD, fg=C_MUTED, font=("Segoe UI", 8)).grid(row=0, column=3, sticky="w")

    ent_nome = tk.Entry(
        grid_cfg, textvariable=var_nome, bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9, "bold"), relief="flat", highlightthickness=1, highlightbackground=C_BORDER
    )
    ent_nome.grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=(2, 6), ipady=4)

    cb_formato = ttk.Combobox(grid_cfg, textvariable=var_formato, state="readonly", font=("Segoe UI", 9), width=13)
    cb_formato.grid(row=1, column=1, sticky="ew", padx=(0, 6), pady=(2, 6))

    btn_personalizar = tk.Button(
        grid_cfg, text="Personalizar",
        bg=C_WHITE, fg=C_ACCENT, activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
        relief="flat", bd=0, padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_personalizar.grid(row=1, column=2, sticky="ew", padx=(0, 10), pady=(2, 6))

    cb_agrupar = ttk.Combobox(
        grid_cfg, textvariable=var_agrupar, state="readonly",
        values=list(_MAPA_AGRUPAR.keys()), font=("Segoe UI", 9), width=17
    )
    cb_agrupar.grid(row=1, column=3, sticky="ew", pady=(2, 6))

    grid_cfg.columnconfigure(0, weight=3)
    grid_cfg.columnconfigure(1, weight=2)
    grid_cfg.columnconfigure(2, weight=0)
    grid_cfg.columnconfigure(3, weight=2)

    # Sub-painel PERSONALIZAR (OCULTO por padrao — so aparece ao clicar em Personalizar ou escolher Personalizado)
    painel_pers = tk.Frame(
        cfg_card, bg="#eef6ff", padx=10, pady=8,
        highlightthickness=1, highlightbackground="#bfdbfe"
    )
    tk.Label(painel_pers, text="Largura (cm):", bg="#eef6ff", fg=C_MUTED, font=("Segoe UI", 8)).pack(side="left")
    ent_larg = tk.Entry(
        painel_pers, textvariable=var_largura, width=7, bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9, "bold"), relief="flat", highlightthickness=1, highlightbackground=C_BORDER_SEL, justify="center"
    )
    ent_larg.pack(side="left", padx=(4, 10), ipady=2)

    tk.Label(painel_pers, text="Altura (cm):", bg="#eef6ff", fg=C_MUTED, font=("Segoe UI", 8)).pack(side="left")
    ent_alt = tk.Entry(
        painel_pers, textvariable=var_altura, width=7, bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9, "bold"), relief="flat", highlightthickness=1, highlightbackground=C_BORDER_SEL, justify="center"
    )
    ent_alt.pack(side="left", padx=(4, 14), ipady=2)

    tk.Label(painel_pers, text="Folga (cm):", bg="#eef6ff", fg=C_MUTED, font=("Segoe UI", 8)).pack(side="left")
    ent_folga = tk.Entry(
        painel_pers, textvariable=var_folga, width=5, bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9), relief="flat", highlightthickness=1, highlightbackground=C_BORDER, justify="center"
    )
    ent_folga.pack(side="left", padx=(4, 14), ipady=2)

    tk.Label(painel_pers, text="Grade:", bg="#eef6ff", fg=C_MUTED, font=("Segoe UI", 8)).pack(side="left")
    ent_cols = tk.Entry(
        painel_pers, textvariable=var_cols, width=3, bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9, "bold"), relief="flat", highlightthickness=1, highlightbackground=C_BORDER, justify="center"
    )
    ent_cols.pack(side="left", padx=(4, 2), ipady=2)
    tk.Label(painel_pers, text="x", bg="#eef6ff", fg=C_SUBTLE, font=("Segoe UI", 8, "bold")).pack(side="left")
    ent_linhas = tk.Entry(
        painel_pers, textvariable=var_linhas, width=3, bg=C_WHITE, fg=C_TEXT,
        font=("Segoe UI", 9, "bold"), relief="flat", highlightthickness=1, highlightbackground=C_BORDER, justify="center"
    )
    ent_linhas.pack(side="left", padx=(2, 0), ipady=2)

    # Linha inferior discreta do card de config
    row_opt = tk.Frame(cfg_card, bg=C_CARD)
    row_opt.pack(fill="x", pady=(2, 0))

    chk_tab = tk.Checkbutton(
        row_opt, text="Reservar Tabela de Ferros ($TAB) em pranchas de armacao",
        variable=var_tabela, bg=C_CARD, fg=C_TEXT, activebackground=C_CARD,
        selectcolor=C_WHITE, font=("Segoe UI", 8), cursor="hand2"
    )
    chk_tab.pack(side="left")

    cb_ordem = ttk.Combobox(
        row_opt, textvariable=var_ordem, state="readonly",
        values=list(_MAPA_ORDEM.keys()), font=("Segoe UI", 8), width=20
    )
    cb_ordem.pack(side="right")
    tk.Label(row_opt, text="Ordem:", bg=C_CARD, fg=C_MUTED, font=("Segoe UI", 8)).pack(side="right", padx=(8, 4))

    # Card de Preview Interativo da Grade
    prev_card = tk.Frame(col_dir, bg=C_CARD, highlightthickness=1, highlightbackground=C_BORDER)
    prev_card.pack(fill="both", expand=True)

    # Toolbar do Preview (Ferramentas a esquerda | Zoom e Acoes a direita)
    prev_tb = tk.Frame(prev_card, bg=C_CARD, padx=10, pady=7)
    prev_tb.pack(fill="x")

    # Grupo de ferramentas (Segmented Toggle)
    tool_grp = tk.Frame(prev_tb, bg=C_CARD)
    tool_grp.pack(side="left")

    btn_modo_mover = tk.Button(
        tool_grp, text="✥ Mover",
        bg=C_ACCENT, fg=C_WHITE, activebackground=C_ACCENT_DARK, activeforeground=C_WHITE,
        relief="flat", bd=0, padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        cursor="hand2", highlightthickness=1, highlightbackground=C_ACCENT
    )
    btn_modo_mover.pack(side="left", padx=(0, 6))

    btn_modo_nu = tk.Button(
        tool_grp, text="⊘ Nao Utilizar",
        bg=C_WHITE, fg="#b91c1c", activebackground="#fee2e2", activeforeground="#991b1b",
        relief="flat", bd=0, padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        cursor="hand2", highlightthickness=1, highlightbackground="#fca5a5"
    )
    btn_modo_nu.pack(side="left", padx=(0, 8))

    lbl_resumo = tk.Label(
        prev_tb, text="Selecione desenhos a esquerda",
        bg=C_CARD, fg=C_SUBTLE, font=("Segoe UI", 8), anchor="w"
    )
    lbl_resumo.pack(side="left", padx=(4, 8))

    # Controles de Zoom e Reorganizar a direita
    zoom_grp = tk.Frame(prev_tb, bg=C_CARD)
    zoom_grp.pack(side="right")

    def _criar_btn_tb(parent, txt, cmd, padx=7):
        b = tk.Button(
            parent, text=txt, command=cmd,
            bg=C_WHITE, fg=C_TEXT, activebackground=C_CARD_HOVER, activeforeground=C_ACCENT,
            relief="flat", bd=0, padx=padx, pady=3, font=("Segoe UI", 8, "bold"),
            cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
        )
        b.pack(side="left", padx=(3, 0))
        return b

    # Sub-barra de NAO UTILIZAR (OCULTA ate o usuario apertar o botao "Nao Utilizar"!)
    barra_nu = tk.Frame(prev_card, bg="#fef2f2", padx=10, pady=5, highlightthickness=1, highlightbackground="#fecaca")
    tk.Label(
        barra_nu, text="Modo NAO UTILIZAR ativo — clique em qualquer celula abaixo ou digite os numeros:",
        bg="#fef2f2", fg="#991b1b", font=("Segoe UI", 8, "bold")
    ).pack(side="left")
    ent_nao_util = tk.Entry(
        barra_nu, textvariable=var_nao_utilizar, width=14, bg=C_WHITE, fg="#991b1b",
        font=("Segoe UI", 8, "bold"), relief="flat", highlightthickness=1, highlightbackground="#f87171"
    )
    ent_nao_util.pack(side="left", padx=(8, 6), ipady=2)
    btn_limpar_nu = tk.Button(
        barra_nu, text="Limpar",
        bg=C_WHITE, fg="#b91c1c", activebackground="#fee2e2", activeforeground="#7f1d1d",
        relief="flat", bd=0, padx=8, pady=2, font=("Segoe UI", 8, "bold"),
        cursor="hand2", highlightthickness=1, highlightbackground="#fca5a5"
    )
    btn_limpar_nu.pack(side="left")

    # Canvas CAD escuro
    cv_prev = tk.Canvas(prev_card, bg=C_CANVAS_BG, highlightthickness=0, bd=0, cursor="fleur")
    cv_prev.pack(fill="both", expand=True, padx=8, pady=(0, 4))

    # Rodape discreto do preview (dica + info do desenho sob o cursor)
    lbl_prev_status = tk.Label(
        prev_card,
        text="Scroll = Zoom no cursor  |  Arraste um desenho para mover  |  Arraste o fundo (ou botao direito) para mover a tela",
        bg=C_CARD, fg=C_SUBTLE, font=("Segoe UI", 7), anchor="w", padx=10, pady=4
    )
    lbl_prev_status.pack(fill="x")

    # --- LOGICA DE ATUALIZACAO E PREVIEW ---
    def _ler_float_seguro(s, default, minimo=0.2, maximo=20.0):
        try:
            v = float(str(s).replace(",", ".").strip())
            return max(minimo, min(maximo, v))
        except Exception:
            return default

    def _ler_dimensoes_atuais():
        cfg = estado["cfg"]
        fmt_ref = cfg.formatos.get(var_formato.get()) or next(iter(cfg.formatos.values()), None)
        def_w = fmt_ref.largura if fmt_ref else 118.9
        def_h = fmt_ref.altura if fmt_ref else 84.1
        w = _ler_float_seguro(var_largura.get(), def_w, minimo=25.0, maximo=500.0)
        h = _ler_float_seguro(var_altura.get(), def_h, minimo=20.0, maximo=300.0)
        return w, h

    def _mostrar_painel_personalizar(abrir: bool):
        estado["painel_personalizar"] = bool(abrir)
        if abrir:
            painel_pers.pack(fill="x", pady=(4, 6), before=row_opt)
            btn_personalizar.configure(
                bg=C_ACCENT, fg=C_WHITE, highlightbackground=C_ACCENT,
                text="Personalizar ▲"
            )
        else:
            painel_pers.pack_forget()
            btn_personalizar.configure(
                bg=C_WHITE, fg=C_ACCENT, highlightbackground=C_BORDER,
                text="Personalizar"
            )

    def _toggle_personalizar():
        _mostrar_painel_personalizar(not estado["painel_personalizar"])
        if estado["painel_personalizar"]:
            ent_larg.focus_set()
            ent_larg.select_range(0, "end")

    def _definir_modo_ferramenta(modo: str):
        estado["modo_ferramenta"] = modo
        if modo == "nao_utilizar":
            btn_modo_mover.configure(bg=C_WHITE, fg=C_MUTED, highlightbackground=C_BORDER)
            btn_modo_nu.configure(bg="#dc2626", fg=C_WHITE, highlightbackground="#b91c1c")
            barra_nu.pack(fill="x", padx=8, pady=(0, 6), before=cv_prev)
            cv_prev.configure(cursor="crosshair")
            lbl_prev_status.configure(
                text="Modo NAO UTILIZAR ativo: clique em uma prancha/celula para marcar ou desmarcar  |  Scroll = Zoom  |  Botao direito = Mover tela",
                fg="#b91c1c"
            )
        else:
            btn_modo_mover.configure(bg=C_ACCENT, fg=C_WHITE, highlightbackground=C_ACCENT)
            btn_modo_nu.configure(bg=C_WHITE, fg="#b91c1c", highlightbackground="#fca5a5")
            barra_nu.pack_forget()
            cv_prev.configure(cursor="fleur")
            lbl_prev_status.configure(
                text="Modo Mover: arraste um desenho para mover (inclusive entre pranchas)  |  Arraste o fundo = Mover tela  |  Scroll = Zoom",
                fg=C_SUBTLE
            )

    def _on_formato_selecionado(ev=None):
        sel_fmt = var_formato.get()
        cfg = estado["cfg"]
        if sel_fmt == "Personalizado":
            _mostrar_painel_personalizar(True)
            ent_larg.focus_set()
            ent_larg.select_range(0, "end")
        elif sel_fmt in cfg.formatos:
            f = cfg.formatos[sel_fmt]
            var_largura.set(f"{f.largura:.1f}")
            var_altura.set(f"{f.altura:.1f}")
            _mostrar_painel_personalizar(False)
        _recalcular_e_desenhar()

    def _on_dimensao_digitada(ev=None):
        cfg = estado["cfg"]
        try:
            w = float(str(var_largura.get()).replace(",", ".").strip())
            h = float(str(var_altura.get()).replace(",", ".").strip())
        except Exception:
            return
        match_fmt = None
        for nome_f, f in cfg.formatos.items():
            if abs(f.largura - w) < 0.05 and abs(f.altura - h) < 0.05:
                match_fmt = nome_f
                break
        var_formato.set(match_fmt if match_fmt else "Personalizado")
        _recalcular_e_desenhar()

    def _ler_int_seguro(s, default, minimo=1, maximo=20):
        try:
            v = int(str(s).strip())
            return max(minimo, min(maximo, v))
        except Exception:
            return default

    def _estilizar_card(cam, marcado, hover=False):
        wd = estado["cards"].get(cam)
        if not wd:
            return
        if marcado:
            bg = C_CARD_SEL
            bd = C_BORDER_SEL
            chk_bg, chk_fg = C_ACCENT, C_WHITE
        else:
            bg = C_CARD_HOVER if hover else C_WHITE
            bd = C_BORDER_SEL if hover else C_BORDER
            chk_bg, chk_fg = C_WHITE, C_WHITE
        wd["frame"].configure(bg=bg, highlightbackground=bd)
        wd["chk"].configure(bg=chk_bg, fg=chk_fg, highlightbackground=C_ACCENT if marcado else "#cbd5e1")
        for lb in wd["labels"]:
            lb.configure(bg=bg)

    def _atualizar_cabecalhos_status():
        pranchas = estado["pranchas"]
        cfg = estado["cfg"]
        fmt_nm = var_formato.get() or cfg.formato_padrao
        larg_cm, alt_cm = _ler_dimensoes_atuais()
        cols_g = _ler_int_seguro(var_cols.get(), 10, minimo=1, maximo=20)
        linhas_g = _ler_int_seguro(var_linhas.get(), 10, minimo=1, maximo=20)
        if pranchas:
            cnt_f: Dict[str, int] = {}
            for p in pranchas:
                cnt_f[p.formato.nome] = cnt_f.get(p.formato.nome, 0) + 1
            if len(cnt_f) > 1:
                res_f = ", ".join(f"{v}x {k}" for k, v in sorted(cnt_f.items(), key=lambda kv: -kv[1]))
                lbl_cfg_info.configure(text=f"Mix: {res_f}  |  Grade {cols_g}x{linhas_g}")
            else:
                f0 = pranchas[0].formato
                lbl_cfg_info.configure(text=f"{f0.nome}  |  {f0.largura:.1f} x {f0.altura:.1f} cm  |  Grade {cols_g}x{linhas_g}")
        else:
            lbl_cfg_info.configure(text=f"{fmt_nm}  |  {larg_cm:.1f} x {alt_cm:.1f} cm  |  Grade {cols_g}x{linhas_g}")

        nm_arq = (var_nome.get() or "").strip() or "G3_PRANCHAS"
        dest = os.path.join(estado["raiz"], "GERAIS", nm_arq + ".DWG") if estado["raiz"] else ""
        existe_aviso = "  (arquivo ja existe - sera substituido)" if (dest and os.path.isfile(dest)) else ""
        lbl_dest.configure(
            text=("Salvar em: " + dest + existe_aviso) if dest else "",
            fg="#b45309" if existe_aviso else C_MUTED,
        )

        if pranchas and estado["raiz"]:
            btn_gerar.configure(state="normal", bg=C_ACCENT, fg=C_WHITE)
            tot_des = sum(len(p.desenhos) for p in pranchas)
            n_nu = sum(1 for p in pranchas if p.nao_utilizar)
            exced = sum(1 for p in pranchas for a in p.desenhos if a.alerta_excede)
            txt_res = f"{tot_des} des. em {len(pranchas)} PL"
            if n_nu:
                txt_res += f" ({n_nu} N.U.)"
            if estado["editado_manual"]:
                txt_res += "  |  ajustado"
            if exced:
                txt_res += f"  |  {exced} excede"
            lbl_resumo.configure(text=txt_res, fg="#dc2626" if exced else C_ACCENT)
        else:
            btn_gerar.configure(state="disabled", bg="#cbd5e1", fg="#f8fafc")
            lbl_resumo.configure(text="Nenhum desenho selecionado", fg=C_SUBTLE)

        btn_zoom_pct.configure(text=f"{int(round(estado['zoom'] * 100))}%")
        if estado["editado_manual"]:
            btn_reorg.configure(fg=C_ACCENT, highlightbackground=C_BORDER_SEL)
        else:
            btn_reorg.configure(fg=C_MUTED, highlightbackground=C_BORDER)

    def _recalcular_e_desenhar(ev=None):
        selecionados = [d for d in estado["desenhos"] if estado["sel"].get(d.caminho_abs, False)]
        cfg = estado["cfg"]
        fmt_nm = var_formato.get() or cfg.formato_padrao
        larg_cm, alt_cm = _ler_dimensoes_atuais()
        folga = _ler_float_seguro(var_folga.get(), 2.0)
        cols_g = _ler_int_seguro(var_cols.get(), 10, minimo=1, maximo=20)
        linhas_g = _ler_int_seguro(var_linhas.get(), 10, minimo=1, maximo=20)
        agrup = _MAPA_AGRUPAR.get(var_agrupar.get(), "pasta")
        ordem_sel = _MAPA_ORDEM.get(var_ordem.get(), "sequencial")
        usar_tab = bool(var_tabela.get())
        slots_nu = parse_nao_utilizar(var_nao_utilizar.get())

        pranchas = empacotar_pranchas(
            selecionados,
            cfg,
            nome_formato=fmt_nm,
            folga=folga,
            agrupar_por=agrup,
            tabela_em_armacao=usar_tab,
            largura_custom=larg_cm,
            altura_custom=alt_cm,
            nao_utilizar=slots_nu,
            ordenacao=ordem_sel,
        )
        estado["pranchas"] = pranchas
        estado["editado_manual"] = False
        estado["sel_des"] = None
        _atualizar_cabecalhos_status()
        _desenhar_preview_canvas(pranchas, cfg, cols_g, linhas_g)

    def _redesenhar_atual():
        cols_g = _ler_int_seguro(var_cols.get(), 10, minimo=1, maximo=20)
        linhas_g = _ler_int_seguro(var_linhas.get(), 10, minimo=1, maximo=20)
        _atualizar_cabecalhos_status()
        _desenhar_preview_canvas(estado["pranchas"], estado["cfg"], cols_g, linhas_g)

    def _ajustar_zoom():
        estado["zoom"] = 1.0
        estado["pan_x"] = 0.0
        estado["pan_y"] = 0.0
        _redesenhar_atual()

    def _aplicar_zoom(fator: float, cx: Optional[float] = None, cy: Optional[float] = None):
        meta = estado["view_meta"]
        cw = max(200, cv_prev.winfo_width())
        ch = max(160, cv_prev.winfo_height())
        if cx is None:
            cx = cw * 0.5
        if cy is None:
            cy = ch * 0.5

        z_ant = estado["zoom"]
        z_novo = max(0.6, min(18.0, z_ant * fator))
        if abs(z_novo - z_ant) < 1e-4:
            return

        if meta:
            # Mantem o ponto exato do mundo sob (cx, cy) fixo durante o zoom
            _, _, _, _, tot_w, tot_h, sc_ant, ox0_ant, oy0_ant = meta
            gx = (cx - ox0_ant) / sc_ant
            gy = tot_h - (cy - oy0_ant) / sc_ant
            pad = 14.0
            sc_base = min((cw - 2 * pad) / max(1.0, tot_w), (ch - 2 * pad) / max(1.0, tot_h))
            sc_novo = sc_base * z_novo
            base_ox = (cw - tot_w * sc_novo) * 0.5
            base_oy = (ch - tot_h * sc_novo) * 0.5
            estado["pan_x"] = cx - (base_ox + gx * sc_novo)
            estado["pan_y"] = cy - (base_oy + (tot_h - gy) * sc_novo)

        estado["zoom"] = z_novo
        _redesenhar_atual()

    btn_zoom_out = _criar_btn_tb(zoom_grp, "−", lambda: _aplicar_zoom(1.0 / 1.25), padx=8)
    btn_zoom_pct = _criar_btn_tb(zoom_grp, "100%", _ajustar_zoom, padx=6)
    btn_zoom_in = _criar_btn_tb(zoom_grp, "+", lambda: _aplicar_zoom(1.25), padx=8)
    btn_fit = _criar_btn_tb(zoom_grp, "Ajustar", _ajustar_zoom, padx=8)
    btn_reorg = _criar_btn_tb(zoom_grp, "↺ Reorganizar", _recalcular_e_desenhar, padx=8)

    def _desenhar_preview_canvas(pranchas: List[PranchaMontada], cfg: ConfigPlantasDat, cols_g: int, linhas_g: int):
        cv_prev.delete("all")
        estado["cell_hitboxes"] = []
        estado["des_hitboxes"] = []
        estado["view_meta"] = None
        cw = max(200, cv_prev.winfo_width())
        ch = max(160, cv_prev.winfo_height())

        if not pranchas:
            cv_prev.create_text(
                cw // 2, ch // 2,
                text="Marque desenhos na lista a esquerda\npara visualizar a grade de pranchas",
                fill="#94a3b8", font=("Segoe UI", 10), justify="center"
            )
            return

        cols = max(1, int(cols_g))
        rows = max(max(1, int(linhas_g)), int(math.ceil(len(pranchas) / float(cols))))
        max_w = max(p.formato.largura for p in pranchas)
        max_h = max(p.formato.altura for p in pranchas)
        cell_w = max(160.0, max_w + 5.0)
        cell_h = max(100.0, max_h + 15.0)

        tot_w = cols * cell_w
        tot_h = rows * cell_h

        pad = 14.0
        sc_base = min((cw - 2 * pad) / max(1.0, tot_w), (ch - 2 * pad) / max(1.0, tot_h))
        sc = sc_base * estado["zoom"]
        ox0 = (cw - tot_w * sc) * 0.5 + estado["pan_x"]
        oy0 = (ch - tot_h * sc) * 0.5 + estado["pan_y"]
        estado["view_meta"] = (cols, rows, cell_w, cell_h, tot_w, tot_h, sc, ox0, oy0)

        def _xy(gx, gy):
            return (ox0 + gx * sc, oy0 + (tot_h - gy) * sc)

        # Grade fixa estilo G3
        for c in range(cols + 1):
            x1, y1 = _xy(c * cell_w, 0)
            x2, y2 = _xy(c * cell_w, tot_h)
            cv_prev.create_line(x1, y1, x2, y2, fill="#475569", width=1)
        for r in range(rows + 1):
            x1, y1 = _xy(0, r * cell_h)
            x2, y2 = _xy(tot_w, r * cell_h)
            cv_prev.create_line(x1, y1, x2, y2, fill="#475569", width=1)

        # Hitboxes de todas as celulas da grade
        for r in range(rows):
            for c in range(cols):
                slot_n = r * cols + c + 1
                bx = c * cell_w
                by = (rows - 1 - r) * cell_h
                cx1, cy1 = _xy(bx, by + cell_h)
                cx2, cy2 = _xy(bx + cell_w, by)
                estado["cell_hitboxes"].append((cx1, cy1, cx2, cy2, slot_n))

        for pi, pr in enumerate(pranchas):
            c = pi % cols
            r = pi // cols
            fmt = pr.formato
            bx = c * cell_w
            by = (rows - 1 - r) * cell_h

            p1x, p1y = _xy(bx, by + fmt.altura)
            p2x, p2y = _xy(bx + fmt.largura, by)
            sheet_px_w = p2x - p1x

            # Culling simples para manter o zoom super fluido
            if p2x < -20 or p1x > cw + 20 or p2y < -20 or p1y > ch + 20:
                continue

            if pr.nao_utilizar:
                cv_prev.create_rectangle(p1x, p1y, p2x, p2y, outline="#f87171", fill="#3f1017", width=1)
                cv_prev.create_text(
                    (p1x + p2x) * 0.5, (p1y + p2y) * 0.5,
                    text="NAO\nUTILIZAR" if sheet_px_w < 68 else "NAO UTILIZAR",
                    fill="#fecaca",
                    font=("Segoe UI", max(7, min(14, int(sheet_px_w * 0.09))), "bold"),
                    justify="center"
                )
            else:
                cv_prev.create_rectangle(p1x, p1y, p2x, p2y, outline="#e2e8f0", fill="#111a2e", width=1)

                # Margem interna quando ampliado
                if sheet_px_w >= 90:
                    m1x, m1y = _xy(bx + fmt.margem_esq, by + fmt.altura - fmt.margem_sup)
                    m2x, m2y = _xy(bx + fmt.largura - fmt.margem_dir, by + fmt.margem_inf)
                    cv_prev.create_rectangle(m1x, m1y, m2x, m2y, outline="#334155", width=1)

                # Carimbo (canto inferior direito)
                c1x, c1y = _xy(bx + fmt.largura - cfg.carimbo_w, by + cfg.carimbo_h)
                c2x, c2y = _xy(bx + fmt.largura, by)
                cv_prev.create_rectangle(c1x, c1y, c2x, c2y, outline="#94a3b8", fill="#1e293b", width=1)
                if (c2x - c1x) >= 24:
                    cv_prev.create_text(
                        (c1x + c2x) * 0.5, (c1y + c2y) * 0.5,
                        text=f"PL{pr.numero}", fill="#f8fafc",
                        font=("Segoe UI", max(7, min(11, int((c2x - c1x) * 0.25))), "bold")
                    )

                # Tabela de ferros (canto superior direito)
                if pr.incluir_tabela:
                    tx2 = bx + fmt.largura - fmt.margem_dir - 0.5
                    ty2 = by + fmt.altura - fmt.margem_sup - 0.5
                    t1x, t1y = _xy(tx2 - cfg.tabela_w, ty2)
                    t2x, t2y = _xy(tx2, ty2 - cfg.tabela_h)
                    cv_prev.create_rectangle(t1x, t1y, t2x, t2y, outline="#f59e0b", fill="#422006", width=1)
                    if (t2x - t1x) >= 22:
                        cv_prev.create_text(
                            (t1x + t2x) * 0.5, (t1y + t2y) * 0.5,
                            text="TAB", fill="#fde68a", font=("Segoe UI", 7, "bold")
                        )

                # Desenhos encaixados
                for di, aloc in enumerate(pr.desenhos):
                    d = aloc.desenho
                    d1x, d1y = _xy(bx + aloc.x, by + aloc.y + d.h_papel)
                    d2x, d2y = _xy(bx + aloc.x + d.w_papel, by + aloc.y)
                    ativo = (estado["sel_des"] == (pi, di))
                    if ativo:
                        cor_borda, cor_fill, lw = "#38bdf8", "#0c4a6e", 2
                    elif aloc.alerta_excede:
                        cor_borda, cor_fill, lw = "#f87171", "#450a0a", 1
                    else:
                        cor_borda, cor_fill, lw = "#60a5fa", "#172554", 1

                    cv_prev.create_rectangle(d1x, d1y, d2x, d2y, outline=cor_borda, fill=cor_fill, width=lw)
                    estado["des_hitboxes"].append((d1x, d1y, d2x, d2y, pi, di))

                    # Mostra rotulo do desenho quando houver zoom suficiente
                    dw_px = d2x - d1x
                    dh_px = d2y - d1y
                    if dw_px >= 28 and dh_px >= 12:
                        max_chars = max(4, int(dw_px / 6.0))
                        cv_prev.create_text(
                            (d1x + d2x) * 0.5, (d1y + d2y) * 0.5,
                            text=d.nome[:max_chars],
                            fill="#f0f9ff" if ativo else "#dbeafe",
                            font=("Segoe UI", max(7, min(10, int(dh_px * 0.28))), "bold" if ativo else "normal")
                        )

            # Numero discreto PLn + formato + nome do grupo acima da folha
            if sheet_px_w >= 26:
                if sheet_px_w >= 135 and not pr.nao_utilizar and pr.grupo:
                    rot_top = f"PL{pr.numero} ({fmt.nome})  |  {pr.grupo[:20]}"
                elif sheet_px_w >= 54:
                    rot_top = f"PL{pr.numero} ({fmt.nome})"
                else:
                    rot_top = f"PL{pr.numero}"
                cv_prev.create_text(
                    p1x + 2, p1y - 4,
                    text=rot_top, fill="#f87171" if pr.nao_utilizar else "#cbd5e1",
                    font=("Segoe UI", 7, "bold"), anchor="sw"
                )

    def _canvas_para_mundo(cx: float, cy: float) -> Optional[Tuple[float, float]]:
        meta = estado["view_meta"]
        if not meta:
            return None
        _, _, _, _, _, tot_h, sc, ox0, oy0 = meta
        return ((cx - ox0) / sc, tot_h - (cy - oy0) / sc)

    def _buscar_desenho_em(mx: float, my: float):
        # Percorre do topo para o fundo para pegar o ultimo desenhado
        for x1, y1, x2, y2, pi, di in reversed(estado["des_hitboxes"]):
            if x1 <= mx <= x2 and y1 <= my <= y2:
                return (pi, di)
        return None

    def _on_prev_press_left(ev):
        mx, my = ev.x, ev.y
        if estado["modo_ferramenta"] == "nao_utilizar":
            for x1, y1, x2, y2, slot_n in estado["cell_hitboxes"]:
                if x1 <= mx <= x2 and y1 <= my <= y2:
                    atuais = parse_nao_utilizar(var_nao_utilizar.get())
                    if slot_n in atuais:
                        atuais.remove(slot_n)
                    else:
                        atuais.add(slot_n)
                    var_nao_utilizar.set(formatar_nao_utilizar(atuais))
                    _recalcular_e_desenhar()
                    return
            return

        # Modo Mover: se clicou em um desenho, inicia arraste do desenho; senao, faz pan da tela
        alvo = _buscar_desenho_em(mx, my)
        if alvo is not None and estado["view_meta"]:
            pi, di = alvo
            pr = estado["pranchas"][pi]
            aloc = pr.desenhos[di]
            cols, rows, cell_w, cell_h, _, _, _, _, _ = estado["view_meta"]
            bx = (pi % cols) * cell_w
            by = (rows - 1 - (pi // cols)) * cell_h
            wm = _canvas_para_mundo(mx, my)
            if wm:
                estado["sel_des"] = (pi, di)
                estado["drag"] = {
                    "tipo": "desenho",
                    "pi": pi,
                    "di": di,
                    "off_x": wm[0] - (bx + aloc.x),
                    "off_y": wm[1] - (by + aloc.y),
                }
                _redesenhar_atual()
                return

        # Clique no vazio -> inicia pan
        estado["sel_des"] = None
        estado["drag"] = {
            "tipo": "pan",
            "x0": mx,
            "y0": my,
            "pan_x0": estado["pan_x"],
            "pan_y0": estado["pan_y"],
        }

    def _alterar_formato_prancha_individual(pi: int, novo_fmt: FormatoPrancha):
        if pi < 0 or pi >= len(estado["pranchas"]):
            return
        pr = estado["pranchas"][pi]
        pr.formato = novo_fmt
        if not pr.nao_utilizar and pr.desenhos:
            cfg = estado["cfg"]
            folga = _ler_float_seguro(var_folga.get(), 2.0)
            ordem_sel = _MAPA_ORDEM.get(var_ordem.get(), "sequencial")
            alocs, aprov, _ = reempacotar_uma_prancha(
                [a.desenho for a in pr.desenhos],
                novo_fmt,
                cfg,
                incluir_tabela=pr.incluir_tabela,
                folga=folga,
                ordenacao=ordem_sel,
            )
            pr.desenhos = alocs
            pr.aproveitamento_pct = aprov
        estado["editado_manual"] = True
        _redesenhar_atual()
        lbl_prev_status.configure(
            text=f"PL{pr.numero} alterada para {novo_fmt.nome} ({novo_fmt.largura:.1f} x {novo_fmt.altura:.1f} cm)",
            fg=C_ACCENT
        )

    def _pedir_formato_custom_prancha(pi: int):
        from tkinter import simpledialog
        if pi < 0 or pi >= len(estado["pranchas"]):
            return
        pr = estado["pranchas"][pi]
        atual = f"{pr.formato.largura:.1f}x{pr.formato.altura:.1f}"
        resp = simpledialog.askstring(
            f"Tamanho da PL{pr.numero}",
            f"Digite Largura x Altura em cm para a PL{pr.numero} (ex: 140x84.1):",
            initialvalue=atual,
            parent=root,
        )
        if not resp:
            return
        partes = re.split(r"[xX×,; ]+", resp.strip())
        if len(partes) >= 2:
            try:
                w = max(25.0, min(500.0, float(partes[0].replace(",", "."))))
                h = max(20.0, min(300.0, float(partes[1].replace(",", "."))))
                fmt_c = resolver_formato_prancha(estado["cfg"], "Personalizado", w, h)
                _alterar_formato_prancha_individual(pi, fmt_c)
            except ValueError:
                pass

    def _alternar_tabela_prancha_individual(pi: int):
        if pi < 0 or pi >= len(estado["pranchas"]):
            return
        pr = estado["pranchas"][pi]
        if pr.nao_utilizar:
            return
        pr.incluir_tabela = not pr.incluir_tabela
        if pr.desenhos:
            cfg = estado["cfg"]
            folga = _ler_float_seguro(var_folga.get(), 2.0)
            ordem_sel = _MAPA_ORDEM.get(var_ordem.get(), "sequencial")
            alocs, aprov, _ = reempacotar_uma_prancha(
                [a.desenho for a in pr.desenhos],
                pr.formato,
                cfg,
                incluir_tabela=pr.incluir_tabela,
                folga=folga,
                ordenacao=ordem_sel,
            )
            pr.desenhos = alocs
            pr.aproveitamento_pct = aprov
        estado["editado_manual"] = True
        _redesenhar_atual()

    def _abrir_menu_prancha(ev, slot_n: int):
        pi = slot_n - 1
        if pi < 0 or pi >= len(estado["pranchas"]):
            return
        pr = estado["pranchas"][pi]
        cfg = estado["cfg"]
        menu = tk.Menu(root, tearoff=0)
        menu.add_command(
            label=f"PL{pr.numero}  -  Formato atual: {pr.formato.nome} ({pr.formato.largura:.1f}x{pr.formato.altura:.1f} cm)",
            state="disabled"
        )
        menu.add_separator()
        for f in _formatos_ordenados_por_area(cfg):
            marca = "✓ " if f.nome == pr.formato.nome else "   "
            menu.add_command(
                label=f"{marca}{f.nome}  ({f.largura:.1f} x {f.altura:.1f} cm)",
                command=lambda idx=pi, fmt=f: _alterar_formato_prancha_individual(idx, fmt),
            )
        menu.add_command(
            label="   Personalizado (digitar Largura x Altura)...",
            command=lambda idx=pi: _pedir_formato_custom_prancha(idx),
        )
        menu.add_separator()
        if not pr.nao_utilizar:
            rot_tab = "✓ Remover Tabela de Ferros ($TAB)" if pr.incluir_tabela else "   Incluir Tabela de Ferros ($TAB)"
            menu.add_command(label=rot_tab, command=lambda idx=pi: _alternar_tabela_prancha_individual(idx))
        menu.add_command(
            label="   Remover NAO UTILIZAR" if pr.nao_utilizar else "   Marcar como NAO UTILIZAR",
            command=lambda sn=slot_n: _toggle_slot_nao_utilizar(sn),
        )
        try:
            menu.tk_popup(ev.x_root, ev.y_root)
        finally:
            menu.grab_release()

    def _toggle_slot_nao_utilizar(slot_n: int):
        atuais = parse_nao_utilizar(var_nao_utilizar.get())
        if slot_n in atuais:
            atuais.remove(slot_n)
        else:
            atuais.add(slot_n)
        var_nao_utilizar.set(formatar_nao_utilizar(atuais))
        _recalcular_e_desenhar()

    def _on_prev_press_pan(ev):
        estado["drag"] = {
            "tipo": "pan",
            "x0": ev.x,
            "y0": ev.y,
            "pan_x0": estado["pan_x"],
            "pan_y0": estado["pan_y"],
            "origem_btn": getattr(ev, "num", 2),
            "moveu": False,
        }

    def _on_prev_drag(ev):
        dr = estado["drag"]
        if not dr:
            return
        if dr["tipo"] == "pan":
            dx_p = ev.x - dr["x0"]
            dy_p = ev.y - dr["y0"]
            if abs(dx_p) > 4 or abs(dy_p) > 4:
                dr["moveu"] = True
            estado["pan_x"] = dr["pan_x0"] + dx_p
            estado["pan_y"] = dr["pan_y0"] + dy_p
            _redesenhar_atual()
            return

        if dr["tipo"] == "desenho" and estado["view_meta"]:
            wm = _canvas_para_mundo(ev.x, ev.y)
            if not wm:
                return
            cols, rows, cell_w, cell_h, _, _, _, _, _ = estado["view_meta"]
            pi = dr["pi"]
            di = dr["di"]
            pr_orig = estado["pranchas"][pi]
            aloc = pr_orig.desenhos[di]
            d = aloc.desenho

            # Posicao global do canto inferior esquerdo do desenho
            gx = wm[0] - dr["off_x"]
            gy = wm[1] - dr["off_y"]

            # Detecta em qual celula da grade o centro do desenho esta
            cx_m = gx + d.w_papel * 0.5
            cy_m = gy + d.h_papel * 0.5
            c_dest = int(cx_m // cell_w)
            r_dest = (rows - 1) - int(cy_m // cell_h)
            idx_dest = r_dest * cols + c_dest

            if (
                0 <= c_dest < cols
                and 0 <= r_dest < rows
                and 0 <= idx_dest < len(estado["pranchas"])
                and not estado["pranchas"][idx_dest].nao_utilizar
            ):
                if idx_dest != pi:
                    # Transfere o desenho para a outra prancha
                    pr_orig.desenhos.pop(di)
                    pr_dest = estado["pranchas"][idx_dest]
                    pr_dest.desenhos.append(aloc)
                    pi = idx_dest
                    di = len(pr_dest.desenhos) - 1
                    dr["pi"] = pi
                    dr["di"] = di
                    estado["sel_des"] = (pi, di)

            pr_atual = estado["pranchas"][pi]
            bx = (pi % cols) * cell_w
            by = (rows - 1 - (pi // cols)) * cell_h
            fmt = pr_atual.formato

            nx = gx - bx
            ny = gy - by
            # Limita suavemente dentro da folha para o desenho nao escapar para fora da celula
            nx = max(0.5, min(fmt.largura - min(d.w_papel, fmt.largura - 1.0), nx))
            ny = max(0.5, min(fmt.altura - min(d.h_papel, fmt.altura - 1.0), ny))
            aloc.x = round(nx, 2)
            aloc.y = round(ny, 2)
            estado["editado_manual"] = True
            lbl_prev_status.configure(
                text=f"Movendo {d.nome} em PL{pr_atual.numero}  |  X = {aloc.x:.1f} cm, Y = {aloc.y:.1f} cm",
                fg=C_ACCENT
            )
            _redesenhar_atual()

    def _on_prev_release(ev):
        dr = estado["drag"]
        estado["drag"] = None
        # Clique simples com botao direito (sem arrastar) -> abre menu de formato individual da prancha
        if dr and dr["tipo"] == "pan" and dr.get("origem_btn") == 3 and not dr.get("moveu"):
            for x1, y1, x2, y2, slot_n in estado["cell_hitboxes"]:
                if x1 <= ev.x <= x2 and y1 <= ev.y <= y2:
                    _abrir_menu_prancha(ev, slot_n)
                    return

    def _on_prev_hover(ev):
        if estado["drag"] is not None:
            return
        if estado["modo_ferramenta"] == "nao_utilizar":
            for x1, y1, x2, y2, slot_n in estado["cell_hitboxes"]:
                if x1 <= ev.x <= x2 and y1 <= ev.y <= y2:
                    lbl_prev_status.configure(
                        text=f"Modo NAO UTILIZAR: clique para alternar PL{slot_n}",
                        fg="#b91c1c"
                    )
                    return
            return

        alvo = _buscar_desenho_em(ev.x, ev.y)
        if alvo is not None:
            pi, di = alvo
            pr = estado["pranchas"][pi]
            aloc = pr.desenhos[di]
            d = aloc.desenho
            cv_prev.configure(cursor="hand2")
            lbl_prev_status.configure(
                text=f"PL{pr.numero}  |  {d.nome} ({d.pasta}, 1:{d.scale:g}, {d.w_papel:.1f}x{d.h_papel:.1f} cm)  —  arraste para mover",
                fg=C_ACCENT
            )
        else:
            cv_prev.configure(cursor="fleur")
            lbl_prev_status.configure(
                text="Scroll = Zoom  |  Arraste desenhos para mover  |  Clique direito na prancha = trocar formato (A0/A0L/A1/A1L)",
                fg=C_SUBTLE
            )

    def _on_prev_wheel(ev):
        fator = 1.22 if ev.delta > 0 else (1.0 / 1.22)
        _aplicar_zoom(fator, cx=ev.x, cy=ev.y)

    def _limpar_nao_utilizar():
        var_nao_utilizar.set("")
        _recalcular_e_desenhar()

    _CHIPS_DEF = [
        ("Todos", "Todos", None),
        ("Formas", "Formas", {"Formas", "Locacao"}),
        ("Vigas", "Vigas", {"Vigas"}),
        ("Pilares", "Pilares", {"Pilares"}),
        ("Lajes", "Lajes", {"Lajes"}),
        ("Puncao", "Puncao", {"Puncao"}),
        ("Gerais", "Gerais", {"Detalhes Gerais"}),
        ("Marcados", "✓ Marcados", "MARCADOS"),
    ]
    _CHIPS_CATS = {ch: cats for ch, _rot, cats in _CHIPS_DEF}

    for idx_ch, (ch_k, ch_rot, _cats) in enumerate(_CHIPS_DEF):
        row_dest = filtros_row1 if idx_ch < 4 else filtros_row2
        b = _criar_chip_filtro(row_dest, ch_k, ch_rot)
        b.configure(command=lambda k=ch_k: _selecionar_chip_filtro(k))

    def _atualizar_badge_selecao():
        tot = len(estado["desenhos"])
        n_sel = sum(1 for d in estado["desenhos"] if estado["sel"].get(d.caminho_abs, False))
        lbl_sel_badge.configure(
            text=f"{n_sel} / {tot} sel.",
            bg="#dbeafe" if n_sel > 0 else "#f1f5f9",
            fg=C_ACCENT_DARK if n_sel > 0 else C_SUBTLE,
        )

    def _atualizar_estilo_chips():
        ativo = estado["filtro_cat"]
        for ch_k, btn in estado["chips_widgets"].items():
            if ch_k == ativo:
                btn.configure(bg=C_ACCENT, fg=C_WHITE, highlightbackground=C_ACCENT)
            else:
                btn.configure(bg=C_WHITE, fg=C_MUTED, highlightbackground=C_BORDER)

    def _obter_desenhos_visiveis() -> List[DesenhoInfo]:
        cat_sel = estado["filtro_cat"]
        cats_perm = _CHIPS_CATS.get(cat_sel)
        termo = _norm_sem_acento(var_busca.get())

        vis: List[DesenhoInfo] = []
        for d in estado["desenhos"]:
            if cats_perm == "MARCADOS":
                if not estado["sel"].get(d.caminho_abs, False):
                    continue
            elif cats_perm is not None:
                if d.categoria not in cats_perm:
                    continue
            if termo:
                alvo_txt = _norm_sem_acento(f"{d.nome} {d.pasta} {d.categoria}")
                if not all(tok in alvo_txt for tok in termo.split()):
                    continue
            vis.append(d)
        return vis

    def _atualizar_header_grupo(ch: str):
        gw = estado["grupos_widgets"].get(ch)
        if not gw:
            return
        itens = gw["itens"]
        n_tot = len(itens)
        n_sel = sum(1 for x in itens if estado["sel"].get(x.caminho_abs, False))
        aberto = bool(estado["grupos_abertos"].get(ch, False))

        gw["seta"].configure(text="▾" if aberto else "▸")
        gw["cnt"].configure(
            text=f"{n_sel}/{n_tot}",
            bg="#dbeafe" if n_sel > 0 else "#f1f5f9",
            fg=C_ACCENT_DARK if n_sel > 0 else C_SUBTLE,
        )
        if n_sel == n_tot and n_tot > 0:
            gw["chk"].configure(text="✓", bg=C_ACCENT, fg=C_WHITE, highlightbackground=C_ACCENT)
            gw["hdr"].configure(bg=C_CARD_SEL, highlightbackground=C_BORDER_SEL)
            for w in gw["bg_sync"]:
                w.configure(bg=C_CARD_SEL)
        elif n_sel > 0:
            gw["chk"].configure(text="−", bg="#93c5fd", fg=C_WHITE, highlightbackground=C_ACCENT)
            gw["hdr"].configure(bg="#f0f7ff", highlightbackground=C_BORDER_SEL)
            for w in gw["bg_sync"]:
                w.configure(bg="#f0f7ff")
        else:
            gw["chk"].configure(text=" ", bg=C_WHITE, fg=C_WHITE, highlightbackground="#cbd5e1")
            gw["hdr"].configure(bg=C_WHITE, highlightbackground=C_BORDER)
            for w in gw["bg_sync"]:
                w.configure(bg=C_WHITE)

    def _popular_itens_grupo(ch: str):
        """Lazy-rendering: cria os widgets dos desenhos de um grupo apenas quando expandido."""
        gw = estado["grupos_widgets"].get(ch)
        if not gw or gw["populado"]:
            return
        gw["populado"] = True
        cont = gw["body"]

        for d in gw["itens"]:
            cam = d.caminho_abs
            marcado = bool(estado["sel"].get(cam, False))
            bg_i = C_CARD_SEL if marcado else C_WHITE
            bd_i = C_BORDER_SEL if marcado else C_BORDER

            row = tk.Frame(
                cont, bg=bg_i, padx=8, pady=4, cursor="hand2",
                highlightthickness=1, highlightbackground=bd_i
            )
            row.pack(fill="x", pady=(0, 3))

            chk = tk.Label(
                row, text="✓",
                bg=C_ACCENT if marcado else C_WHITE,
                fg=C_WHITE,
                font=("Segoe UI", 8, "bold"), width=2, cursor="hand2",
                highlightthickness=1, highlightbackground=C_ACCENT if marcado else "#cbd5e1"
            )
            chk.pack(side="left", padx=(0, 7))

            txt_f = tk.Frame(row, bg=bg_i, cursor="hand2")
            txt_f.pack(side="left", fill="x", expand=True)

            l1 = tk.Label(
                txt_f, text=d.nome, bg=bg_i, fg=C_TEXT,
                font=("Segoe UI", 8, "bold"), anchor="w", cursor="hand2"
            )
            l1.pack(fill="x")

            sub_t = f"1:{d.scale:g}  |  {d.w_papel:.1f} x {d.h_papel:.1f} cm"
            l2 = tk.Label(
                txt_f, text=sub_t, bg=bg_i, fg=C_SUBTLE,
                font=("Segoe UI", 7), anchor="w", cursor="hand2"
            )
            l2.pack(fill="x")

            estado["cards"][cam] = {"frame": row, "chk": chk, "labels": [txt_f, l1, l2]}

            def _tog_item(e=None, c=cam, grp=ch):
                novo = not estado["sel"].get(c, False)
                estado["sel"][c] = novo
                _estilizar_card(c, novo)
                _atualizar_header_grupo(grp)
                _atualizar_badge_selecao()
                _recalcular_e_desenhar()

            for w in (row, chk, txt_f, l1, l2):
                w.bind("<Button-1>", _tog_item)
                w.bind("<Enter>", lambda e, c=cam: _estilizar_card(c, estado["sel"].get(c, False), True))
                w.bind("<Leave>", lambda e, c=cam: _estilizar_card(c, estado["sel"].get(c, False), False))

    def _toggle_expandir_grupo(ch: str):
        gw = estado["grupos_widgets"].get(ch)
        if not gw:
            return
        novo_ab = not bool(estado["grupos_abertos"].get(ch, False))
        estado["grupos_abertos"][ch] = novo_ab
        if novo_ab:
            _popular_itens_grupo(ch)
            gw["body"].pack(fill="x", padx=(10, 0), pady=(3, 4))
        else:
            gw["body"].pack_forget()
        _atualizar_header_grupo(ch)
        _atualizar_btn_expand_all()

    def _atualizar_btn_expand_all():
        chaves = list(estado["grupos_widgets"].keys())
        if not chaves:
            btn_expand_all.configure(text="▾ Abrir todos")
            return
        todos_ab = all(estado["grupos_abertos"].get(c, False) for c in chaves)
        btn_expand_all.configure(text="▸ Recolher" if todos_ab else "▾ Abrir todos")

    def _toggle_expandir_todos():
        chaves = list(estado["grupos_widgets"].keys())
        if not chaves:
            return
        abrir = not all(estado["grupos_abertos"].get(c, False) for c in chaves)
        for c in chaves:
            estado["grupos_abertos"][c] = abrir
            gw = estado["grupos_widgets"][c]
            if abrir:
                _popular_itens_grupo(c)
                gw["body"].pack(fill="x", padx=(10, 0), pady=(3, 4))
            else:
                gw["body"].pack_forget()
            _atualizar_header_grupo(c)
        _atualizar_btn_expand_all()

    def _renderizar_arvore_esquerda(forcar_abrir_se_busca: bool = False):
        """Renderiza os grupos filtrados com accordion e lazy-rendering."""
        for child in list_inner.winfo_children():
            child.destroy()
        estado["cards"] = {}
        estado["grupos_widgets"] = {}

        vis = _obter_desenhos_visiveis()
        _atualizar_badge_selecao()
        _atualizar_estilo_chips()

        if not estado["desenhos"]:
            tk.Label(
                list_inner, text="Nenhum desenho .DWG valido encontrado nesta pasta.",
                bg=C_CARD, fg=C_SUBTLE, font=("Segoe UI", 9), pady=24
            ).pack(fill="x")
            _atualizar_btn_expand_all()
            return

        if not vis:
            tk.Label(
                list_inner, text="Nenhum desenho encontrado para este filtro/busca.",
                bg=C_CARD, fg=C_SUBTLE, font=("Segoe UI", 8), pady=24
            ).pack(fill="x")
            _atualizar_btn_expand_all()
            return

        agrupados: Dict[str, List[DesenhoInfo]] = {}
        for d in vis:
            ch = f"{d.pasta} — {d.categoria}"
            agrupados.setdefault(ch, []).append(d)

        tem_busca = bool(var_busca.get().strip())
        _ord_cat_esq = {
            "Locacao": 1, "Formas": 2, "Fundacoes": 3, "Pilares": 4,
            "Vigas": 5, "Lajes": 6, "Puncao": 7, "Escadas": 8,
            "Detalhes Gerais": 9, "Outros": 10,
        }
        chaves_ord = sorted(
            agrupados.keys(),
            key=lambda k: (min(_ord_cat_esq.get(x.categoria, 9) for x in agrupados[k]), _chave_ordem_natural(k)),
        )

        for ch in chaves_ord:
            itens_grp = sorted(agrupados[ch], key=lambda d: _chave_ordem_natural(d.nome))
            if ch not in estado["grupos_abertos"]:
                estado["grupos_abertos"][ch] = (len(vis) <= 28 and len(chaves_ord) <= 4)
            if forcar_abrir_se_busca and tem_busca:
                estado["grupos_abertos"][ch] = True

            wrap = tk.Frame(list_inner, bg=C_CARD)
            wrap.pack(fill="x", pady=(0, 5))

            hdr_g = tk.Frame(
                wrap, bg=C_WHITE, padx=8, pady=6, cursor="hand2",
                highlightthickness=1, highlightbackground=C_BORDER
            )
            hdr_g.pack(fill="x")

            chk_g = tk.Label(
                hdr_g, text="✓", bg=C_ACCENT, fg=C_WHITE,
                font=("Segoe UI", 8, "bold"), width=2, cursor="hand2",
                highlightthickness=1, highlightbackground=C_ACCENT
            )
            chk_g.pack(side="left", padx=(0, 7))

            lbl_seta = tk.Label(
                hdr_g, text="▸", bg=C_WHITE, fg=C_ACCENT,
                font=("Segoe UI", 9, "bold"), width=1, cursor="hand2"
            )
            lbl_seta.pack(side="left", padx=(0, 4))

            lbl_tit = tk.Label(
                hdr_g, text=ch.upper(), bg=C_WHITE, fg=C_TEXT,
                font=("Segoe UI", 8, "bold"), anchor="w", cursor="hand2"
            )
            lbl_tit.pack(side="left", fill="x", expand=True)

            lbl_cnt = tk.Label(
                hdr_g, text=f"{len(itens_grp)}/{len(itens_grp)}",
                bg="#dbeafe", fg=C_ACCENT_DARK,
                font=("Segoe UI", 7, "bold"), padx=6, pady=1, cursor="hand2"
            )
            lbl_cnt.pack(side="right")

            body_g = tk.Frame(wrap, bg=C_CARD)

            estado["grupos_widgets"][ch] = {
                "hdr": hdr_g,
                "chk": chk_g,
                "seta": lbl_seta,
                "tit": lbl_tit,
                "cnt": lbl_cnt,
                "bg_sync": [lbl_seta, lbl_tit],
                "body": body_g,
                "itens": itens_grp,
                "populado": False,
            }

            def _tog_sel_grupo(e=None, chave=ch):
                gw_cur = estado["grupos_widgets"].get(chave)
                if not gw_cur:
                    return
                lista = gw_cur["itens"]
                todos_on = all(estado["sel"].get(x.caminho_abs, False) for x in lista)
                novo_v = not todos_on
                for x in lista:
                    estado["sel"][x.caminho_abs] = novo_v
                    _estilizar_card(x.caminho_abs, novo_v)
                _atualizar_header_grupo(chave)
                _atualizar_badge_selecao()
                _recalcular_e_desenhar()

            chk_g.bind("<Button-1>", _tog_sel_grupo)
            for w in (hdr_g, lbl_seta, lbl_tit, lbl_cnt):
                w.bind("<Button-1>", lambda e, chave=ch: _toggle_expandir_grupo(chave))

            if estado["grupos_abertos"].get(ch, False):
                _popular_itens_grupo(ch)
                body_g.pack(fill="x", padx=(10, 0), pady=(3, 4))

            _atualizar_header_grupo(ch)

        _atualizar_btn_expand_all()
        list_cv.yview_moveto(0.0)

    def _selecionar_chip_filtro(chave: str):
        estado["filtro_cat"] = chave
        _renderizar_arvore_esquerda(forcar_abrir_se_busca=False)

    def _marcar_ou_desmarcar_visiveis(valor: bool):
        vis = _obter_desenhos_visiveis()
        if not vis:
            return
        for d in vis:
            estado["sel"][d.caminho_abs] = valor
            _estilizar_card(d.caminho_abs, valor)
        if estado["filtro_cat"] == "Marcados" and not valor:
            _renderizar_arvore_esquerda()
        else:
            for ch in list(estado["grupos_widgets"].keys()):
                _atualizar_header_grupo(ch)
            _atualizar_badge_selecao()
        _recalcular_e_desenhar()

    def _limpar_busca():
        if var_busca.get():
            var_busca.set("")
            _renderizar_arvore_esquerda(forcar_abrir_se_busca=False)

    btn_marcar_vis.configure(command=lambda: _marcar_ou_desmarcar_visiveis(True))
    btn_desmarcar_vis.configure(command=lambda: _marcar_ou_desmarcar_visiveis(False))
    btn_expand_all.configure(command=_toggle_expandir_todos)
    btn_limpar_busca.configure(command=_limpar_busca)
    ent_busca.bind("<KeyRelease>", lambda e: _renderizar_arvore_esquerda(forcar_abrir_se_busca=True))

    def _carregar_edificio(caminho_base):
        raiz = _localizar_raiz_edificio(caminho_base)
        estado["raiz"] = raiz
        lbl_edf.configure(text=f"Edificio: {raiz}  (escaneando desenhos...)")
        root.update_idletasks()

        cfg = ler_plantas_dat(raiz)
        estado["cfg"] = cfg
        fmts = list(cfg.formatos.keys()) + ["Personalizado"]
        cb_formato.configure(values=fmts)
        fmt_pref = "A0G3" if "A0G3" in cfg.formatos else ("A0" if "A0" in cfg.formatos else cfg.formato_padrao)
        var_formato.set(fmt_pref)
        if fmt_pref in cfg.formatos:
            var_largura.set(f"{cfg.formatos[fmt_pref].largura:.1f}")
            var_altura.set(f"{cfg.formatos[fmt_pref].altura:.1f}")
        _mostrar_painel_personalizar(False)
        estado["zoom"] = 1.0
        estado["pan_x"] = 0.0
        estado["pan_y"] = 0.0

        # Nome sugerido baseado na pasta do edificio
        nome_edf = os.path.basename(raiz.rstrip("\\/")) or "EDIFICIO"
        nome_sug = f"G3_{nome_edf[:24]}"
        var_nome.set(nome_sug)

        desenhos = escanear_edificio(raiz)
        estado["desenhos"] = desenhos
        estado["sel"] = {d.caminho_abs: True for d in desenhos}
        estado["grupos_abertos"] = {}
        estado["filtro_cat"] = "Todos"
        var_busca.set("")

        lbl_edf.configure(
            text=f"Edificio: {raiz}  |  Carimbo {cfg.carimbo_w:.1f}x{cfg.carimbo_h:.1f} cm  |  {len(desenhos)} desenhos"
        )
        _renderizar_arvore_esquerda(forcar_abrir_se_busca=False)
        _recalcular_e_desenhar()

    def _trocar_edificio():
        p = filedialog.askdirectory(
            title="Selecione a pasta raiz do edificio TQS",
            initialdir=estado["raiz"] or r"C:\TQS",
            parent=root,
        )
        if p:
            _carregar_edificio(p)

    def _confirmar(ev=None):
        selecionados = [d for d in estado["desenhos"] if estado["sel"].get(d.caminho_abs, False)]
        if not selecionados or not estado["raiz"]:
            return
        nm = (var_nome.get() or "G3_PRANCHAS").strip()
        if nm.lower().endswith(".dwg"):
            nm = nm[:-4]
        larg_cm, alt_cm = _ler_dimensoes_atuais()
        resultado["dados"] = {
            "raiz": estado["raiz"],
            "nome_saida": nm,
            "formato": var_formato.get() or estado["cfg"].formato_padrao,
            "largura_custom": larg_cm,
            "altura_custom": alt_cm,
            "agrupar_por": _MAPA_AGRUPAR.get(var_agrupar.get(), "pasta"),
            "ordenacao": _MAPA_ORDEM.get(var_ordem.get(), "sequencial"),
            "folga": _ler_float_seguro(var_folga.get(), 2.0),
            "cols_grade": _ler_int_seguro(var_cols.get(), 10, minimo=1, maximo=20),
            "linhas_grade": _ler_int_seguro(var_linhas.get(), 10, minimo=1, maximo=20),
            "nao_utilizar": sorted(parse_nao_utilizar(var_nao_utilizar.get())),
            "tabela_em_armacao": bool(var_tabela.get()),
            "desenhos": [asdict(d) for d in selecionados],
            "pranchas_editadas": pranchas_para_dict(estado["pranchas"]),
        }
        root.destroy()

    def _cancelar(ev=None):
        resultado["dados"] = None
        root.destroy()

    btn_trocar.configure(command=_trocar_edificio)
    btn_personalizar.configure(command=_toggle_personalizar)
    btn_modo_mover.configure(command=lambda: _definir_modo_ferramenta("mover"))
    btn_modo_nu.configure(command=lambda: _definir_modo_ferramenta(
        "mover" if estado["modo_ferramenta"] == "nao_utilizar" else "nao_utilizar"
    ))
    btn_limpar_nu.configure(command=_limpar_nao_utilizar)
    btn_gerar.configure(command=_confirmar)
    btn_cancel.configure(command=_cancelar)

    cb_formato.bind("<<ComboboxSelected>>", _on_formato_selecionado)
    ent_larg.bind("<KeyRelease>", _on_dimensao_digitada)
    ent_alt.bind("<KeyRelease>", _on_dimensao_digitada)
    cb_agrupar.bind("<<ComboboxSelected>>", _recalcular_e_desenhar)
    cb_ordem.bind("<<ComboboxSelected>>", _recalcular_e_desenhar)
    ent_folga.bind("<KeyRelease>", _recalcular_e_desenhar)
    ent_cols.bind("<KeyRelease>", _recalcular_e_desenhar)
    ent_linhas.bind("<KeyRelease>", _recalcular_e_desenhar)
    ent_nao_util.bind("<KeyRelease>", _recalcular_e_desenhar)
    ent_nome.bind("<KeyRelease>", lambda e: _atualizar_cabecalhos_status())
    chk_tab.configure(command=_recalcular_e_desenhar)

    # Eventos interativos do preview (zoom centrado no mouse, pan e arraste de desenhos)
    cv_prev.bind("<Button-1>", _on_prev_press_left)
    cv_prev.bind("<B1-Motion>", _on_prev_drag)
    cv_prev.bind("<ButtonRelease-1>", _on_prev_release)
    cv_prev.bind("<Button-2>", _on_prev_press_pan)
    cv_prev.bind("<B2-Motion>", _on_prev_drag)
    cv_prev.bind("<ButtonRelease-2>", _on_prev_release)
    cv_prev.bind("<Button-3>", _on_prev_press_pan)
    cv_prev.bind("<B3-Motion>", _on_prev_drag)
    cv_prev.bind("<ButtonRelease-3>", _on_prev_release)
    cv_prev.bind("<Motion>", _on_prev_hover)
    cv_prev.bind("<Enter>", lambda e: cv_prev.bind_all("<MouseWheel>", _on_prev_wheel))
    cv_prev.bind("<Leave>", lambda e: cv_prev.unbind_all("<MouseWheel>"))
    cv_prev.bind("<Configure>", lambda e: _redesenhar_atual())

    root.update_idletasks()
    w, h = 1100, 720
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
    root.bind("<Escape>", _cancelar)
    root.protocol("WM_DELETE_WINDOW", _cancelar)

    _definir_modo_ferramenta("mover")
    root.after(40, lambda: _carregar_edificio(pasta_inicial))
    root.mainloop()
    return resultado["dados"]


def pedir_config_montar(pasta_inicial: str = "") -> Optional[dict]:
    """Abre o dialogo de Montar Prancha em um processo pythonw.exe isolado."""
    py_exe = _localizar_pythonw()
    script_path = os.path.abspath(__file__)
    pasta_temp = os.environ.get("TEMP", _DIR_ATUAL)
    json_in = os.path.join(pasta_temp, f"g3_montar_in_{os.getpid()}.json")
    json_out = os.path.join(pasta_temp, f"g3_montar_out_{os.getpid()}.json")

    for p in (json_in, json_out):
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

    if py_exe and os.path.exists(script_path):
        try:
            with open(json_in, "w", encoding="utf-8") as f:
                json.dump({"pasta_inicial": pasta_inicial or ""}, f)
            creationflags = 0x08000000  # CREATE_NO_WINDOW
            subprocess.run(
                [py_exe, script_path, "--dialog-montar", json_in, json_out],
                cwd=_DIR_ATUAL,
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
            for p in (json_in, json_out):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass

    return _executar_dialogo_montar_tk(pasta_inicial=pasta_inicial)


# =============================================================================
# 8. Entry Point TQS EAG (Menu G3 Plugins / Painel Lateral)
# =============================================================================

def meucmd(eag, tqsjan):
    """Comando principal 'Montar Prancha' acionado pelo Painel Lateral ou menu G3 Plugins."""
    try:
        dwg = getattr(tqsjan, "dwg", None)
        caminho_aberto = _obter_caminho_dwg_aberto(dwg, tqsjan=tqsjan)
        eag.msg.PrintStatus("G3 Montar Prancha: abrindo configuracao...")

        res = pedir_config_montar(pasta_inicial=caminho_aberto)
        if not res:
            eag.msg.Print("G3 Montar Prancha: operacao cancelada.")
            eag.msg.PrintStatus("Montar Prancha cancelado.")
            return

        raiz = res["raiz"]
        cfg = ler_plantas_dat(raiz)

        if res.get("pranchas_editadas"):
            pranchas = pranchas_de_dict(res["pranchas_editadas"])
        else:
            desenhos = [DesenhoInfo(**d) for d in (res.get("desenhos") or [])]
            if not desenhos:
                eag.msg.Print("G3 Montar Prancha: nenhum desenho selecionado.")
                return
            pranchas = empacotar_pranchas(
                desenhos,
                cfg,
                nome_formato=res.get("formato") or cfg.formato_padrao,
                folga=float(res.get("folga", 2.0)),
                agrupar_por=res.get("agrupar_por", "pasta"),
                tabela_em_armacao=bool(res.get("tabela_em_armacao", True)),
                largura_custom=res.get("largura_custom"),
                altura_custom=res.get("altura_custom"),
                nao_utilizar=set(res.get("nao_utilizar") or []),
                ordenacao=res.get("ordenacao", "sequencial"),
            )

        if not pranchas:
            eag.msg.Print("G3 Montar Prancha: nenhuma prancha para gerar.")
            return

        pasta_gerais = os.path.join(raiz, "GERAIS")
        os.makedirs(pasta_gerais, exist_ok=True)
        nome_saida = res.get("nome_saida") or "G3_PRANCHAS"
        caminho_saida = os.path.join(pasta_gerais, nome_saida)

        arq_final = gerar_layout_dwg(
            caminho_saida,
            pranchas,
            cfg,
            cols_grade=int(res.get("cols_grade", 10)),
            linhas_grade=int(res.get("linhas_grade", 10)),
        )

        cnt_fmts: Dict[str, int] = {}
        for p in pranchas:
            cnt_fmts[p.formato.nome] = cnt_fmts.get(p.formato.nome, 0) + 1
        res_fmts = ", ".join(f"{v}x {k}" for k, v in sorted(cnt_fmts.items(), key=lambda kv: -kv[1]))
        eag.msg.Print("=" * 68)
        eag.msg.Print(_safe_latin1(
            f"G3 MONTAR PRANCHA: {len(pranchas)} prancha(s) ({res_fmts}) geradas!"
        ))
        for p in pranchas:
            tab_s = " +TAB" if p.incluir_tabela else ""
            eag.msg.Print(_safe_latin1(
                f"  PL{p.numero:<2d} | {p.formato.nome:<6s} | {p.grupo:<26s} | {len(p.desenhos):2d} des. | {p.aproveitamento_pct:5.1f}%{tab_s}"
            ))
        eag.msg.Print(_safe_latin1(f"Arquivo salvo em: {arq_final}"))
        eag.msg.Print(_safe_latin1(f"Para abrir: Gerais > Impressao > Editar Plantas > {nome_saida}"))
        eag.msg.Print("=" * 68)
        eag.msg.PrintStatus(_safe_latin1(f"Montar Prancha concluido: {len(pranchas)} pranchas em GERAIS\\{nome_saida}.DWG"))

    except Exception as e:
        try:
            eag.msg.Print(_safe_latin1(f"G3 Montar Prancha - Erro: {e}"))
        except Exception:
            pass
        if TQSUtil is not None:
            TQSUtil.ShowException(e)
        else:
            traceback.print_exc()


# =============================================================================
# 9. Execucao via Linha de Comando / Subprocesso de Dialogo
# =============================================================================

def main_cli():
    # Modo subprocesso de dialogo Tkinter isolado (chamado por pedir_config_montar)
    if len(sys.argv) >= 4 and sys.argv[1] == "--dialog-montar":
        json_in = sys.argv[2]
        json_out = sys.argv[3]
        pasta_ini = ""
        try:
            with open(json_in, "r", encoding="utf-8") as f:
                pasta_ini = (json.load(f) or {}).get("pasta_inicial", "")
        except Exception:
            pasta_ini = ""
        dados = _executar_dialogo_montar_tk(pasta_inicial=pasta_ini)
        if dados is not None:
            with open(json_out, "w", encoding="utf-8") as f:
                json.dump(dados, f, ensure_ascii=False)
        return

    # Modo preview rapido da UI direto pelo terminal
    if len(sys.argv) >= 2 and sys.argv[1] == "--ui":
        pasta_ini = sys.argv[2] if len(sys.argv) >= 3 else ""
        res = _executar_dialogo_montar_tk(pasta_inicial=pasta_ini)
        print("Resultado UI:", None if res is None else {k: (len(v) if k == "desenhos" else v) for k, v in res.items()})
        return

    import argparse

    parser = argparse.ArgumentParser(description="Montar Prancha G3 (Opcao A - EAGEDP)")
    parser.add_argument("edificio", help="Caminho da pasta raiz do edificio (ex: C:\\TQS\\TEST_SAMUEL)")
    parser.add_argument("--saida", default=None, help="Nome do arquivo de layout (sem .DWG) em GERAIS")
    parser.add_argument("--formato", default=None, help="Nome do formato (ex: A0, A1, A0G3)")
    parser.add_argument("--largura", type=float, default=None, help="Largura personalizada da prancha em cm")
    parser.add_argument("--altura", type=float, default=None, help="Altura personalizada da prancha em cm")
    parser.add_argument("--pastas", default=None, help="Pastas separadas por virgula (opcional)")
    parser.add_argument("--folga", type=float, default=2.0, help="Folga entre desenhos em cm")
    parser.add_argument("--cols", type=int, default=10, help="Numero de colunas da grade (padrao G3: 10)")
    parser.add_argument("--linhas", type=int, default=10, help="Numero de linhas da grade (padrao G3: 10)")
    parser.add_argument("--nao-utilizar", default="", help="Pranchas marcadas como NAO UTILIZAR (ex: '2,3')")
    parser.add_argument("--ordenacao", default="sequencial", choices=["sequencial", "otimizar"], help="Ordenacao dos desenhos")
    parser.add_argument("--sem-tabela", action="store_true", help="Nao reservar/inserir tabela de ferros")
    args = parser.parse_args()

    pasta_edf = os.path.abspath(args.edificio)
    cfg = ler_plantas_dat(pasta_edf)
    print(f"[PLANTAS.DAT] Formatos: {list(cfg.formatos.keys())} | Carimbo: {cfg.carimbo_w}x{cfg.carimbo_h} cm | Tabela: {cfg.tabela_w}x{cfg.tabela_h} cm")

    formato_escolhido = args.formato or ("A0G3" if "A0G3" in cfg.formatos else ("A0" if "A0" in cfg.formatos else cfg.formato_padrao))
    pastas_filtro = [p.strip() for p in args.pastas.split(",") if p.strip()] if args.pastas else None

    desenhos = escanear_edificio(pasta_edf, pastas_filtro=pastas_filtro)
    print(f"[SCAN] {len(desenhos)} desenhos validos encontrados em {pasta_edf}")
    if not desenhos:
        return

    pranchas = empacotar_pranchas(
        desenhos,
        cfg,
        nome_formato=formato_escolhido,
        folga=args.folga,
        agrupar_por="pasta",
        tabela_em_armacao=(not args.sem_tabela),
        largura_custom=args.largura,
        altura_custom=args.altura,
        nao_utilizar=parse_nao_utilizar(args.nao_utilizar),
        ordenacao=args.ordenacao,
    )

    print(f"\n[EMPACOTAMENTO] {len(pranchas)} pranchas ({formato_escolhido}) geradas:")
    for p in pranchas:
        exced = sum(1 for a in p.desenhos if a.alerta_excede)
        aviso = f" [!] {exced} excede formato" if exced else ""
        tab_s = " +TAB" if p.incluir_tabela else ""
        print(f"  PL{p.numero:<2d} | {p.grupo:<32s} | {len(p.desenhos):2d} desenhos | {p.aproveitamento_pct:5.1f}%{tab_s}{aviso}")

    pasta_gerais = os.path.join(pasta_edf, "GERAIS")
    os.makedirs(pasta_gerais, exist_ok=True)
    nome_saida = args.saida or "G3_TESTE_PRANCHAS"
    caminho_saida = os.path.join(pasta_gerais, nome_saida)

    arq_final = gerar_layout_dwg(caminho_saida, pranchas, cfg, cols_grade=args.cols, linhas_grade=args.linhas)
    print(f"\n[OK] Layout salvo em: {arq_final}")


if __name__ == "__main__":
    main_cli()
