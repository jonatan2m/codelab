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


def _cos(a, b) -> float:
    a, b = np.asarray(a), np.asarray(b)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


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

    # Funde janelas vizinhas que falam do mesmo assunto (similaridade de embeddings)
    chapters: list[dict] = []
    if parts:
        embs = llm.embed([f"{p['title']}. {p['summary']}" for p in parts])
        chapters, group_embs = [parts[0]], [embs[0]]
        for p, e in zip(parts[1:], embs[1:]):
            if _cos(group_embs[-1], e) >= cfg.merge_threshold:
                c = chapters[-1]
                c["end"] = p["end"]
                c["summary"] += " " + p["summary"]
                c["keywords"] = list(dict.fromkeys(c["keywords"] + p["keywords"]))[:8]
            else:
                chapters.append(p)
                group_embs.append(e)

    overall = ""
    if chapters:
        listing = "\n".join(f"- {fmt_ts(c['start'])} {c['title']}: {c['summary']}" for c in chapters)
        try:
            overall = str(llm.chat_json(SYS_OVERALL, listing).get("summary", ""))
        except Exception:
            pass
    return chapters, overall
