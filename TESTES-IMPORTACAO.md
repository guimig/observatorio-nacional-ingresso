# Verificação local do perfil público C0 — 21/12/2026

Partida: checkpoint operacional IMP-010-CK001, v0.10.0, SQLite schema 5. Verificação local integral da origem: CRC e 281/281 hashes. Geradores reproduziram os hashes de todos os 123 arquivos PDF/XLSX/OCR sintéticos. Publicação limitada à lista positiva de código, esquemas, fixtures, testes, metadados do pacote e documentação pública. Registros históricos e configuração/identificadores internos excluídos. Não houve cópia de dados científicos reais, banco de pesquisa, credenciais, workflows ou bibliotecas binárias de terceiros.

## Resultados

| Teste | Resultado |
|---|---|
| CLI estrutural | STRUCTURE_OK; 14 registros fictícios; canApply=false; scientific_approval=false |
| Regressão local Python e paridade JavaScript | 886/886, zero falhas, erros ou saltos |
| TMO-008 (pacote separado, local) | 31/31 |
| TMO-009 (pacote separado, local) | 24/24 |
| Total | 941/941 |
| Eventos socket.* nos três processos Python auditados | 0 |
| Corpus binário reproduzido pelos geradores | PDF 35/35, XLSX 55/55, OCR 33/33 |
| Replay da relação documental | docs/imp06-readback.json reproduzido byte a byte, backup consistente |

A primeira execução detectou a omissão de um readback sintético usado por teste legado; foi regenerado pelo código, sem enfraquecer a asserção, e a suíte completa foi repetida. O audit hook de Python não constitui sandbox do sistema operacional nem monitora processos nativos. O OCR executado nesta validação é local e depende de binário/modelo pinados; não equivale à homologação de outro ambiente ou de documentos em português.

Comando: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -B -m unittest discover -s tests -v` (executado via runner local com audit hook de sockets; TMO executado em seus diretórios separados). Sem instalação de dependências.

Nenhuma execução de CI/GitHub Actions foi solicitada. Nenhuma integração com a base científica, publicação científica ou homologação de produção foi realizada.
