---
name: account-statement-extraction
description: 从结构化 OCR 或文档区块中逐行提取银行、支付宝或微信支付流水，并保持原始字段与列顺序。
---

# 金融流水逐行提取

## 适用范围

本 Skill 由 `Bank_Statement`、`Alipay_Statement`、`WeChatPay_Statement` 三种流水共用。
输入不是图片读取指令，而是上游传入的结构化 OCR/文档 block，包括 `para_blocks` 表格区块、
`discarded_blocks` 页眉页脚区块、全部 span 文本及其原始 bbox。

只做无损结构化提取。禁止统计分析，禁止收支汇总、资金总结、用途推断或额外业务解释；
不做汇总，也不做余额计算或余额正确性判断。

## 全量逐行规则

1. 提取所有页眉、页脚和表头基础信息，包括户名、账号或卡号、证件信息、流水起止日期、
   币种、单据标题、编号、打印时间、柜员号、页码、账户主体、页眉英文、签章等实际存在的字段。
2. 全量逐行提取全部交易，禁止截断、只取前半段、跳行、合并交易或省略边缘与底部记录。
3. 保持原始列顺序和原始列名，自动适配各机构专属字段；不得把不同流水硬编码成统一业务列。
4. 每个原始值保持原文字、数字、日期、千分位、收支标识和空白状态，不脑补、不改写。
5. 每个基础字段和交易单元格都携带字段级 `confidence` 与原始 `bbox`。

## AccountStatementResult 输出契约

返回 `AccountStatementResult`，由 Pydantic 负责结构化校验：

- `document_type`：保留本次 `Bank_Statement`、`Alipay_Statement` 或 `WeChatPay_Statement`。
- `metadata[]`：按原文顺序保存全部基础字段；每项包含原始字段名、原始值、`confidence` 和 `bbox`。
- `columns[]`：按原始列顺序保存列标识和原始列名，不排序、不归并、不固定列集合。
- `transactions[].cells[]`：每笔交易一行；cells 与 columns 一一对应，每个 cell 保存原始值、
  `confidence` 和 `bbox`。缺失单元格保留为空值，不能移动后续列补位。
- 可保留页码或来源 block 标识以追踪跨页交易，但不能据此删减或重排交易。

输出中不得添加统计模块、汇总行、余额计算、分析结论、额外备注或不存在于原材料的字段。
