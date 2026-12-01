import argparse
import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import lab
import publication


@dataclass(frozen=True)
class PlatformResult:
    name: str
    total: int
    valid: int
    ratio: str


def required_int(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("計測値は非負の整数で指定してください")
    return value


def platform_result(record: dict[str, object], name: str) -> PlatformResult:
    attempts = record.get("attempts")
    if not isinstance(attempts, list):
        raise ValueError("試行データがありません")
    matches = [item for item in attempts if isinstance(item, dict)
               and item.get("platform") == name
               and item.get("order") == "archive_member_order"]
    if len(matches) != 1:
        raise ValueError(f"{name} のアーカイブ順の測定が一意ではありません")
    item = matches[0]
    measurements = item.get("measurements")
    if not isinstance(measurements, list):
        raise ValueError("計時データがありません")
    times = {part.get("algorithm"): required_int(part.get("median_ns"))
             for part in measurements if isinstance(part, dict)}
    baseline = times.get("frontier", 0)
    adaptive = times.get("frontier_adaptive", 0)
    if baseline <= 0 or adaptive <= 0:
        raise ValueError("基準と候補の計時が必要です")
    ratio = (Decimal(adaptive) * 100 / Decimal(baseline)).quantize(Decimal("0.01"))
    return PlatformResult(name, required_int(item.get("total")),
                          required_int(item.get("valid")), f"{ratio}%")


def checked_publication(run_id: str, record: dict[str, object]) -> str:
    stored = lab.read_run(run_id)
    comparable = dict(stored.record)
    comparable.pop("source_sha256", None)
    if comparable != record:
        raise ValueError("実験JSONとSQLiteの記録が一致しません")
    digest = hashlib.sha256(stored.report.encode("utf-8")).hexdigest()
    matches = [item for item in publication.list_publications(run_id)
               if item.channel == "github" and item.report_sha256 == digest]
    if len(matches) != 1:
        raise ValueError("検証済みGitHub公開記録がありません")
    if matches[0].published_sha256 != publication.verify_github_report(matches[0].url):
        raise ValueError("GitHub公開本文のハッシュが台帳と一致しません")
    return matches[0].url


def validate_status(record: dict[str, object]) -> None:
    failures = record.get("regression_failures")
    review = record.get("review")
    demand = record.get("demand")
    decision = record.get("decision")
    if record.get("publish_candidate") is not False or not isinstance(failures, list) or not failures:
        raise ValueError("候補保留と退行失敗が記録されていません")
    if not isinstance(decision, str) or "保留" not in decision:
        raise ValueError("候補保留の判断がありません")
    if not isinstance(review, str) or "未実施" not in review:
        raise ValueError("独立評価の状態が確認できません")
    if not isinstance(demand, str) or "未確認" not in demand:
        raise ValueError("需要の状態が確認できません")


def render_drafts(record: dict[str, object], url: str,
                  x_url: str | None = None, note_url: str | None = None) -> str:
    validate_status(record)
    asap = platform_result(record, "asap7")
    sky = platform_result(record, "sky130hd")
    x_post = ("EDA実測データでパレート前線候補を追試。"
              f"asap7は基準比{asap.ratio}の処理時間、sky130hdは{sky.ratio}で"
              "事前の1.1倍退行上限を超過。候補は保留。"
              "独立AI評価・採用・売上は未確認。条件とコード: " + url)
    if len(x_post) > 280:
        raise ValueError("X原稿が280文字を超えています")
    x_heading = f"## X（公開済み: {x_url}）" if x_url else "## X（未投稿）"
    note_heading = f"## note（公開済み: {note_url}）" if note_url else "## note（未投稿）"
    return "\n".join([
        "# SNS原稿と公開記録", "", x_heading, "", x_post, "", note_heading, "",
        "# EDA実測値でパレート前線候補を追試した結果", "",
        "面積と周期で設計候補を絞る処理を、公開EDA測定値で追試しました。"
        "合成データでの技術点は、実務上の採用や需要を示しません。", "",
        "## 入力と測定", "",
        "IEEE CEDA DATC Metrics4ML の ibex データを使用しました。"
        f"asap7 は全{asap.total}件中{asap.valid}件、"
        f"sky130hd は全{sky.total}件中{sky.valid}件を有効値として計算。"
        "欠損や無効値の内訳、取得元コミット、計時条件は元レポートに記録しています。", "",
        "アーカイブ順のローカル計時では、改良版の処理時間は"
        f"asap7 で基準比{asap.ratio}、sky130hd で{sky.ratio}でした。"
        "事前に決めた1.1倍の退行上限を後者が超えたため、候補を保留しました。", "",
        "## 現時点の判断", "",
        "総当たりオラクルとの結果一致は確認済みですが、独立AI評価は未実施です。"
        "この小規模なローカル計時は、EDA実運用での高速化を証明しません。"
        "採用、購入意思、売上は未確認です。次は実際の探索ワークフローで入力分布を確認します。", "",
        f"実験条件・失敗・コード: {url}", "",
    ])


def build_drafts(run_id: str, record_path: Path, output_path: Path) -> None:
    record = json.loads(record_path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("実験JSONはオブジェクトである必要があります")
    url = checked_publication(run_id, record)
    channels = {item.channel: item.url for item in publication.list_publications(run_id)}
    draft = render_drafts(record, url, channels.get("x"), channels.get("note"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(draft, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="公開済みGitHubレポートからSNS原稿を作成")
    parser.add_argument("run_id")
    parser.add_argument("record", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build_drafts(args.run_id, args.record, args.output)
    print(args.output)


if __name__ == "__main__":
    main()
