---
name: income-statement-extraction
description: 从结构化财务报表区块中完整提取利润表多期间科目，并保留固定行次、加减语义、坐标与利润勾稽公式。
---

# 利润表提取

## 输入与完整性

输入为包含全部文本、表格行列、单元格 bbox 和页面上下文的结构化财务报表 block。
按原始列完整提取本月数、本年累计数或多年度列，不能只保留一个期间。科目文字包含加减前缀、
括号备注和层级标题，必须先精确匹配原文，再使用同义词归一到唯一 `field_id`。

基础信息固定包含 `report_name`、`prepare_company`、`report_begin_date`、
`report_end_date`、`amount_unit`。未识别内容使用 null 并降低置信度，不虚构文字或金额。

## 全量固定科目表

`section`、`calculation_role` 和 `sign` 必须直接使用未来 `AmountField` 枚举。sign 是公式角色，
只能是整数 `-1` 或 `1`；value 保留原表符号。亏损或负收益已经带负号时不能重复反转。

| 固定行次 | 标准中文科目名 | 唯一英文Key | 全量同义词 | section | calculation_role | sign |
| --- | --- | --- | --- | --- | --- | --- |
| 0001 | 一、营业收入 | Operating_Revenue | 主营业务收入、营收、营业总收入 | income_statement | component | 1 |
| 0002 | 减：营业成本 | Operating_Cost | 营业成本、主营业务成本、营业成本费用 | income_statement | component | -1 |
| 0003 | 营业税金及附加 | Business_Tax_Surcharges | 税金及附加、营业税金附加 | income_statement | component | -1 |
| 0004 | 二、主营业务经营利润（亏损以"-"号表示） | Main_Business_Profit | 主营经营利润、主营业务利润 | income_statement | subtotal | 1 |
| 0005 | 减：销售费用 | Selling_Expenses | 营业费用、销售期间费用 | income_statement | component | -1 |
| 0006 | 管理费用 | Administrative_Expenses | 企管费用、行政管理费用 | income_statement | component | -1 |
| 0007 | 财务费用(收益以"-"号填列) | Financial_Expenses | 筹资费用、财务收支费用 | income_statement | component | -1 |
| 0008 | 其中：利息收入 | Interest_Income | 存款利息收入、资金利息收入 | income_statement | memo | 1 |
| 0009 | 其中：利息支出 | Interest_Expense | 贷款利息支出、融资利息支出 | income_statement | memo | 1 |
| 0010 | 其中：银行手续费支出 | Bank_Handling_Fee | 银行手续费、结算手续费 | income_statement | memo | 1 |
| 0011 | 资产减值损失 | Asset_Impairment_Loss | 资产减值、资产跌价损失 | income_statement | component | -1 |
| 0012 | 加：公允价值变动净收益（净损失以"-"号填列） | Fair_Value_Change_Income | 公允价值变动损益、公允变动收益 | income_statement | component | 1 |
| 0013 | 投资收益(净损失以"-"号填列) | Investment_Income | 对外投资收益、投资盈亏 | income_statement | component | 1 |
| 0014 | 其中：对联营企业和合营企业的投资收益 | Associated_Invest_Income | 联营合营企业投资收益 | income_statement | memo | 1 |
| 0015 | 三、营业利润（亏损以"-"号填列） | Operating_Profit | 营业利润总额、营业盈亏 | income_statement | total | 1 |
| 0016 | 加：营业外收入 | Non_Operating_Income | 营业外收益、非经营收入 | income_statement | component | 1 |
| 0017 | 减：营业外支出 | Non_Operating_Expense | 营业外损耗、非经营支出 | income_statement | component | -1 |
| 0018 | 其中：非流动资产处置净损失（净收益以"-"填列） | Non_Current_Asset_Disposal_Loss | 长期资产处置损失、固资处置损益 | income_statement | memo | 1 |
| 0019 | 四、利润总额（亏损总额以"-"号填列） | Total_Profit | 税前利润总额、企业总盈亏 | income_statement | total | 1 |
| 0020 | 减：所得税费用 | Income_Tax_Expense | 企业所得税、当期所得税 | income_statement | component | -1 |
| 0021 | 五、净利润（净亏损以"-"号填列） | Net_Profit | 税后净利润、企业最终净利润 | income_statement | total | 1 |
| 0022 | 六、每股收益 | Per_Share_Income | 每股盈利、EPS大类项 | income_statement | header | 1 |
| 0023 | （一）基本每股收益 | Basic_Per_Share_Income | 基础每股收益、基本EPS | income_statement | memo | 1 |
| 0024 | （二）稀释每股收益 | Diluted_Per_Share_Income | 摊薄每股收益、稀释EPS | income_statement | memo | 1 |

## FinancialStatementResult 输出

返回 `FinancialStatementResult`，结构为 `document_type`、`report_info`、
`periods[].fields[]`、`confidence_score`、`validation`、`error_message`。
每个 field 固定包含 `field_id`、`label`、`row_no`、`section`、
`calculation_role`、`sign`、`value`、`confidence`、`bbox`。

金额和每股收益 value 均为数值或 null，不是逗号字符串。空白金额使用 null，标题
value=null，不虚构 0。字段置信度遵守下述 0 到 100 整数分数规则。`validation` 留空，由
Python 覆盖，模型不能写校验结论。本月数、本年累计数和多年度列分别进入 periods，保持
原始列顺序与完整 24 行；`report_year` 取真实列标题或报告日期年份，不加一年。

若原表出现新准则新增科目，可按原顺序追加新增科目，分配新的唯一 field_id，归入正确
section，并声明 calculation_role 与 sign；不能删除固定科目或改变已有行次。

除每股收益外，所有报表金额字段 value 统一换算为元，`report_info.amount_unit` 保存报表原始
`amount_unit`。单位换算不得四舍五入或修改经济含义，必须保留可逆的原始精度。Python 的
0.10 元尾差容忍始终按元解释，不随原报表的元、千元或万元单位变化。0023 基本每股收益和
0024 稀释每股收益的单位是元/股，不随万元/千元报表单位乘算。

## 置信度与识别异常

`field confidence` 与 `confidence_score` 均为 0 到 100 的整数分数，不使用 0 到 1 的比例：

| 分数区间 | 判定标准 | 业务处理 |
| --- | --- | --- |
| 90-100 | 科目数值识别精准、文字完全匹配、表格清晰 | 直接核验入库 |
| 70-89 | 科目识别完整，仅存在轻微数值格式偏差或可靠同义词匹配 | 数值标准化后使用 |
| 50-69 | 科目数值模糊但仍可辨认还原 | 标记人工复核 |
| 0-49 | 核心利润合计科目无法识别或数值严重缺失 | 识别失败 |

`confidence_score` 是核心利润合计类科目置信度的加权算术平均。整体低于 60，或者
营业利润、利润总额、净利润任一低于 70 时，仍保留已提取字段和 `confidence_score`，并在
`error_message` 写入“识别异常”及实际触发阈值。不得新增 `status=error`，也不得丢弃
低置信度结果。低置信度属于提取质量问题；`validation` 仍留空，由 Python 执行利润勾稽后覆盖。

## 利润全层级勾稽规则

1. 主营业务经营利润 = 营业收入 - 营业成本 - 营业税金及附加
2. 营业利润 = 主营业务经营利润 - 销售费用 - 管理费用 - 财务费用 - 资产减值损失 + 公允价值变动净收益 + 投资收益
3. 利润总额 = 营业利润 + 营业外收入 - 营业外支出
4. 净利润 = 利润总额 - 所得税费用

亏损或净损失按原表负号保留；费用列若以正数展示，Python 根据 sign 扣减一次，若原值
已经带负号则不得再次取反。勾稽允许尾差阈值为 0.10 元，且始终按元计算；提取阶段不得改数凑平。
