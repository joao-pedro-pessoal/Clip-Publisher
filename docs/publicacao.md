# Operação privada da fila

## Entrada e entrega ao Dot

Executa os comandos na raiz do repositório. O scanner só considera ficheiros MP4 diretamente em `clips/inbox/`. Termina cada escrita fora da pasta e move o ficheiro final de forma atómica. Usa um nome novo por clipe. A fila identifica cópias pelos bytes e mantém o primeiro nome disponível. Links simbólicos para MP4 são ignorados.

Para `jogada.mp4`, usa `jogada.json` ou `jogada.mp4.json`. Se existirem ambos, a fila assinala erro. O JSON é um objeto UTF-8 até 256 KiB. Os campos do gerador são contexto para o Dot e ficam disponíveis no painel. Nenhum campo de entrada pode aprovar, marcar como publicado ou escolher contas. O campo opcional `sha256` tem de corresponder ao MP4.

```json
{
  "source": "teste-sintetico",
  "description": "Barras de cor em movimento"
}
```

1. Executa `python3 -m publisher dot` para obter uma lista JSON dos clipes válidos sem texto, com nome, SHA-256, metadados e dados técnicos.
2. O Dot escreve `jogada.dot.json` com o SHA-256 completo devolvido no passo anterior. O exemplo abaixo usa um marcador que tem de ser substituído.
3. Atualiza a fila com `python3 -m publisher scan` ou pelo painel.

```json
{
  "sha256": "<64 algarismos hexadecimais do MP4>",
  "title": "Cores em movimento",
  "caption": "Um segundo de vídeo vertical para testar o enquadramento.",
  "hashtags": ["#teste", "#cdkclips"]
}
```

Também é aceite um objeto `dot` dentro dos metadados, com os mesmos campos e SHA-256 opcional. O ficheiro separado tem prioridade. O título e a legenda são obrigatórios. As hashtags são normalizadas, sem duplicados e com `#cdkclips`. Sem texto, o clipe fica pendente. Um JSON inválido, hash divergente ou vídeo ilegível bloqueia a revisão até correção. A ligação ao Dot é por ficheiros. Ainda falta automatizar a chamada e a resposta do Dot.

## Painel e dados

`python3 -m publisher serve` escuta apenas em `127.0.0.1`, porta 8765. Usa HTTP Basic com o utilizador `review` e uma palavra-passe privada de pelo menos 16 caracteres. Introduz a palavra-passe no terminal ou fornece `CLIP_DASHBOARD_PASSWORD` pelo gestor de variáveis do ambiente. Em máquinas remotas, usa um túnel SSH privado com a mesma porta local. Não exponhas o servidor HTTP diretamente à rede. A autenticação abrange os dados, os recursos estáticos e os pedidos parciais de vídeo.

A fila fica em `.publisher/queue.sqlite3`, excluída de Git. Mantém essa pasta num disco privado persistente e usa a mesma base em todas as execuções. Para selecionar outro diretório e base de dados, coloca `--inbox CAMINHO --db CAMINHO` antes de `scan`, `dot` ou `serve`. O site Netlify serve apenas `web/`. Não copies para lá a inbox, a base, os JSON do Dot ou o painel.

O servidor verifica a inbox no arranque e depois a cada 30 segundos, mesmo com o navegador fechado. O painel visível atualiza a cada 30 segundos e permite atualização manual. Cada ação de revisão volta a verificar o conteúdo. Para ingestão sem o servidor, executa `python3 -m publisher scan` após a entrega dos ficheiros. A saída JSON contém dados privados.

## Aprovação e calendário

Cada par de plataforma e conta tem estado próprio por SHA-256. Ações com uma revisão antiga são rejeitadas.

| Estado | Ação ou condição |
| --- | --- |
| Pendente | Aguardar texto válido do Dot e escolher **Rever** para a conta pretendida. |
| Em revisão | Ver o vídeo, o texto, os avisos, a conta e a data. **Aprovar** exige confirmação explícita. |
| Aprovado | O texto e o instante da aprovação ficam registados. **Agendar localmente** confirma a reserva. |
| Agendado | Reserva local sem trabalhador de envio. A passagem da hora não publica o clipe. |
| Publicado | Reservado a uma futura confirmação verificada com URL pública da plataforma. |
| Erro | Corrigir a entrada e atualizar. Se houver incerteza de entrega, reconciliar com o fornecedor antes de repetir. |

**Rever** propõe o primeiro horário futuro livre entre 10h, 13h, 17h e 21h em `Europe/Lisbon`, incluindo a mudança de hora. As duas contas partilham a reserva futura do mesmo clipe. Há no máximo quatro clipes diferentes por dia. As reservas são atribuídas pela ordem de revisão. **Repor** liberta a reserva dessa conta e exige nova aprovação. Usa esta opção para uma hora expirada. Se a outra conta mantiver uma reserva futura para o mesmo vídeo, a nova revisão volta a propor essa hora.

A alteração do vídeo, do nome, do texto ou dos metadados invalida a revisão e qualquer agendamento afetado. A fila preserva os comprovativos de publicação e bloqueia repetições em caso de envio incerto. A função interna `Queue.record_result` recebe resultados já verificados. Não existe uma rota HTTP para marcar um clipe como publicado.

## Transferência de teste para o Zernio

Referência consultada na [especificação OpenAPI do SDK oficial](https://github.com/zernio-dev/zernio-python/blob/0682bf59cf3f15e28462b6c6128805f4aa858387/openapi.yaml#L51271-L51332). A autorização de pré-assinatura pertence ao grupo de publicação e o âmbito OAuth indicado é `posts:write`. Trata a chave como capaz de publicar.

1. `POST https://zernio.com/api/v1/media/presign` recebe o nome genérico, `contentType` igual a `video/mp4` e o tamanho em bytes. Só este pedido recebe a chave Bearer.
2. O serviço devolve `uploadUrl`, `publicUrl`, `key` e `expiresIn`. O URL de escrita expira ao fim de uma hora. **O vídeo fica acessível publicamente após o PUT.** A expiração do URL de escrita não garante eliminação do ficheiro.
3. O cliente valida HTTPS, domínio exato, parâmetros e validade. Faz um único PUT dos bytes para o URL assinado, sem chave Bearer, cookies, redirecionamentos ou tentativas automáticas. Só devolve tamanho e SHA-256 locais. Não guarda URLs nem cria posts.

O teste reproduzível usa `python3 -m unittest discover -s tests -p test_zernio.py -v`. Gera um MP4 sintético com FFmpeg e um certificado temporário para um servidor HTTPS local. Verifica os bytes recebidos e a separação da chave, incluindo recusas de faturação, limites, redirecionamentos e destinos inválidos. Não demonstra acesso ao serviço real.

### O que falta ligar

- **Zernio** — confirmar uma conta exclusivamente para clipes, sem associação a Best Fits e sem compra. Obter do fornecedor o domínio exato do armazenamento e confirmar retenção, eliminação e ausência de custos. Permitir na rede apenas os destinos necessários. Configurar `CLIPS_ZERNIO_API_KEY` como segredo HTTPS limitado a `zernio.com`, nunca no repositório. Não usar uma chave genérica de outra conta.
- **Teste real de transferência** — só depois dessas confirmações e com autorização para tornar público o padrão sintético, executar `python3 -m publisher.zernio --upload-host DOMINIO_CONFIRMADO --confirm-public-test`. Este comando gera o próprio MP4 de um segundo e não aceita ficheiros da inbox. Em caso de erro ou resposta incerta, verificar o resultado no fornecedor antes de repetir. Não comprar um plano se for recusado por faturação.
- **Destinos** — verificar as identidades e os IDs de conta de TikTok `@clipes.cdk` e Instagram `@clipes_cdk`. Falta ligar o fornecedor autorizado, a execução dos agendamentos, a verificação de estado e a reconciliação de comprovativos. Exigir sempre aprovação humana por conta e confirmar SHA-256, texto e horário antes de qualquer saída. Nenhum destes envios está ativo.
