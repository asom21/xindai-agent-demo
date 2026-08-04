import re
import warnings
from collections.abc import Collection, Sequence
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from typing import cast

import pytest
import yaml
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai_harness.skills import Skills
from pytest import MonkeyPatch

from app.runtime import skills as skills_module
from app.runtime.skills import SkillRegistry

EXPECTED_SKILLS = {
    "document-type-routing",
    "balance-sheet-extraction",
    "business-license",
    "cash-flow-statement-extraction",
    "income-statement-extraction",
    "account-statement-extraction",
    "id-card-extraction",
    "other-material-handling",
    "train-ticket-extraction",
    "taxi-invoice-extraction",
    "quota-invoice-extraction",
    "common-invoice-extraction",
    "value-added-invoice-extraction",
}

IMPORTED_INVOICE_SKILLS = {
    "train-ticket-extraction": (
        "处理Train_ticket火车票，提取始发站、终点站、车次、出发时间、票价和乘车人信息。",
        "9a41a0f3e2e7ff9d69b525f937744ada0ceac018a11dc10aabeca8bc76a4f6a6",
    ),
    "taxi-invoice-extraction": (
        "处理Taxi_invoice出租车发票，提取发票代码、号码、运营单位、车牌、日期、时间和金额。",
        "7058cd03e300d006b8e7833419f6a370ff39af089774cb964bb23cb444087760",
    ),
    "quota-invoice-extraction": (
        "处理Quota_invoice定额发票，提取发票代码、号码、票面金额并执行票面校验。",
        "b51930fa3f9c24246610d2afdfb0110f1f06327437862fa12c4f5c85cc2a52ef",
    ),
    "common-invoice-extraction": (
        "处理Common_invoice增值税普通发票，提取购销方、发票号码、商品明细、金额和税额。",
        "1c5b19b729346be2ba630100eddb18be7026ddaaed895a58f7418036bc9bf9e5",
    ),
    "value-added-invoice-extraction": (
        "处理Valueadded_invoice增值税发票，提取购销方、发票代码、号码、开票日期、金额和税额。",
        "10cc1fc0d53cbdf8396bceb71fc8c786bba7cfd76caa1d0817702bb5b5d954f5",
    ),
}

ORIGINAL_BUSINESS_SKILL_BODY_HASHES = {
    "balance-sheet-extraction": (
        "39d10e1e3f1d66cf9d7c390a3e8e6c74809398580c84f9e525352d47a16d07e5"
    ),
    "cash-flow-statement-extraction": (
        "8565fa946d4399c6203ad1b0431dc791f3fdaf19e0eb3e9b0037c2e23eb2f03a"
    ),
    "income-statement-extraction": (
        "10f095ba88899d942a8b80848650c1fef8cae83a725db39375495461a1d58ca1"
    ),
    "account-statement-extraction": (
        "dbe5915e64de413c99e569951cdf12b76e8eecb01154456c633717b1ea102d1c"
    ),
    "other-material-handling": (
        "469e2eb798f80cf564a697d4ecf6cfb4129503ef08b2cdcb666d57bb8916c569"
    ),
}

MATERIAL_TYPES = {
    "Valueadded_invoice",
    "Common_invoice",
    "Quota_invoice",
    "Taxi_invoice",
    "Train_ticket",
    "ID_Card",
    "Business_License",
    "Balance_Sheet",
    "Cash_Flow_Statement",
    "Income_Statement",
    "Bank_Statement",
    "Alipay_Statement",
    "WeChatPay_Statement",
    "other",
}

OTHER_TAGS = {
    "主体与股权信息",
    "治理与人员信息",
    "经营与产品信息",
    "合作与资信信息",
    "财务信息",
}

BALANCE_SHEET_ROWS = (
    ("0001", "流动资产：", "Current_Assets_Header"),
    ("0002", "货币资金", "Monetary_Funds"),
    ("0003", "交易性金融资产", "Trading_Financial_Assets"),
    ("0004", "应收票据", "Notes_Receivable"),
    ("0005", "应收账款", "Accounts_Receivable"),
    ("0006", "预付款项", "Prepayments"),
    ("0007", "应收利息", "Interest_Receivable"),
    ("0008", "应收股利", "Dividends_Receivable"),
    ("0009", "其他应收款", "Other_Receivables"),
    ("0010", "存货", "Inventory"),
    ("0011", "减：存货跌价准备", "Inventory_Depreciation_Reserve"),
    ("0012", "存货净额", "Net_Inventory"),
    ("0013", "待处理流动资产损益", "Unsettled_Current_Asset_Loss_Profit"),
    ("0014", "一年内到期的非流动资产", "Current_Matured_Noncurrent_Assets"),
    ("0015", "其他流动资产", "Other_Current_Assets"),
    ("0016", "短期投资", "Short_Term_Investment"),
    ("0017", "【流动资产合计】", "Total_Current_Assets"),
    ("0018", "非流动资产：", "Noncurrent_Assets_Header"),
    ("0019", "可供出售金融资产", "Available_Sale_Financial_Assets"),
    ("0020", "长期投资", "Long_Term_Investment"),
    ("0021", "持有至到期投资", "Held_Maturity_Investment"),
    ("0022", "长期应收款", "Long_Receivables"),
    ("0023", "投资性房地产", "Investment_Real_Estate"),
    ("0024", "固定资产原值", "Original_Fixed_Assets"),
    ("0025", "减：累计折旧", "Accumulated_Depreciation"),
    ("0026", "固定资产净值", "Net_Fixed_Assets"),
    ("0027", "在建工程", "Construction_In_Progress"),
    ("0028", "工程物资", "Engineering_Materials"),
    ("0029", "固定资产清理", "Fixed_Assets_Cleanup"),
    ("0030", "待处理固定资产损益", "Unsettled_Noncurrent_Asset_Loss_Profit"),
    ("0031", "无形资产", "Intangible_Assets"),
    ("0032", "开发支出", "Development_Expenditure"),
    ("0033", "商誉", "Goodwill"),
    ("0034", "长期待摊费用", "Long_Deferred_Expenses"),
    ("0035", "递延资产", "Deferred_Assets"),
    ("0036", "其他非流动资产", "Other_Noncurrent_Assets"),
    ("0037", "【非流动资产合计】", "Total_Noncurrent_Assets"),
    ("0038", "【资产合计】", "Total_Assets"),
    ("0039", "流动负债：", "Current_Liabilities_Header"),
    ("0040", "短期借款", "Short_Term_Loans"),
    ("0041", "交易性金融负债", "Trading_Financial_Liabilities"),
    ("0042", "应付票据", "Notes_Payable"),
    ("0043", "应付账款", "Accounts_Payable"),
    ("0044", "预收款项", "Advance_Receipts"),
    ("0045", "应付职工薪酬", "Employee_Payable"),
    ("0046", "应交税费", "Taxes_Payable"),
    ("0047", "应付利息", "Interest_Payable"),
    ("0048", "应付股利", "Dividends_Payable"),
    ("0049", "其他应付款", "Other_Payables"),
    ("0050", "一年内到期的长期负债", "Current_Matured_Long_Liabilities"),
    ("0051", "其他流动负债", "Other_Current_Liabilities"),
    ("0052", "【流动负债合计】", "Total_Current_Liabilities"),
    ("0053", "非流动负债：", "Noncurrent_Liabilities_Header"),
    ("0054", "长期借款", "Long_Term_Loans"),
    ("0055", "应付债券", "Bonds_Payable"),
    ("0056", "【长期负债合计】", "Total_Long_Liabilities"),
    ("0057", "长期应付款", "Long_Payables"),
    ("0058", "专项应付款", "Special_Payable"),
    ("0059", "预计负债", "Estimated_Liabilities"),
    ("0060", "递延所得税负债", "Deferred_Income_Tax_Liability"),
    ("0061", "其他非流动负债", "Other_Noncurrent_Liabilities"),
    ("0062", "【非流动负债合计】", "Total_Noncurrent_Liabilities"),
    ("0063", "【负债合计】", "Total_Liabilities"),
    ("0064", "所有者权益（或股东权益）：", "Equity_Header"),
    ("0065", "股本", "Share_Capital"),
    ("0066", "资本公积", "Capital_Reserve"),
    ("0067", "减：库存股", "Treasury_Stock"),
    ("0068", "盈余公积", "Surplus_Reserve"),
    ("0069", "未分配利润", "Undistributed_Profit"),
    ("0070", "少数股东权益", "Minority_Equity"),
    ("0071", "【所有者权益合计】", "Total_Equity"),
    ("0072", "【负债和所有者权益合计】", "Total_Liability_Equity"),
    ("0073", "未结清对外担保余额", "Unsettled_Guarantee_Balance"),
)

CASH_FLOW_ROWS = (
    ("0001", "一、经营活动产生的现金流量：", "Operating_Cash_Flow_Header"),
    ("0002", "销售商品、提供劳务收到的现金", "Cash_From_Sales_Goods"),
    ("0003", "收到的税费返还", "Tax_Refund_Cash"),
    ("0004", "收到其他与经营活动有关的现金", "Other_Operating_Inflow_Cash"),
    ("0005", "经营活动现金流入小计", "Total_Operating_Inflow"),
    ("0006", "购买商品、接受劳务支付的现金", "Cash_Paid_For_Purchase"),
    ("0007", "支付给职工以及为职工支付的现金", "Cash_Paid_For_Employees"),
    ("0008", "支付的各项税费", "Taxes_Paid_Cash"),
    ("0009", "支付其他与经营活动有关的现金", "Other_Operating_Outflow_Cash"),
    ("0010", "经营活动现金流出小计", "Total_Operating_Outflow"),
    ("0011", "经营活动产生的现金流量净额", "Net_Operating_Cash_Flow"),
    ("0012", "二、投资活动产生的现金流量：", "Investment_Cash_Flow_Header"),
    ("0013", "收回投资收到的现金", "Cash_From_Investment_Recovery"),
    ("0014", "取得投资收益收到的现金", "Cash_From_Investment_Income"),
    (
        "0015",
        "处置固定资产、无形资产和其他长期资产收回的现金净额",
        "Cash_From_Noncurrent_Asset_Disposal",
    ),
    ("0016", "处置子公司及其他营业单位收到的现金净额", "Cash_From_Subsidiary_Disposal"),
    ("0017", "收到其他与投资活动有关的现金", "Other_Investment_Inflow_Cash"),
    ("0018", "投资活动现金流入小计", "Total_Investment_Inflow"),
    (
        "0019",
        "购建固定资产、无形资产和其他长期资产支付的现金",
        "Cash_Paid_For_Noncurrent_Asset",
    ),
    ("0020", "投资支付的现金", "Cash_Paid_For_Investment"),
    (
        "0021",
        "取得子公司及其他营业单位支付的现金净额",
        "Cash_Paid_For_Subsidiary_Acquisition",
    ),
    ("0022", "支付其他与投资活动有关的现金", "Other_Investment_Outflow_Cash"),
    ("0023", "投资活动现金流出小计", "Total_Investment_Outflow"),
    ("0024", "投资活动产生的现金流量净额", "Net_Investment_Cash_Flow"),
    ("0025", "三、筹资活动产生的现金流量：", "Financing_Cash_Flow_Header"),
    ("0026", "吸收投资收到的现金", "Cash_From_Capital_Injection"),
    ("0027", "取得借款收到的现金", "Cash_From_Loan_Borrowing"),
    ("0028", "收到其他与筹资活动有关的现金", "Other_Financing_Inflow_Cash"),
    ("0029", "筹资活动现金流入小计", "Total_Financing_Inflow"),
    ("0030", "偿还债务支付的现金", "Cash_Paid_For_Debt_Repayment"),
    (
        "0031",
        "分配股利、利润或偿付利息支付的现金",
        "Cash_Paid_For_Dividend_Interest",
    ),
    ("0032", "支付其他与筹资活动有关的现金", "Other_Financing_Outflow_Cash"),
    ("0033", "筹资活动现金流出小计", "Total_Financing_Outflow"),
    ("0034", "筹资活动产生的现金流量净额", "Net_Financing_Cash_Flow"),
    ("0035", "四、汇率变动对现金及现金等价物的影响", "Exchange_Rate_Effect"),
    ("0036", "五、现金及现金等价物净增加额", "Net_Increase_Cash_Equivalent"),
)

INCOME_STATEMENT_ROWS = (
    ("0001", "一、营业收入", "Operating_Revenue"),
    ("0002", "减：营业成本", "Operating_Cost"),
    ("0003", "营业税金及附加", "Business_Tax_Surcharges"),
    ("0004", '二、主营业务经营利润（亏损以"-"号表示）', "Main_Business_Profit"),
    ("0005", "减：销售费用", "Selling_Expenses"),
    ("0006", "管理费用", "Administrative_Expenses"),
    ("0007", '财务费用(收益以"-"号填列)', "Financial_Expenses"),
    ("0008", "其中：利息收入", "Interest_Income"),
    ("0009", "其中：利息支出", "Interest_Expense"),
    ("0010", "其中：银行手续费支出", "Bank_Handling_Fee"),
    ("0011", "资产减值损失", "Asset_Impairment_Loss"),
    ("0012", '加：公允价值变动净收益（净损失以"-"号填列）', "Fair_Value_Change_Income"),
    ("0013", '投资收益(净损失以"-"号填列)', "Investment_Income"),
    ("0014", "其中：对联营企业和合营企业的投资收益", "Associated_Invest_Income"),
    ("0015", '三、营业利润（亏损以"-"号填列）', "Operating_Profit"),
    ("0016", "加：营业外收入", "Non_Operating_Income"),
    ("0017", "减：营业外支出", "Non_Operating_Expense"),
    (
        "0018",
        '其中：非流动资产处置净损失（净收益以"-"填列）',
        "Non_Current_Asset_Disposal_Loss",
    ),
    ("0019", '四、利润总额（亏损总额以"-"号填列）', "Total_Profit"),
    ("0020", "减：所得税费用", "Income_Tax_Expense"),
    ("0021", '五、净利润（净亏损以"-"号填列）', "Net_Profit"),
    ("0022", "六、每股收益", "Per_Share_Income"),
    ("0023", "（一）基本每股收益", "Basic_Per_Share_Income"),
    ("0024", "（二）稀释每股收益", "Diluted_Per_Share_Income"),
)

FINANCIAL_ROW_CONTRACTS = {
    "balance-sheet-extraction": BALANCE_SHEET_ROWS,
    "cash-flow-statement-extraction": CASH_FLOW_ROWS,
    "income-statement-extraction": INCOME_STATEMENT_ROWS,
}

# Canonical rule: strip the four original table cells, join each row as
# row_no<TAB>label<TAB>field_id<TAB>synonyms, then join rows with LF in source order.
# These hashes are independent of the cleaned Skill Markdown around the original four columns.
FINANCIAL_ROW_CANONICAL_HASHES = {
    "balance-sheet-extraction": "3e5a17085b7f2c0399bd23cddd3883319f6bb740abcde1602767c38ec9bcfd7b",
    "cash-flow-statement-extraction": (
        "d0fa9324443c2c7a20db0bb81fc1fb110b97682207284bf72085f8bfa7c05655"
    ),
    "income-statement-extraction": (
        "e6c63ff70718fe5bfdd3da82e52e4ca5a528e05acc7f6609735dd56453628952"
    ),
}

FINANCIAL_CONFIDENCE_CONTRACTS = {
    "balance-sheet-extraction": (
        "核心合计类科目",
        "资产合计、负债合计、所有者权益合计任一低于 70",
    ),
    "cash-flow-statement-extraction": (
        "核心净额类科目",
        "经营活动现金流量净额、投资活动现金流量净额、筹资活动现金流量净额、"
        "现金及现金等价物净增加额任一低于 70",
    ),
    "income-statement-extraction": (
        "核心利润合计类科目",
        "营业利润、利润总额、净利润任一低于 70",
    ),
}

FINANCIAL_FORMULAS = {
    "balance-sheet-extraction": (
        "流动资产合计 = 下属所有流动资产分项数值加总",
        "非流动资产合计 = 下属所有非流动资产分项数值加总",
        "资产合计 = 流动资产合计 + 非流动资产合计",
        "流动负债合计 = 下属所有流动负债分项数值加总",
        "非流动负债合计 = 下属所有非流动负债分项数值加总",
        "负债合计 = 流动负债合计 + 非流动负债合计",
        "所有者权益合计 = 下属所有权益科目分项加总（扣除库存股）",
        "资产合计 = 负债合计 + 所有者权益合计",
    ),
    "cash-flow-statement-extraction": (
        "经营活动现金流入小计 = 各项经营现金流入项目加总",
        "经营活动现金流出小计 = 各项经营现金流出项目加总",
        "经营活动现金流量净额 = 经营活动现金流入小计 - 经营活动现金流出小计",
        "投资活动现金流入小计 = 各项投资现金流入项目加总",
        "投资活动现金流出小计 = 各项投资现金流出项目加总",
        "投资活动现金流量净额 = 投资活动现金流入小计 - 投资活动现金流出小计",
        "筹资活动现金流入小计 = 各项筹资现金流入项目加总",
        "筹资活动现金流出小计 = 各项筹资现金流出项目加总",
        "筹资活动现金流量净额 = 筹资活动现金流入小计 - 筹资活动现金流出小计",
        "现金及现金等价物净增加额 = 经营活动现金流净额 + 投资活动现金流净额 + "
        "筹资活动现金流净额 + 汇率变动对现金的影响",
    ),
    "income-statement-extraction": (
        "主营业务经营利润 = 营业收入 - 营业成本 - 营业税金及附加",
        "营业利润 = 主营业务经营利润 - 销售费用 - 管理费用 - 财务费用 - "
        "资产减值损失 + 公允价值变动净收益 + 投资收益",
        "利润总额 = 营业利润 + 营业外收入 - 营业外支出",
        "净利润 = 利润总额 - 所得税费用",
    ),
}

TABLE_ROW_PATTERN = re.compile(
    r"^\|\s*(\d{4})\s*\|\s*(.*?)\s*\|\s*`?([A-Za-z][A-Za-z0-9_]*)`?\s*\|"
    r"\s*(.*?)\s*\|",
    re.MULTILINE,
)

ALLOWED_SECTIONS = {
    "current_assets",
    "noncurrent_assets",
    "current_liabilities",
    "noncurrent_liabilities",
    "equity",
    "balance_sheet_reconciliation",
    "operating_cash_flow",
    "investing_cash_flow",
    "financing_cash_flow",
    "cash_reconciliation",
    "income_statement",
    "other",
}
ALLOWED_CALCULATION_ROLES = {"header", "component", "subtotal", "total", "memo"}


@pytest.fixture
def skill_root() -> Path:
    return Path(__file__).resolve().parents[2] / "skills" / "fetch"


def _read_skill(skill_root: Path, skill_id: str) -> str:
    return (skill_root / skill_id / "SKILL.md").read_text(encoding="utf-8")


def _frontmatter(content: str) -> dict[str, object]:
    assert content.startswith("---\n")
    frontmatter_text = content.split("---", maxsplit=2)[1]
    parsed = cast(dict[str, object], yaml.safe_load(frontmatter_text))
    assert isinstance(parsed, dict)
    return parsed


def _skill_body(content: str) -> str:
    assert content.startswith("---\n")
    return content.split("---", maxsplit=2)[2].strip()


def _raw_skill_body(content: str) -> str:
    assert content.startswith("---\n")
    raw_body = content.split("---", maxsplit=2)[2]
    assert raw_body.startswith("\n\n")
    return raw_body.removeprefix("\n\n")


def test_business_skill_bodies_match_the_approved_originals(skill_root: Path) -> None:
    for skill_id, expected_hash in ORIGINAL_BUSINESS_SKILL_BODY_HASHES.items():
        body = _skill_body(_read_skill(skill_root, skill_id))
        assert sha256(body.encode("utf-8")).hexdigest() == expected_hash


def test_imported_invoice_skills_preserve_source_bodies_and_runtime_metadata(
    skill_root: Path,
) -> None:
    for skill_id, (description, expected_hash) in IMPORTED_INVOICE_SKILLS.items():
        content = _read_skill(skill_root, skill_id)
        metadata = _frontmatter(content)

        assert metadata == {
            "name": skill_id,
            "description": description,
            "metadata": {"role": "business", "enabled": True},
        }
        assert sha256(_raw_skill_body(content).encode("utf-8")).hexdigest() == expected_hash


def _financial_rows(content: str) -> tuple[tuple[str, str, str, str], ...]:
    rows = TABLE_ROW_PATTERN.findall(content)
    return tuple(
        (row_no, label.strip(), field_id, synonyms.strip())
        for row_no, label, field_id, synonyms in rows
    )


def test_harness_scans_all_standard_skills(skill_root: Path) -> None:
    registry = SkillRegistry(skill_root)
    metadata = registry.list_metadata()

    assert {item.id for item in metadata} == EXPECTED_SKILLS
    assert [item.id for item in metadata] == sorted(EXPECTED_SKILLS)
    assert all(len(item.content_hash) == 64 for item in metadata)
    for item in metadata:
        skill_file = skill_root / item.id / "SKILL.md"
        assert item.content_hash == sha256(skill_file.read_bytes()).hexdigest()
    assert all(item.enabled is True for item in metadata)
    assert {item.id for item in metadata if item.role == "intent"} == {
        "document-type-routing"
    }
    assert isinstance(metadata, tuple)


@pytest.mark.parametrize(
    "metadata_block",
    [
        "",
        "metadata:\n  enabled: true\n",
        "metadata:\n  role: intent\n",
        "metadata:\n  role: invalid\n  enabled: true\n",
        "metadata:\n  role: intent\n  enabled: invalid\n",
    ],
)
def test_registry_requires_explicit_valid_runtime_metadata_even_for_legacy_intent_id(
    skill_root: Path,
    tmp_path: Path,
    metadata_block: str,
) -> None:
    copied_root = copytree(skill_root, tmp_path / "fetch")
    skill_file = copied_root / "document-type-routing" / "SKILL.md"
    content = skill_file.read_text(encoding="utf-8")
    content = re.sub(
        r"metadata:\n  role: intent\n  enabled: true\n",
        metadata_block,
        content,
        count=1,
    )
    skill_file.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match="runtime metadata"):
        SkillRegistry(copied_root)


def test_registry_exposes_all_enabled_business_skills_as_one_deferred_catalog(
    skill_root: Path,
) -> None:
    registry = SkillRegistry(skill_root)
    capability = registry.business_capabilities()
    leaves: list[object] = []

    capability.apply(leaves.append)

    assert {cast(AbstractCapability[object], leaf).id for leaf in leaves} == (
        EXPECTED_SKILLS - {"document-type-routing"}
    )
    assert all(cast(AbstractCapability[object], leaf).defer_loading for leaf in leaves)


def test_registry_returns_single_skill_capability(skill_root: Path) -> None:
    registry = SkillRegistry(skill_root)
    capability = registry.for_run("balance-sheet-extraction")

    assert isinstance(capability, Skills)
    assert capability.include == frozenset({"balance-sheet-extraction"})


def test_registry_rejects_skill_changes_during_snapshot_build(
    skill_root: Path, tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    copied_root = copytree(skill_root, tmp_path / "fetch")
    changed_file = copied_root / "balance-sheet-extraction" / "SKILL.md"
    construction_count = 0

    class MutatingSkills(Skills[object]):
        def __init__(
            self,
            directories: str | Path | Sequence[str | Path],
            *,
            include: Collection[str] | None = None,
            exclude: Collection[str] | None = None,
        ) -> None:
            nonlocal construction_count
            if include is not None:
                assert exclude is None
                super().__init__(directories, include=include)
            elif exclude is not None:
                super().__init__(directories, exclude=exclude)
            else:
                super().__init__(directories)
            construction_count += 1
            if construction_count == 2:
                changed_file.write_text(
                    changed_file.read_text(encoding="utf-8") + "\nchanged during init\n",
                    encoding="utf-8",
                )

    monkeypatch.setattr(skills_module, "Skills", MutatingSkills)

    with pytest.raises(RuntimeError, match="balance-sheet-extraction"):
        SkillRegistry(copied_root)


def test_registry_metadata_matches_each_run_snapshot(skill_root: Path) -> None:
    registry = SkillRegistry(skill_root)

    for metadata in registry.list_metadata():
        leaves: list[object] = []
        registry.for_run(metadata.id).apply(leaves.append)

        assert len(leaves) == 1
        leaf = leaves[0]
        assert isinstance(leaf, AbstractCapability)
        assert leaf.id == metadata.id
        assert leaf.description == metadata.description
        assert metadata.content_hash == sha256(
            (skill_root / metadata.id / "SKILL.md").read_bytes()
        ).hexdigest()


def test_unknown_skill_is_rejected(skill_root: Path) -> None:
    registry = SkillRegistry(skill_root)

    with pytest.raises(KeyError, match="missing-skill"):
        registry.for_run("missing-skill")


def test_skill_library_has_only_thirteen_standard_immediate_children(skill_root: Path) -> None:
    child_directories = {path.name for path in skill_root.iterdir() if path.is_dir()}

    assert child_directories == EXPECTED_SKILLS
    assert not any("skill-01-input" in path.name for path in skill_root.rglob("*"))


def test_frontmatter_matches_directory_and_loads_without_warnings(skill_root: Path) -> None:
    for skill_id in EXPECTED_SKILLS:
        metadata = _frontmatter(_read_skill(skill_root, skill_id))
        assert metadata["name"] == skill_id
        description = metadata["description"]
        assert isinstance(description, str)
        assert description.strip()
        assert len(description) <= 1024

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        Skills(skill_root)


def test_document_type_routing_preserves_original_classifier_contract(
    skill_root: Path,
) -> None:
    content = _read_skill(skill_root, "document-type-routing")

    assert "银行业专业的文件识别分类助手" in content
    assert "请通读用户提交的完整原始材料" in content
    assert "核心判断原则" in content
    assert "具体分类标准" in content
    assert "other 类 tag" in content
    assert "综合性材料" in content and "other" in content
    for material_type in MATERIAL_TYPES:
        assert material_type in content
    for tag in OTHER_TAGS:
        assert tag in content


def test_document_type_routing_requires_one_bare_json_object(skill_root: Path) -> None:
    content = _read_skill(skill_root, "document-type-routing")

    assert "请严格输出 JSON，不要输出解释、分析过程或 Markdown" in content
    assert '"document_type": "分类编码",' in content
    assert '"tag": ""' in content
    assert '"document_type": "other",' in content
    assert '"tag": "标签1,标签2"' in content
    assert "，\n \"tag\"" not in content
    assert "\n- \n" not in content


def test_document_type_routing_has_no_platform_decision_or_direct_reply_contract(
    skill_root: Path,
) -> None:
    content = _read_skill(skill_root, "document-type-routing")

    for removed_text in (
        "FetchDecision",
        "RouteDecision",
        "RespondDecision",
        "decision=route",
        "decision=respond",
        "普通对话",
        "缺少材料",
        "selected_skill_id",
        "confidence",
        "reason_summary",
        "Capability",
        "Run2",
    ):
        assert removed_text not in content


def test_document_type_routing_uses_one_visible_current_input(skill_root: Path) -> None:
    content = _read_skill(skill_root, "document-type-routing")

    assert "提交的完整原始材料" in content
    assert "上传的文件" not in content
    assert "可选文档正文" not in content
    assert "document_text" not in content


def test_document_type_routing_owns_the_material_type_catalog(skill_root: Path) -> None:
    content = _read_skill(skill_root, "document-type-routing")

    assert "MaterialType 固定值" not in content
    assert "只能从以下 14 个" not in content
    assert all(material_type in content for material_type in MATERIAL_TYPES)
    assert all(tag in content for tag in OTHER_TAGS)


@pytest.mark.parametrize("skill_id", FINANCIAL_ROW_CONTRACTS)
def test_financial_skills_preserve_all_fixed_rows_and_synonyms(
    skill_root: Path, skill_id: str
) -> None:
    content = _read_skill(skill_root, skill_id)
    rows = _financial_rows(content)

    assert tuple(row[:3] for row in rows) == FINANCIAL_ROW_CONTRACTS[skill_id]
    canonical = "\n".join("\t".join(row) for row in rows).encode("utf-8")
    assert sha256(canonical).hexdigest() == FINANCIAL_ROW_CANONICAL_HASHES[skill_id]


@pytest.mark.parametrize("skill_id", FINANCIAL_ROW_CONTRACTS)
def test_financial_skills_keep_the_original_json_result_shape(
    skill_root: Path, skill_id: str
) -> None:
    content = _read_skill(skill_root, skill_id)

    for required_text in (
        "status",
        "data",
        "report_base_info",
        "year_data",
        "financial_information",
        "confidence_score",
        "verification_result",
        "error_message",
        "row_no",
        "value",
        "confidence",
        "bbox",
    ):
        assert required_text in content


@pytest.mark.parametrize("skill_id", FINANCIAL_CONFIDENCE_CONTRACTS)
def test_financial_skills_keep_original_confidence_thresholds(
    skill_root: Path, skill_id: str
) -> None:
    content = _read_skill(skill_root, skill_id)
    score_basis, _ = FINANCIAL_CONFIDENCE_CONTRACTS[skill_id]

    assert "90-100" in content and "70-89" in content
    assert "50-69" in content and "0-49" in content
    assert score_basis in content and "加权算术平均" in content
    assert "＜60" in content and "＜70" in content
    assert "任意顶层" in content
    assert "status=error" in content


@pytest.mark.parametrize("skill_id", FINANCIAL_FORMULAS)
def test_financial_skills_preserve_full_hierarchical_validation(
    skill_root: Path, skill_id: str
) -> None:
    content = _read_skill(skill_root, skill_id)

    assert all(formula in content for formula in FINANCIAL_FORMULAS[skill_id])
    assert "0.1元" in content
    assert "verification_result" in content


def test_account_statement_contract_is_lossless_and_non_analytical(skill_root: Path) -> None:
    content = _read_skill(skill_root, "account-statement-extraction")

    assert "para_blocks" in content and "discarded_blocks" in content
    assert "置信度" in content and "bbox" in content
    assert "模块一：单据基础信息" in content
    assert "模块二：完整交易明细表格" in content
    assert "Markdown" in content
    assert "必须100%完整识别" in content
    assert "禁止所有收支金额计算" in content
    assert "禁止数据分析" in content and "禁止资金汇总" in content


def test_id_card_contract_keeps_fields_confidence_bbox_and_json_output(skill_root: Path) -> None:
    content = _read_skill(skill_root, "id-card-extraction")

    for required_text in (
        "姓名",
        "性别",
        "民族",
        "出生日期",
        "住址",
        "公民身份号码",
        "签发机关",
        "有效期限",
        "confidence_score",
        "core_fields",
        "id_card_number",
        "error_message",
    ):
        assert required_text in content
    assert "[x1,y1,x2,y2]" in content
    assert "90-100" in content and "0-49" in content
    assert "整体置信度＜60" in content
    assert "任意核心字段置信度＜70" in content
    assert "仅输出纯净标准JSON" in content


def test_other_material_contract_is_not_a_fallback_for_unsupported_types(skill_root: Path) -> None:
    content = _read_skill(skill_root, "other-material-handling")

    assert content.rstrip().endswith("返回其他材料，无法识别")
