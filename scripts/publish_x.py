"""Publish one verified lab report through the official X API with a local budget hold."""

from __future__ import annotations

import argparse
import hashlib
import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

import lab
import publication

JST = ZoneInfo("Asia/Tokyo")
MAX_MONTHLY_JPY = 100
MAX_CYCLE_CAP_USD = Decimal("0.25")
POST_COST_USD = Decimal("0.20")
USER_READ_COST_USD = Decimal("0.01")
ACCOUNT_NAME = "llm_izon"
PostSender = Callable[[str, Path], str]


@dataclass(frozen=True)
class BillingCheck:
    cycle_cap_usd: Decimal
    cycle_spend_usd: Decimal
    credit_balance_usd: Decimal
    auto_recharge_off: bool
    jpy_per_usd: Decimal

    def validate(self) -> None:
        if (not self.auto_recharge_off or self.cycle_cap_usd <= 0
                or self.cycle_cap_usd > MAX_CYCLE_CAP_USD):
            raise ValueError("Xの支出上限または自動補充の設定が不正です")
        if (self.jpy_per_usd <= 0 or self.cycle_cap_usd * 2
                * self.jpy_per_usd > MAX_MONTHLY_JPY):
            raise ValueError("請求周期をまたぐ最大支出が暦月100円を超えます")
        remaining = self.cycle_cap_usd - self.cycle_spend_usd
        cost = POST_COST_USD + USER_READ_COST_USD
        if (self.cycle_spend_usd < 0 or remaining < cost
                or self.credit_balance_usd < cost):
            raise ValueError("Xの残高または請求周期の残枠が不足しています")


def checked_body(body: str, github_url: str) -> str:
    message = body.strip()
    if ("\n" in message or not message.endswith(github_url)
            or len(message) == 0):
        raise ValueError("X原稿は公開済みGitHub URLで終わる1行です")
    prefix = unicodedata.normalize("NFC", message[:-len(github_url)])
    if "http://" in prefix or "https://" in prefix:
        raise ValueError("X原稿には追加のURLを含められません")
    conservative_weight = sum(1 if ord(char) < 128 else 2 for char in prefix) + 23
    if conservative_weight > 280:
        raise ValueError("X原稿が重み付き280文字を超えています")
    return message


def checked_github_url(run_id: str) -> str:
    rows = publication.list_publications(run_id)
    matches = [item for item in rows if item.channel == "github"]
    if len(matches) != 1 or any(item.channel == "x" for item in rows):
        raise ValueError("GitHub公開が一意でないか、Xに投稿済みです")
    item = matches[0]
    report = lab.read_run(run_id).report.encode("utf-8")
    if item.report_sha256 != hashlib.sha256(report).hexdigest():
        raise ValueError("SQLiteレポートと公開台帳のハッシュが一致しません")
    if item.published_sha256 != publication.verify_github_report(item.url):
        raise ValueError("GitHub公開本文のハッシュが台帳と一致しません")
    return item.url


def ensure_budget_table(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS x_post_attempts (
        run_id TEXT PRIMARY KEY,
        month_jst TEXT NOT NULL UNIQUE,
        reserved_jpy INTEGER NOT NULL,
        state TEXT NOT NULL,
        url TEXT,
        created_at TEXT NOT NULL
    )""")


def reserve_post(run_id: str, now: datetime) -> None:
    month = now.astimezone(JST).strftime("%Y-%m")
    with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        publication.ensure_table(db)
        ensure_budget_table(db)
        existing = db.execute(
            "SELECT 1 FROM x_post_attempts WHERE month_jst = ? OR run_id = ?",
            (month, run_id),
        ).fetchone()
        prior = db.execute(
            "SELECT 1 FROM publications WHERE channel = 'x' AND created_at LIKE ?",
            (month + "%",),
        ).fetchone()
        if existing or prior:
            raise ValueError("この暦月はX投稿枠を予約済み、または投稿済みです")
        db.execute(
            "INSERT INTO x_post_attempts VALUES (?, ?, ?, 'pending', NULL, ?)",
            (run_id, month, MAX_MONTHLY_JPY, now.astimezone(JST).isoformat()),
        )


def mark_post(run_id: str, state: str, url: str | None = None) -> None:
    with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db, db:
        db.execute("UPDATE x_post_attempts SET state = ?, url = ? WHERE run_id = ?",
                   (state, url, run_id))


def oauth_post(body: str, env_path: Path) -> str:
    from dotenv import dotenv_values
    import tweepy

    if not env_path.is_file():
        raise ValueError("X公式APIの認証ファイルがありません")
    names = ("TWITTER_API_KEY", "TWITTER_API_SECRET", "TWITTER_ACCESS_TOKEN",
             "TWITTER_ACCESS_SECRET")
    values = dotenv_values(env_path)
    keys = {name: values.get(name) or "" for name in names}
    if not all(keys.values()):
        raise ValueError("X公式APIの認証情報が不足しています")
    client = tweepy.Client(consumer_key=keys["TWITTER_API_KEY"],
                           consumer_secret=keys["TWITTER_API_SECRET"],
                           access_token=keys["TWITTER_ACCESS_TOKEN"],
                           access_token_secret=keys["TWITTER_ACCESS_SECRET"])
    account = client.get_me(user_auth=True)
    if getattr(account.data, "username", None) != ACCOUNT_NAME:
        raise ValueError("X公式APIの投稿アカウントが一致しません")
    response = client.create_tweet(text=body, user_auth=True)
    post_id = str(response.data["id"])
    if not re.fullmatch(r"[0-9]+", post_id):
        raise ValueError("X投稿IDが不正です")
    return post_id


def publish(run_id: str, body: str, env_path: Path, billing: BillingCheck,
            sender: PostSender = oauth_post, now: datetime | None = None) -> str:
    billing.validate()
    github_url = checked_github_url(run_id)
    message = checked_body(body, github_url)
    reserve_post(run_id, now or datetime.now(JST))
    url: str | None = None
    try:
        post_id = sender(message, env_path)
        if not re.fullmatch(r"[0-9]+", post_id):
            raise ValueError("X投稿IDが不正です")
        url = f"https://x.com/{ACCOUNT_NAME}/status/{post_id}"
        publication.record_publication(run_id, "x", url)
        mark_post(run_id, "posted", url)
    except Exception:
        mark_post(run_id, "unknown", url)
        raise RuntimeError("X投稿の成否を確定できません。台帳を確認するまで再試行しないでください") from None
    return url


def main() -> None:
    parser = argparse.ArgumentParser(description="X公式APIで検証済みレポートを1件投稿")
    parser.add_argument("run_id")
    parser.add_argument("body_file", type=Path)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--cycle-cap-usd", required=True, type=Decimal)
    parser.add_argument("--cycle-spend-usd", required=True, type=Decimal)
    parser.add_argument("--credit-balance-usd", required=True, type=Decimal)
    parser.add_argument("--jpy-per-usd", required=True, type=Decimal)
    parser.add_argument("--auto-recharge-off", action="store_true")
    args = parser.parse_args()
    billing = BillingCheck(args.cycle_cap_usd, args.cycle_spend_usd,
                           args.credit_balance_usd, args.auto_recharge_off,
                           args.jpy_per_usd)
    body = args.body_file.read_text(encoding="utf-8")
    print(publish(args.run_id, body, args.env_file, billing))


if __name__ == "__main__":
    main()
