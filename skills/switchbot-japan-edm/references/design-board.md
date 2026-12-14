# 生成内部设计评审稿

已有可编辑项目沿用 [项目数据](project-data.md)。没有项目时可参考 [双人群合成示例](../assets/design-example.json) 在本次工作区构造内部草稿，不要求用户填 JSON。保留原稿不变。只改一句无须建项目。

在本技能目录用 Python 3.10 或更新版本执行，输出路径必须尚不存在。

```sh
python3 scripts/design_board.py assets/design-example.json /tmp/edm-layout-demo.html --mode segment
python3 scripts/design_board.py /path/project.json /path/board-r2.html --mode series
python3 scripts/design_board.py /path/pair.json /path/subject.html --mode experiment --variable subject
```

- 模式有 single（默认）、segment、series、experiment。多篇明确选择模式。若要按指定日期预览，传带时区的 ISO 时间给 `--as-of`，标明实际模拟时间。不要为让过期优惠出现而回填过去时间。
- 首屏显示推荐件名和预览，另两组、每屏任务及素材方向通过“设计批注与备选件名”展开。可单独查看邮件或切换窄版。脚本被禁用时仍显示正文与批注。按钮展示样式，不能跳转，不能用它测试正式落地页。
- 保留六个项目集合，未使用的集合可为空。issue 的 `subject_options[0]` 为推荐。issue.design 记录 audience、question、goal、direction，以及可选 signal、previous、verify、pending、brand、logo、label、paper、accent。后两项只接受六位十六进制色值，人工核对文字反差。日期未定可以不传 period，原项目规则会记待确认。
- modules 顺序即阅读顺序。首屏 type 为 hero，标明第一处证明 type 为 proof，最后引用已有 footer_id。模块 copy 支持 kicker、headline、body、note、cta 和 points（每项 label 与 text）。字符串换行可控制断句。页脚引用的公共 copy 支持 brand、legal。消费者文字与内部批注分开。
- 模块 design 含 task、art、mobile 和按钮指向 destination。layout 可选 feature（标题在图前）、photo（图片在前）、split（左图右文）、rows（分行对比）、paper（浅底）、ink（深底）、footer。次级入口可加 secondary 为 true。image 与 logo 均为项目 JSON 目录下已核准的 PNG、JPEG 或 GIF 相对路径。图片填 alt。缺图时用 art 写待补镜头，未有图的版式不可声称已交付视觉成品。
- 图片嵌入仅为离线展示。正文支持列出已确认含税活动价。价格模块通过 offer_ids 和 product_ids 引用，必须有明确渠道和对应来源、确认的邮件与优惠日期且邮件窗口全部在优惠内。检查生成当时或模拟时点，不是动态报价。未通过的价格只在页尾提示。折扣、券、截止时间、比较数字和正文内手写金额不能由此工具证明，逐项核实后才写；未定时不写入外部文案。
- 评审板复用既有项目校验与模块快照。保留 data-issue-id、data-module-id、data-module-hash，与审稿意见一一对照。更换同名图时应记录真实文件摘要到 design.image_sha256 并更新版本，发布前另核图片字节和授权。
- 结构检查只比较已填字段。分群或系列会提醒重复首屏和首证，不能判日语是否自然。experiment 限两封，变量可填 subject、preheader 或模块 ID 加字段名如 hero.headline。检查推荐组合、顺序、素材路径和部分配置，不保证发送名单随机、图片实际相同或测试有效。
- 评审板是内部排版提案，独立于生产 Runtime。不能作为发送 HTML、AI 生成长图、真实客户端截图或批准记录。送审前看实际排版、手机换行、关键限定与页面末尾警示。含内部资料的版本仅交项目方。
