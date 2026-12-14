# 素材版本与局部变更检查

只检查明确授权、无敏感信息的本地清单和其中逐一列出的普通文件，不遍历目录，不联网，不改稿，不发布。使用支持安全相对路径打开的 Linux 和 Python 3.10 以上版本。拒绝越界、隐藏文件、符号链接及多重硬链接。每个品牌、项目和候选版本分别建一份 JSON 清单，示例如下。

```json
{
  "brand":"SwitchBot",
  "project":"S30",
  "assets":[
    {"id":"offer","version":"R1","channel":"jp","share_with":["edm"],"path":"offer.txt"},
    {"id":"hero","version":"R1","channel":"edm","path":"hero.html","dependencies":["offer"],"status":"draft"}
  ]
}
```

从仓库根目录执行。清单、基线、候选输出放在独立私有目录中，输出可能包含相对路径。保存新文件前确认已获授权，并使用全新文件名保留原版本。

```bash
python3 -B -m unittest discover -s automations/asset-ledger -v
python3 -B automations/asset-ledger/ledger.py "$ASSETS" "$MANIFEST"
python3 -B automations/asset-ledger/ledger.py "$ASSETS" "$CANDIDATE" --previous "$BASELINE" --only offer
```

1. 首次输出即基线。将输出 JSON 与原素材、清单一同留存在受控版本库中。程序不复制或恢复原件。
2. 涉及两条并行候选线时分别和同一基线对比。在第二条命令增加 `--parallel "$OTHER_SNAPSHOT"` 传入另一候选的完整输出。两边同时发生变化且 digest 不同会报 parallel_conflict，先由人决定采用哪条。清单内同一编号的多版本将被拒绝。
3. changed 表示直接变化，impacted 表示文件未动但依赖指纹改变。only 仅允许指定编号直接变化。removed 列出旧清单中的缺项，duplicates 提示同内容的不同编号。跨渠道使用必须从原素材显式列出 share_with。该声明仅辅助核查，不能取代使用授权。
4. 找回指定版本时，在独立授权目录中取出对应备份，带原清单与原基线重跑。content_matches_baseline 仅说明内容与依赖相符，审批变化另看 review_changes。没有原件备份时，指纹无法还原文件。
5. 状态可填 draft、review、accepted。只有人工已明确确认精确版本，才在该清单的 review_digest 填入对应 digest 并标 accepted。仅记录受信任输入，不能认证审批人。版本、内容或依赖变化使原确认失效，日期不参与选择。程序始终禁止发布。
6. 返回码 0 表示完成，1 表示存在需要处理的问题，2 表示路径、格式、身份或依赖冲突。任何异常均暂停使用新基线。
