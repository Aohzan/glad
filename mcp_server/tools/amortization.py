"""LMNP amortization: setup, components (immobilisations) and their schedule.

The write tools fill the forms of the amortization panel of a property, so the
data goes through the same validation as in the application.
"""

import datetime
from decimal import Decimal
from typing import Literal

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from djmoney.money import Money

from mcp_server.serializers import money, percent, ref, to_json
from mcp_server.server import ToolInputError, glad_tool
from mcp_server.tools.writes import _edit, _field_data, _save
from property.forms import AmortizationAssetForm, AmortizationInitForm
from property.models import (
    AmortizationAsset,
    AmortizationSetup,
    Property,
    PropertyLedgerEntry,
)
from property.services.tax_lmnp import get_amortization_schedule

#: The linked ledger entries, with the lease their label reads.
_LINKED_ENTRIES = Prefetch(
    "source_transactions",
    queryset=PropertyLedgerEntry.objects.select_related("lease"),
)


def _lmnp_property(property_id: int) -> Property:
    prop = Property.objects.get(pk=property_id)
    if prop.tax_regime != Property.TaxRegime.LMNP_REEL:
        raise ToolInputError("This property is not under the LMNP réel regime.")
    return prop


def _entry_ref(entry: PropertyLedgerEntry) -> dict:
    return {
        "id": entry.pk,
        "date": entry.entry_date.isoformat(),
        "amount": money(entry.amount),
        "category": entry.management_category,
        "label": entry.display_label,
    }


def _asset(asset: AmortizationAsset) -> dict:
    return {
        "id": asset.pk,
        "label": asset.label,
        "cerfa_category": asset.cerfa_category,
        "beginning_date": asset.beginning_date.isoformat(),
        "value_total": money(asset.value_total),
        "duration_years": asset.duration_years,
        "end_year": asset.amortization_end_year,
        "is_initial_component": asset.is_initial_component,
        "notes": asset.notes,
        "source_transactions": [
            _entry_ref(entry) for entry in asset.source_transactions.all()
        ],
    }


def _setup(setup: AmortizationSetup, assets) -> dict:
    """The setup, and whether the standard components still start at the
    date it gives (a purchase or activity date changed since)."""
    start = setup.components_start_date
    return {
        "total_value": money(setup.total_value),
        "acquisition_fees_included": to_json(setup.extra_amount),
        "land_percentage": percent(setup.land_percentage),
        "service_date": to_json(setup.service_date),
        "components_start_date": start.isoformat(),
        "components_up_to_date": all(
            asset.beginning_date == start
            for asset in assets
            if asset.is_initial_component
        ),
    }


def _linkable_entries(prop: Property):
    """The ledger entries an immobilisation can be linked to: the queryset of
    the form of the application."""
    field = AmortizationAssetForm(property_obj=prop).fields["source_transactions"]
    assert isinstance(field, forms.ModelMultipleChoiceField)
    assert field.queryset is not None
    return field.queryset.select_related("lease")


@glad_tool()
def get_amortization(property_id: int) -> dict:
    """LMNP amortization of a property: the setup (value to depreciate, land
    share, date of entry into service), every component (immobilisation) with
    its value, start date, duration and the ledger entries it capitalises,
    the yearly schedule of the depreciation, and the expenses that can be
    linked to an immobilisation."""
    prop = _lmnp_property(property_id)
    setup = (
        AmortizationSetup.objects.filter(property=prop)
        .select_related("property")
        .first()
    )
    assets = (
        AmortizationAsset.objects.filter(property=prop)
        .prefetch_related(_LINKED_ENTRIES)
        .order_by("-is_initial_component", "beginning_date", "label")
    )
    schedule = get_amortization_schedule(prop.pk)
    return {
        "property": ref(prop),
        "amortization_start_date": prop.amortization_start_date.isoformat(),
        "setup": None if setup is None else _setup(setup, assets),
        "assets": [_asset(asset) for asset in assets],
        "schedule": [
            {
                "year": row["year"],
                "annual_dotation": to_json(Decimal(str(row["annual_dotation"]))),
                "cumulative": to_json(Decimal(str(row["cumulative"]))),
            }
            for row in schedule["rows"]
        ],
        "depreciable_base": to_json(schedule["total_depreciable_base"]),
        "end_year": schedule["end_year"],
        "linkable_entries": [_entry_ref(e) for e in _linkable_entries(prop)],
    }


@glad_tool(write=True, destructive=True)
def initialize_amortization(
    property_id: int,
    extra_amount: Decimal | None = None,
    land_percentage: Decimal | None = None,
    service_date: datetime.date | Literal[""] | None = None,
    keep_components: bool = False,
    confirm: bool = False,
) -> dict:
    """Create the standard LMNP components of a property (land, structure,
    waterproofing, roof, fittings, electrical installations), valued at its
    purchase price plus *extra_amount*, as the amortization panel does.
    *extra_amount* holds the acquisition fees to capitalise (notary, agency,
    other fees; not the loan fees, which are expenses); 0 deducts them as an
    expense of the first year instead. This irrevocable option covers every
    property of the LMNP activity: by default it follows the other
    properties, or capitalises the fees of the property when none has chosen
    yet. *land_percentage* is the non-depreciable land share, required for a
    first setup: no text sets it, so ask the user for the land value of the
    deed, an expert valuation or comparable sales (BOI-BIC-CHAMP-40-20 § 58),
    never assume a default. The components start at the later of the purchase, the
    start of the LMNP activity and *service_date*, the date the property was
    first available for rent ("" clears it). The arguments left out keep the
    values of the current setup. A property already set up has its setup
    and standard components replaced, with their links to ledger entries:
    without *confirm*, they are only described with the new values; show
    them to the user and call again with confirm=true once they agree.
    *keep_components* only records the setup and leaves every component as
    it is: for components entered by hand, whose setup must still tell the
    fee option and the land share they hold."""
    prop = _lmnp_property(property_id)
    setup = AmortizationSetup.objects.filter(property=prop).first()
    if extra_amount is None:
        if setup is not None:
            extra_amount = setup.extra_amount
        elif AmortizationSetup.activity_capitalizes_fees(exclude=prop) is False:
            extra_amount = Decimal(0)
        else:
            extra_amount = prop.acquisition_fees
    if setup is not None:
        if land_percentage is None:
            land_percentage = setup.land_percentage
        if service_date is None:
            service_date = setup.service_date
    form = AmortizationInitForm(
        {
            "extra_amount": str(extra_amount or 0),
            "land_percentage": "" if land_percentage is None else str(land_percentage),
            **_field_data("service_date", service_date),
        },
        property_obj=prop,
    )
    if not form.is_valid():
        raise ValidationError(
            {field: list(errors) for field, errors in form.errors.items()}
        )
    existing = AmortizationAsset.objects.filter(
        property=prop, is_initial_component=True
    ).prefetch_related(_LINKED_ENTRIES)
    if (setup is not None or existing.exists()) and not confirm:
        return {
            "initialized": False,
            "current_setup": None if setup is None else _setup(setup, existing),
            "new_setup": to_json(form.cleaned_data),
            "components_to_replace": []
            if keep_components
            else [_asset(asset) for asset in existing],
        }
    if keep_components:
        setup = AmortizationSetup.record(prop, **form.cleaned_data)
        return {"initialized": False, "setup": _setup(setup, existing)}
    created = AmortizationSetup.initialize(prop, **form.cleaned_data)
    return {"initialized": True, "assets": [_asset(asset) for asset in created]}


@glad_tool(write=True)
def save_amortization_asset(
    property_id: int,
    label: str | None = None,
    cerfa_category: str | None = None,
    beginning_date: datetime.date | None = None,
    value_total: Decimal | None = None,
    duration_years: int | None = None,
    source_transaction_ids: list[int] | None = None,
    notes: str | None = None,
    asset_id: int | None = None,
) -> dict:
    """Add an immobilisation to a property (furniture, works, equipment), or
    change the immobilisation *asset_id*, standard components included: the
    arguments left out then keep their value. A new immobilisation needs a
    *label*, *cerfa_category* (one of: terrains, constructions,
    installations, autres), *beginning_date*, *value_total*, and
    *duration_years* unless it is land. Depreciation starts at
    *beginning_date*, the date of entry into service.
    *source_transaction_ids* are the ledger entries that paid for it, taken
    out of the deductible expenses ([] unlinks them all): only non-recurring
    works or maintenance expenses of the property can be linked (see
    linkable_entries of get_amortization)."""
    prop = _lmnp_property(property_id)
    changes = {
        "label": label,
        "cerfa_category": cerfa_category,
        "beginning_date": beginning_date,
        "value_total": None
        if value_total is None
        else Money(value_total, prop.currency),
        "duration_years": duration_years,
        "source_transactions": source_transaction_ids,
        "notes": notes,
    }
    if asset_id is not None:
        asset = AmortizationAsset.objects.get(pk=asset_id, property=prop)
        saved = _edit(asset, AmortizationAssetForm, changes, property_obj=prop)
    else:
        data = {}
        for name, value in changes.items():
            data.update(_field_data(name, value))
        saved = _save(
            AmortizationAssetForm(
                data,
                instance=AmortizationAsset(property=prop, is_initial_component=False),
                property_obj=prop,
            )
        )
    return _asset(saved)


@glad_tool(write=True, destructive=True)
def delete_amortization_asset(asset_id: int, confirm: bool = False) -> dict:
    """Delete an immobilisation of a property. Without *confirm*, only
    describe it: show it to the user and call again with confirm=true once
    they agree. The ledger entries it was linked to count again as
    deductible expenses."""
    asset = (
        AmortizationAsset.objects.select_related("property")
        .prefetch_related(_LINKED_ENTRIES)
        .get(pk=asset_id)
    )
    described = {"property": ref(asset.property), **_asset(asset)}
    if not confirm:
        return {"deleted": False, "asset": described}
    asset.delete()
    return {"deleted": True, "asset": described}
