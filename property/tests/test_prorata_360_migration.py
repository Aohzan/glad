"""The assets whose first year was declared keep its 30/360 prorata."""

import datetime

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("property", "0023_amortization_service_date")]
AFTER = [("property", "0024_amortization_prorata_360")]


def _migrate(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


@pytest.mark.django_db(transaction=True)
def test_assets_of_a_frozen_first_year_keep_the_30_360_prorata():
    apps = _migrate(BEFORE)
    Property = apps.get_model("property", "Property")
    Asset = apps.get_model("property", "AmortizationAsset")
    Snapshot = apps.get_model("property", "LmnpDeclarationSnapshot")
    prop = Property.objects.create(
        name="Filed",
        property_type="apartment",
        buying_value=0,
        buying_date=datetime.date(2024, 10, 16),
    )

    def asset(year):
        return Asset.objects.create(
            property=prop,
            label=str(year),
            beginning_date=datetime.date(year, 10, 16),
            value_total=1000,
            duration_years=10,
        ).pk

    filed, later = asset(2024), asset(2025)
    Snapshot.objects.create(fiscal_year=2024, rules_version="2025", data={})
    Snapshot.objects.get().properties.add(prop)

    apps = _migrate(AFTER)
    Asset = apps.get_model("property", "AmortizationAsset")
    assert Asset.objects.get(pk=filed).prorata_360
    assert not Asset.objects.get(pk=later).prorata_360
