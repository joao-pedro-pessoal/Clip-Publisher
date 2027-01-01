# Como fazer, do episódio à entrega

Lê primeiro as [regras](REGRAS.md). Os comandos correm na raiz do repositório, em Linux. Os detalhes técnicos estão em [generator/README.md](../generator/README.md).

## 1. Preparar

```bash
generator/setup.sh
```

```bash
python3 generator/cdk_clips.py check
```

Descarrega cerca de 2 GB, só da primeira vez.

O login do Claude Code é opcional. Sem ele, a escolha automática é mais fraca. Outra IA deve escolher os momentos ela própria (passo 4).

## 2. Receber o episódio

1. Confirma que o ficheiro foi dado ou autorizado pela pessoa responsável.
2. Copia-o para `generator/input/`. Essa pasta não vai para o Git.
3. Dá-lhe um ID: `EP167` para o episódio completo. Se vier em partes, cada ficheiro tem o seu: `EP167A`, `EP167B`.
4. Vê o início e o fim. Aponta a que segundo começa a conversa e quando entram anúncios ou a despedida.

## 3. Gerar

```bash
python3 generator/cdk_clips.py generate generator/input/EP167.mp4 --episode-id EP167 --authorized --start 105
```

- `--start` salta a abertura. `--duration` corta o fim.
- Num episódio de 2 h 40, conta com uma hora de transcrição e cerca de 2 minutos por clipe, num computador de 4 núcleos.
- Repetir o comando não refaz o que já está pronto.
- `--more` procura os momentos que faltam.

O resultado fica em `generator/output/EP167/`.

## 4. Rever cada clipe

Não confies no estado `ready`: só diz que o ficheiro está tecnicamente bem.

Lê a transcrição no JSON e compara-a com a segunda transcrição (`second_opinion`, dentro de `transcript-*.json`). Vê imagens do início, do meio e do fim. Confirma:

- [ ] A primeira frase prende e percebe-se sozinha.
- [ ] O fim está fechado, sem palavras da frase seguinte.
- [ ] O título é fiel e não transforma uma opinião em facto.
- [ ] As legendas não têm palavras mal ouvidas, sobretudo nomes, números e siglas.
- [ ] A cara de quem fala está visível e nada tapa as legendas.
- [ ] Não há anúncios nem texto do próprio episódio a aparecer.
- [ ] Não repete outro clipe.
- [ ] Não é um [tema delicado](REGRAS.md#temas-delicados).

Se não consegues ouvir áudio, diz isso e indica as frases que alguém tem de confirmar.

### Corrigir

Escreve um JSON como [exemplos/correcoes.json](exemplos/correcoes.json) e repete o comando com `--edits`:

```bash
python3 generator/cdk_clips.py generate generator/input/EP167.mp4 --episode-id EP167 --authorized --start 105 --edits generator/input/EP167-correcoes.json
```

- Usa exatamente o mesmo ficheiro, ID, `--start` e `--duration` da primeira vez.
- `start` e `end` são segundos do ficheiro original.
- `corrections` substitui a lista anterior desse clipe: inclui também as correções antigas que queres manter.
- Cada `from` é copiado da transcrição original e só pode aparecer uma vez no clipe. Se não servir, é ignorado sem erro: confirma o resultado no JSON.
- Para escolher outro momento, muda `start` e `end` de um clipe ainda não entregue.

## 5. Mostrar à pessoa responsável

Envia os vídeos por ordem de publicação, com título, duração e dúvidas. Separa recomendados, reservas e temas delicados. Pergunta quais podem ir para o GitHub público.

## 6. Entregar

Só os clipes autorizados:

```bash
python3 generator/cdk_clips.py deliver generator/output/EP167 --clips cdk-EP167-clip01 cdk-EP167-clip02 --confirm-third-party-access
```

Um clipe entregue já não se altera. Depois, para cada um:

1. Cria `clips/inbox/<clipe>.dot.json`, como [exemplos/publicacao.dot.json](exemplos/publicacao.dot.json). O `sha256` é o do MP4 final.
2. Cria `clips/legendas/<clipe>.md` com o mesmo texto.
3. Acrescenta o clipe à tabela de `clips/legendas/README.md`, pela ordem de publicação.

Confirma que tudo é lido sem erros:

```bash
python3 -m publisher scan
```

Trabalha num branch e pede autorização antes de juntar ao `main`.

## 7. Passar a quem publica

Este repositório não publica. Quem publica usa a mensagem do fim de [PROMPT.md](PROMPT.md) e espera pela aprovação de cada clipe.
