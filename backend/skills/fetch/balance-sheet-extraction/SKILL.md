---
name: balance-sheet-extraction
description: 从结构化财务报表区块中完整提取资产负债表多年度科目，并保留固定行次、同义词、坐标与勾稽语义。
---

# 资产负债表提取

## 输入与完整性

输入为财务报表结构化 block，包含全部文本、表格行列、单元格 bbox 和页面上下文。必须按
年度完整提取，不能只提取部分行。科目优先按原文精确匹配，再使用下表同义词归一到唯一
`field_id`；保留原始金额精度、负号和坐标。

基础信息固定包含报表名称 `report_name`、编制单位 `prepare_company`、期初日期
`report_begin_date`、截止日期 `report_end_date`、金额单位 `amount_unit`。未识别文本保留为
null 并降低置信度，不写“未识别”冒充原值。

## 全量固定科目表

`section`、`calculation_role` 和 `sign` 是后续 Python 勾稽的声明式依据。标题行 value=null；
deduction 行只声明扣减语义，不能擅自改写原表数值符号。

| 固定行次 | 标准中文科目名 | 唯一英文Key | 全量同义词 | section | calculation_role | sign |
| --- | --- | --- | --- | --- | --- | --- |
| 0001 | 流动资产： | Current_Assets_Header | 流动资产合计表头、流动资产大类 | assets.current | header | none |
| 0002 | 货币资金 | Monetary_Funds | 现金资金、货币现款 | assets.current | detail | add |
| 0003 | 交易性金融资产 | Trading_Financial_Assets | 交易金融资产、短期交易金融资产 | assets.current | detail | add |
| 0004 | 应收票据 | Notes_Receivable | 应收票据、商业应收票据 | assets.current | detail | add |
| 0005 | 应收账款 | Accounts_Receivable | 应收货款、销货应收款 | assets.current | detail | add |
| 0006 | 预付款项 | Prepayments | 预付账款、预付货款 | assets.current | detail | add |
| 0007 | 应收利息 | Interest_Receivable | 应收存款利息 | assets.current | detail | add |
| 0008 | 应收股利 | Dividends_Receivable | 应收股息 | assets.current | detail | add |
| 0009 | 其他应收款 | Other_Receivables | 其他应收款项、往来应收款 | assets.current | detail | add |
| 0010 | 存货 | Inventory | 库存商品、存货物资、企业库存 | assets.current.inventory | detail | add |
| 0011 | 减：存货跌价准备 | Inventory_Depreciation_Reserve | 存货减值准备、存货跌价准备金 | assets.current.inventory | deduction | subtract |
| 0012 | 存货净额 | Net_Inventory | 存货账面价值、扣除跌价后存货 | assets.current.inventory | derived | as_reported |
| 0013 | 待处理流动资产损益 | Unsettled_Current_Asset_Loss_Profit | 待处理流动资产损溢、流动资产待处理损益 | assets.current | detail | as_reported |
| 0014 | 一年内到期的非流动资产 | Current_Matured_Noncurrent_Assets | 一年内到期非流动资 | assets.current | detail | add |
| 0015 | 其他流动资产 | Other_Current_Assets | 其余流动资产 | assets.current | detail | add |
| 0016 | 短期投资 | Short_Term_Investment | 短期对外投资 | assets.current | detail | add |
| 0017 | 【流动资产合计】 | Total_Current_Assets | 流动资产总计、流动资合计 | assets.current | subtotal | as_reported |
| 0018 | 非流动资产： | Noncurrent_Assets_Header | 非流动资产大类、长期资产表头 | assets.noncurrent | header | none |
| 0019 | 可供出售金融资产 | Available_Sale_Financial_Assets | 可供出售金融资 | assets.noncurrent | detail | add |
| 0020 | 长期投资 | Long_Term_Investment | 长期对外投资、长期股权投资 | assets.noncurrent | detail | add |
| 0021 | 持有至到期投资 | Held_Maturity_Investment | 持有到期投资 | assets.noncurrent | detail | add |
| 0022 | 长期应收款 | Long_Receivables | 长期应收款项 | assets.noncurrent | detail | add |
| 0023 | 投资性房地产 | Investment_Real_Estate | 投资房产地产 | assets.noncurrent | detail | add |
| 0024 | 固定资产原值 | Original_Fixed_Assets | 固定资产原价、初始固定资产原值 | assets.noncurrent.fixed | detail | add |
| 0025 | 减：累计折旧 | Accumulated_Depreciation | 固定资产累计折旧、累计折旧费 | assets.noncurrent.fixed | deduction | subtract |
| 0026 | 固定资产净值 | Net_Fixed_Assets | 固定资产账面价值、固定资产净额 | assets.noncurrent.fixed | derived | as_reported |
| 0027 | 在建工程 | Construction_In_Progress | 在建工程项目、工程在建 | assets.noncurrent | detail | add |
| 0028 | 工程物资 | Engineering_Materials | 基建材料、工程材料物资 | assets.noncurrent | detail | add |
| 0029 | 固定资产清理 | Fixed_Assets_Cleanup | 固资清理、固定资产处置 | assets.noncurrent | detail | as_reported |
| 0030 | 待处理固定资产损益 | Unsettled_Noncurrent_Asset_Loss_Profit | 待处理固定资产损溢、固资待处理损益 | assets.noncurrent | detail | as_reported |
| 0031 | 无形资产 | Intangible_Assets | 无形资、企业无形资产 | assets.noncurrent | detail | add |
| 0032 | 开发支出 | Development_Expenditure | 研发开发支出、项目开发费用 | assets.noncurrent | detail | add |
| 0033 | 商誉 | Goodwill | 企业商誉、并购商誉 | assets.noncurrent | detail | add |
| 0034 | 长期待摊费用 | Long_Deferred_Expenses | 长期待摊销费用、长期待摊资 | assets.noncurrent | detail | add |
| 0035 | 递延资产 | Deferred_Assets | 递延资产项 | assets.noncurrent | detail | add |
| 0036 | 其他非流动资产 | Other_Noncurrent_Assets | 其余非流动资产 | assets.noncurrent | detail | add |
| 0037 | 【非流动资产合计】 | Total_Noncurrent_Assets | 非流动资产总计、长期资产合计 | assets.noncurrent | subtotal | as_reported |
| 0038 | 【资产合计】 | Total_Assets | 资产总计、全部资产总额 | assets | total | as_reported |
| 0039 | 流动负债： | Current_Liabilities_Header | 流动负债大类、流动负债表头 | liabilities.current | header | none |
| 0040 | 短期借款 | Short_Term_Loans | 短期银行借款、一年内到期借款 | liabilities.current | detail | add |
| 0041 | 交易性金融负债 | Trading_Financial_Liabilities | 交易金融负债 | liabilities.current | detail | add |
| 0042 | 应付票据 | Notes_Payable | 应付票据、商业应付票据 | liabilities.current | detail | add |
| 0043 | 应付账款 | Accounts_Payable | 应付货款、采购应付款 | liabilities.current | detail | add |
| 0044 | 预收款项 | Advance_Receipts | 预收账款、预收货款 | liabilities.current | detail | add |
| 0045 | 应付职工薪酬 | Employee_Payable | 应付工资、职工薪酬应付款 | liabilities.current | detail | add |
| 0046 | 应交税费 | Taxes_Payable | 应交税金、各项应缴税费 | liabilities.current | detail | add |
| 0047 | 应付利息 | Interest_Payable | 应付借款利息 | liabilities.current | detail | add |
| 0048 | 应付股利 | Dividends_Payable | 应付股息、应付股东分红 | liabilities.current | detail | add |
| 0049 | 其他应付款 | Other_Payables | 其他应付款项、往来应付款 | liabilities.current | detail | add |
| 0050 | 一年内到期的长期负债 | Current_Matured_Long_Liabilities | 一年内到期长期借款 | liabilities.current | detail | add |
| 0051 | 其他流动负债 | Other_Current_Liabilities | 其余流动负债 | liabilities.current | detail | add |
| 0052 | 【流动负债合计】 | Total_Current_Liabilities | 流动负债总计 | liabilities.current | subtotal | as_reported |
| 0053 | 非流动负债： | Noncurrent_Liabilities_Header | 非流动负债大类、长期负债表头 | liabilities.noncurrent | header | none |
| 0054 | 长期借款 | Long_Term_Loans | 长期银行借款 | liabilities.noncurrent | detail | add |
| 0055 | 应付债券 | Bonds_Payable | 企业应付债券 | liabilities.noncurrent | detail | add |
| 0056 | 【长期负债合计】 | Total_Long_Liabilities | 长期借款合计 | liabilities.noncurrent | derived | as_reported |
| 0057 | 长期应付款 | Long_Payables | 长期应付款项 | liabilities.noncurrent | detail | add |
| 0058 | 专项应付款 | Special_Payable | 专项款项应付款 | liabilities.noncurrent | detail | add |
| 0059 | 预计负债 | Estimated_Liabilities | 预估负债、或有预计负债 | liabilities.noncurrent | detail | add |
| 0060 | 递延所得税负债 | Deferred_Income_Tax_Liability | 递延税负债 | liabilities.noncurrent | detail | add |
| 0061 | 其他非流动负债 | Other_Noncurrent_Liabilities | 其余非流动负债 | liabilities.noncurrent | detail | add |
| 0062 | 【非流动负债合计】 | Total_Noncurrent_Liabilities | 长期负债总计、非流动负债总计 | liabilities.noncurrent | subtotal | as_reported |
| 0063 | 【负债合计】 | Total_Liabilities | 负债总计、全部负债总额 | liabilities | total | as_reported |
| 0064 | 所有者权益（或股东权益）： | Equity_Header | 股东权益、所有者权益大类表头 | equity | header | none |
| 0065 | 股本 | Share_Capital | 实收资本、注册资本、实缴股本 | equity | detail | add |
| 0066 | 资本公积 | Capital_Reserve | 资本公积金 | equity | detail | add |
| 0067 | 减：库存股 | Treasury_Stock | 企业库存股份 | equity | deduction | subtract |
| 0068 | 盈余公积 | Surplus_Reserve | 盈余公积金、留存公积 | equity | detail | add |
| 0069 | 未分配利润 | Undistributed_Profit | 累计未分配利润、留存未分配收益 | equity | detail | as_reported |
| 0070 | 少数股东权益 | Minority_Equity | 少数股权权益 | equity | detail | add |
| 0071 | 【所有者权益合计】 | Total_Equity | 股东权益总计、权益合计 | equity | subtotal | as_reported |
| 0072 | 【负债和所有者权益合计】 | Total_Liability_Equity | 负债及权益总计、报表右侧总计 | liabilities_and_equity | total | as_reported |
| 0073 | 未结清对外担保余额 | Unsettled_Guarantee_Balance | 对外担保余额、未结清担保金额 | off_balance | disclosure | as_reported |

## FinancialStatementResult 输出

返回 `FinancialStatementResult`，结构为 `document_type`、`report_info`、
`periods[].fields[]`、`confidence_score`、`validation`、`error_message`。

每个 field 固定包含 `field_id`、`label`、`row_no`、`section`、
`calculation_role`、`sign`、`value`、`confidence`、`bbox`。金额 value 是数值或 null，
不能返回带千分位的字符串。空白金额使用 null，标题 value=null，不虚构 0。字段置信度遵守
下述 0 到 100 整数分数规则。`validation` 必须留空，由 Python 在结构化结果返回后统一覆盖，
模型不得伪造校验通过。

多年度或多列报表按真实列标题分别进入 periods；每个期间都输出完整 73 行。`report_year`
取真实列标题或报告日期年份，不加一年。若存在新准则或表外新增科目，可按原顺序追加新增科目，
使用新的唯一 field_id，归入正确 section，并声明 calculation_role 与 sign；不能丢弃原表行，
也不能挤占固定行次。

## 置信度与识别异常

`field confidence` 与 `confidence_score` 均为 0 到 100 的整数分数，不使用 0 到 1 的比例：

| 分数区间 | 判定标准 | 业务处理 |
| --- | --- | --- |
| 90-100 | 科目数值识别精准、文字完全匹配、表格清晰 | 直接核验入库 |
| 70-89 | 科目识别完整，仅存在轻微数值格式偏差或可靠同义词匹配 | 数值标准化后使用 |
| 50-69 | 科目数值模糊但仍可辨认还原 | 标记人工复核 |
| 0-49 | 核心合计科目无法识别或数值严重缺失 | 识别失败 |

`confidence_score` 是核心合计类科目置信度的加权算术平均。整体低于 60，或者
资产合计、负债合计、所有者权益合计任一低于 70 时，仍保留已提取字段和
`confidence_score`，并在 `error_message` 写入“识别异常”及实际触发阈值。不得新增
`status=error`，也不得丢弃低置信度结果。低置信度属于提取质量问题；`validation` 仍留空，
由 Python 执行财务勾稽后覆盖。

## 全层级勾稽规则

以下规则必须完整保留为 Python 校验依据；同一 section 的新增 detail 行按声明角色参与计算，
derived 行避免与其原始组成项重复计入：

1. 流动资产合计 = 下属所有流动资产分项数值加总
2. 非流动资产合计 = 下属所有非流动资产分项数值加总
3. 资产合计 = 流动资产合计 + 非流动资产合计
4. 流动负债合计 = 下属所有流动负债分项数值加总
5. 非流动负债合计 = 下属所有非流动负债分项数值加总
6. 负债合计 = 流动负债合计 + 非流动负债合计
7. 所有者权益合计 = 下属所有权益科目分项加总（扣除库存股）
8. 资产合计 = 负债合计 + 所有者权益合计

勾稽允许的尾差阈值为 0.1元。提取阶段只提供字段、层级和置信度，不自行改数凑平。
