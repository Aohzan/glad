"""Tests of the loan, ledger occurrence and property tools."""

import datetime
from decimal import Decimal

import pytest
from djmoney.money import Money

from mcp_server.tests.conftest import ToolFailed, call_tool
from property.models import (
    Property,
    PropertyLedgerEntry,
    PropertyLedgerEntryException,
    PropertyLoan,
    PropertyLoanAmortizationEntry,
    PropertyValue,
)
from property.services.checks import check_occurrence

TODAY = datetime.date.today()


def _loan() -> PropertyLoan:
    return PropertyLoan.objects.filter(amortization_entries__isnull=True)[0]


@pytest.mark.django_db
def test_get_loan(api_key):
    loan = _loan()
    result = call_tool(
        api_key,
        "get_loan",
        loan_id=loan.pk,
        date_from=loan.start_date.isoformat(),
        date_to=(loan.start_date + datetime.timedelta(days=95)).isoformat(),
    )
    assert result["id"] == loan.pk
    assert result["has_bank_table"] is False
    assert 2 <= len(result["installments"]) <= 4
    first = result["installments"][0]
    assert set(first) == {
        "date",
        "capital",
        "interest",
        "insurance",
        "remaining_balance",
    }


@pytest.mark.django_db
def test_get_loan_defaults_to_the_current_year(api_key):
    result = call_tool(api_key, "get_loan", loan_id=_loan().pk)
    assert all(i["date"].startswith(str(TODAY.year)) for i in result["installments"])


@pytest.mark.django_db
def test_get_loan_refuses_a_reversed_period(api_key):
    with pytest.raises(ToolFailed, match="before date_from"):
        call_tool(
            api_key,
            "get_loan",
            loan_id=_loan().pk,
            date_from="2025-02-01",
            date_to="2025-01-01",
        )


@pytest.mark.django_db
def test_save_loan_adds_then_changes_a_loan(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    with pytest.raises(ToolFailed, match="duration"):
        call_tool(write_key, "save_loan", property_id=prop.pk, name="Works")
    added = call_tool(
        write_key,
        "save_loan",
        property_id=prop.pk,
        name="Works",
        lender="Bank",
        start_date="2025-01-10",
        first_payment_date="2025-02-10",
        duration_months=60,
        original_amount="20000",
        interest_rate="3",
    )
    loan = PropertyLoan.objects.get(pk=added["id"])
    assert loan.end_date == datetime.date(2030, 1, 10)
    assert loan.monthly_payment is not None
    assert added["duration_months"] == 60

    changed = call_tool(
        write_key,
        "save_loan",
        property_id=prop.pk,
        loan_id=loan.pk,
        insurance_rate="0.3",
    )
    assert changed["insurance_rate"] == "0.3"
    assert changed["duration_months"] == 60
    assert changed["monthly_insurance"] is not None

    call_tool(write_key, "delete_loan", loan_id=loan.pk, confirm=True)
    assert not PropertyLoan.objects.filter(pk=loan.pk).exists()


@pytest.mark.django_db
def test_save_loan_runs_the_form_validation(write_key):
    loan = _loan()
    with pytest.raises(ToolFailed, match="first_payment_date"):
        call_tool(
            write_key,
            "save_loan",
            property_id=loan.property_id,
            loan_id=loan.pk,
            first_payment_date=loan.start_date.isoformat(),
        )


@pytest.mark.django_db
def test_set_loan_schedule_from_the_terms(write_key):
    loan = _loan()
    described = call_tool(write_key, "set_loan_schedule", loan_id=loan.pk)
    assert described["replaced"] is False
    assert described["replaced_rows"] == 0
    assert described["new_rows"] == loan.get_duration_months()
    assert not loan.amortization_entries.exists()

    replaced = call_tool(write_key, "set_loan_schedule", loan_id=loan.pk, confirm=True)
    assert replaced["replaced"] is True
    assert loan.amortization_entries.count() == described["new_rows"]


@pytest.mark.django_db
def test_set_loan_schedule_from_bank_rows(write_key):
    loan = _loan()
    rows = [
        {
            "date": "2025-02-10",
            "capital": "400",
            "interest": "50",
            "remaining_balance": "600",
        },
        {
            "date": "2025-03-10",
            "capital": "600",
            "interest": "20",
            "remaining_balance": "0",
        },
    ]
    described = call_tool(write_key, "set_loan_schedule", loan_id=loan.pk, rows=rows)
    assert described["warnings"]  # The table does not start from the amount.
    call_tool(write_key, "set_loan_schedule", loan_id=loan.pk, rows=rows, confirm=True)
    entries = PropertyLoanAmortizationEntry.objects.filter(loan=loan).order_by("date")
    assert [e.capital.amount for e in entries] == [Decimal(400), Decimal(600)]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (
            [{"date": "2025-02-10", "capital": "1", "interest": "1"}] * 2,
            "Several rows",
        ),
        ([{"date": "2025-02-10", "capital": "-1", "interest": "1"}], "negative"),
    ],
)
def test_set_loan_schedule_refuses_invalid_rows(write_key, rows, message):
    rows = [{**row, "remaining_balance": "0"} for row in rows]
    with pytest.raises(ToolFailed, match=message):
        call_tool(write_key, "set_loan_schedule", loan_id=_loan().pk, rows=rows)


@pytest.mark.django_db
def test_set_loan_schedule_refuses_an_empty_table(write_key):
    with pytest.raises(ToolFailed, match="no installment"):
        call_tool(write_key, "set_loan_schedule", loan_id=_loan().pk, rows=[])


def _rent() -> tuple[PropertyLedgerEntry, datetime.date]:
    """A monthly entry of an active property and its latest past occurrence."""
    prop = Property.objects.filter(is_active=True)[0]
    entry = PropertyLedgerEntry.objects.create(
        property=prop,
        flow_type=PropertyLedgerEntry.FlowType.INCOME,
        management_category="rent_collected",
        amount=Money(700, prop.currency),
        entry_date=TODAY.replace(day=1) - datetime.timedelta(days=90),
        recurrence_type=PropertyLedgerEntry.RecurrenceType.MONTHLY,
        description="Rent",
    )
    occurrence = max(
        occ["occurrence_date"]
        for occ in entry.generate_occurrences()
        if occ["occurrence_date"] <= TODAY
    )
    return entry, occurrence


@pytest.mark.django_db
def test_uncheck_ledger_occurrence(write_key):
    entry, occurrence = _rent()
    check_occurrence(entry, occurrence, actual_amount=Money(650, entry.amount.currency))
    result = call_tool(
        write_key,
        "uncheck_ledger_occurrence",
        entry_id=entry.pk,
        occurrence_date=occurrence.isoformat(),
    )
    assert result["checked"] is False
    assert result["amount"]["amount"] == "650"


@pytest.mark.django_db
def test_update_ledger_occurrence(write_key):
    entry, occurrence = _rent()
    result = call_tool(
        write_key,
        "update_ledger_occurrence",
        entry_id=entry.pk,
        occurrence_date=occurrence.isoformat(),
        amount="720",
        notes="Late fee",
    )
    assert result["amount"]["amount"] == "720"
    assert result["notes"] == "Late fee"
    assert result["description"] == "Rent"
    exception = PropertyLedgerEntryException.objects.get(parent_entry=entry)
    assert exception.amount_override == Money(720, entry.amount.currency)

    again = call_tool(
        write_key,
        "update_ledger_occurrence",
        entry_id=entry.pk,
        occurrence_date=occurrence.isoformat(),
        description="Rent of the month",
    )
    assert again["amount"]["amount"] == "720"
    assert again["description"] == "Rent of the month"


@pytest.mark.django_db
def test_occurrence_tools_refuse_a_wrong_date_or_entry(write_key):
    entry, occurrence = _rent()
    with pytest.raises(ToolFailed, match="not a scheduled occurrence"):
        call_tool(
            write_key,
            "update_ledger_occurrence",
            entry_id=entry.pk,
            occurrence_date=(occurrence + datetime.timedelta(days=3)).isoformat(),
            amount="1",
        )
    single = PropertyLedgerEntry.objects.create(
        property=entry.property,
        flow_type=PropertyLedgerEntry.FlowType.EXPENSE,
        management_category="maintenance",
        amount=Money(10, entry.amount.currency),
        entry_date=TODAY,
    )
    with pytest.raises(ToolFailed, match="not recurring"):
        call_tool(
            write_key,
            "uncheck_ledger_occurrence",
            entry_id=single.pk,
            occurrence_date=TODAY.isoformat(),
        )


@pytest.mark.django_db
def test_delete_ledger_occurrence(write_key):
    entry, occurrence = _rent()
    described = call_tool(
        write_key,
        "delete_ledger_occurrence",
        entry_id=entry.pk,
        occurrence_date=occurrence.isoformat(),
    )
    assert described["deleted"] is False
    assert not PropertyLedgerEntryException.objects.filter(parent_entry=entry).exists()
    call_tool(
        write_key,
        "delete_ledger_occurrence",
        entry_id=entry.pk,
        occurrence_date=occurrence.isoformat(),
        confirm=True,
    )
    assert PropertyLedgerEntryException.objects.get(parent_entry=entry).is_deleted


@pytest.mark.django_db
def test_delete_ledger_occurrence_and_the_later_ones(write_key):
    entry, occurrence = _rent()
    check_occurrence(entry, occurrence)
    call_tool(
        write_key,
        "delete_ledger_occurrence",
        entry_id=entry.pk,
        occurrence_date=occurrence.isoformat(),
        scope="future",
        confirm=True,
    )
    entry.refresh_from_db()
    assert entry.recurrence_end_date == occurrence - datetime.timedelta(days=1)
    assert not PropertyLedgerEntryException.objects.filter(parent_entry=entry).exists()


@pytest.mark.django_db
def test_update_property_energy_rating_and_sale(write_key):
    prop = Property.objects.filter(is_active=True)[0]
    result = call_tool(
        write_key,
        "update_property",
        property_id=prop.pk,
        dpe_rating="B",
        dpe_date=TODAY.isoformat(),
        selling_date=TODAY.isoformat(),
        selling_value="310000",
        is_active=False,
    )
    prop.refresh_from_db()
    assert prop.dpe_rating == "B"
    assert prop.selling_value == Money(310000, prop.currency)
    assert prop.is_active is False
    assert result["is_active"] is False
    assert result["selling_date"] == TODAY.isoformat()


@pytest.mark.django_db
def test_get_property_valuations_and_delete_one(write_key):
    prop = Property.objects.filter(is_active=True, property_values__isnull=False)[0]
    result = call_tool(write_key, "get_property", property_id=prop.pk)
    value_id = result["valuations"][0]["id"]
    assert PropertyValue.objects.get(pk=value_id).property == prop
    described = call_tool(write_key, "delete_property_value", value_id=value_id)
    assert described["deleted"] is False
    call_tool(write_key, "delete_property_value", value_id=value_id, confirm=True)
    assert not PropertyValue.objects.filter(pk=value_id).exists()
