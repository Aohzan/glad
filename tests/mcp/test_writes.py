"""Tests of the write tools."""

import datetime
from decimal import Decimal

import pytest
from asgiref.sync import async_to_sync
from djmoney.money import Money

from base.choices import AssetClass
from budget.models import BudgetCategory, BudgetLine, BudgetYear
from finance.models.investment_account import (
    InvestmentAccount,
    InvestmentAccountCash,
    InvestmentAccountDeposit,
    InvestmentAccountHolding,
    InvestmentAccountHoldingHistory,
)
from finance.models.other_asset import OtherAsset, OtherAssetValue
from finance.models.saving_account import (
    SavingAccount,
    SavingAccountDeposit,
    SavingAccountValue,
)
from mcp_server.models import McpCallLog
from mcp_server.server import current_key, mcp
from mcp_server.tests.conftest import ToolFailed, call_tool
from property.models import (
    Property,
    PropertyLedgerEntry,
    PropertyLedgerEntryException,
    PropertyValue,
)
from property.services.checks import pending_occurrences

TODAY = datetime.date.today()
WRITE_TOOLS = {
    "add_account_deposit",
    "add_account_value",
    "add_holding",
    "add_holding_value",
    "add_ledger_entry",
    "add_property_value",
    "add_scpi_dividend",
    "add_scpi_share_price",
    "add_scpi_theoretical_value",
    "apply_rent_revision",
    "check_ledger_occurrence",
    "close_lease",
    "create_account",
    "delete_account_value",
    "delete_amortization_asset",
    "delete_budget_category",
    "delete_budget_line",
    "delete_deposit",
    "delete_document",
    "delete_euro_fund_rate",
    "delete_holding",
    "delete_holding_history",
    "delete_lease_party",
    "delete_ledger_entry",
    "delete_ledger_occurrence",
    "delete_loan",
    "delete_management_mandate",
    "delete_property_value",
    "delete_scpi_dividend",
    "give_notice",
    "initialize_amortization",
    "prepare_document_upload",
    "record_trade",
    "save_amortization_asset",
    "save_budget_category",
    "save_budget_line",
    "save_euro_fund_rate",
    "save_lease_party",
    "save_loan",
    "save_management_mandate",
    "save_scpi_investment",
    "set_loan_schedule",
    "uncheck_ledger_occurrence",
    "update_account",
    "update_deposit",
    "update_document",
    "update_holding",
    "update_lease",
    "update_ledger_entry",
    "update_ledger_occurrence",
    "update_property",
    "update_scpi_dividend",
}


def _listed(key) -> set[str]:
    token = current_key.set(key)
    try:
        return {tool.name for tool in async_to_sync(mcp.list_tools)()}
    finally:
        current_key.reset(token)


@pytest.mark.django_db
def test_write_tools_are_hidden_from_a_read_only_key(api_key, write_key):
    assert not WRITE_TOOLS & _listed(api_key)
    assert "list_budget_categories" in _listed(api_key)
    # Every tool a read-only key does not see is a known write tool.
    assert _listed(write_key) - _listed(api_key) == WRITE_TOOLS


@pytest.mark.django_db
def test_read_only_key_cannot_write(api_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    with pytest.raises(ToolFailed, match="read-only"):
        call_tool(
            api_key,
            "add_account_value",
            kind="saving",
            account_id=account.pk,
            value="100",
            date=TODAY.isoformat(),
        )
    assert not McpCallLog.objects.filter(api_key=api_key).exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("kind", "parent_model", "model", "parent_field"),
    [
        ("saving", SavingAccount, SavingAccountValue, "account"),
        ("investment", InvestmentAccount, InvestmentAccountCash, "account"),
        ("other", OtherAsset, OtherAssetValue, "asset"),
    ],
)
def test_add_account_value(write_key, kind, parent_model, model, parent_field):
    parent = parent_model.objects.filter(is_active=True)[0]
    result = call_tool(
        write_key,
        "add_account_value",
        kind=kind,
        account_id=parent.pk,
        value="12345.67",
        date=TODAY.isoformat(),
    )
    saved = model.objects.get(pk=result["id"])
    assert getattr(saved, parent_field) == parent
    assert saved.value.amount == Decimal("12345.67")
    assert result["value"]["currency"] == parent.currency
    log = McpCallLog.objects.get(api_key=write_key)
    assert log.is_write and log.success
    assert log.arguments["value"] == "12345.67"


@pytest.mark.django_db
def test_add_account_value_replaces_the_cash_of_the_date(write_key):
    account = InvestmentAccount.objects.filter(is_active=True)[0]
    for value in ("100", "200"):
        call_tool(
            write_key,
            "add_account_value",
            kind="investment",
            account_id=account.pk,
            value=value,
            date=TODAY.isoformat(),
        )
    (cash,) = InvestmentAccountCash.objects.filter(account=account, value_date=TODAY)
    assert cash.value.amount == Decimal(200)


@pytest.mark.django_db
def test_add_account_value_replaces_the_balance_of_the_date(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    for value in ("100", "200"):
        call_tool(
            write_key,
            "add_account_value",
            kind="saving",
            account_id=account.pk,
            value=value,
            date=TODAY.isoformat(),
        )
    (balance,) = SavingAccountValue.objects.filter(
        account=account, value_date__date=TODAY
    )
    assert balance.value.amount == Decimal(200)


@pytest.mark.django_db
def test_add_account_value_reports_form_errors(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    with pytest.raises(ToolFailed, match="value"):
        call_tool(
            write_key,
            "add_account_value",
            kind="saving",
            account_id=account.pk,
            value="1e20",
            date=TODAY.isoformat(),
        )
    assert not McpCallLog.objects.get(api_key=write_key).success


@pytest.mark.django_db
def test_add_saving_deposit_updates_the_balance(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    before = account.get_value().amount
    result = call_tool(
        write_key,
        "add_account_deposit",
        kind="saving",
        account_id=account.pk,
        amount="250",
        date=TODAY.isoformat(),
        origin="income",
    )
    deposit = SavingAccountDeposit.objects.get(pk=result["id"])
    assert deposit.origin == "income"
    assert deposit.update_account_value
    assert account.get_value().amount == before + 250


@pytest.mark.django_db
def test_add_investment_deposit_without_cash_update(write_key):
    account = InvestmentAccount.objects.filter(is_active=True)[0]
    cash_before = account.get_cash_value().amount
    call_tool(
        write_key,
        "add_account_deposit",
        kind="investment",
        account_id=account.pk,
        amount="100",
        date=TODAY.isoformat(),
        update_balance=False,
    )
    assert account.get_cash_value().amount == cash_before


@pytest.mark.django_db
def test_add_property_value(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    result = call_tool(
        write_key,
        "add_property_value",
        property_id=prop.pk,
        value="250000",
        date=TODAY.isoformat(),
    )
    value = PropertyValue.objects.get(pk=result["id"])
    assert value.property == prop
    assert value.source == PropertyValue.Source.MANUAL
    assert prop.get_value().amount == 250000


@pytest.mark.django_db
def test_add_ledger_entry(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    result = call_tool(
        write_key,
        "add_ledger_entry",
        property_id=prop.pk,
        flow_type="expense",
        management_category="maintenance",
        amount="180.50",
        entry_date=TODAY.isoformat(),
        description="Plumber",
        third_party="Dupont",
    )
    entry = PropertyLedgerEntry.objects.get(pk=result["id"])
    assert entry.property == prop
    assert entry.amount.amount == Decimal("180.50")
    assert result["label"] == "Dupont - Plumber"


@pytest.mark.django_db
def test_add_recurring_recoverable_ledger_entry(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    result = call_tool(
        write_key,
        "add_ledger_entry",
        property_id=prop.pk,
        flow_type="expense",
        management_category="coownership",
        amount="300",
        entry_date=TODAY.isoformat(),
        recurrence_type="quarterly",
        recurrence_end_date=(TODAY + datetime.timedelta(days=365)).isoformat(),
        reference_period=TODAY.replace(day=1).isoformat(),
        is_recoverable=True,
    )
    entry = PropertyLedgerEntry.objects.get(pk=result["id"])
    assert entry.is_recoverable
    assert entry.recurrence_type == "quarterly"
    assert entry.recurrence_end_date is not None


@pytest.mark.django_db
def test_add_ledger_entry_runs_the_model_validation(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    with pytest.raises(ToolFailed, match="management_category|flow"):
        call_tool(
            write_key,
            "add_ledger_entry",
            property_id=prop.pk,
            flow_type="expense",
            management_category="rent_collected",
            amount="100",
            entry_date=TODAY.isoformat(),
        )
    assert not PropertyLedgerEntry.objects.filter(property=prop, amount=100).exists()


@pytest.mark.django_db
def test_add_ledger_entry_refuses_the_lease_of_another_property(write_key):
    first, second = Property.objects.filter(
        is_active=True, leases__isnull=False
    ).distinct()[:2]
    with pytest.raises(ToolFailed, match="lease"):
        call_tool(
            write_key,
            "add_ledger_entry",
            property_id=first.pk,
            flow_type="income",
            management_category="rent_collected",
            amount="700",
            entry_date=TODAY.isoformat(),
            lease_id=second.leases.all()[0].pk,
        )


@pytest.mark.parametrize("name", ["add_ledger_entry", "update_ledger_entry"])
def test_ledger_tools_list_the_categories(name):
    tool = mcp._tool_manager.get_tool(name)
    assert tool is not None
    assert "rent_collected" in tool.description
    assert "{categories}" not in tool.description


def _expense(prop, **kwargs) -> PropertyLedgerEntry:
    return PropertyLedgerEntry.objects.create(
        property=prop,
        flow_type=PropertyLedgerEntry.FlowType.EXPENSE,
        management_category="maintenance",
        amount=Money(180, prop.currency),
        entry_date=TODAY,
        description="Plumber",
        **kwargs,
    )


@pytest.mark.django_db
def test_update_ledger_entry(write_key):
    prop = Property.objects.filter(is_active=True, leases__isnull=False)[0]
    lease = prop.leases.all()[0]
    entry = _expense(prop, lease=lease, third_party="Dupont", notes="Old")
    result = call_tool(
        write_key,
        "update_ledger_entry",
        entry_id=entry.pk,
        management_category="works",
        amount="210.40",
    )
    entry.refresh_from_db()
    assert entry.management_category == "works"
    assert entry.amount.amount == Decimal("210.40")
    # The fields left out keep their value.
    assert entry.lease == lease
    assert entry.third_party == "Dupont"
    assert entry.notes == "Old"
    assert entry.entry_date == TODAY
    assert result["category"] == "works"


@pytest.mark.django_db
def test_update_ledger_entry_runs_the_model_validation(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    entry = _expense(prop)
    with pytest.raises(ToolFailed, match="management_category|flow"):
        call_tool(
            write_key,
            "update_ledger_entry",
            entry_id=entry.pk,
            management_category="rent_collected",
        )
    entry.refresh_from_db()
    assert entry.management_category == "maintenance"


@pytest.mark.django_db
def test_delete_ledger_entry_needs_a_confirmation(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    entry = _expense(prop)
    described = call_tool(write_key, "delete_ledger_entry", entry_id=entry.pk)
    assert described["deleted"] is False
    assert described["entry"]["id"] == entry.pk
    assert described["entry"]["checked_occurrences"] == 0
    assert described["entry"]["capitalized_as"] == []
    assert PropertyLedgerEntry.objects.filter(pk=entry.pk).exists()
    deleted = call_tool(
        write_key, "delete_ledger_entry", entry_id=entry.pk, confirm=True
    )
    assert deleted["deleted"] is True
    assert not PropertyLedgerEntry.objects.filter(pk=entry.pk).exists()


@pytest.mark.django_db
def test_update_property(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    name, buying_value = prop.name, prop.buying_value
    start = prop.buying_date + datetime.timedelta(days=30)
    result = call_tool(
        write_key,
        "update_property",
        property_id=prop.pk,
        notary_fees="15000",
        credit_fees="1200",
        lmnp_start_date=start.isoformat(),
    )
    prop.refresh_from_db()
    assert prop.notary_fees.amount == 15000
    assert prop.credit_fees.amount == 1200
    assert prop.lmnp_start_date == start
    assert prop.name == name
    assert prop.buying_value == buying_value
    assert result["amortization_start_date"] == start.isoformat()


@pytest.mark.django_db
def test_update_property_runs_the_model_validation(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    with pytest.raises(ToolFailed, match="notary_fees"):
        call_tool(
            write_key, "update_property", property_id=prop.pk, notary_fees="10.55"
        )


@pytest.mark.django_db
def test_check_ledger_occurrence(write_key):
    pending = pending_occurrences(up_to=TODAY)[0]
    result = call_tool(
        write_key,
        "check_ledger_occurrence",
        entry_id=pending.entry.pk,
        occurrence_date=pending.planned_date.isoformat(),
        actual_amount="10",
    )
    assert result["checked"]
    assert result["amount"]["amount"] == "10"
    remaining = {(p.entry.pk, p.planned_date) for p in pending_occurrences(up_to=TODAY)}
    assert (pending.entry.pk, pending.planned_date) not in remaining


@pytest.mark.django_db
def test_check_ledger_occurrence_keeps_the_amount_set(write_key):
    pending = pending_occurrences(up_to=TODAY)[0]
    PropertyLedgerEntryException.objects.update_or_create(
        parent_entry=pending.entry,
        occurrence_date=pending.planned_date,
        defaults={"amount_override": Money(Decimal(30), pending.entry.amount.currency)},
    )
    result = call_tool(
        write_key,
        "check_ledger_occurrence",
        entry_id=pending.entry.pk,
        occurrence_date=pending.planned_date.isoformat(),
    )
    assert Decimal(result["amount"]["amount"]) == 30


@pytest.mark.django_db
def test_check_ledger_occurrence_refuses_an_unknown_date(write_key):
    pending = pending_occurrences(up_to=TODAY)[0]
    with pytest.raises(ToolFailed, match="not a scheduled occurrence"):
        call_tool(
            write_key,
            "check_ledger_occurrence",
            entry_id=pending.entry.pk,
            occurrence_date=(
                pending.planned_date + datetime.timedelta(days=1)
            ).isoformat(),
        )


@pytest.fixture
def paid_early():
    """A monthly rent next due in a few days, and that due date."""
    due = TODAY + datetime.timedelta(days=1)
    while due.day > 28:
        due += datetime.timedelta(days=1)
    entry = PropertyLedgerEntry.objects.create(
        property=Property.objects.create(
            name="Early",
            property_type="apartment",
            buying_value=Money(100000, "EUR"),
            buying_date=datetime.date(2020, 1, 1),
        ),
        flow_type=PropertyLedgerEntry.FlowType.INCOME,
        management_category="rent_collected",
        amount=Money(600, "EUR"),
        entry_date=due.replace(year=due.year - 1),
        recurrence_type=PropertyLedgerEntry.RecurrenceType.MONTHLY,
    )
    return entry, due


@pytest.mark.django_db
def test_check_ledger_occurrence_paid_early(write_key, paid_early):
    entry, due = paid_early
    result = call_tool(
        write_key,
        "check_ledger_occurrence",
        entry_id=entry.pk,
        occurrence_date=due.isoformat(),
        actual_date=TODAY.isoformat(),
        actual_amount="600",
    )
    assert result["checked"]
    assert result["actual_date"] == TODAY.isoformat()
    (occurrence,) = [
        occ for occ in entry.generate_occurrences() if occ["occurrence_date"] == due
    ]
    assert (occurrence["date"], occurrence["is_checked"]) == (TODAY, True)


@pytest.mark.django_db
def test_check_ledger_occurrence_refuses_the_one_after_the_next(write_key, paid_early):
    entry, due = paid_early
    with pytest.raises(ToolFailed, match="not a scheduled occurrence"):
        call_tool(
            write_key,
            "check_ledger_occurrence",
            entry_id=entry.pk,
            occurrence_date=due.replace(year=due.year + 1).isoformat(),
            actual_date=TODAY.isoformat(),
        )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"actual_date": (TODAY + datetime.timedelta(days=3)).isoformat()}, "future"),
        ({"actual_amount": "0"}, "positive"),
    ],
)
def test_check_ledger_occurrence_validates_the_actual_values(
    write_key, arguments, message
):
    pending = pending_occurrences(up_to=TODAY)[0]
    with pytest.raises(ToolFailed, match=message):
        call_tool(
            write_key,
            "check_ledger_occurrence",
            entry_id=pending.entry.pk,
            occurrence_date=pending.planned_date.isoformat(),
            **arguments,
        )


@pytest.mark.django_db
def test_list_budget_categories(api_key):
    result = call_tool(api_key, "list_budget_categories")
    assert len(result) == BudgetCategory.objects.count()
    assert {"id", "name", "kind", "parent_id"} == result[0].keys()


@pytest.mark.django_db
def test_save_budget_line_adds_then_edits(write_key, user):
    year = BudgetYear.objects.all()[0].year
    category = BudgetCategory.objects.filter(kind="expense")[0]
    created = call_tool(
        write_key,
        "save_budget_line",
        year=year,
        category_id=category.pk,
        label="Gym",
        amount="420",
        person_id=user.pk,
    )
    line = BudgetLine.objects.get(pk=created["id"])
    assert line.person == user
    assert line.amount.amount == 420
    call_tool(
        write_key,
        "save_budget_line",
        year=year,
        category_id=category.pk,
        label="Gym",
        amount="480",
        line_id=line.pk,
    )
    line.refresh_from_db()
    assert line.amount.amount == 480
    assert line.person is None


@pytest.mark.django_db
def test_save_budget_line_unknown_year(write_key):
    with pytest.raises(ToolFailed, match="No budget for 1900"):
        call_tool(
            write_key,
            "save_budget_line",
            year=1900,
            category_id=1,
            label="x",
            amount="1",
        )


@pytest.mark.django_db
def test_save_budget_line_refuses_a_negative_amount(write_key):
    year = BudgetYear.objects.all()[0].year
    category = BudgetCategory.objects.all()[0]
    with pytest.raises(ToolFailed, match="amount"):
        call_tool(
            write_key,
            "save_budget_line",
            year=year,
            category_id=category.pk,
            label="x",
            amount="-5",
        )


def _deposit(write_key, account, amount="250", **extra):
    return call_tool(
        write_key,
        "add_account_deposit",
        kind="saving",
        account_id=account.pk,
        amount=amount,
        date=TODAY.isoformat(),
        **extra,
    )


@pytest.mark.django_db
def test_add_account_deposit_refuses_a_duplicate(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    first = _deposit(write_key, account)
    with pytest.raises(ToolFailed, match=f"Deposit {first['id']} already"):
        _deposit(write_key, account)
    assert _deposit(write_key, account, amount="251")["id"] != first["id"]


@pytest.mark.django_db
def test_update_deposit_into_a_duplicate_is_refused(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    _deposit(write_key, account)
    other = _deposit(write_key, account, amount="251")
    with pytest.raises(ToolFailed, match="duplicate an existing entry"):
        call_tool(
            write_key,
            "update_deposit",
            kind="saving",
            deposit_id=other["id"],
            amount="250",
        )


@pytest.mark.django_db
def test_update_deposit_keeps_the_left_out_values(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    created = _deposit(write_key, account, origin="income", source="Salary")
    result = call_tool(
        write_key,
        "update_deposit",
        kind="saving",
        deposit_id=created["id"],
        amount="300",
    )
    deposit = SavingAccountDeposit.objects.get(pk=created["id"])
    assert deposit.amount.amount == 300
    assert deposit.origin == "income"
    assert deposit.source == "Salary"
    assert result["date"] == TODAY.isoformat()


@pytest.mark.django_db
def test_update_investment_deposit(write_key):
    deposit = InvestmentAccountDeposit.objects.all()[0]
    call_tool(
        write_key,
        "update_deposit",
        kind="investment",
        deposit_id=deposit.pk,
        date="2024-02-03",
        origin="transfer",
    )
    deposit.refresh_from_db()
    assert deposit.deposit_date == datetime.date(2024, 2, 3)
    assert deposit.origin == "transfer"


@pytest.mark.django_db
def test_update_deposit_reports_form_errors(write_key):
    deposit = InvestmentAccountDeposit.objects.all()[0]
    with pytest.raises(ToolFailed, match="origin"):
        call_tool(
            write_key,
            "update_deposit",
            kind="investment",
            deposit_id=deposit.pk,
            origin="lottery",
        )


@pytest.mark.django_db
def test_delete_deposit_needs_a_confirmation(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    created = _deposit(write_key, account)
    described = call_tool(
        write_key, "delete_deposit", kind="saving", deposit_id=created["id"]
    )
    assert described["deleted"] is False
    assert described["deposit"]["amount"]["amount"] == "250"
    assert SavingAccountDeposit.objects.filter(pk=created["id"]).exists()
    deleted = call_tool(
        write_key,
        "delete_deposit",
        kind="saving",
        deposit_id=created["id"],
        confirm=True,
    )
    assert deleted["deleted"] is True
    assert not SavingAccountDeposit.objects.filter(pk=created["id"]).exists()


def test_delete_deposit_is_flagged_destructive():
    tool = mcp._tool_manager.get_tool("delete_deposit")
    assert tool is not None and tool.annotations is not None
    assert tool.annotations.destructive_hint


@pytest.mark.django_db
def test_update_saving_account(write_key):
    account = SavingAccount.objects.filter(is_active=True)[0]
    owners = list(account.ownerships.values_list("user_id", "share"))
    result = call_tool(
        write_key,
        "update_account",
        kind="saving",
        account_id=account.pk,
        interest_rate="2.4",
        notes="Rate of the bank",
    )
    account.refresh_from_db()
    assert account.interest_rate == Decimal("2.4")
    assert account.commentaire == "Rate of the bank"
    assert result["interest_rate"] == "2.4"
    assert list(account.ownerships.values_list("user_id", "share")) == owners


@pytest.mark.django_db
def test_update_investment_account_and_other_asset(write_key):
    account = InvestmentAccount.objects.filter(is_active=True)[0]
    call_tool(
        write_key,
        "update_account",
        kind="investment",
        account_id=account.pk,
        institution="New bank",
    )
    account.refresh_from_db()
    assert account.institution == "New bank"
    asset = OtherAsset.objects.filter(is_active=True)[0]
    result = call_tool(
        write_key, "update_account", kind="other", account_id=asset.pk, name="Car"
    )
    assert result["name"] == "Car"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("kind", "model", "arguments", "message"),
    [
        ("investment", InvestmentAccount, {"interest_rate": "1"}, "Only a savings"),
        ("other", OtherAsset, {"institution": "Bank"}, "only a name and notes"),
    ],
)
def test_update_account_refuses_foreign_fields(
    write_key, kind, model, arguments, message
):
    account = model.objects.filter(is_active=True)[0]
    with pytest.raises(ToolFailed, match=message):
        call_tool(
            write_key, "update_account", kind=kind, account_id=account.pk, **arguments
        )


@pytest.mark.django_db
def test_update_holding(write_key):
    holding = InvestmentAccountHolding.objects.filter(is_active=True)[0]
    result = call_tool(
        write_key,
        "update_holding",
        holding_id=holding.pk,
        isin=" fr0010315770 ",
        asset_class="equities",
        initial_value="1234.5",
        initial_quantity="23.9945",
    )
    holding.refresh_from_db()
    assert holding.isin == "FR0010315770"
    assert holding.asset_class == "equities"
    assert holding.initial_value.amount == Decimal("1234.5")
    assert result["asset_class"] == "equities"
    assert holding.initial_quantity == Decimal("23.9945")
    assert result["initial_quantity"] == "23.9945"


@pytest.mark.django_db
def test_update_holding_validates_the_asset_class_and_the_isin(write_key):
    holding = InvestmentAccountHolding.objects.filter(is_active=True)[0]
    with pytest.raises(ToolFailed, match="asset_class"):
        call_tool(
            write_key, "update_holding", holding_id=holding.pk, asset_class="gold"
        )
    holding.auto_update_price = True
    holding.isin = "FR0010315770"
    holding.save()
    with pytest.raises(ToolFailed, match="auto_update_price"):
        call_tool(write_key, "update_holding", holding_id=holding.pk, isin="")


@pytest.fixture
def traded_holding(db):
    """A holding of 10 units."""
    account = InvestmentAccount.objects.filter(is_active=True)[0]
    return InvestmentAccountHolding.objects.create(
        account=account,
        name="Traded fund",
        initial_quantity=Decimal(10),
        initial_value=Money(500, account.currency),
        initial_valuation_date=TODAY - datetime.timedelta(days=100),
    )


@pytest.mark.django_db
def test_record_trade_buy_then_sell(write_key, traded_holding):
    account = traded_holding.account
    five_days_ago = TODAY - datetime.timedelta(days=5)
    cash = account.get_cash_value(five_days_ago).amount
    bought = call_tool(
        write_key,
        "record_trade",
        holding_id=traded_holding.pk,
        side="buy",
        quantity="2.5",
        unit_price="60",
        fees="1.5",
        date=five_days_ago.isoformat(),
    )
    assert bought["quantity_before"] == "10"
    assert bought["quantity_after"] == "12.5"
    assert bought["value"]["amount"] == "750"
    assert bought["cash_change"]["amount"] == "-151.5"
    assert Decimal(bought["cash_after"]["amount"]) == cash - Decimal("151.5")
    cash = account.current_cash_value.amount
    sold = call_tool(
        write_key,
        "record_trade",
        holding_id=traded_holding.pk,
        side="sell",
        quantity="12.5",
        unit_price="70",
        fees="2",
        date=TODAY.isoformat(),
    )
    assert sold["quantity_after"] == "0"
    assert sold["cash_change"]["amount"] == "873"
    assert account.current_cash_value.amount == cash + 873
    assert traded_holding.quantity == 0
    traded_holding.refresh_from_db()
    assert traded_holding.initial_value.amount == 500
    assert (
        InvestmentAccountHoldingHistory.objects.filter(holding=traded_holding).count()
        == 2
    )


@pytest.mark.django_db
def test_record_trade_can_leave_the_cash_unchanged(write_key, traded_holding):
    account = traded_holding.account
    five_days_ago = TODAY - datetime.timedelta(days=5)
    InvestmentAccountCash.objects.filter(account=account).delete()
    for days, amount in ((10, 1000), (2, 880)):
        InvestmentAccountCash.objects.create(
            account=account,
            value=Money(amount, account.currency),
            value_date=TODAY - datetime.timedelta(days=days),
        )
    before = list(account.cash_values.values_list("value_date", "value"))
    result = call_tool(
        write_key,
        "record_trade",
        holding_id=traded_holding.pk,
        side="buy",
        quantity="2",
        unit_price="60",
        date=five_days_ago.isoformat(),
        update_cash=False,
    )
    assert result["quantity_after"] == "12"
    assert result["cash_change"]["amount"] == "0"
    assert result["cash_after"]["amount"] == "1000"
    assert list(account.cash_values.values_list("value_date", "value")) == before
    # The history still tells what the trade cost.
    entry = InvestmentAccountHoldingHistory.objects.get(pk=result["id"])
    assert entry.cash_used.amount == 120


@pytest.mark.django_db
def test_add_holding_value_keeps_the_quantity_and_the_cash(write_key, traded_holding):
    account = traded_holding.account
    before = list(account.cash_values.values_list("value_date", "value"))
    day = TODAY - datetime.timedelta(days=5)
    first = call_tool(
        write_key,
        "add_holding_value",
        holding_id=traded_holding.pk,
        value="612.34",
        date=day.isoformat(),
    )
    assert first["replaced"] is False
    assert first["quantity"] == "10"
    assert first["value"] == {"amount": "612.34", "currency": account.currency}
    second = call_tool(
        write_key,
        "add_holding_value",
        holding_id=traded_holding.pk,
        value="650",
        date=day.isoformat(),
        quantity="10.5",
    )
    assert second["replaced"] is True
    assert second["id"] == first["id"]
    (entry,) = InvestmentAccountHoldingHistory.objects.filter(holding=traded_holding)
    assert entry.valuation_date == datetime.datetime.combine(day, datetime.time.min)
    assert entry.value.amount == 650
    assert entry.quantity == Decimal("10.5")
    assert entry.cash_used is None
    # A later value keeps the quantity of the previous one.
    later = call_tool(
        write_key,
        "add_holding_value",
        holding_id=traded_holding.pk,
        value="660",
        date=TODAY.isoformat(),
    )
    assert later["quantity"] == "10.5"
    assert traded_holding.value.amount == 660
    assert list(account.cash_values.values_list("value_date", "value")) == before


@pytest.mark.django_db
def test_add_holding_value_on_the_day_of_a_trade(write_key, traded_holding):
    account = traded_holding.account
    day = (TODAY - datetime.timedelta(days=5)).isoformat()
    holding_id = traded_holding.pk
    call_tool(
        write_key, "add_holding_value", holding_id=holding_id, value="600", date=day
    )
    trade = call_tool(
        write_key,
        "record_trade",
        holding_id=holding_id,
        side="buy",
        quantity="2",
        unit_price="60",
        date=day,
    )
    before = list(account.cash_values.values_list("value_date", "value"))
    result = call_tool(
        write_key, "add_holding_value", holding_id=holding_id, value="725", date=day
    )
    # The trade is the latest entry of the day: it takes the value.
    assert result["id"] == trade["id"]
    assert result["quantity"] == "12"
    assert result["date"] == trade["date"]
    entry = InvestmentAccountHoldingHistory.objects.get(pk=trade["id"])
    assert entry.cash_used.amount == 120
    assert traded_holding.value.amount == 725
    assert list(account.cash_values.values_list("value_date", "value")) == before


@pytest.mark.django_db
def test_add_holding_value_of_a_euro_fund(write_key):
    account = InvestmentAccount.objects.filter(is_active=True)[0]
    euro_fund = InvestmentAccountHolding.objects.create(
        account=account,
        name="Euro fund",
        asset_class=AssetClass.EURO_FUND,
        initial_value=Money(1000, account.currency),
        initial_valuation_date=TODAY - datetime.timedelta(days=100),
    )
    for value in ("1010", "1020"):
        result = call_tool(
            write_key,
            "add_holding_value",
            holding_id=euro_fund.pk,
            value=value,
            date=TODAY.isoformat(),
        )
        assert result["quantity"] is None
    (entry,) = InvestmentAccountHoldingHistory.objects.filter(holding=euro_fund)
    assert entry.quantity is None
    assert euro_fund.value.amount == 1020


@pytest.mark.django_db
def test_add_holding_value_refuses_invalid_calls(api_key, write_key, traded_holding):
    valid = {
        "holding_id": traded_holding.pk,
        "value": "600",
        "date": TODAY.isoformat(),
    }
    tomorrow = (TODAY + datetime.timedelta(days=1)).isoformat()
    for key, arguments, message in (
        (api_key, {}, "read-only"),
        (write_key, {"holding_id": 999999}, "Not found"),
        (write_key, {"date": tomorrow}, "future"),
        (write_key, {"value": "1e20"}, "value"),
    ):
        with pytest.raises(ToolFailed, match=message):
            call_tool(key, "add_holding_value", **(valid | arguments))
    assert not InvestmentAccountHoldingHistory.objects.filter(
        holding=traded_holding
    ).exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"quantity": "0"}, "must be positive"),
        ({"fees": "-1"}, "must be positive"),
        ({"date": (TODAY + datetime.timedelta(days=1)).isoformat()}, "future"),
        ({"side": "sell", "quantity": "11"}, "Only 10 units"),
    ],
)
def test_record_trade_refuses_invalid_trades(
    write_key, traded_holding, arguments, message
):
    trade = {
        "holding_id": traded_holding.pk,
        "side": "buy",
        "quantity": "1",
        "unit_price": "50",
        "date": TODAY.isoformat(),
    }
    with pytest.raises(ToolFailed, match=message):
        call_tool(write_key, "record_trade", **(trade | arguments))
    assert not InvestmentAccountHoldingHistory.objects.filter(
        holding=traded_holding
    ).exists()


@pytest.mark.django_db
def test_record_trade_refuses_closed_unknown_or_out_of_order(write_key, traded_holding):
    trade = {"side": "buy", "quantity": "1", "unit_price": "50"}
    yesterday = (TODAY - datetime.timedelta(days=1)).isoformat()
    call_tool(
        write_key,
        "record_trade",
        holding_id=traded_holding.pk,
        date=TODAY.isoformat(),
        **trade,
    )
    with pytest.raises(ToolFailed, match="date order"):
        call_tool(
            write_key,
            "record_trade",
            holding_id=traded_holding.pk,
            date=yesterday,
            **trade,
        )
    unknown = InvestmentAccountHolding.objects.create(
        account=traded_holding.account, name="Unknown quantity"
    )
    with pytest.raises(ToolFailed, match="quantity held is unknown"):
        call_tool(
            write_key, "record_trade", holding_id=unknown.pk, date=yesterday, **trade
        )
    unknown.is_active = False
    unknown.save()
    with pytest.raises(ToolFailed, match="closed"):
        call_tool(
            write_key, "record_trade", holding_id=unknown.pk, date=yesterday, **trade
        )


@pytest.mark.django_db
def test_get_data_quality_issues(api_key):
    holding, euro_fund = InvestmentAccountHolding.objects.filter(
        is_active=True, account__is_active=True
    )[:2]
    InvestmentAccountHolding.objects.filter(pk=holding.pk).update(
        asset_class="", isin="", initial_value=Money(0, holding.account.currency)
    )
    InvestmentAccountHolding.objects.filter(pk=euro_fund.pk).update(
        asset_class=AssetClass.EURO_FUND,
        isin="",
        initial_value=Money(0, euro_fund.account.currency),
    )
    saving = SavingAccount.objects.filter(is_active=True)[0]
    SavingAccount.objects.filter(pk=saving.pk).update(interest_rate=0)
    capped = next(
        a for a in SavingAccount.objects.filter(is_active=True) if a.ceiling_usage
    )
    SavingAccountDeposit.objects.create(
        account=capped, amount=Money(10**6, capped.currency), deposit_date=TODAY
    )
    empty = SavingAccount.objects.create(
        account_type=saving.account_type,
        name="Without deposit",
        opening_value=Money(0, "EUR"),
        opening_date=datetime.date(2024, 1, 1),
    )
    SavingAccountValue.objects.create(
        account=empty, value=Money(500, "EUR"), value_date=datetime.datetime(2025, 1, 1)
    )
    result = call_tool(api_key, "get_data_quality_issues")
    by_holding = {row["holding_id"]: row for row in result if row["kind"] == "holding"}
    assert by_holding[holding.pk]["issues"] == ["no_asset_class", "no_isin"]
    assert euro_fund.pk not in by_holding
    by_account = {
        row["account"]["id"]: row for row in result if row["kind"] == "saving"
    }
    assert "no_interest_rate" in by_account[saving.pk]["issues"]
    assert "deposit_ceiling_exceeded" in by_account[capped.pk]["issues"]
    assert "no_deposits_nor_opening_value" in by_account[empty.pk]["issues"]


def _monthly_rent_checked(prop) -> PropertyLedgerEntry:
    entry = PropertyLedgerEntry.objects.create(
        property=prop,
        flow_type=PropertyLedgerEntry.FlowType.INCOME,
        management_category="rent_collected",
        amount=Money(800, prop.currency),
        entry_date=datetime.date(2024, 1, 5),
        recurrence_type=PropertyLedgerEntry.RecurrenceType.MONTHLY,
    )
    PropertyLedgerEntryException.objects.create(
        parent_entry=entry, occurrence_date=datetime.date(2024, 1, 5), is_checked=True
    )
    return entry


@pytest.mark.django_db
def test_update_ledger_entry_keeps_the_amount_of_checked_occurrences(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    entry = _monthly_rent_checked(prop)
    call_tool(write_key, "update_ledger_entry", entry_id=entry.pk, amount="850")
    entry.refresh_from_db()
    assert entry.amount.amount == 850
    checked = PropertyLedgerEntryException.objects.get(parent_entry=entry)
    assert checked.amount_override is not None
    assert checked.amount_override.amount == 800


@pytest.mark.django_db
def test_update_ledger_entry_refuses_to_move_a_checked_recurrence(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    entry = _monthly_rent_checked(prop)
    with pytest.raises(ToolFailed, match="cannot be moved"):
        call_tool(
            write_key,
            "update_ledger_entry",
            entry_id=entry.pk,
            entry_date="2024-01-01",
        )


@pytest.mark.django_db
def test_update_ledger_entry_clears_the_recurrence_end(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    entry = _monthly_rent_checked(prop)
    entry.recurrence_end_date = datetime.date(2024, 12, 5)
    entry.save()
    result = call_tool(
        write_key, "update_ledger_entry", entry_id=entry.pk, recurrence_end_date=""
    )
    entry.refresh_from_db()
    assert entry.recurrence_end_date is None
    assert result["checked_occurrences"] == 1


@pytest.mark.django_db
def test_update_property_clears_the_lmnp_start_date(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    prop.lmnp_start_date = prop.buying_date + datetime.timedelta(days=30)
    prop.save()
    result = call_tool(
        write_key, "update_property", property_id=prop.pk, lmnp_start_date=""
    )
    prop.refresh_from_db()
    assert prop.lmnp_start_date is None
    assert result["amortization_start_date"] == prop.buying_date.isoformat()
