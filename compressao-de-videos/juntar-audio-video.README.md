# juntar-audio-video.sh

Funde vídeo e áudio que vieram em arquivos separados num arquivo só. Envolve o
`ffmpeg` com pareamento automático, verificação da saída e as mesmas
salvaguardas do `comprimir-videos.sh`: nada é apagado, nada fica pela metade.

**O vídeo não é reencodado.** A junção é cópia de stream — 900 MB em 6 segundos,
sem perder um bit de qualidade.

---

## Instalação

O script é autocontido. Precisa apenas de `ffmpeg` e `ffprobe` no PATH:

```bash
sudo apt install ffmpeg
chmod +x ~/bin/juntar-audio-video.sh
```

---

## Uso

```
juntar-audio-video.sh [opções] <arquivo | diretório> ...
```

```bash
# Confira o pareamento antes de qualquer coisa
juntar-audio-video.sh -n ~/gravacoes

# Depois solte o lote
juntar-audio-video.sh -j 4 ~/gravacoes
```

Diretórios são varridos **sem recursão** (só o primeiro nível).

---

## Quem é vídeo e quem é áudio

Decidido pelo **conteúdo, não pela extensão**. O script abre cada arquivo e
pergunta se existe trilha de imagem:

- tem imagem → é vídeo
- não tem, mas tem som → é áudio

Isso resolve o caso mais comum na prática, o do `yt-dlp`, em que as duas metades
saem como `.mp4`:

```
ALGO - C1 - Por que é importante saber Big-O (720p No Audio).mp4   -> vídeo
ALGO - C1 - Por que é importante saber Big-O-audio.mp4             -> áudio
```

Capas e thumbnails embutidas não contam como imagem — um `.mp3` com arte de
álbum continua sendo áudio.

O preço é um `ffprobe` por arquivo antes de começar. Numa pasta de 26 arquivos
isso custa menos de um segundo; o script avisa (`Analisando N arquivos...`)
para você não achar que travou.

---

## Como o pareamento funciona

Três modos, via `-m` / `--pairing`:

| Modo | Regra |
|---|---|
| `exact` | Nomes iguais sem a extensão: `aula-1.mp4` + `aula-1.m4a` |
| `prefix` | Maior prefixo comum entre os nomes |
| `auto` | Tenta `exact` e, para o que sobrar, `prefix` — **padrão** |

O modo `prefix` é o que resolve nomes como o exemplo acima. Ele calcula o maior
prefixo comum entre cada vídeo e cada áudio ainda livre, e o nome da saída vira
esse prefixo, limpo do lixo que sobrou no fim:

```
ALGO - C1 - Por que é importante saber Big-O (720p No Audio).mp4
ALGO - C1 - Por que é importante saber Big-O-audio.mp4
                              ↓
juntados/ALGO - C1 - Por que é importante saber Big-O.mp4
```

### As travas contra par errado

Colar o áudio da aula 7 no vídeo da aula 1 é o tipo de erro que só aparece
tarde, então o `prefix` desconfia por padrão. Um par só é aceito se:

1. **O prefixo tem pelo menos 8 caracteres** (`--min-prefix`).
2. **O prefixo cobre pelo menos metade do menor dos dois nomes.** Sem isso,
   numa pasta em que tudo começa com `ALGO - C`, dois arquivos avulsos virariam
   par por acidente.
3. **O melhor candidato ganha do segundo colocado.** Empate é ambiguidade —
   é assim que `C1` e `C10` deixam de se atrapalhar.

Reprovado em qualquer uma, o vídeo entra na lista de órfãos em vez de virar um
arquivo errado. Se você tem certeza do par, force com `-m exact` e os sufixos.

### Nomes que precisam de ajuda (modo `exact`)

```bash
# aula1.mp4 + aula1_audio.wav
juntar-audio-video.sh -m exact --audio-suffix _audio ~/gravacoes

# aula1_video.mp4 + aula1.wav
juntar-audio-video.sh -m exact --video-suffix _video ~/gravacoes
```

O `--video-suffix` é removido do nome do vídeo; o `--audio-suffix` é acrescentado
ao nome que será procurado. O sufixo removido também não aparece na saída:
`aula1_video.mp4` vira `juntados/aula1.mp4`.

### Áudios noutra pasta

```bash
juntar-audio-video.sh -a ~/audios ~/videos
```

---

## Parâmetros

| Opção | Argumento | Padrão | O que faz |
|---|---|---|---|
| `-a`, `--audio-dir` | diretório | pasta do vídeo | Onde procurar os áudios. |
| `-o`, `--out` | diretório | `<origem>/juntados` | Onde gravar as saídas. |
| `-m`, `--pairing` | `auto` \| `exact` \| `prefix` | `auto` | Estratégia de pareamento. |
| `--min-prefix` | inteiro | `8` | Prefixo comum mínimo, em caracteres. |
| `--video-suffix` | texto | — | Remove esse sufixo do nome do vídeo (modo `exact`). |
| `--audio-suffix` | texto | — | Acrescenta esse sufixo ao nome do áudio (modo `exact`). |
| `-c`, `--container` | `auto` \| `mp4` \| `mkv` | `auto` | Container da saída. |
| `--offset` | segundos | `0` | Desloca o áudio. Positivo atrasa, negativo adianta. |
| `--shortest` | — | desligado | Termina o arquivo no fim da trilha mais curta. |
| `--reencode-audio` | — | desligado | Força AAC mesmo quando dava para copiar. |
| `-b`, `--audio-bitrate` | kbps | `192` | Bitrate do AAC quando há reencode. |
| `--keep-audio` | — | desligado | Mantém também a trilha que já vinha no vídeo. |
| `--max-drift` | segundos | `2` | Recusa pares com durações discrepantes. `0` desliga. |
| `-j`, `--jobs` | inteiro ≥ 1 | `1` | Quantos pares processar em paralelo. |
| `-n`, `--dry-run` | — | desligado | Mostra o pareamento sem escrever nada. |
| `-f`, `--force` | — | desligado | Refaz mesmo se a saída já existir. |
| `--replace` | — | desligado | Move os originais para quarentena após verificar. |
| `-h`, `--help` | — | — | Ajuda resumida. |

### Sobre `-j` (paralelo)

Aqui o `-j` compensa de verdade, ao contrário do compressor. Como não há encode
de vídeo, o gargalo é disco, e a CPU fica ociosa. `-j 4` num lote grande é
razoável; acima disso você só disputa I/O consigo mesmo.

### Sobre `--max-drift`

Se o vídeo tem 42 minutos e o áudio 3, o par está errado — nome parecido,
gravação de outro dia. O script recusa antes de gastar tempo e avisa. Quando a
diferença é legítima (o gravador de áudio começou antes), use `--shortest` para
cortar no fim da trilha mais curta, ou `--max-drift 0` para desligar a checagem.

---

## O container e o áudio

O `auto` escolhe `mp4` quando o codec de vídeo cabe nele (`h264`, `hevc`,
`mpeg4`, `av1`, `mpeg2video`) e `mkv` caso contrário — `vp9` de arquivos `.webm`
cai no `mkv`, onde o `opus` que costuma vir junto também é copiado sem reencode.
A alternativa seria reencodar o vídeo, o que este script existe para não fazer.

O áudio é **copiado sem reencodar** sempre que possível. Vira AAC só quando o
formato de origem não cabe no container escolhido:

| Áudio de origem | Em mp4 | Em mkv |
|---|---|---|
| `aac`, `mp3`, `ac3`, `eac3`, `alac` | copiado | copiado |
| `wav` (`pcm_*`), `flac`, `opus`, `vorbis` | AAC 192k | copiado |

Um `.wav` de 5 minutos ocupa ~50 MB e vira ~7 MB em AAC 192k, sem diferença
audível em voz. Se você quer preservar o PCM intacto, mande para `mkv`:

```bash
juntar-audio-video.sh -c mkv ~/gravacoes
```

---

## Sincronia

Se o áudio entra adiantado ou atrasado em relação à imagem, `--offset` corrige
sem reencodar nada:

```bash
# áudio entra 350 ms cedo demais -> atrasa
juntar-audio-video.sh --offset 0.35 cena.mp4 cena.wav

# áudio entra 1,2 s tarde demais -> adianta
juntar-audio-video.sh --offset -1.2 cena.mp4 cena.wav
```

Descubra o valor pelo olho: junte uma vez sem offset, veja um trecho com uma
batida clara (palma, claquete, porta batendo) e meça a diferença. Depois refaça
com `-f`.

---

## Receitas

```bash
# Sempre comece aqui: veja o pareamento antes de escrever nada
juntar-audio-video.sh -n ~/gravacoes

# Lote de um curso baixado com yt-dlp
juntar-audio-video.sh -j 4 ~/gravacoes

# Áudios numa pasta separada
juntar-audio-video.sh -a ~/audios ~/videos

# Um par só, para conferir a sincronia antes de soltar o lote
juntar-audio-video.sh -o /tmp/teste video.mp4 audio.mp4

# Nomes esquisitos: force o pareamento exato com sufixos
juntar-audio-video.sh -m exact --audio-suffix -audio ~/gravacoes

# Preservar o áudio original sem reencodar
juntar-audio-video.sh -c mkv ~/gravacoes

# Manter as duas trilhas (a do vídeo e a externa)
juntar-audio-video.sh --keep-audio ~/gravacoes

# Substituir os originais (só depois de conferir!)
juntar-audio-video.sh --replace ~/gravacoes

# Juntar e depois comprimir, na sequência
juntar-audio-video.sh ~/gravacoes && comprimir-videos.sh ~/gravacoes/juntados
```

---

## O que ele nunca faz

- **Não apaga original nenhum.** Com `--replace`, o par vai para
  `originais-juntados/` — quarentena, não lixeira. Apagar é decisão sua.
- **Não reencoda o vídeo.** Se o codec não couber no container, ele troca o
  container, não o codec.
- **Não chuta pareamento.** Na dúvida entre dois áudios, ou com prefixo fraco
  demais, o vídeo vira órfão e é listado. Melhor um arquivo a menos do que a
  aula 7 com a voz da aula 1.
- **Não deixa arquivo pela metade.** A saída é escrita em `.nome.parcial.ext` e
  só recebe o nome final depois de verificada. Um Ctrl-C não deixa lixo com cara
  de trabalho pronto.
- **Não sobrescreve sem pedir.** Saída existente é pulada; use `-f` para refazer.
- **Não aceita saída torta.** Antes de promover o temporário, confere que há
  trilha de vídeo, trilha de áudio e duração dentro de 1 s do esperado. Qualquer
  coisa fora disso, o temporário é descartado e o par vai para a lista de erros.

---

## Saída

```
Analisando 26 arquivos...

Pares: 13 | pareamento: auto | container: auto | offset: 0s | paralelo: 4

  juntando: ALGO - C1 - Por que é importante saber Big-O (h264 + aac)
  ok: ALGO - C1 - Por que é importante saber Big-O.mp4  (31.22MB)
  ...

───────────────────────────────────────────
juntados: 13   pulados: 0   erros: 0
gerado: 905.8 MB
───────────────────────────────────────────

Os originais continuam onde estavam. Confira as saídas antes de apagar.
```

Antes dessa parte vêm as duas listas de sobras — vídeos sem áudio e áudios sem
vídeo. Elas são o sinal mais útil do script: se vierem maiores do que você
esperava, o pareamento não te serviu, e a hora de descobrir isso é no `-n`.

Status possíveis:

| Status | Significa |
|---|---|
| `juntados` | Saída gerada e verificada. |
| `pulados` | Já existia saída com esse nome. Use `-f` para refazer. |
| `erros` | Par recusado ou ffmpeg falhou. Os arquivos são listados no fim. |

Sai com código `1` se houve qualquer erro, `0` caso contrário — dá para
encadear com `&&`.

---

## Problemas

**Sobrou muita coisa nas listas de órfãos**
Rode com `-n` e olhe os nomes. Se a parte comum for curta demais, baixe o
`--min-prefix`; se o padrão for regular, use `-m exact` com os sufixos.

**"prefixo ambíguo, pulando"**
Dois áudios empataram como melhor candidato para o mesmo vídeo. Resolva com
`-m exact` e sufixos, ou renomeie os arquivos.

**"durações discrepantes"**
Ou o par está errado, ou uma das trilhas foi cortada. Confira, e se estiver
certo use `--shortest`.

**O áudio está fora de sincronia na saída**
Use `--offset`. Se o desalinho *aumenta* ao longo do arquivo, o problema é outro:
as taxas de amostragem divergem (áudio gravado a 48 kHz reproduzido como 44,1),
e aí não há offset que resolva — é caso de resample no ffmpeg.

**"Codec not currently supported in container"**
Codec de áudio incompatível com mp4 que passou pela checagem. Use `-c mkv` ou
`--reencode-audio`.

**O player mostra a trilha errada com `--keep-audio`**
A trilha externa é gravada primeiro e vira a padrão. Se você quer a do vídeo
como padrão, junte sem `--keep-audio` e trate as trilhas manualmente.
