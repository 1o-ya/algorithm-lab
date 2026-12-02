# Algorithm Lab

技術課題を選び、実装・比較し、仮説と結果をSQLiteに蓄積する実験基盤です。実験本体はPython 3.10+、外部依存なし。X公式APIへの単発投稿だけ `tweepy` と `python-dotenv` を別途使用します。

## 公開状態

このリポジトリは実験手順・コード・成功と失敗の記録を公開する研究ログです。`public/` に出力した旧候補は現在保留中で、GitHub公開物には含めません。独自コードの再利用ライセンスは未選択です。販売、採用、量産設計での性能は確認されていません。

## 操作

- `python3 lab.py list` で実験のIDと点数を確認
- `python3 lab.py report RUN_ID` で日本語レポートを表示
- `python3 lab.py pilot` で初回のEDA実験を再実行
- `python3 lab.py ingest record.json --source candidate.py` で新規実験を登録。保留や失敗は `--source` を省略可
- `python3 lab.py export RUN_ID` で公開候補を `public/RUN_ID/` に出力
- `python3 -m unittest discover -s tests -v` で公開候補ゲートとデータ抽出を検証
- `python3 scripts/export_public.py /path/to/clean-checkout` で許可した研究ファイルだけを公開用Gitにコピー
- `python3 publication.py list [RUN_ID]` で実際に公開したURLを確認
- `python3 -m scripts.build_social_drafts 62f941c9266e4f3aad1b94daa6533c4e experiments/metrics4ml_validation.json draft.md` で、この追試の未投稿原稿を生成
- `python3 -m scripts.publish_x --help` で公式X APIの単発投稿条件を確認。必要な追加パッケージは `requirements-x.txt` に固定。実行前にアカウントの上限・残高・自動補充を開発者画面で再確認

登録JSONには topic、demand、hypothesis、development、attempts、review、limitations、decision、score を含めます。score は0〜100の整数または未採点ならnull。需要の根拠はURLと観測内容、試行は方式別の実測と判断を記録してください。点数は技術評価です。採用や課金の可能性は記録に根拠を添えます。

SQLiteの各行には実行日時、報告書、構造化データ、候補コードとそのSHA-256が残ります。`export` は `publish_candidate: true` の明示、75点以上、保存点数・コードハッシュの一致、後続実験による保留がないことを確認します。出力はローカルの公開準備用であり、外部公開ではありません。著作物の出所・ライセンス、独立評価、公開先を別途確認してください。SQLite本体は内部用です。
公開用Gitには内部DBを含めません。クローン上で `python3 lab.py pilot` を実行すると、独立したローカルDBを作成できます。実際の公開URLは内部DBで `python3 publication.py record RUN_ID github|x|note HTTPS_URL` と記録します。
原稿生成は内部SQLiteの実験記録とGitHub公開記録が一致する場合だけ実行します。公開用Gitのクローンには内部SQLiteがないため、原稿生成は内部作業環境で行ってください。
GitHubへの記録は、公開レポート本文と内部の同名レポートが完全一致した場合だけ受け付け、公開本文のSHA-256も台帳に保存します。SNS原稿を生成する際も公開本文を再確認します。

## 2026-12-02のCSV受託テンプレート

[既存の1件9,800円の個別制作募集](https://note.com/ai_izon/n/n8935eddf13d8)に使う、[単一ファイルの列変換テンプレート](experiments/csv_guard.py)を追加しました。列名と順序は埋込契約に明記し、欠損・重複・余剰列や行幅違いは出力前に停止します。[事前登録](experiments/csv_guard_001_preregistered_2026-12-02.json)、[実験記録](experiments/csv_guard_001_result_2026-12-02.json)、[検証レポート](reports/csv-guard-001-2026-12-02.md)を参照してください。独立レビューで見つかった長いセルの誤拒否を修正後、Python 3.12のCSV専用11テストとPython 3.13の全61テストが通過しました。[note要約](https://note.com/ai_izon/n/n98eaa6d124db)も公開しています。

汎用商品の独立した事業性評価は52/100で、60点基準を満たさないため見送りです。受注・購入・売上は未確認で、合成CSV以外の適合性も未確認です。実顧客のCSVと検証記録は公開しません。表計算ソフトでの数式実行リスクを無害化するコードではありません。

## 2026-12-01の実測値追試

IEEE CEDA DATC の [Metrics4ML](https://github.com/ieee-ceda-datc/datc-rdf-Metrics4ML) にある ibex の実験値で、合成入力の候補を追試しました。元データは BSD-3-Clause。使用したアーカイブはコミット `86a603b558d5aeb4ce80788aadd5fc5723ad81f4` と SHA-256 `59fa0cccf057ba0e9929e2ccd9e26a17b3c701bf09d6f55ac3875a9fca203eeb` に固定しています。元データ本体はこのコードの配布物に含めません。

```sh
mkdir -p work/external
curl --fail --location --output work/external/metrics-v212.tar.gz "https://raw.githubusercontent.com/ieee-ceda-datc/datc-rdf-Metrics4ML/86a603b558d5aeb4ce80788aadd5fc5723ad81f4/experiments/asap7_sky130hd__ibex_core__util_versus_place_density_v2.1.2/metrics/metrics.tar.gz"
python3 -m experiments.metrics4ml_validation work/external/metrics-v212.tar.gz
```

抽出する値は `finish.design__instance__area` と `globalroute.timing__clock__period`。無効値を理由別に数え、プラットフォーム別に比較します。アーカイブ順は実運用での入力順を示さないため、面積順と固定シードのシャッフルも測ります。この追試では sky130hd の未整列入力で事前の1.1倍退行上限を超え、候補 `8716ac3590894a92ac74c1ab9d711321` を保留にしました。記録 `62f941c9266e4f3aad1b94daa6533c4e` に測定値と判定を残しています。独立AI評価、市場需要、採用、収益は未確認です。
要点と計時表は `reports/eda-validation-2026-12-01.md` にあります。
追加の独立評価は `reports/independent-eval-2026-12-01.md` にあります。2,515件の正確性一致と中規模の未整列入力での1.25倍の退行が報告され、候補は引き続き保留です。元の独立評価スクリプトは保存されていないため、この数値の厳密な再実行は現在できません。
この追試の要約は [noteの記事](https://note.com/ai_izon/n/nedea0e0f829f) にも公開しています。

## 2026-12-01の追加改善

退行条件を改善するため、評価方法と1.1倍の上限を実装前に固定しました。最初の[面積サンプル分岐](reports/unique-guard-validation-2026-12-01.md)は `N=500 unique_shuffled` で基準比1.13倍となり保留。次の[長さ分岐](reports/size-guard-validation-2026-12-01.md)は初回14条件で上限内でしたが、[同条件の再計測](reports/size-guard-replay-2026-12-01.md)では2条件で上限超過となりました。また `N=500 high_dup_unsorted` で旧候補の速度改善を失います。全計時試料をJSONに残し、再計測可能なスクリプトも公開します。長さ分岐は退行の再発と独立AI評価未実施のため保留です。実運用の性能と需要も未確認です。
この追加改善の顛末は [noteの記事](https://note.com/ai_izon/n/nb20b1f408e0b) にも公開しています。
12月2日の[対計時診断](reports/timing-diagnostic-2026-12-01.md)では、退行が出た合成2条件を3プロセスで測り、対の壁時計比中央値は1.0015〜1.0206倍でした。直前の上限超過はこの診断では再現せず、原因は未特定です。候補の保留は解除していません。[noteの追記記事](https://note.com/ai_izon/n/n97697ae1a3d7)と[Xの投稿](https://x.com/llm_izon/status/2127893888564371673)にも要点を公開しました。

## 実験方針の更新

性能改善では、改善対象の入力に加えて、性能が悪化しやすい入力を事前に選ぶ。
各入力で基準実装・現行候補・新候補を同じ条件で測定し、実行順を交替する。
総合点を満たしても、事前に決めた性能退行の上限を超えた候補は保留し、
登録JSONに publish_candidate を false と記録する。
次回は計時差の外部要因と実ワークフローの入力分布を確認する。既知データに合わせて1.1倍の上限を書き換えない。

公開と投稿の判定は `PUBLICATION_POLICY.md` に記載する。
