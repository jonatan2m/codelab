import json
import sqlite3
from pathlib import Path

import sqlite_vec

from .config import Config

EMBED_DIM = 1024  # bge-m3

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    fingerprint TEXT NOT NULL,
    duration REAL,
    language TEXT,
    status TEXT NOT NULL DEFAULT 'new',  -- new|transcribed|summarized|indexed|error
    error TEXT,
    overall_summary TEXT,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS segments (
    id INTEGER PRIMARY KEY,
    video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    start REAL NOT NULL, end REAL NOT NULL, text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_seg_video ON segments(video_id, start);
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY,
    video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    start REAL NOT NULL, end REAL NOT NULL,
    title TEXT NOT NULL, summary TEXT NOT NULL, keywords TEXT
);
-- "docs" = unidade recuperável pelo RAG (capítulo ou trecho de transcrição)
CREATE TABLE IF NOT EXISTS docs (
    id INTEGER PRIMARY KEY,
    video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,  -- chapter|chunk
    start REAL NOT NULL, end REAL NOT NULL,
    title TEXT, text TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
    title, text, content='docs', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE VIRTUAL TABLE IF NOT EXISTS docs_vec USING vec0(embedding float[{EMBED_DIM}] distance_metric=cosine);
"""


def connect(cfg: Config) -> sqlite3.Connection:
    cfg.ensure_dirs()
    con = sqlite3.connect(cfg.db_path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.enable_load_extension(True)
    sqlite_vec.load(con)
    con.enable_load_extension(False)
    con.executescript(SCHEMA)
    return con


def clear_video_index(con: sqlite3.Connection, video_id: int) -> None:
    ids = [r[0] for r in con.execute("SELECT id FROM docs WHERE video_id=?", (video_id,))]
    for i in ids:
        con.execute("DELETE FROM docs_vec WHERE rowid=?", (i,))
        con.execute("INSERT INTO docs_fts(docs_fts, rowid, title, text) SELECT 'delete', id, title, text FROM docs WHERE id=?", (i,))
    con.execute("DELETE FROM docs WHERE video_id=?", (video_id,))


def vec_blob(v) -> bytes:
    return sqlite_vec.serialize_float32(list(map(float, v)))
