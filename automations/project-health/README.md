# 项目状态与周更简报

在仓库根目录运行。使用 Python 3.10 及以上版本的标准库，默认仅向终端输出。无需云端凭证，不联网，不触发周更，不修改项目或自动批准业务事实。

```bash
python3 -B automations/project-health/health.py
python3 -B automations/project-health/health.py --json
python3 -B -m unittest discover -s automations/project-health -v
```

- 默认按北京时间的当天计算。只读复核历史快照时，先选定当时的仓库版本，再加 `--as-of 2026-12-14`。可用 `--root` 指定独立快照根目录。
- `--check` 遇到 P0 待办返回 1，输入缺失或格式错误返回 2。日常查看不需要此参数。不要把历史数据过期当成代码回归。
- 读取项目登记的顶层标量、项目时限与周更的脱敏 JSON 清单。沿用平面 YAML，涉及多行、复杂锚点及头部歧义时请以正式项目解析器为准。报告没有替代正式解析或审核的权限。
- 确认时间以 `state_as_of` 为准。活跃项目按当前配置判断过期，明确登记 stale 时继续列入复核。来源日期过早仅提示复核，时间未知保留未知。
- 历史与云端各自取最近登记批次。候选范围单列。最近单源成功日期是本批内一个来源的完整读取时间，不能据此认定整批成功。云端范围使用 `cloud-*.json`，排除旧手工试点。

## 连续两次真实周更如何验收

按云端周更的部署说明独立核对真实来源、授权、运行编号、加密状态保存与恢复、草稿提案。未合并提案只供预检。工具不直接认证云服务，不能自行证明回执的真实性。

把上一轮的脱敏清单保留在仓库外独立目录。位置参数指向该轮的 runs 目录，当前轮从指定工作区的 automations/gtm-sync/runs 读取。只有确实完成核查才能填写下述私有回执。此处的编号和字符串仅为格式示意，禁止提交私有回执。

```json
[
  {"run":"100","run_refs":["ref-previous"],"default_branch":true,"live_feishu":true,"coverage_checked":true,"checkpoint_uploaded":true,"draft_verified":true},
  {"run":"101","previous_run":"100","run_refs":["ref-current"],"default_branch":true,"live_feishu":true,"coverage_checked":true,"checkpoint_uploaded":true,"checkpoint_restored":true,"draft_verified":true}
]
```

`run` 是已核对的运行编号，`previous_run` 必须对应紧邻的上一次运行，有失败也保留。每轮 `run_refs` 填写全部云端清单的 run_ref。当前批次必须为增量且在时限内。重放、来源范围变化、部分成功、缺回执、上一轮失败或恢复未核验均不得算连续通过。

```bash
python3 -B automations/project-health/health.py --previous-runs "$PREVIOUS_RUNS" --receipts "$CHECKED_RECEIPTS" --json
```

即使两轮采集满足检查条件，正式项目、价格及卖点仍需独立复核。缺少最新云端证据时保留证据不足，不把旧运行当成当前状态。
