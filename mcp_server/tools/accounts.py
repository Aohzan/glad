"""Creation and corrections of the accounts, holdings and other assets, and
the household members who own them."""

import datetime
from decimal import Decimal
from typing import Literal

from django.conf import settings
from djmoney.money import Money

from accounts.models import is_child
from base.choices import AssetClass, Liquidity
from base.models import display_name, household_members
from finance.forms import (
    EuroFundRateForm,
    InvestmentAccountForm,
    InvestmentAccountHoldingForm,
    OtherAssetForm,
    SavingAccountForm,
)
from finance.models.investment_account import (
    EuroFundRate,
    InvestmentAccount,
    InvestmentAccountCash,
    InvestmentAccountHolding,
    InvestmentAccountHoldingHistory,
    InvestmentAccountType,
)
from finance.models.other_asset import OtherAsset, OtherAssetValue
from finance.models.saving_account import (
    SavingAccount,
    SavingAccountType,
    SavingAccountValue,
)
from mcp_server.serializers import money, percent, quantity, ref, to_json
from mcp_server.server import ToolInputError, glad_tool
from mcp_server.tools.common import (
    confirm_delete,
    edit_with_form,
    owners_data,
    save_form,
)

Origin = Literal["unknown", "income", "transfer", "exceptional", "employer"]
#: History entries returned by get_holding by default.
HISTORY = 24


@glad_tool()
def list_household_members() -> list[dict]:
    """Members of the household (id, name, child or adult): the owners of
    the assets, and the person of a budget line."""
    return [
        {
            "id": user.pk,
            "name": display_name(user),
            "is_child": is_child(user),
        }
        for user in household_members()
    ]


@glad_tool()
def list_account_types() -> dict:
    """Types of savings accounts (Livret A, LDDS…) and of investment
    accounts (life insurance, PEA, securities account…), to create an
    account with create_account."""
    return {
        "saving": [
            {"id": t.pk, "name": str(t), "code": t.code or ""}
            for t in SavingAccountType.objects.all()
        ],
        "investment": [
            {"id": t.pk, "name": str(t), "code": t.code or ""}
            for t in InvestmentAccountType.objects.all()
        ],
    }


def create_account(
    kind: Literal["saving", "investment", "other"],
    name: str,
    opening_date: datetime.date,
    opening_value: Decimal = Decimal(0),
    currency: str = "",
    account_type_id: int | None = None,
    institution: str = "",
    interest_rate: Decimal | None = None,
    opening_origin: Origin = "unknown",
    category: str = "other",
    quantity: Decimal | None = None,
    ticker: str = "",
    liquidity: str = "",
    notes: str = "",
    owner_ids: list[int] | None = None,
) -> dict:
    """Create a savings account, an investment account or an other asset,
    as its creation page does. A savings or investment account needs an
    *account_type_id* (list_account_types); *opening_value* is its balance
    (savings) or cash (investment) at *opening_date*, *opening_origin* where
    that money comes from. An other asset (*category*: {categories}) takes
    *opening_value* as its acquisition value (fees included) at
    *opening_date*, an optional *quantity* and market *ticker*, and a
    *liquidity* ({liquidities}; empty: the default of the category).
    *owner_ids* are household members (list_household_members), the owner
    of the API key by default; *currency* defaults to the main currency.
    Add the holdings of an investment account with add_holding."""
    currency = currency or settings.DEFAULT_CURRENCY
    value = Money(opening_value, currency)
    owners = owners_data(owner_ids)
    if kind == "other":
        saved = edit_with_form(
            OtherAsset(),
            OtherAssetForm,
            {
                "name": name,
                "category": category,
                "acquisition_date": opening_date,
                "acquisition_value": value,
                "quantity": quantity,
                "ticker": ticker,
                "liquidity": liquidity,
                "is_active": True,
                "notes": notes,
            },
            extra=owners,
        )
        return {"kind": kind, "id": saved.pk, "name": saved.name}
    if account_type_id is None:
        raise ToolInputError("Give the account type (see list_account_types).")
    common = {
        "name": name,
        "account_type": account_type_id,
        "institution": institution,
        "commentaire": notes,
        "opening_date": opening_date,
        "opening_origin": opening_origin,
        "is_active": True,
    }
    if kind == "saving":
        saved = edit_with_form(
            SavingAccount(),
            SavingAccountForm,
            {**common, "opening_value": value, "interest_rate": interest_rate},
            extra=owners,
        )
    else:
        saved = edit_with_form(
            InvestmentAccount(),
            InvestmentAccountForm,
            {**common, "opening_cash_value": value},
            extra=owners,
        )
    return {
        "kind": kind,
        "id": saved.pk,
        "name": str(saved),
        "type": str(saved.account_type),
        "value": money(saved.current_value),
    }


create_account.__doc__ = (
    (create_account.__doc__ or "")
    .replace("{categories}", ", ".join(OtherAsset.Category.values))
    .replace("{liquidities}", ", ".join(Liquidity.values))
)
glad_tool(write=True)(create_account)


def _holding_json(holding: InvestmentAccountHolding) -> dict:
    return {
        "id": holding.pk,
        "account": ref(holding.account),
        "name": holding.name or holding.code or "",
        "code": holding.code or "",
        "isin": holding.isin or "",
        "asset_class": holding.asset_class or "unclassified",
        "is_active": holding.is_active,
        "quantity": quantity(holding.quantity),
        "value": money(holding.value),
        "initial_quantity": quantity(holding.initial_quantity),
        "initial_value": money(holding.initial_value),
        "initial_valuation_date": to_json(holding.initial_valuation_date),
    }


def add_holding(
    account_id: int,
    name: str,
    asset_class: str,
    initial_quantity: Decimal,
    initial_value: Decimal,
    initial_valuation_date: datetime.date,
    isin: str = "",
    code: str = "",
    issuer: str = "",
    fees: Decimal | None = None,
    auto_update_price: bool = False,
) -> dict:
    """Add a holding (a fund, a share, an ETF, a euro fund…) to an
    investment account, as its creation page does. For a new purchase, give
    the quantity bought and its total cost (fees included) as
    *initial_quantity* and *initial_value* at *initial_valuation_date*; the
    account cash is not debited: lower it with add_account_value. Later
    purchases and sales go through record_trade, later values through
    add_holding_value. *asset_class* is one of:
    {asset_classes}. *fees* are the yearly fees in percent;
    *auto_update_price* updates the price from the market, which needs the
    *isin*."""
    account = InvestmentAccount.objects.get(pk=account_id)
    saved = edit_with_form(
        InvestmentAccountHolding(account=account),
        InvestmentAccountHoldingForm,
        {
            "name": name,
            "code": code,
            "isin": isin.strip().upper(),
            "fees": fees,
            "issuer": issuer,
            "asset_class": asset_class,
            "is_active": True,
            "auto_update_price": auto_update_price,
            "initial_quantity": initial_quantity,
            "initial_value": Money(initial_value, account.currency),
            "initial_valuation_date": initial_valuation_date,
        },
    )
    return _holding_json(saved)


add_holding.__doc__ = (add_holding.__doc__ or "").replace(
    "{asset_classes}", ", ".join(AssetClass.values)
)
glad_tool(write=True)(add_holding)


@glad_tool()
def get_holding(holding_id: int, history: int = HISTORY) -> dict:
    """One holding of an investment account: its details, its *history*
    latest values and trades (with their id, quantity and the cash they
    used), and the yearly rates of a euro fund."""
    holding = InvestmentAccountHolding.objects.select_related("account").get(
        pk=holding_id
    )
    history = max(1, min(history, 500))
    return {
        **_holding_json(holding),
        "history": [
            {
                "id": entry.pk,
                "date": to_json(entry.valuation_date),
                "quantity": quantity(entry.quantity),
                "value": money(entry.value),
                "cash_used": money(entry.cash_used),
            }
            for entry in InvestmentAccountHoldingHistory.objects.filter(
                holding=holding
            ).order_by("-valuation_date")[:history]
        ],
        "euro_fund_rates": [
            {
                "id": rate.pk,
                "year": rate.year,
                "rate_pct": percent(rate.rate),
                "notes": rate.notes,
            }
            for rate in holding.euro_fund_rates.order_by("-year")
        ]
        if holding.is_euro_fund
        else None,
    }


@glad_tool(write=True, destructive=True)
def delete_holding(holding_id: int, confirm: bool = False) -> dict:
    """Delete a holding entered by mistake, with its history and euro fund
    rates; a holding sold or closed is kept and closed instead
    (update_holding with is_active=false). Without *confirm*, only describe
    it: show it to the user and call again with confirm=true once they
    agree."""
    holding = InvestmentAccountHolding.objects.select_related("account").get(
        pk=holding_id
    )
    return confirm_delete(holding, "holding", _holding_json(holding), confirm)


@glad_tool(write=True)
def save_euro_fund_rate(
    holding_id: int, year: int, rate: Decimal, notes: str = ""
) -> dict:
    """Record the yearly rate credited by a euro fund of a life insurance (in
    percent, net of management fees, as the yearly statement gives it). A
    year has one rate: a new one replaces it."""
    holding = InvestmentAccountHolding.objects.get(pk=holding_id)
    if not holding.is_euro_fund:
        raise ToolInputError("This holding is not a euro fund.")
    existing = EuroFundRate.objects.filter(holding=holding, year=year).first()
    form = EuroFundRateForm(
        {"year": str(year), "rate": str(rate), "notes": notes},
        instance=existing or EuroFundRate(holding=holding),
    )
    saved = save_form(form)
    return {
        "id": saved.pk,
        "holding": ref(holding),
        "year": saved.year,
        "rate_pct": percent(saved.rate),
        "notes": saved.notes,
        "replaced": existing is not None,
    }


@glad_tool(write=True, destructive=True)
def delete_euro_fund_rate(rate_id: int, confirm: bool = False) -> dict:
    """Delete a yearly rate of a euro fund. Without *confirm*, only describe
    it: show it to the user and call again with confirm=true once they
    agree."""
    rate = EuroFundRate.objects.select_related("holding").get(pk=rate_id)
    described = {
        "id": rate.pk,
        "holding": ref(rate.holding),
        "year": rate.year,
        "rate_pct": percent(rate.rate),
    }
    return confirm_delete(rate, "rate", described, confirm)


#: Model of the values of each kind of account, and its parent field.
VALUE_MODELS = {
    "saving": (SavingAccountValue, "account"),
    "investment": (InvestmentAccountCash, "account"),
    "other": (OtherAssetValue, "asset"),
}


@glad_tool(write=True, destructive=True)
def delete_account_value(
    kind: Literal["saving", "investment", "other"],
    value_id: int,
    confirm: bool = False,
) -> dict:
    """Delete a balance of a savings account, a cash balance of an
    investment account or a value of an other asset (see get_account),
    entered by mistake; to correct one, add_account_value on the same date
    replaces it. Without *confirm*, only describe it: show it to the user and
    call again with confirm=true once they agree."""
    model, parent_field = VALUE_MODELS[kind]
    value = model.objects.select_related(parent_field).get(pk=value_id)
    described = {
        "id": value.pk,
        "account": ref(getattr(value, parent_field)),
        "date": to_json(value.value_date),
        "value": money(value.value),
    }
    return confirm_delete(value, "value", described, confirm)


@glad_tool(write=True, destructive=True)
def delete_holding_history(history_id: int, confirm: bool = False) -> dict:
    """Delete a history entry of a holding (a value or a trade, see
    get_holding) entered by mistake; to correct a value, add_holding_value on
    the same date replaces it. The cash a trade debited or credited is
    not restored: correct it with add_account_value. Without *confirm*, only
    describe it: show it to the user and call again with confirm=true once
    they agree."""
    entry = InvestmentAccountHoldingHistory.objects.select_related(
        "holding__account"
    ).get(pk=history_id)
    described = {
        "id": entry.pk,
        "holding": ref(entry.holding),
        "date": to_json(entry.valuation_date),
        "quantity": quantity(entry.quantity),
        "value": money(entry.value),
        "cash_used": money(entry.cash_used),
    }
    return confirm_delete(entry, "entry", described, confirm)
