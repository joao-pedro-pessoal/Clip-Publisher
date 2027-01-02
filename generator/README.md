# Gerador de clipes CdK

Transforma um episódio autorizado em MP4 verticais com legendas e um JSON por clipe. **Não publica nada.** O Dot usa os ficheiros depois, com revisão humana, via Zernio.

Custo: zero. Não usa APIs pagas nem chaves. A transcrição é local; a escolha de momentos usa o login do Claude Code (conta para os limites da subscrição) ou uma heurística local.

## Usar

```bash
generator/setup.sh
```

```bash
python3 generator/cdk_clips.py generate generator/input/episodio.mp4 --episode-id EP001 --authorized --start 600 --duration 720
```

O primeiro comando prepara tudo (cerca de 2 GB, 3 minutos; repetir só faz o que falta). O segundo processa 12 minutos a partir do minuto 10. Sem `--start`/`--duration`, processa o episódio inteiro.

Resultado em `generator/output/EP001/` (ignorado pelo Git):

- `cdk-EP001-clip01.mp4`: 1080×1920, H.264 + AAC, −14 LUFS.
- `cdk-EP001-clip01.json`: episódio, tempos de início e fim no original, duração, transcrição, resumo, SHA-256, `#cdkclips`, enquadramento e resultado das verificações.
- `manifest.json`: estado de cada clipe (`planned`, `ready`, `rejected`, `failed`, `delivered`), caminhos, tempos e recursos.
- `transcript-*.json`: transcrição guardada, para não repetir trabalho.

Depois de ver os clipes:

```bash
python3 generator/cdk_clips.py deliver generator/output/EP001 --clips cdk-EP001-clip01 --confirm-third-party-access
```

Copia MP4 e JSON para `clips/inbox/` e atualiza `clips/manifest.json`. A fila lê-os aí com `python3 -m publisher scan` ([guia](../docs/publicacao.md)); não é preciso commit se a fila correr na mesma máquina.

> **O repositório é público.** Um MP4 com commit em `clips/inbox/` pode ser visto e descarregado por qualquer pessoa, e continua no histórico do Git mesmo depois de apagado. O JSON inclui a transcrição do excerto. Por isso `deliver` recusa-se sem `--confirm-third-party-access`.

## Entregar o episódio ao ambiente cloud

O ficheiro nunca entra neste repositório. O gerador precisa dele em `generator/input/` (ignorado pelo Git). Preferir 1080p, com o áudio original.

1. **Repositório privado à parte (recomendado).** Criar uma *release* num repositório privado teu e anexar o MP4 (até 2 GiB por ficheiro). Dar à sessão acesso a esse repositório e indicar o nome da release.
2. **Link temporário assinado** de Google Cloud Storage, Amazon S3 ou Cloudflare R2, serviços já permitidos pela rede deste ambiente. Outros alojamentos têm de ser autorizados nas definições de rede.

Para o primeiro teste basta um excerto. No computador, sem recodificar:

```bash
ffmpeg -ss 00:10:00 -i episodio.mp4 -t 00:12:00 -c copy excerto.mp4
```

Um excerto é outro ficheiro, com tempos próprios: usar outro ID (`EP001A`). Assim `EP001` fica livre para o episódio completo.

## Como funciona

1. **Transcrição.** Whisper large-v3-turbo (int8, CPU) escreve o texto. O modelo ONNX não dá tempos por palavra, por isso o Parakeet v3 ouve o mesmo áudio e serve de relógio. A concordância entre os dois fica no JSON; se for baixa, o clipe é rejeitado ou marcado para revisão.
2. **Escolha.** O Claude recebe frases numeradas e só pode devolver intervalos contínuos; o texto vem sempre da transcrição. Cada clipe abre na frase mais forte do momento, sem mudar a ordem da conversa. Entre 25 e 60 s, até 90 s quando o contexto o exige.
3. **Imagem.** O [Podcli](https://github.com/nmbrthirteen/podcli) (AGPL-3.0, fixado num commit, executado como programa externo) corta e reenquadra: segue a cara nos planos fechados e usa split screen quando há duas pessoas. Num plano geral com as duas à mesa, o módulo faz o split ele próprio, porque o Podcli confunde estátuas e quadros com caras.
4. **Legendas e som.** FFmpeg/libass. As legendas evitam os botões da direita e o rodapé do TikTok/Reels; em split ficam entre as duas caras. O áudio é o original, contínuo, só com ajuste de volume. Com o Claude, as palavras mal ouvidas são corrigidas comparando dois motores de transcrição; só entram trocas de som parecido, registadas em `caption_corrections` no JSON.
5. **Verificação.** `scripts/scan_clips.py`, ffprobe, volume, silêncios, imagem preta, durações e tamanho (limite interno de 95 MiB).

Sem `claude` disponível, `--selector auto` passa para a heurística. `--selector heuristic` força-a e mantém a transcrição na máquina; com o Claude, o texto do episódio é enviado à Anthropic através do teu login.

## Rever e refazer

Cada clipe leva um título fixo no topo (escondido no split, para não tapar caras) e legendas de até 4 palavras com a palavra dita a cor. Para mudar título, corte ou legendas depois de ver, cria um JSON e repete o comando com `--edits`; só esses clipes são refeitos. Os tempos são em segundos do ficheiro de origem. Um clipe já entregue não se altera.

```json
{"cdk-EP001-clip01": {"title": "E se a bolsa cair 40%?", "start": 370.4, "end": 396.6,
  "corrections": [{"from": "drag down", "to": "drawdown"}]}}
```

## Repetir sem duplicar

- Mesmo ficheiro e intervalo: nada é refeito. Só se renderiza o que falta, falhou ou foi alterado.
- `--more` procura os momentos que faltam para o objetivo da duração (ou mais alguns, se já foi atingido), sem sobreposição nem texto semelhante aos existentes.
- O mesmo ID com outro ficheiro é recusado.
- `clips/manifest.json` guarda o que foi entregue, para outra sessão cloud saber o que já existe. Os rascunhos em `generator/output/` perdem-se quando o ambiente é reciclado.

## Configuração

O número de clipes depende da duração: cerca de um por cada `minutes_per_clip` (8) minutos, entre `min_per_episode` e `max_per_episode`. É um máximo: momentos fracos não são forçados.

| Episódio | Até |
|---|---|
| 30 min | 4 clipes |
| 1 h | 8 clipes |
| 2 h | 15 clipes |
| 2 h 40 | 20 clipes |

`config.json`: número e duração dos clipes, modelo do Claude, legendas e título (letra, cor, posição), `captions.replacements` (correções palavra a palavra, por exemplo nomes próprios) e limites de qualidade.

## Limitações

- Não identifica quem fala. Num plano com duas pessoas mostra as duas; com três ou mais, o split mostra só duas e o JSON avisa.
- As legendas são automáticas, mesmo depois de corrigidas: nomes, calão, termos técnicos e fala sobreposta precisam de revisão.
- A heurística não percebe o assunto: pode acabar já no tema seguinte, e o resumo dela é só o início do excerto. Serve de recurso; preferir o Claude.
- A escolha dos momentos e os resumos são sugestões; `review_required` é sempre `true`.
- Só CPU. Ver os tempos medidos em [docs/PILOT.md](docs/PILOT.md).

## Testes

```bash
python3 -m unittest discover -s generator/tests
```

`tests/make_synthetic_episode.py` cria um episódio falso (vozes TTS abertas e caras desenhadas). Processa-se com `--test-media`: os clipes chamam-se `test-cdk-…` e `deliver` recusa-os sempre.

## Perfil Truth Hurts (Curiosity Relay)

`truth_hurts.py` reutiliza este gerador para clipes NBA em inglês, com logótipo durante todo o clipe, sem alterar o CdK. As regras estão em [docs/curiosity-relay-truth-hurts.md](../docs/curiosity-relay-truth-hurts.md). Não tem comando de entrega: tudo fica em `generator/output/curiosity-relay/` (ignorado pelo Git).

```bash
python3 generator/truth_hurts.py generate generator/input/video.mp4 --episode-id EP001 --logo generator/input/logo.png --authorized
```

```bash
python3 generator/truth_hurts.py package generator/output/curiosity-relay/truth-hurts/EP001 --texts textos.json
```

`textos.json`: `{"clips": {"truth-hurts-EP001-clip01": {"title": "...", "caption": "... @truth_hurts_show", "hashtags": ["#ad", "#NBA"], "why": "..."}}, "rejected": {}}`. A ordem dos clipes é a ordem recomendada.
