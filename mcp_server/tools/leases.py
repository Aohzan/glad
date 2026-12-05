"""Write tools of the leases: terms, rent revision, notice, end, tenants and
guarantors, management mandates."""

import datetime
from decimal import Decimal
from typing import Literal

from djmoney.money import Money

from mcp_server.serializers import money, ref, to_json
from mcp_server.server import ToolInputError, glad_tool
from mcp_server.tools.common import confirm_delete, edit_with_form
from property.forms import LeaseForm, LeasePartyForm, ManagementMandateForm
from property.models import Lease, LeaseParty, ManagementMandate, Property
from property.services.rent_revision import apply_rent_revision as apply_revision
from property.services.rent_revision import get_rent_revision
from rental.services import departure

Role = Literal["tenant", "guarantor"]
Guarantee = Literal["joint", "visale", "other"]
FeeType = Literal["percentage", "fixed", "mixed"]


def _lease(lease_id: int) -> Lease:
    return Lease.objects.select_related("property").get(pk=lease_id)


def lease_terms(lease: Lease) -> dict:
    return {
        "id": lease.pk,
        "name": lease.name,
        "property": ref(lease.property),
        "type": lease.lease_type,
        "status": lease.status,
        "start_date": lease.start_date.isoformat(),
        "end_date": to_json(lease.end_date),
        "notice_date": to_json(lease.notice_date),
        "notice_by": lease.notice_by or None,
        "signed_date": to_json(lease.signed_date),
        "duration_months": lease.duration_months,
        "periodicity": lease.periodicity,
        "payment_day": lease.payment_day,
        "rent": money(lease.rent_amount),
        "charges": money(lease.charges_amount),
        "charges_mode": lease.charges_mode,
        "deposit": money(lease.deposit_amount),
        "irl_reference_quarter": lease.irl_reference_quarter or None,
        "irl_reference_value": to_json(lease.irl_reference_value),
        "last_rent_revision_date": to_json(lease.last_rent_revision_date),
        "send_rent_calls": lease.send_rent_calls,
        "send_receipts": lease.send_receipts,
        "notes": lease.notes,
    }


def rent_revision_json(lease: Lease, today: datetime.date) -> dict | None:
    """The next IRL revision of *lease*, None when it does not apply."""
    revision = get_rent_revision(lease, today)
    if revision is None:
        return None
    return {
        "due_date": revision.due_date.isoformat(),
        "is_due": revision.is_due,
        "status": revision.status,
        "reference_index": to_json(revision.reference_value),
        "new_index": None
        if revision.new_index is None
        else {
            "period": to_json(revision.new_index.period),
            "value": to_json(revision.new_index.value),
        },
        "new_rent": money(revision.new_rent),
        "increase": money(revision.increase),
    }


def party_json(party: LeaseParty) -> dict:
    return {
        "id": party.pk,
        "role": party.role,
        "first_name": party.first_name,
        "last_name": party.last_name,
        "email": party.email,
        "phone": party.phone,
        "birth_date": to_json(party.birth_date),
        "birth_place": party.birth_place,
        "address": party.address,
        "guarantee_type": party.guarantee_type or None,
    }


@glad_tool(write=True)
def update_lease(
    lease_id: int,
    start_date: datetime.date | None = None,
    end_date: datetime.date | Literal[""] | None = None,
    signed_date: datetime.date | Literal[""] | None = None,
    duration_months: int | None = None,
    rent: Decimal | None = None,
    charges: Decimal | None = None,
    deposit: Decimal | None = None,
    payment_day: int | None = None,
    irl_reference_value: Decimal | None = None,
    last_rent_revision_date: datetime.date | Literal[""] | None = None,
    send_rent_calls: bool | None = None,
    send_receipts: bool | None = None,
    notes: str | None = None,
) -> dict:
    """Correct the terms of a lease, as its edit page does. The arguments
    left out keep their value; "" clears a date. Changing *rent* or *charges*
    does not change the recurring rent entries of the ledger: for an IRL
    revision use apply_rent_revision, which also updates them; for a notice
    use give_notice, to end the lease close_lease."""
    lease = _lease(lease_id)

    def amount(value: Decimal | None) -> Money | None:
        return None if value is None else Money(value, lease.rent_amount.currency)

    saved = edit_with_form(
        lease,
        LeaseForm,
        {
            "start_date": start_date,
            "end_date": end_date,
            "signed_date": signed_date,
            "duration_months": duration_months,
            "rent_amount": amount(rent),
            "charges_amount": amount(charges),
            "deposit_amount": amount(deposit),
            "payment_day": payment_day,
            "irl_reference_value": irl_reference_value,
            "last_rent_revision_date": last_rent_revision_date,
            "send_rent_calls": send_rent_calls,
            "send_receipts": send_receipts,
            "notes": notes,
        },
    )
    return lease_terms(saved)


@glad_tool(write=True)
def apply_rent_revision(
    lease_id: int, effective_date: datetime.date | None = None
) -> dict:
    """Apply the IRL revision of a lease once it is due (see rent_revision in
    get_lease): the new rent and IRL reference on the lease, and the
    recurring rent entries of the ledger split at *effective_date*. It
    defaults to the anniversary, or to today for a late revision, which is
    not retroactive; it can never be before the anniversary. The tenants are
    not told: the application offers the letter."""
    lease = _lease(lease_id)
    revision = get_rent_revision(lease)
    if revision is None or revision.new_rent is None:
        status = "not applicable" if revision is None else revision.status
        raise ToolInputError(f"The rent revision cannot be computed ({status}).")
    if not revision.is_due:
        raise ToolInputError(
            f"The rent revision is not due before {revision.due_date.isoformat()}."
        )
    old_rent = lease.rent_amount
    series = apply_revision(revision, effective_date)
    return {
        "lease": ref(lease),
        "old_rent": money(old_rent),
        "new_rent": money(lease.rent_amount),
        "irl_reference_value": to_json(lease.irl_reference_value),
        "revision_date": to_json(lease.last_rent_revision_date),
        "rent_series_updated": series,
    }


@glad_tool(write=True)
def give_notice(
    lease_id: int, notice_date: datetime.date, by: Literal["tenant", "landlord"]
) -> dict:
    """Record the notice of a lease received on *notice_date*, given by the
    tenant or by the landlord: the lease goes under notice and its end date
    becomes the end of the legal notice period. The recurring entries are
    stopped by close_lease, once the tenant has left."""
    lease = _lease(lease_id)
    if lease.status not in (Lease.Status.ACTIVE, Lease.Status.NOTICE_PERIOD):
        raise ToolInputError("Only a running lease can be given notice.")
    if notice_date < lease.start_date:
        raise ToolInputError("The notice cannot be before the start of the lease.")
    return lease_terms(departure.give_notice(lease, notice_date, by))


@glad_tool(write=True, destructive=True)
def close_lease(lease_id: int, end_date: datetime.date, confirm: bool = False) -> dict:
    """End a lease on *end_date*: its status becomes ended, and its recurring
    ledger entries (rent, charges…) stop, the rent at the last payment day
    for its prorated rent. Without *confirm*, only describe the lease: show
    it to the user and call again with confirm=true once they agree. The
    deposit is returned from the departure page of the application."""
    lease = _lease(lease_id)
    if end_date < lease.start_date:
        raise ToolInputError("The end date is before the start of the lease.")
    if not confirm:
        return {"closed": False, "lease": lease_terms(lease)}
    series = departure.close_lease(lease, end_date)
    return {"closed": True, "lease": lease_terms(lease), "series_ended": series}


@glad_tool(write=True)
def save_lease_party(
    lease_id: int,
    party_id: int | None = None,
    role: Role | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    birth_date: datetime.date | Literal[""] | None = None,
    birth_place: str | None = None,
    address: str | None = None,
    guarantee_type: Guarantee | Literal[""] | None = None,
) -> dict:
    """Add a tenant or a guarantor to a lease, or change the party
    *party_id* (see get_lease); the arguments left out keep their value. A
    guarantor needs a *guarantee_type*, a tenant has none; a Visale
    guarantor needs no name. *address* is the postal address when it is not
    the rented dwelling."""
    lease = _lease(lease_id)
    party = (
        LeaseParty.objects.get(pk=party_id, lease=lease)
        if party_id
        else LeaseParty(lease=lease, role=role or LeaseParty.Role.TENANT)
    )
    saved = edit_with_form(
        party,
        LeasePartyForm,
        {
            "role": role,
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
            "phone": phone,
            "birth_date": birth_date,
            "birth_place": birth_place,
            "address": address,
            "guarantee_type": guarantee_type,
        },
    )
    return {"lease": ref(lease), **party_json(saved)}


@glad_tool(write=True, destructive=True)
def delete_lease_party(party_id: int, confirm: bool = False) -> dict:
    """Remove a tenant or a guarantor from a lease. Without *confirm*, only
    describe them: show it to the user and call again with confirm=true once
    they agree."""
    party = LeaseParty.objects.select_related("lease").get(pk=party_id)
    described = {"lease": ref(party.lease), **party_json(party)}
    return confirm_delete(party, "party", described, confirm)


def mandate_json(mandate: ManagementMandate) -> dict:
    return {
        "id": mandate.pk,
        "manager_name": mandate.manager_name,
        "manager_address": mandate.manager_address,
        "manager_phone": mandate.manager_phone,
        "manager_email": mandate.manager_email,
        "start_date": to_json(mandate.start_date),
        "end_date": to_json(mandate.end_date),
        "fee_type": mandate.fee_type,
        "fee_percentage": to_json(mandate.fee_percentage),
        "fixed_fee": money(mandate.fixed_fee),
        "notes": mandate.notes,
    }


@glad_tool(write=True)
def save_management_mandate(
    property_id: int,
    mandate_id: int | None = None,
    manager_name: str | None = None,
    manager_address: str | None = None,
    manager_phone: str | None = None,
    manager_email: str | None = None,
    start_date: datetime.date | None = None,
    end_date: datetime.date | Literal[""] | None = None,
    fee_type: FeeType | None = None,
    fee_percentage: Decimal | None = None,
    fixed_fee: Decimal | None = None,
    notes: str | None = None,
) -> dict:
    """Add the management mandate of an agency to a property, or change the
    mandate *mandate_id* (see get_property); the arguments left out keep
    their value. *fee_percentage* is in percent of the rents, *fixed_fee* in
    the currency of the property; set *end_date* when the mandate ends. The
    leases of a property under a running mandate have no checklist."""
    prop = Property.objects.get(pk=property_id)
    mandate = (
        ManagementMandate.objects.get(pk=mandate_id, property=prop)
        if mandate_id
        else ManagementMandate(property=prop)
    )
    saved = edit_with_form(
        mandate,
        ManagementMandateForm,
        {
            "manager_name": manager_name,
            "manager_address": manager_address,
            "manager_phone": manager_phone,
            "manager_email": manager_email,
            "start_date": start_date,
            "end_date": end_date,
            "fee_type": fee_type,
            "fee_percentage": fee_percentage,
            "fixed_fee": None if fixed_fee is None else Money(fixed_fee, prop.currency),
            "notes": notes,
        },
    )
    return {"property": ref(prop), **mandate_json(saved)}


@glad_tool(write=True, destructive=True)
def delete_management_mandate(mandate_id: int, confirm: bool = False) -> dict:
    """Delete a management mandate entered by mistake (an ended mandate
    keeps its end date instead). Without *confirm*, only describe it: show it
    to the user and call again with confirm=true once they agree."""
    mandate = ManagementMandate.objects.select_related("property").get(pk=mandate_id)
    described = {"property": ref(mandate.property), **mandate_json(mandate)}
    return confirm_delete(mandate, "mandate", described, confirm)
