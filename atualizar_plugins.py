# -*- coding: utf-8 -*-
"""
================================================================================
G3 PLUGINS - ATUALIZADOR AUTOMATICO VIA PASTA DE REDE
================================================================================
Verifica a versao mais recente em:
    \\\\micro7\\2023-2024-A\\Engenheiros 2026\\Samuel\\G3_Plugins_Instalador.zip
Mostra as novidades, pergunta ao usuario antes de baixar e, se confirmado,
extrai os arquivos atualizados direto para C:\\TQSW\\EXEC\\PYTHON\\ e reinicia
o Painel Lateral automaticamente.
================================================================================
"""
import os
import sys
import json
import time
import shutil
import ctypes
import hashlib
import zipfile
import datetime
import traceback
import subprocess

PASTA_REDE = r"\\micro7\2023-2024-A\Engenheiros 2026\Samuel"
ZIP_REDE = os.path.join(PASTA_REDE, "G3_Plugins_Instalador.zip")
DIR_LOCAL = os.path.dirname(os.path.abspath(__file__))
ARQ_VERSAO_LOCAL = os.path.join(DIR_LOCAL, "g3_versao.json")


def _ler_versao_local():
    """Le g3_versao.json local (se existir)."""
    if not os.path.exists(ARQ_VERSAO_LOCAL):
        return None
    try:
        with open(ARQ_VERSAO_LOCAL, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _ler_versao_remota(zip_path):
    """Le arquivos_plugin/g3_versao.json de dentro do ZIP da rede (ou usa data do ZIP)."""
    mtime = os.path.getmtime(zip_path)
    dt_str = datetime.datetime.fromtimestamp(mtime).strftime("%d/%m/%Y %H:%M")
    fallback = {
        "versao": datetime.datetime.fromtimestamp(mtime).strftime("%Y.%m.%d.%H%M"),
        "data": dt_str,
        "novidades": ["Pacote mais recente disponível na pasta da rede."],
    }
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            nomes = {n.replace("\\", "/"): n for n in zf.namelist()}
            chave = nomes.get("arquivos_plugin/g3_versao.json") or nomes.get("g3_versao.json")
            if chave:
                raw = zf.read(chave).decode("utf-8-sig")
                d = json.loads(raw)
                if isinstance(d, dict) and d.get("versao"):
                    d.setdefault("data", dt_str)
                    d.setdefault("novidades", [])
                    return d
    except Exception:
        pass
    return fallback


def _versao_tupla(v_str):
    partes = []
    for p in str(v_str or "").replace("-", ".").split("."):
        try:
            partes.append(int(p))
        except Exception:
            partes.append(0)
    return tuple(partes)


def _hash_bytes(data):
    return hashlib.sha256(data).hexdigest()[:16]


def _hash_arquivo_local(path):
    if not os.path.exists(path):
        return ""
    try:
        with open(path, "rb") as f:
            return _hash_bytes(f.read())
    except Exception:
        return ""


def _arquivos_diferentes(zip_path, destino_dir):
    """Compara o conteudo real dos arquivos no ZIP da rede com os instalados localmente."""
    alterados = []
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                norm = member.filename.replace("\\", "/")
                if not norm.startswith("arquivos_plugin/"):
                    continue
                rel = norm[len("arquivos_plugin/"):]
                if not rel or ".." in rel or "__pycache__" in rel or rel.lower().endswith(".whl") or rel == "g3_versao.json":
                    continue
                h_rem = _hash_bytes(zf.read(member))
                h_loc = _hash_arquivo_local(os.path.join(destino_dir, *rel.split("/")))
                if h_rem != h_loc:
                    alterados.append(rel)
    except Exception:
        pass
    return alterados


def verificar_atualizacao():
    """
    Retorna (disponivel, tem_nova, info_local, info_remota, qtd_diferentes).
    Detecta atualizacao tanto por versao mais recente quanto por qualquer arquivo alterado.
    """
    if not os.path.exists(ZIP_REDE):
        return (False, False, None, None, 0)
    info_local = _ler_versao_local()
    info_remota = _ler_versao_remota(ZIP_REDE)
    v_local = (info_local or {}).get("versao") or ""
    v_remota = info_remota.get("versao") or ""
    diffs = _arquivos_diferentes(ZIP_REDE, DIR_LOCAL)
    tem_nova = (not v_local) or (_versao_tupla(v_remota) > _versao_tupla(v_local)) or (len(diffs) > 0)
    return (True, tem_nova, info_local, info_remota, len(diffs))


def _perguntar_atualizacao(info_local, info_remota, tem_nova):
    """
    Exibe janela no padrao visual G3 mostrando a versao local vs remota e as novidades,
    perguntando ao usuario se deseja baixar e instalar agora.
    Retorna True se o usuario confirmar, False caso contrario.
    """
    import tkinter as tk

    escolha = {"baixar": False}

    C_BG_TOP = "#e6f2ff"
    C_WHITE = "#ffffff"
    C_CARD = "#f8fbff"
    C_BORDER = "#cfe4fc"
    C_ACCENT = "#2563eb"
    C_ACCENT_DARK = "#1d4ed8"
    C_TEXT = "#0f172a"
    C_MUTED = "#475569"
    C_GREEN = "#15803d"
    C_GREEN_BG = "#dcfce7"

    root = tk.Tk()
    root.title("G3 Plugins - Atualizar Plugins")
    root.configure(bg=C_WHITE)
    root.resizable(False, False)
    root.attributes("-topmost", True)

    novidades = info_remota.get("novidades") or []
    w = 500

    # Cabecalho
    top = tk.Frame(root, bg=C_BG_TOP, padx=18, pady=14)
    top.pack(fill="x")
    titulo = "Nova atualização disponível!" if tem_nova else "Seus plugins já estão atualizados"
    subtitulo = (
        "Deseja baixar e instalar a versão mais recente da rede?"
        if tem_nova
        else "Você já possui a versão mais recente publicada na rede."
    )
    tk.Label(
        top, text=titulo, bg=C_BG_TOP, fg=C_TEXT,
        font=("Segoe UI", 12, "bold"), anchor="w"
    ).pack(fill="x")
    tk.Label(
        top, text=subtitulo, bg=C_BG_TOP, fg=C_MUTED,
        font=("Segoe UI", 8), anchor="w"
    ).pack(fill="x", pady=(2, 0))
    tk.Frame(root, bg=C_BORDER, height=1).pack(fill="x")

    # Rodape fixo na base (empacotado ANTES do body para nunca sumir!)
    foot = tk.Frame(root, bg=C_BG_TOP, padx=18, pady=12)
    foot.pack(side="bottom", fill="x")
    tk.Frame(root, bg=C_BORDER, height=1).pack(side="bottom", fill="x")

    # Corpo
    body = tk.Frame(root, bg=C_WHITE, padx=18, pady=14)
    body.pack(fill="both", expand=True)

    # Linha de versoes
    v_local = (info_local or {}).get("versao") or "Não registrada"
    v_remota = info_remota.get("versao") or "Mais recente"
    data_remota = info_remota.get("data") or ""

    badges = tk.Frame(body, bg=C_WHITE)
    badges.pack(fill="x", pady=(0, 10))

    tk.Label(
        badges, text="Instalada: %s" % v_local, bg=C_CARD, fg=C_MUTED,
        font=("Segoe UI", 8, "bold"), padx=8, pady=4,
        highlightthickness=1, highlightbackground=C_BORDER
    ).pack(side="left")

    tk.Label(
        badges, text="  →  ", bg=C_WHITE, fg=C_MUTED,
        font=("Segoe UI", 9, "bold")
    ).pack(side="left")

    cor_bg_nova = C_BG_TOP if tem_nova else C_GREEN_BG
    cor_fg_nova = C_ACCENT if tem_nova else C_GREEN
    txt_nova = "Disponível: %s%s" % (v_remota, (" (%s)" % data_remota) if data_remota else "")
    tk.Label(
        badges, text=txt_nova, bg=cor_bg_nova, fg=cor_fg_nova,
        font=("Segoe UI", 8, "bold"), padx=8, pady=4,
        highlightthickness=1, highlightbackground=C_BORDER
    ).pack(side="left")

    # Card de novidades
    card = tk.Frame(
        body, bg=C_CARD, padx=12, pady=10,
        highlightthickness=1, highlightbackground=C_BORDER
    )
    card.pack(fill="both", expand=True)

    tk.Label(
        card, text="NOVIDADES DESTA VERSÃO", bg=C_CARD, fg=C_ACCENT,
        font=("Segoe UI", 8, "bold"), anchor="w"
    ).pack(fill="x", pady=(0, 6))

    linhas_nov = "\n\n".join("•  %s" % item for item in novidades) if novidades else "•  Correções e melhorias gerais nos plugins G3."
    tk.Label(
        card, text=linhas_nov, bg=C_CARD, fg=C_TEXT,
        font=("Segoe UI", 8), justify="left", anchor="nw", wraplength=430
    ).pack(fill="both", expand=True)

    def _confirmar(_evt=None):
        escolha["baixar"] = True
        root.destroy()

    def _cancelar(_evt=None):
        escolha["baixar"] = False
        root.destroy()

    txt_ok = "Baixar e Atualizar ▸" if tem_nova else "Reinstalar mesmo assim"
    txt_cancel = "Agora não" if tem_nova else "Fechar"

    btn_ok = tk.Button(
        foot, text=txt_ok, command=_confirmar,
        bg=C_ACCENT if tem_nova else C_WHITE,
        fg=C_WHITE if tem_nova else C_ACCENT,
        activebackground=C_ACCENT_DARK if tem_nova else C_BG_TOP,
        activeforeground=C_WHITE if tem_nova else C_ACCENT_DARK,
        relief="flat", bd=0, padx=14, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2",
        highlightthickness=0 if tem_nova else 1,
        highlightbackground=C_BORDER
    )
    btn_ok.pack(side="right")

    btn_cancel = tk.Button(
        foot, text=txt_cancel, command=_cancelar,
        bg=C_WHITE, fg=C_MUTED, activebackground=C_CARD, activeforeground=C_TEXT,
        relief="flat", bd=0, padx=12, pady=6, font=("Segoe UI", 9), cursor="hand2",
        highlightthickness=1, highlightbackground=C_BORDER
    )
    btn_cancel.pack(side="right", padx=(0, 8))

    root.update_idletasks()
    h = max(360, min(560, root.winfo_reqheight() + 12))
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    root.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, (sh - h) // 2))

    root.bind("<Return>", _confirmar if tem_nova else _cancelar)
    root.bind("<Escape>", _cancelar)
    root.protocol("WM_DELETE_WINDOW", _cancelar)
    root.mainloop()
    return escolha["baixar"]


def _aplicar_atualizacao(zip_path, destino_dir):
    """Extrai todos os arquivos de plugin (exceto .whl) do ZIP da rede para destino_dir."""
    atualizados = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            norm = member.filename.replace("\\", "/")
            if not norm.startswith("arquivos_plugin/"):
                continue
            rel = norm[len("arquivos_plugin/"):]
            if not rel or ".." in rel or "__pycache__" in rel:
                continue
            if rel.lower().endswith(".whl"):
                continue

            destino = os.path.join(destino_dir, *rel.split("/"))
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            tmp_dst = destino + ".g3tmp"
            with zf.open(member, "r") as src, open(tmp_dst, "wb") as dst:
                shutil.copyfileobj(src, dst)
            try:
                os.replace(tmp_dst, destino)
            except Exception:
                shutil.copyfile(tmp_dst, destino)
                try:
                    os.remove(tmp_dst)
                except Exception:
                    pass
            atualizados += 1
    return atualizados


def _reiniciar_painel_lateral_se_ativo():
    """Se o Painel Lateral estiver aberto, reinicia o processo para carregar as novidades."""
    try:
        import painel_lateral
        if not os.path.exists(painel_lateral.PID_FILE):
            return False
        try:
            with open(painel_lateral.PID_FILE, "r", encoding="utf-8") as f:
                pid_antigo = int((f.read() or "0").strip())
        except Exception:
            pid_antigo = 0

        if not painel_lateral._processo_vivo(pid_antigo):
            return False

        with open(painel_lateral.STOP_FILE, "w", encoding="utf-8") as f:
            f.write("stop")
        time.sleep(0.45)

        if os.path.exists(painel_lateral.STOP_FILE):
            try:
                os.remove(painel_lateral.STOP_FILE)
            except Exception:
                pass

        py_exe = painel_lateral._localizar_pythonw()
        if not py_exe:
            return False

        script_path = os.path.join(DIR_LOCAL, "painel_lateral.py")
        hwnd_eag = painel_lateral._buscar_hwnd_eag_ativo()
        cmd = [py_exe, script_path, "--daemon"]
        if hwnd_eag:
            cmd.extend(["--hwnd", str(hwnd_eag)])

        creationflags = 0x00000008 | 0x08000000  # DETACHED_PROCESS | CREATE_NO_WINDOW
        subprocess.Popen(
            cmd,
            close_fds=True,
            creationflags=creationflags,
            cwd=DIR_LOCAL,
        )
        return True
    except Exception:
        return False


def meucmd(eag, tqsjan):
    """Verifica, pergunta ao usuario e baixa a atualizacao mais recente da pasta da rede."""
    try:
        disp, tem_nova, info_local, info_remota, qtd_diffs = verificar_atualizacao()
        if not disp:
            msg = (
                "Não foi possível localizar o pacote de atualização na rede:\n\n"
                "%s\n\n"
                "Verifique se o computador está conectado à rede do escritório."
                % ZIP_REDE
            )
            eag.msg.Print("G3 Plugins: Pasta de atualizacao na rede indisponivel.")
            ctypes.windll.user32.MessageBoxW(0, msg, "G3 Plugins - Atualizar Plugins", 0x30)
            return

        v_remota = info_remota.get("versao") or ""

        if not _perguntar_atualizacao(info_local, info_remota, tem_nova):
            eag.msg.Print("G3 Plugins: Atualizacao cancelada pelo usuario.")
            return

        eag.msg.Print("G3 Plugins: Baixando e instalando atualizacao da rede...")
        qtd = _aplicar_atualizacao(ZIP_REDE, DIR_LOCAL)
        _reiniciar_painel_lateral_se_ativo()

        eag.msg.Print("G3 Plugins: Atualizado para versao %s (%d arquivos)." % (v_remota, qtd))
        eag.msg.PrintStatus("G3 Plugins atualizado (v%s)!" % v_remota)

    except Exception as e:
        traceback.print_exc()
        try:
            from TQS import TQSUtil
            TQSUtil.ShowException(e)
        except Exception:
            ctypes.windll.user32.MessageBoxW(
                0, "Erro ao atualizar plugins:\n\n%s" % str(e),
                "G3 Plugins - Atualizar Plugins", 0x10
            )
