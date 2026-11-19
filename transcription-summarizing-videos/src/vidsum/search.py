from .config import Config
from .db import connect, vec_blob
from .ollama import get_llm
from .summarize import fmt_ts


def search(query: str, cfg: Config, k: int = 8) -> list[dict]:
    """Busca híbrida: vetorial (semântica) + FTS5 (palavra exata), fundidas por RRF."""
    con = connect(cfg)
    qv = vec_blob(get_llm(cfg).embed([query])[0])
    vec = [r[0] for r in con.execute(
        "SELECT rowid FROM docs_vec WHERE embedding MATCH ? AND k=? ORDER BY distance", (qv, k * 3))]
    fts_q = " OR ".join(f'"{w}"' for w in query.replace('"', " ").split() if len(w) > 2)
    fts = [r[0] for r in con.execute(
        "SELECT rowid FROM docs_fts WHERE docs_fts MATCH ? ORDER BY rank LIMIT ?", (fts_q, k * 3))] if fts_q else []
    score: dict[int, float] = {}
    for ranking in (vec, fts):
        for pos, rid in enumerate(ranking):
            score[rid] = score.get(rid, 0) + 1 / (60 + pos)
    top = sorted(score, key=score.get, reverse=True)[:k]
    res = []
    for rid in top:
        d = con.execute("SELECT d.*, v.path FROM docs d JOIN videos v ON v.id=d.video_id WHERE d.id=?", (rid,)).fetchone()
        res.append({"path": d["path"], "kind": d["kind"], "start": d["start"], "end": d["end"],
                    "title": d["title"], "text": d["text"], "ts": fmt_ts(d["start"])})
    return res


def answer(query: str, cfg: Config) -> str:
    """RAG completo: recupera trechos e deixa o LLM local responder citando vídeo+timestamp."""
    hits = search(query, cfg, k=6)
    ctx = "\n\n".join(f"[{h['path']} @ {h['ts']}]\n{h['text']}" for h in hits)
    return get_llm(cfg).chat_text(
        "Responda usando APENAS o contexto. Ao final, cite as fontes copiando os rótulos "
        "entre colchetes do contexto, ex.: [/caminho/video.mp4 @ 00:12:30]. "
        "Se não estiver no contexto, diga que não encontrou.",
        f"Contexto:\n{ctx}\n\nPergunta: {query}")
