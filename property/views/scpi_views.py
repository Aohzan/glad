"""CRUD views for SCPI investments, share prices, and dividends."""

import datetime
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.forms import formset_factory
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext_lazy as _
from moneyed import Money

from property.forms import (
    SCPIBareOwnershipTheoreticalValueForm,
    SCPIDividendBatchForm,
    SCPIDividendBatchGlobalForm,
    SCPIDividendForm,
    SCPIForm,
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

# ─── Helpers ─────────────────────────────────────────────────────────────────


# ─── SCPI List ────────────────────────────────────────────────────────────────


def scpi_list(request: HttpRequest) -> HttpResponse:
    """List all SCPI funds with fund-level aggregate statistics."""
    today = datetime.date.today()
    scpi_funds = SCPI.objects.prefetch_related(
        "share_prices", "investments", "dividends"
    ).order_by("name")

    fund_data = []
    global_total_invested: Money | None = None
    global_total_resale: Money | None = None
    global_total_dividends: Money | None = None

    for fund in scpi_funds:
        data = fund_summary(fund, today)
        fund_data.append(data)

        if data["total_invested"] is not None:
            if global_total_invested is None:
                global_total_invested = data["total_invested"]
                global_total_resale = data["total_resale"]
                global_total_dividends = data["total_dividends"]
            else:
                global_total_invested = Money(
                    global_total_invested.amount + data["total_invested"].amount,
                    str(global_total_invested.currency),
                )
                if global_total_resale is not None and data["total_resale"] is not None:
                    global_total_resale = Money(
                        global_total_resale.amount + data["total_resale"].amount,
                        str(global_total_resale.currency),
                    )
                if (
                    global_total_dividends is not None
                    and data["total_dividends"] is not None
                ):
                    global_total_dividends = Money(
                        global_total_dividends.amount + data["total_dividends"].amount,
                        str(global_total_dividends.currency),
                    )

    global_gain_pct: Decimal | None = None
    if (
        global_total_resale is not None
        and global_total_invested is not None
        and global_total_invested.amount > 0
    ):
        global_capital_gain = global_total_resale.amount - global_total_invested.amount
        global_gain_pct = (
            global_capital_gain / global_total_invested.amount * Decimal(100)
        ).quantize(Decimal("0.01"))

    global_net_rentability: Decimal = Decimal(0)
    funds_with_net_rentability = [d for d in fund_data if d["net_rentability"] > 0]
    if funds_with_net_rentability:
        global_net_rentability = (
            sum(d["net_rentability"] for d in funds_with_net_rentability)
            / len(funds_with_net_rentability)
        ).quantize(Decimal("0.01"))

    return render(
        request,
        "property/scpi_list.html",
        {
            "fund_data": fund_data,
            "global_total_invested": global_total_invested,
            "global_total_resale": global_total_resale,
            "global_total_dividends": global_total_dividends,
            "global_gain_pct": global_gain_pct,
            "global_net_rentability": global_net_rentability,
        },
    )


# ─── SCPI fund detail ─────────────────────────────────────────────────────────


def scpi_fund_detail(request: HttpRequest, scpi_pk: int) -> HttpResponse:
    """Detail view for a SCPI fund — all investments and profitability."""
    scpi_obj = get_object_or_404(SCPI, pk=scpi_pk)
    today = datetime.date.today()
    data = fund_summary(scpi_obj, today)

    investment_rows = []
    for inv in data["investments"]:
        investment_rows.append(
            {
                "obj": inv,
                "total_invested": inv.get_total_invested(),
                "estimated_value": inv.get_estimated_value(today),
                "estimated_resale": inv.get_estimated_resale_value(today),
                "capital_gain": inv.get_capital_gain(today),
                "theoretical_values": list(inv.theoretical_values.order_by("-date"))
                if inv.ownership_type != inv.OwnershipType.FULL
                else [],
            }
        )

    return render(
        request,
        "property/scpi_fund_detail.html",
        {
            **data,
            "scpi": scpi_obj,
            "today": today,
            "investment_rows": investment_rows,
        },
    )


# ─── SCPI fund CRUD ───────────────────────────────────────────────────────────


def edit_scpi(request: HttpRequest, scpi_pk: int | None = None) -> HttpResponse:
    """Create or edit a SCPI fund."""
    scpi_obj = get_object_or_404(SCPI, pk=scpi_pk) if scpi_pk else None

    if request.method == "POST":
        form = SCPIForm(request.POST, instance=scpi_obj)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                _("SCPI updated successfully.")
                if scpi_obj
                else _("SCPI created successfully."),
            )
            return redirect("property:scpi_list")
    else:
        form = SCPIForm(instance=scpi_obj)

    return render(
        request,
        "property/scpi_fund_form.html",
        {"form": form, "scpi": scpi_obj},
    )


def delete_scpi(request: HttpRequest, scpi_pk: int) -> HttpResponse:
    """Delete a SCPI fund. Only accepts POST."""
    if request.method != "POST":
        messages.error(request, _("Invalid request method."))
        return redirect("property:scpi_list")

    scpi_obj = get_object_or_404(SCPI, pk=scpi_pk)
    scpi_obj.delete()
    messages.success(request, _("SCPI deleted successfully."))
    return redirect("property:scpi_list")


# ─── SCPI share price CRUD ────────────────────────────────────────────────────


def add_scpi_share_price(request: HttpRequest, scpi_pk: int) -> HttpResponse:
    """Add a share price record for a SCPI fund."""
    scpi_obj = get_object_or_404(SCPI, pk=scpi_pk)

    if request.method == "POST":
        form = SCPISharePriceForm(request.POST)
        if form.is_valid():
            share_price = form.save(commit=False)
            share_price.scpi = scpi_obj
            share_price.save()
            messages.success(request, _("Share price added successfully."))
            return redirect("property:scpi_fund_detail", scpi_pk=scpi_obj.pk)
        messages.error(request, _("Please correct the errors below."))
    else:
        form = SCPISharePriceForm()

    return render(
        request,
        "property/scpi_share_price_form.html",
        {"form": form, "scpi": scpi_obj},
    )


def delete_scpi_share_price(
    request: HttpRequest, scpi_pk: int, price_pk: int
) -> HttpResponse:
    """Delete a share price record. Only accepts POST."""
    if request.method != "POST":
        messages.error(request, _("Invalid request method."))
        return redirect("property:scpi_list")

    scpi_obj = get_object_or_404(SCPI, pk=scpi_pk)
    price = get_object_or_404(SCPISharePrice, pk=price_pk, scpi=scpi_obj)
    price.delete()
    messages.success(request, _("Share price deleted successfully."))
    return redirect("property:scpi_fund_detail", scpi_pk=scpi_obj.pk)


# ─── SCPI Investment CRUD ─────────────────────────────────────────────────────


def edit_scpi_investment(
    request: HttpRequest, investment_pk: int | None = None
) -> HttpResponse:
    """Create or edit a SCPI investment."""
    investment = (
        get_object_or_404(SCPIInvestment, pk=investment_pk) if investment_pk else None
    )

    if request.method == "POST":
        form = SCPIInvestmentForm(request.POST, instance=investment)
        if form.is_valid():
            saved = form.save()
            messages.success(
                request,
                _("Investment updated successfully.")
                if investment
                else _("Investment created successfully."),
            )
            return redirect("property:scpi_fund_detail", scpi_pk=saved.scpi.pk)
        messages.error(request, _("Please correct the errors below."))
    else:
        form = SCPIInvestmentForm(instance=investment)

    return render(
        request,
        "property/scpi_investment_form.html",
        {"form": form, "investment": investment},
    )


def delete_scpi_investment(request: HttpRequest, investment_pk: int) -> HttpResponse:
    """Delete a SCPI investment. Only accepts POST."""
    if request.method != "POST":
        messages.error(request, _("Invalid request method."))
        return redirect("property:scpi_list")

    investment = get_object_or_404(SCPIInvestment, pk=investment_pk)
    scpi_pk = investment.scpi.pk
    investment.delete()
    messages.success(request, _("Investment deleted successfully."))
    return redirect("property:scpi_fund_detail", scpi_pk=scpi_pk)


# ─── Dividend CRUD ────────────────────────────────────────────────────────────


def edit_scpi_dividend(
    request: HttpRequest,
    scpi_pk: int,
    dividend_pk: int | None = None,
) -> HttpResponse:
    """Create or edit a dividend for a SCPI fund."""
    scpi_obj = get_object_or_404(SCPI, pk=scpi_pk)
    dividend = (
        get_object_or_404(SCPIDividend, pk=dividend_pk, scpi=scpi_obj)
        if dividend_pk
        else None
    )

    if request.method == "POST":
        form = SCPIDividendForm(request.POST, instance=dividend)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.scpi = scpi_obj
            saved.save()
            messages.success(
                request,
                _("Dividend updated successfully.")
                if dividend
                else _("Dividend recorded successfully."),
            )
            return redirect("property:scpi_fund_detail", scpi_pk=scpi_obj.pk)
        messages.error(request, _("Please correct the errors below."))
    else:
        form = SCPIDividendForm(instance=dividend)
        if dividend is None:
            form.fields["payment_date"].initial = datetime.date.today()

    return render(
        request,
        "property/scpi_dividend_form.html",
        {"form": form, "scpi": scpi_obj, "dividend": dividend},
    )


def delete_scpi_dividend(
    request: HttpRequest, scpi_pk: int, dividend_pk: int
) -> HttpResponse:
    """Delete a dividend record. Only accepts POST."""
    if request.method != "POST":
        messages.error(request, _("Invalid request method."))
        return redirect("property:scpi_list")

    scpi_obj = get_object_or_404(SCPI, pk=scpi_pk)
    dividend = get_object_or_404(SCPIDividend, pk=dividend_pk, scpi=scpi_obj)
    dividend.delete()
    messages.success(request, _("Dividend deleted successfully."))
    return redirect("property:scpi_fund_detail", scpi_pk=scpi_obj.pk)


# ─── Dividend batch ──────────────────────────────────────────────────────────


def batch_scpi_dividends(request: HttpRequest) -> HttpResponse:
    """Batch-enter dividends for all SCPI funds at once."""
    scpi_funds = SCPI.objects.order_by("name")

    BatchFormSet = formset_factory(SCPIDividendBatchForm, extra=0)

    initial_data = [
        {
            "scpi_id": fund.id,
            "scpi_name": fund.name,
        }
        for fund in scpi_funds
    ]

    if request.method == "POST":
        global_form = SCPIDividendBatchGlobalForm(request.POST)
        formset = BatchFormSet(request.POST, prefix="dividends", initial=initial_data)

        is_valid = global_form.is_valid()

        for form in formset:
            if form.is_valid():
                continue
            update_dividend = form.data.get(f"{form.prefix}-update_dividend")
            if update_dividend:
                is_valid = False
                break

        if is_valid:
            payment_date = global_form.cleaned_data["payment_date"]
            created_count = 0

            with transaction.atomic():
                for form in formset:
                    if not form.cleaned_data.get("update_dividend"):
                        continue
                    scpi_obj = SCPI.objects.get(pk=form.cleaned_data["scpi_id"])
                    net = form.cleaned_data.get("net_amount")
                    if net is None:
                        continue
                    gross = form.cleaned_data.get("gross_amount")
                    SCPIDividend.objects.create(
                        scpi=scpi_obj,
                        payment_date=payment_date,
                        gross_amount=Money(gross, "EUR") if gross else None,
                        net_amount=Money(net, "EUR"),
                    )
                    created_count += 1

            if created_count > 0:
                messages.success(
                    request,
                    _("{count} dividend(s) recorded successfully.").format(
                        count=created_count
                    ),
                )
            else:
                messages.info(request, _("No dividends were entered."))
            return redirect("property:scpi_list")
        else:
            messages.error(request, _("Please correct the errors below."))
    else:
        global_form = SCPIDividendBatchGlobalForm()
        formset = BatchFormSet(prefix="dividends", initial=initial_data)

    return render(
        request,
        "property/scpi_dividend_batch.html",
        {
            "global_form": global_form,
            "formset": formset,
            "scpi_funds": scpi_funds,
        },
    )


# ─── Bare ownership theoretical values CRUD ───────────────────────────────────


def edit_scpi_theoretical_value(
    request: HttpRequest,
    investment_pk: int,
    value_pk: int | None = None,
) -> HttpResponse:
    """Create or edit a theoretical value for a bare ownership investment."""
    investment = get_object_or_404(SCPIInvestment, pk=investment_pk)
    theoretical_value = (
        get_object_or_404(
            SCPIBareOwnershipTheoreticalValue, pk=value_pk, investment=investment
        )
        if value_pk
        else None
    )

    if request.method == "POST":
        form = SCPIBareOwnershipTheoreticalValueForm(
            request.POST, instance=theoretical_value
        )
        if form.is_valid():
            saved = form.save(commit=False)
            saved.investment = investment
            saved.save()
            messages.success(
                request,
                _("Theoretical value updated successfully.")
                if theoretical_value
                else _("Theoretical value recorded successfully."),
            )
            return redirect("property:scpi_fund_detail", scpi_pk=investment.scpi.pk)
        messages.error(request, _("Please correct the errors below."))
    else:
        form = SCPIBareOwnershipTheoreticalValueForm(instance=theoretical_value)

    return render(
        request,
        "property/scpi_theoretical_value_form.html",
        {
            "form": form,
            "investment": investment,
            "theoretical_value": theoretical_value,
        },
    )


def delete_scpi_theoretical_value(
    request: HttpRequest, investment_pk: int, value_pk: int
) -> HttpResponse:
    """Delete a theoretical value record. Only accepts POST."""
    if request.method != "POST":
        messages.error(request, _("Invalid request method."))
        return redirect("property:scpi_list")

    investment = get_object_or_404(SCPIInvestment, pk=investment_pk)
    theoretical_value = get_object_or_404(
        SCPIBareOwnershipTheoreticalValue, pk=value_pk, investment=investment
    )
    theoretical_value.delete()
    messages.success(request, _("Theoretical value deleted successfully."))
    return redirect("property:scpi_fund_detail", scpi_pk=investment.scpi.pk)
