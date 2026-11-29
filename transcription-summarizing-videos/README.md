# vidsum

Transcreve vídeos locais, gera **capítulos com timestamps** + resumo, e indexa tudo
(busca híbrida + RAG) — **100% local, custo de assinatura zero**.

```
vídeo ──ffmpeg──▶ áudio 16kHz ──faster-whisper──▶ segmentos com timestamps
      ──janelas de ~4min + Ollama (qwen2.5:7b)──▶ título/resumo/keywords
      ──embeddings (bge-m3) funde janelas vizinhas──▶ capítulos
      ──▶ SQLite (sqlite-vec + FTS5) + Markdown por vídeo
```

## Stack (tudo gratuito, roda offline após baixar os modelos)

| Etapa | Ferramenta | Por quê |
|---|---|---|
| Áudio | ffmpeg | já instalado |
| Transcrição | faster-whisper `large-v3-turbo` | ótimo em PT-BR, cabe nos 6 GB da GTX 1660 Ti com `int8_float16`; cai para CPU se não houver CUDA |
| Resumo/capítulos | Ollama + `qwen2.5:7b` | bom em português, ~4.7 GB; alternativa leve: `llama3.2:3b` |
| Embeddings | Ollama + `bge-m3` | multilíngue, 1024 dims |
| Armazenamento | SQLite + sqlite-vec + FTS5 | um único arquivo `data/vidsum.db`, sem servidor |

## Como executar (passo a passo)

**Pré-requisitos:** `ffmpeg`, [`uv`](https://docs.astral.sh/uv/) e [Ollama](https://ollama.com) instalados
(Python 3.10+ é resolvido pelo `uv`). Uma GPU NVIDIA é opcional, mas acelera muito a transcrição.

```bash
# 1. Modelos do Ollama (~6 GB, uma vez só). O servidor precisa estar no ar (`ollama serve`
#    ou o serviço systemd). Confira com: curl localhost:11434/api/tags
ollama pull qwen2.5:7b
ollama pull bge-m3

# 2. Dependências Python. Com GPU NVIDIA, use o extra `gpu` (traz cuBLAS/cuDNN via pip)
uv sync --extra gpu        # sem GPU: uv sync

# 3. Processar vídeos (pasta recursiva ou um arquivo)
uv run vidsum process ~/Videos
```

Na primeira transcrição o `faster-whisper` baixa o modelo (~1,6 GB) sozinho.
Reexecutar `process` é seguro: pula o que já foi indexado.

### Comandos

```bash
uv run vidsum process ~/Videos                     # transcreve, resume e indexa (retomável e incremental)
uv run vidsum process video.mp4 --force            # reprocessa mesmo já indexado
uv run vidsum list                                 # status de cada vídeo
uv run vidsum search "reserva de inventário"       # onde está esse assunto? → vídeo + timestamp
uv run vidsum ask "onde eu explico idempotência?"  # pergunta em linguagem natural (RAG local)
```

### Onde ficam os resultados

- `data/out/<video>-<hash>.md`: resumo geral + capítulos com `[HH:MM:SS – HH:MM:SS]`. É o arquivo para ler.
- `data/vidsum.db`: SQLite com a transcrição completa (`segments`), `chapters`, e o índice de busca (`docs`, `docs_fts`, `docs_vec`).

`data/` está no `.gitignore`.

### Estados e retomada

Cada vídeo passa por `new → transcribed → summarized → indexed` (ou `error`). A transcrição é salva no
banco logo após o Whisper, então uma falha no resumo ou nos embeddings **não refaz a transcrição**.
Se o arquivo mudar (tamanho ou mtime), ele é reprocessado do zero. Um vídeo com erro não derruba a fila.

## Estrutura do código

`vidsum` ("video summarizer") **não é uma biblioteca de terceiros**: é o nome deste projeto. Tem duas faces:

- **Pacote Python** em `src/vidsum/`, instalado no `.venv` pelo `uv sync` (dá para fazer `from vidsum.search import search`,
  mas ele ainda não foi pensado como lib reutilizável e não está publicado no PyPI).
- **Comando de terminal**: o `pyproject.toml` declara `vidsum = "vidsum.cli:main"`, e `uv run vidsum ...` executa o `main()` do `cli.py`.

O projeto só liga ferramentas existentes (`faster-whisper`, Ollama, SQLite + `sqlite-vec`); o código próprio é a cola e a
lógica de organização.

| Arquivo | Papel |
|---|---|
| `cli.py` | comandos `process`, `search`, `ask` e `list` |
| `pipeline.py` | orquestra as etapas por vídeo e controla o estado (`new → transcribed → summarized → indexed`) |
| `transcribe.py` | ffmpeg + Whisper: áudio vira segmentos com timestamps (fallback para CPU) |
| `summarize.py` | divide em janelas, resume com o LLM, funde em capítulos e refaz títulos |
| `ollama.py` | cliente de chat e embeddings (Ollama, ou qualquer API estilo OpenAI como o LM Studio) |
| `db.py` | esquema e conexão do SQLite (`sqlite-vec` + FTS5) |
| `search.py` | busca híbrida (vetorial + palavra exata) e o RAG do `ask` |
| `config.py` | configurações e variáveis de ambiente `VIDSUM_*` |

Cada módulo tem uma responsabilidade só; `transcribe.py`, `summarize.py` e `ollama.py` não conhecem o banco. É por isso que
dá para trocar uma peça (Postgres no lugar do SQLite, outro backend de LLM) sem reescrever o resto.

## Como `search` e `ask` funcionam

**`vidsum search "frase"`** — não usa LLM de chat, então é rápido:

1. Transforma a frase em embedding (`bge-m3`).
2. Busca os trechos mais próximos **em significado** (`sqlite-vec`, distância cosseno) e, em paralelo, os que
   contêm **as palavras** (FTS5, sem diferenciar acentos).
3. Funde os dois rankings com RRF (Reciprocal Rank Fusion).
4. Imprime vídeo, timestamp e o trecho. 📖 = capítulo (resumo), 💬 = trecho literal da transcrição.

**`vidsum ask "pergunta"`** — RAG completo: faz a mesma busca, entrega os 6 melhores trechos ao `qwen2.5:7b`
e ele responde **só com base neles**, citando `[/caminho/video.mp4 @ 00:12:30]`. Se a resposta não estiver no
contexto, ele deve dizer que não encontrou. Use `search` para achar *onde*, e `ask` para obter uma *resposta*.

O que é indexado são dois tipos de documento (`docs.kind`): `chapter` (título + resumo) e `chunk`
(~900 caracteres de transcrição literal), ambos com `start`/`end` em segundos.

## Por que SQLite (e quando sair dele)

SQLite não é só para teste: para uso pessoal, uma máquina e execução autônoma, ele guarda tudo num único
arquivo, não exige servidor e aguenta com folga dezenas de milhares de horas de transcrição. As extensões
`sqlite-vec` e FTS5 fazem o papel de banco vetorial e de buscador.

Os limites aparecem com **vários escritores/usuários simultâneos** e com processamento **distribuído**.
A estrutura foi pensada para trocar as peças sem reescrever o resto:

| Gargalo | Hoje | Como escalar |
|---|---|---|
| Transcrição e resumo | sequencial, 1 GPU | fila de jobs (Redis/RQ/Celery) com vários workers, ou GPU maior |
| Banco | SQLite, 1 escritor por vez | Postgres + `pgvector` (tabelas e consultas mapeiam quase 1 para 1; FTS5 → `tsvector`) |
| Vetorial dedicado | `sqlite-vec` (busca exata) | Qdrant / pgvector com índice HNSW quando passar de ~milhões de vetores |
| LLM/embeddings | Ollama local | vLLM ou API de nuvem via `VIDSUM_BACKEND=openai` (já suportado) |
| Acesso | só CLI | API (FastAPI) em cima de `pipeline.py` e `search.py` |

Onde mexer ao migrar: `src/vidsum/db.py` (schema e conexão), `pipeline.py` (inserções) e `search.py`
(consultas). `transcribe.py`, `summarize.py` e `ollama.py` não conhecem o banco.

Regra prática: uso pessoal → SQLite basta. Vários usuários consultando → Postgres + API. Muitos vídeos novos
por dia → fila de workers (o gargalo real é a GPU, não o banco).

## Como os capítulos são formados

1. O vídeo é cortado em janelas de ~4 min e o LLM resume cada uma (título, resumo, palavras-chave).
2. Janelas **vizinhas** com embeddings parecidos (cosseno ≥ `MERGE_THRESHOLD`) são agrupadas. Só se fundem janelas
   adjacentes: um assunto que volta mais tarde vira um capítulo separado, o que preserva recorrências.
3. O grupo respeita `MAX_CHAPTER_SECONDS`, para que uma introdução genérica não vire um bloco de 35 min.
   Em vídeos que têm trechos longos de verdade, aumente o teto (ou use `0`).
4. Cada grupo fundido ganha título, resumo e palavras-chave **novos**, gerados a partir dos resumos das janelas.

Calibração (vídeo de 101 min em PT-BR): a similaridade mediana entre janelas vizinhas foi ~0,61, então o
limiar antigo de 0,80 quase não fundia nada (25 capítulos em 26 janelas). Com 0,60 e teto de 12 min saíram 14 capítulos.
Se os capítulos ficarem fragmentados em outro tipo de vídeo, abaixe o limiar; se ficarem genéricos, suba.

## Status e limitações conhecidas

Validado de ponta a ponta com um vídeo de 60 s em PT-BR (transcrição na GPU, capítulo, busca e `ask`).
Vídeo de 101 min (GTX 1660 Ti): **~23 min** no total (≈4,4× o tempo real), pico de ~5,2 GB de VRAM (etapa de
resumo) e ~6,8 GB de RAM; `search` em ~0,5 s e `ask` em ~27 s.
**Ainda não medido:** comportamento com muitos vídeos em fila e vídeos de outros estilos.

- O Whisper pode errar siglas e nomes próprios (ex.: "GoF" → "GOP", "Builder" → "Wilder"); os resumos herdam o erro.
  Um `initial_prompt` com vocabulário do domínio ajudaria.
- O backend `openai` (LM Studio etc.) foi testado só contra um servidor falso, não contra o LM Studio real.

## Notas da GTX 1660 Ti (já tratadas no código)

- `bge-m3` gera NaN em fp16 nessa família de GPUs → embeddings rodam na CPU (`VIDSUM_EMBED_NUM_GPU=0`; use `-1` em outras GPUs).
- cuBLAS/cuDNN vêm do extra `gpu` (`uv sync --extra gpu`) e são pré-carregados sem `LD_LIBRARY_PATH`; sem eles a transcrição cai para CPU.
- `av` fixado em `<16`: o PyAV 19 quebra o `faster-whisper`.

## Configuração (variáveis de ambiente)

`VIDSUM_WHISPER_MODEL` (`medium` se faltar VRAM), `VIDSUM_LANGUAGE` (`pt` acelera/estabiliza),
`VIDSUM_BACKEND` (`ollama`|`openai`), `VIDSUM_LLM_URL`, `VIDSUM_LLM_MODEL`, `VIDSUM_EMBED_MODEL`,
`VIDSUM_EMBED_NUM_GPU`, `VIDSUM_WINDOW_SECONDS` (240),
`VIDSUM_MERGE_THRESHOLD` (0.60 — menor = capítulos mais longos),
`VIDSUM_MAX_CHAPTER_SECONDS` (720 = teto de 12 min por capítulo; `0` desliga), `VIDSUM_DATA_DIR`.

> Se trocar o modelo de embeddings, ajuste `EMBED_DIM` em `src/vidsum/db.py` e rode `process --force`.

## Usando LM Studio no lugar do Ollama (opcional)

1. Abra o LM Studio, baixe um modelo de chat **instruct** (ex.: `qwen2.5-7b-instruct`, Q4_K_M) e um de
   embeddings (ex.: `bge-m3` ou `nomic-embed-text-v1.5`).
2. Aba **Developer → Start Server** (porta 1234) e carregue os dois modelos.
3. Rode apontando para ele (use os identificadores exatos que aparecem em `GET /v1/models`):

```bash
export VIDSUM_BACKEND=openai
export VIDSUM_LLM_MODEL=qwen2.5-7b-instruct
export VIDSUM_EMBED_MODEL=text-embedding-bge-m3
uv run vidsum process ~/Videos
```

`VIDSUM_LLM_URL` muda a URL (padrão `http://localhost:1234/v1`). Modelos de raciocínio
(DeepSeek-R1) funcionam, mas ficam bem mais lentos por causa do `<think>`.

## Subir para outro RAG

Tudo está em `docs` (kind `chapter`/`chunk`, com `video_id`, `start`, `end`, `text`). Para
Open WebUI/AnythingLLM/LlamaIndex, basta exportar essa tabela ou apontar para os `.md` de `data/out/`.
