import argparse
import hashlib
import json
import sqlite3
from urllib.error import URLError
from urllib.request import Request, urlopen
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
    published_sha256: str | None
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
        published_sha256 TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY (run_id, channel)
    )""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(publications)")}
    if "published_sha256" not in columns:
        db.execute("ALTER TABLE publications ADD COLUMN published_sha256 TEXT")


def row_to_publication(row: tuple[str, str, str, str, str | None, str]) -> Publication:
    run_id, channel, url, digest, published_digest, created_at = row
    validated = validate_destination(channel, url)
    return Publication(run_id, validated, url, digest, published_digest, created_at)


def github_report_name(url: str) -> str:
    parts = urlsplit(url).path.strip("/").split("/")
    if (len(parts) != 6 or parts[:5] !=
            ["1o-ya", "algorithm-lab", "blob", "main", "reports"]):
        raise ValueError("公開GitHubレポートのURLではありません")
    name = parts[5]
    if not name.endswith(".md") or not name.replace("-", "").replace("_", "").replace(".", "").isalnum():
        raise ValueError("公開GitHubレポート名が不正です")
    return name


def fetch_github_report(name: str) -> bytes:
    url = f"https://raw.githubusercontent.com/1o-ya/algorithm-lab/main/reports/{name}"
    request = Request(url, headers={"User-Agent": "algorithm-lab-publication-check"})
    try:
        with urlopen(request, timeout=10) as response:
            content = response.read(262145)
    except (OSError, URLError) as exc:
        raise ValueError("GitHubレポートを取得できません") from exc
    if len(content) > 262144:
        raise ValueError("GitHubレポートが大きすぎます")
    return content


def verify_github_report(url: str) -> str:
    name = github_report_name(url)
    local_path = lab.ROOT / "reports" / name
    if not local_path.is_file():
        raise ValueError("対応するローカルレポートがありません")
    local = local_path.read_bytes()
    published = fetch_github_report(name)
    if local != published:
        raise ValueError("GitHub公開本文とローカルレポートが一致しません")
    return hashlib.sha256(published).hexdigest()


def record_publication(run_id: str, channel: str, url: str) -> Publication:
    validated = validate_destination(channel, url)
    report = lab.read_run(run_id).report
    digest = hashlib.sha256(report.encode("utf-8")).hexdigest()
    published_digest = verify_github_report(url) if validated == "github" else None
    with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db, db:
        ensure_table(db)
        row = db.execute(
            "SELECT run_id, channel, url, report_sha256, published_sha256, created_at "
            "FROM publications WHERE run_id = ? AND channel = ?", (run_id, validated)
        ).fetchone()
        if row is not None:
            existing = row_to_publication(row)
            if existing.url != url or existing.report_sha256 != digest:
                raise ValueError("公開記録が既存のURLまたはレポートと一致しません")
            if existing.published_sha256 not in (None, published_digest):
                raise ValueError("GitHub公開本文のハッシュが既存記録と一致しません")
            if existing.published_sha256 is None and published_digest is not None:
                db.execute("UPDATE publications SET published_sha256 = ? "
                           "WHERE run_id = ? AND channel = ?",
                           (published_digest, run_id, validated))
                return Publication(run_id, validated, url, digest,
                                   published_digest, existing.created_at)
            return existing
        created_at = datetime.now(ZoneInfo("Asia/Tokyo")).isoformat()
        db.execute("INSERT INTO publications "
                   "(run_id, channel, url, report_sha256, published_sha256, created_at) "
                   "VALUES (?, ?, ?, ?, ?, ?)",
                   (run_id, validated, url, digest, published_digest, created_at))
    return Publication(run_id, validated, url, digest, published_digest, created_at)


def list_publications(run_id: str | None = None) -> list[Publication]:
    with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db, db:
        ensure_table(db)
        rows = db.execute(
            "SELECT run_id, channel, url, report_sha256, published_sha256, "
            "created_at FROM publications "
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
