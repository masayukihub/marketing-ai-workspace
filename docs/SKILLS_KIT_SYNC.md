# 公开发行包的安全增量同步

这是维护者的一次性配置、可重复执行的单向移植流程，不是文件夹镜像。公司工作区的内容不会自动成为公开发行内容；仓库当前可见性也不代表素材已获得再分发授权。

## 边界

`已提交 main → 元数据变化发现 → 新写的通用候选 → 隐私/版权人工审核 → kit 审查分支 → 测试 → PR → 人工发布`

- `scripts/sync_skills_kit.py` 只读取 Git 中指定提交的对象标识和路径来发现变化，不读取/导出上游正文，不复制 Git 历史。
- 实际写入仅来自维护者单独编写的通用候选；不做自动替换品牌名式“脱敏”。原始项目、Product Truth、价格、Claim、批准记录、素材、来源正文、客户/创作者信息不能成为候选。
- 所有真实源目标映射、内部关键词、状态游标、差异、候选和审批回执保存在 `private/skills-kit-sync/`，必须被 Git ignore。不可上传 Actions artifact、日志或 PR。
- 不用 `sync_codex_skill_mirror.py` 做发行同步：Global Mirror 的运行环境完整性目标与公开发行的信息最小化目标不同。
- 脚本不联网、不安装依赖、不执行候选代码、不建分支、不提交、不推送、不建 PR、不改仓库可见性、不发布。`origin/main` 是本地上次 fetch 的快照，必须先显式 fetch。
- 首次 baseline 表示“从这里观察”，不代表两个仓库实现相同、不代表上游已全部移植。映射变更必须审核并另建 baseline，旧游标不覆盖。

## 初次配置

1. 在维护者工作区建立已忽略的 `private/skills-kit-sync/`，按 `config/skills-kit-sync.example.json` 新写本机配置。示例仅为合成样本，不能直接用来扫描真实仓库。
2. 每个组件指定准确 `watch` 源路径和最小 `destinations` 目标路径；真实映射不提交 Git。新增源组件不会自动加入发行范围。
3. 在本机完善公司名、未公开型号、内部别名、项目名等 `privacy.deny_terms` 和必要正则。审核公开文档主机白名单；设 `privacy.reviewed: true` 只表示规则已审，不代表每次候选已获批。
4. 使用独立、clean、与刚 fetch 的 `origin/main` 相同的 kit checkout。安装文件和运行日志必须仍处于 ignore 范围。

以下命令从维护者工作区根目录执行。`KIT_CHECKOUT` 是自己设置的目标目录，不提交其具体值。

```sh
git fetch origin main
git -C "$KIT_CHECKOUT" fetch origin main
python3 scripts/sync_skills_kit.py baseline --source . \
  --config private/skills-kit-sync/config.json \
  --output private/skills-kit-sync/baseline-initial.json
```

## 每次上游更新

```sh
python3 scripts/sync_skills_kit.py scan --source . \
  --config private/skills-kit-sync/config.json \
  --baseline private/skills-kit-sync/baseline-initial.json \
  --output private/skills-kit-sync/scan-001.json
```

报告逐个记录增加/变化/删除；不会推进游标。源工作树即使有业务草稿，也只比较已提交 ref。CI 在 Skill 更新时运行同步器安全回归并提示维护者检查，不使用私有映射、不跨仓库推送。

检查源改动的意图和依赖，在 `private/skills-kit-sync/candidates-001/` 编写通用候选。只能放文本与合成测试；路径是发行仓库相对路径。禁止把原上游目录复制过来再删敏感文件。

```sh
python3 scripts/sync_skills_kit.py prepare --source . \
  --config private/skills-kit-sync/config.json --target "$KIT_CHECKOUT" \
  --report private/skills-kit-sync/scan-001.json \
  --candidates private/skills-kit-sync/candidates-001 \
  --output private/skills-kit-sync/review-001
```

输出 `plan.json`、`preview.patch` 和空白 `approval-template.json`，不改目标。审核：功能是否独立、品牌/产品/内部信息是否完全剥离、授权是否可再分发、测试是否只用合成数据。正则扫描不是版权或语义保密证明。

完成真实人工审核后，维护者另存回执，填写 `decision: APPROVE`、具名 `reviewer`、`privacy_reviewed: true`、`rights_reviewed: true`，保留对应 `plan_sha256`。代理不得自行填写或伪造这些人工作出的判断。

```sh
git -C "$KIT_CHECKOUT" switch -c review/generic-port-001
python3 scripts/sync_skills_kit.py apply --dry-run --source . \
  --config private/skills-kit-sync/config.json --target "$KIT_CHECKOUT" \
  --report private/skills-kit-sync/scan-001.json \
  --candidates private/skills-kit-sync/candidates-001 \
  --plan private/skills-kit-sync/review-001/plan.json \
  --output private/skills-kit-sync/dry-run-001
```

实际应用时去掉 `--dry-run`，加 `--approval private/skills-kit-sync/approval-001.json`，`--output` 改为未存在的 JSON 回执文件。仍只写审查分支的工作树。main/master/detached HEAD 均禁止应用。

任一源提交、配置、目标提交、目标已有字节、候选字节变化都会要求重新生成审核包。不能沿用过期签字。失败关闭；不得跳过扫描或扩大路径白名单来使真实业务资料通过。

## 发行验证及游标

- 目标需要已有 `distribution/manifest.json`，必须为 exact-file allowlist，不复制历史；tracked 文件集合和每个 hash 必须一致。
- 应用只更新原 manifest 内已审核文件和本次获准新增文件的 SHA-256。不会遍历目标文件夹重建发行清单，避免把被忽略日志/安装内容引入发行。
- 目标全部发行文本都会重扫。二进制资产和新工作流、Secret、项目目录、真实素材移植不属于此工具的范围。
- 应用后按 kit 的 `AGENTS.md`、`docs/RELEASING.md` 跑全部测试、demo、安装校验、发行构建和脱敏检查，再审查 PR。新逻辑未经过目标端测试不得报告为 kit 已升级。
- 完成本次源变化评估后，用具名回执和 `acknowledge` 创建**新文件**作为下次 baseline；不会覆盖原游标。`REVIEW_COMPLETED` 可以包含暂不移植的决定，不证明代码已合并或发布。

回执格式：`decision` 为 `NO_PORT_NEEDED` 或 `REVIEW_COMPLETED`，另含 `reviewer`、`reason`、与 scan 一致的 `report_sha256`。reason 写清已移植/延期/不适用；延期事项应保留在本机待办，不能因游标推进就遗失。

```sh
python3 scripts/sync_skills_kit.py acknowledge --source . \
  --config private/skills-kit-sync/config.json \
  --report private/skills-kit-sync/scan-001.json \
  --approval private/skills-kit-sync/discovery-decision-001.json \
  --output private/skills-kit-sync/baseline-reviewed-001.json
```

## 仍需人工判断

扫描无法证明没有未列出的内部代号、改写后的商业秘密、编码/混淆的 Secret 或未授权第三方作品。通用代码仍需代码审查；不能因为文件是文本就认为安全。具名人工作出的再分发许可与测试通过是两个不同门槛。本机制没有把公司原仓库历史做全面泄漏审计，也不会自动清理或改变其可见性。
