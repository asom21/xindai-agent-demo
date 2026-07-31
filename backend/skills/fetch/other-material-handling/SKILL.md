---
name: other-material-handling
description: 处理 Run1 已识别为 other 的综合材料或确实无法归类材料，并输出受控标签、摘要和原文分段。
---

# other 材料处理

## 前置条件与边界

仅处理 `Run1` 已判定 `document_type=other` 的综合授信、尽调、企业介绍、资料汇编或确实
无法归类材料。已识别但尚未配置业务 Skill 的发票、证照、票据不得降级为 other；
这类材料应保留 Run1 的原始 MaterialType，由上层明确报告能力未配置。

## OtherMaterialResult 输出契约

返回 `OtherMaterialResult`：

- `tags` 只能从 `主体与股权信息`、`治理与人员信息`、`经营与产品信息`、
  `合作与资信信息`、`财务信息` 中选择，且必须有实质原文依据。
- `summary` 是可公开的简短材料概述，不包含思维链，不虚构结论。
- `sections` 按原文顺序保留标题、段落或结构化 block；不删减关键事实，不把不同章节合并成结论。
- 无法识别的局部内容应明确保留为空或低置信度，不得伪造内容。

本 Skill 不执行发票、证照、票据或财务报表的专属抽取，也不把缺少下游 Skill 当作 other 的理由。
