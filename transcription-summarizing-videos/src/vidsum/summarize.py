import numpy as np

from .config import Config

SYS_WINDOW = """Você analisa um trecho da transcrição de um vídeo (com timestamps).
Responda SOMENTE JSON: {"title": "título curto do assunto (máx 8 palavras)",
"summary": "resumo de 2 a 4 frases do que é dito", "keywords": ["3 a 8 termos-chave"]}.
Escreva no mesmo idioma da transcrição. Não invente nada que não esteja no trecho."""

SYS_OVERALL = """Você recebe os capítulos de um vídeo. Responda SOMENTE JSON:
{"summary": "resumo geral de 4 a 8 frases do vídeo inteiro"}. Mesmo idioma dos capítulos."""


def fmt_ts(sec: float) -> str:
    sec = int(sec)
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def make_windows(segments: list[dict], window: int) -> list[dict]:
    """Agrupa segmentos consecutivos em janelas de ~`window` segundos."""
    wins, cur = [], []
    for s in segments:
        if cur and s["end"] - cur[0]["start"] > window:
            wins.append(cur)
            cur = []
        cur.append(s)
    if cur:
        wins.append(cur)
    return [{"start": w[0]["start"], "end": w[-1]["end"], "segs": w} for w in wins]


def window_text(w: dict) -> str:
    return "\n".join(f"[{fmt_ts(s['start'])}] {s['text']}" for s in w["segs"])


SYS_RETITLE = """Você recebe os resumos de trechos consecutivos de um vídeo que tratam de um mesmo tema.
Responda SOMENTE JSON: {"title": "título curto do tema (máx 8 palavras)",
"summary": "resumo de 3 a 5 frases cobrindo TODOS os trechos", "keywords": ["3 a 8 termos-chave"]}.
Mesmo idioma dos trechos. Não invente nada que não esteja nos resumos."""


def _cos(a, b) -> float:
    a, b = np.asarray(a), np.asarray(b)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def merge_parts(parts: list[dict], embs: list, threshold: float, max_seconds: int = 0) -> list[list[int]]:
    """Agrupa janelas VIZINHAS parecidas. Só funde adjacentes: assunto que volta depois vira outro capítulo.
    Compara com a 1ª janela do grupo (evita deriva em cadeia) e respeita o teto de duração."""
    groups: list[list[int]] = []
    for i in range(len(parts)):
        if groups:
            g = groups[-1]
            fits = not max_seconds or parts[i]["end"] - parts[g[0]]["start"] <= max_seconds
            if fits and _cos(embs[g[0]], embs[i]) >= threshold:
                g.append(i)
                continue
        groups.append([i])
    return groups


def _retitle(group: list[dict], llm) -> dict:
    listing = "\n".join(f"- [{fmt_ts(p['start'])}] {p['title']}: {p['summary']}" for p in group)
    try:
        j = llm.chat_json(SYS_RETITLE, listing)
        if j.get("title") and j.get("summary"):
            return {"title": str(j["title"]), "summary": str(j["summary"]),
                    "keywords": [str(k) for k in (j.get("keywords") or [])][:8]}
    except Exception:
        pass
    # fallback: mantém o título da 1ª janela e concatena resumos/keywords
    kws = list(dict.fromkeys(k for p in group for k in p["keywords"]))[:8]
    return {"title": group[0]["title"], "summary": " ".join(p["summary"] for p in group), "keywords": kws}


def build_chapters(segments: list[dict], cfg: Config, llm) -> tuple[list[dict], str]:
    wins = make_windows(segments, cfg.window_seconds)
    parts = []
    for i, w in enumerate(wins, 1):
        print(f"\r  resumindo janela {i}/{len(wins)}", end="", flush=True)
        try:
            j = llm.chat_json(SYS_WINDOW, window_text(w))
        except Exception:
            j = {}
        parts.append({
            "start": w["start"], "end": w["end"],
            "title": str(j.get("title") or f"Trecho {fmt_ts(w['start'])}"),
            "summary": str(j.get("summary") or " ".join(s["text"] for s in w["segs"])[:400]),
            "keywords": [str(k) for k in (j.get("keywords") or [])][:8],
        })
    print()
    return finish_chapters(parts, cfg, llm)


def finish_chapters(parts: list[dict], cfg: Config, llm) -> tuple[list[dict], str]:
    """Funde janelas, refaz título/resumo dos grupos fundidos e gera o resumo geral."""
    chapters: list[dict] = []
    if parts:
        embs = llm.embed([f"{p['title']}. {p['summary']}" for p in parts])
        groups = merge_parts(parts, embs, cfg.merge_threshold, cfg.max_chapter_seconds)
        for n, g in enumerate(groups, 1):
            members = [parts[i] for i in g]
            meta = members[0] if len(g) == 1 else _retitle(members, llm)
            chapters.append({"start": members[0]["start"], "end": members[-1]["end"],
                             "title": meta["title"], "summary": meta["summary"], "keywords": meta["keywords"]})
            print(f"\r  capítulo {n}/{len(groups)}", end="", flush=True)
        print()

    overall = ""
    if chapters:
        listing = "\n".join(f"- {fmt_ts(c['start'])} {c['title']}: {c['summary']}" for c in chapters)
        try:
            overall = str(llm.chat_json(SYS_OVERALL, listing).get("summary", ""))
        except Exception:
            pass
    return chapters, overall
