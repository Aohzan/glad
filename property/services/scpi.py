"""Figures of the SCPI funds: invested, values, dividends and yields."""

import calendar
import datetime
from decimal import Decimal

from moneyed import Money

from property.models import SCPI


def _iter_months(start: datetime.date, end: datetime.date):
    """Yield (year, month) pairs from start to end inclusive."""
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1


def fund_summary(fund: SCPI, today: datetime.date, charts: bool = True) -> dict:
    """Aggregate figures of an SCPI fund, with its monthly chart series when
    *charts*."""
    investments = list(fund.investments.prefetch_related("theoretical_values").all())
    dividends = list(fund.dividends.order_by("-payment_date"))

    total_invested: Money | None = None
    total_resale: Money | None = None
    total_estimated_value: Money | None = None
    min_subscription_date: datetime.date | None = None
    currency = "EUR"

    for inv in investments:
        invested = inv.get_total_invested()
        resale = inv.get_estimated_resale_value(today)
        estimated = inv.get_estimated_value(today)
        if hasattr(invested, "currency"):
            currency = str(invested.currency)

        if total_invested is None:
            total_invested = invested
            total_resale = resale
            total_estimated_value = estimated
        else:
            total_invested = Money(
                total_invested.amount + invested.amount, str(total_invested.currency)
            )
            assert total_resale is not None
            total_resale = Money(
                total_resale.amount + resale.amount,
                str(total_resale.currency),
            )
            assert total_estimated_value is not None
            total_estimated_value = Money(
                total_estimated_value.amount + estimated.amount,
                str(total_estimated_value.currency),
            )

        if (
            min_subscription_date is None
            or inv.subscription_date < min_subscription_date
        ):
            min_subscription_date = inv.subscription_date

    # Total dividends (fund-level)
    total_dividends = fund.get_total_dividends_received()
    last_12mo_start = today - datetime.timedelta(days=365)
    last_year_dividends = fund.get_dividends_received_in_period(last_12mo_start, today)

    # Capital gain
    capital_gain: Money | None = None
    gain_pct: Decimal | None = None
    if total_resale is not None and total_invested is not None:
        capital_gain = Money(
            total_resale.amount - total_invested.amount,
            str(total_resale.currency),
        )
        if total_invested.amount > 0:
            gain_pct = (
                capital_gain.amount / total_invested.amount * Decimal(100)
            ).quantize(Decimal("0.01"))

    # Net rentability (last 12 months dividends / total invested)
    net_rentability: Decimal = Decimal(0)
    if total_invested is not None and total_invested.amount > 0:
        net_rentability = (
            last_year_dividends.amount / total_invested.amount * Decimal(100)
        ).quantize(Decimal("0.01"))

    # Total net rentability (all-time dividends / total invested)
    total_net_rentability: Decimal = Decimal(0)
    if total_invested is not None and total_invested.amount > 0:
        total_net_rentability = (
            total_dividends.amount / total_invested.amount * Decimal(100)
        ).quantize(Decimal("0.01"))

    # Growth rentability (annualized capital gain since first investment)
    growth_rentability: Decimal = Decimal(0)
    if gain_pct is not None and min_subscription_date is not None:
        years = Decimal(str((today - min_subscription_date).days)) / Decimal("365.25")
        if years > 0:
            growth_rentability = (gain_pct / years).quantize(Decimal("0.01"))

    # Last 12 months growth (share price change over past year)
    last_12mo_growth_pct: Decimal = Decimal(0)
    if total_invested is not None and total_invested.amount > 0:
        resale_12mo_ago: Money | None = None
        date_12mo_ago = today - datetime.timedelta(days=365)
        for inv in investments:
            r = inv.get_estimated_resale_value(date_12mo_ago)
            if resale_12mo_ago is None:
                resale_12mo_ago = r
            else:
                resale_12mo_ago = Money(
                    resale_12mo_ago.amount + r.amount, str(resale_12mo_ago.currency)
                )
        if resale_12mo_ago is not None and total_resale is not None:
            last_12mo_gain = total_resale.amount - resale_12mo_ago.amount
            last_12mo_growth_pct = (
                last_12mo_gain / total_invested.amount * Decimal(100)
            ).quantize(Decimal("0.01"))

    # ── Monthly chart data ────────────────────────────────────────────────────
    # Line: cumulative invested per month since first acquisition
    # Line: estimated value per month
    # Bar: total dividends per month (on second y-axis)
    chart_months: list[str] = []
    chart_invested_monthly: list[float] = []
    chart_estimated_monthly: list[float] = []
    chart_dividend_monthly: list[float] = []

    if charts and min_subscription_date is not None:
        sorted_investments = sorted(investments, key=lambda i: i.subscription_date)
        div_by_month: dict[tuple[int, int], Decimal] = {}
        for div in dividends:
            key = (div.payment_date.year, div.payment_date.month)
            div_by_month[key] = (
                div_by_month.get(key, Decimal(0)) + div.net_amount.amount
            )

        cumulative = Decimal(0)
        inv_idx = 0
        for year, month in _iter_months(min_subscription_date, today):
            last_day = calendar.monthrange(year, month)[1]
            month_date = datetime.date(year, month, last_day)
            while inv_idx < len(sorted_investments):
                sub = sorted_investments[inv_idx].subscription_date
                if sub.year < year or (sub.year == year and sub.month <= month):
                    cumulative += (
                        sorted_investments[inv_idx].get_total_invested().amount
                    )
                    inv_idx += 1
                else:
                    break
            estimated_at_month = sum(
                (
                    inv.get_estimated_value(month_date).amount
                    for inv in investments
                    if inv.subscription_date <= month_date
                ),
                Decimal(0),
            )
            month_label = f"{year}-{month:02d}"
            chart_months.append(month_label)
            chart_invested_monthly.append(float(cumulative))
            chart_estimated_monthly.append(float(estimated_at_month))
            chart_dividend_monthly.append(
                float(div_by_month.get((year, month), Decimal(0)))
            )

    # ── Dividend table JSON ────────────────────────────────────────────────────
    dividends_json = [
        {
            "id": div.pk,
            "payment_date": div.payment_date.strftime("%Y-%m-%d"),
            "gross_amount": str(div.gross_amount.amount) if div.gross_amount else None,
            "net_amount": str(div.net_amount.amount),
            "notes": div.notes or "",
        }
        for div in dividends
    ]

    return {
        "fund": fund,
        "investments": investments,
        "total_invested": total_invested,
        "total_resale": total_resale,
        "total_estimated_value": total_estimated_value,
        "total_dividends": total_dividends,
        "last_year_dividends": last_year_dividends,
        "capital_gain": capital_gain,
        "gain_pct": gain_pct,
        "net_rentability": net_rentability,
        "total_net_rentability": total_net_rentability,
        "growth_rentability": growth_rentability,
        "last_12mo_growth_pct": last_12mo_growth_pct,
        "currency": currency,
        "chart_months": chart_months,
        "chart_invested_monthly": chart_invested_monthly,
        "chart_estimated_monthly": chart_estimated_monthly,
        "chart_dividend_monthly": chart_dividend_monthly,
        "dividends_json": dividends_json,
    }
