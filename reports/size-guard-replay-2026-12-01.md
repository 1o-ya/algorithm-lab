# 長さ分岐の同条件再計測

初回と同じ保存済みランナーを同一マシンで再実行。別エージェントによる評価ではありません。

## 方法

合成8条件は固定シード20261201。公開EDA6条件はIEEE CEDA DATC Metrics4MLのibex値。
アーカイブSHA-256: `59fa0cccf057ba0e9929e2ccd9e26a17b3c701bf09d6f55ac3875a9fca203eeb`。元データはBSD-3-Clauseで本リポジトリには含めない。
総当たりオラクルとの一致を確認。3回ウォームアップ、15回の中央値、各回40呼出、実行順交替。単位はマイクロ秒。

再計測: `python3 -m experiments.size_guard_validation work/external/metrics-v212.tar.gz --replay-dir work/replay-size`。凍結結果は上書きしない。

| 条件 | 点数 | 基準 | 旧候補 | 長さ分岐 | 新/基準 |
| --- | ---: | ---: | ---: | ---: | ---: |
| N=500 high_dup_unsorted | 500 | 85.80 | 32.13 | 81.29 | 0.95x |
| N=500 unique_sorted | 500 | 77.44 | 53.90 | 74.00 | 0.96x |
| N=500 unique_shuffled | 500 | 77.31 | 94.74 | 73.02 | 0.94x |
| N=500 unique_reverse | 500 | 100.79 | 103.49 | 134.12 | 1.33x |
| N=2000 high_dup_unsorted | 2000 | 468.27 | 131.02 | 122.92 | 0.26x |
| N=2000 unique_sorted | 2000 | 436.08 | 234.20 | 231.11 | 0.53x |
| N=2000 unique_shuffled | 2000 | 404.64 | 420.25 | 447.01 | 1.10x |
| N=2000 unique_reverse | 2000 | 439.94 | 266.09 | 267.40 | 0.61x |
| asap7 archive_member_order | 1382 | 272.66 | 105.56 | 103.88 | 0.38x |
| asap7 area_sorted | 1382 | 270.23 | 85.81 | 84.43 | 0.31x |
| asap7 seeded_shuffle | 1382 | 285.15 | 107.74 | 119.95 | 0.42x |
| sky130hd archive_member_order | 463 | 54.24 | 70.43 | 54.49 | 1.00x |
| sky130hd area_sorted | 463 | 56.53 | 52.31 | 54.76 | 0.97x |
| sky130hd seeded_shuffle | 463 | 52.34 | 68.36 | 53.52 | 1.02x |

## 判断と限界

1.1倍退行上限を超えたため保留: N=500 unique_reverse, N=2000 unique_shuffled

N=500の重複面積では旧候補の高速化を失う。独立AI評価はnot_run。
各方式15回の計時試料は実験JSONに保存。計時環境詳細も実験JSONに保存。
実運用性能、需要、採用、購入意思、売上はunknown。

初回は14条件すべて上限内、今回は2条件で上限超過。計時の揺れがあるため候補は保留。
