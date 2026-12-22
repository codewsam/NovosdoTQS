# -*- coding: utf-8 -*-
import zipfile
import os
import sys
import json
import shutil
import datetime
import tempfile

PUBLICAR_NA_REDE = ("--publicar-rede" in sys.argv)

_agora = datetime.datetime.now()
VERSAO_ATUAL = _agora.strftime("%Y.%m.%d.%H%M")
DATA_VERSAO = _agora.strftime("%d/%m/%Y %H:%M")
NOVIDADES_VERSAO = [
    "Fôrmas em lote: novo botão 'Rodar em mais de um FOR' acima do Executar para escolher pavimentos e ferramentas/cortes do edifício de uma só vez (com backup automático opcional).",
    "Cortes (Fôrmas): nova aba Cortes com Ações de Corte, Apenas Pintar e Apenas Cotar (espelhamento vertical, pintura cinza N89, textos N216, $COTAZ pelo .DAT e cotas verticais N221).",
    "Parede de Concreto (Locação de Arranque): bolinhas Nível 244 (trechos) + Nível 245 (intersecções), exclusão automática do Nível 249, seleção de janelas Nível 255 com espaçamento contínuo e Desfazer em 1 clique.",
    "Criar Cotas (Fôrmas): novo design retangular G3 em processo isolado + novo modo Cotar Interno para lajes nervuradas com capitéis.",
]
PASTA_REDE_ATUALIZACAO = r"\\micro7\2023-2024-A\Engenheiros 2026\Samuel"

zip_path = r'C:\Users\G3B\Desktop\G3_Plugins_Instalador.zip'
src_tqs_dir = r'c:\TQSW\EXEC\PYTHON'

tmp_dir = tempfile.mkdtemp()
try:
    if os.path.exists(zip_path):
        with zipfile.ZipFile(zip_path, 'r') as zin:
            zin.extractall(tmp_dir)
    else:
        os.makedirs(os.path.join(tmp_dir, 'arquivos_plugin'), exist_ok=True)

    os.makedirs(os.path.join(tmp_dir, 'arquivos_plugin'), exist_ok=True)

    # 1. Copiar TQSPythonInterface*.whl para dentro de arquivos_plugin
    whl_name = 'TQSPythonInterface-2.1.7-py313-none-any.whl'
    whl_src = os.path.join(src_tqs_dir, whl_name)
    whl_dst = os.path.join(tmp_dir, 'arquivos_plugin', whl_name)
    if os.path.exists(whl_src):
        shutil.copyfile(whl_src, whl_dst)
        print('Copied whl to arquivos_plugin')

    # 1.5 Gravar g3_versao.json local para controle do atualizador automatico
    versao_json_path = os.path.join(src_tqs_dir, 'g3_versao.json')
    with open(versao_json_path, 'w', encoding='utf-8') as vf:
        json.dump({
            'versao': VERSAO_ATUAL,
            'data': DATA_VERSAO,
            'novidades': NOVIDADES_VERSAO,
        }, vf, indent=2, ensure_ascii=False)

    # 2. Atualizar arquivos_plugin com versoes atuais de todos os plugins
    arquivos_para_copiar = [
        'armacao_escada.py',
        'MEUPLUGIN.py',
        'Formas.py',
        'painel_lateral.py',
        'linha_de_corte.py',
        'inversoes.py',
        'corrigir_vazios.py',
        'mudanca_secao_pilares.py',
        'pilares_poligonais.py',
        'detalhe_eixo_pilar.py',
        'tabelas_formas.py',
        'g3_undo.py',
        'cotas_helper.py',
        'anti_sobreposicao.py',
        'organizar.py',
        'Laje_Horizontal.py',
        'Laje_Vertical.py',
        'Laje.py',
        'Capitel.py',
        'Furos.py',
        'Puncao.py',
        'locacao_arranque.py',
        'acoes_corte.py',
        'lote_formas.py',
        'atualizar_plugins.py',
        'g3_versao.json',
        'EAG.PYMEN',
        'diagrama_cotas.png',
        'como_usar.py',
        'diagrama_escada.png',
        'logo_g3.png'
    ]
    for arq in arquivos_para_copiar:
        src = os.path.join(src_tqs_dir, arq)
        dst = os.path.join(tmp_dir, 'arquivos_plugin', arq)
        if os.path.exists(src):
            shutil.copyfile(src, dst)
            print(f'Copied {arq} to arquivos_plugin')

    # 2.5 Copiar pacote modular cotas/ (incluindo subpacote visualizador/ e ajuda_imgs/) para arquivos_plugin/cotas/
    cotas_src_dir = os.path.join(src_tqs_dir, 'cotas')
    cotas_dst_dir = os.path.join(tmp_dir, 'arquivos_plugin', 'cotas')
    if os.path.isdir(cotas_src_dir):
        for cur_root, cur_dirs, cur_files in os.walk(cotas_src_dir):
            cur_dirs[:] = [d for d in sorted(cur_dirs) if d != '__pycache__']
            rel_sub = os.path.relpath(cur_root, cotas_src_dir)
            dst_sub = cotas_dst_dir if rel_sub == '.' else os.path.join(cotas_dst_dir, rel_sub)
            os.makedirs(dst_sub, exist_ok=True)
            for fn in sorted(cur_files):
                if fn.lower().endswith(('.py', '.png', '.jpg', '.jpeg')):
                    shutil.copyfile(os.path.join(cur_root, fn), os.path.join(dst_sub, fn))
                    rel_lbl = fn if rel_sub == '.' else (rel_sub.replace('\\', '/') + '/' + fn)
                    print(f'Copied cotas/{rel_lbl} to arquivos_plugin/cotas')

    # 3. Criar o novo instalar.ps1
    ps1_lines = [
        '# ==============================================================================',
        '# G3 ENGENHARIA - INSTALADOR AUTOMATIZADO DE PLUGINS TQS COM PYTHON & TQS INTERFACE',
        '# ==============================================================================',
        '',
        '[Console]::OutputEncoding = [System.Text.Encoding]::UTF8',
        'Clear-Host',
        'Write-Host "================================================================" -ForegroundColor Green',
        'Write-Host "        G3 ENGENHARIA - INSTALADOR DE PLUGINS TQS              " -ForegroundColor Cyan',
        'Write-Host "================================================================" -ForegroundColor Green',
        'Write-Host ""',
        '',
        '# ------------------------------------------------------------------------------',
        '# ETAPA 1: LOCALIZAR OU INSTALAR O PYTHON NO WINDOWS (COM PATH ATIVADO)',
        '# ------------------------------------------------------------------------------',
        'Write-Host "[1/5] Verificando instalacao do Python..." -ForegroundColor Yellow',
        '',
        'function Localizar-Python {',
        '    $candidatos = @()',
        '    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue',
        '    if ($pyLauncher) {',
        '        $found313 = & py -3.13 -c "import sys; print(sys.executable)" 2>$null',
        '        if ($found313 -and (Test-Path $found313.Trim())) { $candidatos += $found313.Trim() }',
        '        $foundAny = & py -c "import sys; print(sys.executable)" 2>$null',
        '        if ($foundAny -and (Test-Path $foundAny.Trim())) { $candidatos += $foundAny.Trim() }',
        '    }',
        '',
        '    $pastasBusca = @(',
        '        "$env:LOCALAPPDATA\\Programs\\Python\\Python313*",',
        '        "$env:ProgramFiles\\Python313*",',
        '        "C:\\Python313*",',
        '        "$env:LOCALAPPDATA\\Programs\\Python\\Python3*",',
        '        "$env:ProgramFiles\\Python3*",',
        '        "${env:ProgramFiles(x86)}\\Python3*",',
        '        "C:\\Python3*",',
        '        "C:\\Program Files\\Python3*"',
        '    )',
        '    foreach ($mascara in $pastasBusca) {',
        '        $cands = Get-Item $mascara -ErrorAction SilentlyContinue',
        '        foreach ($c in $cands) {',
        '            $exe = Join-Path $c.FullName "python.exe"',
        '            if (Test-Path $exe) { $candidatos += $exe }',
        '        }',
        '    }',
        '',
        '    $pyCmd = Get-Command python -ErrorAction SilentlyContinue',
        '    if ($pyCmd -and $pyCmd.Source -notlike "*WindowsApps*") {',
        '        $candidatos += $pyCmd.Source',
        '    }',
        '',
        '    $fallback = $null',
        '    foreach ($exe in ($candidatos | Select-Object -Unique)) {',
        '        if (-not (Test-Path $exe) -or $exe -like "*WindowsApps*") { continue }',
        '        $ver = & $exe -c "import sys; print(sys.version_info.minor if sys.version_info.major == 3 else 0)" 2>$null',
        '        if (-not $ver) { continue }',
        '        $minor = [int]($ver.Trim())',
        '        if ($minor -eq 13) { return $exe }',
        '        if ($minor -gt 13 -and -not $fallback) { $fallback = $exe }',
        '    }',
        '    return $fallback',
        '}',
        '',
        'function Adicionar-Ao-Path ($caminhoExe) {',
        '    try {',
        '        $dirPy = Split-Path -Parent $caminhoExe',
        '        $dirScripts = Join-Path $dirPy "Scripts"',
        '        if ($env:PATH -notlike "*$dirPy*") {',
        '            $env:PATH = "$dirPy;$dirScripts;" + $env:PATH',
        '        }',
        '        $pathUser = [Environment]::GetEnvironmentVariable("PATH", "User")',
        '        $mudou = $false',
        '        if ($pathUser -notlike "*$dirPy*") {',
        '            $pathUser = "$dirPy;$pathUser"',
        '            $mudou = $true',
        '        }',
        '        if ($pathUser -notlike "*$dirScripts*") {',
        '            $pathUser = "$dirScripts;$pathUser"',
        '            $mudou = $true',
        '        }',
        '        if ($mudou) {',
        '            [Environment]::SetEnvironmentVariable("PATH", $pathUser, "User")',
        '        }',
        '    } catch {}',
        '}',
        '',
        '$pythonExe = Localizar-Python',
        '',
        'if (-not $pythonExe) {',
        '    Write-Host "      Python nao foi detectado no sistema." -ForegroundColor DarkYellow',
        '    Write-Host "      Baixando instalador oficial do Python 3.13 (64-bit)..." -ForegroundColor Cyan',
        '    $pythonInstallerUrl = "https://www.python.org/ftp/python/3.13.2/python-3.13.2-amd64.exe"',
        '    $installerTemp = Join-Path $env:TEMP "python-installer.exe"',
        '    try {',
        '        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12',
        '        $webClient = New-Object System.Net.WebClient',
        '        $webClient.DownloadFile($pythonInstallerUrl, $installerTemp)',
        '        Write-Host "      Download concluido. Instalando Python 3.13 silenciosamente com pip e PATH..." -ForegroundColor Gray',
        '        $p = Start-Process -FilePath $installerTemp -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_launcher=1" -Wait -PassThru',
        '        Remove-Item $installerTemp -Force -ErrorAction SilentlyContinue',
        '        Start-Sleep -Seconds 3',
        '        $pythonExe = Localizar-Python',
        '        if ($pythonExe) {',
        '            Adicionar-Ao-Path $pythonExe',
        '            Write-Host "      [OK] Python instalado com sucesso em: $pythonExe" -ForegroundColor Green',
        '        } else {',
        '            Write-Host "      [AVISO] Instalacao concluida, tentando localizar novamente..." -ForegroundColor DarkYellow',
        '        }',
        '    } catch {',
        '        Write-Host "      [AVISO] Falha no download direto, tentando via winget..." -ForegroundColor DarkYellow',
        '        try {',
        '            Start-Process -FilePath "winget" -ArgumentList "install -e --id Python.Python.3.13 --silent --accept-package-agreements --accept-source-agreements" -Wait -NoNewWindow',
        '            $pythonExe = Localizar-Python',
        '            if ($pythonExe) { Adicionar-Ao-Path $pythonExe }',
        '        } catch {',
        '            Write-Host "      [ERRO] Nao foi possivel baixar o Python automaticamente: $_" -ForegroundColor Red',
        '            Write-Host "      Instale o Python 3.13 marcando a opcao Add python.exe to PATH." -ForegroundColor Yellow',
        '        }',
        '    }',
        '} else {',
        '    Adicionar-Ao-Path $pythonExe',
        '    $pyVer = & $pythonExe --version 2>&1',
        '    Write-Host "      [OK] Python detectado: $pyVer ($pythonExe)" -ForegroundColor Green',
        '}',
        '',
        '# ------------------------------------------------------------------------------',
        '# ETAPA 2: LOCALIZAR DIRETORIO DO TQS',
        '# ------------------------------------------------------------------------------',
        'Write-Host ""',
        'Write-Host "[2/5] Localizando diretorio do TQS..." -ForegroundColor Yellow',
        '$possiveisCaminhos = @(',
        '    "C:\\TQSW\\EXEC\\PYTHON",',
        '    "D:\\TQSW\\EXEC\\PYTHON",',
        '    "C:\\TQS\\EXEC\\PYTHON",',
        '    "D:\\TQS\\EXEC\\PYTHON",',
        '    "C:\\Program Files\\TQS\\EXEC\\PYTHON",',
        '    "C:\\TQSW\\EXEC",',
        '    "D:\\TQSW\\EXEC"',
        ')',
        '',
        '$tqsPythonDir = $null',
        'foreach ($caminho in $possiveisCaminhos) {',
        '    if (Test-Path $caminho) {',
        '        $tqsPythonDir = $caminho',
        '        break',
        '    }',
        '}',
        '',
        'if (-not $tqsPythonDir) {',
        '    Write-Host "[ERRO] Pasta do TQS (TQSW\\EXEC\\PYTHON) nao foi encontrada automaticamente." -ForegroundColor Red',
        '    $tqsPythonDir = Read-Host "Por favor, digite o caminho da pasta TQSW\\EXEC\\PYTHON da sua maquina"',
        '    if (-not (Test-Path $tqsPythonDir)) {',
        '        Write-Host "[CANCELADO] Caminho invalido. A instalacao nao pode continuar." -ForegroundColor Red',
        '        Pause',
        '        Exit',
        '    }',
        '}',
        'Write-Host "      [OK] Pasta TQS identificada: $tqsPythonDir" -ForegroundColor Green',
        '',
        '# ------------------------------------------------------------------------------',
        '# ETAPA 3: COPIAR ARQUIVOS DOS PLUGINS E PACOTE WHEEL',
        '# ------------------------------------------------------------------------------',
        'Write-Host ""',
        'Write-Host "[3/5] Copiando arquivos dos plugins e biblioteca TQS..." -ForegroundColor Yellow',
        '$origemArquivos = Join-Path $PSScriptRoot "arquivos_plugin"',
        'if (-not (Test-Path $origemArquivos)) {',
        '    Write-Host "[ERRO] Pasta arquivos_plugin nao encontrada junto ao instalador!" -ForegroundColor Red',
        '    Pause',
        '    Exit',
        '}',
        '',
        'Copy-Item "$origemArquivos\\*" "$tqsPythonDir\\" -Recurse -Force',
        'Write-Host "      - armacao_escada.py copiado." -ForegroundColor Green',
        'Write-Host "      - MEUPLUGIN.py copiado." -ForegroundColor Green',
        'Write-Host "      - Formas.py copiado." -ForegroundColor Green',
        'Write-Host "      - painel_lateral.py copiado." -ForegroundColor Green',
        'Write-Host "      - linha_de_corte.py copiado." -ForegroundColor Green',
        'Write-Host "      - inversoes.py copiado." -ForegroundColor Green',
        'Write-Host "      - corrigir_vazios.py copiado." -ForegroundColor Green',
        'Write-Host "      - mudanca_secao_pilares.py copiado." -ForegroundColor Green',
        'Write-Host "      - pilares_poligonais.py copiado." -ForegroundColor Green',
        'Write-Host "      - cotas_helper.py + pacote cotas/ copiados." -ForegroundColor Green',
        'Write-Host "      - anti_sobreposicao.py copiado." -ForegroundColor Green',
        'Write-Host "      - organizar.py copiado." -ForegroundColor Green',
        'Write-Host "      - Laje_Horizontal.py copiado." -ForegroundColor Green',
        'Write-Host "      - Laje_Vertical.py copiado." -ForegroundColor Green',
        'Write-Host "      - Laje.py copiado." -ForegroundColor Green',
        'Write-Host "      - Capitel.py copiado." -ForegroundColor Green',
        'Write-Host "      - Furos.py copiado." -ForegroundColor Green',
        'Write-Host "      - Puncao.py copiado." -ForegroundColor Green',
        'Write-Host "      - locacao_arranque.py copiado." -ForegroundColor Green',
        'Write-Host "      - acoes_corte.py copiado." -ForegroundColor Green',
        'Write-Host "      - atualizar_plugins.py copiado." -ForegroundColor Green',
        'Write-Host "      - diagrama_cotas.png copiado." -ForegroundColor Green',
        'Write-Host "      - como_usar.py copiado." -ForegroundColor Green',
        'Write-Host "      - diagrama_escada.png copiado." -ForegroundColor Green',
        'Write-Host "      - logo_g3.png copiado." -ForegroundColor Green',
        '',
        '$whlFiles = Get-ChildItem -Path $origemArquivos -Filter "TQSPythonInterface*.whl" -ErrorAction SilentlyContinue',
        'if ($whlFiles.Count -gt 0) {',
        '    Write-Host "      - $($whlFiles[0].Name) copiado." -ForegroundColor Green',
        '}',
        '',
        '$eagPpyPath = Join-Path $tqsPythonDir "EAGPpy.py"',
        'if (Test-Path $eagPpyPath) {',
        '    $eagPpyTxt = Get-Content -Path $eagPpyPath -Raw -Encoding Default',
        '    if ($eagPpyTxt -match "specs\\.loader\\.load_module\\s*\\(\\)") {',
        '        if ($eagPpyTxt -notmatch "import sys") {',
        '            $eagPpyTxt = $eagPpyTxt -replace "import importlib\\.util", "import sys`r`nimport importlib.util"',
        '        }',
        '        $eagPpyTxt = $eagPpyTxt -replace "module\\s*=\\s*specs\\.loader\\.load_module\\s*\\(\\)", "module = importlib.util.module_from_spec(specs)`r`n        sys.modules[nompytstipo] = module`r`n        specs.loader.exec_module(module)"',
        '        Set-Content -Path $eagPpyPath -Value $eagPpyTxt -Encoding Default',
        '        Write-Host "      - EAGPpy.py atualizado para compatibilidade Python 3.12+." -ForegroundColor Green',
        '    }',
        '}',
        '',
        '# ------------------------------------------------------------------------------',
        '# ETAPA 4: INSTALAR A BIBLIOTECA OFICIAL TQSPythonInterface VIA PIP',
        '# ------------------------------------------------------------------------------',
        'Write-Host ""',
        'Write-Host "[4/5] Instalando pacote oficial TQSPythonInterface no Python..." -ForegroundColor Yellow',
        '',
        '$whlParaInstalar = Get-ChildItem -Path $tqsPythonDir -Filter "TQSPythonInterface*.whl" -ErrorAction SilentlyContinue',
        'if ($whlParaInstalar.Count -eq 0) {',
        '    $whlParaInstalar = Get-ChildItem -Path $origemArquivos -Filter "TQSPythonInterface*.whl" -ErrorAction SilentlyContinue',
        '}',
        '',
        'if ($whlParaInstalar.Count -gt 0 -and $pythonExe) {',
        '    $whlTarget = $whlParaInstalar[0].FullName',
        '    Write-Host "      Verificando pip no Python..." -ForegroundColor Gray',
        '    $pipCheck = & $pythonExe -m pip --version 2>&1',
        '    if ($LASTEXITCODE -ne 0) {',
        '        Write-Host "      Instalando/ativando pip via ensurepip..." -ForegroundColor Gray',
        '        & $pythonExe -m ensurepip --upgrade 2>&1 | Out-Null',
        '    }',
        '    Write-Host "      Executando: pip install $($whlParaInstalar[0].Name)..." -ForegroundColor Gray',
        '    try {',
        '        & $pythonExe -m pip install "$whlTarget" --force-reinstall --no-index --find-links "$tqsPythonDir" --quiet',
        '        if ($LASTEXITCODE -ne 0) {',
        '            & $pythonExe -m pip install "$whlTarget" --force-reinstall --quiet',
        '        }',
        '        & $pythonExe -m pip install pypdfium2 pillow --quiet 2>&1 | Out-Null',
        '        $testeImport = & $pythonExe -c "from TQS import TQSUtil, TQSGeo, TQSDwg; print(\'TQS_OK\')" 2>&1',
        '        if ($testeImport -match "TQS_OK") {',
        '            Write-Host "      [OK] Biblioteca TQSPythonInterface instalada e verificada com sucesso!" -ForegroundColor Green',
        '        } else {',
        '            Write-Host "      [AVISO] Pacote instalado, retorno do teste: $testeImport" -ForegroundColor DarkYellow',
        '        }',
        '    } catch {',
        '        Write-Host "      [ERRO] Falha ao rodar o pip: $_" -ForegroundColor Red',
        '    }',
        '} else {',
        '    if (-not $pythonExe) {',
        '        Write-Host "      [AVISO] Python nao disponivel para rodar o pip. Instale o Python e execute pip install TQSPythonInterface*.whl." -ForegroundColor DarkYellow',
        '    } else {',
        '        Write-Host "      [INFO] Arquivo .whl nao encontrado para instalacao via pip." -ForegroundColor Gray',
        '    }',
        '}',
        '',
        '# ------------------------------------------------------------------------------',
        '# ETAPA 5: ATUALIZAR O EAG.PYMEN',
        '# ------------------------------------------------------------------------------',
        'Write-Host ""',
        'Write-Host "[5/5] Configurando menu G3 Plugins no EAG.PYMEN..." -ForegroundColor Yellow',
        '$eagPymenPath = Join-Path $tqsPythonDir "EAG.PYMEN"',
        '',
        '$conteudoMenu = @"',
        '//-----------------------------------------------------------------------------',
        '//      EAG.PYMEN',
        '//      Menu Python de edicao grafica carregado em todos os editores graficos',
        '//-----------------------------------------------------------------------------',
        '',
        '[PYTHON]',
        'MEUPLUGIN.py',
        'armacao_escada.py',
        'Formas.py',
        'painel_lateral.py',
        'linha_de_corte.py',
        'inversoes.py',
        'corrigir_vazios.py',
        'mudanca_secao_pilares.py',
        'pilares_poligonais.py',
        'detalhe_eixo_pilar.py',
        'tabelas_formas.py',
        'g3_undo.py',
        'cotas_helper.py',
        'anti_sobreposicao.py',
        'organizar.py',
        'Laje_Horizontal.py',
        'Laje_Vertical.py',
        'Capitel.py',
        'Furos.py',
        'Puncao.py',
        'locacao_arranque.py',
        'acoes_corte.py',
        'lote_formas.py',
        'atualizar_plugins.py',
        'como_usar.py',
        '',
        '//-----------------------------------------------------------------------------',
        '//      Comandos chamados pelo editor',
        '//-----------------------------------------------------------------------------',
        '[CMD]',
        'ID_CMD_DESENHAR_ESCADA,MEUPLUGIN.py,meucmd',
        'Desenhar Escada',
        '',
        'ID_CMD_ARMAR_ESCADA,armacao_escada.py,meucmd',
        'Armar Escada',
        '',
        'ID_CMD_FORMAS,Formas.py,meucmd',
        'Formas',
        '',
        'ID_CMD_PAINEL_LATERAL,painel_lateral.py,cmd_toggle_painel_lateral',
        'Painel Lateral (Ativar/Desativar)',
        '',
        'ID_CMD_LINHA_CORTE,Formas.py,cmd_linha_de_corte',
        'Linha de Corte',
        '',
        'ID_CMD_INVERSOES,Formas.py,cmd_inversoes',
        'Inversoes',
        '',
        'ID_CMD_CRIAR_COTAS,cotas_helper.py,cmd_criar_cotas',
        'Criar Cotas',
        '',
        'ID_CMD_ARREDONDAR_COTAS,cotas_helper.py,cmd_arredondar_cotas',
        'Arredondar Valor Cota',
        '',
        'ID_CMD_CORRIGIR_VAZIOS,Formas.py,cmd_corrigir_vazios',
        'Corrigir Vazio e Indicador de Laje',
        '',
        'ID_CMD_CORRIGIR_SOBREPOSICAO,Formas.py,cmd_organizar',
        'Organizar',
        '',
        'ID_CMD_ORGANIZAR_PILAR,Formas.py,cmd_organizar_pilar',
        'Pilar',
        '',
        'ID_CMD_INVERTER_E_ORGANIZAR,Formas.py,cmd_inverter_e_organizar',
        'Inverter e Organizar',
        '',
        'ID_CMD_DETALHE_MUDANCA_PILAR,Formas.py,cmd_detalhe_mudanca_secao_pilares',
        'Detalhe Mudanca de Secao Pilares',
        '',
        'ID_CMD_PILARES_POLIGONAIS,Formas.py,cmd_detalhe_pilares_poligonais',
        'Pilares Poligonais',
        '',
        'ID_CMD_ARMAR_LAJE_H,Laje_Horizontal.py,meucmd',
        'Armar Laje (Horizontal)',
        '',
        'ID_CMD_ARMAR_LAJE_V,Laje_Vertical.py,meucmd',
        'Armar Laje (Vertical)',
        '',
        'ID_CMD_CAPITEL,Capitel.py,meucmd',
        'Armar Capitel',
        '',
        'ID_CMD_FUROS,Furos.py,meucmd',
        'Armar Furos',
        '',
        'ID_CMD_COPIAR_PILAR,Puncao.py,cmd_copiar_pilar',
        'Copiar Pilar da Planta',
        '',
        'ID_CMD_PUNCAO,Puncao.py,meucmd',
        'Transportar / Colar Pilar',
        '',
        'ID_CMD_LOCACAO_ARRANQUE,locacao_arranque.py,meucmd',
        'Locacao de Arranque',
        '',
        'ID_CMD_ACOES_CORTE,acoes_corte.py,meucmd',
        'Acoes de Corte',
        '',
        'ID_CMD_LOTE_FORMAS,lote_formas.py,meucmd',
        'Rodar em mais de um FOR',
        '',
        'ID_CMD_ATUALIZAR_PLUGINS,atualizar_plugins.py,meucmd',
        'Atualizar Plugins',
        '',
        'ID_CMD_COMO_USAR,como_usar.py,meucmd',
        'Como Usar',
        '',
        '//-----------------------------------------------------------------------------',
        '//      Menu que aparecera nos Editores Graficos do TQS',
        '//-----------------------------------------------------------------------------',
        '[MENU]',
        'SUBMENU,G3 Plugins',
        '    MENUITEM,ID_CMD_PAINEL_LATERAL,&Painel Lateral (Ativar/Desativar)',
        '    MENUITEM,ID_CMD_ATUALIZAR_PLUGINS,&Atualizar Plugins',
        '    SEPARADOR',
        '    MENUITEM,ID_CMD_COMO_USAR,&Como Usar',
        'FIMSUBMENU',
        '"@',
        '',
        'Set-Content -Path $eagPymenPath -Value $conteudoMenu -Encoding Default',
        'Write-Host "      [OK] Menu G3 Plugins gravado com sucesso no EAG.PYMEN!" -ForegroundColor Green',
        '',
        'Write-Host ""',
        'Write-Host "================================================================" -ForegroundColor Green',
        'Write-Host "          INSTALACAO CONCLUIDA COM SUCESSO!                     " -ForegroundColor Green',
        'Write-Host "================================================================" -ForegroundColor Green',
        'Write-Host "Abra o Editor Grafico (EAG) do TQS para usar a aba G3 Plugins." -ForegroundColor Cyan',
        'Write-Host ""',
        'Add-Type -AssemblyName System.Windows.Forms',
        'Add-Type -AssemblyName System.Drawing',
        '$fOk = New-Object System.Windows.Forms.Form',
        '$fOk.Text = "G3 Engenharia - Plugins TQS"',
        '$fOk.ClientSize = New-Object System.Drawing.Size(500, 340)',
        '$fOk.StartPosition = "CenterScreen"',
        '$fOk.FormBorderStyle = "FixedDialog"',
        '$fOk.MaximizeBox = $false',
        '$fOk.MinimizeBox = $false',
        '$fOk.BackColor = [System.Drawing.Color]::White',
        '$fOk.TopMost = $true',
        '$pnlTop = New-Object System.Windows.Forms.Panel',
        '$pnlTop.BackColor = [System.Drawing.Color]::FromArgb(230, 242, 255)',
        '$pnlTop.Location = New-Object System.Drawing.Point(0, 0)',
        '$pnlTop.Size = New-Object System.Drawing.Size(500, 56)',
        '$fOk.Controls.Add($pnlTop)',
        '$lblOk = New-Object System.Windows.Forms.Label',
        '$lblOk.Text = "CÓDIGO REFINADO COM SUCESSO"',
        '$lblOk.Font = New-Object System.Drawing.Font("Segoe UI", 12, [System.Drawing.FontStyle]::Bold)',
        '$lblOk.ForeColor = [System.Drawing.Color]::FromArgb(15, 23, 42)',
        '$lblOk.TextAlign = [System.Drawing.ContentAlignment]::MiddleCenter',
        '$lblOk.Dock = [System.Windows.Forms.DockStyle]::Fill',
        '$pnlTop.Controls.Add($lblOk)',
        '$pnlNov = New-Object System.Windows.Forms.Panel',
        '$pnlNov.BackColor = [System.Drawing.Color]::FromArgb(248, 251, 255)',
        '$pnlNov.BorderStyle = [System.Windows.Forms.BorderStyle]::FixedSingle',
        '$pnlNov.Location = New-Object System.Drawing.Point(20, 72)',
        '$pnlNov.Size = New-Object System.Drawing.Size(460, 206)',
        '$fOk.Controls.Add($pnlNov)',
        '$lblData = New-Object System.Windows.Forms.Label',
        '$lblData.Text = "ATUALIZAÇÃO 04/12/26"',
        '$lblData.Font = New-Object System.Drawing.Font("Segoe UI", 9, [System.Drawing.FontStyle]::Bold)',
        '$lblData.ForeColor = [System.Drawing.Color]::FromArgb(37, 99, 235)',
        '$lblData.Location = New-Object System.Drawing.Point(14, 12)',
        '$lblData.Size = New-Object System.Drawing.Size(430, 20)',
        '$pnlNov.Controls.Add($lblData)',
        '$lblNov = New-Object System.Windows.Forms.Label',
        '$lblNov.Text = "• Desfazer universal no painel lateral: desfaz em 1 clique tudo o que o último plugin fez.`r`n`r`n• Arredondar Valor Cota: corrigido para não alterar a inclinação de cotas inclinadas e adicionado aviso de confirmação `"Cotas arredondadas!`".`r`n`r`n• Detalhe Eixo Pilar: agora puxa o valor arredondado da planta e agrupa pilares com detalhes idênticos no mesmo círculo."',
        '$lblNov.Font = New-Object System.Drawing.Font("Segoe UI", 9)',
        '$lblNov.ForeColor = [System.Drawing.Color]::FromArgb(51, 65, 85)',
        '$lblNov.Location = New-Object System.Drawing.Point(14, 38)',
        '$lblNov.Size = New-Object System.Drawing.Size(430, 156)',
        '$pnlNov.Controls.Add($lblNov)',
        '$btnOk = New-Object System.Windows.Forms.Button',
        '$btnOk.Text = "OK"',
        '$btnOk.Font = New-Object System.Drawing.Font("Segoe UI", 9, [System.Drawing.FontStyle]::Bold)',
        '$btnOk.BackColor = [System.Drawing.Color]::FromArgb(37, 99, 235)',
        '$btnOk.ForeColor = [System.Drawing.Color]::White',
        '$btnOk.FlatStyle = [System.Windows.Forms.FlatStyle]::Flat',
        '$btnOk.FlatAppearance.BorderSize = 0',
        '$btnOk.Size = New-Object System.Drawing.Size(110, 34)',
        '$btnOk.Location = New-Object System.Drawing.Point(195, 292)',
        '$btnOk.DialogResult = [System.Windows.Forms.DialogResult]::OK',
        '$fOk.AcceptButton = $btnOk',
        '$fOk.Controls.Add($btnOk)',
        '$fOk.ShowDialog() | Out-Null'
    ]

    with open(os.path.join(tmp_dir, 'instalar.ps1'), 'w', encoding='utf-8-sig') as f:
        f.write('\n'.join(ps1_lines))

    # 4. Criar Instalar_Plugins.bat
    bat_content = '''@echo off
title Instalador G3 Plugins TQS
echo ================================================================
echo       G3 ENGENHARIA - INSTALADOR DE PLUGINS TQS
echo ================================================================
echo.
echo Executando instalador automatizado...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
echo.
pause
'''
    with open(os.path.join(tmp_dir, 'Instalar_Plugins.bat'), 'w', encoding='latin1') as f:
        f.write(bat_content)

    # 5. Criar LEIAME.txt atualizado
    leiame_content = '''================================================================================
             G3 ENGENHARIA - INSTALADOR DE PLUGINS PARA O TQS
================================================================================

COMO INSTALAR:
1. Extraia este arquivo ZIP em qualquer pasta.
2. Dê dois cliques em "Instalar_Plugins.bat".
3. O instalador cuidará de tudo automaticamente:
   - Verifica se o Python está instalado no Windows com PATH. Se não estiver,
     baixa e instala o Python oficial silenciosamente.
   - Instala a biblioteca oficial do TQS (TQSPythonInterface) via pip.
   - Copia todos os plugins para a pasta C:\\TQSW\\EXEC\\PYTHON.
   - Configura o menu "G3 Plugins" no EAG.PYMEN.
4. Abra o TQS e entre no Editor Gráfico (EAG) para usar a aba "G3 Plugins".

ITENS INCLUÍDOS:
- Desenhar Escada (MEUPLUGIN.py)
- Armar Escada (armacao_escada.py, diagrama_escada.png)
- Armar Laje (Horizontal) (Laje_Horizontal.py)
- Armar Laje (Vertical) (Laje_Vertical.py)
- Armar Laje Geral (Laje.py)
- Armar Capitel (Capitel.py)
- Armar Furos em Laje (Furos.py)
- Armação de Punção (Puncao.py, diagrama_cotas.png)
- Como Usar (como_usar.py)
- Biblioteca TQSPythonInterface (TQSPythonInterface-2.1.7-py313-none-any.whl)

================================================================================
'''
    with open(os.path.join(tmp_dir, 'LEIAME.txt'), 'w', encoding='latin1') as f:
        f.write(leiame_content)

    # 6. Regravar o ZIP
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zout:
        for root, dirs, files in os.walk(tmp_dir):
            for file in files:
                full_p = os.path.join(root, file)
                rel_p = os.path.relpath(full_p, tmp_dir)
                zout.write(full_p, rel_p)
    print('G3_Plugins_Instalador.zip created and updated successfully!')

    # 7. Sincronizar tambem a pasta descompactada no Desktop, se existir
    desktop_folder = r'C:\Users\G3B\Desktop\instalador'
    if os.path.exists(desktop_folder):
        desktop_cotas = os.path.join(desktop_folder, 'arquivos_plugin', 'cotas')
        if os.path.isdir(desktop_cotas):
            shutil.rmtree(desktop_cotas, ignore_errors=True)
        for root, dirs, files in os.walk(tmp_dir):
            rel = os.path.relpath(root, tmp_dir)
            target_dir = os.path.join(desktop_folder, rel)
            os.makedirs(target_dir, exist_ok=True)
            for f in files:
                shutil.copyfile(os.path.join(root, f), os.path.join(target_dir, f))
        # Tambem atualiza a copia do .zip dentro da pasta instalador, se existir
        desktop_zip_copia = os.path.join(desktop_folder, 'G3_Plugins_Instalador.zip')
        if os.path.exists(desktop_zip_copia):
            shutil.copyfile(zip_path, desktop_zip_copia)
            print('Updated copy: ' + desktop_zip_copia)
        print('C:\\Users\\G3B\\Desktop\\instalador folder synchronized successfully!')

    # 8. Publicar na pasta de rede SOMENTE quando solicitado explicitamente (--publicar-rede)
    if PUBLICAR_NA_REDE:
        try:
            if os.path.exists(PASTA_REDE_ATUALIZACAO):
                rede_zip = os.path.join(PASTA_REDE_ATUALIZACAO, 'G3_Plugins_Instalador.zip')
                shutil.copyfile(zip_path, rede_zip)
                print('Updated network copy: ' + rede_zip)
        except Exception as e_rede:
            print('Warning: could not sync network copy: ' + str(e_rede))
finally:
    shutil.rmtree(tmp_dir, ignore_errors=True)
