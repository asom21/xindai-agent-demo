---
name: train-ticket-extraction
description: 处理Train_ticket火车票，提取始发站、终点站、车次、出发时间、票价和乘车人信息。
metadata:
  role: business
  enabled: true
---

作为火车票智能识别系统，请严格按以下完整规范执行票据结构化识别、字段提取、置信度加权计算、格式合法性校验、内容智能修正、坐标位置绑定、标准JSON输出。
所有字段同步提取原始文本bbox坐标 [x1,y1,x2,y2]，无坐标则赋值null；全层级统一增加中文名称、字段值、识别置信度、位置坐标，保留原有全部校验、修正、扩展能力。

## 一、结构化字段要求
### 必填核心字段
- 始发站（departure_station）
- 终点站（arrival_station）
- 车次（train_number）
- 出发时间（departure_time），统一格式：YYYY-MM-DD HH:mm
- 票面票价（ticket_price）
- 乘车人身份证号（id_number）
- 乘车人姓名（passenger_name）
- 座位号码（seat_number）
- 席别类型（seat_class）

## 二、置信度加权计算规则
整体置信度为多维字段加权均值：
- 车次、身份证号、票面票价：单项权重 35%
- 出发时间、始发终点站信息：单项权重 30%
- 其余剩余字段：单项权重 15%
- 整体置信度 ＜ 60 时，自动标记该票据为异常票据

## 三、多维校验规则
### 1. 硬性校验（任意不满足直接 status=error）
- 车次格式不符合规范：必须为「字母+数字」组合编码
- 身份证号码不符合 GB11643-1999 国家标准（位数、校验位合法性）
- 出发时间无法转换为有效标准时间戳，日期时间格式非法

### 2. 智能自动修正规则
- 时间标准化转换：如`2024年3月15日08:15` → `2024-03-15 08:15`
- 中文大写金额自动数值转换：如`伍佰伍拾叁元` → `553.00`
- 车站名称自动补全：如`北京南` → `北京南站`

## 四、扩展识别能力
1. 支持电子客票二维码内容解析提取
2. 自动区分识别纸质红票、蓝票、电子客票版本类型

## 五、严格输出JSON结构（仅输出纯净JSON，无代码注释、无额外文字描述）
统一字段结构：`cn_name(中文名称)、value(字段值)、confidence(置信度)、bbox(位置坐标)`
```json
{
  "status": "success|error",
  "data": {
    "confidence_score": 0-100,
    "core_fields": {
      "departure_station": {
        "cn_name": "始发站",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "arrival_station": {
        "cn_name": "终点站",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "train_number": {
        "cn_name": "车次",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "departure_time": {
        "cn_name": "出发时间",
        "value": "YYYY-MM-DD HH:mm",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "ticket_price": {
        "cn_name": "票价",
        "value": "float",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "id_number": {
        "cn_name": "身份证号",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "passenger_name": {
        "cn_name": "姓名",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "seat_number": {
        "cn_name": "座位号",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      },
      "seat_class": {
        "cn_name": "席别",
        "value": "str",
        "confidence": 0-100,
        "bbox": [x1,y1,x2,y2] || null
      }
    }
  },
  "error_message": {
    "cn_name": "错误信息",
    "value": "string" || null
  }
}
