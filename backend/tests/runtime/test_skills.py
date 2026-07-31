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
    "cash-flow-statement-extraction",
    "income-statement-extraction",
    "account-statement-extraction",
    "other-material-handling",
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

SEMANTIC_ROW_PATTERN = re.compile(
    r"^\|\s*(\d{4})\s*\|\s*(.*?)\s*\|\s*`?([A-Za-z][A-Za-z0-9_]*)`?\s*\|"
    r"\s*(.*?)\s*\|\s*([a-z_]+)\s*\|\s*([a-z_]+)\s*\|\s*(-?1)\s*\|",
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


def _financial_rows(content: str) -> tuple[tuple[str, str, str, str], ...]:
    rows = TABLE_ROW_PATTERN.findall(content)
    return tuple(
        (row_no, label.strip(), field_id, synonyms.strip())
        for row_no, label, field_id, synonyms in rows
    )


def _semantic_rows(content: str) -> dict[str, tuple[str, str, int]]:
    rows = SEMANTIC_ROW_PATTERN.findall(content)
    return {
        row_no: (section, calculation_role, int(sign))
        for row_no, _, _, _, section, calculation_role, sign in rows
    }


def _assert_roles(
    rows: dict[str, tuple[str, str, int]],
    *,
    headers: set[str],
    subtotals: set[str],
    totals: set[str],
    memos: set[str],
) -> None:
    expected_roles = {
        row_no: (
            "header"
            if row_no in headers
            else "subtotal"
            if row_no in subtotals
            else "total"
            if row_no in totals
            else "memo"
            if row_no in memos
            else "component"
        )
        for row_no in rows
    }
    assert {row_no: role for row_no, (_, role, _) in rows.items()} == expected_roles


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
    assert isinstance(metadata, tuple)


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


def test_skill_library_has_only_six_standard_immediate_children(skill_root: Path) -> None:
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


def test_document_type_routing_preserves_intent_contract(skill_root: Path) -> None:
    content = _read_skill(skill_root, "document-type-routing")

    assert all(material_type in content for material_type in MATERIAL_TYPES)
    assert all(tag in content for tag in OTHER_TAGS)
    assert "综合材料" in content and "优先" in content and "other" in content
    assert "非 other" in content and "tags" in content and "空" in content
    assert "IntentResult" in content
    assert "confidence" in content and "0..1" in content
    assert "禁止输出 Skill 路径" in content
    assert "禁止输出 Tool ID" in content
    assert "reason_summary" in content and "不是思维链" in content
    assert "未定义类型" in content


def test_document_type_routing_preserves_ticket_classification_evidence(skill_root: Path) -> None:
    content = _read_skill(skill_root, "document-type-routing")

    for required_text in (
        "增值税专用发票",
        "增值税普通发票",
        "购买方",
        "销售方",
        "税额",
        "价税合计",
        "通用机打发票",
        "行业发票",
        "付款方",
        "收款方",
        "项目名称",
        "固定面额",
        "小长方形",
        "壹圆",
        "伍圆",
        "拾圆",
        "出租汽车专用发票",
        "车号",
        "里程",
        "中国铁路",
        "出发站",
        "到达站",
        "车次",
        "座位号",
        "票价",
    ):
        assert required_text in content

    assert "综合材料" in content and "附件" in content and "主分类" in content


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
def test_financial_semantic_columns_use_amount_field_enums(
    skill_root: Path, skill_id: str
) -> None:
    rows = _semantic_rows(_read_skill(skill_root, skill_id))

    assert set(rows) == {row_no for row_no, _, _ in FINANCIAL_ROW_CONTRACTS[skill_id]}
    assert {section for section, _, _ in rows.values()} <= ALLOWED_SECTIONS
    assert {role for _, role, _ in rows.values()} <= ALLOWED_CALCULATION_ROLES
    assert {sign for _, _, sign in rows.values()} <= {-1, 1}


def test_balance_sheet_semantic_mapping_matches_amount_field(skill_root: Path) -> None:
    content = _read_skill(skill_root, "balance-sheet-extraction")
    rows = _semantic_rows(content)
    expected_sections = {
        **{f"{row_no:04d}": "current_assets" for row_no in range(1, 18)},
        **{f"{row_no:04d}": "noncurrent_assets" for row_no in range(18, 38)},
        "0038": "balance_sheet_reconciliation",
        **{f"{row_no:04d}": "current_liabilities" for row_no in range(39, 53)},
        **{f"{row_no:04d}": "noncurrent_liabilities" for row_no in range(53, 63)},
        "0063": "balance_sheet_reconciliation",
        **{f"{row_no:04d}": "equity" for row_no in range(64, 72)},
        "0072": "balance_sheet_reconciliation",
        "0073": "other",
    }

    assert {row_no: section for row_no, (section, _, _) in rows.items()} == expected_sections
    _assert_roles(
        rows,
        headers={"0001", "0018", "0039", "0053", "0064"},
        subtotals={"0017", "0037", "0052", "0056", "0062", "0071"},
        totals={"0038", "0063", "0072"},
        memos={"0073"},
    )
    assert {row_no for row_no, (_, _, sign) in rows.items() if sign == -1} == {
        "0011",
        "0025",
        "0067",
    }
    assert rows["0012"][1] == "component"
    assert rows["0026"][1] == "component"
    assert rows["0056"][1] == "subtotal"
    assert "优先净额" in content and "不能与原值和减值准备重复" in content
    assert "不与 0054、0055" in content and "重复" in content


def test_cash_flow_semantic_mapping_matches_amount_field(skill_root: Path) -> None:
    content = _read_skill(skill_root, "cash-flow-statement-extraction")
    rows = _semantic_rows(content)
    expected_sections = {
        **{f"{row_no:04d}": "operating_cash_flow" for row_no in range(1, 12)},
        **{f"{row_no:04d}": "investing_cash_flow" for row_no in range(12, 25)},
        **{f"{row_no:04d}": "financing_cash_flow" for row_no in range(25, 35)},
        **{f"{row_no:04d}": "cash_reconciliation" for row_no in range(35, 37)},
    }

    assert {row_no: section for row_no, (section, _, _) in rows.items()} == expected_sections
    _assert_roles(
        rows,
        headers={"0001", "0012", "0025"},
        subtotals={"0005", "0010", "0018", "0023", "0029", "0033"},
        totals={"0011", "0024", "0034", "0036"},
        memos=set(),
    )
    assert {row_no for row_no, (_, _, sign) in rows.items() if sign == -1} == {
        "0010",
        "0023",
        "0033",
    }
    assert "流出明细" in content and "小计内正向相加" in content
    assert "流出小计" in content and "-1" in content and "净额公式" in content
    assert "value 保留原表数值符号" in content and "不能重复取反" in content


def test_income_statement_semantic_mapping_matches_amount_field(skill_root: Path) -> None:
    content = _read_skill(skill_root, "income-statement-extraction")
    rows = _semantic_rows(content)

    assert {section for section, _, _ in rows.values()} == {"income_statement"}
    _assert_roles(
        rows,
        headers={"0022"},
        subtotals={"0004"},
        totals={"0015", "0019", "0021"},
        memos={"0008", "0009", "0010", "0014", "0018", "0023", "0024"},
    )
    assert {row_no for row_no, (_, _, sign) in rows.items() if sign == -1} == {
        "0002",
        "0003",
        "0005",
        "0006",
        "0007",
        "0011",
        "0017",
        "0020",
    }
    assert "sign 是公式角色" in content
    assert "value 保留原表符号" in content
    assert "负收益" in content and "不能重复反转" in content


@pytest.mark.parametrize("skill_id", FINANCIAL_ROW_CONTRACTS)
def test_financial_skills_normalize_amounts_to_yuan(skill_root: Path, skill_id: str) -> None:
    content = _read_skill(skill_root, skill_id)

    assert "value" in content and "统一换算为元" in content
    assert "report_info" in content and "amount_unit" in content and "原始" in content
    assert "不得四舍五入" in content and "经济含义" in content
    assert "0.10 元" in content and "始终按元" in content


def test_income_statement_keeps_per_share_units_unscaled(skill_root: Path) -> None:
    content = _read_skill(skill_root, "income-statement-extraction")

    assert "0023" in content and "0024" in content
    assert "元/股" in content
    assert "万元/千元" in content
    assert "不随" in content and "乘算" in content


@pytest.mark.parametrize("skill_id", FINANCIAL_CONFIDENCE_CONTRACTS)
def test_financial_skills_preserve_confidence_and_anomaly_contracts(
    skill_root: Path, skill_id: str
) -> None:
    content = _read_skill(skill_root, skill_id)
    score_basis, top_level_threshold = FINANCIAL_CONFIDENCE_CONTRACTS[skill_id]

    assert "field confidence" in content and "0 到 100" in content and "整数" in content
    assert "confidence_score" in content and "0 到 100" in content
    assert "90-100" in content and "直接核验入库" in content
    assert "70-89" in content and "数值标准化" in content
    assert "50-69" in content and "人工复核" in content
    assert "0-49" in content and "识别失败" in content
    assert score_basis in content and "加权算术平均" in content
    assert "整体低于 60" in content
    assert top_level_threshold in content
    assert "error_message" in content and "识别异常" in content
    assert "validation" in content and "留空" in content and "Python" in content
    assert "validation_warning" not in content
    assert "0..1" not in content


@pytest.mark.parametrize("skill_id", FINANCIAL_ROW_CONTRACTS)
def test_financial_skills_use_typed_multi_period_output_contract(
    skill_root: Path, skill_id: str
) -> None:
    content = _read_skill(skill_root, skill_id)

    for required_text in (
        "FinancialStatementResult",
        "document_type",
        "report_info",
        "periods[].fields[]",
        "confidence_score",
        "error_message",
        "field_id",
        "label",
        "row_no",
        "section",
        "calculation_role",
        "sign",
        "value",
        "confidence",
        "bbox",
        "validation",
        "Python",
        "多年度",
    ):
        assert required_text in content

    assert "金额" in content and "数值或 null" in content
    assert "空白金额" in content and "null" in content
    assert "标题" in content and "value=null" in content
    assert "不虚构 0" in content
    assert "report_year" in content and "真实列标题" in content
    assert "不加一年" in content


@pytest.mark.parametrize("skill_id", FINANCIAL_FORMULAS)
def test_financial_skills_preserve_full_hierarchical_validation(
    skill_root: Path, skill_id: str
) -> None:
    content = _read_skill(skill_root, skill_id)

    assert all(formula in content for formula in FINANCIAL_FORMULAS[skill_id])
    assert "0.10 元" in content
    assert "section" in content and "calculation_role" in content and "sign" in content
    assert "新增科目" in content and "原顺序" in content


def test_account_statement_contract_is_lossless_and_non_analytical(skill_root: Path) -> None:
    content = _read_skill(skill_root, "account-statement-extraction")

    assert all(
        statement_type in content
        for statement_type in ("Bank_Statement", "Alipay_Statement", "WeChatPay_Statement")
    )
    assert "三种流水共用" in content
    assert "结构化 OCR/文档 block" in content
    assert "para_blocks" in content and "discarded_blocks" in content
    assert "AccountStatementResult" in content
    assert "metadata[]" in content
    assert "columns[]" in content
    assert "transactions[].cells[]" in content
    assert "confidence" in content and "bbox" in content
    assert "全量逐行" in content
    assert "原始列顺序" in content
    assert "禁止统计分析" in content
    assert "不做汇总" in content and "不做余额计算" in content


def test_other_material_contract_is_not_a_fallback_for_unsupported_types(skill_root: Path) -> None:
    content = _read_skill(skill_root, "other-material-handling")

    assert "Run1" in content and "other" in content
    assert "OtherMaterialResult" in content
    assert all(tag in content for tag in OTHER_TAGS)
    assert "summary" in content and "sections" in content
    assert "发票" in content and "证照" in content and "票据" in content
    assert "不得降级" in content


@pytest.mark.parametrize("skill_id", EXPECTED_SKILLS)
def test_skills_do_not_contain_pseudo_json_pathologies(skill_root: Path, skill_id: str) -> None:
    content = _read_skill(skill_root, skill_id)

    assert "|| null" not in content
    assert not re.search(r'["\']?confidence["\']?\s*:\s*0-100', content)
    assert not re.search(r"`?confidence`?\s*=\s*0-100", content)
    assert not re.search(r"^\s*//", content, flags=re.MULTILINE)
    assert not re.search(r",\s*//", content)
    assert not re.search(r"[}\]]，", content)
    assert not re.search(r"^\s*(?:\.{3}|…+)\s*$", content, flags=re.MULTILINE)
    assert "压缩成一行" not in content
