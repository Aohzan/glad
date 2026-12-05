"""Checking (reconciliation) of recurring ledger entry occurrences.

An occurrence of a recurring entry is "checked" once the user has verified that
the planned transfer actually happened. The state is stored on
``PropertyLedgerEntryException`` (one row per occurrence, keyed by the scheduled
date), alongside the optional actual date and amount.
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils.translation import gettext as _
from moneyed import Money

from property.models import Property, PropertyLedgerEntry, PropertyLedgerEntryException

WARNING_AFTER_DAYS = 7
DANGER_AFTER_DAYS = 30
# Occurrences due within this many days are offered for checking (paid early).
UPCOMING_DAYS = 15

_KEY_DATE_FORMAT = "%Y%m%d"


@dataclass(frozen=True)
class PendingOccurrence:
    """An unchecked past occurrence of a recurring ledger entry."""

    entry: PropertyLedgerEntry
    planned_date: datetime.date
    planned_amount: Money

    @property
    def due_date(self) -> datetime.date:
        """Planned date, within the lease for a rent (see ``Lease.rent_due_date``)."""
        if self.entry.is_lease_rent():
            return self.entry.lease.rent_due_date(self.planned_date)
        return self.planned_date

    @property
    def is_upcoming(self) -> bool:
        """Not due yet: only checked when paid early."""
        return self.due_date > datetime.date.today()

    @property
    def key(self) -> str:
        """Stable identifier used in form field names."""
        return f"{self.entry.pk}_{self.planned_date.strftime(_KEY_DATE_FORMAT)}"


def parse_occurrence_key(key: str) -> tuple[int, datetime.date] | None:
    """Parse a key built by ``PendingOccurrence.key``; return None when invalid."""
    entry_pk, sep, date_str = key.partition("_")
    if not sep or not entry_pk.isdigit():
        return None
    try:
        occ_date = datetime.datetime.strptime(date_str, _KEY_DATE_FORMAT).date()
    except ValueError:
        return None
    return int(entry_pk), occ_date


def _recurring_entries(property_obj: Property | None = None):
    """Recurring entries of active properties, ready for occurrence expansion."""
    qs = (
        PropertyLedgerEntry.objects.filter(property__is_active=True)
        .exclude(recurrence_type=PropertyLedgerEntry.RecurrenceType.NONE)
        .select_related("property", "lease")
        .prefetch_related("exceptions", "lease__parties")
    )
    if property_obj is not None:
        qs = qs.filter(property=property_obj)
    return qs


def pending_occurrences(
    property_obj: Property | None = None,
    up_to: datetime.date | None = None,
    upcoming_days: int = 0,
) -> list[PendingOccurrence]:
    """Return unchecked occurrences scheduled up to ``up_to`` (default today), oldest first.

    With *upcoming_days*, also return the next occurrence of each entry when it
    is scheduled within that many days after today, to check it when paid early.
    """
    today = datetime.date.today()
    up_to = up_to or today
    horizon = today + datetime.timedelta(days=upcoming_days)
    pending: list[PendingOccurrence] = []
    for entry in _recurring_entries(property_obj):
        occurrences = entry.generate_occurrences(end_date=max(up_to, horizon))
        next_date = _next_occurrence_date(occurrences, today)
        for occ in occurrences:
            planned_date = occ.get("occurrence_date")
            if (
                planned_date is None
                or not occ["is_recurring"]
                or occ["is_checked"]
                or (
                    planned_date > up_to
                    and not (upcoming_days and planned_date == next_date)
                )
            ):
                continue
            pending.append(
                PendingOccurrence(
                    entry=entry,
                    planned_date=planned_date,
                    planned_amount=occ["amount"],
                )
            )
    pending.sort(key=lambda p: (p.planned_date, p.entry.property.name, p.entry.pk))
    return pending


def pending_checks_summary() -> dict:
    """Summary for the dashboard alert: count, age of the oldest and alert level.

    ``level`` is "danger" when the oldest unchecked occurrence is more than
    DANGER_AFTER_DAYS old, "warning" when more than WARNING_AFTER_DAYS old,
    otherwise None (recent occurrences are not worth an alert yet).
    """
    today = datetime.date.today()
    pending = pending_occurrences(up_to=today)
    overdue = [p for p in pending if (today - p.due_date).days > WARNING_AFTER_DAYS]
    if not overdue:
        return {"count": 0, "oldest_days": 0, "level": None}
    oldest_days = max((today - p.due_date).days for p in overdue)
    level = "danger" if oldest_days > DANGER_AFTER_DAYS else "warning"
    return {"count": len(overdue), "oldest_days": oldest_days, "level": level}


def _next_occurrence_date(
    occurrences: list[dict], today: datetime.date
) -> datetime.date | None:
    """Scheduled date of the first occurrence after *today*, checked or not."""
    return next(
        (
            occ["occurrence_date"]
            for occ in occurrences
            if occ.get("occurrence_date") and occ["occurrence_date"] > today
        ),
        None,
    )


def _is_next_occurrence(
    entry: PropertyLedgerEntry, occurrence_date: datetime.date, today: datetime.date
) -> bool:
    """True if *occurrence_date* is the first occurrence of *entry* after *today*."""
    if occurrence_date <= today:
        return False
    occurrences = entry.generate_occurrences(end_date=occurrence_date)
    return _next_occurrence_date(occurrences, today) == occurrence_date


def is_occurrence(entry: PropertyLedgerEntry, occurrence_date: datetime.date) -> bool:
    """True if *occurrence_date* is a scheduled occurrence of *entry*.

    That is one listed by ``generate_occurrences`` (up to today, or the whole
    schedule when the recurrence has an end date), or the next one after today.
    """
    return any(
        occ.get("occurrence_date") == occurrence_date
        for occ in entry.generate_occurrences()
    ) or _is_next_occurrence(entry, occurrence_date, datetime.date.today())


def is_checkable_occurrence(
    entry: PropertyLedgerEntry, occurrence_date: datetime.date
) -> bool:
    """True if the occurrence of *entry* on *occurrence_date* can be checked.

    An occurrence scheduled up to today can, and so can the next one, which may
    have been paid early (a rent the agency transferred before the due date).
    The later ones cannot, so that the future schedule is not checked ahead.
    """
    today = datetime.date.today()
    if occurrence_date > today:
        return _is_next_occurrence(entry, occurrence_date, today)
    return is_occurrence(entry, occurrence_date)


def actual_values_error(
    actual_date: datetime.date, actual_amount: Decimal
) -> str | None:
    """Why the actual date and amount of a checked occurrence are refused, or None."""
    if actual_date > datetime.date.today():
        return _("The actual date cannot be in the future.")
    if not actual_amount.is_finite() or actual_amount <= 0:
        return _("The actual amount must be positive.")
    return None


def check_occurrence(
    entry: PropertyLedgerEntry,
    occurrence_date: datetime.date,
    actual_date: datetime.date | None = None,
    actual_amount: Money | None = None,
) -> PropertyLedgerEntryException:
    """Mark an occurrence as checked, recording its actual date and amount.

    The actual date is only stored when it differs from the scheduled date, and
    the amount override only when the amount differs from the entry amount.
    Without an amount, an existing override is kept, otherwise the planned
    amount (a prorated rent) is recorded.
    """
    exc, _created = PropertyLedgerEntryException.objects.get_or_create(
        parent_entry=entry, occurrence_date=occurrence_date
    )
    exc.is_checked = True
    exc.is_deleted = False
    exc.actual_date = (
        actual_date if actual_date and actual_date != occurrence_date else None
    )
    if actual_amount is None and exc.amount_override is None:
        actual_amount = entry.planned_amount(occurrence_date)
    if actual_amount is not None:
        exc.amount_override = actual_amount if actual_amount != entry.amount else None
    exc.save()
    return exc


def uncheck_occurrence(
    entry: PropertyLedgerEntry, occurrence_date: datetime.date
) -> None:
    """Revert an occurrence to unchecked (the planned date applies again)."""
    PropertyLedgerEntryException.objects.filter(
        parent_entry=entry, occurrence_date=occurrence_date
    ).update(is_checked=False, actual_date=None)


def delete_occurrence(
    entry: PropertyLedgerEntry, occurrence_date: datetime.date
) -> None:
    """Hide a single occurrence of a recurring entry."""
    PropertyLedgerEntryException.objects.update_or_create(
        parent_entry=entry,
        occurrence_date=occurrence_date,
        defaults={
            "is_deleted": True,
            "is_checked": False,
            "actual_date": None,
            "amount_override": None,
            "description_override": None,
            "notes_override": None,
        },
    )


def end_series_before(
    entry: PropertyLedgerEntry, occurrence_date: datetime.date
) -> None:
    """End a recurring entry just before *occurrence_date*: that occurrence
    and the later ones are deleted, with their checks and overrides."""
    entry.recurrence_end_date = occurrence_date - datetime.timedelta(days=1)
    entry.save(update_fields=["recurrence_end_date"])
    PropertyLedgerEntryException.objects.filter(
        parent_entry=entry, occurrence_date__gte=occurrence_date
    ).delete()


def check_all_up_to(up_to: datetime.date, property_obj: Property | None = None) -> int:
    """Mark every pending occurrence scheduled up to ``up_to`` as checked.

    Each is checked for its planned amount (a prorated rent included), which an
    existing override already is; returns the number of occurrences checked.
    """
    pending = pending_occurrences(property_obj=property_obj, up_to=up_to)
    if not pending:
        return 0
    with transaction.atomic():
        PropertyLedgerEntryException.objects.bulk_create(
            [
                PropertyLedgerEntryException(
                    parent_entry=p.entry,
                    occurrence_date=p.planned_date,
                    is_checked=True,
                    amount_override=(
                        p.planned_amount if p.planned_amount != p.entry.amount else None
                    ),
                )
                for p in pending
            ],
            update_conflicts=True,
            unique_fields=["parent_entry", "occurrence_date"],
            update_fields=["is_checked", "amount_override"],
        )
    return len(pending)
