# 活跃商品的跨商品 SKU 复核

适用于 Python 3.10 以上。仅处理已授权的单店、单品牌、单币种商品变体导出。工具离线运行，不修改商品或价格。输入输出包含业务信息，限私有目录使用，勿提交到仓库。

先将 CSV 列名映射为下方示例。每行一个变体，去掉纯图片行，按同一商品补齐商品级字段。品牌、币种和商品状态由来源确认，不自行推测。每个不同商品使用唯一 handle。

```csv
brand,currency,status,handle,title,variant,sku,price
Example,USD,ACTIVE,lamp-a,Lamp,Blue,X01,10
Example,USD,ACTIVE,lamp-b,Lamp,Blue,X01,12
```

```sh
python3 -B sku_audit.py approved.csv --brand Example --currency USD
python3 -B -m unittest -v test_sku_audit
```

1. 核查 `coverage` 的导出行数、活跃行数及 `excluded` 排除项。跨品牌或跨币种时整批停止。仅 ACTIVE 参与，未核验渠道发布状态。
2. 从 `review_pairs` 按商品对复核。同两款商品涉及多个异价 SKU 时只出现一条任务。对照 `conflicts` 查各变体及原始标价。三个及以上商品共用时，按实际异价商品对分别检查。
3. `shared` 包含同价复用。SKU 按原字符串精确匹配，保留大小写与空白。商品名去首尾空格后区分大小写，同一 SKU 所有商品名一致才归入同名。十进制价格按数值比较。异价可能来自规格或套装差异，需核对来源后再作决定。

退出码 0 代表有效范围未发现异价或排除项，1 表示有异价、排除项或缺少活跃行，2 表示输入错误。文件自身无法证明完整覆盖店铺，仍须核对导出时间、分页和变体数量。
