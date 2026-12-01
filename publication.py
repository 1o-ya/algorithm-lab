import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal, cast
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import lab

PublicationChannel = Literal["github", "x", "note"]
CHANNEL_HOSTS: dict[str, str] = {
    "github": "github.com",
    "x": "x.com",
    "note": "note.com",
}


@dataclass(frozen=True)
class Publication:
    run_id: str
    channel: PublicationChannel
    url: str
    report_sha256: str
    created_at: str


def validate_destination(channel: str, url: str) -> PublicationChannel:
    host = CHANNEL_HOSTS.get(channel)
    parsed = urlsplit(url)
    if host is None or parsed.scheme != "https" or parsed.hostname != host:
        raise ValueError("公開先とHTTPS URLの組み合わせが不正です")
    if not parsed.path or parsed.username or parsed.password:
        raise ValueError("公開済み記事・投稿のURLを指定してください")
    return cast(PublicationChannel, channel)


def ensure_table(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS publications (
        run_id TEXT NOT NULL,
        channel TEXT NOT NULL,
        url TEXT NOT NULL,
        report_sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (run_id, channel)
    )""")


def row_to_publication(row: tuple[str, str, str, str, str]) -> Publication:
    run_id, channel, url, digest, created_at = row
    validated = validate_destination(channel, url)
    return Publication(run_id, validated, url, digest, created_at)


def record_publication(run_id: str, channel: str, url: str) -> Publication:
    validated = validate_destination(channel, url)
    report = lab.read_run(run_id).report
    digest = hashlib.sha256(report.encode("utf-8")).hexdigest()
    with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db, db:
        ensure_table(db)
        row = db.execute(
            "SELECT run_id, channel, url, report_sha256, created_at "
            "FROM publications WHERE run_id = ? AND channel = ?", (run_id, validated)
        ).fetchone()
        if row is not None:
            existing = row_to_publication(row)
            if existing.url != url or existing.report_sha256 != digest:
                raise ValueError("公開記録が既存のURLまたはレポートと一致しません")
            return existing
        created_at = datetime.now(ZoneInfo("Asia/Tokyo")).isoformat()
        db.execute("INSERT INTO publications VALUES (?, ?, ?, ?, ?)",
                   (run_id, validated, url, digest, created_at))
    return Publication(run_id, validated, url, digest, created_at)


def list_publications(run_id: str | None = None) -> list[Publication]:
    with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db, db:
        ensure_table(db)
        rows = db.execute(
            "SELECT run_id, channel, url, report_sha256, created_at FROM publications "
            "WHERE ? IS NULL OR run_id = ? ORDER BY created_at, rowid", (run_id, run_id)
        ).fetchall()
    return [row_to_publication(row) for row in rows]


def main() -> None:
    parser = argparse.ArgumentParser(description="実際に公開したレポートのURLを記録")
    parser.add_argument("action", choices=("record", "list"))
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("channel", nargs="?")
    parser.add_argument("url", nargs="?")
    args = parser.parse_args()
    if args.action == "record":
        if not args.run_id or not args.channel or not args.url:
            parser.error("record には RUN_ID CHANNEL URL が必要です")
        try:
            result = record_publication(args.run_id, args.channel, args.url)
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps(asdict(result), ensure_ascii=False))
        return
    for result in list_publications(args.run_id):
        print(json.dumps(asdict(result), ensure_ascii=False))


if __name__ == "__main__":
    main()
