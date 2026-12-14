# 日本日销覆盖

只处理已获准的汇总值，不读取原表、不访问链接、不发通知。运行 `python3 -B scripts/sales_window.py -`，通过标准输入传入助手整理的脱敏数据。也可向命令传已获准的本地文件名。仅需简单回答时按同样口径直接判断。

```json
{"expected_through_jst":"2030-01-07","series":[{"brand":"demo","project":"newyear","sku":"A","variant":"white","bundle":"single","channel":"official","scope":"sold-units-excl-kits","rows":[{"date_jst":"2030-01-01","kind":"actual","units":5},{"date_jst":"2030-01-02","kind":"actual","units":0,"zero_verified":true},{"date_jst":"2030-01-03","kind":"formula_zero"}]}]}
```

以上是合成示例。expected_through_jst 是有依据的最近应完整报数日，按相同报表周期分次调用。不得以读取时刻或最新一笔正销量自动代替。缺截止依据、只有周合计或不是按自然日报数时不套用。每组品牌、项目、型号、变体、组合、渠道及统计范围唯一。用简短代号，不传个人或订单数据。套装计入总数时另标统计范围，不跨组相加。

已核实的当日总台数用 actual，零台还要有明确的零销量依据才填 zero_verified。预填、公式零、预测、缺值分别用 blank、formula_zero、forecast、unknown。没有有效日销的型号保留空数组。重复相同记录只计一次，同日冲突需查证后再用。脚本不能判断输入标签是否真实，不会把正数自动认作实绩。

按型号看 last_actual（含已核零日）、last_positive、缺失日、冲突日。最近七天不完整时 units_7d 为空，不作零或推算日均。退出码 0 表示所列各组七天齐全且无冲突，1 表示有缺口或冲突，2 表示输入无效。比较库存前另核可售量、时间和渠道是否对应。七日合计为零时不除以零、不写库存无限。缺数据时不推断断货、未销售或读取故障。
