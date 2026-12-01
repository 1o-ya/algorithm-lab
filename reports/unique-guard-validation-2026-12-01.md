# 中規模の全面積ユニーク入力向け分岐の追試

基準法への早期分岐を事前固定した14条件で測定。候補コードは独立評価前のため保留。

## 方法

合成8条件は固定シード20261201。公開EDA6条件はIEEE CEDA DATC Metrics4MLのibex値。
元アーカイブSHA-256: `59fa0cccf057ba0e9929e2ccd9e26a17b3c701bf09d6f55ac3875a9fca203eeb`。元データはBSD-3-Clauseで本リポジトリには含めない。
総当たりオラクルとの一致を確認し、各方式3回ウォームアップ後、15回の中央値を採用。
各回40呼出、方式の実行順は交替。単位はマイクロ秒。

再計測: `python3 -m experiments.unique_guard_validation work/external/metrics-v212.tar.gz --replay-dir work/replay-unique`。凍結結果は上書きしない。

| 条件 | 点数 | 基準 | 旧候補 | 新候補 | 新/基準 |
| --- | ---: | ---: | ---: | ---: | ---: |
| N=500 high_dup_unsorted | 500 | 76.64 | 31.27 | 33.21 | 0.43x |
| N=500 unique_sorted | 500 | 73.32 | 54.84 | 74.78 | 1.02x |
| N=500 unique_shuffled | 500 | 77.01 | 96.20 | 87.28 | 1.13x |
| N=500 unique_reverse | 500 | 75.89 | 60.92 | 75.78 | 1.00x |
| N=2000 high_dup_unsorted | 2000 | 498.10 | 132.41 | 124.00 | 0.25x |
| N=2000 unique_sorted | 2000 | 396.33 | 217.77 | 228.60 | 0.58x |
| N=2000 unique_shuffled | 2000 | 440.91 | 446.30 | 456.87 | 1.04x |
| N=2000 unique_reverse | 2000 | 404.53 | 240.24 | 248.06 | 0.61x |
| asap7 archive_member_order | 1382 | 269.14 | 108.11 | 104.09 | 0.39x |
| asap7 area_sorted | 1382 | 315.43 | 97.56 | 97.50 | 0.31x |
| asap7 seeded_shuffle | 1382 | 275.05 | 110.34 | 106.66 | 0.39x |
| sky130hd archive_member_order | 463 | 57.74 | 81.30 | 60.58 | 1.05x |
| sky130hd area_sorted | 463 | 57.31 | 54.69 | 58.22 | 1.02x |
| sky130hd seeded_shuffle | 463 | 57.11 | 74.70 | 58.63 | 1.03x |

## 判定

1.1倍退行上限を超えたため保留: N=500 unique_shuffled

1.1倍の退行上限は事前固定。独立AI評価はnot_run。
測定環境・各方式15回の計時試料・失敗条件は実験JSONに記録。
実運用性能、需要、採用、購入意思、売上はunknown。
