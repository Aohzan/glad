"""Single occurrences of the recurring ledger entries of the properties."""

import datetime
from decimal import Decimal
from typing import Literal

from djmoney.money import Money

from mcp_server.serializers import money, ref
from mcp_server.server import ToolInputError, glad_tool
from mcp_server.tools.common import save_form
from property.forms import PropertyLedgerEntryOccurrenceForm
from property.models import PropertyLedgerEntry, PropertyLedgerEntryException
from property.services.checks import (
    delete_occurrence,
    end_series_before,
    is_occurrence,
    uncheck_occurrence,
)


def _occurrence(
    entry_id: int, occurrence_date: datetime.date
) -> tuple[PropertyLedgerEntry, PropertyLedgerEntryException | None]:
    """The recurring entry and the stored changes of its occurrence."""
    entry = PropertyLedgerEntry.objects.select_related("property").get(pk=entry_id)
    if entry.recurrence_type == PropertyLedgerEntry.RecurrenceType.NONE:
        raise ToolInputError(
            "This entry is not recurring: change it with update_ledger_entry."
        )
    if not is_occurrence(entry, occurrence_date):
        raise ToolInputError(
            f"{occurrence_date} is not a scheduled occurrence of entry {entry_id}"
            " (see get_property_ledger)."
        )
    exception = PropertyLedgerEntryException.objects.filter(
        parent_entry=entry, occurrence_date=occurrence_date
    ).first()
    return entry, exception


def _occurrence_json(
    entry: PropertyLedgerEntry,
    occurrence_date: datetime.date,
    exception: PropertyLedgerEntryException | None,
) -> dict:
    changed = exception is not None
    return {
        "entry_id": entry.pk,
        "property": ref(entry.property),
        "label": entry.display_label,
        "occurrence_date": occurrence_date.isoformat(),
        "amount": money(
            exception.amount_override
            if changed and exception.amount_override is not None
            else entry.planned_amount(occurrence_date)
        ),
        "description": exception.description_override
        if changed and exception.description_override is not None
        else entry.description,
        "notes": exception.notes_override
        if changed and exception.notes_override is not None
        else entry.notes,
        "checked": changed and exception.is_checked,
    }


@glad_tool(write=True)
def uncheck_ledger_occurrence(entry_id: int, occurrence_date: datetime.date) -> dict:
    """Undo the check of an occurrence of a recurring ledger entry (a rent
    marked received by mistake): it is pending again, at its scheduled date.
    An amount set on the occurrence is kept."""
    entry, _exception = _occurrence(entry_id, occurrence_date)
    uncheck_occurrence(entry, occurrence_date)
    exception = PropertyLedgerEntryException.objects.filter(
        parent_entry=entry, occurrence_date=occurrence_date
    ).first()
    return _occurrence_json(entry, occurrence_date, exception)


@glad_tool(write=True)
def update_ledger_occurrence(
    entry_id: int,
    occurrence_date: datetime.date,
    amount: Decimal | None = None,
    description: str | None = None,
    notes: str | None = None,
) -> dict:
    """Change one occurrence of a recurring ledger entry (a charge higher one
    quarter, a note on one rent) without changing the others; the arguments
    left out keep their value. To change all the later occurrences, end the
    entry with update_ledger_entry and add a new one; to record what was
    actually paid, use check_ledger_occurrence."""
    entry, exception = _occurrence(entry_id, occurrence_date)
    current = exception or PropertyLedgerEntryException(
        parent_entry=entry, occurrence_date=occurrence_date
    )
    data = {
        "description_override": current.description_override or ""
        if description is None
        else description,
        "notes_override": current.notes_override or "" if notes is None else notes,
    }
    new_amount = (
        current.amount_override
        if amount is None
        else Money(amount, entry.amount.currency)
    )
    if new_amount is not None:
        data |= {
            "amount_override_0": str(new_amount.amount),
            "amount_override_1": str(new_amount.currency),
        }
    current.is_deleted = False
    saved = save_form(PropertyLedgerEntryOccurrenceForm(data, instance=current))
    return _occurrence_json(entry, occurrence_date, saved)


@glad_tool(write=True, destructive=True)
def delete_ledger_occurrence(
    entry_id: int,
    occurrence_date: datetime.date,
    scope: Literal["this", "future"] = "this",
    confirm: bool = False,
) -> dict:
    """Delete one occurrence of a recurring ledger entry (scope "this"), or
    this occurrence and every later one (scope "future": the entry ends the
    day before). Without *confirm*, only describe the occurrence: show it to
    the user and call again with confirm=true once they agree. To delete
    the whole entry, use delete_ledger_entry."""
    entry, exception = _occurrence(entry_id, occurrence_date)
    described = {
        **_occurrence_json(entry, occurrence_date, exception),
        "scope": scope,
    }
    if confirm:
        if scope == "this":
            delete_occurrence(entry, occurrence_date)
        else:
            end_series_before(entry, occurrence_date)
    return {"deleted": confirm, "occurrence": described}
