#!/usr/bin/env bash
#
# juntar-audio-video.sh — funde vídeo e áudio separados num único arquivo.
#
# Uso:   juntar-audio-video.sh [opções] <arquivo | diretório> ...
# Ajuda: juntar-audio-video.sh --help
#
# Requisitos: ffmpeg e ffprobe no PATH.
# NUNCA apaga os originais. Com --replace, move o par de origem para uma pasta
# de quarentena só depois de verificar que a saída está íntegra.
# Não reencoda o vídeo: a junção é cópia de stream, rápida e sem perda.

set -uo pipefail

# ─── Padrões ──────────────────────────────────────────────────────────────────
OUTDIR=""
AUDIODIR=""
CONTAINER=auto      # auto | mp4 | mkv
AUDIO_BR=192        # kbps usados quando o áudio precisa ser reencodado
REENCODE=0          # 1 = sempre reencoda o áudio para AAC
OFFSET=0            # segundos; positivo atrasa o áudio
SHORTEST=0          # 1 = corta no fim da trilha mais curta
KEEPAUDIO=0         # 1 = mantém também o áudio que já vinha no vídeo
MAX_DRIFT=2         # diferença tolerada entre durações, em segundos; 0 desliga
PAIRING=auto        # auto | exact | prefix
MIN_PREFIX=8        # caracteres mínimos de prefixo comum para aceitar um par
VSUFIXO=""          # sufixo a remover do nome do vídeo (modo exact)
ASUFIXO=""          # sufixo a acrescentar para achar o áudio (modo exact)
JOBS=1
DRYRUN=0
FORCE=0
REPLACE=0

VEXTS='mp4|mkv|mov|avi|m4v|webm|ts|mpg|mpeg|wmv|flv'
AEXTS='m4a|aac|mp3|wav|flac|opus|ogg|oga|ac3|eac3|wma|aiff|aif|alac|mka'

msg()  { printf '%s\n' "$*" >&2; }
erro() { printf 'erro: %s\n' "$*" >&2; }

ajuda() {
  cat >&2 <<'EOF'
juntar-audio-video.sh — funde vídeo e áudio separados num único arquivo.

USO
  juntar-audio-video.sh [opções] <arquivo | diretório> ...
  juntar-audio-video.sh video.mp4 audio.m4a          # par explícito

Quem é vídeo e quem é áudio é decidido pelo conteúdo, não pela extensão: um
.mp4 sem trilha de imagem é tratado como áudio. Diretórios são varridos sem
recursão. O que sobrar sem par é listado e pulado.

PAREAMENTO
  exact   nomes iguais sem a extensão: 'aula-1.mp4' + 'aula-1.m4a'
  prefix  maior prefixo comum: 'aula (720p No Audio).mp4' + 'aula-audio.mp4'
  auto    tenta exact e, para o que sobrar, prefix   (padrão)

OPÇÕES
  -a, --audio-dir DIR   procura os áudios nesta pasta (padrão: a do vídeo)
  -o, --out       DIR   pasta de saída (padrão: <origem>/juntados)
  -m, --pairing   MODO  auto (padrão) | exact | prefix
      --min-prefix N    prefixo comum mínimo, em caracteres (padrão 8)
      --video-suffix S  remove o sufixo S do nome do vídeo   (modo exact)
      --audio-suffix S  acrescenta o sufixo S ao nome do áudio (modo exact)
  -c, --container NOME  auto (padrão) | mp4 | mkv
      --offset    SEG   desloca o áudio; positivo atrasa, negativo adianta
      --shortest        termina o arquivo no fim da trilha mais curta
      --reencode-audio  força AAC mesmo quando dava para copiar
  -b, --audio-bitrate K kbps do AAC quando há reencode (padrão 192)
      --keep-audio      mantém também a trilha que já vinha no vídeo
      --max-drift SEG   recusa pares com durações discrepantes (padrão 2; 0 = off)
  -j, --jobs      N     pares em paralelo (padrão 1)
  -n, --dry-run         só mostra o pareamento e o que faria
  -f, --force           refaz mesmo se a saída já existir
      --replace         após verificar, move os originais para quarentena
  -h, --help            esta ajuda

COMO O ÁUDIO É TRATADO
  Por padrão é copiado sem reencodar. Só vira AAC quando o formato de origem
  não cabe no container escolhido (wav, flac, opus e ogg em mp4, por exemplo).

EXEMPLOS
  juntar-audio-video.sh -n ~/gravacoes                    # confira o pareamento
  juntar-audio-video.sh ~/gravacoes                       # pasta inteira
  juntar-audio-video.sh -a ~/audios ~/videos              # áudios noutra pasta
  juntar-audio-video.sh --offset -0.35 cena.mp4 cena.wav  # adianta o áudio
  juntar-audio-video.sh -j 4 --replace ~/gravacoes        # lote grande

SAÍDA
  Cada par vira <nome>.<mp4|mkv> na pasta de saída. No modo prefix o nome é o
  prefixo comum, sem as marcas que só serviam para separar as metades. Os
  originais só saem do lugar com --replace, e vão para quarentena.
EOF
}

# ─── Argumentos ───────────────────────────────────────────────────────────────
ALVOS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    -a|--audio-dir)     AUDIODIR="${2:-}"; shift 2 ;;
    -o|--out)           OUTDIR="${2:-}"; shift 2 ;;
    -m|--pairing)       PAIRING="${2:-}"; shift 2 ;;
    --min-prefix)       MIN_PREFIX="${2:-}"; shift 2 ;;
    --video-suffix)     VSUFIXO="${2:-}"; shift 2 ;;
    --audio-suffix)     ASUFIXO="${2:-}"; shift 2 ;;
    -c|--container)     CONTAINER="${2:-}"; shift 2 ;;
    --offset)           OFFSET="${2:-}"; shift 2 ;;
    --shortest)         SHORTEST=1; shift ;;
    --reencode-audio)   REENCODE=1; shift ;;
    -b|--audio-bitrate) AUDIO_BR="${2:-}"; shift 2 ;;
    --keep-audio)       KEEPAUDIO=1; shift ;;
    --max-drift)        MAX_DRIFT="${2:-}"; shift 2 ;;
    -j|--jobs)          JOBS="${2:-}"; shift 2 ;;
    -n|--dry-run)       DRYRUN=1; shift ;;
    -f|--force)         FORCE=1; shift ;;
    --replace)          REPLACE=1; shift ;;
    -h|--help)          ajuda; exit 0 ;;
    -*)                 erro "opção desconhecida: $1"; ajuda; exit 2 ;;
    *)                  ALVOS+=("$1"); shift ;;
  esac
done

[[ ${#ALVOS[@]} -gt 0 ]] || { erro "nenhum arquivo ou diretório informado."; ajuda; exit 2; }

for cmd in ffmpeg ffprobe; do
  command -v "$cmd" >/dev/null || { erro "'$cmd' não encontrado. Instale com: sudo apt install ffmpeg"; exit 1; }
done

[[ "$JOBS" =~ ^[0-9]+$ && "$JOBS" -ge 1 ]] || { erro "--jobs precisa ser inteiro >= 1"; exit 2; }
[[ "$AUDIO_BR" =~ ^[0-9]+$ && "$AUDIO_BR" -ge 1 ]] || { erro "--audio-bitrate precisa ser inteiro >= 1"; exit 2; }
[[ "$MIN_PREFIX" =~ ^[0-9]+$ ]] || { erro "--min-prefix precisa ser inteiro >= 0"; exit 2; }
[[ "$OFFSET" =~ ^-?[0-9]+([.][0-9]+)?$ ]] || { erro "--offset precisa ser um número de segundos"; exit 2; }
[[ "$MAX_DRIFT" =~ ^[0-9]+([.][0-9]+)?$ ]] || { erro "--max-drift precisa ser um número >= 0"; exit 2; }
case "$CONTAINER" in auto|mp4|mkv) ;; *) erro "container inválido: '$CONTAINER' (use auto, mp4 ou mkv)"; exit 2 ;; esac
case "$PAIRING"   in auto|exact|prefix) ;; *) erro "pareamento inválido: '$PAIRING' (use auto, exact ou prefix)"; exit 2 ;; esac
[[ -z "$AUDIODIR" || -d "$AUDIODIR" ]] || { erro "--audio-dir não é um diretório: $AUDIODIR"; exit 2; }

# ─── Utilidades ───────────────────────────────────────────────────────────────
tam()     { stat -c%s "$1" 2>/dev/null || echo 0; }
humano()  { numfmt --to=iec --suffix=B --format='%.2f' "${1:-0}" 2>/dev/null || echo "${1}B"; }
duracao() { ffprobe -v error -show_entries format=duration -of csv=p=0 "$1" 2>/dev/null; }
codec()   { ffprobe -v error -select_streams "$2" -show_entries stream=codec_name -of csv=p=0 "$1" 2>/dev/null | head -1; }
ext_de()  { local n; n="$(basename "$1")"; [[ "$n" == *.* ]] && printf '%s' "${n##*.}"; }
sem_ext() { local n; n="$(basename "$1")"; printf '%s' "${n%.*}"; }

# 'V' maiúsculo ignora capas e thumbnails embutidas: um mp3 com arte de álbum
# não é vídeo, e um mp4 só com a trilha de som também não.
tem_video() {
  local r; r="$(ffprobe -v error -select_streams V -show_entries stream=index \
                -of csv=p=0 "$1" 2>/dev/null | head -1)"
  [[ -n "$r" ]]
}
tem_audio() {
  local r; r="$(ffprobe -v error -select_streams a -show_entries stream=index \
                -of csv=p=0 "$1" 2>/dev/null | head -1)"
  [[ -n "$r" ]]
}

eh_ext() { local e; e="$(ext_de "$1")"; shopt -s nocasematch; [[ "$e" =~ ^($2)$ ]]; local r=$?; shopt -u nocasematch; return $r; }

# Quantos caracteres iniciais as duas strings compartilham. Percorre caractere a
# caractere de propósito: cortar por bytes racharia um acento ao meio.
prefixo_comum() {
  local a="$1" b="$2" n=${#1} i
  (( ${#b} < n )) && n=${#b}
  for ((i=0; i<n; i++)); do [[ "${a:i:1}" == "${b:i:1}" ]] || break; done
  printf '%d' "$i"
}

# Um prefixo comum costuma terminar no lixo que separava as metades:
# 'aula - C1 -' ou 'aula (' viram 'aula - C1' e 'aula'.
limpar_base() {
  local s="$1" c
  while [[ -n "$s" ]]; do
    c="${s: -1}"
    case "$c" in ' '|$'\t'|'.'|'_'|'-'|'('|'['|'{'|','|'|') s="${s%?}" ;; *) break ;; esac
  done
  printf '%s' "$s"
}

# ─── Coleta e classificação ───────────────────────────────────────────────────
SEP=$'\x1f'   # separador improvável num nome de arquivo
CANDIDATOS=()
VIDEOS=(); AUDIOS=()

coletar() {
  local alvo="$1" f
  if [[ -d "$alvo" ]]; then
    while IFS= read -r -d '' f; do CANDIDATOS+=("$f"); done < <(
      find "$alvo" -maxdepth 1 -type f -regextype posix-extended \
           -iregex ".*\.($VEXTS|$AEXTS)$" -print0 | sort -z)
  elif [[ -f "$alvo" ]]; then
    CANDIDATOS+=("$alvo")
  else
    erro "não encontrado, ignorando: $alvo"
  fi
}

for alvo in "${ALVOS[@]}"; do coletar "$alvo"; done
[[ -n "$AUDIODIR" ]] && coletar "$AUDIODIR"

[[ ${#CANDIDATOS[@]} -gt 0 ]] || { erro "nenhum arquivo de mídia encontrado."; exit 1; }

msg "Analisando ${#CANDIDATOS[@]} arquivos..."
for f in "${CANDIDATOS[@]}"; do
  if eh_ext "$f" "$AEXTS"; then
    AUDIOS+=("$f")                       # extensão só de áudio: nem probe precisa
  elif tem_video "$f"; then
    VIDEOS+=("$f")
  elif tem_audio "$f"; then
    AUDIOS+=("$f")                       # .mp4 sem imagem é trilha de som
  else
    erro "sem trilha de vídeo nem de áudio, ignorando: $(basename "$f")"
  fi
done

[[ ${#VIDEOS[@]} -gt 0 ]] || { erro "nenhum vídeo encontrado."; exit 1; }
[[ ${#AUDIOS[@]} -gt 0 ]] || { erro "nenhum arquivo de áudio encontrado."; exit 1; }

# ─── Pareamento ───────────────────────────────────────────────────────────────
PARES=()          # video SEP audio SEP nome_de_saida
ORFAOS_V=()
USADO=()
for ((i=0; i<${#AUDIOS[@]}; i++)); do USADO[i]=0; done

# Nomes iguais sem a extensão, com os sufixos configurados aplicados.
casar_exato() {
  local video="$1" alvo dir i
  alvo="$(sem_ext "$video")"
  [[ -n "$VSUFIXO" && "$alvo" == *"$VSUFIXO" ]] && alvo="${alvo%"$VSUFIXO"}"
  local saida="$alvo"
  alvo="$alvo$ASUFIXO"
  dir="${AUDIODIR:-$(dirname "$video")}"
  shopt -s nocasematch
  for ((i=0; i<${#AUDIOS[@]}; i++)); do
    [[ ${USADO[i]} -eq 0 ]] || continue
    [[ "$(dirname "${AUDIOS[i]}")" == "$dir" ]] || continue
    if [[ "$(sem_ext "${AUDIOS[i]}")" == "$alvo" ]]; then
      shopt -u nocasematch
      USADO[i]=1
      PARES+=("$video$SEP${AUDIOS[i]}$SEP$saida")
      return 0
    fi
  done
  shopt -u nocasematch
  return 1
}

# Maior prefixo comum, com duas travas. A margem sobre o segundo colocado evita
# que 'C1' e 'C10' se atrapalhem; a fração mínima evita que dois arquivos que só
# compartilham o prefixo da coleção ('ALGO - C') virem par por acidente.
casar_prefixo() {
  local video="$1" vb; vb="$(sem_ext "$video")"
  local i s ab melhor=-1 segundo=-1 idx=-1 menor=0
  for ((i=0; i<${#AUDIOS[@]}; i++)); do
    [[ ${USADO[i]} -eq 0 ]] || continue
    ab="$(sem_ext "${AUDIOS[i]}")"
    s="$(prefixo_comum "$vb" "$ab")"
    if (( s > melhor )); then
      segundo=$melhor; melhor=$s; idx=$i
      menor=${#vb}; (( ${#ab} < menor )) && menor=${#ab}
    elif (( s > segundo )); then segundo=$s; fi
  done
  (( idx >= 0 )) || return 1
  if (( melhor < MIN_PREFIX || melhor * 2 < menor )); then
    return 1
  fi
  if (( melhor == segundo )); then
    erro "prefixo ambíguo, pulando: $(basename "$video")"
    return 1
  fi
  local saida; saida="$(limpar_base "${vb:0:melhor}")"
  [[ -n "$saida" ]] || saida="$vb"
  USADO[idx]=1
  PARES+=("$video$SEP${AUDIOS[idx]}$SEP$saida")
  return 0
}

for v in "${VIDEOS[@]}"; do
  case "$PAIRING" in
    exact)  casar_exato "$v"  || ORFAOS_V+=("$v") ;;
    prefix) casar_prefixo "$v" || ORFAOS_V+=("$v") ;;
    auto)   casar_exato "$v" || casar_prefixo "$v" || ORFAOS_V+=("$v") ;;
  esac
done

msg ""
if [[ ${#ORFAOS_V[@]} -gt 0 ]]; then
  msg "Vídeos sem áudio correspondente (${#ORFAOS_V[@]}):"
  for f in "${ORFAOS_V[@]}"; do msg "  $(basename "$f")"; done
  msg ""
fi
SOBRA=()
for ((i=0; i<${#AUDIOS[@]}; i++)); do [[ ${USADO[i]} -eq 0 ]] && SOBRA+=("${AUDIOS[i]}"); done
if [[ ${#SOBRA[@]} -gt 0 ]]; then
  msg "Áudios sem vídeo correspondente (${#SOBRA[@]}):"
  for f in "${SOBRA[@]}"; do msg "  $(basename "$f")"; done
  msg ""
fi

[[ ${#PARES[@]} -gt 0 ]] || { erro "nenhum par vídeo+áudio encontrado."; exit 1; }

# ─── Processamento ────────────────────────────────────────────────────────────
# Ecoa "status|video|audio|bytes_saida" no fd 3.
processar() {
  local par="$1"
  local video="${par%%$SEP*}" resto="${par#*$SEP}"
  local audio="${resto%%$SEP*}" base="${resto#*$SEP}"
  local dir destdir out ext

  dir="$(dirname "$video")"
  destdir="${OUTDIR:-$dir/juntados}"

  local vcod acod
  vcod="$(codec "$video" v:0)"
  acod="$(codec "$audio" a:0)"

  if [[ -z "$vcod" ]]; then
    erro "sem trilha de vídeo legível: $base"
    printf 'ERRO|%s|%s|0\n' "$video" "$audio" >&3; return 1
  fi
  if [[ -z "$acod" ]]; then
    erro "sem trilha de áudio legível: $(basename "$audio")"
    printf 'ERRO|%s|%s|0\n' "$video" "$audio" >&3; return 1
  fi

  # Container: mp4 é o padrão desejável, mas alguns codecs simplesmente não
  # cabem nele. Nesses casos mkv evita um reencode de vídeo desnecessário.
  ext="$CONTAINER"
  if [[ "$ext" == auto ]]; then
    case "$vcod" in h264|hevc|mpeg4|av1|mpeg2video) ext=mp4 ;; *) ext=mkv ;; esac
  fi

  # Áudio: copia por padrão; só reencoda quando o formato não cabe no container.
  local aargs=(-c:a copy)
  local motivo=""
  if [[ $REENCODE -eq 1 ]]; then
    aargs=(-c:a aac -b:a "${AUDIO_BR}k"); motivo=" (aac ${AUDIO_BR}k, forçado)"
  elif [[ "$ext" == mp4 ]]; then
    case "$acod" in
      aac|mp3|ac3|eac3|alac) ;;
      *) aargs=(-c:a aac -b:a "${AUDIO_BR}k"); motivo=" (aac ${AUDIO_BR}k, $acod não cabe em mp4)" ;;
    esac
  fi

  out="$destdir/$base.$ext"
  if [[ -f "$out" && $FORCE -eq 0 ]]; then
    msg "  pulado (já existe): $base.$ext"
    printf 'PULADO|%s|%s|%s\n' "$video" "$audio" "$(tam "$out")" >&3
    return 0
  fi

  # Durações muito diferentes quase sempre significam par errado, não desalinho.
  local dv da delta
  dv="$(duracao "$video")"; da="$(duracao "$audio")"
  delta=$(awk -v a="${dv:-0}" -v b="${da:-0}" 'BEGIN{d=a-b; print (d<0?-d:d)}')
  if awk -v m="$MAX_DRIFT" 'BEGIN{exit !(m > 0)}' \
     && awk -v x="$delta" -v m="$MAX_DRIFT" 'BEGIN{exit !(x > m)}'; then
    erro "durações discrepantes (vídeo ${dv}s, áudio ${da}s): $base"
    erro "  se o par está certo, use --shortest ou --max-drift maior."
    printf 'ERRO|%s|%s|0\n' "$video" "$audio" >&3
    return 1
  fi

  if [[ $DRYRUN -eq 1 ]]; then
    msg "  $base.$ext"
    msg "    vídeo: $(basename "$video")  ($vcod, ${dv%.*}s)"
    msg "    áudio: $(basename "$audio")  ($acod, ${da%.*}s)$motivo"
    printf 'SIMULADO|%s|%s|0\n' "$video" "$audio" >&3
    return 0
  fi

  mkdir -p "$destdir" || { printf 'ERRO|%s|%s|0\n' "$video" "$audio" >&3; return 1; }

  local iargs=(-i "$video")
  awk -v o="$OFFSET" 'BEGIN{exit !(o != 0)}' && iargs+=(-itsoffset "$OFFSET")
  iargs+=(-i "$audio")

  local margs=(-map 0:v -map 1:a)
  [[ $KEEPAUDIO -eq 1 ]] && margs+=(-map '0:a?')

  local fargs=(-c:v copy -map_metadata 0)
  [[ $SHORTEST -eq 1 ]] && fargs+=(-shortest)
  [[ "$ext" == mp4 ]] && fargs+=(-movflags +faststart)

  # Escreve em arquivo temporário: uma interrupção nunca deixa saída parcial
  # ocupando o nome final e sendo confundida com trabalho concluído.
  local tmp="$destdir/.$base.parcial.$ext"
  local log; log="$(mktemp)"
  msg "  juntando: $base ($vcod + $acod)$motivo"

  if ! ffmpeg -nostdin -v error -y "${iargs[@]}" "${margs[@]}" \
        "${fargs[@]}" "${aargs[@]}" "$tmp" 2>"$log"; then
    erro "falhou: $base — $(tail -3 "$log" | tr '\n' ' ')"
    rm -f "$tmp" "$log"
    printf 'ERRO|%s|%s|0\n' "$video" "$audio" >&3
    return 1
  fi
  rm -f "$log"

  # Verificação: a saída precisa ter as duas trilhas e a duração esperada.
  local ov oa od esperado
  ov="$(codec "$tmp" v:0)"; oa="$(codec "$tmp" a:0)"; od="$(duracao "$tmp")"
  if [[ -z "$ov" || -z "$oa" || -z "$od" ]]; then
    erro "saída incompleta (vídeo='$ov' áudio='$oa'), descartando: $base"
    rm -f "$tmp"; printf 'ERRO|%s|%s|0\n' "$video" "$audio" >&3; return 1
  fi
  esperado=$(awk -v a="${dv:-0}" -v b="${da:-0}" -v s="$SHORTEST" \
                 'BEGIN{print (s ? (a<b?a:b) : (a>b?a:b))}')
  if awk -v e="$esperado" -v o="$od" 'BEGIN{d=e-o; exit !((d<0?-d:d) > 1.0)}'; then
    erro "duração inesperada (${esperado}s -> ${od}s), descartando: $base"
    rm -f "$tmp"; printf 'ERRO|%s|%s|0\n' "$video" "$audio" >&3; return 1
  fi

  mv -f "$tmp" "$out"
  local sz; sz=$(tam "$out")
  msg "  ok: $base.$ext  ($(humano "$sz"))"

  if [[ $REPLACE -eq 1 ]]; then
    local qdir="$dir/originais-juntados"
    mkdir -p "$qdir" && mv -f "$video" "$audio" "$qdir/" \
      && msg "     originais movidos para $qdir/" \
      || erro "não consegui mover os originais: $base"
  fi

  printf 'OK|%s|%s|%s\n' "$video" "$audio" "$sz" >&3
  return 0
}

export -f processar tam humano duracao codec ext_de sem_ext msg erro
export OUTDIR CONTAINER AUDIO_BR REENCODE OFFSET SHORTEST KEEPAUDIO MAX_DRIFT
export DRYRUN FORCE REPLACE SEP

# ─── Execução ─────────────────────────────────────────────────────────────────
RELATO="$(mktemp)"
trap 'rm -f "$RELATO"' EXIT

msg "Pares: ${#PARES[@]} | pareamento: $PAIRING | container: $CONTAINER | offset: ${OFFSET}s | paralelo: $JOBS"
[[ $SHORTEST -eq 1 ]] && msg "Cortando no fim da trilha mais curta (--shortest)."
[[ $DRYRUN -eq 1 ]] && msg "*** SIMULAÇÃO — nada será escrito ***"
msg ""

if [[ $JOBS -gt 1 ]]; then
  printf '%s\0' "${PARES[@]}" \
    | xargs -0 -P "$JOBS" -I{} bash -c 'processar "$1" 3>>"$0"' "$RELATO" {}
else
  exec 3>>"$RELATO"
  for p in "${PARES[@]}"; do processar "$p"; done
  exec 3>&-
fi

# ─── Resumo ───────────────────────────────────────────────────────────────────
msg ""
awk -F'|' '
  { st[$1]++; if ($1=="OK") total+=$4 }
  END {
    print "───────────────────────────────────────────"
    printf "juntados: %d   pulados: %d   erros: %d\n",
           st["OK"]+0, st["PULADO"]+0, st["ERRO"]+0
    if (total > 0) {
      if (total >= 2^30) printf "gerado: %.2f GB\n", total/2^30
      else               printf "gerado: %.1f MB\n", total/2^20
    }
    print "───────────────────────────────────────────"
  }' "$RELATO" >&2

if grep -q '^ERRO|' "$RELATO"; then
  msg ""
  msg "Falharam:"
  awk -F'|' '$1=="ERRO"{print "  " $2}' "$RELATO" >&2
fi

if [[ $REPLACE -eq 0 && $DRYRUN -eq 0 ]] && grep -q '^OK|' "$RELATO"; then
  msg ""
  msg "Os originais continuam onde estavam. Confira as saídas antes de apagar."
fi

grep -q '^ERRO|' "$RELATO" && exit 1 || exit 0
