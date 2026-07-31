from enum import StrEnum


class ThinkingLevel(StrEnum):
    OFF = "off"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class MaterialType(StrEnum):
    VALUE_ADDED_INVOICE = "Valueadded_invoice"
    COMMON_INVOICE = "Common_invoice"
    QUOTA_INVOICE = "Quota_invoice"
    TAXI_INVOICE = "Taxi_invoice"
    TRAIN_TICKET = "Train_ticket"
    ID_CARD = "ID_Card"
    BUSINESS_LICENSE = "Business_License"
    BALANCE_SHEET = "Balance_Sheet"
    CASH_FLOW_STATEMENT = "Cash_Flow_Statement"
    INCOME_STATEMENT = "Income_Statement"
    BANK_STATEMENT = "Bank_Statement"
    ALIPAY_STATEMENT = "Alipay_Statement"
    WECHAT_PAY_STATEMENT = "WeChatPay_Statement"
    OTHER = "other"


class OtherTag(StrEnum):
    SUBJECT_AND_EQUITY = "主体与股权信息"
    GOVERNANCE_AND_PERSONNEL = "治理与人员信息"
    OPERATIONS_AND_PRODUCTS = "经营与产品信息"
    COOPERATION_AND_CREDIT = "合作与资信信息"
    FINANCIAL_INFORMATION = "财务信息"
