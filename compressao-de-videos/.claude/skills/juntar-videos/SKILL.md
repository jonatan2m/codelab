---
name: juntar-videos
description: Junta vídeos e áudios que vieram em arquivos separados (cursos baixados com yt-dlp, gravações de tela, câmera com gravador externo) num arquivo só por aula, varrendo subpastas. Use quando pedirem para juntar/mesclar/unir vídeo com áudio, consertar vídeos "sem som" ou "(No Audio)", ou processar uma pasta de curso baixado. Aceita o caminho da pasta como argumento.
---

# Juntar vídeo + áudio separados

Funde as duas metades num arquivo por aula, sem reencodar o vídeo. Ferramenta:
`juntar-audio-video.sh` (cópia de stream via ffmpeg; ~900 MB em 6 segundos).

## O script

Resolva o caminho nesta ordem e use o primeiro que existir:

1. `~/bin/juntar-audio-video.sh`
2. `~/github/codelab/compressao-de-videos/juntar-audio-video.sh`

`~/bin` **não** está no PATH — sempre chame pelo caminho absoluto. A
documentação completa está em `juntar-audio-video.README.md`, ao lado do script
no repositório; leia se precisar de uma opção que não está aqui.

## Argumento

O caminho da pasta com o material. Se o usuário não passar nenhum, pergunte —
não adivinhe nem varra o `~/Downloads` inteiro.

## Procedimento

### 1. Ache as pastas com mídia

O script **não é recursivo** (só o primeiro nível de cada diretório), e cursos
costumam vir com um módulo por subpasta. Liste os diretórios que realmente
contêm arquivos de mídia:

```bash
find "$ALVO" -type f \( -iname '*.mp4' -o -iname '*.mkv' -o -iname '*.webm' \
  -o -iname '*.m4a' -o -iname '*.mp3' -o -iname '*.wav' \) \
  -not -path '*/juntados/*' -not -path '*/originais-*/*' \
  -printf '%h\n' | sort -u
```

Cada linha do resultado é uma chamada separada do script.

**Atenção a acentos:** os nomes costumam ter `ç`, `ã`, `ó`. Digitar o caminho à
mão quebra por normalização Unicode (NFC vs NFD) e você recebe
`No such file or directory` num arquivo que existe. Sempre passe adiante o
caminho que veio do `find`, em variável — nunca redigite.

### 2. Simule primeiro, sempre

```bash
~/bin/juntar-audio-video.sh -n "$PASTA"
```

Mostre ao usuário o pareamento e **as duas listas de sobras** (vídeos sem áudio,
áudios sem vídeo). São o sinal mais importante do script.

- Sobras vazias → siga para o passo 3.
- Sobras inesperadas ou `prefixo ambíguo` → **pare e mostre os nomes.** Não
  force. O ajuste costuma ser `-m exact` com `--audio-suffix` / `--video-suffix`,
  ou `--min-prefix` menor. Combine com o usuário antes de rodar.

Dois diagnósticos que aparecem com frequência:

**`nenhum arquivo de áudio encontrado` (saída 1)** — quase sempre significa que a
pasta **já foi processada** e os juntados foram movidos para o lugar dos
originais. Não é falha: relate "nada a fazer" e siga para a próxima pasta.

**Um vídeo órfão numa pasta e um áudio órfão de nome parecido na pasta irmã** —
as metades foram parar em diretórios diferentes no download. Confirme que os
nomes casam e junte cruzando as pastas:

```bash
~/bin/juntar-audio-video.sh -a "$PASTA_DO_AUDIO" -o "$DESTINO" "$VIDEO_ORFAO"
```

### 3. Rode

```bash
~/bin/juntar-audio-video.sh -j 4 "$PASTA"
```

`-j 4` porque aqui o gargalo é disco, não CPU (não há encode). Uma pasta por
vez, num loop, para o relatório de cada uma sair separado.

### 4. Verifique

Confirme que cada saída em `juntados/` tem trilha de vídeo, trilha de áudio e
duração plausível, e que não sobrou nenhum `.parcial`:

```bash
find "$PASTA/juntados" -maxdepth 1 -name '*.mp4' -print0 | while IFS= read -r -d '' f; do
  ffprobe -v error -show_entries stream=codec_type -show_entries format=duration -of csv "$f"
done
find "$PASTA" -name '.*parcial*'
```

### 5. Relate

Tabela por módulo: aulas juntadas, tamanho, erros. Diga onde ficaram as saídas
e que **os originais continuam no lugar**.

## Limites que você não decide sozinho

- **Nunca apague original nenhum.** Se o usuário quiser recuperar espaço, ofereça
  `--replace`, que move o par para `originais-juntados/` (quarentena) — e só
  depois de ele ter conferido as saídas.
- **Não invente sufixos** para forçar um pareamento que o script recusou. A
  recusa é a trava contra colar o áudio da aula 7 no vídeo da aula 1.
- **Não mexa em pasta fora do caminho que o usuário passou.**

## Se pedirem para comprimir depois

Ferramenta irmã: `~/bin/comprimir-videos.sh` (x265 CRF 22 por padrão).

**Meça antes de encodar.** Material de curso baixado do YouTube já vem espremido,
e recomprimir pode custar horas de CPU para ganhar quase nada:

```bash
ffprobe -v error -select_streams v:0 -show_entries stream=bit_rate,width,height \
  -of csv=p=0 "$ARQUIVO"
```

Regra prática a 720p: abaixo de ~1000 kbps o ganho tende a ficar perto do piso de
5% do compressor, que descarta a saída e mantém o original. Diga isso ao usuário
com os números na mão e deixe ele decidir, em vez de sair encodando.

Se for encodar mesmo assim: a máquina tem GTX 1660 Ti, então `-c nvenc -j 2` é
~5x mais rápido que x265 ao custo de ~15% de tamanho. Rode em background e avise
que demora.
