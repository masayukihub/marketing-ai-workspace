# 可选的本地交互检查

要求已装好 Python Playwright 及配套 Chromium。工具不会下载依赖。仅使用确认可信、脱敏、单文件、自包含的商品展示页。内嵌样式及脚本，图片使用 data URI。请先移除支付、购买、发布、网络调用、表单和第三方脚本。建议在隔离的离线环境运行，不能用于执行来路不明的 HTML。

```sh
python3 -B dynamic_check.py demo.html options.json
python3 -B -m unittest -v test_dynamic_check
```

页面约定见 `test_dynamic_check.py` 中的完整合成示例。

- 在 `nav` 内标记一个可见的 `a[data-qa-nav]`，其 href 为本页片段，如 `#item`。程序只设置页面片段并验证有布局的目标元素，不点击任何链接或按钮。
- 使用 `select[data-qa-option]`，切换规格时更新 `[data-qa-variant]` 的值或文本，以及 `img[data-qa-image]` 的 alt 和内嵌图片。至少两种规格 ID 不同，且主图需实际变化。
- `options.json` 的键为选择项 value，例如 `{"red":{"id":"1","alt":"red"},"blue":{"id":"2","alt":"blue"}}`。

1440 与 390 像素视口分别检查导航、规格切换、ID、图片加载与可见性，以及横向溢出。上下文离线，拦截请求，禁用 Service Worker。退出码 0 表示两种宽度均通过，1 表示存在失败，2 表示缺环境或输入错误。测试报告中的 skipped 不计为通过。此检查不验证线上页面、跨页跳转、真实色差、交易或库存。
