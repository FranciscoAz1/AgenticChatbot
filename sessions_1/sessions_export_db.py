#!/usr/bin/env python3
"""Export or print messages stored in a SQLiteSession DB.

Reads the messages_table (default 'agent_messages') and writes a JSONL export
or pretty-prints to stdout. This accesses the actual `doc_conversation.db` file
created by the agent and is intended to surface the "important messages"
you referenced.

Usage examples:
    # Export a single DB (old behavior)
    python sessions_export_db.py --db sessions/doc_conversation.db --session_id doc_conversation --out sessions/doc_conversation_export.jsonl

    # Export all .db files found in the `sessions` folder (new default)
    python sessions_export_db.py

If --out is omitted the records are printed to stdout. When exporting multiple DBs, if
you provide --out and it points to an existing directory (or does not end with .jsonl),
each DB will be exported to <out>/<db_stem>_export.jsonl. If --out is a single .jsonl
path, it is only used when exporting a single DB.
"""
import argparse
import json
import sqlite3
from pathlib import Path
from typing import Optional


def export_messages(db_path: str, session_id: str, out_path: Optional[str] = None, limit: Optional[int] = None):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    q = "SELECT message_data, created_at FROM agent_messages WHERE session_id = ? ORDER BY created_at ASC"
    params = [session_id]
    if limit is not None:
        q = "SELECT message_data, created_at FROM agent_messages WHERE session_id = ? ORDER BY created_at DESC LIMIT ?"
        params = [session_id, limit]

    cur.execute(q, params)
    rows = cur.fetchall()

    # If limit was used with DESC, reverse to chronological
    if limit is not None:
        rows = list(reversed(rows))

    records = []
    for message_data, created_at in rows:
        try:
            item = json.loads(message_data)
        except Exception:
            # store raw message_data if JSON decode fails
            item = {"raw": message_data}
        rec = {
            "session_id": session_id,
            "created_at": created_at,
            "message": item,
        }
        records.append(rec)

    if out_path:
        outp = Path(out_path)
        outp.parent.mkdir(parents=True, exist_ok=True)
        with outp.open("w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
        print(f"Exported {len(records)} messages to: {outp}")
    else:
        for r in records:
            print(json.dumps(r, ensure_ascii=False, default=str))


def main():
    parser = argparse.ArgumentParser(description="Export messages from SQLiteSession DB")
    parser.add_argument("--db", default="sessions", help="Path to SQLite DB or directory containing .db files (default sessions)")
    parser.add_argument("--session_id", default=None, help="Session id to export (default: derived from DB filename when exporting multiple DBs)")
    parser.add_argument("--out", help="Output JSONL file to write (if omitted prints to stdout)")
    parser.add_argument("--limit", type=int, help="Limit number of messages (latest N)")
    args = parser.parse_args()

    dbp = Path(args.db)

    # If dbp is a directory, export all .db files inside it
    if dbp.is_dir():
        db_files = sorted(dbp.glob("*.db"))
        if not db_files:
            print(f"No .db files found in directory: {dbp}")
            return

        # Determine how to handle output paths
        multiple = len(db_files) > 1
        out_arg = args.out
        out_path_obj = Path(out_arg) if out_arg else None

        for f in db_files:
            inferred_session_id = args.session_id if args.session_id else f.stem

            # decide per-db output path
            if out_path_obj:
                # if user passed a single .jsonl and only one DB, use it; otherwise treat as directory
                if out_path_obj.suffix == ".jsonl" and not multiple:
                    per_out = out_path_obj
                else:
                    per_out = out_path_obj / f"{f.stem}_export.jsonl"
            else:
                per_out = None

            export_messages(str(f), inferred_session_id, out_path=str(per_out) if per_out else None, limit=args.limit)
    else:
        if not dbp.exists():
            print(f"DB file not found: {dbp}")
            return
        # single DB path: session_id must be provided or inferred from filename
        session_id = args.session_id if args.session_id else dbp.stem
        export_messages(str(dbp), session_id, out_path=args.out, limit=args.limit)


if __name__ == "__main__":
    main()
