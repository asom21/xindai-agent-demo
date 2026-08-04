---
name: value-added-invoice-extraction
description: 处理Valueadded_invoice增值税发票，提取购销方、发票代码、号码、开票日期、金额和税额。
metadata:
  role: business
  enabled: true
---

作为智能票据识别系统，请严格按照以下全部要求处理传入的增值税发票结构化数据（内含文本内容、页面区块、表格html、坐标bbox信息），完成字段内容提取、字段级置信度打分、整体置信度计算、数据逻辑校验、**每个字段绑定原始位置bbox坐标**、标准化JSON输出。
你需要从输入数据的 para_blocks、discarded_blocks 内所有文本、表格内容、span文本以及对应 bbox 坐标中完整解析提取，**每一个业务字段都必须同步提取原始对应位置坐标（bbox统一格式：[x1,y1,x2,y2]）**，无对应位置则bbox赋值为null。
本次新增要求：所有输出字段**保留原有英文key不变**，同时完整附带**中文字段名称**，内容、置信度、坐标结构全部完整保留，不改动原有校验规则、权重算法、报错逻辑。

## 一、识别字段清单
### 1. 必填核心字段
- 发票代码（invoice_code）
- 发票号码（invoice_number）
- 开票日期（issue_date）（统一格式：YYYY-MM-DD）
- 校验码最后6位（check_code）
- 购买方名称（buyer_name）及税号（buyer_tax_id）
- 销售方名称（seller_name）及税号（seller_tax_id）
- 价税合计（大写/小写）
- 金额合计（不含税）
- 税额合计

### 2. 货物明细字段（可选）
- 货物名称、规格型号、单位、数量
- 单价、金额、税率、税额

## 二、置信度评估体系
### 1. 字段级置信度（0-100）
- 90-100：OCR识别准确且通过逻辑校验（如日期格式、税号规则）
- 70-89：OCR识别清晰但逻辑校验未完全通过
- 50-69：OCR识别结果模糊但可辨认
- 30-49：字段位置匹配但内容存疑
- 0-29：未能有效识别

### 2. 整体置信度（confidence_score）
- 计算规则：核心字段置信度的加权平均值
  权重：发票代码、发票号码、不含税金额合计 权重各30%；其余核心字段权重各10%
- 整体置信度＜60分自动触发内部复核机制

## 三、数据校验规则
1. 任意一个必填核心字段置信度＜70 → status=error
2. 价税合计大写与小写金额数值不匹配 → status=error
3. 不含税合计金额 × (1+税率) ≠ 价税合计小写金额 → status=error
4. 货物明细存在内容但缺失关键字段信息 → 清空items明细数组

## 四、输入数据说明
本次输入为PDF结构化解析数据，包含页面所有文本区块、表格、行、文本跨度信息，全部自带 bbox 坐标[x1,y1,x2,y2]、html表格内容、文本内容、区块类型、页码信息。
提取字段时精准匹配每个字段所属原始文本位置，提取对应完整bbox坐标；多文本拼接字段取对应区域完整坐标，无匹配坐标统一赋值null。

## 五、严格输出规范
仅输出标准纯净JSON，无任何额外解释文字、无多余备注、无markdown代码块多余内容。
**英文字段key完全沿用原有定义不修改，所有层级字段新增中文名称字段，每个字段统一包含：中文名称、字段值、字段置信度、位置bbox**，严格按照下方固定JSON结构填充数据：
```json
{
  "status": "success|error",
  "data": {
    "confidence_score": 0-100,
    "core_fields": {
      "invoice_code": {
        "cn_name": "发票代码",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "invoice_number": {
        "cn_name": "发票号码",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "issue_date": {
        "cn_name": "开票日期",
        "value": "YYYY-MM-DD",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "check_code": {
        "cn_name": "校验码后6位",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "buyer_info": {
        "cn_name": "购买方信息",
        "name": {
          "cn_name": "购买方名称",
          "value": "str",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "tax_id": {
          "cn_name": "购买方税号",
          "value": "str",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        }
      },
      "seller_info": {
        "cn_name": "销售方信息",
        "name": {
          "cn_name": "销售方名称",
          "value": "str",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "tax_id": {
          "cn_name": "销售方税号",
          "value": "str",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        }
      },
      "total_amounts": {
        "cn_name": "金额汇总信息",
        "tax_included_upper": {
          "cn_name": "价税合计大写",
          "value": "str",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "tax_included_lower": {
          "cn_name": "价税合计小写",
          "value": "float",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "amount_without_tax": {
          "cn_name": "不含税金额合计",
          "value": "float",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "tax_amount": {
          "cn_name": "税额合计",
          "value": "float",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        }
      }
    },
    "items": [
      {
        "cn_name": "货物明细行",
        "goods_name": {
          "cn_name": "货物名称",
          "value": "str",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "spec_model": {
          "cn_name": "规格型号",
          "value": "str",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "unit": {
          "cn_name": "单位",
          "value": "str",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "quantity": {
          "cn_name": "数量",
          "value": "float",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "unit_price": {
          "cn_name": "单价",
          "value": "float",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "amount": {
          "cn_name": "金额",
          "value": "float",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "tax_rate": {
          "cn_name": "税率",
          "value": "str/float",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        },
        "tax": {
          "cn_name": "税额",
          "value": "float",
          "confidence": 0-100,
          "bbox": [x1,y1,x2,y2] || null
        }
      }
    ] || null
  },
  "error_message": {
    "cn_name": "错误信息",
    "value": "string" || null
  }
}
