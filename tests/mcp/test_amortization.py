"""Tests of the LMNP amortization tools."""

import datetime
from decimal import Decimal

import pytest
from djmoney.money import Money

from mcp_server.tests.conftest import ToolFailed, call_tool
from property.models import (
    AmortizationAsset,
    AmortizationSetup,
    Property,
    PropertyLedgerEntry,
)


def _lmnp_property_with_components() -> Property:
    return Property.objects.filter(
        tax_regime=Property.TaxRegime.LMNP_REEL,
        amortization_assets__is_initial_component=True,
    ).distinct()[0]


def _bare_lmnp_property() -> Property:
    return Property.objects.create(
        name="Lot 9",
        property_type=Property.APARTMENT,
        buying_value=Money(150000, "EUR"),
        buying_date=datetime.date(2026, 10, 28),
        tax_regime=Property.TaxRegime.LMNP_REEL,
    )


def _works(prop: Property, **kwargs) -> PropertyLedgerEntry:
    return PropertyLedgerEntry.objects.create(
        property=prop,
        flow_type=PropertyLedgerEntry.FlowType.EXPENSE,
        management_category="works",
        amount=Money(1200, prop.currency),
        entry_date=datetime.date(2025, 3, 10),
        description="Kitchen",
        **kwargs,
    )


@pytest.mark.django_db
def test_get_amortization(api_key):
    prop = _lmnp_property_with_components()
    entry = _works(prop)
    result = call_tool(api_key, "get_amortization", property_id=prop.pk)
    assert result["property"]["id"] == prop.pk
    labels = {asset["label"] for asset in result["assets"]}
    assert {"Terrain", "Gros œuvre"} <= labels
    land = next(a for a in result["assets"] if a["label"] == "Terrain")
    assert land["duration_years"] is None
    assert land["end_year"] is None
    assert result["schedule"]
    assert result["schedule"][0]["year"] >= prop.buying_date.year
    assert entry.pk in {e["id"] for e in result["linkable_entries"]}


@pytest.mark.django_db
def test_get_amortization_refuses_another_regime(api_key):
    prop = Property.objects.exclude(tax_regime=Property.TaxRegime.LMNP_REEL)[0]
    with pytest.raises(ToolFailed, match="LMNP"):
        call_tool(api_key, "get_amortization", property_id=prop.pk)


@pytest.mark.django_db
def test_initialize_amortization(write_key):
    prop = _bare_lmnp_property()
    service_date = prop.amortization_start_date + datetime.timedelta(days=200)
    result = call_tool(
        write_key,
        "initialize_amortization",
        property_id=prop.pk,
        extra_amount="5000",
        land_percentage="20",
        service_date=service_date.isoformat(),
    )
    assert result["initialized"] is True
    assert len(result["assets"]) == 6
    assert {a["beginning_date"] for a in result["assets"]} == {service_date.isoformat()}
    setup = AmortizationSetup.objects.get(property=prop)
    assert setup.total_value.amount == prop.buying_value.amount + 5000
    assert setup.land_percentage == Decimal(20)
    assert setup.service_date == service_date


@pytest.mark.django_db
def test_initialize_amortization_asks_before_replacing_components(write_key):
    prop = _lmnp_property_with_components()
    before = set(
        AmortizationAsset.objects.filter(property=prop).values_list("pk", flat=True)
    )
    described = call_tool(write_key, "initialize_amortization", property_id=prop.pk)
    assert described["initialized"] is False
    assert len(described["components_to_replace"]) == 6
    assert (
        set(
            AmortizationAsset.objects.filter(property=prop).values_list("pk", flat=True)
        )
        == before
    )
    result = call_tool(
        write_key, "initialize_amortization", property_id=prop.pk, confirm=True
    )
    assert result["initialized"] is True
    assert not AmortizationAsset.objects.filter(
        pk__in=[a["id"] for a in described["components_to_replace"]]
    ).exists()


@pytest.mark.django_db
def test_initialize_amortization_runs_the_form_validation(write_key):
    prop = _bare_lmnp_property()
    with pytest.raises(ToolFailed, match="land_percentage"):
        call_tool(
            write_key,
            "initialize_amortization",
            property_id=prop.pk,
            land_percentage="120",
        )
    assert not AmortizationSetup.objects.filter(property=prop).exists()


@pytest.mark.django_db
def test_add_and_update_an_amortization_asset(write_key):
    prop = _lmnp_property_with_components()
    entry = _works(prop)
    created = call_tool(
        write_key,
        "save_amortization_asset",
        property_id=prop.pk,
        label="Cuisine",
        cerfa_category="installations",
        beginning_date="2025-03-10",
        value_total="1200",
        duration_years=10,
        source_transaction_ids=[entry.pk],
    )
    asset = AmortizationAsset.objects.get(pk=created["id"])
    assert not asset.is_initial_component
    assert list(asset.source_transactions.all()) == [entry]
    assert created["source_transactions"][0]["id"] == entry.pk

    updated = call_tool(
        write_key,
        "save_amortization_asset",
        property_id=prop.pk,
        asset_id=asset.pk,
        label="Cuisine équipée",
        cerfa_category="installations",
        beginning_date="2025-04-01",
        value_total="1300",
        duration_years=8,
        notes="Invoice 42",
    )
    asset.refresh_from_db()
    assert updated["id"] == asset.pk
    assert asset.label == "Cuisine équipée"
    assert asset.duration_years == 8
    assert asset.notes == "Invoice 42"
    # The links and values left out are kept; [] unlinks.
    assert list(asset.source_transactions.all()) == [entry]
    call_tool(
        write_key,
        "save_amortization_asset",
        property_id=prop.pk,
        asset_id=asset.pk,
        source_transaction_ids=[],
    )
    asset.refresh_from_db()
    assert not asset.source_transactions.exists()
    assert asset.notes == "Invoice 42"
    assert asset.label == "Cuisine équipée"


@pytest.mark.django_db
def test_update_a_standard_component_keeps_it_initial(write_key):
    prop = _lmnp_property_with_components()
    component = AmortizationAsset.objects.get(
        property=prop, is_initial_component=True, label="Toiture"
    )
    call_tool(
        write_key,
        "save_amortization_asset",
        property_id=prop.pk,
        asset_id=component.pk,
        label="Toiture",
        cerfa_category="constructions",
        beginning_date="2027-01-15",
        value_total=str(component.value_total.amount),
        duration_years=component.duration_years,
    )
    component.refresh_from_db()
    assert component.is_initial_component
    assert component.beginning_date == datetime.date(2027, 1, 15)


@pytest.mark.django_db
def test_save_amortization_asset_runs_the_form_validation(write_key):
    prop = _lmnp_property_with_components()
    recurring = _works(prop, recurrence_type=PropertyLedgerEntry.RecurrenceType.MONTHLY)
    with pytest.raises(ToolFailed, match="duration_years"):
        call_tool(
            write_key,
            "save_amortization_asset",
            property_id=prop.pk,
            label="Canapé",
            cerfa_category="autres",
            beginning_date="2025-03-10",
            value_total="900",
        )
    with pytest.raises(ToolFailed, match="source_transactions"):
        call_tool(
            write_key,
            "save_amortization_asset",
            property_id=prop.pk,
            label="Canapé",
            cerfa_category="autres",
            beginning_date="2025-03-10",
            value_total="900",
            duration_years=5,
            source_transaction_ids=[recurring.pk],
        )
    assert not AmortizationAsset.objects.filter(label="Canapé").exists()


@pytest.mark.django_db
def test_save_amortization_asset_refuses_the_asset_of_another_property(write_key):
    first, second = Property.objects.filter(
        tax_regime=Property.TaxRegime.LMNP_REEL
    ).order_by("pk")[:2]
    other = AmortizationAsset.objects.create(
        property=second,
        label="Lit",
        cerfa_category="autres",
        beginning_date=datetime.date(2025, 1, 1),
        value_total=Money(800, second.currency),
        duration_years=5,
    )
    with pytest.raises(ToolFailed, match="Not found"):
        call_tool(
            write_key,
            "save_amortization_asset",
            property_id=first.pk,
            asset_id=other.pk,
            label="Lit",
            cerfa_category="autres",
            beginning_date="2025-01-01",
            value_total="800",
            duration_years=5,
        )


@pytest.mark.django_db
def test_delete_amortization_asset_needs_a_confirmation(write_key):
    prop = _lmnp_property_with_components()
    asset = AmortizationAsset.objects.filter(property=prop)[0]
    described = call_tool(write_key, "delete_amortization_asset", asset_id=asset.pk)
    assert described["deleted"] is False
    assert described["asset"]["id"] == asset.pk
    assert AmortizationAsset.objects.filter(pk=asset.pk).exists()
    deleted = call_tool(
        write_key, "delete_amortization_asset", asset_id=asset.pk, confirm=True
    )
    assert deleted["deleted"] is True
    assert not AmortizationAsset.objects.filter(pk=asset.pk).exists()


@pytest.mark.django_db
def test_initialize_amortization_keeps_the_setup_values_left_out(write_key):
    prop = _bare_lmnp_property()
    service_date = datetime.date(2027, 2, 1)
    AmortizationSetup.initialize(
        prop,
        extra_amount=Decimal(12000),
        land_percentage=Decimal(20),
        service_date=service_date,
    )
    described = call_tool(write_key, "initialize_amortization", property_id=prop.pk)
    assert described["initialized"] is False
    assert described["current_setup"]["acquisition_fees_included"] == "12000"
    assert described["new_setup"]["land_percentage"] == "20"
    call_tool(write_key, "initialize_amortization", property_id=prop.pk, confirm=True)
    setup = AmortizationSetup.objects.get(property=prop)
    assert setup.total_value.amount == 162000
    assert setup.land_percentage == 20
    assert setup.service_date == service_date
    call_tool(
        write_key,
        "initialize_amortization",
        property_id=prop.pk,
        service_date="",
        confirm=True,
    )
    setup.refresh_from_db()
    assert setup.service_date is None


@pytest.mark.django_db
def test_initialize_amortization_reports_errors_before_the_confirmation(write_key):
    prop = _lmnp_property_with_components()
    with pytest.raises(ToolFailed, match="land_percentage"):
        call_tool(
            write_key,
            "initialize_amortization",
            property_id=prop.pk,
            land_percentage="120",
        )


@pytest.mark.django_db
def test_initialize_amortization_follows_the_activity_fee_option(write_key):
    AmortizationSetup.objects.all().delete()
    first = _bare_lmnp_property()
    first.notary_fees = Money(9000, "EUR")
    first.save()
    AmortizationSetup.initialize(first)
    prop = _bare_lmnp_property()
    prop.notary_fees = Money(8000, "EUR")
    prop.save()
    with pytest.raises(ToolFailed, match="extra_amount"):
        call_tool(
            write_key,
            "initialize_amortization",
            property_id=prop.pk,
            extra_amount="8000",
            land_percentage="20",
        )
    call_tool(
        write_key, "initialize_amortization", property_id=prop.pk, land_percentage="20"
    )
    assert not AmortizationSetup.objects.get(property=prop).capitalizes_fees


@pytest.mark.django_db
def test_initialize_amortization_needs_the_land_share(write_key):
    prop = _bare_lmnp_property()
    with pytest.raises(ToolFailed, match="land_percentage"):
        call_tool(write_key, "initialize_amortization", property_id=prop.pk)


@pytest.mark.django_db
def test_get_amortization_tells_when_the_components_are_outdated(api_key):
    prop = _bare_lmnp_property()
    AmortizationSetup.initialize(prop)
    result = call_tool(api_key, "get_amortization", property_id=prop.pk)
    assert result["setup"]["components_up_to_date"] is True
    prop.lmnp_start_date = datetime.date(2027, 1, 1)
    prop.save()
    result = call_tool(api_key, "get_amortization", property_id=prop.pk)
    assert result["setup"]["components_up_to_date"] is False
    assert result["setup"]["components_start_date"] == "2027-01-01"


@pytest.mark.django_db
def test_initialize_amortization_can_keep_the_components(write_key):
    prop = _lmnp_property_with_components()
    AmortizationSetup.objects.exclude(property=prop).delete()
    before = set(
        AmortizationAsset.objects.filter(property=prop).values_list("pk", flat=True)
    )
    described = call_tool(
        write_key,
        "initialize_amortization",
        property_id=prop.pk,
        extra_amount="4321",
        keep_components=True,
    )
    assert described["components_to_replace"] == []
    result = call_tool(
        write_key,
        "initialize_amortization",
        property_id=prop.pk,
        extra_amount="4321",
        keep_components=True,
        confirm=True,
    )
    assert result["setup"]["acquisition_fees_included"] == "4321"
    assert (
        set(
            AmortizationAsset.objects.filter(property=prop).values_list("pk", flat=True)
        )
        == before
    )
