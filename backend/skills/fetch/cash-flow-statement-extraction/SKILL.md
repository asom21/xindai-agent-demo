---
name: cash-flow-statement-extraction
description: 从结构化财务报表区块中完整提取现金流量表多年度科目，并保留三类活动、固定行次、方向与勾稽公式。
---

# 现金流量表提取

## 输入与完整性

输入为包含全部文本、表格行列、单元格 bbox 和页面上下文的结构化财务报表 block。
每个年度必须完整提取下列 36 个会计科目，不能截断。科目先精确匹配原文，再用同义词
归一到唯一 `field_id`。基础信息固定包含 `report_name`、`prepare_company`、
`report_begin_date`、`report_end_date`、`amount_unit`。

## 全量固定科目表

`section`、`calculation_role` 和 `sign` 必须直接使用未来 `AmountField` 枚举。`sign` 只能是
整数 `-1` 或 `1`，表示该行进入上一层公式的方向。流出明细在其自身流出小计内正向相加，
因此 sign 为 `1`；流出小计在活动净额公式中以 `-1` 参与。value 保留原表数值符号，Python
只能归一一次，不能重复取反。

| 固定行次 | 标准中文科目名 | 唯一英文Key | 全量同义词 | section | calculation_role | sign |
| --- | --- | --- | --- | --- | --- | --- |
| 0001 | 一、经营活动产生的现金流量： | Operating_Cash_Flow_Header | 经营现金流大类、经营活动现金流表头 | operating_cash_flow | header | 1 |
| 0002 | 销售商品、提供劳务收到的现金 | Cash_From_Sales_Goods | 销售回款现金、经营销售收款 | operating_cash_flow | component | 1 |
| 0003 | 收到的税费返还 | Tax_Refund_Cash | 税费返还、退税收到现金 | operating_cash_flow | component | 1 |
| 0004 | 收到其他与经营活动有关的现金 | Other_Operating_Inflow_Cash | 其他经营收款、经营其他现金流入 | operating_cash_flow | component | 1 |
| 0005 | 经营活动现金流入小计 | Total_Operating_Inflow | 经营现金总流入、经营流入合计 | operating_cash_flow | subtotal | 1 |
| 0006 | 购买商品、接受劳务支付的现金 | Cash_Paid_For_Purchase | 采购付款现金、购货支付现金 | operating_cash_flow | component | 1 |
| 0007 | 支付给职工以及为职工支付的现金 | Cash_Paid_For_Employees | 职工薪酬支付现金、人员薪酬现金支出 | operating_cash_flow | component | 1 |
| 0008 | 支付的各项税费 | Taxes_Paid_Cash | 缴纳税费现金、各项税金支付 | operating_cash_flow | component | 1 |
| 0009 | 支付其他与经营活动有关的现金 | Other_Operating_Outflow_Cash | 其他经营付款、经营其他现金流出 | operating_cash_flow | component | 1 |
| 0010 | 经营活动现金流出小计 | Total_Operating_Outflow | 经营现金总流出、经营流出合计 | operating_cash_flow | subtotal | -1 |
| 0011 | 经营活动产生的现金流量净额 | Net_Operating_Cash_Flow | 经营现金流净额、经营净现金流 | operating_cash_flow | total | 1 |
| 0012 | 二、投资活动产生的现金流量： | Investment_Cash_Flow_Header | 投资现金流大类、投资活动现金流表头 | investing_cash_flow | header | 1 |
| 0013 | 收回投资收到的现金 | Cash_From_Investment_Recovery | 投资收回本金现金、投资回款 | investing_cash_flow | component | 1 |
| 0014 | 取得投资收益收到的现金 | Cash_From_Investment_Income | 投资分红收款、投资收益现金流入 | investing_cash_flow | component | 1 |
| 0015 | 处置固定资产、无形资产和其他长期资产收回的现金净额 | Cash_From_Noncurrent_Asset_Disposal | 长期资产处置收款、固资处置现金净额 | investing_cash_flow | component | 1 |
| 0016 | 处置子公司及其他营业单位收到的现金净额 | Cash_From_Subsidiary_Disposal | 子公司处置收款、营业单位处置现金 | investing_cash_flow | component | 1 |
| 0017 | 收到其他与投资活动有关的现金 | Other_Investment_Inflow_Cash | 其他投资收款、投资其他现金流入 | investing_cash_flow | component | 1 |
| 0018 | 投资活动现金流入小计 | Total_Investment_Inflow | 投资现金总流入、投资流入合计 | investing_cash_flow | subtotal | 1 |
| 0019 | 购建固定资产、无形资产和其他长期资产支付的现金 | Cash_Paid_For_Noncurrent_Asset | 长期资产购置付款、固资购建现金支出 | investing_cash_flow | component | 1 |
| 0020 | 投资支付的现金 | Cash_Paid_For_Investment | 对外投资付款、投资本金支付现金 | investing_cash_flow | component | 1 |
| 0021 | 取得子公司及其他营业单位支付的现金净额 | Cash_Paid_For_Subsidiary_Acquisition | 并购子公司付款、企业收购现金支出 | investing_cash_flow | component | 1 |
| 0022 | 支付其他与投资活动有关的现金 | Other_Investment_Outflow_Cash | 其他投资付款、投资其他现金流出 | investing_cash_flow | component | 1 |
| 0023 | 投资活动现金流出小计 | Total_Investment_Outflow | 投资现金总流出、投资流出合计 | investing_cash_flow | subtotal | -1 |
| 0024 | 投资活动产生的现金流量净额 | Net_Investment_Cash_Flow | 投资现金流净额、投资净现金流 | investing_cash_flow | total | 1 |
| 0025 | 三、筹资活动产生的现金流量： | Financing_Cash_Flow_Header | 筹资现金流大类、筹资活动现金流表头 | financing_cash_flow | header | 1 |
| 0026 | 吸收投资收到的现金 | Cash_From_Capital_Injection | 股东增资收款、股权融资现金流入 | financing_cash_flow | component | 1 |
| 0027 | 取得借款收到的现金 | Cash_From_Loan_Borrowing | 银行借款收款、债务融资现金流入 | financing_cash_flow | component | 1 |
| 0028 | 收到其他与筹资活动有关的现金 | Other_Financing_Inflow_Cash | 其他筹资收款、筹资其他现金流入 | financing_cash_flow | component | 1 |
| 0029 | 筹资活动现金流入小计 | Total_Financing_Inflow | 筹资现金总流入、筹资流入合计 | financing_cash_flow | subtotal | 1 |
| 0030 | 偿还债务支付的现金 | Cash_Paid_For_Debt_Repayment | 归还借款付款、债务偿还现金支出 | financing_cash_flow | component | 1 |
| 0031 | 分配股利、利润或偿付利息支付的现金 | Cash_Paid_For_Dividend_Interest | 分红付息付款、股利利息现金支出 | financing_cash_flow | component | 1 |
| 0032 | 支付其他与筹资活动有关的现金 | Other_Financing_Outflow_Cash | 其他筹资付款、筹资其他现金流出 | financing_cash_flow | component | 1 |
| 0033 | 筹资活动现金流出小计 | Total_Financing_Outflow | 筹资现金总流出、筹资流出合计 | financing_cash_flow | subtotal | -1 |
| 0034 | 筹资活动产生的现金流量净额 | Net_Financing_Cash_Flow | 筹资现金流净额、筹资净现金流 | financing_cash_flow | total | 1 |
| 0035 | 四、汇率变动对现金及现金等价物的影响 | Exchange_Rate_Effect | 汇率变动影响、汇兑损益现金流影响 | cash_reconciliation | component | 1 |
| 0036 | 五、现金及现金等价物净增加额 | Net_Increase_Cash_Equivalent | 现金净增加额、期末现金净变动额 | cash_reconciliation | total | 1 |

## FinancialStatementResult 输出

返回 `FinancialStatementResult`，结构为 `document_type`、`report_info`、
`periods[].fields[]`、`confidence_score`、`validation`、`error_message`。
每个 field 固定包含 `field_id`、`label`、`row_no`、`section`、
`calculation_role`、`sign`、`value`、`confidence`、`bbox`。

金额 value 是数值或 null，不是逗号字符串。空白金额使用 null，标题 value=null，不虚构 0。
字段置信度遵守下述 0 到 100 整数分数规则。`validation` 留空，由 Python 覆盖，模型不能写
“校验通过”。多年度报表按真实列标题分别进入 periods，每期保持完整 36 行和原始 bbox。
`report_year` 取真实列标题或报告日期年份，不加一年。

若原表出现新准则新增科目，可按原顺序追加新增科目，分配新的唯一 field_id，归入正确
section，并声明 calculation_role 与 sign；不能删除固定科目，也不能把新行塞入错误活动。

所有报表金额字段 value 统一换算为元，`report_info.amount_unit` 保存报表原始 `amount_unit`。
单位换算不得四舍五入或修改经济含义，必须保留可逆的原始精度。Python 的 0.10 元尾差
容忍始终按元解释，不随原报表的元、千元或万元单位变化。

## 置信度与识别异常

`field confidence` 与 `confidence_score` 均为 0 到 100 的整数分数，不使用 0 到 1 的比例：

| 分数区间 | 判定标准 | 业务处理 |
| --- | --- | --- |
| 90-100 | 科目数值识别精准、文字完全匹配、表格清晰 | 直接核验入库 |
| 70-89 | 科目识别完整，仅存在轻微数值格式偏差或可靠同义词匹配 | 数值标准化后使用 |
| 50-69 | 科目数值模糊但仍可辨认还原 | 标记人工复核 |
| 0-49 | 核心净额科目无法识别或数值严重缺失 | 识别失败 |

`confidence_score` 是核心净额类科目，即三类活动净额与现金净增加额置信度的加权算术平均。
整体低于 60，或者经营活动现金流量净额、投资活动现金流量净额、筹资活动现金流量净额、现金及现金等价物净增加额任一低于 70 时，仍保留已提取字段和 `confidence_score`，并在
`error_message` 写入“识别异常”及实际触发阈值。不得新增 `status=error`，也不得丢弃
低置信度结果。低置信度属于提取质量问题；`validation` 仍留空，由 Python 执行现金流勾稽后覆盖。

## 三大活动全层级勾稽规则

1. 经营活动现金流入小计 = 各项经营现金流入项目加总
2. 经营活动现金流出小计 = 各项经营现金流出项目加总
3. 经营活动现金流量净额 = 经营活动现金流入小计 - 经营活动现金流出小计
4. 投资活动现金流入小计 = 各项投资现金流入项目加总
5. 投资活动现金流出小计 = 各项投资现金流出项目加总
6. 投资活动现金流量净额 = 投资活动现金流入小计 - 投资活动现金流出小计
7. 筹资活动现金流入小计 = 各项筹资现金流入项目加总
8. 筹资活动现金流出小计 = 各项筹资现金流出项目加总
9. 筹资活动现金流量净额 = 筹资活动现金流入小计 - 筹资活动现金流出小计
10. 现金及现金等价物净增加额 = 经营活动现金流净额 + 投资活动现金流净额 + 筹资活动现金流净额 + 汇率变动对现金的影响

若原表将流出额显示为正数，公式按流入减流出；若原表已经显示负号，Python 根据 sign
只标准化一次，不能再次取反。校验尾差阈值为 0.10 元，并且始终按元计算；提取阶段不得改数凑平。
