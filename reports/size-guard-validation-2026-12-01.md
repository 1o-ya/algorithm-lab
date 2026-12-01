# 長さ分岐によるパレート前線候補の追試

N<=1024を基準法に戻す分岐を事前固定した14条件で測定。

## 方法

合成8条件は固定シード20261201。公開EDA6条件はIEEE CEDA DATC Metrics4MLのibex値。
アーカイブSHA-256: `59fa0cccf057ba0e9929e2ccd9e26a17b3c701bf09d6f55ac3875a9fca203eeb`。元データはBSD-3-Clauseで本リポジトリには含めない。
総当たりオラクルとの一致を確認。3回ウォームアップ、15回の中央値、各回40呼出、実行順交替。単位はマイクロ秒。

再計測: `python3 -m experiments.size_guard_validation work/external/metrics-v212.tar.gz --replay-dir work/replay-size`。凍結結果は上書きしない。

| 条件 | 点数 | 基準 | 旧候補 | 長さ分岐 | 新/基準 |
| --- | ---: | ---: | ---: | ---: | ---: |
| N=500 high_dup_unsorted | 500 | 76.26 | 30.07 | 74.93 | 0.98x |
| N=500 unique_sorted | 500 | 72.84 | 54.77 | 72.72 | 1.00x |
| N=500 unique_shuffled | 500 | 73.78 | 83.58 | 70.78 | 0.96x |
| N=500 unique_reverse | 500 | 68.41 | 56.46 | 68.66 | 1.00x |
| N=2000 high_dup_unsorted | 2000 | 394.01 | 110.35 | 113.80 | 0.29x |
| N=2000 unique_sorted | 2000 | 433.80 | 232.92 | 231.75 | 0.53x |
| N=2000 unique_shuffled | 2000 | 481.33 | 474.31 | 498.88 | 1.04x |
| N=2000 unique_reverse | 2000 | 390.63 | 242.14 | 246.80 | 0.63x |
| asap7 archive_member_order | 1382 | 325.78 | 107.73 | 109.45 | 0.34x |
| asap7 area_sorted | 1382 | 316.87 | 99.47 | 97.51 | 0.31x |
| asap7 seeded_shuffle | 1382 | 305.86 | 112.53 | 110.50 | 0.36x |
| sky130hd archive_member_order | 463 | 55.72 | 73.19 | 56.60 | 1.02x |
| sky130hd area_sorted | 463 | 58.60 | 54.25 | 57.25 | 0.98x |
| sky130hd seeded_shuffle | 463 | 56.21 | 74.68 | 56.01 | 1.00x |

## 判断と限界

事前14条件で退行上限を満たしたが、独立評価前のため再利用候補は保留。

N=500の重複面積では旧候補の高速化を失う。独立AI評価はnot_run。
各方式15回の計時試料は実験JSONに保存。計時環境の詳細は初回記録に保存されていない。
実運用性能、需要、採用、購入意思、売上はunknown。
