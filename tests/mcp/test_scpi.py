"""Tests of the SCPI tools."""

import datetime
from decimal import Decimal

import pytest
from djmoney.money import Money

from base.services.ownership import ownerships_of
from mcp_server.tests.conftest import ToolFailed, call_tool
from property.models import (
    SCPI,
    SCPIBareOwnershipTheoreticalValue,
    SCPIDividend,
    SCPIInvestment,
    SCPISharePrice,
)

TODAY = datetime.date.today()


def _fund() -> SCPI:
    return SCPI.objects.filter(investments__isnull=False).distinct()[0]


@pytest.mark.django_db
def test_list_scpis(api_key):
    result = call_tool(api_key, "list_scpis")
    fund = _fund()
    row = next(r for r in result if r["id"] == fund.pk)
    assert row["investments"]
    assert row["invested"]["amount"]
    assert "yield_last_12_months_pct" in row


@pytest.mark.django_db
def test_get_scpi(api_key):
    fund = _fund()
    result = call_tool(api_key, "get_scpi", scpi_id=fund.pk)
    assert result["name"] == fund.name
    assert set(result["fees_pct"]) == {"entry", "exit", "management"}
    assert len(result["dividends"]) <= 12
    if fund.dividends.exists():
        assert result["dividends"][0]["id"]


@pytest.mark.django_db
def test_add_update_and_delete_a_dividend(write_key):
    fund = _fund()
    added = call_tool(
        write_key,
        "add_scpi_dividend",
        scpi_id=fund.pk,
        payment_date=TODAY.isoformat(),
        net_amount="123.45",
        gross_amount="150",
    )
    dividend = SCPIDividend.objects.get(pk=added["id"])
    assert dividend.scpi == fund
    assert dividend.net_amount.amount == Decimal("123.45")

    with pytest.raises(ToolFailed, match="already has this amount"):
        call_tool(
            write_key,
            "add_scpi_dividend",
            scpi_id=fund.pk,
            payment_date=TODAY.isoformat(),
            net_amount="123.45",
        )

    updated = call_tool(
        write_key, "update_scpi_dividend", dividend_id=dividend.pk, notes="Q4"
    )
    assert updated["notes"] == "Q4"
    assert updated["net_amount"]["amount"] == "123.45"

    described = call_tool(write_key, "delete_scpi_dividend", dividend_id=dividend.pk)
    assert described["deleted"] is False
    call_tool(write_key, "delete_scpi_dividend", dividend_id=dividend.pk, confirm=True)
    assert not SCPIDividend.objects.filter(pk=dividend.pk).exists()


@pytest.mark.django_db
def test_add_scpi_share_price_replaces_the_same_date(write_key):
    fund = _fund()
    first = call_tool(
        write_key,
        "add_scpi_share_price",
        scpi_id=fund.pk,
        date=TODAY.isoformat(),
        subscription_value="200",
    )
    assert first["replaced"] is False
    second = call_tool(
        write_key,
        "add_scpi_share_price",
        scpi_id=fund.pk,
        date=TODAY.isoformat(),
        subscription_value="210",
        withdrawal_value="190",
    )
    assert second["replaced"] is True
    price = SCPISharePrice.objects.get(scpi=fund, date=TODAY)
    assert price.subscription_value.amount == Decimal(210)
    assert price.withdrawal_value.amount == Decimal(190)


@pytest.mark.django_db
def test_save_scpi_investment_creates_then_sells(write_key):
    fund = _fund()
    added = call_tool(
        write_key,
        "save_scpi_investment",
        scpi_id=fund.pk,
        subscription_date=TODAY.isoformat(),
        shares="10",
        unit_purchase_price="250",
        ownership_type="full",
    )
    investment = SCPIInvestment.objects.get(pk=added["id"])
    assert investment.shares_count == Decimal(10)
    assert [row.user for row in ownerships_of(investment)] == [write_key.user]

    sold = call_tool(
        write_key,
        "save_scpi_investment",
        investment_id=investment.pk,
        sold_date=TODAY.isoformat(),
    )
    assert sold["sold_date"] == TODAY.isoformat()
    assert sold["shares"] == "10"
    assert [row.user for row in ownerships_of(investment)] == [write_key.user]


@pytest.mark.django_db
def test_save_scpi_investment_checks_its_input(write_key):
    with pytest.raises(ToolFailed, match="SCPI fund"):
        call_tool(write_key, "save_scpi_investment", shares="1")
    with pytest.raises(ToolFailed, match="household members"):
        call_tool(
            write_key,
            "save_scpi_investment",
            scpi_id=_fund().pk,
            subscription_date=TODAY.isoformat(),
            shares="1",
            unit_purchase_price="200",
            ownership_type="full",
            owner_ids=[0],
        )


@pytest.mark.django_db
def test_add_scpi_theoretical_value(write_key):
    investment = SCPIInvestment.objects.filter(
        ownership_type=SCPIInvestment.OwnershipType.FULL
    )[0]
    with pytest.raises(ToolFailed, match="full ownership"):
        call_tool(
            write_key,
            "add_scpi_theoretical_value",
            investment_id=investment.pk,
            date=TODAY.isoformat(),
            value="1000",
        )
    investment.ownership_type = SCPIInvestment.OwnershipType.BARE
    investment.dismemberment_start_date = investment.subscription_date
    investment.dismemberment_end_date = TODAY + datetime.timedelta(days=3650)
    investment.bare_ownership_ratio = Decimal(70)
    investment.save()
    for value in ("1000", "1100"):
        result = call_tool(
            write_key,
            "add_scpi_theoretical_value",
            investment_id=investment.pk,
            date=TODAY.isoformat(),
            value=value,
        )
    assert result["replaced"] is True
    stored = SCPIBareOwnershipTheoreticalValue.objects.get(investment=investment)
    assert stored.value == Money(1100, investment.unit_purchase_price.currency)
