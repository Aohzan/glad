"""Loans of the properties and their amortization tables."""

import datetime
from decimal import Decimal
from typing import TypedDict

from djmoney.money import Money

from mcp_server.serializers import decimal, money, ref, to_json
from mcp_server.server import ToolInputError, glad_tool
from mcp_server.tools.common import confirm_delete, edit_with_form
from property.forms import PropertyLoanForm
from property.models import Property, PropertyLoan
from property.services.loans import (
    TableRow,
    computed_table,
    replace_table,
    table_warnings,
    validate_table,
)


class ScheduleRow(TypedDict):
    """One installment of an amortization table, as the bank prints it."""

    date: datetime.date
    capital: Decimal
    interest: Decimal
    remaining_balance: Decimal


def _loan(loan_id: int) -> PropertyLoan:
    return (
        PropertyLoan.objects.select_related("property")
        .prefetch_related("amortization_entries")
        .get(pk=loan_id)
    )


def loan_json(loan: PropertyLoan) -> dict:
    return {
        "id": loan.pk,
        "property": ref(loan.property),
        "name": loan.name,
        "lender": loan.lender,
        "bank_reference": loan.bank_reference,
        "start_date": to_json(loan.start_date),
        "first_payment_date": to_json(loan.first_payment_date),
        "end_date": to_json(loan.end_date),
        "duration_months": loan.get_duration_months(),
        "original_amount": money(loan.original_amount),
        "interest_rate": to_json(loan.interest_rate),
        "insurance_rate": to_json(loan.insurance_rate),
        "monthly_payment": money(loan.monthly_payment),
        "monthly_insurance": money(loan.insurance),
        "has_bank_table": loan.amortization_entries.exists(),
    }


@glad_tool()
def get_loan(
    loan_id: int,
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
) -> dict:
    """One loan of a property (see get_property) with its installments
    between *date_from* and *date_to* (the current year by default): date,
    capital, interest, insurance and the capital owed after it. The
    installments come from the amortization table when one was imported
    (has_bank_table), else they are computed from the loan terms."""
    loan = _loan(loan_id)
    today = datetime.date.today()
    date_from = date_from or datetime.date(today.year, 1, 1)
    date_to = date_to or datetime.date(date_from.year, 12, 31)
    if date_to < date_from:
        raise ToolInputError("date_to is before date_from.")
    return {
        **loan_json(loan),
        "remaining_balance": money(loan.remaining_balance(today)),
        "installments": [
            {
                "date": installment.date.isoformat(),
                "capital": decimal(installment.principal),
                "interest": decimal(installment.interest),
                "insurance": decimal(installment.insurance),
                "remaining_balance": decimal(installment.balance),
            }
            for installment in loan.schedule().installments
            if date_from <= installment.date <= date_to
        ],
    }


@glad_tool(write=True)
def save_loan(
    property_id: int,
    loan_id: int | None = None,
    name: str | None = None,
    lender: str | None = None,
    bank_reference: str | None = None,
    start_date: datetime.date | None = None,
    first_payment_date: datetime.date | None = None,
    duration_months: int | None = None,
    original_amount: Decimal | None = None,
    interest_rate: Decimal | None = None,
    insurance_rate: Decimal | None = None,
) -> dict:
    """Add a loan to a property, or change the loan *loan_id*; the arguments
    left out keep their value. *start_date* is the disbursement,
    *interest_rate* and *insurance_rate* are yearly, in percent. The end
    date, the monthly payment and the monthly insurance are computed from
    the terms, as in the application. An imported amortization table, when
    there is one, still gives the installments: replace it with
    set_loan_schedule after a renegotiation."""
    prop = Property.objects.get(pk=property_id)
    loan = (
        PropertyLoan.objects.get(pk=loan_id, property=prop)
        if loan_id
        else PropertyLoan(property=prop)
    )
    if duration_months is None:
        if loan.pk is None:
            raise ToolInputError("Give the duration of the new loan.")
        duration_months = loan.get_duration_months()
    saved = edit_with_form(
        loan,
        PropertyLoanForm,
        {
            "name": name,
            "lender": lender,
            "bank_reference": bank_reference,
            "start_date": start_date,
            "first_payment_date": first_payment_date,
            "duration_months": duration_months,
            "original_amount": None
            if original_amount is None
            else Money(original_amount, prop.currency),
            "interest_rate": interest_rate,
            "insurance_rate": insurance_rate,
        },
    )
    return loan_json(saved)


@glad_tool(write=True, destructive=True)
def delete_loan(loan_id: int, confirm: bool = False) -> dict:
    """Delete a loan entered by mistake, with its amortization table.
    Without *confirm*, only describe it: show it to the user and call again
    with confirm=true once they agree."""
    loan = _loan(loan_id)
    return confirm_delete(loan, "loan", loan_json(loan), confirm)


@glad_tool(write=True, destructive=True)
def set_loan_schedule(
    loan_id: int, rows: list[ScheduleRow] | None = None, confirm: bool = False
) -> dict:
    """Replace the amortization table of a loan with *rows*, read from the
    table of the bank (every installment, from the first one: a partial
    table makes the earlier months look unpaid), or, without *rows*, with
    the table computed from the loan terms. The table then gives every loan
    figure. Without *confirm*, only describe the change and its warnings:
    show them to the user and call again with confirm=true once they
    agree."""
    loan = _loan(loan_id)
    table = (
        computed_table(loan)
        if rows is None
        else [
            TableRow(
                row["date"], row["capital"], row["interest"], row["remaining_balance"]
            )
            for row in rows
        ]
    )
    if not table:
        raise ToolInputError("The table has no installment.")
    validate_table(table)
    described = {
        "loan": ref(loan),
        "replaced_rows": loan.amortization_entries.count(),
        "new_rows": len(table),
        "first": to_json(min(row.date for row in table)),
        "last": to_json(max(row.date for row in table)),
        "warnings": table_warnings(loan, table),
    }
    if not confirm:
        return {"replaced": False, **described}
    replace_table(loan, table)
    return {
        "replaced": True,
        **described,
        "remaining_balance": money(
            PropertyLoan.objects.get(pk=loan.pk).remaining_balance()
        ),
    }
