import argparse
from pathlib import Path

from .config import Config


def main() -> None:
    ap = argparse.ArgumentParser(prog="vidsum")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("process", help="transcreve, resume e indexa vídeos (pasta ou arquivo)")
    p.add_argument("path", type=Path)
    p.add_argument("--force", action="store_true", help="reprocessa mesmo se já indexado")

    s = sub.add_parser("search", help="onde está esse assunto? (vídeo + timestamp)")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=8)

    a = sub.add_parser("ask", help="pergunta em linguagem natural (RAG local)")
    a.add_argument("query")

    sub.add_parser("list", help="lista vídeos e status")

    args = ap.parse_args()
    cfg = Config()

    if args.cmd == "process":
        from .pipeline import process
        process(args.path.expanduser().resolve(), cfg, args.force)
    elif args.cmd == "search":
        from .search import search
        for h in search(args.query, cfg, args.k):
            tag = "📖" if h["kind"] == "chapter" else "💬"
            print(f"{tag} {h['path']} @ {h['ts']}  {h['title'] or ''}\n    {h['text'][:200]}\n")
    elif args.cmd == "ask":
        from .search import answer
        print(answer(args.query, cfg))
    elif args.cmd == "list":
        from .db import connect
        for r in connect(cfg).execute("SELECT status, duration, path FROM videos ORDER BY path"):
            print(f"{r['status']:<11} {int(r['duration'] or 0) // 60:>4} min  {r['path']}")
