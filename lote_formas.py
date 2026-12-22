# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - RODAR EM MAIS DE UM FOR (PROCESSAMENTO EM LOTE POR EDIFICIO)
================================================================================
Localiza automaticamente todos os arquivos FOR*.DWG do edificio atual (via
EDIFICIO.DAT / pasta raiz), abre uma janela moderna G3 em processo pythonw.exe
isolado para o usuario escolher:
  - Quais pavimentos (FOR*.DWG) processar
  - Quais acoes automaticas de Formas e Cortes executar em cada um
  - Se deseja criar backup automatico antes de salvar os arquivos em disco

O FOR que ja estiver aberto na janela atual do EAG e processado diretamente em
memoria (com g3_undo + Regen); os demais pavimentos sao abertos, processados e
salvos em disco via TQSDwg.Dwg().
================================================================================
"""

import os
import re
import sys
import json
import time
import shutil
import datetime
import importlib
import traceback
import subprocess

_DIR_ATUAL = os.path.dirname(os.path.abspath(__file__))
if _DIR_ATUAL not in sys.path:
    sys.path.insert(0, _DIR_ATUAL)

try:
    from TQS import TQSDwg, TQSUtil
except Exception:
    TQSDwg = None
    TQSUtil = None


ACOES_LOTE_FORMAS = [
    ("linha_de_corte", "Linha de Corte (automático)", "Fôrmas"),
    ("corrigir_vazios", "Corrigir Vazio e Indicador", "Fôrmas"),
    ("inverter_e_organizar", "Inverter e Organizar", "Fôrmas"),
    ("mudanca_secao_pilares", "Mudança de Seção Pilares", "Fôrmas"),
    ("pilares_poligonais", "Pilares Poligonais", "Fôrmas"),
    ("detalhe_eixo_pilar", "Detalhe Eixo Pilar", "Fôrmas"),
    ("arredondar_cotas", "Arredondar Valor Cota", "Fôrmas"),
    ("cortes_tudo", "Ações de Corte (Completo)", "Cortes"),
    ("cortes_pintar", "Cortes: Apenas Pintar", "Cortes"),
    ("cortes_cotar", "Cortes: Apenas Cotar", "Cortes"),
]

_PASTAS_IGNORADAS = {
    "arquitetura", "arquiteturas", "backup", "backups", "_g3_backup_lote",
    "espacial", "vigas", "pilares", "lajes", "escadas", "fundacoes",
    "plotagem", "relatorios", "temp", "tmp", "__pycache__",
}


def _norm_caminho(p):
    if not p:
        return ""
    ab = os.path.abspath(str(p).strip())
    if not ab.lower().endswith(".dwg"):
        ab_dwg = ab + ".dwg"
        if os.path.exists(ab_dwg):
            ab = ab_dwg
    return os.path.normcase(ab)


def _obter_caminho_dwg_aberto(dwg, tqsjan=None):
    for getter in (
        lambda: dwg.file.Name() if callable(getattr(dwg.file, "Name", None)) else None,
        lambda: getattr(dwg.file, "name", None),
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


def _localizar_raiz_edificio(caminho_inicial):
    """Sobe ate 6 niveis buscando a pasta raiz do edificio (EDIFICIO.DAT / RESEST.DAT / EDIFICIO.BDE)."""
    if not caminho_inicial:
        return ""
    atual = os.path.abspath(caminho_inicial)
    if os.path.isfile(atual):
        atual = os.path.dirname(atual)

    melhor = ""
    for _ in range(7):
        for marcador in ("RESEST.DAT", "EDIFICIO.BDE", "EDIFICIO.DAT"):
            if os.path.isfile(os.path.join(atual, marcador)):
                if marcador in ("RESEST.DAT", "EDIFICIO.BDE"):
                    return atual
                melhor = atual
        pai = os.path.dirname(atual)
        if not pai or pai == atual:
            break
        atual = pai
    return melhor or (os.path.dirname(os.path.abspath(caminho_inicial)) if os.path.isfile(caminho_inicial) else os.path.abspath(caminho_inicial))


def descobrir_fors_edificio(pasta_ou_dwg, caminho_aberto=""):
    """
    Descobre todos os arquivos FOR*.DWG nos pavimentos do edificio.
    Retorna (raiz_edificio, lista_itens) onde cada item e:
      {"pavimento": str, "arquivo": str, "caminho": str, "aberto": bool}
    """
    raiz = _localizar_raiz_edificio(pasta_ou_dwg)
    if not raiz or not os.path.isdir(raiz):
        return "", []

    norm_aberto = _norm_caminho(caminho_aberto)
    rx_for = re.compile(r"^for\d+\.dwg$", re.IGNORECASE)

    # Tenta ler ordem oficial de pavimentos do EDIFICIO.DAT via tabelas_formas
    ordem_pavs = {}
    try:
        import tabelas_formas
        dados = tabelas_formas.ler_dados_edificio(pasta_edificio_manual=raiz)
        for idx, p in enumerate(dados.get("pavimentos") or []):
            nm = str(p.get("nome_base") or p.get("nome") or "").strip().lower()
            if nm and nm not in ordem_pavs:
                ordem_pavs[nm] = idx
    except Exception:
        pass

    encontrados = []
    # Busca na raiz e 1 nivel de subpastas (pastas de pavimento do TQS)
    pastas_busca = [raiz]
    try:
        for entry in sorted(os.listdir(raiz)):
            full = os.path.join(raiz, entry)
            if os.path.isdir(full) and entry.lower() not in _PASTAS_IGNORADAS and not entry.startswith("."):
                pastas_busca.append(full)
    except Exception:
        pass

    vistos = set()
    for pasta in pastas_busca:
        try:
            arqs = sorted(os.listdir(pasta))
        except Exception:
            continue
        for fn in arqs:
            if not rx_for.match(fn):
                continue
            full_p = os.path.join(pasta, fn)
            norm_p = _norm_caminho(full_p)
            if norm_p in vistos:
                continue
            vistos.add(norm_p)
            pav = os.path.basename(pasta) if os.path.normcase(pasta) != os.path.normcase(raiz) else "Raiz"
            encontrados.append({
                "pavimento": pav,
                "arquivo": fn,
                "caminho": full_p,
                "aberto": bool(norm_aberto and norm_p == norm_aberto),
            })

    def _chave_ordem(it):
        pl = it["pavimento"].strip().lower()
        for nm, idx in ordem_pavs.items():
            if pl == nm or nm in pl or pl in nm:
                return (0, idx, it["arquivo"].lower())
        return (1, 999, it["pavimento"].lower() + "_" + it["arquivo"].lower())

    encontrados.sort(key=_chave_ordem)
    return raiz, encontrados


# ==============================================================================
# SHIM MINIMO DE EAG/JAN PARA EXECUCAO EM LOTE EM ARQUIVOS FECHADOS
# ==============================================================================
class _MiniMsg(object):
    def __init__(self, log_list):
        self._log = log_list

    def Print(self, txt):
        try:
            self._log.append(str(txt))
        except Exception:
            pass

    def PrintStatus(self, txt):
        pass


class _MiniLocate(object):
    def GetPoint(self, *_args, **_kwargs):
        # Em modo lote nao bloqueia pedindo clique manual (<Esc> = -1)
        return (-1, 0.0, 0.0)

    def GetSecondPoint(self, *_args, **_kwargs):
        return (-1, 0.0, 0.0)


class _MiniEag(object):
    def __init__(self, log_list):
        self.msg = _MiniMsg(log_list)
        self.locate = _MiniLocate()


class _MiniJan(object):
    def __init__(self, dwg, caminho_dwg):
        self.dwg = dwg
        self.name = caminho_dwg

    def Regen(self):
        pass


def _executar_acoes_em_dwg(dwg, eag_alvo, tqsjan_alvo, caminho_dwg, acoes_sel):
    """Executa a lista de acoes selecionadas em um unico DWG (aberto ou em disco)."""
    executadas = []

    if "linha_de_corte" in acoes_sel:
        import linha_de_corte
        importlib.reload(linha_de_corte)
        linha_de_corte.cmd_linha_de_corte(eag_alvo, tqsjan_alvo)
        executadas.append("linha_de_corte")

    if "corrigir_vazios" in acoes_sel:
        import corrigir_vazios
        importlib.reload(corrigir_vazios)
        corrigir_vazios.cmd_corrigir_vazios(eag_alvo, tqsjan_alvo)
        executadas.append("corrigir_vazios")

    if "inverter_e_organizar" in acoes_sel:
        import anti_sobreposicao, linha_de_corte, inversoes, organizar
        chave = "G3_MAX_DESLOC_PILAR"
        val_ant = os.environ.get(chave)
        os.environ[chave] = "75.0"
        try:
            importlib.reload(anti_sobreposicao)
            importlib.reload(linha_de_corte)
            importlib.reload(inversoes)
            inversoes.cmd_inversoes(eag_alvo, tqsjan_alvo)
            importlib.reload(organizar)
            organizar.cmd_organizar(eag_alvo, tqsjan_alvo)
        finally:
            if val_ant is None:
                os.environ.pop(chave, None)
            else:
                os.environ[chave] = val_ant
        executadas.append("inverter_e_organizar")

    if "mudanca_secao_pilares" in acoes_sel:
        import cotas_helper, mudanca_secao_pilares
        importlib.reload(cotas_helper)
        importlib.reload(mudanca_secao_pilares)
        mudanca_secao_pilares.cmd_detalhe_mudanca_secao_pilares(eag_alvo, tqsjan_alvo)
        executadas.append("mudanca_secao_pilares")

    if "pilares_poligonais" in acoes_sel:
        import cotas_helper, pilares_poligonais
        importlib.reload(cotas_helper)
        importlib.reload(pilares_poligonais)
        pilares_poligonais.cmd_detalhe_pilares_poligonais(eag_alvo, tqsjan_alvo)
        executadas.append("pilares_poligonais")

    if "detalhe_eixo_pilar" in acoes_sel:
        import cotas_helper, detalhe_eixo_pilar
        importlib.reload(cotas_helper)
        importlib.reload(detalhe_eixo_pilar)
        detalhe_eixo_pilar.cmd_detalhe_eixo_pilar(eag_alvo, tqsjan_alvo)
        executadas.append("detalhe_eixo_pilar")

    if "arredondar_cotas" in acoes_sel:
        import cotas_helper
        importlib.reload(cotas_helper)
        ipocots = [
            c for c in cotas_helper.coletar_cotas_existentes(dwg, nivel_cota=None)
            if c.get("tipo") == "IPOCOT"
        ]
        cotas_helper.aplicar_arredondamento_cotas(dwg, cotas_alvo=ipocots)
        executadas.append("arredondar_cotas")

    # Acoes da aba Cortes (consolidadas em uma unica chamada para evitar reprocessamento)
    acoes_corte_lista = []
    if "cortes_tudo" in acoes_sel:
        acoes_corte_lista = ["espelhar", "pintar", "textos_216", "base_cotaz", "cotas_vert", "nome_pav"]
    else:
        if "cortes_pintar" in acoes_sel:
            acoes_corte_lista.append("pintar")
        if "cortes_cotar" in acoes_sel:
            acoes_corte_lista.append("cotas_vert")

    if acoes_corte_lista:
        import cotas_helper, acoes_corte
        importlib.reload(cotas_helper)
        importlib.reload(acoes_corte)
        acoes_corte.executar_acoes_corte(
            dwg,
            tqsjan=tqsjan_alvo,
            caminho_dwg=caminho_dwg,
            acoes=acoes_corte_lista,
        )
        executadas.append("cortes")

    return executadas


def _norm_sem_ext(p):
    if not p:
        return ""
    return os.path.splitext(_norm_caminho(p))[0]


def _listar_janelas_eag_abertas():
    """Retorna dict {norm_sem_ext: hwnd} para todas as janelas EAGW visiveis abertas."""
    mapa = {}
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [EnumProc, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int

        def _cb(hwnd, _lp):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                n = user32.GetWindowTextLengthW(hwnd)
                if n <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                tit = buf.value or ""
                if not tit.upper().startswith("EAG - ["):
                    return True
                ini = tit.find("[")
                fim = tit.rfind("]")
                if ini < 0 or fim <= ini:
                    return True
                dentro = tit[ini + 1:fim].strip()
                # Ex: "Projeto XYZ - 0001 - C:\TQS\...\Superior\FOR0004"
                partes = dentro.split(" - ")
                cand = partes[-1].strip() if partes else dentro
                if cand and ("\\" in cand or "/" in cand or ":" in cand):
                    chave = _norm_sem_ext(cand)
                    if chave:
                        mapa[chave] = int(hwnd)
            except Exception:
                pass
            return True

        user32.EnumWindows(EnumProc(_cb), 0)
    except Exception:
        pass
    return mapa


def _localizar_python_cli():
    """Localiza python.exe (ou pythonw.exe) para rodar o worker de arquivos fechados."""
    for nome in ("python.exe", "pythonw.exe"):
        cand = os.path.join(os.path.dirname(sys.executable), nome)
        if os.path.exists(cand) and "eag" not in os.path.basename(cand).lower():
            return cand
    for nome in ("python", "pythonw"):
        found = shutil.which(nome)
        if found and os.path.exists(found):
            return found
    for ver in ("Python313", "Python314", "Python312", "Python311"):
        for base in (
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", ver),
            os.path.join("C:\\", ver),
        ):
            for nome in ("python.exe", "pythonw.exe"):
                p = os.path.join(base, nome)
                if os.path.exists(p):
                    return p
    return ""


def _executar_em_dwg_fechado_subprocesso(arq_dwg, acoes_sel):
    """Abre, processa e salva um FOR fechado em disco usando um processo Python limpo."""
    py_exe = _localizar_python_cli()
    script_path = os.path.abspath(__file__)
    if not py_exe or not os.path.exists(script_path):
        return False, "Python nao encontrado para processar arquivo fechado."

    pasta_temp = os.environ.get("TEMP", _DIR_ATUAL)
    uid = "%d_%d" % (os.getpid(), int(time.time() * 1000))
    in_p = os.path.join(pasta_temp, "g3_lote_wrk_in_%s.json" % uid)
    out_p = os.path.join(pasta_temp, "g3_lote_wrk_out_%s.json" % uid)
    try:
        with open(in_p, "w", encoding="utf-8") as f:
            json.dump({"caminho": arq_dwg, "acoes": list(acoes_sel)}, f)
        proc = subprocess.run(
            [py_exe, script_path, "--worker-fechado", in_p, out_p],
            cwd=_DIR_ATUAL,
            creationflags=0x08000000,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if os.path.exists(out_p):
            with open(out_p, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if dados.get("ok"):
                return True, ""
            return False, str(dados.get("erro") or "Erro desconhecido no worker.")
        err_txt = (proc.stderr or proc.stdout or "").strip()
        return False, (err_txt[-180:] if err_txt else "Worker encerrou sem resposta (code %d)." % proc.returncode)
    except Exception as ex:
        return False, str(ex)
    finally:
        for p in (in_p, out_p):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass


def _localizar_pasta_gerais(raiz_edificio):
    """Localiza (ou cria) a pasta GERAIS na raiz do edificio."""
    if not raiz_edificio or not os.path.isdir(raiz_edificio):
        return ""
    try:
        for entry in os.listdir(raiz_edificio):
            full = os.path.join(raiz_edificio, entry)
            if os.path.isdir(full) and entry.strip().lower() == "gerais":
                return full
    except Exception:
        pass
    destino = os.path.join(raiz_edificio, "GERAIS")
    try:
        os.makedirs(destino, exist_ok=True)
        return destino
    except Exception:
        return ""


def _copiar_para_gerais(arq_dwg, pasta_gerais, pav_nm):
    """Copia o DWG para a pasta GERAIS com o nome 'Forma do <pavimento>.DWG'."""
    if not pasta_gerais or not arq_dwg or not os.path.exists(arq_dwg):
        return ""
    pav_limpo = re.sub(r'[<>:"/\\|?*]+', "_", str(pav_nm or "").strip()) or "Pavimento"
    nome_dest = "Forma do %s.DWG" % pav_limpo
    dest = os.path.join(pasta_gerais, nome_dest)
    shutil.copy2(arq_dwg, dest)
    return nome_dest


def _enviar_lote_para_outra_janela(hwnd, acoes_sel=None, modo="executar", enviar_gerais=False, pasta_gerais="", timeout_s=90.0):
    """Envia acoes (ou comando de desfazer) para outra janela EAGW aberta via ponte."""
    try:
        import ctypes
        import painel_lateral
        ponte_id = painel_lateral._encontrar_menu_id(hwnd, "Painel Lateral (Ativar/Desativar)")
        if not ponte_id:
            return False, "Menu 'G3 Plugins' nao encontrado na outra janela EAG."

        pasta_temp = os.environ.get("TEMP", _DIR_ATUAL)
        uid = "%d_%d" % (os.getpid(), int(time.time() * 1000))
        done_p = os.path.join(pasta_temp, "g3_lote_remoto_done_%s.json" % uid)
        rem_p = os.path.join(pasta_temp, "g3_lote_remoto.json")
        disp_p = getattr(painel_lateral, "DISPATCH_FILE", os.path.join(pasta_temp, "g3_painel_dispatch.json"))

        if os.path.exists(done_p):
            try:
                os.remove(done_p)
            except Exception:
                pass

        with open(rem_p, "w", encoding="utf-8") as f:
            json.dump({
                "modo": modo,
                "acoes": list(acoes_sel or []),
                "enviar_gerais": bool(enviar_gerais),
                "pasta_gerais": pasta_gerais or "",
                "done_file": done_p,
                "ts": time.time(),
            }, f)
        with open(disp_p, "w", encoding="utf-8") as f:
            json.dump({"cmd": "Formas", "ts": time.time()}, f)

        ctypes.windll.user32.PostMessageW(hwnd, 0x0111, ponte_id, 0)

        t0 = time.time()
        while (time.time() - t0) < timeout_s:
            if os.path.exists(done_p):
                time.sleep(0.05)
                try:
                    with open(done_p, "r", encoding="utf-8") as f:
                        res = json.load(f)
                    try:
                        os.remove(done_p)
                    except Exception:
                        pass
                    if res.get("ok"):
                        return True, ""
                    return False, str(res.get("erro") or "Erro na janela remota.")
                except Exception:
                    pass
            time.sleep(0.15)
        try:
            if os.path.exists(rem_p):
                os.remove(rem_p)
        except Exception:
            pass
        return False, "Tempo esgotado aguardando a outra janela do EAG responder."
    except Exception as ex:
        return False, str(ex)


def cmd_executar_remoto(eag, tqsjan):
    """Executado dentro de outra janela EAGW aberta quando acionado pelo lote."""
    pasta_temp = os.environ.get("TEMP", _DIR_ATUAL)
    rem_p = os.path.join(pasta_temp, "g3_lote_remoto.json")
    done_p = ""
    try:
        if not os.path.exists(rem_p):
            return
        with open(rem_p, "r", encoding="utf-8") as f:
            dados = json.load(f)
        try:
            os.remove(rem_p)
        except Exception:
            pass
        if (time.time() - float(dados.get("ts") or 0.0)) > 60.0:
            return
        modo = str(dados.get("modo") or "executar").strip().lower()
        acoes_sel = dados.get("acoes") or []
        enviar_gerais = bool(dados.get("enviar_gerais", False))
        pasta_gerais = dados.get("pasta_gerais") or ""
        done_p = dados.get("done_file") or ""
        dwg = tqsjan.dwg
        caminho = _obter_caminho_dwg_aberto(dwg, tqsjan=tqsjan)

        if modo == "desfazer":
            import g3_undo
            importlib.reload(g3_undo)
            g3_undo.desfazer_ultimo(eag, tqsjan)
            try:
                tqsjan.Regen()
            except Exception:
                pass
            if done_p:
                with open(done_p, "w", encoding="utf-8") as f:
                    json.dump({"ok": True}, f)
            return

        if acoes_sel:
            snap = None
            g3_undo_mod = None
            try:
                import g3_undo as g3_undo_mod
                snap = g3_undo_mod.capturar_snapshot(dwg)
            except Exception:
                g3_undo_mod = None

            _executar_acoes_em_dwg(dwg, eag, tqsjan, caminho, acoes_sel)

            if g3_undo_mod is not None and snap is not None:
                try:
                    g3_undo_mod.registrar_diff(dwg, tqsjan, snap, "Lote FOR (" + ", ".join(acoes_sel) + ")")
                except Exception:
                    pass
            try:
                tqsjan.Regen()
            except Exception:
                pass

        if enviar_gerais and pasta_gerais and caminho:
            try:
                dwg.file.Save()
            except Exception:
                pass
            pav_nm = os.path.basename(os.path.dirname(caminho))
            _copiar_para_gerais(caminho, pasta_gerais, pav_nm)

        try:
            if acoes_sel:
                eag.msg.Print("G3 Plugins [Lote FOR]: acoes aplicadas neste FOR (%s)." % ", ".join(acoes_sel))
            elif enviar_gerais:
                eag.msg.Print("G3 Plugins [Lote FOR]: forma enviada para GERAIS.")
        except Exception:
            pass

        if done_p:
            with open(done_p, "w", encoding="utf-8") as f:
                json.dump({"ok": True}, f)
    except Exception as ex:
        if done_p:
            try:
                with open(done_p, "w", encoding="utf-8") as f:
                    json.dump({"ok": False, "erro": str(ex)}, f)
            except Exception:
                pass


def _caminho_manifesto_undo_lote():
    pasta_temp = os.environ.get("TEMP", _DIR_ATUAL)
    return os.path.join(pasta_temp, "g3_lote_ultimo.json")


def executar_lote_fors(eag, tqsjan, raiz_edificio, caminhos_fors, acoes_sel, fazer_backup=False, enviar_gerais=False):
    """
    Executa as acoes selecionadas em todos os caminhos_fors e, se marcado,
    copia cada forma modificada para GERAIS como 'Forma do <pavimento>.DWG'.
    Trata 3 cenarios automaticamente:
      1. FOR aberto nesta janela EAG -> roda em memoria + g3_undo + Regen (+ Save e copia p/ GERAIS)
      2. FOR aberto em outra janela EAG -> despacha para a outra janela EAG (+ Save e copia p/ GERAIS)
      3. FOR fechado em disco -> roda em subprocesso Python limpo (+ copia p/ GERAIS)
    Retorna dict com ok, erros, pasta_backup, pasta_gerais, enviados_gerais.
    """
    dwg_aberto = getattr(tqsjan, "dwg", None) if tqsjan is not None else None
    caminho_aberto = _obter_caminho_dwg_aberto(dwg_aberto, tqsjan=tqsjan) if dwg_aberto is not None else ""
    norm_aberto_se = _norm_sem_ext(caminho_aberto)
    janelas_eag = _listar_janelas_eag_abertas()

    ts_dir = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    pasta_backup = ""
    if fazer_backup and raiz_edificio and os.path.isdir(raiz_edificio):
        pasta_backup = os.path.join(raiz_edificio, "_g3_backup_lote", ts_dir)
        try:
            os.makedirs(pasta_backup, exist_ok=True)
        except Exception:
            pasta_backup = ""

    pasta_gerais = _localizar_pasta_gerais(raiz_edificio) if enviar_gerais else ""
    enviados_gerais = []

    # Pasta temporaria silenciosa para permitir "Desfazer nas formas" em arquivos fechados
    pasta_temp = os.environ.get("TEMP", _DIR_ATUAL)
    pasta_undo_tmp = os.path.join(pasta_temp, "g3_lote_undo", ts_dir)

    ok_lista = []
    erros_lista = []
    itens_undo = []

    for arq_dwg in caminhos_fors:
        norm_p_se = _norm_sem_ext(arq_dwg)
        pav_nm = os.path.basename(os.path.dirname(arq_dwg))
        arq_nm = os.path.basename(arq_dwg)
        rotulo = "%s/%s" % (pav_nm, arq_nm)

        # Caso 1: e o DWG atualmente aberto nesta janela do EAG
        if dwg_aberto is not None and norm_aberto_se and norm_p_se == norm_aberto_se:
            try:
                if acoes_sel:
                    snap = None
                    g3_undo_mod = None
                    try:
                        import g3_undo as g3_undo_mod
                        snap = g3_undo_mod.capturar_snapshot(dwg_aberto)
                    except Exception:
                        g3_undo_mod = None

                    _executar_acoes_em_dwg(dwg_aberto, eag, tqsjan, arq_dwg, acoes_sel)

                    if g3_undo_mod is not None and snap is not None:
                        try:
                            g3_undo_mod.registrar_diff(dwg_aberto, tqsjan, snap, "Lote FOR (" + ", ".join(acoes_sel) + ")")
                        except Exception:
                            pass
                    try:
                        tqsjan.Regen()
                    except Exception:
                        pass
                    itens_undo.append({"caminho": arq_dwg, "tipo": "aberto", "copia_undo": ""})

                if pasta_gerais:
                    try:
                        dwg_aberto.file.Save()
                    except Exception:
                        pass
                    nm_g = _copiar_para_gerais(arq_dwg, pasta_gerais, pav_nm)
                    if nm_g:
                        enviados_gerais.append(nm_g)

                ok_lista.append(rotulo + " (aberto)")
            except Exception as ex:
                erros_lista.append((rotulo, str(ex)))
            continue

        # Caso 2: esta aberto em OUTRA janela do EAG -> executa ao vivo na outra janela!
        hwnd_outro = janelas_eag.get(norm_p_se)
        if hwnd_outro:
            ok_rem, err_rem = _enviar_lote_para_outra_janela(
                hwnd_outro, acoes_sel, modo="executar",
                enviar_gerais=bool(pasta_gerais), pasta_gerais=pasta_gerais
            )
            if ok_rem:
                ok_lista.append(rotulo + " (outra janela)")
                if acoes_sel:
                    itens_undo.append({"caminho": arq_dwg, "tipo": "outra_janela", "copia_undo": ""})
                if pasta_gerais:
                    pav_limpo = re.sub(r'[<>:"/\\|?*]+', "_", str(pav_nm or "").strip()) or "Pavimento"
                    enviados_gerais.append("Forma do %s.DWG" % pav_limpo)
            else:
                erros_lista.append((rotulo, err_rem))
            continue

        # Caso 3: FOR fechado em disco -> copia temporaria de undo + backup opcional + subprocesso limpo
        try:
            if acoes_sel:
                bk_nome = "%s_%s" % (pav_nm.replace(" ", "_"), arq_nm)
                copia_undo = ""
                if os.path.exists(arq_dwg):
                    try:
                        os.makedirs(pasta_undo_tmp, exist_ok=True)
                        copia_undo = os.path.join(pasta_undo_tmp, bk_nome)
                        shutil.copy2(arq_dwg, copia_undo)
                    except Exception:
                        copia_undo = ""
                    if pasta_backup:
                        shutil.copy2(arq_dwg, os.path.join(pasta_backup, bk_nome))

                ok_sub, err_sub = _executar_em_dwg_fechado_subprocesso(arq_dwg, acoes_sel)
                if not ok_sub:
                    erros_lista.append((rotulo, err_sub))
                    continue
                itens_undo.append({"caminho": arq_dwg, "tipo": "fechado", "copia_undo": copia_undo})

            if pasta_gerais:
                nm_g = _copiar_para_gerais(arq_dwg, pasta_gerais, pav_nm)
                if nm_g:
                    enviados_gerais.append(nm_g)

            ok_lista.append(rotulo)
        except Exception as ex:
            erros_lista.append((rotulo, str(ex)))

    # Registra manifesto do ultimo lote para "Desfazer nas formas"
    if itens_undo:
        try:
            with open(_caminho_manifesto_undo_lote(), "w", encoding="utf-8") as f:
                json.dump({
                    "ts": time.time(),
                    "acoes": list(acoes_sel),
                    "pasta_undo_tmp": pasta_undo_tmp if os.path.isdir(pasta_undo_tmp) else "",
                    "itens": itens_undo,
                }, f)
        except Exception:
            pass

    return {
        "ok": ok_lista,
        "erros": erros_lista,
        "pasta_backup": pasta_backup,
        "pasta_gerais": pasta_gerais,
        "enviados_gerais": enviados_gerais,
    }


def desfazer_lote_fors(eag, tqsjan):
    """Desfaz o ultimo processamento em lote em todos os FORs (abertos e fechados)."""
    manif_p = _caminho_manifesto_undo_lote()
    if not os.path.exists(manif_p):
        return {"ok": [], "erros": [("Lote", "Nenhum processamento em lote recente para desfazer.")]}

    try:
        with open(manif_p, "r", encoding="utf-8") as f:
            manif = json.load(f)
    except Exception as ex:
        return {"ok": [], "erros": [("Lote", "Falha ao ler historico do lote: %s" % ex)]}

    itens = manif.get("itens") or []
    pasta_undo_tmp = manif.get("pasta_undo_tmp") or ""

    dwg_aberto = getattr(tqsjan, "dwg", None) if tqsjan is not None else None
    caminho_aberto = _obter_caminho_dwg_aberto(dwg_aberto, tqsjan=tqsjan) if dwg_aberto is not None else ""
    norm_aberto_se = _norm_sem_ext(caminho_aberto)
    janelas_eag = _listar_janelas_eag_abertas()

    ok_lista = []
    erros_lista = []

    for it in itens:
        arq_dwg = it.get("caminho") or ""
        copia_undo = it.get("copia_undo") or ""
        if not arq_dwg:
            continue
        norm_p_se = _norm_sem_ext(arq_dwg)
        pav_nm = os.path.basename(os.path.dirname(arq_dwg))
        arq_nm = os.path.basename(arq_dwg)
        rotulo = "%s/%s" % (pav_nm, arq_nm)

        # 1. Aberto nesta janela EAG
        if dwg_aberto is not None and norm_aberto_se and norm_p_se == norm_aberto_se:
            try:
                import g3_undo
                importlib.reload(g3_undo)
                g3_undo.desfazer_ultimo(eag, tqsjan)
                try:
                    tqsjan.Regen()
                except Exception:
                    pass
                ok_lista.append(rotulo + " (aberto)")
            except Exception as ex:
                erros_lista.append((rotulo, str(ex)))
            continue

        # 2. Aberto em outra janela EAG
        hwnd_outro = janelas_eag.get(norm_p_se)
        if hwnd_outro:
            ok_rem, err_rem = _enviar_lote_para_outra_janela(hwnd_outro, modo="desfazer")
            if ok_rem:
                ok_lista.append(rotulo + " (outra janela)")
            else:
                erros_lista.append((rotulo, err_rem))
            continue

        # 3. Fechado em disco -> restaura copia temporaria de undo
        if copia_undo and os.path.exists(copia_undo):
            try:
                shutil.copy2(copia_undo, arq_dwg)
                ok_lista.append(rotulo)
            except Exception as ex:
                erros_lista.append((rotulo, str(ex)))
        else:
            erros_lista.append((rotulo, "FOR foi fechado depois do lote (abra-o ou restaure manualmente)."))

    # Limpa manifesto apos desfazer
    try:
        if os.path.exists(manif_p):
            os.remove(manif_p)
    except Exception:
        pass
    if pasta_undo_tmp and os.path.isdir(pasta_undo_tmp):
        try:
            shutil.rmtree(pasta_undo_tmp, ignore_errors=True)
        except Exception:
            pass

    return {"ok": ok_lista, "erros": erros_lista}


def cmd_desfazer_lote(eag, tqsjan):
    """Entry point do botao 'Desfazer nas formas' no Painel Lateral."""
    try:
        eag.msg.PrintStatus("Desfazendo ultimo lote nas formas...")
        res = desfazer_lote_fors(eag, tqsjan)
        n_ok = len(res["ok"])
        total = n_ok + len(res["erros"])
        if n_ok > 0:
            eag.msg.Print("G3 Plugins [Desfazer Lote]: %d/%d FOR(s) desfeito(s)!" % (n_ok, total))
            eag.msg.Print("  OK: " + ", ".join(res["ok"]))
            eag.msg.PrintStatus("Desfazer nas formas concluido (%d/%d OK)!" % (n_ok, total))
        else:
            eag.msg.Print("G3 Plugins [Desfazer Lote]: nenhum FOR desfeito.")
            eag.msg.PrintStatus("Nenhum lote recente para desfazer.")
        for rot, err in res["erros"]:
            eag.msg.Print("  AVISO [%s]: %s" % (rot, err))
    except Exception as e:
        traceback.print_exc()
        try:
            TQSUtil.ShowException(e)
        except Exception:
            pass


# ==============================================================================
# INTERFACE GRAFICA G3 EM PROCESSO ISOLADO (pythonw.exe --dialog-lote)
# ==============================================================================
def _localizar_pythonw():
    cand = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if os.path.exists(cand):
        return cand
    found = shutil.which("pythonw")
    if found and os.path.exists(found):
        return found
    for ver in ("Python313", "Python314", "Python312", "Python311"):
        for base in (
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", ver),
            os.path.join("C:\\", ver),
        ):
            p = os.path.join(base, "pythonw.exe")
            if os.path.exists(p):
                return p
    return sys.executable


def _executar_dialogo_lote_tk(pasta_inicial="", caminho_aberto=""):
    import tkinter as tk
    from tkinter import filedialog

    resultado = {"dados": None}

    C_BG_TOP = "#e6f2ff"
    C_WHITE = "#ffffff"
    C_CARD = "#f8fbff"
    C_CARD_HOVER = "#eef6ff"
    C_CARD_SEL = "#eff6ff"
    C_BORDER = "#cfe4fc"
    C_BORDER_SEL = "#2563eb"
    C_ACCENT = "#2563eb"
    C_ACCENT_DARK = "#1d4ed8"
    C_TEXT = "#0f172a"
    C_MUTED = "#475569"
    C_SUBTLE = "#64748b"

    root = tk.Tk()
    root.title("G3 Plugins - Rodar em Várias Fôrmas")
    root.configure(bg=C_WHITE)
    root.resizable(False, False)
    root.attributes("-topmost", True)

    logo_img = None
    logo_path = os.path.join(_DIR_ATUAL, "logo_g3.png")
    if os.path.exists(logo_path):
        try:
            from PIL import Image, ImageTk
            im = Image.open(logo_path).convert("RGBA")
            im.thumbnail((30, 30), Image.LANCZOS)
            logo_img = ImageTk.PhotoImage(im, master=root)
        except Exception:
            logo_img = None

    estado_ui = {
        "raiz": "",
        "fors": [],
        "sel_fors": {},
        "sel_acoes": {k: False for k, _, _ in ACOES_LOTE_FORMAS},
        "backup": tk.BooleanVar(value=False),
        "enviar_gerais": tk.BooleanVar(value=False),
    }

    # --- CABECALHO ---
    hdr = tk.Frame(root, bg=C_BG_TOP, padx=18, pady=11)
    hdr.pack(fill="x")

    if logo_img is not None:
        lbox = tk.Frame(hdr, bg=C_WHITE, padx=3, pady=3, highlightthickness=1, highlightbackground=C_BORDER)
        lbox.pack(side="left", padx=(0, 11))
        lbl_l = tk.Label(lbox, image=logo_img, bg=C_WHITE)
        lbl_l.image = logo_img
        lbl_l.pack()
    else:
        tk.Label(
            hdr, text="G3", bg=C_ACCENT, fg=C_WHITE,
            font=("Segoe UI", 10, "bold"), width=3, pady=4
        ).pack(side="left", padx=(0, 11))

    tbox = tk.Frame(hdr, bg=C_BG_TOP)
    tbox.pack(side="left", fill="x", expand=True)
    tk.Label(
        tbox, text="Rodar em Várias Fôrmas", bg=C_BG_TOP, fg=C_TEXT,
        font=("Segoe UI", 12, "bold"), anchor="w"
    ).pack(fill="x")
    lbl_pasta = tk.Label(
        tbox, text="Edifício: —", bg=C_BG_TOP, fg=C_ACCENT,
        font=("Segoe UI", 8), anchor="w"
    )
    lbl_pasta.pack(fill="x", pady=(1, 0))

    btn_pasta = tk.Button(
        hdr, text="Trocar pasta...", bg=C_WHITE, fg=C_ACCENT,
        activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
        relief="flat", bd=0, padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_pasta.pack(side="right", padx=(10, 0))

    tk.Frame(root, bg=C_BORDER, height=1).pack(fill="x")

    # --- CORPO EM 2 COLUNAS ---
    body = tk.Frame(root, bg=C_WHITE, padx=18, pady=12)
    body.pack(fill="both", expand=True)
    body.grid_columnconfigure(0, weight=10, uniform="col")
    body.grid_columnconfigure(1, weight=11, uniform="col")
    body.grid_rowconfigure(0, weight=1)

    # COLUNA ESQUERDA: PAVIMENTOS (FOR*.DWG)
    col_esq = tk.Frame(body, bg=C_WHITE)
    col_esq.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

    hdr_esq = tk.Frame(col_esq, bg=C_WHITE)
    hdr_esq.pack(fill="x", pady=(0, 6))
    tk.Label(
        hdr_esq, text="1. PAVIMENTOS (FOR*.DWG)", bg=C_WHITE, fg=C_SUBTLE,
        font=("Segoe UI", 8, "bold")
    ).pack(side="left")
    btn_all_fors = tk.Button(
        hdr_esq, text="Limpar", bg=C_WHITE, fg=C_ACCENT,
        activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
        relief="flat", bd=0, font=("Segoe UI", 8, "bold"), cursor="hand2"
    )
    btn_all_fors.pack(side="right")

    fors_box = tk.Frame(col_esq, bg=C_CARD, highlightthickness=1, highlightbackground=C_BORDER)
    fors_box.pack(fill="both", expand=True)

    fors_scroll = tk.Scrollbar(fors_box, orient="vertical")
    fors_scroll.pack(side="right", fill="y")
    fors_canvas = tk.Canvas(fors_box, bg=C_CARD, highlightthickness=0, bd=0, width=10, height=320)
    fors_scroll.configure(command=fors_canvas.yview)
    fors_inner = tk.Frame(fors_canvas, bg=C_CARD, padx=8, pady=8)
    fors_inner.bind("<Configure>", lambda e: fors_canvas.configure(scrollregion=fors_canvas.bbox("all")))
    fors_win = fors_canvas.create_window((0, 0), window=fors_inner, anchor="nw")
    fors_canvas.bind("<Configure>", lambda e: fors_canvas.itemconfigure(fors_win, width=e.width))
    fors_canvas.configure(yscrollcommand=fors_scroll.set)
    fors_canvas.pack(side="left", fill="both", expand=True)

    chk_gerais = tk.Checkbutton(
        col_esq,
        text="Enviar para Gerais (Forma do pavimento)",
        variable=estado_ui["enviar_gerais"],
        bg=C_WHITE, fg=C_TEXT, activebackground=C_WHITE,
        selectcolor=C_WHITE, font=("Segoe UI", 8, "bold"), anchor="w", cursor="hand2"
    )
    chk_gerais.pack(fill="x", pady=(7, 0))

    # COLUNA DIREITA: ACOES
    col_dir = tk.Frame(body, bg=C_WHITE)
    col_dir.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

    hdr_dir = tk.Frame(col_dir, bg=C_WHITE)
    hdr_dir.pack(fill="x", pady=(0, 6))
    tk.Label(
        hdr_dir, text="2. AÇÕES PARA EXECUTAR", bg=C_WHITE, fg=C_SUBTLE,
        font=("Segoe UI", 8, "bold")
    ).pack(side="left")
    btn_all_ac = tk.Button(
        hdr_dir, text="Selecionar tudo", bg=C_WHITE, fg=C_ACCENT,
        activebackground=C_CARD_HOVER, activeforeground=C_ACCENT_DARK,
        relief="flat", bd=0, font=("Segoe UI", 8, "bold"), cursor="hand2"
    )
    btn_all_ac.pack(side="right")

    ac_box = tk.Frame(col_dir, bg=C_CARD, highlightthickness=1, highlightbackground=C_BORDER)
    ac_box.pack(fill="both", expand=True)

    ac_scroll = tk.Scrollbar(ac_box, orient="vertical")
    ac_scroll.pack(side="right", fill="y")
    ac_canvas = tk.Canvas(ac_box, bg=C_CARD, highlightthickness=0, bd=0, width=10, height=320)
    ac_scroll.configure(command=ac_canvas.yview)
    ac_inner = tk.Frame(ac_canvas, bg=C_CARD, padx=8, pady=6)
    ac_inner.bind("<Configure>", lambda e: ac_canvas.configure(scrollregion=ac_canvas.bbox("all")))
    ac_win = ac_canvas.create_window((0, 0), window=ac_inner, anchor="nw")
    ac_canvas.bind("<Configure>", lambda e: ac_canvas.itemconfigure(ac_win, width=e.width))
    ac_canvas.configure(yscrollcommand=ac_scroll.set)
    ac_canvas.pack(side="left", fill="both", expand=True)

    def _on_mousewheel(ev):
        try:
            delta = -1 if ev.delta > 0 else 1
            if ev.x_root >= ac_box.winfo_rootx():
                ac_canvas.yview_scroll(delta * 2, "units")
            else:
                fors_canvas.yview_scroll(delta * 2, "units")
        except Exception:
            pass

    root.bind_all("<MouseWheel>", _on_mousewheel)

    # --- RODAPE ---
    tk.Frame(root, bg=C_BORDER, height=1).pack(fill="x")
    foot = tk.Frame(root, bg=C_BG_TOP, padx=18, pady=10)
    foot.pack(fill="x")

    lbl_resumo = tk.Label(
        foot, text="Selecione ao menos 1 FOR e 1 ação", bg=C_BG_TOP, fg=C_MUTED,
        font=("Segoe UI", 8, "bold"), anchor="w"
    )
    lbl_resumo.pack(side="left")

    cards_fors_w = {}
    cards_ac_w = {}

    def _atualizar_rodape():
        nf = sum(1 for it in estado_ui["fors"] if estado_ui["sel_fors"].get(it["caminho"]))
        na = sum(1 for k, _, _ in ACOES_LOTE_FORMAS if estado_ui["sel_acoes"].get(k))
        gerais_on = bool(estado_ui["enviar_gerais"].get())
        btn_all_fors.configure(text="Limpar" if (estado_ui["fors"] and nf == len(estado_ui["fors"])) else "Selecionar tudo")
        btn_all_ac.configure(text="Limpar" if na == len(ACOES_LOTE_FORMAS) else "Selecionar tudo")
        if nf > 0 and (na > 0 or gerais_on):
            if na > 0 and gerais_on:
                lbl_resumo.configure(text="%d FOR(s)  ×  %d ação(ões) + Gerais" % (nf, na), fg=C_ACCENT)
            elif na > 0:
                lbl_resumo.configure(text="%d FOR(s)  ×  %d ação(ões)" % (nf, na), fg=C_ACCENT)
            else:
                lbl_resumo.configure(text="%d FOR(s)  →  Enviar para Gerais" % nf, fg=C_ACCENT)
            btn_exec.configure(bg=C_ACCENT, fg=C_WHITE, state="normal")
        else:
            lbl_resumo.configure(text="Selecione ao menos 1 FOR e 1 ação", fg=C_SUBTLE)
            btn_exec.configure(bg="#cbd5e1", fg="#f8fafc", state="disabled")

    chk_gerais.configure(command=_atualizar_rodape)

    def _estilizar_item(wdict, sel, hover=False):
        bg = C_CARD_SEL if sel else (C_CARD_HOVER if hover else C_WHITE)
        bd = C_BORDER_SEL if sel else ("#93c5fd" if hover else C_BORDER)
        wdict["frame"].configure(bg=bg, highlightbackground=bd)
        for lb in wdict["labels"]:
            lb.configure(bg=bg)
        wdict["chk"].configure(
            bg=C_ACCENT if sel else C_WHITE,
            fg=C_WHITE,
            highlightbackground=C_ACCENT if sel else "#cbd5e1",
        )

    def _carregar_pasta(pasta_alvo):
        for ch in fors_inner.winfo_children():
            ch.destroy()
        cards_fors_w.clear()

        raiz, lista = descobrir_fors_edificio(pasta_alvo, caminho_aberto=caminho_aberto)
        estado_ui["raiz"] = raiz
        estado_ui["fors"] = lista
        estado_ui["sel_fors"] = {it["caminho"]: True for it in lista}

        nm_ed = os.path.basename(raiz) if raiz else "Nenhuma pasta selecionada"
        lbl_pasta.configure(text="Edifício: %s  (%d FOR encontrado(s))" % (nm_ed, len(lista)))

        if not lista:
            tk.Label(
                fors_inner,
                text="Nenhum arquivo FOR*.DWG encontrado nesta pasta.\nUse 'Trocar pasta...' acima para apontar a pasta do edifício.",
                bg=C_CARD, fg=C_MUTED, font=("Segoe UI", 8), justify="left", wraplength=270
            ).pack(fill="x", pady=12)
        else:
            for it in lista:
                cam = it["caminho"]
                row = tk.Frame(
                    fors_inner, bg=C_CARD_SEL, padx=9, pady=6, cursor="hand2",
                    highlightthickness=1, highlightbackground=C_BORDER_SEL
                )
                row.pack(fill="x", pady=(0, 5))

                chk = tk.Label(
                    row, text="✓", bg=C_ACCENT, fg=C_WHITE,
                    font=("Segoe UI", 8, "bold"), width=2, cursor="hand2",
                    highlightthickness=1, highlightbackground=C_ACCENT
                )
                chk.pack(side="left", padx=(0, 8))

                txt_f = tk.Frame(row, bg=C_CARD_SEL, cursor="hand2")
                txt_f.pack(side="left", fill="x", expand=True)

                l1 = tk.Label(
                    txt_f, text=it["pavimento"], bg=C_CARD_SEL, fg=C_TEXT,
                    font=("Segoe UI", 9, "bold"), anchor="w", cursor="hand2"
                )
                l1.pack(fill="x")
                sub_t = it["arquivo"] + ("  •  Aberto" if it["aberto"] else "")
                l2 = tk.Label(
                    txt_f, text=sub_t, bg=C_CARD_SEL,
                    fg=C_ACCENT if it["aberto"] else C_SUBTLE,
                    font=("Segoe UI", 7, "bold" if it["aberto"] else "normal"),
                    anchor="w", cursor="hand2"
                )
                l2.pack(fill="x")

                wd = {"frame": row, "chk": chk, "labels": [txt_f, l1, l2]}
                cards_fors_w[cam] = wd

                def _tog(e=None, c=cam):
                    estado_ui["sel_fors"][c] = not estado_ui["sel_fors"].get(c, False)
                    _estilizar_item(cards_fors_w[c], estado_ui["sel_fors"][c])
                    _atualizar_rodape()

                for w in (row, chk, txt_f, l1, l2):
                    w.bind("<Button-1>", _tog)
                    w.bind("<Enter>", lambda e, c=cam: _estilizar_item(cards_fors_w[c], estado_ui["sel_fors"].get(c, False), True))
                    w.bind("<Leave>", lambda e, c=cam: _estilizar_item(cards_fors_w[c], estado_ui["sel_fors"].get(c, False), False))

        _atualizar_rodape()

    # Preenche coluna de acoes agrupada por categoria
    cat_atual = None
    for chave, rotulo, cat in ACOES_LOTE_FORMAS:
        if cat != cat_atual:
            cat_atual = cat
            tk.Label(
                ac_inner, text=cat.upper(), bg=C_CARD, fg=C_ACCENT,
                font=("Segoe UI", 7, "bold"), anchor="w"
            ).pack(fill="x", pady=(4 if cards_ac_w else 0, 3))

        row = tk.Frame(
            ac_inner, bg=C_WHITE, padx=9, pady=5, cursor="hand2",
            highlightthickness=1, highlightbackground=C_BORDER
        )
        row.pack(fill="x", pady=(0, 4))

        chk = tk.Label(
            row, text="✓", bg=C_WHITE, fg=C_WHITE,
            font=("Segoe UI", 8, "bold"), width=2, cursor="hand2",
            highlightthickness=1, highlightbackground="#cbd5e1"
        )
        chk.pack(side="left", padx=(0, 8))

        lt = tk.Label(
            row, text=rotulo, bg=C_WHITE, fg=C_TEXT,
            font=("Segoe UI", 9, "bold"), anchor="w", cursor="hand2"
        )
        lt.pack(side="left", fill="x", expand=True)

        wd = {"frame": row, "chk": chk, "labels": [lt]}
        cards_ac_w[chave] = wd

        def _tog_ac(e=None, k=chave):
            novo = not estado_ui["sel_acoes"].get(k, False)
            estado_ui["sel_acoes"][k] = novo
            # Se marcou "Acoes de Corte (Completo)", desmarca os parciais (e vice-versa)
            if k == "cortes_tudo" and novo:
                for sub_k in ("cortes_pintar", "cortes_cotar"):
                    estado_ui["sel_acoes"][sub_k] = False
                    _estilizar_item(cards_ac_w[sub_k], False)
            elif k in ("cortes_pintar", "cortes_cotar") and novo:
                estado_ui["sel_acoes"]["cortes_tudo"] = False
                _estilizar_item(cards_ac_w["cortes_tudo"], False)
            _estilizar_item(cards_ac_w[k], novo)
            _atualizar_rodape()

        for w in (row, chk, lt):
            w.bind("<Button-1>", _tog_ac)
            w.bind("<Enter>", lambda e, k=chave: _estilizar_item(cards_ac_w[k], estado_ui["sel_acoes"].get(k, False), True))
            w.bind("<Leave>", lambda e, k=chave: _estilizar_item(cards_ac_w[k], estado_ui["sel_acoes"].get(k, False), False))

    def _toggle_todos_fors():
        nf = sum(1 for it in estado_ui["fors"] if estado_ui["sel_fors"].get(it["caminho"]))
        marcar = nf < len(estado_ui["fors"])
        for it in estado_ui["fors"]:
            c = it["caminho"]
            estado_ui["sel_fors"][c] = marcar
            _estilizar_item(cards_fors_w[c], marcar)
        _atualizar_rodape()

    def _toggle_todas_acoes():
        na = sum(1 for k, _, _ in ACOES_LOTE_FORMAS if estado_ui["sel_acoes"].get(k))
        marcar = na < len(ACOES_LOTE_FORMAS)
        for k, _, _ in ACOES_LOTE_FORMAS:
            val = marcar and (k not in ("cortes_pintar", "cortes_cotar")) if marcar else False
            estado_ui["sel_acoes"][k] = val
            _estilizar_item(cards_ac_w[k], val)
        _atualizar_rodape()

    def _trocar_pasta():
        p_sel = filedialog.askdirectory(
            title="Selecione a pasta raiz do edifício TQS",
            initialdir=estado_ui["raiz"] or "C:\\tqs",
            parent=root,
        )
        if p_sel:
            _carregar_pasta(p_sel)

    btn_all_fors.configure(command=_toggle_todos_fors)
    btn_all_ac.configure(command=_toggle_todas_acoes)
    btn_pasta.configure(command=_trocar_pasta)

    def _confirmar(e=None):
        fors_sel = [it["caminho"] for it in estado_ui["fors"] if estado_ui["sel_fors"].get(it["caminho"])]
        acoes_sel = [k for k, _, _ in ACOES_LOTE_FORMAS if estado_ui["sel_acoes"].get(k)]
        gerais_on = bool(estado_ui["enviar_gerais"].get())
        if not fors_sel or (not acoes_sel and not gerais_on):
            return
        resultado["dados"] = {
            "raiz": estado_ui["raiz"],
            "fors": fors_sel,
            "acoes": acoes_sel,
            "backup": False,
            "enviar_gerais": gerais_on,
        }
        root.destroy()

    def _cancelar(e=None):
        resultado["dados"] = None
        root.destroy()

    btn_exec = tk.Button(
        foot, text="Executar em Lote", command=_confirmar,
        bg="#cbd5e1", fg="#f8fafc", activebackground=C_ACCENT_DARK, activeforeground=C_WHITE,
        relief="flat", bd=0, padx=16, pady=6, font=("Segoe UI", 9, "bold"),
        cursor="hand2", state="disabled"
    )
    btn_exec.pack(side="right")

    btn_cancel = tk.Button(
        foot, text="Cancelar", command=_cancelar,
        bg=C_WHITE, fg=C_MUTED, activebackground=C_CARD_HOVER, activeforeground=C_TEXT,
        relief="flat", bd=0, padx=12, pady=6, font=("Segoe UI", 9),
        cursor="hand2", highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_cancel.pack(side="right", padx=(0, 8))

    _carregar_pasta(pasta_inicial or caminho_aberto)

    root.update_idletasks()
    w, h = 750, 520
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, (sh - h) // 2))
    root.bind("<Escape>", _cancelar)
    root.protocol("WM_DELETE_WINDOW", _cancelar)
    root.mainloop()
    return resultado["dados"]


def pedir_config_lote(pasta_inicial="", caminho_aberto=""):
    """Abre o dialogo de configuracao em lote num processo pythonw.exe isolado."""
    py_exe = _localizar_pythonw()
    script_path = os.path.abspath(__file__)
    pasta_temp = os.environ.get("TEMP", _DIR_ATUAL)
    json_in = os.path.join(pasta_temp, "g3_lote_in_%d.json" % os.getpid())
    json_out = os.path.join(pasta_temp, "g3_lote_out_%d.json" % os.getpid())

    for p in (json_in, json_out):
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

    if py_exe and os.path.exists(script_path):
        try:
            with open(json_in, "w", encoding="utf-8") as f:
                json.dump({"pasta_inicial": pasta_inicial or "", "caminho_aberto": caminho_aberto or ""}, f)
            creationflags = 0x08000000  # CREATE_NO_WINDOW
            subprocess.run(
                [py_exe, script_path, "--dialog-lote", json_in, json_out],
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

    return _executar_dialogo_lote_tk(pasta_inicial=pasta_inicial, caminho_aberto=caminho_aberto)


def meucmd(eag, tqsjan):
    """Entry point do comando 'Rodar em mais de um FOR' no TQS EAG."""
    try:
        dwg = tqsjan.dwg
        caminho_aberto = _obter_caminho_dwg_aberto(dwg, tqsjan=tqsjan)
        cfg = pedir_config_lote(pasta_inicial=caminho_aberto, caminho_aberto=caminho_aberto)
        if not cfg:
            return

        raiz = cfg.get("raiz") or ""
        fors = cfg.get("fors") or []
        acoes_sel = cfg.get("acoes") or []
        fazer_backup = bool(cfg.get("backup", False))
        enviar_gerais = bool(cfg.get("enviar_gerais", False))

        if not fors or (not acoes_sel and not enviar_gerais):
            return

        eag.msg.PrintStatus("Executando em lote (%d FOR(s))..." % len(fors))
        res = executar_lote_fors(
            eag, tqsjan, raiz, fors, acoes_sel,
            fazer_backup=fazer_backup, enviar_gerais=enviar_gerais
        )

        n_ok = len(res["ok"])
        rot_acoes = ", ".join(acoes_sel) if acoes_sel else "Enviar para Gerais"
        eag.msg.Print(
            "G3 Plugins [Lote FOR]: %d/%d FOR(s) processado(s) com sucesso! (%s)"
            % (n_ok, len(fors), rot_acoes)
        )
        if res["ok"]:
            eag.msg.Print("  OK: " + ", ".join(res["ok"]))
        if res.get("enviados_gerais"):
            eag.msg.Print("  GERAIS (%s): %s" % (res.get("pasta_gerais", ""), ", ".join(res["enviados_gerais"])))
        if res["pasta_backup"] and n_ok > 0:
            eag.msg.Print("  Backup salvo em: " + res["pasta_backup"])
        for rot, err in res["erros"]:
            eag.msg.Print("  AVISO [%s]: %s" % (rot, err))

        eag.msg.PrintStatus("Lote concluido: %d/%d FOR(s) OK!" % (n_ok, len(fors)))
    except Exception as e:
        traceback.print_exc()
        try:
            TQSUtil.ShowException(e)
        except Exception:
            pass


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--worker-fechado":
        in_p, out_p = sys.argv[2], sys.argv[3]
        try:
            with open(in_p, "r", encoding="utf-8") as _fi:
                d_in = json.load(_fi)
            arq_dwg = d_in.get("caminho") or ""
            acoes_sel = d_in.get("acoes") or []
            dwg_tmp = TQSDwg.Dwg()
            sem_ext = os.path.splitext(arq_dwg)[0]
            rc = dwg_tmp.file.Open(sem_ext)
            if rc != 0:
                with open(out_p, "w", encoding="utf-8") as _fo:
                    json.dump({"ok": False, "erro": "Nao foi possivel abrir o DWG (rc=%s)." % rc}, _fo)
            else:
                try:
                    mini_eag = _MiniEag([])
                    mini_jan = _MiniJan(dwg_tmp, arq_dwg)
                    _executar_acoes_em_dwg(dwg_tmp, mini_eag, mini_jan, arq_dwg, acoes_sel)
                    dwg_tmp.file.Save()
                    with open(out_p, "w", encoding="utf-8") as _fo:
                        json.dump({"ok": True}, _fo)
                finally:
                    try:
                        dwg_tmp.file.Close()
                    except Exception:
                        pass
        except Exception as _ex:
            try:
                with open(out_p, "w", encoding="utf-8") as _fo:
                    json.dump({"ok": False, "erro": str(_ex)}, _fo)
            except Exception:
                pass
    elif len(sys.argv) >= 4 and sys.argv[1] == "--dialog-lote":
        in_p, out_p = sys.argv[2], sys.argv[3]
        pasta_ini, cam_ab = "", ""
        if os.path.exists(in_p):
            try:
                with open(in_p, "r", encoding="utf-8") as _fi:
                    d_in = json.load(_fi)
                pasta_ini = d_in.get("pasta_inicial") or ""
                cam_ab = d_in.get("caminho_aberto") or ""
            except Exception:
                pass
        res_ui = _executar_dialogo_lote_tk(pasta_inicial=pasta_ini, caminho_aberto=cam_ab)
        if res_ui is not None:
            with open(out_p, "w", encoding="utf-8") as _fo:
                json.dump(res_ui, _fo)
