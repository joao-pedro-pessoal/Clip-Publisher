# Clip Publisher

Projeto independente para receber clipes finais e publicar vídeos verticais. Primeira integração: TikTok; futuras: YouTube Shorts e Instagram Reels.

## Adicionar clipes

Coloca o MP4 final em `clips/inbox/`, com nome único (ex.: `2026-12-27-001.mp4`), e faz commit em main. Usa apenas vídeos e áudio que estás autorizado a publicar. Preferência: 1080×1920, H.264/AAC e menos de 100 MiB. O upload web do GitHub tem o limite de 25 MiB por ficheiro; ficheiros maiores podem exigir Git ou outro armazenamento autorizado.

## Gerar clipes

`generator/` cria clipes verticais a partir de um episódio autorizado e entrega-os nesta inbox depois de revisão. Ver [generator/README.md](generator/README.md). Não publica.

## Processo

GitHub → identificação por hash → validação do vídeo → títulos/hashtags de acordo com regras do projeto → revisão → serviço de publicação → confirmação por URL pública.

Cada destino tem registo independente de estado, com proteção contra duplicados por hash do conteúdo e identidade da conta. Um envio incerto requer reconciliação antes de qualquer repetição.

## Configuração

- `config/rules.json`: preferências de publicação; inicialmente desativadas.
- `scripts/scan_clips.py`: inventário local; não publica nem modifica os vídeos.
- TikTok: [integração oficial por rascunhos](docs/tiktok-official.md), sem intermediários; pendente de elegibilidade, aprovação do âmbito e autorização da conta.
- YouTube e Instagram: fase seguinte.

Nenhuma credencial deve ser guardada em Git. Mantém o repositório privado se os clipes ainda não estiverem publicados. A data, conta e texto devem ser confirmados no fluxo de revisão antes do primeiro envio.