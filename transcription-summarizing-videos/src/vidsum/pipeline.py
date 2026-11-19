import hashlib
import json
from pathlib import Path

from .config import VIDEO_EXTS, Config
from .db import clear_video_index, connect, vec_blob
from .ollama import get_llm
from .summarize import build_chapters, fmt_ts
from .transcribe import probe_duration, transcribe


def fingerprint(p: Path) -> str:
    st = p.stat()
    return hashlib.sha1(f"{st.st_size}:{int(st.st_mtime)}".encode()).hexdigest()


def find_videos(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    return sorted(p for p in root.rglob("*") if p.suffix.lower() in VIDEO_EXTS and p.is_file())


def chunk_segments(segments: list[dict], max_chars: int = 900) -> list[dict]:
    """Trechos literais de transcrição para o RAG (granularidade fina)."""
    out, cur = [], []
    for s in segments:
        if cur and sum(len(x["text"]) for x in cur) + len(s["text"]) > max_chars:
            out.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["text"] for x in cur)})
            cur = []
        cur.append(s)
    if cur:
        out.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["text"] for x in cur)})
    return out


def write_markdown(cfg: Config, path: Path, overall: str, chapters: list[dict]) -> Path:
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha1(str(path).encode()).hexdigest()[:8]
    dest = cfg.out_dir / f"{path.stem}-{name}.md"
    lines = [f"# {path.name}", "", f"`{path}`", "", "## Resumo", "", overall, "", "## Capítulos", ""]
    for c in chapters:
        lines += [f"### [{fmt_ts(c['start'])} – {fmt_ts(c['end'])}] {c['title']}", "", c["summary"], "",
                  f"*Palavras-chave:* {', '.join(c['keywords'])}", ""]
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest


def process(root: Path, cfg: Config, force: bool = False) -> None:
    con = connect(cfg)
    llm = get_llm(cfg)
    llm.check()
    videos = find_videos(root)
    print(f"{len(videos)} arquivo(s) encontrado(s)")
    for n, path in enumerate(videos, 1):
        fp = fingerprint(path)
        row = con.execute("SELECT * FROM videos WHERE path=?", (str(path),)).fetchone()
        if row and row["fingerprint"] == fp and row["status"] == "indexed" and not force:
            print(f"[{n}/{len(videos)}] já indexado: {path.name}")
            continue
        print(f"[{n}/{len(videos)}] {path}")
        try:
            _process_one(con, llm, cfg, path, fp, row)
        except Exception as e:  # um vídeo quebrado não derruba a fila
            print(f"  ✗ erro: {e}")
            con.execute("UPDATE videos SET status='error', error=? WHERE path=?", (str(e), str(path)))
            con.commit()


def _process_one(con, llm, cfg, path, fp, row) -> None:
    if row and row["fingerprint"] != fp:
        clear_video_index(con, row["id"])  # arquivo mudou: recomeça do zero
        con.execute("DELETE FROM videos WHERE id=?", (row["id"],))
        row = None
    if not row:
        cur = con.execute("INSERT INTO videos(path, fingerprint, duration) VALUES (?,?,?)",
                          (str(path), fp, probe_duration(path)))
        vid = cur.lastrowid
        status = "new"
    else:
        vid, status = row["id"], row["status"]

    # Etapa 1 — transcrição (retomável: só refaz se ainda não transcreveu)
    if status in ("new", "error"):
        segs, lang = transcribe(path, cfg)
        con.execute("DELETE FROM segments WHERE video_id=?", (vid,))
        con.executemany("INSERT INTO segments(video_id,start,end,text) VALUES (?,?,?,?)",
                        [(vid, s["start"], s["end"], s["text"]) for s in segs])
        con.execute("UPDATE videos SET status='transcribed', language=?, error=NULL WHERE id=?", (lang, vid))
        con.commit()
    segs = [dict(r) for r in con.execute("SELECT start,end,text FROM segments WHERE video_id=? ORDER BY start", (vid,))]

    # Etapa 2 — capítulos + resumo
    chapters, overall = build_chapters(segs, cfg, llm)
    con.execute("DELETE FROM chapters WHERE video_id=?", (vid,))
    con.executemany("INSERT INTO chapters(video_id,start,end,title,summary,keywords) VALUES (?,?,?,?,?,?)",
                    [(vid, c["start"], c["end"], c["title"], c["summary"], json.dumps(c["keywords"], ensure_ascii=False))
                     for c in chapters])
    con.execute("UPDATE videos SET status='summarized', overall_summary=? WHERE id=?", (overall, vid))
    con.commit()

    # Etapa 3 — indexação (capítulos + trechos) para busca/RAG
    docs = [("chapter", c["start"], c["end"], c["title"], f"{c['title']}. {c['summary']}") for c in chapters]
    docs += [("chunk", c["start"], c["end"], None, c["text"]) for c in chunk_segments(segs)]
    clear_video_index(con, vid)
    embs = llm.embed([d[4] for d in docs])
    for (kind, s, e, title, text), emb in zip(docs, embs):
        cur = con.execute("INSERT INTO docs(video_id,kind,start,end,title,text) VALUES (?,?,?,?,?,?)",
                          (vid, kind, s, e, title, text))
        rid = cur.lastrowid
        con.execute("INSERT INTO docs_fts(rowid,title,text) VALUES (?,?,?)", (rid, title or "", text))
        con.execute("INSERT INTO docs_vec(rowid,embedding) VALUES (?,?)", (rid, vec_blob(emb)))
    con.execute("UPDATE videos SET status='indexed' WHERE id=?", (vid,))
    con.commit()
    print(f"  ✓ {len(chapters)} capítulos → {write_markdown(cfg, path, overall, chapters)}")
