# Continuidade operacional — IMP-010-CK001 / perfil público C0

## Escopo autorizado

Versionamento da fundação operacional 0.10.0 (IMP-001 a IMP-015) a partir do checkpoint IMP-010-CK001. Apenas código, contratos técnicos de ensaio e fixtures sintéticas. Sem novos itens de implementação, workflows, integração, operação científica ou publicação de resultados.

## Estado

- IMP-01: núcleo modular, esquemas JSON, segurança inicial e fixtures.
- IMP-02: seis operadores e guardas, paridade Python–JavaScript.
- IMP-03: persistência SQLite (migrações, integridade, transações, replay).
- IMP-04: monitor persistente com transporte simulado.
- IMP-05: identidade documental e deduplicação.
- IMP-06: relações, retificações, anexos, versões e divergências, com revisão simulada.
- IMP-07: extração HTML/CSV.
- IMP-08: PDF textual.
- IMP-09: XLSX literal.
- IMP-010: OCR local opcional, orientação, caixas, confiança e revisão; falha fechada.
- SQLite schema 5; nenhuma alteração de regra de cálculo, migração ou portão de autorização.

## Perfil público

Esta importação é uma derivação deliberada, não cópia integral do pacote privado. Reidentificadores de revisão, referências a fontes internas, registros de execução e status real de liberação foram excluídos. O catálogo preserva campos e guardas técnicos para testes, sem observações empíricas; as anotações de fonte e limite dos indicadores permanecem somente no pacote original. A referência sintética usa versão de conteúdo fictícia e digest próprio; os envelopes, fixtures integradas e testes de pinagem foram coerentemente recalculados. Mantidos todos os bloqueios (PL003 bloqueado, demais estados de ensaio pendentes; release=false, canApply=false). Os binários de testes C0 são os mesmos do checkpoint. A versão do software não muda em razão da importação.

O checkpoint privado anterior registrou 886 testes locais e 55 regressões TMO separadas. Esses resultados são históricos e não equivalem a CI neste repositório. Os resultados efetivos da importação estão em TESTES-IMPORTACAO.md.

## Retomada

Próximo item elegível, somente mediante autorização: **IMP-011 / IMP-016 — reconstrução determinística de quadros C0**. Reutilizar os extratores; preservar múltiplos cabeçalhos, continuidade entre páginas, mesclagens, totais, parcelas, coordenadas e literais. Insuficiência não gera valores; conciliação aritmética não prova validade científica. Conferir critérios Q01–Q30 aplicáveis contra EMI-F08-ESPEC-002 (referência de especificação mantida separadamente), sem antecipar IMP-017. Antes da execução, conferir autorização, HEAD, manifesto, ambiente e referência científica por canal autorizado; não sincronizar dados científicos com o repositório.

Para reversão preserve o commit inicial e o checkpoint original; eventual reversão deve ser aditiva e autorizada, não reescrever histórico. Não habilitar ações executáveis remotas, segredos, autenticação ou integração sem nova decisão.
