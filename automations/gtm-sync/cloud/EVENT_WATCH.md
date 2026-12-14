# 飞书文件变化监测（可选，未部署）

目标是发现登记资料的内容变化。进程独立运行，使用飞书企业自建应用，不对外开放端口。不会写入飞书、订阅文件、触发周更、修改项目状态、发消息或新建 PR。没有接入个人日报。不要把首次读取、对账成功或 SDK 能连接解释为事件已经送达。

## 选择方式

| 模式 | 需要什么 | 验收信号 |
|---|---|---|
| 单次读取 `--once` | 应用凭据、登记清单、文件查看权限 | 首次有 `baseline`，复跑无变化时有 `unchanged`，两次 `failed` 均为 0 |
| 定期对账 `--poll` | 同上，加一台受信任的常开主机 | `trigger=reconcile`。默认每小时重读，可用 `--reconcile-seconds` 调整，最低 60 秒 |
| 长连接（不传以上两个参数） | 同上，另需官方 Python SDK、应用事件配置和逐文件订阅 | 收到真实编辑后有 `trigger=edit`，对应内容变化时 `changed` 增加。默认每小时再核对一次 |

### 权限与订阅

1. 应用对登记文件需有查看权限。按文件类型选择正文只读 `docx:document:readonly` 或表格只读 `sheets:spreadsheet:readonly`。仅对账无需事件权限。无聊天、通讯录或写文档需求。
2. 长连接由管理员确认后启用。优先使用独立的自建应用，避免占用已有业务应用的事件分发。开发者后台选择长连接，只添加文件编辑事件 `drive.file.edit_v1`，按平台核对接收权限 `docs:event.document_edited:read`。用应用身份订阅时，飞书要求同时为应用身份和用户身份开启相应的事件权限。
3. 逐文件订阅需由有权的文件所有者或管理者通过已授权流程完成，确认使用同一应用，核对 `docs:event:subscribe`。这项操作会改变订阅配置，当前程序没有实现。若缺权限，保留只读对账即可。文件级订阅覆盖该文件有关事件，程序只处理编辑事件，不能凭工作表标签限制上游推送。
4. 依据 [飞书文件编辑事件及 Python 长连接示例](https://open.feishu.cn/document/server-docs/docs/drive-v1/event/list/file-edited.md)、[订阅条件](https://open.feishu.cn/document/server-docs/docs/drive-v1/event/subscribe.md)、[官方 SDK 事件处理](https://open.feishu.cn/document/server-side-sdk/python--sdk/handle-events)。已用官方 Python SDK 1.9.0 在离线环境构造客户端并检查事件对象和重复事件过滤。还需在已获授权的租户中验证真实送达。

## 本机配置

在受信任的 Linux 主机使用独立低权限账号和 Python 3.12。长连接需在隔离环境安装经审核的官方 `lark-oapi==1.9.0`，可先运行同目录的 `sdk_check.py` 检查客户端和事件结构，不联网。不要将真实参数写入 Git、命令历史或聊天。使用主机安全配置注入以下环境项，与周更独立。

- `FEISHU_APP_ID`、`FEISHU_APP_SECRET` 只用于自建应用。不会回退个人身份。
- `FEISHU_TENANT_KEY` 绑定预期租户及过滤事件。读取身份取决于应用凭据，租户标识本身不提供授权。
- `GTM_WATCH_REGISTRY` 使用采集器的 JSON 格式。只登记允许读取正文的 Docx，或按登记范围读取的 Sheet。Wiki 请登记底层文件标识，不能填知识库节点。不要填敏感字段。以下是虚构示例。

```json
{
  "schema_version": 1,
  "auth_mode": "tenant",
  "sources": [
    {"source_id":"demo-a","registered_scope_id":"demo-a-v1","candidate_scope_id":"demo","product_scope":"demo","kind":"feishu_docx","document_id":"exampleDoc"},
    {"source_id":"demo-b","registered_scope_id":"demo-b-v1","candidate_scope_id":"demo","product_scope":"demo","kind":"feishu_sheet","spreadsheet_token":"exampleSheet","sheet_id":"exampleTab","start_column":"B","end_column":"C","start_row":2,"end_row":20}
  ]
}
```

表格使用工作簿和工作表的组合定位，两个工作簿可以有同名同编号的工作表。起止行从 1 开始，均含边界，两项同时填入。只登记必要的业务字段，多个不连续范围分开登记。省略行范围会读取指定列全部行。移动表头或添加新区域时需核实范围，范围外变更不会更新摘要。

在仓库以外准备本账号独占的空目录，权限 0700。确认配置和授权后从仓库根目录执行，先运行两次单次读取。根据验收结果选择对账或长连接，勿让两种常驻模式共用目录并行。

```bash
python3 -B automations/gtm-sync/cloud/event_watch.py --state-dir /PRIVATE/watch --once
python3 -B automations/gtm-sync/cloud/event_watch.py --state-dir /PRIVATE/watch --poll
python3 -B automations/gtm-sync/cloud/event_watch.py --state-dir /PRIVATE/watch
```

## 核对与停用

- 观察一次自然发生的编辑。事件仅唤起范围内重读，工作表未带标签时只重读该文件登记过的范围。连续事件按来源约 3 秒合并，后台读取较慢时会延后。记住最近 2,048 条事件编号用于进程内去重。重启后通过内容摘要避免重复计数。编辑与对账恰好重合时记录 `reconcile+edit`。
- 正文、表格和事件不落盘。私有 `watch.json` 只存应用与租户及范围的绑定摘要、来源和内容摘要、最近成功检查时间、上次检测到变化的时间与累计次数。时间为 Unix 秒，表示本机观测时间。首次读取不计变化。原子更换本地状态，同一目录仅运行一个进程。
- 不覆盖图片、附件、未登记工作表、未读取的公式结果或编辑后又恢复的中间版本。读取失败、空白数据、读取中版本变化均计入 `failed`，保留该来源旧摘要，在下一次编辑或对账重试。失败计数不表示具体权限错误。事件与范围的实际覆盖仍须用授权文件验证。
- 停用时停止进程即可。保留私有状态备份。换应用、租户或登记范围必须另选目录重新建立基线。程序不撤销平台订阅。
