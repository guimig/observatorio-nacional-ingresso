# Observatório do Ingresso no EMI — motor operacional Python

Versão operacional **0.10.0**, perfil público de desenvolvimento exclusivamente sintético (C0), derivado do checkpoint IMP-010-CK001. Não é publicação científica, implantação ou base de produção. A referência de conteúdo `0.0.0` é um marcador fictício; o esquema técnico `1.0-rc11` e o SQLite schema 5 são independentes da versão operacional. Nenhuma autorização de aplicação ou liberação científica é concedida.

## Estrutura

| Caminho | Função |
|---|---|
| `src/emi/` | Validação estrutural, seis operadores determinísticos, persistência SQLite, monitor simulado, identidade/relações documentais, extratores HTML/CSV/PDF/XLSX e OCR local opcional |
| `contracts/` | Esquemas JSON versionados e perfil de compatibilidade sintético; não representam a autorização ou a versão científica vigente |
| `javascript/` | Núcleo de cálculo em JavaScript para teste de equivalência local; não é implantação Apps Script |
| `fixtures/` | Geradores, corpora fechados exclusivamente sintéticos, inclusive amostras intencionalmente inválidas, e demonstrações |
| `tests/` | Regressões locais, negativas e paridade Python–JavaScript |
| `CONTINUIDADE.md` | Marco, decisões, limites e próximo item elegível |

## Ensaios locais

Em ambiente isolado, Python 3.11+ e dependências declaradas em `pyproject.toml` já disponíveis. Node local para paridade. Não há instalação automática ou workflow. Os extratores PDF textual e OCR requerem os extras opcionais com as versões declaradas; o OCR real requer Tesseract e modelo local exatos, ver `src/emi/ocr_adapter.py`. O corpus foi gerado com fontes e versões pinadas; fixtures binárias são incluídas para permitir replay sem regeneração. O OCR permanece desabilitado por padrão e não usa IA externa. O módulo OCR utiliza controles de recursos POSIX; requalificar em outros ambientes. pypdfium2 e openpyxl servem somente aos verificadores independentes opcionais, não ao caminho de extração.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -B -m emi
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -B -m unittest discover -s tests -v
```

No PowerShell, defina `$env:PYTHONPATH="src"` antes dos comandos Python. Não abrir os arquivos negativos de teste em aplicativos de escritório/visualizadores; o processamento é restrito aos adaptadores testados. Os scripts de demonstração em `fixtures/` operam apenas no corpus fechado e, quando necessário, em SQLite temporário. Não copiar dados reais para esses diretórios.

## Fronteira operacional

- Preservar proveniência, literais, temporalidade, divergências e qualidade; ausência não é zero. Nunca aprovar ou aplicar evidência automaticamente. O modelo C0 não certifica anonimização nem validade científica.
- Sem coleta documental real, listas nominais, credenciais, banco real, Google Sheets, Apps Script remoto, WIF, IA externa, implantação, workflows ou gastos.
- A referência pública substitui identificadores de revisão e estado interno por marcadores sintéticos; as regras executáveis e bloqueios são preservados. Não usar esta referência para operar dados da pesquisa.
- O pacote original permanece separado, sem alteração. Os hashes da árvore pública não são os do pacote privado, e bancos experimentais vinculados a um perfil não devem ser reutilizados em outro.
- Este repositório recebe código experimental; qualquer licença de redistribuição, implantação, integração científica ou publicação de dados depende de decisão específica. Nenhuma licença nova é atribuída nesta importação.
