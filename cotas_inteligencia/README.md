# `cotas_inteligencia` — Motor de Inteligência de Cotas para TQS (G3 Plugins)

Pasta dedicada e isolada para evoluir a inteligência de cotagem no TQS sem mexer nem quebrar o `cotas_helper.py` atual enquanto desenvolvemos e validamos cada melhoria.

## Mapa dos Arquivos (para nunca se perder)

| Arquivo | Função |
| :--- | :--- |
| `modelos.py` | Estruturas de dados puras (`BBox`, `ConfigEscala`, `CotaExistente`, `Obstaculo`, `CotaIntent`, `CenaForma`) + regra de arredondamento G3. |
| `auditor.py` | **Auditoria espacial (`Critique`)**: detecta `dim_overlap`, `dim_text_collision`, `dim_concrete_collision`, `dim_line_crossing`, `dim_redundant`, `dim_narrow_kicked` e `dim_truth`, gerando um **Score 0–100**. |
| `layout.py` | **Planejamento anti-colisão (`Layout`)**: offsets dinâmicos por escala, supressão de camadas idênticas, empilhamento por níveis (`occupied`) e buscador de corredor interno de menor custo. |
| `refinador.py` | **Refinamento em loop fechado (`Refine`)**: roda `Auditar -> Simular Reparo -> Aplicar -> Reauditar` (até 3 rodadas) com trava **"Do No Harm"**. |
| `tqs_adapter.py` | Ponte segura com `TQSDwg` / `IPOCOT.DLL` (leitura de cena, auditoria somente-leitura de `.DWG` em cópia temporária e executor de reparos). |
| `diagnostico_svg.py` | Gera mapas `.svg` leves (abrem no navegador) destacando colisões de cotas antes e depois. |
| `testes_offline.py` | Testes unitários em Python puro (rodam sem abrir o TQS). |

## Skill associada no Antigravity

A skill foi instalada no caminho oficial descoberto automaticamente pelo **Antigravity IDE** e pelo **Antigravity 2.0**:
- `C:\TQSW\EXEC\PYTHON\.agents\skills\tqs-cotas-inteligencia\SKILL.md`

## Como testar agora mesmo (sem abrir o TQS)

```powershell
python C:\TQSW\EXEC\PYTHON\cotas_inteligencia\testes_offline.py
```

Os SVGs de exemplo serão gerados em `cotas_inteligencia\_saidas_diagnostico\`.

## Próximos passos sugeridos (evolução incremental)

1. **Auditar 1 ou 2 DWGs reais seus (somente leitura):** rodar `auditar_arquivo_dwg("caminho/forma.dwg", gerar_svg_em="...")` para ver o Score real e o mapa visual dos problemas que mais acontecem nas suas fôrmas.
2. **Plug-in no `cotas_helper.py` (fase 1 — leitura + diagnóstico):** adicionar um modo "Auditar Cotas" ou log automático do Score após gerar cotas.
3. **Trocar os offsets fixos do `cotas_helper.py` pelo `layout.py`:** usar `alocar_cadeias_externas` e `escolher_melhor_corredor` para eliminar colisões já na criação.
4. **Ativar o loop `refinador.py` pós-cotagem:** resolver `dim_overlap`, `dim_redundant` e cotas estreitas automaticamente com garantia "Do No Harm".
5. **Atualizar `build_installer.py`** apenas quando o pacote estiver validado em produção.
