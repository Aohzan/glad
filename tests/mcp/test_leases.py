"""Tests of the lease, party and mandate tools."""

import datetime
from decimal import Decimal

import pytest

from mcp_server.tests.conftest import ToolFailed, call_tool
from property.models import (
    Lease,
    LeaseParty,
    ManagementMandate,
    Property,
    PropertyLedgerEntry,
)
from property.services.rent_revision import get_rent_revision

TODAY = datetime.date.today()


def _active() -> Lease:
    return Lease.objects.filter(status=Lease.Status.ACTIVE).order_by("pk")[0]


def _revisable() -> Lease:
    for lease in Lease.objects.filter(status=Lease.Status.ACTIVE).order_by("pk"):
        revision = get_rent_revision(lease)
        if revision is not None and revision.is_due and revision.new_rent:
            return lease
    pytest.skip("No lease with a due rent revision in the fixtures.")


@pytest.mark.django_db
def test_update_lease(write_key):
    lease = _active()
    result = call_tool(
        write_key,
        "update_lease",
        lease_id=lease.pk,
        charges="95",
        payment_day=5,
        notes="Paid by transfer",
        send_receipts=False,
    )
    lease.refresh_from_db()
    assert lease.charges_amount.amount == Decimal(95)
    assert lease.payment_day == 5
    assert lease.notes == "Paid by transfer"
    assert lease.send_receipts is False
    assert result["charges"]["amount"] == "95"


@pytest.mark.django_db
def test_update_lease_runs_the_form_validation(write_key):
    with pytest.raises(ToolFailed, match="payment_day"):
        call_tool(write_key, "update_lease", lease_id=_active().pk, payment_day=99)


@pytest.mark.django_db
def test_get_lease_shows_the_rent_revision(api_key):
    lease = _revisable()
    result = call_tool(api_key, "get_lease", lease_id=lease.pk)
    assert result["rent_revision"]["status"] == "ready"
    assert result["rent_revision"]["is_due"] is True


@pytest.mark.django_db
def test_apply_rent_revision(write_key):
    lease = _revisable()
    revision = get_rent_revision(lease)
    assert revision is not None
    # The revised rent is computed from the rent of the lease: keep it.
    new_rent = revision.new_rent
    assert new_rent is not None
    result = call_tool(write_key, "apply_rent_revision", lease_id=lease.pk)
    lease.refresh_from_db()
    assert lease.rent_amount == new_rent
    assert lease.last_rent_revision_date == revision.due_date
    assert Decimal(result["new_rent"]["amount"]) == new_rent.amount
    assert result["rent_series_updated"] >= 0


@pytest.mark.django_db
def test_apply_rent_revision_not_due(write_key):
    lease = _revisable()
    lease.last_rent_revision_date = TODAY
    lease.save()
    with pytest.raises(ToolFailed, match="not due before"):
        call_tool(write_key, "apply_rent_revision", lease_id=lease.pk)


@pytest.mark.django_db
def test_apply_rent_revision_of_a_lease_without_revision(write_key):
    lease = Lease.objects.filter(status=Lease.Status.ENDED)[0]
    with pytest.raises(ToolFailed, match="cannot be computed"):
        call_tool(write_key, "apply_rent_revision", lease_id=lease.pk)


@pytest.mark.django_db
def test_give_notice(write_key):
    lease = _active()
    result = call_tool(
        write_key,
        "give_notice",
        lease_id=lease.pk,
        notice_date=TODAY.isoformat(),
        by="tenant",
    )
    lease.refresh_from_db()
    assert lease.status == Lease.Status.NOTICE_PERIOD
    assert lease.notice_by == "tenant"
    assert result["end_date"] == lease.end_date.isoformat()
    assert lease.end_date > TODAY


@pytest.mark.django_db
def test_give_notice_refuses_an_ended_lease_or_an_early_date(write_key):
    ended = Lease.objects.filter(status=Lease.Status.ENDED)[0]
    with pytest.raises(ToolFailed, match="running lease"):
        call_tool(
            write_key,
            "give_notice",
            lease_id=ended.pk,
            notice_date=TODAY.isoformat(),
            by="tenant",
        )
    lease = _active()
    with pytest.raises(ToolFailed, match="before the start"):
        call_tool(
            write_key,
            "give_notice",
            lease_id=lease.pk,
            notice_date=(lease.start_date - datetime.timedelta(days=1)).isoformat(),
            by="landlord",
        )


@pytest.mark.django_db
def test_close_lease_needs_a_confirmation(write_key):
    lease = _active()
    described = call_tool(
        write_key, "close_lease", lease_id=lease.pk, end_date=TODAY.isoformat()
    )
    assert described["closed"] is False
    lease.refresh_from_db()
    assert lease.status == Lease.Status.ACTIVE

    closed = call_tool(
        write_key,
        "close_lease",
        lease_id=lease.pk,
        end_date=TODAY.isoformat(),
        confirm=True,
    )
    lease.refresh_from_db()
    assert closed["closed"] is True
    assert lease.status == Lease.Status.ENDED
    assert not (
        PropertyLedgerEntry.objects.filter(lease=lease, recurrence_end_date=None)
        .exclude(recurrence_type=PropertyLedgerEntry.RecurrenceType.NONE)
        .exists()
    )


@pytest.mark.django_db
def test_close_lease_before_its_start(write_key):
    lease = _active()
    with pytest.raises(ToolFailed, match="before the start"):
        call_tool(
            write_key,
            "close_lease",
            lease_id=lease.pk,
            end_date=(lease.start_date - datetime.timedelta(days=1)).isoformat(),
        )


@pytest.mark.django_db
def test_save_and_delete_a_lease_party(write_key):
    lease = _active()
    added = call_tool(
        write_key,
        "save_lease_party",
        lease_id=lease.pk,
        role="guarantor",
        guarantee_type="visale",
    )
    party = LeaseParty.objects.get(pk=added["id"])
    assert party.last_name == "Visale"
    assert party.role == LeaseParty.Role.GUARANTOR

    tenant = lease.tenants[0]
    changed = call_tool(
        write_key,
        "save_lease_party",
        lease_id=lease.pk,
        party_id=tenant.pk,
        email="new@example.com",
        phone="0600000000",
    )
    tenant.refresh_from_db()
    assert tenant.email == "new@example.com"
    assert changed["role"] == "tenant"

    described = call_tool(write_key, "delete_lease_party", party_id=party.pk)
    assert described["deleted"] is False
    call_tool(write_key, "delete_lease_party", party_id=party.pk, confirm=True)
    assert not LeaseParty.objects.filter(pk=party.pk).exists()


@pytest.mark.django_db
def test_save_lease_party_runs_the_form_validation(write_key):
    with pytest.raises(ToolFailed, match="guarantee_type"):
        call_tool(
            write_key,
            "save_lease_party",
            lease_id=_active().pk,
            role="guarantor",
            last_name="Martin",
        )


@pytest.mark.django_db
def test_save_and_delete_a_management_mandate(write_key):
    prop = Property.objects.filter(is_active=True, mandates__isnull=True)[0]
    added = call_tool(
        write_key,
        "save_management_mandate",
        property_id=prop.pk,
        manager_name="Agence du Port",
        start_date=TODAY.isoformat(),
        fee_type="percentage",
        fee_percentage="7.5",
    )
    mandate = ManagementMandate.objects.get(pk=added["id"])
    assert mandate.property == prop
    assert mandate.fee_percentage == Decimal("7.5")

    ended = call_tool(
        write_key,
        "save_management_mandate",
        property_id=prop.pk,
        mandate_id=mandate.pk,
        end_date=TODAY.isoformat(),
        fixed_fee="20",
    )
    assert ended["end_date"] == TODAY.isoformat()
    assert ended["fixed_fee"]["amount"] == "20"

    result = call_tool(write_key, "get_property", property_id=prop.pk)
    assert [m["id"] for m in result["mandates"]] == [mandate.pk]

    call_tool(
        write_key, "delete_management_mandate", mandate_id=mandate.pk, confirm=True
    )
    assert not ManagementMandate.objects.filter(pk=mandate.pk).exists()
