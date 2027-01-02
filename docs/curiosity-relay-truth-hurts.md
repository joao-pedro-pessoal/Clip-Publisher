# Curiosity Relay — piloto Truth Hurts
Atualizado em 2027-01-02. Documento de contexto; **não ativa qualquer rotina de publicação ou submissão**.

## Objetivo
Criar uma marca de clipes de desporto em inglês, sustentável ao longo de vários meses. Começar com um piloto de NBA que não dependa de audiência anglófona comprovada; mais tarde avaliar campanhas recorrentes de desporto. A campanha Truth Hurts é um teste, não uma promessa de 90 dias de rendimento.

- Campanha: [Truth Hurts](https://contentrewards.com/c/campaigns/0f9f2e51-b742-4449-b5d7-f7ad587b0dc1), GOAT Farm Sports.
- Tema: debates da NBA com Paul Pierce, Brandon Jennings, Rashad McCants e Treasure Wilson. Escolher opiniões, análises, comparações e histórias desportivas interessantes; excluir insultos, ataques pessoais, promoção de apostas e excertos que descontextualizem alguém.
- Em 02/01/2027: campanha aberta; $0,50 brutos por mil visualizações elegíveis, mínimo $0,50 (1.000 views), teto $100 por clipe, aproximadamente $987 de saldo. Só aceita TikTok. Não existe data oficial de fim confirmada. Revalidar antes de cada futura produção/publicação.
- No estudo entregue a 02/01, 2 de 4 clipes de contas até 1.000 seguidores e com pelo menos 48h chegaram ao limiar; mediana 1.708. Isto não é taxa de aprovação nem probabilidade garantida. Uma amostra de quatro é pequena; não extrapolar a outras plataformas.
- A regra de idade, seguidores e percentagem geográfica não consta do trecho do briefing fornecido. Confirmar o briefing integral e a elegibilidade antes de publicar.
- Destino eventual: TikTok **@curiosityrelayclips**, numa ligação exclusiva do Zernio. Instagram da Curiosity Relay já existe, mas NÃO é destino desta campanha. Não usar contas CdK ou Best Fits.
- Possível próxima campanha, após provar audiência: [CLASH — 4 CFB Experts](https://contentrewards.com/c/campaigns/6cf14ad8-8864-4af9-9b2d-e9b1cf3e5ceb), histórico de várias edições; exige 40% Tier 1 segundo o estudo de 02/01, outras condições devem ser validadas. Não ativar agora; não transferir as regras de Truth Hurts.

## Regras fornecidas para Truth Hurts
1. Apenas excertos dos materiais oficiais de Truth Hurts autorizados pela campanha.
2. Incluir a menção **@truth_hurts_show** na legenda.
3. Legenda e texto no ecrã devem respeitar a segurança da marca.
4. Sobrepor em todos os clipes o logótipo oficial da pasta Logos fornecida, legível e presente durante todo o excerto.
5. Nunca distorcer o que foi dito, alterar a sequência das palavras ou retratar o elenco de forma depreciativa.
6. Violações desqualificam. Não inventar regras nem confundir com outras campanhas. O logótipo e os vídeos oficiais ainda precisam de ser disponibilizados; não os reconstruir nem utilizar cópias de terceiros.
7. Divulgar a relação comercial de modo claro, conforme plataforma e briefing, incluindo #ad e o rótulo nativo quando necessário. Não existe hashtag temática específica obrigatória nas regras fornecidas; sugerir hashtags precisas em inglês, sem #cdkclips.

## Piloto proposto
Até 12 clipes distintos, ao longo de uma semana; primeiro renderizar e rever 3–4 para validar a qualidade, depois completar apenas os momentos realmente bons. Trabalhar no ambiente cloud já disponível, sem processamento pesado no PC, APIs pagas ou subscrições adicionais. Reaproveitar os componentes do gerador existente (transcrição, análise, FFmpeg e reenquadramento), em vez de reescrever o projeto.

Formato recomendado (não requisito oficial): MP4 H.264 + AAC, 1080x1920, preferencialmente 20–45 s, máximo 60 s se o contexto precisar; abertura forte nos primeiros dois segundos sem cortar ressalvas; excerto contínuo, sem música acrescentada ou áudio protegido de fontes externas; diálogo original e legendas EN sincronizadas, legíveis e fora da zona de ícones; nomes/jogadores/equipas revistos ouvindo o áudio. Título curto fiel ao conteúdo, 1–2 frases de caption com @truth_hurts_show e hashtags pertinentes (ex.: #NBA #Basketball #NBATalk quando aplicáveis), sem clickbait ou falsa citação. Usar material e logótipo autorizado, sem filtros que alterem o elenco nem sobrepor elementos às caras.

## Separação técnica e entrega
O repo é público. AGENTS.md, guia/ e o gerador atual foram feitos para CdK. Lê-os para respeitar os limites de segurança e reutilizar código, mas não uses as regras específicas do CdK para Truth Hurts. Mantém config/rules.json, clips/inbox/, clips/legendas/, base SQLite, rotina [CDK-SYNC-TEST], contas e histórico CdK intactos. CdK continua em standby. Não modificar Best Fits.

- Trabalhar numa área própria, por exemplo `generator/output/curiosity-relay/truth-hurts/<episode-id>/` (verificar .gitignore e garantir que os MP4, ficheiros de origem, transcrições completas, URLs privadas e credenciais não entram no Git). Para integração futura, uma fila distinta `clips/curiosity-relay/truth-hurts/inbox/` e uma base de dados separada; o scanner atual é específico do CdK, pelo que NÃO correr a fila existente nessa pasta, nem permitir que acrescente #cdkclips.
- Se for necessário adaptar o gerador, criar uma branch separada e perfil explícito; não mudar defaults CdK. Fazer pré-teste com mídia sintética e testes de regressão, antes de processar o excerto oficial autorizado.
- Nome estável: `truth-hurts-<episode-id>-clip01.mp4`, etc.; sidecar `.dot.json` com `sha256`, `title`, `caption`, `hashtags` em inglês, além de metadados de rastreio (campaign slug, fonte/ID público autorizado, início/fim no original, duração, hash de origem, revisão de áudio/legendas/logótipo, estado review_required). Não colocar links privados, IDs de conta internos ou dados pessoais no JSON a partilhar. Manifesto separado com classificação e motivo de rejeições.
- QA: SHA-256, ffprobe, dimensões, codec, áudio, legendas, duração, presença do logo e contexto; evitar intervalos e hashes duplicados. Mostrar cada clipe com texto e ordem proposta; devolver menos de 12 se não houver 12 momentos adequados.
- NÃO fazer commit de MP4, logo, material original ou transcrições privadas num repos público. Só entregar mídia por canal privado autorizado, e apenas colocar os ficheiros finais num destino compatível depois de autorização específica para essa transferência. Documentação e código sem segredos podem integrar o GitHub conforme pedido.
- Não publicar, agendar, abrir issues de sincronização ou submeter nada. Antes de futura publicação com aprovação explícita do João: verificar campanha ativa, link de conta exato, capacidade de submissão do perfil no Content Rewards, hash, texto e regras. Não usar Instagram nesta campanha. Após a publicação, cada link público deve ser submetido em até 30 minutos (ver [ajuda oficial](https://help.contentrewards.com/en/articles/15319814-submit-a-video)); verificar recibo e guardar separadamente o estado de publicação/submissão, sem duplicar. A integração Claude do CdK está em modo de teste e não deve ser usada aqui.
- Métricas do piloto (48h e 7 dias): views por clipe, mediana, % >=1.000, saves/partilhas quando disponíveis, população geográfica se acessível, elegibilidade/aprovação e rendimento líquido efetivo; fechar o piloto e decidir após análise. Não inferir pagamento de views públicas sem recibo.

## Prompt para Claude Code / Claude Cloud
```text
Trabalha no repositório joao-pedro-pessoal/Clip-Publisher, branch main atualizada. Lê AGENTS.md, generator/README.md e docs/curiosity-relay-truth-hurts.md. O pedido tem como âmbito Curiosity Relay / Truth Hurts, NÃO CdK. Prepara um piloto de até 12 clipes NBA em inglês. Primeiro verifica se consigo fornecer os vídeos e o logótipo oficiais da campanha; se faltarem, indica exatamente o que falta e não uses material alternativo. Reaproveita o gerador existente, num ambiente cloud, sem custos extra. Se precisares de adaptar código, cria um perfil/branch isolado, testa sinteticamente e mantém os defaults, testes, ficheiros e rotinas CdK intactos. Faz 3–4 clipes iniciais de qualidade para revisão e só depois completa até 12; seguir rigorosamente o briefing, menção @truth_hurts_show, logo e legendas EN, sem distorções ou conteúdos inseguros. Faz QA dos hashes e MP4s, prepara títulos/legendas/hashtags em inglês e manifesto privado. Mostra o resultado, a ordem sugerida e eventuais limitações. O destino futuro é apenas TikTok @curiosityrelayclips. Não publiques, agendes, submetas, cries issues nem faças commit de vídeos ou ativos privados sem autorização explícita. Não mexas em CdK, Best Fits, Zernio, configurações ou credenciais.
```
