"""SCPI funds: investments, share prices and dividends."""

import datetime
from decimal import Decimal
from typing import Literal

from djmoney.money import Money

from mcp_server.serializers import money, percent, quantity, ref, to_json
from mcp_server.server import ToolInputError, glad_tool
from mcp_server.tools.common import (
    confirm_delete,
    edit_with_form,
    owners_data,
)
from property.forms import (
    SCPIBareOwnershipTheoreticalValueForm,
    SCPIDividendForm,
    SCPIInvestmentForm,
    SCPISharePriceForm,
)
from property.models import (
    SCPI,
    SCPIBareOwnershipTheoreticalValue,
    SCPIDividend,
    SCPIInvestment,
    SCPISharePrice,
)
from property.services.scpi import fund_summary

Ownership = Literal["full", "bare", "usufruct"]
#: Latest share prices and dividends returned by get_scpi.
LATEST = 12


def _investment(investment: SCPIInvestment, today: datetime.date) -> dict:
    return {
        "id": investment.pk,
        "subscription_date": to_json(investment.subscription_date),
        "enjoyment_date": to_json(investment.enjoyment_date),
        "sold_date": to_json(investment.sold_date),
        "shares": quantity(investment.shares_count),
        "unit_purchase_price": money(investment.unit_purchase_price),
        "ownership_type": investment.ownership_type,
        "dismemberment_end_date": to_json(investment.dismemberment_end_date),
        "bare_ownership_ratio_pct": percent(investment.bare_ownership_ratio),
        "invested": money(investment.get_total_invested()),
        "estimated_value": money(investment.get_estimated_value(today)),
        "estimated_resale_value": money(investment.get_estimated_resale_value(today)),
        "notes": investment.notes,
    }


def _summary(fund: SCPI, today: datetime.date) -> dict:
    data = fund_summary(fund, today, charts=False)
    return {
        "id": fund.pk,
        "name": fund.name,
        "management_company": fund.management_company,
        "dividend_recurrence": fund.dividend_recurrence,
        "invested": money(data["total_invested"]),
        "estimated_value": money(data["total_estimated_value"]),
        "estimated_resale_value": money(data["total_resale"]),
        "capital_gain": money(data["capital_gain"]),
        "capital_gain_pct": percent(data["gain_pct"]),
        "dividends_total": money(data["total_dividends"]),
        "dividends_last_12_months": money(data["last_year_dividends"]),
        "yield_last_12_months_pct": percent(data["net_rentability"]),
        "investments": [_investment(i, today) for i in data["investments"]],
    }


def _dividend(dividend: SCPIDividend) -> dict:
    return {
        "id": dividend.pk,
        "scpi": ref(dividend.scpi),
        "payment_date": to_json(dividend.payment_date),
        "gross_amount": money(dividend.gross_amount),
        "net_amount": money(dividend.net_amount),
        "notes": dividend.notes,
    }


def _price(price: SCPISharePrice) -> dict:
    return {
        "id": price.pk,
        "date": to_json(price.date),
        "subscription_value": money(price.subscription_value),
        "withdrawal_value": money(price.withdrawal_value),
    }


@glad_tool()
def list_scpis() -> list[dict]:
    """SCPI funds with their investments (shares, ownership, values), the
    amount invested, the estimated value and resale value, the capital gain
    and the dividends (total, last 12 months and yield)."""
    today = datetime.date.today()
    return [_summary(fund, today) for fund in SCPI.objects.all()]


@glad_tool()
def get_scpi(scpi_id: int) -> dict:
    """One SCPI fund: figures and investments as in list_scpis, fees, the
    latest share prices and the latest dividends, with their id."""
    today = datetime.date.today()
    fund = SCPI.objects.get(pk=scpi_id)
    return {
        **_summary(fund, today),
        "fees_pct": {
            "entry": percent(fund.entry_fee_rate),
            "exit": percent(fund.exit_fee_rate),
            "management": percent(fund.management_fee_rate),
        },
        "notes": fund.notes,
        "share_prices": [
            _price(p) for p in fund.share_prices.order_by("-date")[:LATEST]
        ],
        "dividends": [
            _dividend(d) for d in fund.dividends.order_by("-payment_date")[:LATEST]
        ],
    }


@glad_tool(write=True)
def add_scpi_dividend(
    scpi_id: int,
    payment_date: datetime.date,
    net_amount: Decimal,
    gross_amount: Decimal | None = None,
    notes: str = "",
) -> dict:
    """Record a dividend paid by an SCPI fund (all the investments of the
    fund together), net of the social charges, and gross when known, in the
    currency of the fund. A second dividend of the same net amount on the
    same day is refused as a duplicate."""
    fund = SCPI.objects.get(pk=scpi_id)
    currency = _currency(fund)
    duplicate = SCPIDividend.objects.filter(
        scpi=fund, payment_date=payment_date, net_amount=Money(net_amount, currency)
    ).first()
    if duplicate is not None:
        raise ToolInputError(
            f"Dividend {duplicate.pk} already has this amount on this day: check "
            "that this is not the same dividend, or change it with "
            "update_scpi_dividend."
        )
    saved = edit_with_form(
        SCPIDividend(scpi=fund),
        SCPIDividendForm,
        {
            "payment_date": payment_date,
            "net_amount": Money(net_amount, currency),
            "gross_amount": None
            if gross_amount is None
            else Money(gross_amount, currency),
            "notes": notes,
        },
    )
    return _dividend(saved)


def _currency(fund: SCPI) -> str:
    """Currency of a fund: the one of its investments, else of its prices."""
    investment = fund.investments.first()
    if investment is not None:
        return str(investment.unit_purchase_price.currency)
    price = fund.share_prices.first()
    return str(price.subscription_value.currency) if price else "EUR"


@glad_tool(write=True)
def update_scpi_dividend(
    dividend_id: int,
    payment_date: datetime.date | None = None,
    net_amount: Decimal | None = None,
    gross_amount: Decimal | None = None,
    notes: str | None = None,
) -> dict:
    """Correct a dividend of an SCPI fund; the arguments left out keep their
    value."""
    dividend = SCPIDividend.objects.select_related("scpi").get(pk=dividend_id)
    currency = str(dividend.net_amount.currency)
    saved = edit_with_form(
        dividend,
        SCPIDividendForm,
        {
            "payment_date": payment_date,
            "net_amount": None if net_amount is None else Money(net_amount, currency),
            "gross_amount": None
            if gross_amount is None
            else Money(gross_amount, currency),
            "notes": notes,
        },
    )
    return _dividend(saved)


@glad_tool(write=True, destructive=True)
def delete_scpi_dividend(dividend_id: int, confirm: bool = False) -> dict:
    """Delete a dividend of an SCPI fund entered by mistake or twice. Without
    *confirm*, only describe it: show it to the user and call again with
    confirm=true once they agree."""
    dividend = SCPIDividend.objects.select_related("scpi").get(pk=dividend_id)
    return confirm_delete(dividend, "dividend", _dividend(dividend), confirm)


@glad_tool(write=True)
def add_scpi_share_price(
    scpi_id: int,
    date: datetime.date,
    subscription_value: Decimal,
    withdrawal_value: Decimal | None = None,
) -> dict:
    """Record the share price of an SCPI fund published at *date*: the
    subscription price, and the withdrawal price when the fund gives it (the
    resale values use it). A fund has one price per date: a new one
    replaces it."""
    fund = SCPI.objects.get(pk=scpi_id)
    currency = _currency(fund)
    price = SCPISharePrice.objects.filter(scpi=fund, date=date).first()
    saved = edit_with_form(
        price or SCPISharePrice(scpi=fund),
        SCPISharePriceForm,
        {
            "date": date,
            "subscription_value": Money(subscription_value, currency),
            "withdrawal_value": None
            if withdrawal_value is None
            else Money(withdrawal_value, currency),
        },
    )
    return {"scpi": ref(fund), "replaced": price is not None, **_price(saved)}


@glad_tool(write=True)
def save_scpi_investment(
    investment_id: int | None = None,
    scpi_id: int | None = None,
    subscription_date: datetime.date | None = None,
    shares: Decimal | None = None,
    unit_purchase_price: Decimal | None = None,
    enjoyment_date: datetime.date | Literal[""] | None = None,
    sold_date: datetime.date | Literal[""] | None = None,
    ownership_type: Ownership | None = None,
    dismemberment_start_date: datetime.date | Literal[""] | None = None,
    dismemberment_end_date: datetime.date | Literal[""] | None = None,
    bare_ownership_ratio: Decimal | None = None,
    notes: str | None = None,
    owner_ids: list[int] | None = None,
    currency: str = "EUR",
) -> dict:
    """Add a purchase of shares of an SCPI fund, or change the investment
    *investment_id* (see list_scpis), as when the shares are sold
    (*sold_date*); the arguments left out keep their value, "" clears a
    date. *unit_purchase_price* includes the entry fees. A bare or usufruct
    ownership needs the dismemberment dates and the bare ownership ratio
    (percent). *owner_ids* are household members (list_household_members):
    the current owners by default, the owner of the API key for a new
    investment. *currency* only applies to a new investment."""
    if investment_id:
        investment = SCPIInvestment.objects.select_related("scpi").get(pk=investment_id)
        currency = str(investment.unit_purchase_price.currency)
    else:
        if scpi_id is None:
            raise ToolInputError("Give the SCPI fund of the new investment.")
        investment = SCPIInvestment()
    saved = edit_with_form(
        investment,
        SCPIInvestmentForm,
        {
            "scpi": None if scpi_id is None else SCPI.objects.get(pk=scpi_id),
            "subscription_date": subscription_date,
            "shares_count": shares,
            "unit_purchase_price": None
            if unit_purchase_price is None
            else Money(unit_purchase_price, currency),
            "enjoyment_date": enjoyment_date,
            "sold_date": sold_date,
            "ownership_type": ownership_type,
            "dismemberment_start_date": dismemberment_start_date,
            "dismemberment_end_date": dismemberment_end_date,
            "bare_ownership_ratio": bare_ownership_ratio,
            "notes": notes,
        },
        extra=owners_data(owner_ids, investment),
    )
    return {"scpi": ref(saved.scpi), **_investment(saved, datetime.date.today())}


@glad_tool(write=True)
def add_scpi_theoretical_value(
    investment_id: int, date: datetime.date, value: Decimal, notes: str = ""
) -> dict:
    """Record the theoretical value at *date* of a dismembered SCPI
    investment (bare ownership or usufruct), given by the seller or the
    management company; it replaces the linear estimate. An investment has
    one value per date: a new one replaces it."""
    investment = SCPIInvestment.objects.select_related("scpi").get(pk=investment_id)
    if investment.ownership_type == SCPIInvestment.OwnershipType.FULL:
        raise ToolInputError("This investment is in full ownership.")
    existing = SCPIBareOwnershipTheoreticalValue.objects.filter(
        investment=investment, date=date
    ).first()
    saved = edit_with_form(
        existing or SCPIBareOwnershipTheoreticalValue(investment=investment),
        SCPIBareOwnershipTheoreticalValueForm,
        {
            "date": date,
            "value": Money(value, investment.unit_purchase_price.currency),
            "notes": notes,
        },
    )
    return {
        "id": saved.pk,
        "investment": ref(investment),
        "date": to_json(saved.date),
        "value": money(saved.value),
        "replaced": existing is not None,
    }
