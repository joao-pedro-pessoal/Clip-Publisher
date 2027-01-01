# Clip Publisher

Preparação privada de vídeos verticais para TikTok `@clipes.cdk` e Instagram `@clipes_cdk`. Cada destino exige revisão e aprovação humana. O agendamento é local e não envia publicações.

## Começar

Usa Python 3.11 ou superior em Linux, com a base de fusos horários, FFmpeg, ffprobe e OpenSSL instalados. Não há pacotes Python adicionais.

1. Coloca os MP4 finais e os JSON associados em `clips/inbox/`. Usa apenas material autorizado. Preferência por 1080 × 1920, H.264/AAC e menos de 100 MiB. Não é preciso fazer commit dos vídeos.
2. Executa `python3 -m publisher scan`. A fila SQLite identifica o conteúdo por SHA-256 e mantém um estado por conta.
3. Executa `python3 -m publisher dot` para listar os clipes que aguardam texto. O Dot fornece título, legenda e hashtags. A fila inclui sempre `#cdkclips`.
4. Executa `python3 -m publisher serve` e define uma palavra-passe privada no terminal. Abre o painel local na porta 8765 com o utilizador `review`.

## Gerar clipes

**Regras, passos e exemplos para pessoas e para qualquer IA:** [guia/REGRAS.md](guia/REGRAS.md), [guia/COMO-FAZER.md](guia/COMO-FAZER.md), [guia/PROMPT.md](guia/PROMPT.md) e [guia/exemplos/](guia/exemplos/README.md).

`generator/` cria clipes verticais e os JSON associados a partir de um episódio autorizado, e entrega-os em `clips/inbox/` depois de revisão. Ver [generator/README.md](generator/README.md). Não publica.

Consulta o [guia de publicação](docs/publicacao.md) para o formato dos JSON, os horários de Lisboa, a validação do Zernio e as ligações em falta.

## Verificação

```sh
python3 -m unittest discover -s tests -v
python3 scripts/scan_clips.py
```

Os testes usam media sintética, SQLite temporário e um servidor HTTPS local. O scanner original continua a permitir um inventário sem escrever na fila.

## Limites

- Os interruptores de envio em `config/rules.json` permanecem desligados. O [estudo da API oficial do TikTok](docs/tiktok-official.md) está arquivado.
- O site estático em `web/` é independente do painel. Não coloques vídeos privados, bases de dados nem credenciais no site ou em Git.
