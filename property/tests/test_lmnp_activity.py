"""Which properties belong to the LMNP activity of a year, sold ones included."""

import datetime
from decimal import Decimal

import pytest
from moneyed import Money

from property.models import Property, PropertyLedgerEntry
from property.services.tax_lmnp import (
    get_accounting_data,
    in_activity,
    lmnp_properties,
)


def _lmnp(name: str, **kwargs) -> Property:
    fields = {
        "property_type": Property.APARTMENT,
        "buying_value": Money(100000, "EUR"),
        "buying_date": datetime.date(2024, 1, 1),
        "tax_regime": Property.TaxRegime.LMNP_REEL,
        **kwargs,
    }
    return Property.objects.create(name=name, **fields)


def _expense(prop: Property, amount: int, year: int) -> None:
    PropertyLedgerEntry.objects.create(
        property=prop,
        flow_type=PropertyLedgerEntry.FlowType.EXPENSE,
        management_category="maintenance",
        amount=Money(amount, "EUR"),
        entry_date=datetime.date(year, 6, 1),
    )


@pytest.mark.django_db
class TestInActivity:
    def test_a_property_sold_in_the_year_is_declared_for_it(self):
        sold = _lmnp("Sold", is_active=False, selling_date=datetime.date(2025, 9, 1))
        assert in_activity(sold, 2024)
        assert in_activity(sold, 2025)
        assert not in_activity(sold, 2026)

    def test_a_property_not_started_or_inactive_is_left_out(self):
        later = _lmnp("Later", lmnp_start_date=datetime.date(2026, 3, 1))
        gone = _lmnp("Gone", is_active=False)
        assert not in_activity(later, 2025)
        assert in_activity(later, 2026)
        assert not in_activity(gone, 2025)

    def test_lmnp_properties_lists_the_declared_ones(self):
        kept = _lmnp("Kept")
        sold = _lmnp("Sold", is_active=False, selling_date=datetime.date(2025, 9, 1))
        _lmnp("Other regime", tax_regime=Property.TaxRegime.NONE)
        assert {p.pk for p in lmnp_properties(2025)} == {kept.pk, sold.pk}
        assert {p.pk for p in lmnp_properties(2026)} == {kept.pk}


@pytest.mark.django_db
def test_the_deficit_of_a_sold_property_carries_over():
    kept = _lmnp("Kept")
    sold = _lmnp("Sold", is_active=False, selling_date=datetime.date(2025, 9, 1))
    _expense(sold, 3000, 2025)
    accounting = get_accounting_data(lmnp_properties(2026), 2026)
    assert [item["property"].pk for item in accounting["form_2033b"]["per_prop"]] == [
        kept.pk
    ]
    cases = {c["label"]: c for c in accounting["form_2042c"]["deficit_cases_list"]}
    assert cases["5GJ"]["origin_year"] == 2025
    assert cases["5GJ"]["amount"] == Decimal(3000)
