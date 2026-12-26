# Integração TikTok oficial — estudo arquivado para o projeto privado

**Decisão recomendada (26/12/2026): não submeter esta aplicação privada para revisão.** As [App Review Guidelines](https://developers.tiktok.com/docs/en/app-review-guidelines) excluem aplicações de utilização privada ou pessoal, não apenas a modalidade Direct Post. O teste em Sandbox não constitui aprovação para produção. Preservar o estudo para uma futura utilização elegível; continuar com uma integração de publicação autorizada, escolhida pelo proprietário. Nenhuma ligação a um intermediário é ativada automaticamente.

Objetivo: receber os clipes do repositório, preparar metadados e enviá-los à caixa de entrada TikTok utilizando o produto oficial Content Posting API, se o TikTok aprovar a aplicação e o acesso necessário. Não utilizar Buffer, Zernio ou automação de sessão/cookies.

## Limites que condicionam a arquitetura

- Direct Post exige `video.publish`, auditoria para publicações públicas e apresentação das opções do criador. As orientações oficiais não aceitam utilitários de publicação destinados apenas às contas de quem desenvolve ou da respetiva equipa. Não assumir elegibilidade para este projeto privado.
- Upload API envia o vídeo como rascunho à caixa de entrada. Requer aplicação registada, aprovação do âmbito `video.upload` e autorização explícita da conta. A publicação final acontece no TikTok. Este âmbito também está sujeito à decisão do TikTok; não é uma forma de evitar revisão.
- Até cinco uploads pendentes por utilizador num período de 24 horas. A fila pode conter muitos mais clipes: respeita a ordem de entrada, evita duplicados, consulta o estado dos envios pendentes e aguarda quando o serviço sinalizar que o limite foi atingido. O limite é do TikTok, incluindo rascunhos feitos por outros clientes; não se presume que cinco vagas estão disponíveis. Não enviar um novo clipe enquanto o estado do anterior for incerto.
- A ligação oficial por OAuth e os segredos ficam no servidor. Nenhum token, segredo ou URL de upload temporária deve ser guardado em Git.
- O upload do MP4 pode usar FILE_UPLOAD a partir de um trabalhador que leia a fonte GitHub autorizada, sem disponibilizar o vídeo num URL público.
- O endpoint de rascunhos de vídeo não contém campo de título/legenda: mostrar ao utilizador texto e hashtags preparados, para confirmar e inserir na app TikTok. Não prometer preenchimento automático do texto via Upload API.
- O modo de publicação continua desativado até confirmar elegibilidade, destino e teste.

## Implementação planeada

1. Criar uma aplicação em https://developers.tiktok.com/ com Content Posting API.
2. Configurar um domínio e URL de callback HTTPS, verificação do domínio/URLs conforme os requisitos, páginas de privacidade/termos verdadeiras; solicitar `video.upload` se a utilização for elegível.
3. Após aprovação, autorizar a conta de clipes por OAuth oficial; manter credenciais isoladas do Best Fits.
4. Validar um MP4 próprio (idealmente 1080×1920, H.264, 23–60 fps e áudio autorizado). Mostrar pré-visualização e conta exata.
5. Iniciar upload na API de rascunhos, enviar os bytes ao URL devolvido e consultar o estado; apenas considerar publicado após confirmação TikTok, não quando há rascunho.
6. Só ativar a automação depois de um teste real aprovado pelo proprietário. Se o TikTok não aprovar o uso, permanecer na publicação nativa manual no TikTok Studio.

## Referências oficiais

- [Overview](https://developers.tiktok.com/docs/en/content-posting-api-overview)
- [Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines)
- [Upload Content as a Draft](https://developers.tiktok.com/docs/en/content-posting-api-get-started-upload-content)
- [Upload a Video as a Draft](https://developers.tiktok.com/docs/en/content-posting-api-reference-upload-video)
- [Media requirements](https://developers.tiktok.com/docs/en/content-posting-api-media-requirements)
