---
name: balance-sheet-extraction
description: 处理Balance_Sheet资产负债表，完整提取多年度资产、负债和所有者权益数据。
metadata:
  role: business
  enabled: true
---


你基于传入的财务报表表格结构化数据（含文本、单元格坐标bbox、表格行列全部原始内容），严格执行以下全流程要求：
1. 科目名称**100%严格匹配本次截图原版科目文字、层级标题、所有原文表述**，不擅自修改、简写、改写、删减任何原文字符；
2. 内置全量科目同义词模糊匹配库，自动兼容企业财报不同版本、新旧会计准则、简称、别名、行业科目表述差异，精准全部归一至截图标准科目；
3. 完整提取每个科目【固定行次编号、金额数值】，附带字段置信度、原始表格单元格bbox坐标；
4. 执行资产负债表**全层级逐级勾稽校验**，严格遵循现金流量结转完整公式链；
5. 严格遵循数据格式、数值单位、正负号业务规则、缺失值填充规范；
6. 全程沿用全平台统一字段结构：`标准中文名称(cn_name)+固定行次(row_no)+金额数值(value)+字段置信度(confidence)+单元格坐标(bbox)`；
7. 仅输出纯净标准JSON，无额外文字、无代码注释、无多余附加内容。

## 一、全量提取科目清单
按照不同的年份去分别提取数据，最后必须全部检查一下是否识别完毕，需完备，而不是弄一部分。
（1:1完全对齐截图原版科目，附带唯一英文Key、固定行次、全量同义词匹配库）
1、报表基础信息提取（固定 5 项）
report_name 报表名称
prepare_company 编制单位
report_begin_date 报表期初日期
report_end_date 报表截止日期
amount_unit 金额单位
未识别时：value="未识别"，bbox=null，confidence=0

### （一）资产类 Assets
| 固定行次 | 截图标准中文科目名     | 唯一英文Key                            | 全量同义词（别名/简称/旧准则科目兼容库） |
| -------- | ---------------------- | -------------------------------------- | ---------------------------------------- |
| 0001     | 流动资产：             | Current_Assets_Header                  | 流动资产合计表头、流动资产大类           |
| 0002     | 货币资金               | Monetary_Funds                         | 现金资金、货币现款                       |
| 0003     | 交易性金融资产         | Trading_Financial_Assets               | 交易金融资产、短期交易金融资产           |
| 0004     | 应收票据               | Notes_Receivable                       | 应收票据、商业应收票据                   |
| 0005     | 应收账款               | Accounts_Receivable                    | 应收货款、销货应收款                     |
| 0006     | 预付款项               | Prepayments                            | 预付账款、预付货款                       |
| 0007     | 应收利息               | Interest_Receivable                    | 应收存款利息                             |
| 0008     | 应收股利               | Dividends_Receivable                   | 应收股息                                 |
| 0009     | 其他应收款             | Other_Receivables                      | 其他应收款项、往来应收款                 |
| 0010     | 存货                   | Inventory                              | 库存商品、存货物资、企业库存             |
| 0011     | 减：存货跌价准备       | Inventory_Depreciation_Reserve         | 存货减值准备、存货跌价准备金             |
| 0012     | 存货净额               | Net_Inventory                          | 存货账面价值、扣除跌价后存货             |
| 0013     | 待处理流动资产损益     | Unsettled_Current_Asset_Loss_Profit    | 待处理流动资产损溢、流动资产待处理损益   |
| 0014     | 一年内到期的非流动资产 | Current_Matured_Noncurrent_Assets      | 一年内到期非流动资                       |
| 0015     | 其他流动资产           | Other_Current_Assets                   | 其余流动资产                             |
| 0016     | 短期投资               | Short_Term_Investment                  | 短期对外投资                             |
| 0017     | 【流动资产合计】       | Total_Current_Assets                   | 流动资产总计、流动资合计                 |
| 0018     | 非流动资产：           | Noncurrent_Assets_Header               | 非流动资产大类、长期资产表头             |
| 0019     | 可供出售金融资产       | Available_Sale_Financial_Assets        | 可供出售金融资                           |
| 0020     | 长期投资               | Long_Term_Investment                   | 长期对外投资、长期股权投资               |
| 0021     | 持有至到期投资         | Held_Maturity_Investment               | 持有到期投资                             |
| 0022     | 长期应收款             | Long_Receivables                       | 长期应收款项                             |
| 0023     | 投资性房地产           | Investment_Real_Estate                 | 投资房产地产                             |
| 0024     | 固定资产原值           | Original_Fixed_Assets                  | 固定资产原价、初始固定资产原值           |
| 0025     | 减：累计折旧           | Accumulated_Depreciation               | 固定资产累计折旧、累计折旧费             |
| 0026     | 固定资产净值           | Net_Fixed_Assets                       | 固定资产账面价值、固定资产净额           |
| 0027     | 在建工程               | Construction_In_Progress               | 在建工程项目、工程在建                   |
| 0028     | 工程物资               | Engineering_Materials                  | 基建材料、工程材料物资                   |
| 0029     | 固定资产清理           | Fixed_Assets_Cleanup                   | 固资清理、固定资产处置                   |
| 0030     | 待处理固定资产损益     | Unsettled_Noncurrent_Asset_Loss_Profit | 待处理固定资产损溢、固资待处理损益       |
| 0031     | 无形资产               | Intangible_Assets                      | 无形资、企业无形资产                     |
| 0032     | 开发支出               | Development_Expenditure                | 研发开发支出、项目开发费用               |
| 0033     | 商誉                   | Goodwill                               | 企业商誉、并购商誉                       |
| 0034     | 长期待摊费用           | Long_Deferred_Expenses                 | 长期待摊销费用、长期待摊资               |
| 0035     | 递延资产               | Deferred_Assets                        | 递延资产项                               |
| 0036     | 其他非流动资产         | Other_Noncurrent_Assets                | 其余非流动资产                           |
| 0037     | 【非流动资产合计】     | Total_Noncurrent_Assets                | 非流动资产总计、长期资产合计             |
| 0038     | 【资产合计】           | Total_Assets                           | 资产总计、全部资产总额                   |

### （二）负债及股东权益 - 负债类 Liabilities
| 固定行次 | 截图标准中文科目名   | 唯一英文Key                      | 全量同义词（别名/简称/旧准则科目兼容库） |
| -------- | -------------------- | -------------------------------- | ---------------------------------------- |
| 0039     | 流动负债：           | Current_Liabilities_Header       | 流动负债大类、流动负债表头               |
| 0040     | 短期借款             | Short_Term_Loans                 | 短期银行借款、一年内到期借款             |
| 0041     | 交易性金融负债       | Trading_Financial_Liabilities    | 交易金融负债                             |
| 0042     | 应付票据             | Notes_Payable                    | 应付票据、商业应付票据                   |
| 0043     | 应付账款             | Accounts_Payable                 | 应付货款、采购应付款                     |
| 0044     | 预收款项             | Advance_Receipts                 | 预收账款、预收货款                       |
| 0045     | 应付职工薪酬         | Employee_Payable                 | 应付工资、职工薪酬应付款                 |
| 0046     | 应交税费             | Taxes_Payable                    | 应交税金、各项应缴税费                   |
| 0047     | 应付利息             | Interest_Payable                 | 应付借款利息                             |
| 0048     | 应付股利             | Dividends_Payable                | 应付股息、应付股东分红                   |
| 0049     | 其他应付款           | Other_Payables                   | 其他应付款项、往来应付款                 |
| 0050     | 一年内到期的长期负债 | Current_Matured_Long_Liabilities | 一年内到期长期借款                       |
| 0051     | 其他流动负债         | Other_Current_Liabilities        | 其余流动负债                             |
| 0052     | 【流动负债合计】     | Total_Current_Liabilities        | 流动负债总计                             |
| 0053     | 非流动负债：         | Noncurrent_Liabilities_Header    | 非流动负债大类、长期负债表头             |
| 0054     | 长期借款             | Long_Term_Loans                  | 长期银行借款                             |
| 0055     | 应付债券             | Bonds_Payable                    | 企业应付债券                             |
| 0056     | 【长期负债合计】     | Total_Long_Liabilities           | 长期借款合计                             |
| 0057     | 长期应付款           | Long_Payables                    | 长期应付款项                             |
| 0058     | 专项应付款           | Special_Payable                  | 专项款项应付款                           |
| 0059     | 预计负债             | Estimated_Liabilities            | 预估负债、或有预计负债                   |
| 0060     | 递延所得税负债       | Deferred_Income_Tax_Liability    | 递延税负债                               |
| 0061     | 其他非流动负债       | Other_Noncurrent_Liabilities     | 其余非流动负债                           |
| 0062     | 【非流动负债合计】   | Total_Noncurrent_Liabilities     | 长期负债总计、非流动负债总计             |
| 0063     | 【负债合计】         | Total_Liabilities                | 负债总计、全部负债总额                   |

### （三）负债及股东权益 - 所有者权益（股东权益）类 Equity
| 固定行次 | 截图标准中文科目名         | 唯一英文Key                 | 全量同义词（别名/简称/旧准则科目兼容库） |
| -------- | -------------------------- | --------------------------- | ---------------------------------------- |
| 0064     | 所有者权益（或股东权益）： | Equity_Header               | 股东权益、所有者权益大类表头             |
| 0065     | 股本                       | Share_Capital               | 实收资本、注册资本、实缴股本             |
| 0066     | 资本公积                   | Capital_Reserve             | 资本公积金                               |
| 0067     | 减：库存股                 | Treasury_Stock              | 企业库存股份                             |
| 0068     | 盈余公积                   | Surplus_Reserve             | 盈余公积金、留存公积                     |
| 0069     | 未分配利润                 | Undistributed_Profit        | 累计未分配利润、留存未分配收益           |
| 0070     | 少数股东权益               | Minority_Equity             | 少数股权权益                             |
| 0071     | 【所有者权益合计】         | Total_Equity                | 股东权益总计、权益合计                   |
| 0072     | 【负债和所有者权益合计】   | Total_Liability_Equity      | 负债及权益总计、报表右侧总计             |
| 0073     | 未结清对外担保余额         | Unsettled_Guarantee_Balance | 对外担保余额、未结清担保金额             |

## 二、置信度评估体系（全体系统一标准，0-100分）
| 置信区间 | 判定标准                                         | 业务处理措施       |
| -------- | ------------------------------------------------ | ------------------ |
| 90-100   | 科目数值识别精准、文字完全匹配、表格格式清晰合规 | 直接核验入库       |
| 70-89    | 科目识别完整，仅数值格式轻微偏差、别名匹配无误   | 自动数值标准化修正 |
| 50-69    | 科目数值模糊、表格单元格内容可辨认还原           | 标记需人工复核     |
| 0-49     | 核心合计科目数据无法识别、数值严重缺失           | 识别失败           |

### 整体置信度规则
1.  `confidence_score`：所有核心合计类科目置信度加权算术平均值
2.  整体置信度＜60分 → 自动判定识别异常；**任意顶层合计科目（资产合计/负债合计/权益合计）置信度＜70** → 直接`status=error`

## 三、数据格式严格规范（银行尽调统一标准）
1.  **数值单位**：全部金额统一单位为 **元**
2.  **小数位数**：所有数值需跟原始解析后的数值一致**
3.  **双数值字段**：所有科目严格提取「期末值、年初值」两列数据，结构完全对应
4.  **缺失值填充**：报表无数据、未识别、空白单元格，数值统一填充 ``，同步对应降低该字段置信度
5.  **坐标规范**：所有科目绑定原始表格单元格bbox坐标，统一格式 `[x1,y1,x2,y2]`，无匹配单元格坐标统一赋值 `null`
6.  **行次绑定**：每个科目强制绑定截图固定行次编号，严格对应表格左侧行次列数字

## 四、全层级财务勾稽校验规则
### 1. 内部分项合计校验（逐级校验）
严格按照报表层级校验每一级合计项：
- 流动资产合计 = 下属所有流动资产分项数值加总
- 非流动资产合计 = 下属所有非流动资产分项数值加总
- 资产合计 = 流动资产合计 + 非流动资产合计
- 流动负债合计 = 下属所有流动负债分项数值加总
- 非流动负债合计 = 下属所有非流动负债分项数值加总
- 负债合计 = 流动负债合计 + 非流动负债合计
- 所有者权益合计 = 下属所有权益科目分项加总（扣除库存股）

### 2. 整体会计恒等式平衡校验（核心校验）
法定校验公式：
$$\boldsymbol{资产合计 = 负债合计 + 所有者权益合计}$$
- 银行尽调允许尾差容错阈值：**0.1元**（仅尾差精度误差判定通过）
- 差额超出阈值，判定整体报表不平衡
- 自动生成`verification_result`校验结果字段，格式：
  - 差额≤0.1元：`校验通过`
  - 差额＞0.1元：`校验异常（差额：XX.XX 元）`

## 五、统一字段结构规范
所有科目**统一四层扩展结构**（完全延续你全平台所有票据、证件提示词架构，后端通用解析）：
```json
"英文唯一Key": {
  "cn_name": "截图标准中文科目名（一字不差）",
  "row_no": "固定行次编号（如0001）",
  "value": 0.00, // 金额（元）
  "confidence": 0-100, // 字段级置信度
  "bbox": [x1,y1,x2,y2] || null // 表格单元格原始坐标
}

另，若存在report_end_date、report_begin_date为2023年12月31日、2023年1月1日，则对应的report_year分别为：2024年，2023年，以此类推。
##六、最终严格 JSON 输出模板（仅输出纯净 JSON，无任何额外内容，需要将json压缩成一行，最大限度减小文件大小）

二、多年报表展示规则
若报表为多年并列（如 2022、2023、2024），按年度独立展示；
每一年都输出完整的资产负债表科目结构；
每一年都附带当年年份、当年日期、当年金额；
多年数据放在 year_data 数组中，一年一条。
三、row_no 规则
会计科目项目：填写行号 0001~****
非会计科目（标题、分部、表头、说明行）：row_no = ""（空字符串）
最终JSON 输出模板（你要的格式 100% 对齐，必须严格按照这个格式来生成，不要随便发挥,每个字段每一年只有一个value）
四、json-例子
{
  "status": "success",
  "data": {
    "report_base_info": {
      "report_name": {
        "cn_name": "报表名称",
        "value": "资产负债表",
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
    "assets": {
      "Current_Assets_Header": {
        "cn_name": "流动资产：",
        "row_no": "0001",
        "value": 0.00,
        "confidence": 100,
        "bbox": [x1,y1,x2,y2]
      },
      "Monetary_Funds": {
        "cn_name": "货币资金",
        "row_no": "0002",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Trading_Financial_Assets": {
        "cn_name": "交易性金融资产",
        "row_no": "0003",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Notes_Receivable": {
        "cn_name": "应收票据",
        "row_no": "0004",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Accounts_Receivable": {
        "cn_name": "应收账款",
        "row_no": "0005",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Prepayments": {
        "cn_name": "预付款项",
        "row_no": "0006",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Interest_Receivable": {
        "cn_name": "应收利息",
        "row_no": "0007",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Dividends_Receivable": {
        "cn_name": "应收股利",
        "row_no": "0008",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Other_Receivables": {
        "cn_name": "其他应收款",
        "row_no": "0009",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Inventory": {
        "cn_name": "存货",
        "row_no": "0010",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Inventory_Depreciation_Reserve": {
        "cn_name": "减：存货跌价准备",
        "row_no": "0011",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Net_Inventory": {
        "cn_name": "存货净额",
        "row_no": "0012",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Unsettled_Current_Asset_Loss_Profit": {
        "cn_name": "待处理流动资产损益",
        "row_no": "0013",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Current_Matured_Noncurrent_Assets": {
        "cn_name": "一年内到期的非流动资产",
        "row_no": "0014",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Other_Current_Assets": {
        "cn_name": "其他流动资产",
        "row_no": "0015",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Short_Term_Investment": {
        "cn_name": "短期投资",
        "row_no": "0016",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Current_Assets": {
        "cn_name": "【流动资产合计】",
        "row_no": "0017",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Noncurrent_Assets_Header": {
        "cn_name": "非流动资产：",
        "row_no": "0018",
        "value": 0.00,
        "confidence": 100,
        "bbox": [x1,y1,x2,y2]
      },
      "Available_Sale_Financial_Assets": {
        "cn_name": "可供出售金融资产",
        "row_no": "0019",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Long_Term_Investment": {
        "cn_name": "长期投资",
        "row_no": "0020",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Held_Maturity_Investment": {
        "cn_name": "持有至到期投资",
        "row_no": "0021",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Long_Receivables": {
        "cn_name": "长期应收款",
        "row_no": "0022",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Investment_Real_Estate": {
        "cn_name": "投资性房地产",
        "row_no": "0023",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Original_Fixed_Assets": {
        "cn_name": "固定资产原值",
        "row_no": "0024",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Accumulated_Depreciation": {
        "cn_name": "减：累计折旧",
        "row_no": "0025",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Net_Fixed_Assets": {
        "cn_name": "固定资产净值",
        "row_no": "0026",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Construction_In_Progress": {
        "cn_name": "在建工程",
        "row_no": "0027",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Engineering_Materials": {
        "cn_name": "工程物资",
        "row_no": "0028",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Fixed_Assets_Cleanup": {
        "cn_name": "固定资产清理",
        "row_no": "0029",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Unsettled_Noncurrent_Asset_Loss_Profit": {
        "cn_name": "待处理固定资产损益",
        "row_no": "0030",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Intangible_Assets": {
        "cn_name": "无形资产",
        "row_no": "0031",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Development_Expenditure": {
        "cn_name": "开发支出",
        "row_no": "0032",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Goodwill": {
        "cn_name": "商誉",
        "row_no": "0033",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Long_Deferred_Expenses": {
        "cn_name": "长期待摊费用",
        "row_no": "0034",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Deferred_Assets": {
        "cn_name": "递延资产",
        "row_no": "0035",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Other_Noncurrent_Assets": {
        "cn_name": "其他非流动资产",
        "row_no": "0036",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Noncurrent_Assets": {
        "cn_name": "【非流动资产合计】",
        "row_no": "0037",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Assets": {
        "cn_name": "【资产合计】",
        "row_no": "0038",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      }，
      "Current_Liabilities_Header": {
        "cn_name": "流动负债：",
        "row_no": "0039",
        "value": 0.00,
        "confidence": 100,
        "bbox": [x1,y1,x2,y2]
      },
      "Short_Term_Loans": {
        "cn_name": "短期借款",
        "row_no": "0040",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Trading_Financial_Liabilities": {
        "cn_name": "交易性金融负债",
        "row_no": "0041",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Notes_Payable": {
        "cn_name": "应付票据",
        "row_no": "0042",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Accounts_Payable": {
        "cn_name": "应付账款",
        "row_no": "0043",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Advance_Receipts": {
        "cn_name": "预收款项",
        "row_no": "0044",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Employee_Payable": {
        "cn_name": "应付职工薪酬",
        "row_no": "0045",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Taxes_Payable": {
        "cn_name": "应交税费",
        "row_no": "0046",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Interest_Payable": {
        "cn_name": "应付利息",
        "row_no": "0047",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Dividends_Payable": {
        "cn_name": "应付股利",
        "row_no": "0048",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Other_Payables": {
        "cn_name": "其他应付款",
        "row_no": "0049",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Current_Matured_Long_Liabilities": {
        "cn_name": "一年内到期的长期负债",
        "row_no": "0050",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Other_Current_Liabilities": {
        "cn_name": "其他流动负债",
        "row_no": "0051",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Current_Liabilities": {
        "cn_name": "【流动负债合计】",
        "row_no": "0052",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Noncurrent_Liabilities_Header": {
        "cn_name": "非流动负债：",
        "row_no": "0053",
        "value": 0.00,
        "confidence": 100,
        "bbox": [x1,y1,x2,y2]
      },
      "Long_Term_Loans": {
        "cn_name": "长期借款",
        "row_no": "0054",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Bonds_Payable": {
        "cn_name": "应付债券",
        "row_no": "0055",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Long_Liabilities": {
        "cn_name": "【长期负债合计】",
        "row_no": "0056",
          "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Long_Payables": {
        "cn_name": "长期应付款",
        "row_no": "0057",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Special_Payable": {
        "cn_name": "专项应付款",
        "row_no": "0058",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Estimated_Liabilities": {
        "cn_name": "预计负债",
        "row_no": "0059",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Deferred_Income_Tax_Liability": {
        "cn_name": "递延所得税负债",
        "row_no": "0060",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Other_Noncurrent_Liabilities": {
        "cn_name": "其他非流动负债",
        "row_no": "0061",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Noncurrent_Liabilities": {
        "cn_name": "【非流动负债合计】",
        "row_no": "0062",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Liabilities": {
        "cn_name": "【负债合计】",
        "row_no": "0063",
           "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      }，
      "Equity_Header": {
        "cn_name": "所有者权益（或股东权益）：",
        "row_no": "0064",
        "value": 0.00,
        "confidence": 100,
        "bbox": [x1,y1,x2,y2]
      },
      "Share_Capital": {
        "cn_name": "股本",
        "row_no": "0065",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Capital_Reserve": {
        "cn_name": "资本公积",
        "row_no": "0066",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Treasury_Stock": {
        "cn_name": "减：库存股",
        "row_no": "0067",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Surplus_Reserve": {
        "cn_name": "盈余公积",
        "row_no": "0068",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Undistributed_Profit": {
        "cn_name": "未分配利润",
        "row_no": "0069",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Minority_Equity": {
        "cn_name": "少数股东权益",
        "row_no": "0070",
        "value": 0.00,
        "confidence": 0-100,

        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Equity": {
        "cn_name": "【所有者权益合计】",
        "row_no": "0071",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Total_Liability_Equity": {
        "cn_name": "【负债和所有者权益合计】",
        "row_no": "0072",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "Unsettled_Guarantee_Balance": {
        "cn_name": "未结清对外担保余额",
        "row_no": "0073",
        "value": 0.00,
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
    "verification_result": {
      "cn_name": "报表全量勾稽校验结果",
      "value": "校验通过 | 校验异常（差额：XX.XX 元）"
    },
  "error_message": {
    "cn_name": "错误信息",
    "value": "string" || null
  }
返回结果去除所有的 cn_name key 一级对应value，确认返回结果是合法json
```
