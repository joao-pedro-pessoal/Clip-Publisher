# Piloto sintético, 31/12/2026

**Não foi testado nenhum episódio real do CdK**: não havia ficheiro autorizado disponível. O piloto usou um episódio falso de 4m58s, com vozes TTS PT-PT e caras desenhadas (`tests/make_synthetic_episode.py`). Os clipes ficaram fora do repositório.

## Ambiente

4 vCPU Xeon 2,3 GHz, 15,7 GiB de RAM, sem GPU, cerca de 54 GiB livres, Python 3.13, FFmpeg 6.1. O Podcli 2.13.0 funciona a partir do código-fonte. Os modelos que ele descarrega por omissão estão no Hugging Face, bloqueado neste ambiente; usam-se os modelos Whisper e Parakeet publicados no GitHub pelo projeto sherpa-onnx.

O instalador do Podcli foi revisto e não foi usado: instala um binário próprio e descarrega modelos do Hugging Face. `setup.sh` usa o código-fonte num commit fixo e modelos com SHA-256 verificado.

## Tempo e recursos

| Etapa | Tempo |
|---|---|
| Transcrição de 298 s de áudio | 141 s (0,47× a duração) |
| Escolha pelo Claude | 9 s |
| 5 clipes (181 s de vídeo final) | 203 s (cerca de 41 s por clipe) |
| **Total** | **355 s** |

Pico de memória do maior processo: 3,5 GiB. Modelos e dependências: 2 GB em disco. Custo extra: zero.

Estimativa por proporção, não medida: 12 minutos com 5 clipes, cerca de 9 a 10 minutos; episódio de 2 horas com 5 clipes, cerca de 1 hora. Vídeo real, com movimento e mais cortes, pode demorar mais.

Medido com os modelos originais. A imagem do ambiente Claude Code Cloud substitui, por omissão, os ficheiros Whisper por cópias otimizadas (aviso `SANDBOX_SHERPA_ONNX_WHISPER_FILES`). Em 75 s de áudio, deram texto idêntico e foram cerca de 1,6× mais rápidas.

## Qualidade

- 5 clipes prontos, entre 26 e 41 s, 1080×1920, H.264/AAC, sem avisos de `scan_clips.py`, até 1,6 MB (vídeo real será maior; o teto de 8 Mbit/s limita 90 s a cerca de 92 MB).
- Erro de palavras: 5,2% em 852 palavras. Parte vem da dicção das vozes sintéticas; alguns erros aparecem nas legendas ("uma regra" → "morrega").
- Início das frases: erro mediano 0,02 s, 95% abaixo de 0,18 s, máximo 0,45 s.
- Todos os clipes abrem na primeira frase da história. A história repetida de propósito no guião não gerou um segundo clipe.
- Repetir o comando não altera nada (0,2 s). Interromper e retomar refaz só o que falta.
- `deliver` recusou a media de teste.

A revisão visual encontrou erros que as verificações automáticas não viam: planos com duas pessoas não detetados, flash do plano anterior na abertura e uma cara fora do ecrã num clipe dado como pronto. Foram corrigidos, e o último passou a ser uma verificação automática (`framed_share`).

## Por validar com media real

Caras reais, de perfil ou tapadas; três ou mais pessoas; fala sobreposta, calão e risos; nomes próprios; qualidade da escolha dos momentos. As legendas foram verificadas em imagens e medições, sem audição humana.
