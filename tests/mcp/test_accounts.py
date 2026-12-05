"""Tests of the account creation and correction tools, and of the budget
category tools."""

import datetime
from decimal import Decimal

import pytest
from djmoney.money import Money

from base.choices import AssetClass
from base.services.ownership import ownerships_of
from budget.models import BudgetCategory, BudgetLine
from finance.models.investment_account import (
    EuroFundRate,
    InvestmentAccount,
    InvestmentAccountCash,
    InvestmentAccountHolding,
    InvestmentAccountHoldingHistory,
    InvestmentAccountType,
)
from finance.models.other_asset import OtherAsset
from finance.models.saving_account import (
    SavingAccount,
    SavingAccountType,
    SavingAccountValue,
)
from mcp_server.tests.conftest import ToolFailed, call_tool

TODAY = datetime.date.today()


@pytest.mark.django_db
def test_list_household_members(api_key, user):
    members = call_tool(api_key, "list_household_members")
    me = next(m for m in members if m["id"] == user.pk)
    assert me["is_child"] is False


@pytest.mark.django_db
def test_list_account_types(api_key):
    result = call_tool(api_key, "list_account_types")
    assert {t["id"] for t in result["saving"]} == set(
        SavingAccountType.objects.values_list("pk", flat=True)
    )
    assert result["investment"]


@pytest.mark.django_db
def test_create_a_savings_account(write_key):
    account_type = SavingAccountType.objects.all()[0]
    result = call_tool(
        write_key,
        "create_account",
        kind="saving",
        name="Livret test",
        opening_date=TODAY.isoformat(),
        opening_value="1500",
        account_type_id=account_type.pk,
        institution="Bank",
        interest_rate="2.4",
    )
    account = SavingAccount.objects.get(pk=result["id"])
    assert account.interest_rate == Decimal("2.4")
    assert account.opening_value == Money(1500, "EUR")
    assert [row.user for row in ownerships_of(account)] == [write_key.user]


@pytest.mark.django_db
def test_create_an_investment_account_and_a_holding(write_key, user):
    account_type = InvestmentAccountType.objects.all()[0]
    result = call_tool(
        write_key,
        "create_account",
        kind="investment",
        name="PEA test",
        opening_date=TODAY.isoformat(),
        account_type_id=account_type.pk,
        owner_ids=[user.pk],
    )
    account = InvestmentAccount.objects.get(pk=result["id"])
    holding = call_tool(
        write_key,
        "add_holding",
        account_id=account.pk,
        name="World ETF",
        asset_class=AssetClass.values[0],
        initial_quantity="10",
        initial_value="1000",
        initial_valuation_date=TODAY.isoformat(),
        isin=" fr0010315770 ",
    )
    stored = InvestmentAccountHolding.objects.get(pk=holding["id"])
    assert stored.isin == "FR0010315770"
    assert stored.initial_quantity == Decimal(10)


@pytest.mark.django_db
def test_add_holding_runs_the_form_validation(write_key):
    account = InvestmentAccount.objects.all()[0]
    with pytest.raises(ToolFailed, match="auto_update_price"):
        call_tool(
            write_key,
            "add_holding",
            account_id=account.pk,
            name="No ISIN",
            asset_class=AssetClass.values[0],
            initial_quantity="1",
            initial_value="10",
            initial_valuation_date=TODAY.isoformat(),
            auto_update_price=True,
        )


@pytest.mark.django_db
def test_create_an_other_asset(write_key):
    result = call_tool(
        write_key,
        "create_account",
        kind="other",
        name="Gold coins",
        opening_date=TODAY.isoformat(),
        opening_value="2000",
        category="precious_metals",
        quantity="10",
    )
    asset = OtherAsset.objects.get(pk=result["id"])
    assert asset.category == "precious_metals"
    assert asset.acquisition_value == Money(2000, "EUR")


@pytest.mark.django_db
def test_create_account_needs_a_type(write_key):
    with pytest.raises(ToolFailed, match="account type"):
        call_tool(
            write_key,
            "create_account",
            kind="saving",
            name="Livret",
            opening_date=TODAY.isoformat(),
        )


@pytest.mark.django_db
def test_update_account_closes_and_reopens(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    closed = call_tool(
        write_key,
        "update_account",
        kind="saving",
        account_id=account.pk,
        closed_on=TODAY.isoformat(),
    )
    account.refresh_from_db()
    assert account.is_active is False
    assert closed["closed_on"] == TODAY.isoformat()
    reopened = call_tool(
        write_key, "update_account", kind="saving", account_id=account.pk, closed_on=""
    )
    assert reopened["is_active"] is True
    assert reopened["closed_on"] is None


@pytest.mark.django_db
def test_update_account_sells_an_other_asset(write_key):
    asset = OtherAsset.objects.filter(is_active=True)[0]
    call_tool(
        write_key,
        "update_account",
        kind="other",
        account_id=asset.pk,
        closed_on=TODAY.isoformat(),
    )
    asset.refresh_from_db()
    assert asset.sold_date == TODAY
    assert asset.is_active is False


def _holding() -> InvestmentAccountHolding:
    return InvestmentAccountHolding.objects.filter(
        is_active=True, investmentaccountholdinghistory__isnull=False
    ).distinct()[0]


@pytest.mark.django_db
def test_get_holding_and_delete_a_history_entry(write_key):
    holding = _holding()
    result = call_tool(write_key, "get_holding", holding_id=holding.pk, history=2)
    assert len(result["history"]) <= 2
    entry_id = result["history"][0]["id"]
    described = call_tool(write_key, "delete_holding_history", history_id=entry_id)
    assert described["deleted"] is False
    call_tool(write_key, "delete_holding_history", history_id=entry_id, confirm=True)
    assert not InvestmentAccountHoldingHistory.objects.filter(pk=entry_id).exists()


@pytest.mark.django_db
def test_close_and_delete_a_holding(write_key):
    holding = _holding()
    closed = call_tool(
        write_key, "update_holding", holding_id=holding.pk, is_active=False
    )
    assert closed["is_active"] is False
    call_tool(write_key, "delete_holding", holding_id=holding.pk, confirm=True)
    assert not InvestmentAccountHolding.objects.filter(pk=holding.pk).exists()


@pytest.mark.django_db
def test_euro_fund_rates(write_key):
    holding = InvestmentAccountHolding.objects.filter(is_active=True)[0]
    holding.asset_class = AssetClass.EURO_FUND
    holding.save()
    for rate in ("2.5", "2.75"):
        saved = call_tool(
            write_key,
            "save_euro_fund_rate",
            holding_id=holding.pk,
            year=2030,
            rate=rate,
        )
    assert saved["replaced"] is True
    assert EuroFundRate.objects.get(holding=holding, year=2030).rate == Decimal("2.75")
    result = call_tool(write_key, "get_holding", holding_id=holding.pk)
    assert result["euro_fund_rates"][0]["rate_pct"] == "2.75"
    call_tool(write_key, "delete_euro_fund_rate", rate_id=saved["id"], confirm=True)
    assert not EuroFundRate.objects.filter(pk=saved["id"]).exists()


@pytest.mark.django_db
def test_euro_fund_rate_of_another_holding(write_key):
    holding = InvestmentAccountHolding.objects.exclude(
        asset_class=AssetClass.EURO_FUND
    )[0]
    with pytest.raises(ToolFailed, match="not a euro fund"):
        call_tool(
            write_key,
            "save_euro_fund_rate",
            holding_id=holding.pk,
            year=2025,
            rate="2",
        )
    assert (
        call_tool(write_key, "get_holding", holding_id=holding.pk)["euro_fund_rates"]
        is None
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("kind", "model"),
    [("saving", SavingAccountValue), ("investment", InvestmentAccountCash)],
)
def test_delete_account_value(write_key, kind, model):
    value = model.objects.all()[0]
    parent = value.account
    result = call_tool(write_key, "get_account", kind=kind, account_id=parent.pk)
    listed = result["values" if kind == "saving" else "cash_values"]
    assert all("id" in row for row in listed)
    described = call_tool(
        write_key, "delete_account_value", kind=kind, value_id=value.pk
    )
    assert described["deleted"] is False
    call_tool(
        write_key, "delete_account_value", kind=kind, value_id=value.pk, confirm=True
    )
    assert not model.objects.filter(pk=value.pk).exists()


@pytest.mark.django_db
def test_delete_budget_line(write_key):
    line = BudgetLine.objects.all()[0]
    described = call_tool(write_key, "delete_budget_line", line_id=line.pk)
    assert described["deleted"] is False
    call_tool(write_key, "delete_budget_line", line_id=line.pk, confirm=True)
    assert not BudgetLine.objects.filter(pk=line.pk).exists()


@pytest.mark.django_db
def test_save_and_delete_a_budget_category(write_key):
    parent = BudgetCategory.objects.filter(parent=None, kind="expense")[0]
    with pytest.raises(ToolFailed, match="name"):
        call_tool(write_key, "save_budget_category", kind="expense")
    added = call_tool(
        write_key,
        "save_budget_category",
        name="Pets",
        kind="income",
        parent_id=parent.pk,
    )
    category = BudgetCategory.objects.get(pk=added["id"])
    assert category.kind == "expense"  # The kind of its parent.
    moved = call_tool(
        write_key,
        "save_budget_category",
        category_id=category.pk,
        parent_id="",
        position=3,
    )
    assert moved["parent_id"] is None
    assert moved["position"] == 3
    call_tool(
        write_key, "delete_budget_category", category_id=category.pk, confirm=True
    )
    assert not BudgetCategory.objects.filter(pk=category.pk).exists()


@pytest.mark.django_db
def test_delete_a_budget_category_with_lines(write_key):
    category = BudgetLine.objects.all()[0].category
    with pytest.raises(ToolFailed, match="still holds"):
        call_tool(
            write_key,
            "delete_budget_category",
            category_id=category.pk,
            confirm=True,
        )
