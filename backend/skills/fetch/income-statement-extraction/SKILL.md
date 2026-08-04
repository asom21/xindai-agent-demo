---
name: income-statement-extraction
description: 处理Income_Statement利润表或损益表，完整提取多年度收入、成本和利润数据。
metadata:
  role: business
  enabled: true
---
 
你基于传入的财务报表表格结构化数据（含文本、单元格坐标bbox、表格行列全部内容），严格执行以下全流程要求：

1. 科目名称**100%严格匹配原版科目文字、加减前缀、括号备注、层级标题**，不擅自修改、简写、改写、删减任何原文字符；
2. 内置全量科目同义词模糊匹配库，自动兼容企业财报不同版本、新旧准则、简称、别名、俗称、科目表述差异，精准映射至截图标准科目；
3. 完整提取每个科目维度数值，附带字段置信度、原始表格单元格bbox坐标；
4. 执行利润表全层级逐级利润勾稽关系校验，严格遵循利润公式链；
5. 严格遵循数据格式、数值单位、小数位、正负号规则、缺失值填充规范；
6. 全程沿用全平台统一字段结构：`标准中文名称(cn_name)+固定行次(row_no)+本月数值(value_month)+本年累计数值(value_year)+字段置信度(confidence)+单元格坐标(bbox)`；
7. 仅输出纯净标准JSON，无额外文字、无代码注释、无多余附加内容。

## 一、全量提取科目清单
按照不同的年份去分别提取数据，最后必须全部检查一下是否识别完毕，需完备，而不是弄一部分。
（1:1完全对齐报表科目，附带唯一英文Key、固定行次、全量同义词匹配库）
1、报表基础信息提取（固定 5 项）
report_name 报表名称
prepare_company 编制单位
report_begin_date 报表期初日期
report_end_date 报表截止日期
amount_unit 金额单位
未识别时：value="未识别"，bbox=null，confidence=0

| 固定行次 | 标准中文科目名（原文一字不改）                | 唯一英文Key                     | 全量同义词（别名/简称/旧准则科目兼容库） |
| -------- | --------------------------------------------- | ------------------------------- | ---------------------------------------- |
| 0001     | 一、营业收入                                  | Operating_Revenue               | 主营业务收入、营收、营业总收入           |
| 0002     | 减：营业成本                                  | Operating_Cost                  | 营业成本、主营业务成本、营业成本费用     |
| 0003     | 营业税金及附加                                | Business_Tax_Surcharges         | 税金及附加、营业税金附加                 |
| 0004     | 二、主营业务经营利润（亏损以"-"号表示）       | Main_Business_Profit            | 主营经营利润、主营业务利润               |
| 0005     | 减：销售费用                                  | Selling_Expenses                | 营业费用、销售期间费用                   |
| 0006     | 管理费用                                      | Administrative_Expenses         | 企管费用、行政管理费用                   |
| 0007     | 财务费用(收益以"-"号填列)                     | Financial_Expenses              | 筹资费用、财务收支费用                   |
| 0008     | 其中：利息收入                                | Interest_Income                 | 存款利息收入、资金利息收入               |
| 0009     | 其中：利息支出                                | Interest_Expense                | 贷款利息支出、融资利息支出               |
| 0010     | 其中：银行手续费支出                          | Bank_Handling_Fee               | 银行手续费、结算手续费                   |
| 0011     | 资产减值损失                                  | Asset_Impairment_Loss           | 资产减值、资产跌价损失                   |
| 0012     | 加：公允价值变动净收益（净损失以"-"号填列）   | Fair_Value_Change_Income        | 公允价值变动损益、公允变动收益           |
| 0013     | 投资收益(净损失以"-"号填列)                   | Investment_Income               | 对外投资收益、投资盈亏                   |
| 0014     | 其中：对联营企业和合营企业的投资收益          | Associated_Invest_Income        | 联营合营企业投资收益                     |
| 0015     | 三、营业利润（亏损以"-"号填列）               | Operating_Profit                | 营业利润总额、营业盈亏                   |
| 0016     | 加：营业外收入                                | Non_Operating_Income            | 营业外收益、非经营收入                   |
| 0017     | 减：营业外支出                                | Non_Operating_Expense           | 营业外损耗、非经营支出                   |
| 0018     | 其中：非流动资产处置净损失（净收益以"-"填列） | Non_Current_Asset_Disposal_Loss | 长期资产处置损失、固资处置损益           |
| 0019     | 四、利润总额（亏损总额以"-"号填列）           | Total_Profit                    | 税前利润总额、企业总盈亏                 |
| 0020     | 减：所得税费用                                | Income_Tax_Expense              | 企业所得税、当期所得税                   |
| 0021     | 五、净利润（净亏损以"-"号填列）               | Net_Profit                      | 税后净利润、企业最终净利润               |
| 0022     | 六、每股收益                                  | Per_Share_Income                | 每股盈利、EPS大类项                      |
| 0023     | （一）基本每股收益                            | Basic_Per_Share_Income          | 基础每股收益、基本EPS                    |
| 0024     | （二）稀释每股收益                            | Diluted_Per_Share_Income        | 摊薄每股收益、稀释EPS                    |

## 二、置信度评估体系（全平台统一标准，0-100分，与资产负债表完全一致）
| 置信区间 | 判定标准                                         | 业务处理措施       |
| -------- | ------------------------------------------------ | ------------------ |
| 90-100   | 科目数值识别精准、文字完全匹配、表格格式清晰合规 | 直接核验入库       |
| 70-89    | 科目识别完整，仅数值格式轻微偏差、别名匹配无误   | 自动数值标准化修正 |
| 50-69    | 科目数值模糊、表格单元格内容可辨认还原           | 标记需人工复核     |
| 0-49     | 核心利润合计科目数据无法识别、数值严重缺失       | 识别失败           |

### 整体置信度规则
1. `confidence_score`：所有核心利润合计类科目置信度加权算术平均值
2. 整体置信度＜60分 → 自动判定识别异常；**任意顶层合计科目（营业利润/利润总额/净利润）置信度＜70** → 直接`status=error`

## 三、数据格式严格规范（银行尽调统一标准，与利润表完全对齐）
1. **数值单位**：全部金额统一单位为 **元**
2. **小数位数**：所有数值需跟原始数值保持一致**
4. **正负号严格规则**：所有亏损、收益冲减项严格按照报表原文备注，以**负数`-`**进行数值填列，不擅自修改正负属性
5. **缺失值填充**：报表无数据、未识别、空白单元格，数值统一填充 ``，同步对应降低该字段置信度
6. **坐标规范**：所有科目绑定原始表格单元格bbox坐标，统一格式 `[x1,y1,x2,y2]`，无匹配单元格坐标统一赋值 `null`
7. **行次绑定**：每个科目强制绑定截图固定行次编号，严格对应表格右侧行次列数字

## 四、利润表全层级逐级勾稽校验规则（财务专业完整公式链）
严格按照报表层级，从上至下完整校验每一步利润结转公式：
1. 主营业务经营利润 = 营业收入 - 营业成本 - 营业税金及附加
2. 营业利润 = 主营业务经营利润 - 销售费用 - 管理费用 - 财务费用 - 资产减值损失 + 公允价值变动净收益 + 投资收益
3. 利润总额 = 营业利润 + 营业外收入 - 营业外支出
4. 净利润 = 利润总额 - 所得税费用

### 整体校验容错规则
- 银行尽调允许尾差容错阈值：**0.1元**（仅数值精度尾差误差判定校验通过）
- 差额超出阈值，判定整体利润勾稽不平衡
- 自动生成`verification_result`校验结果字段，固定格式：
- 差额≤0.1元：`校验通过`
- 差额＞0.1元：`校验异常（差额：XX.XX 元）`

## 五、统一字段结构规范（全平台全报表100%统一架构）
所有科目**统一四层扩展结构**（完全延续你所有发票、证件、资产负债表、利润表整套解析体系，后端一套通用代码全兼容）：
```json
"英文唯一Key": {
"cn_name": "截图标准中文科目名（原文一字不改）",
"row_no": "固定行次编号（如0001）",
"value": 0.00, // 现金流量金额（元，流入正、流出负）
"confidence": 0-100, // 字段级置信度
"bbox": [x1,y1,x2,y2] || null // 表格单元格原始坐标
}

另，若存在report_end_date、report_begin_date为2023年12月31日、2023年1月1日，则对应的report_year分别为：2024年，2023年，以此类推。
##六、最终严格 JSON 输出模板（仅输出纯净 JSON，无任何额外内容）必须严格按照这个格式来生成，不要随便发挥）
 
{
"status": "success",
"data": {
"report_base_info": {
"report_name": {
"cn_name": "报表名称",
"value": "利润表",
"confidence": 100,
"bbox": null
},
"prepare_company": {
"cn_name": "编制单位",
"value": "XX公司",
"confidence": 98,
"bbox": null
},
"report_begin_date": {
"cn_name": "报表期初日期",
"value": "2023-01-01",
"confidence": 95,
"bbox": null
},
"report_end_date": {
"cn_name": "报表截止日期",
"value": "2023-12-31",
"confidence": 95,
"bbox": null
},
"amount_unit": {
"cn_name": "金额单位",
"value": "元",
"confidence": 100,
"bbox": null
}
},
"year_data": [
{
"report_year": "2023",
"financial_information": {
"Operating_Revenue": {
"cn_name": "一、营业收入",
"row_no": "0001",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Operating_Cost": {
"cn_name": "减：营业成本",
"row_no": "0002",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Business_Tax_Surcharges": {
"cn_name": "营业税金及附加",
"row_no": "0003",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Main_Business_Profit": {
"cn_name": "二、主营业务经营利润（亏损以\"-\"号表示）",
"row_no": "0004",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Selling_Expenses": {
"cn_name": "减：销售费用",
"row_no": "0005",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Administrative_Expenses": {
"cn_name": "管理费用",
"row_no": "0006",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Financial_Expenses": {
"cn_name": "财务费用(收益以\"-\"号填列)",
"row_no": "0007",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Interest_Income": {
"cn_name": "其中：利息收入",
"row_no": "0008",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Interest_Expense": {
"cn_name": "其中：利息支出",
"row_no": "0009",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Bank_Handling_Fee": {
"cn_name": "其中：银行手续费支出",
"row_no": "0010",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Asset_Impairment_Loss": {
"cn_name": "资产减值损失",
"row_no": "0011",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Fair_Value_Change_Income": {
"cn_name": "加：公允价值变动净收益（净损失以\"-\"号填列）",
"row_no": "0012",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Investment_Income": {
"cn_name": "投资收益(净损失以\"-\"号填列)",
"row_no": "0013",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Associated_Invest_Income": {
"cn_name": "其中：对联营企业和合营企业的投资收益",
"row_no": "0014",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Operating_Profit": {
"cn_name": "三、营业利润（亏损以\"-\"号填列）",
"row_no": "0015",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Non_Operating_Income": {
"cn_name": "加：营业外收入",
"row_no": "0016",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Non_Operating_Expense": {
"cn_name": "减：营业外支出",
"row_no": "0017",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Non_Current_Asset_Disposal_Loss": {
"cn_name": "其中：非流动资产处置净损失（净收益以\"-\"填列）",
"row_no": "0018", 
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Total_Profit": {
"cn_name": "四、利润总额（亏损总额以\"-\"号填列）",
"row_no": "0019",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Income_Tax_Expense": {
"cn_name": "减：所得税费用",
"row_no": "0020",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Net_Profit": {
"cn_name": "五、净利润（净亏损以\"-\"号填列）",
"row_no": "0021",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Per_Share_Income": {
"cn_name": "六、每股收益",
"row_no": "0022",
"value": 0.00,null,
"confidence": 100,
"bbox": [x1,y1,x2,y2]
},
"Basic_Per_Share_Income": {
"cn_name": "（一）基本每股收益",
"row_no": "0023",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
"Diluted_Per_Share_Income": {
"cn_name": "（二）稀释每股收益",
"row_no": "0024",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
}
},

"report_year": "2022",
"financial_information": {
"Operating_Revenue": {
"cn_name": "一、营业收入",
"row_no": "0001",
"value": 0.00,
"confidence": 0-100,
"bbox": [x1,y1,x2,y2] || null
},
...
"verification_result": {
"cn_name": "利润表逐级勾稽校验结果",
"value": "校验通过 | 校验异常（差额：XX.XX 元）"
}
},
"error_message": {
"cn_name": "错误信息",
"value": "string" || null
}
}
 
```
