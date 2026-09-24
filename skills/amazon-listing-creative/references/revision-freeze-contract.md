# Revision Freeze Contract

目的：用户说“只改这几张”时，真正锁定未提及内容。

## Freeze Packet

```yaml
base_version:
editable_assets: []
locked_assets: []
global_locked:
  product_geometry: true
  unmentioned_copy: true
  visual_dna: true
  product_scale: true
  approved_claims: true
  page_structure: true
dependency_checks: []
```

## Execution

只允许修改 editable assets 和因依赖关系明确需要同步的元素。不得借局部修改重新设计整套页面。

## Final Diff

必须输出：
- `Changed`
- `Unchanged`
- `Unexpected Drift`

任何 locked asset 的文件、文案、产品形态、构图或视觉 DNA 未经授权发生变化，都必须列入 `Unexpected Drift` 并判定本轮 FAIL。
