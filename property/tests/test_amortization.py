"""Tests for AmortizationAsset model, LMNP tax service art. 39C, and fiscal views."""

import datetime
from decimal import Decimal

import pytest
from django.urls import reverse
from moneyed import Money

from property.models import (
    AmortizationAsset,
    AmortizationSetup,
    LmnpDeclarationSnapshot,
    Property,
    PropertyLedgerEntry,
)
from property.services.tax_lmnp import (
    get_accounting_data,
    get_amortization_schedule,
    get_amortization_table,
    get_bilan_data,
    get_deferred_amortization_balance,
    get_immobilisation_movements,
    get_lmnp_summary,
    get_total_amortization,
)

# ─── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def property_obj():
    return Property.objects.create(
        name="Test LMNP Property",
        property_type=Property.APARTMENT,
        buying_value=Money(200000, "EUR"),
        buying_date=datetime.date(2020, 1, 1),
        tax_regime=Property.TaxRegime.LMNP_REEL,
    )


@pytest.fixture
def structure_asset(property_obj):
    """Gros œuvre asset: 200 000 €, 75 years, acquired 2020-01-01."""
    return AmortizationAsset.objects.create(
        property=property_obj,
        label="Gros œuvre",
        beginning_date=datetime.date(2020, 1, 1),
        value_total=Money(170_000, "EUR"),  # already land-excluded
        duration_years=75,
    )


@pytest.fixture
def fittings_asset(property_obj):
    """Agencements: 10 000 €, 12 years, acquired 2020-07-01."""
    return AmortizationAsset.objects.create(
        property=property_obj,
        label="Agencements",
        beginning_date=datetime.date(2020, 7, 1),
        value_total=Money(10_000, "EUR"),
        duration_years=12,
    )


# ─── AmortizationAsset model tests ───────────────────────────────────────────


@pytest.mark.django_db
class TestAmortizationAssetCreation:
    def test_create_structure_asset(self, structure_asset):
        assert structure_asset.pk is not None
        assert structure_asset.duration_years == 75

    def test_str_representation(self, structure_asset):
        s = str(structure_asset)
        assert "Gros œuvre" in s
        assert structure_asset.property.name in s


@pytest.mark.django_db
class TestDepreciableBase:
    def test_structure_base_equals_value_total(self, structure_asset):
        """depreciable_base() returns value_total directly (land handled externally)."""
        base = structure_asset.depreciable_base()
        assert base == structure_asset.value_total

    def test_fittings_base_equals_value_total(self, fittings_asset):
        base = fittings_asset.depreciable_base()
        assert base == fittings_asset.value_total


@pytest.mark.django_db
class TestGetAnnualAmortization:
    def test_zero_before_acquisition_year(self, structure_asset):
        assert structure_asset.get_annual_amortization(2019) == Decimal(0)

    def test_zero_after_useful_life(self, structure_asset):
        # beginning_date=2020-01-01, duration=75 → last active year=2094, exclusive end=2095
        assert structure_asset.get_annual_amortization(2095) == Decimal(0)
        assert structure_asset.get_annual_amortization(2096) == Decimal(0)

    def test_full_year_middle(self, structure_asset):
        """Middle year: full annual dotation."""
        # 170000 / 75 ≈ 2266.67
        dotation = structure_asset.get_annual_amortization(2025)
        expected = (Decimal(170000) / Decimal(75)).quantize(Decimal("0.01"))
        assert dotation == expected

    def test_first_year_prorata_january(self, structure_asset):
        """Acquisition on January 1: prorata = 12/12 = full year."""
        dotation = structure_asset.get_annual_amortization(2020)
        expected = (Decimal(170000) / Decimal(75)).quantize(Decimal("0.01"))
        assert dotation == expected

    def test_first_year_prorata_july(self, fittings_asset):
        """Acquisition on July 1: 184 days in service of the 366 of 2020."""
        dotation = fittings_asset.get_annual_amortization(2020)
        annual = Decimal(10000) / Decimal(12)
        expected = (annual * Decimal(184) / Decimal(366)).quantize(Decimal("0.01"))
        assert dotation == expected == Decimal("418.94")

    def test_middle_years_fittings(self, fittings_asset):
        """Years 2021–2031 are full years for fittings asset (12-year life, July start)."""
        annual = (Decimal(10000) / Decimal(12)).quantize(Decimal("0.01"))
        for y in range(2021, 2032):
            assert fittings_asset.get_annual_amortization(y) == annual

    def test_last_year_prorata_mid_year_start(self, fittings_asset):
        """Fittings asset acquired July 2020 (12 years): 2032 carries the remainder."""
        dotation = fittings_asset.get_annual_amortization(2032)
        previous = sum(
            fittings_asset.get_annual_amortization(y) for y in range(2020, 2032)
        )
        assert dotation == Decimal(10000) - previous
        assert dotation == Decimal("414.43")

    def test_zero_after_last_partial_year(self, fittings_asset):
        """Year 2033 and beyond must return 0 for fittings asset (July 2020, 12 years)."""
        assert fittings_asset.get_annual_amortization(2033) == Decimal(0)

    def test_first_year_prorata_mid_month(self, property_obj):
        """Acquisition on Oct 16: 77 days in service of the 365 of 2025, or 75
        of 360 on the 30/360 basis of the reference workbook."""
        asset = AmortizationAsset.objects.create(
            property=property_obj,
            label="Test mid-month",
            beginning_date=datetime.date(2025, 10, 16),
            value_total=Money(Decimal("44025.30"), "EUR"),
            duration_years=70,
        )
        dotation = asset.get_annual_amortization(2025)
        annual = Decimal("44025.30") / Decimal(70)
        expected = (annual * Decimal(77) / Decimal(365)).quantize(Decimal("0.01"))
        assert dotation == expected == Decimal("132.68")
        asset.prorata_360 = True
        assert asset.get_annual_amortization(2025) == Decimal("131.03")

    def test_total_amortization_equals_base_january_start(self, structure_asset):
        """Total over full life must equal the depreciable base (January start)."""
        total = sum(
            structure_asset.get_annual_amortization(y) for y in range(2020, 2095)
        )
        base = structure_asset.depreciable_base().amount
        assert total == base  # the last year carries the rounding remainder

    def test_total_amortization_equals_base_mid_year_start(self, fittings_asset):
        """Total over full life must equal the depreciable base (July start)."""
        total = sum(
            fittings_asset.get_annual_amortization(y) for y in range(2020, 2033)
        )
        base = fittings_asset.depreciable_base().amount
        assert total == base  # the last year carries the rounding remainder

    def test_last_full_year_january_asset_returns_remainder(self, structure_asset):
        """For a January-start asset, the final active year (2094) carries the remainder.

        The remainder differs from the annual dotation only by the accumulated
        rounding of the previous years (a few cents).
        """
        dotation = structure_asset.get_annual_amortization(2094)
        annual = (Decimal(170000) / Decimal(75)).quantize(Decimal("0.01"))
        previous = sum(
            structure_asset.get_annual_amortization(y) for y in range(2020, 2094)
        )
        assert dotation == Decimal(170000) - previous
        assert abs(dotation - annual) < Decimal("1.00")


@pytest.mark.django_db
class TestCumulativeAmortization:
    def test_cumulative_increases_each_year(self, structure_asset):
        cumul_2020 = structure_asset.cumulative_amortization(2020)
        cumul_2021 = structure_asset.cumulative_amortization(2021)
        assert cumul_2021 > cumul_2020

    def test_cumulative_zero_before_acquisition(self, structure_asset):
        assert structure_asset.cumulative_amortization(2019) == Decimal(0)

    def test_cumulative_sums_correctly(self, fittings_asset):
        d2020 = fittings_asset.get_annual_amortization(2020)
        d2021 = fittings_asset.get_annual_amortization(2021)
        assert fittings_asset.cumulative_amortization(2021) == d2020 + d2021


# ─── AmortizationSetup model tests ───────────────────────────────────────────


@pytest.mark.django_db
class TestAmortizationSetup:
    def test_create_setup(self, property_obj):
        setup = AmortizationSetup.objects.create(
            property=property_obj,
            total_value=Money(200_000, "EUR"),
            land_percentage=Decimal("15.00"),
        )
        assert setup.pk is not None

    def test_initialize_components_creates_six_assets(self, property_obj):
        setup = AmortizationSetup.objects.create(
            property=property_obj,
            total_value=Money(200_000, "EUR"),
            land_percentage=Decimal("15.00"),
        )
        # Ensure no assets initially
        assert AmortizationAsset.objects.filter(property=property_obj).count() == 0
        setup.initialize_components()
        assets = AmortizationAsset.objects.filter(property=property_obj)
        assert assets.count() == 6

    def test_initialize_components_sets_is_initial_component(self, property_obj):
        setup = AmortizationSetup.objects.create(
            property=property_obj,
            total_value=Money(200_000, "EUR"),
            land_percentage=Decimal("15.00"),
        )
        setup.initialize_components()
        for asset in AmortizationAsset.objects.filter(property=property_obj):
            assert asset.is_initial_component is True

    def test_initialize_components_sum_percentages(self, property_obj):
        """All component percentages should add up to 100%."""
        setup = AmortizationSetup.objects.create(
            property=property_obj,
            total_value=Money(200_000, "EUR"),
            land_percentage=Decimal("15.00"),
        )
        setup.initialize_components()
        # 5 standard components created
        labels = list(
            AmortizationAsset.objects.filter(property=property_obj).values_list(
                "label", flat=True
            )
        )
        assert "Gros œuvre" in labels
        assert "Installations électriques" in labels
        assert "Étanchéité" in labels
        assert "Toiture" in labels
        assert "Agencements intérieurs" in labels
        assert "Terrain" in labels

    def test_initialize_components_terrain_has_no_duration(self, property_obj):
        """Land (Terrain) must be non-depreciable: duration_years is None."""
        setup = AmortizationSetup.objects.create(
            property=property_obj,
            total_value=Money(200_000, "EUR"),
            land_percentage=Decimal("15.00"),
        )
        setup.initialize_components()
        terrain = AmortizationAsset.objects.get(property=property_obj, label="Terrain")
        assert terrain.duration_years is None
        assert terrain.cerfa_category == "terrains"

    def test_initialize_components_keeps_a_declared_30_360_prorata(self, property_obj):
        setup = AmortizationSetup.objects.create(
            property=property_obj,
            total_value=Money(200_000, "EUR"),
            land_percentage=Decimal("15.00"),
        )
        setup.initialize_components()
        assets = AmortizationAsset.objects.filter(property=property_obj)
        assert not assets.filter(prorata_360=True).exists()
        assets.update(prorata_360=True)
        setup.initialize_components()
        assert assets.count() == assets.filter(prorata_360=True).count() == 6


# ─── Tax service: amortization helpers ───────────────────────────────────────


@pytest.mark.django_db
class TestGetAmortizationTable:
    def test_empty_table_no_assets(self, property_obj):
        table = get_amortization_table(property_obj.pk, 2025)
        assert table == []

    def test_table_has_expected_keys(self, structure_asset, property_obj):
        table = get_amortization_table(property_obj.pk, 2025)
        assert len(table) == 1
        row = table[0]
        assert "label" in row
        assert "depreciable_base" in row
        assert "value_total" in row
        assert "duration_years" in row
        assert "annual_dotation" in row
        assert "cumulative" in row
        assert "asset_pk" in row

    def test_table_multiple_assets(self, structure_asset, fittings_asset, property_obj):
        table = get_amortization_table(property_obj.pk, 2025)
        assert len(table) == 2

    def test_table_dotation_matches_model(self, structure_asset, property_obj):
        table = get_amortization_table(property_obj.pk, 2025)
        assert table[0]["annual_dotation"] == structure_asset.get_annual_amortization(
            2025
        )


@pytest.mark.django_db
class TestGetTotalAmortization:
    def test_total_zero_no_assets(self, property_obj):
        assert get_total_amortization(property_obj.pk, 2025) == Decimal(0)

    def test_total_sums_all_assets(self, structure_asset, fittings_asset, property_obj):
        total = get_total_amortization(property_obj.pk, 2025)
        expected = structure_asset.get_annual_amortization(
            2025
        ) + fittings_asset.get_annual_amortization(2025)
        assert total == expected


# ─── Tax service: art. 39C logic ─────────────────────────────────────────────


@pytest.mark.django_db
class TestGetLmnpSummaryArt39C:
    def _add_rent(self, property_obj, amount, year=2025):
        return PropertyLedgerEntry.objects.create(
            property=property_obj,
            flow_type=PropertyLedgerEntry.FlowType.INCOME,
            management_category=PropertyLedgerEntry.ManagementCategory.RENT_COLLECTED,
            amount=Money(Decimal(str(amount)), "EUR"),
            entry_date=datetime.date(year, 6, 1),
        )

    def _add_expense(self, property_obj, amount, year=2025):
        return PropertyLedgerEntry.objects.create(
            property=property_obj,
            flow_type=PropertyLedgerEntry.FlowType.EXPENSE,
            management_category=PropertyLedgerEntry.ManagementCategory.MANAGEMENT_FEES,
            amount=Money(Decimal(str(amount)), "EUR"),
            entry_date=datetime.date(year, 6, 1),
        )

    def test_no_amortization_result_unchanged(self, property_obj):
        self._add_rent(property_obj, "12000")
        self._add_expense(property_obj, "2000")
        summary = get_lmnp_summary(property_obj.pk, 2025)
        assert summary["recettes"] == Decimal(12000)
        assert summary["charges"] == Decimal(2000)
        assert summary["result"] == Decimal(10000)
        assert summary["amortization_total"] == Decimal(0)
        assert summary["taxable_result"] == Decimal(10000)

    def test_amortization_fully_deductible(self, property_obj):
        asset = AmortizationAsset.objects.create(
            property=property_obj,
            label="Gros œuvre test",
            beginning_date=datetime.date(2025, 1, 1),
            value_total=Money(170_000, "EUR"),
            duration_years=75,
        )
        self._add_rent(property_obj, "12000")
        self._add_expense(property_obj, "2000")
        summary = get_lmnp_summary(property_obj.pk, 2025)
        amort = asset.get_annual_amortization(2025)
        assert summary["amortization_total"] == amort
        assert summary["deferred_prior"] == Decimal(0)
        assert summary["amortization_deductible"] == amort
        assert summary["amortization_deferred"] == Decimal(0)
        assert summary["taxable_result"] == Decimal(10000) - amort

    def test_amortization_partially_deferred(self, property_obj):
        asset = AmortizationAsset.objects.create(
            property=property_obj,
            label="Gros œuvre partial",
            beginning_date=datetime.date(2025, 1, 1),
            value_total=Money(170_000, "EUR"),
            duration_years=75,
        )
        self._add_rent(property_obj, "3000")
        self._add_expense(property_obj, "2000")
        summary = get_lmnp_summary(property_obj.pk, 2025)
        assert summary["amortization_deductible"] == Decimal(1000)
        assert summary["amortization_deferred"] == asset.get_annual_amortization(
            2025
        ) - Decimal(1000)
        assert summary["taxable_result"] == Decimal(0)

    def test_amortization_fully_deferred_when_operating_deficit(self, property_obj):
        asset = AmortizationAsset.objects.create(
            property=property_obj,
            label="Gros œuvre deficit",
            beginning_date=datetime.date(2025, 1, 1),
            value_total=Money(170_000, "EUR"),
            duration_years=75,
        )
        self._add_rent(property_obj, "1000")
        self._add_expense(property_obj, "2000")
        summary = get_lmnp_summary(property_obj.pk, 2025)
        assert summary["result"] == Decimal(-1000)
        assert summary["amortization_deductible"] == Decimal(0)
        assert summary["amortization_deferred"] == asset.get_annual_amortization(2025)
        # Art. 39C: amort is deferred but the operating deficit remains
        assert summary["taxable_result"] == Decimal(-1000)

    def test_taxable_result_not_worsened_by_amort(self, property_obj):
        """Art. 39C: amortization cannot create or deepen a deficit.
        When result_before_amort > 0 and < amort, taxable_result = 0 (not negative).
        """
        AmortizationAsset.objects.create(
            property=property_obj,
            label="X",
            beginning_date=datetime.date(2025, 1, 1),
            value_total=Money(170_000, "EUR"),
            duration_years=75,
        )
        self._add_rent(property_obj, "10000")
        self._add_expense(property_obj, "9500")
        summary = get_lmnp_summary(property_obj.pk, 2025)
        # result_before_amort = 500 > 0, amort ~2267
        # amort_deductible = min(2267, 500) = 500
        # taxable_result = 500 - 500 = 0 (not negative — amort didn't create deficit)
        assert summary["taxable_result"] == Decimal(0)

    def test_result_key_is_before_amortization(self, property_obj):
        AmortizationAsset.objects.create(
            property=property_obj,
            label="Y",
            beginning_date=datetime.date(2025, 1, 1),
            value_total=Money(170_000, "EUR"),
            duration_years=75,
        )
        self._add_rent(property_obj, "6000")
        self._add_expense(property_obj, "1000")
        summary = get_lmnp_summary(property_obj.pk, 2025)
        assert summary["result"] == Decimal(5000)

    def test_deferred_prior_carried_forward(self, property_obj, structure_asset):
        self._add_rent(property_obj, "3000", year=2025)
        self._add_expense(property_obj, "2000", year=2025)
        summary_2025 = get_lmnp_summary(property_obj.pk, 2025)
        deferred = summary_2025["deferred_balance"]

        self._add_rent(property_obj, "20000", year=2026)
        summary_2026 = get_lmnp_summary(property_obj.pk, 2026)
        assert summary_2026["deferred_prior"] == deferred

    def test_summary_includes_year(self, property_obj):
        summary = get_lmnp_summary(property_obj.pk, 2025)
        assert summary["year"] == 2025


@pytest.mark.django_db
class TestGetDeferredAmortizationBalance:
    def test_no_assets_returns_zero(self, property_obj):
        assert get_deferred_amortization_balance(property_obj.pk, 2025) == Decimal(0)

    def test_zero_before_first_acquisition(self, structure_asset, property_obj):
        assert get_deferred_amortization_balance(property_obj.pk, 2019) == Decimal(0)

    def test_full_deferral_accumulates(self, property_obj, structure_asset):
        balance_2020 = get_deferred_amortization_balance(property_obj.pk, 2020)
        balance_2021 = get_deferred_amortization_balance(property_obj.pk, 2021)
        assert balance_2021 > balance_2020

    def test_deferred_absorbed_with_revenue(self, property_obj, structure_asset):
        PropertyLedgerEntry.objects.create(
            property=property_obj,
            flow_type=PropertyLedgerEntry.FlowType.INCOME,
            management_category=PropertyLedgerEntry.ManagementCategory.RENT_COLLECTED,
            amount=Money(Decimal(1000000), "EUR"),
            entry_date=datetime.date(2025, 1, 1),
        )
        balance_2025 = get_deferred_amortization_balance(property_obj.pk, 2025)
        assert balance_2025 == Decimal(0)


# ─── Accounting dashboard ─────────────────────────────────────────────────────


@pytest.mark.django_db
class TestGetAccountingData:
    def test_returns_all_form_keys(self, property_obj, structure_asset):
        data = get_accounting_data([property_obj], 2025)
        assert "form_2033b" in data
        assert "form_2033a" in data
        assert "form_2033c" in data
        assert "form_2031" in data
        assert "form_2042c" in data

    def test_aggregates_multiple_properties(self, property_obj, structure_asset):
        property2 = Property.objects.create(
            name="Second Property",
            property_type=Property.APARTMENT,
            buying_value=Money(150_000, "EUR"),
            buying_date=datetime.date(2021, 1, 1),
            tax_regime=Property.TaxRegime.LMNP_REEL,
        )
        AmortizationAsset.objects.create(
            property=property2,
            label="Structure 2",
            beginning_date=datetime.date(2021, 1, 1),
            value_total=Money(100_000, "EUR"),
            duration_years=75,
        )
        data = get_accounting_data([property_obj, property2], 2025)
        assert len(data["form_2033b"]["per_prop"]) == 2

    def test_form_2042c_is_benefice_flag(self, property_obj):
        data = get_accounting_data([property_obj], 2025)
        assert "is_benefice" in data["form_2042c"]

    def test_empty_properties_list(self):
        data = get_accounting_data([], 2025)
        assert data["form_2033b"]["recettes"] == Decimal(0)
        assert data["form_2042c"]["is_benefice"] is True  # 0 is non-negative


@pytest.mark.django_db
class TestAccountingDashboardView:
    def test_redirects_unauthenticated(self, client):
        url = reverse("property:lmnp_accounting")
        response = client.get(url)
        assert response.status_code == 302

    def test_returns_200_for_authenticated(self, admin_client):
        url = reverse("property:lmnp_accounting")
        response = admin_client.get(url)
        assert response.status_code == 200

    def test_context_has_accounting(self, admin_client):
        url = reverse("property:lmnp_accounting")
        response = admin_client.get(url)
        assert "accounting" in response.context
        assert "year" in response.context
        assert "lmnp_properties" in response.context

    def test_context_has_checklist(self, admin_client):
        url = reverse("property:lmnp_accounting")
        response = admin_client.get(url)
        assert "checklist" in response.context
        checklist = response.context["checklist"]
        assert "properties" in checklist
        assert "forms" in checklist
        assert "total_issues" in checklist
        assert "overall_status" in checklist

    def test_checklist_forms_include_all_required_ids(self, admin_client):
        url = reverse("property:lmnp_accounting")
        response = admin_client.get(url)
        form_ids = {f["id"] for f in response.context["checklist"]["forms"]}
        for fid in ("2031", "2033a", "2033b", "2033c", "2033d", "suiv39c", "2042c"):
            assert fid in form_ids

    def test_year_param(self, admin_client):
        url = reverse("property:lmnp_accounting")
        response = admin_client.get(url, {"year": "2023"})
        assert response.context["year"] == 2023

    def test_template_used(self, admin_client):
        url = reverse("property:lmnp_accounting")
        response = admin_client.get(url)
        assert "property/accounting_lmnp_reel.html" in [
            t.name for t in response.templates
        ]

    def test_excludes_properties_bought_after_the_fiscal_year(
        self, admin_client, property_obj
    ):
        """A property bought in 2024 has nothing to declare for 2023."""
        later = Property.objects.create(
            name="Bought later",
            property_type=Property.APARTMENT,
            buying_value=Money(150000, "EUR"),
            buying_date=datetime.date(2024, 3, 1),
            tax_regime=Property.TaxRegime.LMNP_REEL,
        )
        url = reverse("property:lmnp_accounting")
        names = {
            p.name
            for p in admin_client.get(url, {"year": "2023"}).context["lmnp_properties"]
        }
        assert property_obj.name in names
        assert later.name not in names

    def test_excludes_properties_whose_lmnp_activity_starts_later(
        self, admin_client, property_obj
    ):
        """Owned since 2020 but under the régime réel only from 2025."""
        property_obj.lmnp_start_date = datetime.date(2025, 1, 1)
        property_obj.save()
        url = reverse("property:lmnp_accounting")
        assert (
            list(admin_client.get(url, {"year": "2023"}).context["lmnp_properties"])
            == []
        )
        assert [
            p.pk
            for p in admin_client.get(url, {"year": "2025"}).context["lmnp_properties"]
        ] == [property_obj.pk]


# ─── Initialize amortization view ────────────────────────────────────────────


@pytest.mark.django_db
class TestInitializeAmortizationView:
    _VALID_DATA = {"extra_amount": "0", "land_percentage": "15"}

    def test_post_creates_setup_and_assets(self, admin_client, property_obj):
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        assert not AmortizationSetup.objects.filter(property=property_obj).exists()
        response = admin_client.post(url, self._VALID_DATA)
        assert response.status_code == 302
        assert AmortizationSetup.objects.filter(property=property_obj).exists()
        assert AmortizationAsset.objects.filter(property=property_obj).count() == 6

    def test_post_uses_buying_value_as_total_without_extra(
        self, admin_client, property_obj
    ):
        """When extra_amount=0, setup total_value equals buying_value."""
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        admin_client.post(url, {"extra_amount": "0", "land_percentage": "15"})
        setup = AmortizationSetup.objects.get(property=property_obj)
        assert setup.total_value.amount == property_obj.buying_value.amount

    def test_post_with_extra_amount_adds_to_total(self, admin_client, property_obj):
        """extra_amount is added to buying_value for the depreciable base."""
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        admin_client.post(url, {"extra_amount": "15000", "land_percentage": "15"})
        setup = AmortizationSetup.objects.get(property=property_obj)
        assert setup.total_value.amount == property_obj.buying_value.amount + Decimal(
            15000
        )
        assert setup.land_percentage == Decimal(15)

    def test_post_with_custom_land_percentage(self, admin_client, property_obj):
        """land_percentage is stored on the setup."""
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        admin_client.post(url, {"extra_amount": "0", "land_percentage": "20"})
        setup = AmortizationSetup.objects.get(property=property_obj)
        assert setup.land_percentage == Decimal(20)

    def test_post_with_fees_and_existing_setup_updates_setup(
        self, admin_client, property_obj
    ):
        """Re-initializing with new values updates the existing setup."""
        AmortizationSetup.objects.create(
            property=property_obj,
            total_value=Money(100000, "EUR"),
            land_percentage=10,
        )
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        admin_client.post(url, {"extra_amount": "5000", "land_percentage": "15"})
        setup = AmortizationSetup.objects.get(property=property_obj)
        assert setup.total_value.amount == property_obj.buying_value.amount + Decimal(
            5000
        )

    def test_post_invalid_form_does_not_create_setup(self, admin_client, property_obj):
        """Invalid form data does not create a setup."""
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        response = admin_client.post(
            url, {"extra_amount": "not-a-number", "land_percentage": "15"}
        )
        assert response.status_code == 302
        assert not AmortizationSetup.objects.filter(property=property_obj).exists()

    def test_post_with_service_date_starts_the_components_then(
        self, admin_client, property_obj
    ):
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        admin_client.post(url, {**self._VALID_DATA, "service_date": "2021-03-01"})
        setup = AmortizationSetup.objects.get(property=property_obj)
        assert setup.service_date == datetime.date(2021, 3, 1)
        assert set(
            AmortizationAsset.objects.filter(property=property_obj).values_list(
                "beginning_date", flat=True
            )
        ) == {datetime.date(2021, 3, 1)}

    def test_post_without_land_percentage_is_refused(self, admin_client, property_obj):
        """No text sets the land share: the user has to give it."""
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        admin_client.post(url, {"extra_amount": "0", "land_percentage": ""})
        assert not AmortizationSetup.objects.filter(property=property_obj).exists()

    def test_get_redirects(self, admin_client, property_obj):
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        response = admin_client.get(url)
        assert response.status_code in (302, 405)

    def test_unauthenticated_redirects(self, client, property_obj):
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        response = client.post(url, self._VALID_DATA)
        assert response.status_code == 302

    def test_404_for_missing_property(self, admin_client):
        url = reverse("property:initialize_amortization", kwargs={"pk": 999999})
        response = admin_client.post(url, self._VALID_DATA)
        assert response.status_code == 404


# ─── Amortization asset CRUD views ───────────────────────────────────────────


@pytest.mark.django_db
class TestAmortizationAssetCrudViews:
    def test_create_get_renders_form(self, admin_client, property_obj):
        url = reverse(
            "property:new_amortization", kwargs={"property_pk": property_obj.pk}
        )
        response = admin_client.get(url)
        assert response.status_code == 200
        assert "form" in response.context

    def test_create_post_creates_asset(self, admin_client, property_obj):
        url = reverse(
            "property:new_amortization", kwargs={"property_pk": property_obj.pk}
        )
        data = {
            "label": "Agencements",
            "beginning_date": "2024-01-01",
            "value_total_0": "5000.00",
            "value_total_1": "EUR",
            "duration_years": "12",
        }
        count_before = AmortizationAsset.objects.filter(property=property_obj).count()
        response = admin_client.post(url, data)
        assert (
            AmortizationAsset.objects.filter(property=property_obj).count()
            == count_before + 1
        )
        assert response.status_code == 302

    def test_edit_get_renders_form_with_instance(
        self, admin_client, property_obj, structure_asset
    ):
        url = reverse(
            "property:edit_amortization",
            kwargs={"property_pk": property_obj.pk, "asset_pk": structure_asset.pk},
        )
        response = admin_client.get(url)
        assert response.status_code == 200
        assert response.context["form"].instance == structure_asset

    def test_edit_post_updates_asset(self, admin_client, property_obj, structure_asset):
        url = reverse(
            "property:edit_amortization",
            kwargs={"property_pk": property_obj.pk, "asset_pk": structure_asset.pk},
        )
        data = {
            "label": "Gros œuvre modifié",
            "beginning_date": "2020-01-01",
            "value_total_0": "170000.00",
            "value_total_1": "EUR",
            "duration_years": "75",
        }
        admin_client.post(url, data)
        structure_asset.refresh_from_db()
        assert structure_asset.label == "Gros œuvre modifié"

    def test_delete_post_removes_asset(
        self, admin_client, property_obj, structure_asset
    ):
        url = reverse(
            "property:delete_amortization",
            kwargs={"property_pk": property_obj.pk, "asset_pk": structure_asset.pk},
        )
        response = admin_client.post(url)
        assert response.status_code == 302
        assert not AmortizationAsset.objects.filter(pk=structure_asset.pk).exists()

    def test_delete_404_wrong_property(
        self, admin_client, property_obj, structure_asset
    ):
        other_property = Property.objects.create(
            name="Other",
            property_type=Property.APARTMENT,
            buying_value=Money(100000, "EUR"),
            buying_date=datetime.date(2021, 1, 1),
        )
        url = reverse(
            "property:delete_amortization",
            kwargs={"property_pk": other_property.pk, "asset_pk": structure_asset.pk},
        )
        response = admin_client.post(url)
        assert response.status_code == 404

    def test_unauthenticated_create_redirects(self, client, property_obj):
        url = reverse(
            "property:new_amortization", kwargs={"property_pk": property_obj.pk}
        )
        response = client.get(url)
        assert response.status_code == 302

    def test_create_post_invalid_form_rerenders(self, admin_client, property_obj):
        """POST with invalid data should re-render the form, not create asset."""
        url = reverse(
            "property:new_amortization", kwargs={"property_pk": property_obj.pk}
        )
        response = admin_client.post(url, {})  # empty/invalid form
        assert response.status_code == 200
        assert "form" in response.context

    def test_edit_post_invalid_form_rerenders(
        self, admin_client, property_obj, structure_asset
    ):
        """POST with invalid data should re-render the form without saving."""
        url = reverse(
            "property:edit_amortization",
            kwargs={"property_pk": property_obj.pk, "asset_pk": structure_asset.pk},
        )
        response = admin_client.post(url, {})  # empty/invalid form
        assert response.status_code == 200
        assert "form" in response.context

    def test_delete_get_redirects_without_deleting(
        self, admin_client, property_obj, structure_asset
    ):
        """GET on delete endpoint should redirect without deleting."""
        url = reverse(
            "property:delete_amortization",
            kwargs={"property_pk": property_obj.pk, "asset_pk": structure_asset.pk},
        )
        response = admin_client.get(url)
        assert response.status_code == 302
        assert AmortizationAsset.objects.filter(pk=structure_asset.pk).exists()

    def test_create_post_with_cerfa_category(self, admin_client, property_obj):
        """Creating an asset with cerfa_category stores the value correctly."""
        url = reverse(
            "property:new_amortization", kwargs={"property_pk": property_obj.pk}
        )
        data = {
            "label": "Toiture",
            "cerfa_category": "constructions",
            "beginning_date": "2024-01-01",
            "value_total_0": "15000.00",
            "value_total_1": "EUR",
            "duration_years": "25",
        }
        admin_client.post(url, data)
        asset = AmortizationAsset.objects.filter(
            property=property_obj, label="Toiture"
        ).first()
        assert asset is not None
        assert asset.cerfa_category == "constructions"

    def test_create_post_cerfa_category_defaults_empty(
        self, admin_client, property_obj
    ):
        """Creating an asset without cerfa_category leaves it blank (field is optional)."""
        url = reverse(
            "property:new_amortization", kwargs={"property_pk": property_obj.pk}
        )
        data = {
            "label": "Mobilier divers",
            "beginning_date": "2024-01-01",
            "value_total_0": "3000.00",
            "value_total_1": "EUR",
            "duration_years": "10",
        }
        admin_client.post(url, data)
        asset = AmortizationAsset.objects.filter(
            property=property_obj, label="Mobilier divers"
        ).first()
        assert asset is not None
        assert asset.cerfa_category == ""

    def test_edit_post_updates_cerfa_category(
        self, admin_client, property_obj, structure_asset
    ):
        """Editing an asset can change its cerfa_category."""
        url = reverse(
            "property:edit_amortization",
            kwargs={"property_pk": property_obj.pk, "asset_pk": structure_asset.pk},
        )
        data = {
            "label": structure_asset.label,
            "cerfa_category": "installations",
            "beginning_date": structure_asset.beginning_date.strftime("%Y-%m-%d"),
            "value_total_0": str(structure_asset.value_total.amount),
            "value_total_1": str(structure_asset.value_total.currency),
            "duration_years": str(structure_asset.duration_years),
        }
        admin_client.post(url, data)
        structure_asset.refresh_from_db()
        assert structure_asset.cerfa_category == "installations"

    def test_cerfa_category_in_form_fields(self, admin_client, property_obj):
        """The edit/create form must expose the cerfa_category field."""
        from property.forms import AmortizationAssetForm

        form = AmortizationAssetForm()
        assert "cerfa_category" in form.fields

    def test_initialize_post_when_setup_exists(self, admin_client, property_obj):
        """POST when AmortizationSetup already exists should reinitialize components."""
        from property.models import AmortizationSetup

        AmortizationSetup.objects.create(
            property=property_obj,
            total_value=Money(200000, "EUR"),
            land_percentage=Decimal("15.00"),
        )
        url = reverse(
            "property:initialize_amortization", kwargs={"pk": property_obj.pk}
        )
        response = admin_client.post(
            url, {"extra_amount": "0", "land_percentage": "15"}
        )
        assert response.status_code == 302
        assert AmortizationAsset.objects.filter(property=property_obj).count() == 6


# ─── get_amortization_context via detail view ─────────────────────────────────


@pytest.mark.django_db
class TestGetAmortizationContextViaDetailView:
    """Cover get_amortization_context and get_amortization_schedule via the amortization panel."""

    def test_detail_view_with_lmnp_reel_no_assets(self, admin_client, property_obj):
        """Amortization panel for LMNP_REEL property without assets calls get_amortization_context."""
        url = reverse("property:panel_amortization", kwargs={"pk": property_obj.pk})
        response = admin_client.get(url)
        assert response.status_code == 200
        assert response.context["has_assets"] is False
        assert response.context["amortization_table"] == []
        assert response.context["amortization_end_year"] is None

    def test_detail_view_with_lmnp_reel_with_assets(
        self, admin_client, property_obj, structure_asset
    ):
        """Amortization panel with assets populates the schedule context."""
        url = reverse("property:panel_amortization", kwargs={"pk": property_obj.pk})
        response = admin_client.get(url)
        assert response.status_code == 200
        assert len(response.context["amortization_table"]) == 1
        assert response.context["amortization_end_year"] == 2094
        assert response.context["amortization_total_base"] == Decimal(170000)

    def test_detail_view_with_amortization_setup_no_setup_raises_does_not_exist(
        self, admin_client, property_obj
    ):
        """No AmortizationSetup → amortization_setup context is None."""
        url = reverse("property:panel_amortization", kwargs={"pk": property_obj.pk})
        response = admin_client.get(url)
        assert response.status_code == 200
        assert response.context["amortization_setup"] is None

    def test_detail_view_context_includes_init_form(self, admin_client, property_obj):
        """Amortization panel context includes amortization_init_form."""
        url = reverse("property:panel_amortization", kwargs={"pk": property_obj.pk})
        response = admin_client.get(url)
        assert response.status_code == 200
        assert "amortization_init_form" in response.context

    def test_detail_view_context_init_form_default_extra_amount_from_fees(
        self, admin_client
    ):
        """Init form extra_amount defaults to sum of notary+agency+other fees."""
        prop = Property.objects.create(
            name="Property with fees",
            property_type=Property.APARTMENT,
            buying_value=Money(200000, "EUR"),
            buying_date=datetime.date(2020, 1, 1),
            tax_regime=Property.TaxRegime.LMNP_REEL,
            notary_fees=Money(14000, "EUR"),
            agency_fees=Money(5000, "EUR"),
            other_fees=Money(1000, "EUR"),
        )
        url = reverse("property:panel_amortization", kwargs={"pk": prop.pk})
        response = admin_client.get(url)
        assert response.status_code == 200
        assert response.context["acquisition_fees_total"] == Decimal(20000)
        assert len(response.context["acquisition_fees_breakdown"]) == 3

    def test_detail_view_context_no_fees_shows_zero(self, admin_client, property_obj):
        """When property has no fees, acquisition_fees_total is 0."""
        url = reverse("property:panel_amortization", kwargs={"pk": property_obj.pk})
        response = admin_client.get(url)
        assert response.status_code == 200
        assert response.context["acquisition_fees_total"] == Decimal(0)
        assert response.context["acquisition_fees_breakdown"] == {}


# ─── accounting_lmnp_reel with invalid year param ────────────────────────────


@pytest.mark.django_db
class TestAccountingDashboardInvalidYear:
    def test_invalid_year_falls_back_to_current(self, admin_client):
        import datetime

        url = reverse("property:lmnp_accounting")
        response = admin_client.get(url, {"year": "notanumber"})
        assert response.status_code == 200
        assert response.context["year"] == datetime.date.today().year - 1


# ─── Terrain (non-depreciable) assets ────────────────────────────────────────


@pytest.fixture
def terrain_asset(property_obj):
    """Land (terrain) asset: no duration, not depreciable."""
    return AmortizationAsset.objects.create(
        property=property_obj,
        label="Terrain",
        cerfa_category=AmortizationAsset.CerfaCategory.TERRAINS,
        beginning_date=datetime.date(2020, 1, 1),
        value_total=Money(30_000, "EUR"),
        duration_years=None,
    )


@pytest.mark.django_db
class TestTerrainAsset:
    def test_is_not_depreciable(self, terrain_asset):
        assert terrain_asset.is_depreciable is False

    def test_depreciable_asset_is_depreciable(self, structure_asset):
        assert structure_asset.is_depreciable is True

    def test_annual_amortization_zero_for_terrain(self, terrain_asset):
        assert terrain_asset.get_annual_amortization(2020) == Decimal(0)
        assert terrain_asset.get_annual_amortization(2025) == Decimal(0)

    def test_cumulative_amortization_zero_for_terrain(self, terrain_asset):
        assert terrain_asset.cumulative_amortization(2025) == Decimal(0)

    def test_schedule_excludes_terrain_from_chart_series(
        self, property_obj, structure_asset, terrain_asset
    ):
        """Terrain assets must not appear in asset_series (chart data)."""
        schedule = get_amortization_schedule(property_obj.pk)
        series_labels = [s["label"] for s in schedule["asset_series"]]
        assert "Terrain" not in series_labels
        assert "Gros œuvre" in series_labels

    def test_schedule_total_base_excludes_terrain(
        self, property_obj, structure_asset, terrain_asset
    ):
        """total_depreciable_base must not include the terrain value."""
        schedule = get_amortization_schedule(property_obj.pk)
        assert schedule["total_depreciable_base"] == structure_asset.value_total.amount

    def test_schedule_only_terrain_returns_empty_rows(
        self, property_obj, terrain_asset
    ):
        """When only terrain assets exist, schedule rows should be empty."""
        schedule = get_amortization_schedule(property_obj.pk)
        assert schedule["rows"] == []
        assert schedule["asset_series"] == []
        assert schedule["total_depreciable_base"] == Decimal(0)

    def test_table_row_has_is_depreciable_false(self, property_obj, terrain_asset):
        table = get_amortization_table(property_obj.pk, 2025)
        assert len(table) == 1
        assert table[0]["is_depreciable"] is False
        assert table[0]["annual_dotation"] == Decimal(0)
        assert table[0]["pct_amortized"] == Decimal(0)

    def test_terrain_without_duration_saves(self, property_obj):
        """Terrain asset can be created without duration_years."""
        asset = AmortizationAsset.objects.create(
            property=property_obj,
            label="Terrain test",
            cerfa_category=AmortizationAsset.CerfaCategory.TERRAINS,
            beginning_date=datetime.date(2022, 6, 1),
            value_total=Money(20_000, "EUR"),
            duration_years=None,
        )
        assert asset.pk is not None
        assert asset.duration_years is None

    def test_form_valid_terrain_without_duration(self, property_obj):
        """Form is valid for terrain category even without duration_years."""
        from property.forms import AmortizationAssetForm

        form = AmortizationAssetForm(
            data={
                "label": "Terrain",
                "cerfa_category": "terrains",
                "beginning_date": "2024-01-01",
                "value_total_0": "30000.00",
                "value_total_1": "EUR",
                "duration_years": "",
            },
            property_obj=property_obj,
        )
        assert form.is_valid(), form.errors

    def test_form_invalid_depreciable_without_duration(self, property_obj):
        """Form is invalid for non-terrain category when duration_years is missing."""
        from property.forms import AmortizationAssetForm

        form = AmortizationAssetForm(
            data={
                "label": "Toiture",
                "cerfa_category": "constructions",
                "beginning_date": "2024-01-01",
                "value_total_0": "15000.00",
                "value_total_1": "EUR",
                "duration_years": "",
            },
            property_obj=property_obj,
        )
        assert not form.is_valid()
        assert "duration_years" in form.errors

    def test_create_terrain_via_view(self, admin_client, property_obj):
        """POST to create view with terrain category and no duration succeeds."""
        url = reverse(
            "property:new_amortization", kwargs={"property_pk": property_obj.pk}
        )
        data = {
            "label": "Terrain",
            "cerfa_category": "terrains",
            "beginning_date": "2024-01-01",
            "value_total_0": "30000.00",
            "value_total_1": "EUR",
            "duration_years": "",
        }
        response = admin_client.post(url, data)
        assert response.status_code == 302
        asset = AmortizationAsset.objects.filter(
            property=property_obj, label="Terrain"
        ).first()
        assert asset is not None
        assert asset.duration_years is None
        assert asset.cerfa_category == "terrains"


# ─── Date of entry into service ───────────────────────────────────────────────


@pytest.mark.django_db
class TestServiceDate:
    def test_components_start_with_the_activity_without_service_date(
        self, property_obj
    ):
        property_obj.lmnp_start_date = datetime.date(2020, 6, 1)
        setup = AmortizationSetup(property=property_obj, total_value=Money(1, "EUR"))
        assert setup.components_start_date == datetime.date(2020, 6, 1)

    def test_a_later_service_date_wins(self, property_obj):
        setup = AmortizationSetup(
            property=property_obj,
            total_value=Money(1, "EUR"),
            service_date=datetime.date(2021, 2, 1),
        )
        assert setup.components_start_date == datetime.date(2021, 2, 1)

    def test_an_earlier_service_date_is_ignored(self, property_obj):
        setup = AmortizationSetup(
            property=property_obj,
            total_value=Money(1, "EUR"),
            service_date=datetime.date(2019, 1, 1),
        )
        assert setup.components_start_date == property_obj.buying_date

    def test_components_enter_the_balance_sheet_before_their_service(
        self, property_obj
    ):
        """Bought in 2020, rented from 2021: on the 2020 balance sheet, not
        depreciated before 2021."""
        AmortizationSetup.initialize(
            property_obj, service_date=datetime.date(2021, 3, 1)
        )
        rows = get_immobilisation_movements(property_obj.pk, 2020)["rows"]
        assert sum(row["acquisitions"] for row in rows) == Decimal(200000)
        assert sum(row["dotation"] for row in rows) == 0
        assert get_bilan_data(property_obj.pk, 2020)["immobilisations_brutes"] == (
            Decimal(200000)
        )
        rows = get_immobilisation_movements(property_obj.pk, 2021)["rows"]
        assert sum(row["value_start"] for row in rows) == Decimal(200000)
        assert sum(row["acquisitions"] for row in rows) == 0
        assert sum(row["dotation"] for row in rows) > 0

    def test_an_asset_bought_after_the_year_is_not_declared(self, property_obj):
        AmortizationAsset.objects.create(
            property=property_obj,
            label="Cuisine",
            beginning_date=datetime.date(2022, 5, 1),
            value_total=Money(8000, "EUR"),
            duration_years=10,
        )
        assert get_immobilisation_movements(property_obj.pk, 2021)["rows"] == []
        assert get_bilan_data(property_obj.pk, 2021)["immobilisations_brutes"] == 0
        assert (
            get_amortization_table(property_obj.pk, 2021, on_balance_sheet=True) == []
        )
        assert len(get_amortization_table(property_obj.pk, 2021)) == 1


def _with_fees(name: str, **kwargs) -> Property:
    return Property.objects.create(
        name=name,
        property_type=Property.APARTMENT,
        buying_value=Money(100000, "EUR"),
        buying_date=datetime.date(2024, 11, 6),
        lmnp_start_date=datetime.date(2025, 1, 1),
        tax_regime=Property.TaxRegime.LMNP_REEL,
        **{
            "notary_fees": Money(7000, "EUR"),
            "agency_fees": Money(3000, "EUR"),
            **kwargs,
        },
    )


@pytest.mark.django_db
class TestAcquisitionFeesRule:
    @pytest.fixture(autouse=True)
    def _no_other_setup(self):
        """The option is read from every LMNP setup: start from none, even
        with the demo data of tests/."""
        AmortizationSetup.objects.all().delete()

    def test_fees_bought_before_the_activity_can_be_capitalised(self, admin_client):
        prop = _with_fees("Bought before")
        url = reverse("property:initialize_amortization", kwargs={"pk": prop.pk})
        admin_client.post(url, {"extra_amount": "10000", "land_percentage": "15"})
        assert AmortizationSetup.objects.get(property=prop).capitalizes_fees

    def test_one_option_for_the_whole_activity(self, admin_client):
        first = _with_fees("First")
        AmortizationSetup.initialize(first, extra_amount=Decimal(10000))
        second = _with_fees("Second")
        assert AmortizationSetup.activity_capitalizes_fees(exclude=second) is True
        url = reverse("property:initialize_amortization", kwargs={"pk": second.pk})
        response = admin_client.post(
            url, {"extra_amount": "0", "land_percentage": "15"}, follow=True
        )
        assert not AmortizationSetup.objects.filter(property=second).exists()
        assert "covers the whole activity" in str(
            next(iter(response.context["messages"]))
        )
        panel = reverse("property:panel_amortization", kwargs={"pk": second.pk})
        context = admin_client.get(panel).context
        assert context["acquisition_fees_option"] is True
        assert context["amortization_init_form"].initial["extra_amount"] == 10000

    def test_an_expensing_activity_defaults_to_zero(self, admin_client):
        first = _with_fees("First")
        AmortizationSetup.initialize(first)
        second = _with_fees("Second")
        panel = reverse("property:panel_amortization", kwargs={"pk": second.pk})
        context = admin_client.get(panel).context
        assert context["acquisition_fees_option"] is False
        assert context["amortization_init_form"].initial["extra_amount"] == 0

    def test_disagreeing_properties_give_no_option(self):
        AmortizationSetup.initialize(_with_fees("A"), extra_amount=Decimal(10000))
        AmortizationSetup.initialize(_with_fees("B"))
        AmortizationSetup.initialize(
            _with_fees("No fees", notary_fees=None, agency_fees=None)
        )
        assert AmortizationSetup.activity_capitalizes_fees() is None

    def test_a_property_set_up_keeps_its_option(self, admin_client):
        AmortizationSetup.initialize(_with_fees("Expensed"))
        capitalised = _with_fees("Capitalised")
        AmortizationSetup.initialize(capitalised, extra_amount=Decimal(10000))
        url = reverse("property:initialize_amortization", kwargs={"pk": capitalised.pk})
        admin_client.post(url, {"extra_amount": "10000", "land_percentage": "10"})
        setup = AmortizationSetup.objects.get(property=capitalised)
        assert setup.land_percentage == 10
        assert setup.capitalizes_fees

    def test_record_leaves_the_components(self):
        prop = _with_fees("By hand")
        AmortizationSetup.initialize(prop)
        before = list(
            AmortizationAsset.objects.filter(property=prop).values_list(
                "pk", "value_total"
            )
        )
        AmortizationSetup.record(prop, extra_amount=Decimal(10000))
        assert AmortizationSetup.objects.get(property=prop).capitalizes_fees
        assert (
            list(
                AmortizationAsset.objects.filter(property=prop).values_list(
                    "pk", "value_total"
                )
            )
            == before
        )

    def test_the_checklist_flags_disagreeing_options(self):
        from property.services.tax_lmnp import get_lmnp_notices

        capitalised = _with_fees("Capitalised")
        AmortizationSetup.initialize(capitalised, extra_amount=Decimal(10000))
        expensed = _with_fees("Expensed")
        AmortizationSetup.initialize(expensed)
        notices = {n["id"]: n for n in get_lmnp_notices([capitalised, expensed], 2025)}
        assert "Capitalised" in str(notices["fee_option"]["message"])
        assert "fee_option" not in {
            n["id"] for n in get_lmnp_notices([capitalised], 2025)
        }

    def test_expensed_fees_are_deducted_in_the_first_year(self):
        from property.services.tax_lmnp import get_category_totals_for_year

        prop = _with_fees("Expensed")
        AmortizationSetup.initialize(prop)
        assert get_category_totals_for_year(prop.pk, 2025)["acquisition_fees"] == (
            Decimal(10000)
        )
        assert "acquisition_fees" not in get_category_totals_for_year(prop.pk, 2026)

    def test_capitalised_fees_are_not_expensed(self):
        from property.services.tax_lmnp import get_category_totals_for_year

        prop = _with_fees("Capitalised")
        AmortizationSetup.initialize(prop, extra_amount=Decimal(10000))
        assert "acquisition_fees" not in get_category_totals_for_year(prop.pk, 2025)

    def test_the_ledger_and_a_frozen_year_come_first(self):
        from property.services.tax_lmnp import get_category_totals_for_year

        prop = _with_fees("Ledger")
        AmortizationSetup.initialize(prop)
        PropertyLedgerEntry.objects.create(
            property=prop,
            flow_type=PropertyLedgerEntry.FlowType.EXPENSE,
            management_category="acquisition_fees",
            amount=Money(9500, "EUR"),
            entry_date=datetime.date(2025, 1, 15),
        )
        assert get_category_totals_for_year(prop.pk, 2025)["acquisition_fees"] == (
            Decimal(9500)
        )
        frozen = _with_fees("Frozen")
        AmortizationSetup.initialize(frozen)
        LmnpDeclarationSnapshot.objects.create(
            fiscal_year=2025, rules_version="2026", data={}
        ).properties.add(frozen)
        assert "acquisition_fees" not in get_category_totals_for_year(frozen.pk, 2025)

    def test_panel_shows_the_setup(self, admin_client, property_obj):
        AmortizationSetup.initialize(
            property_obj, service_date=datetime.date(2021, 3, 1)
        )
        url = reverse("property:panel_amortization", kwargs={"pk": property_obj.pk})
        content = admin_client.get(url).content.decode()
        assert "200000 €" in content


@pytest.mark.django_db
class TestCapitalisedEntryForm:
    def test_a_capitalised_expense_stays_a_works_expense(self, property_obj):
        from property.forms import PropertyLedgerEntryEditForm

        entry = PropertyLedgerEntry.objects.create(
            property=property_obj,
            flow_type=PropertyLedgerEntry.FlowType.EXPENSE,
            management_category="works",
            amount=Money(1200, "EUR"),
            entry_date=datetime.date(2025, 3, 10),
        )
        asset = AmortizationAsset.objects.create(
            property=property_obj,
            label="Cuisine",
            beginning_date=datetime.date(2025, 3, 10),
            value_total=Money(1200, "EUR"),
            duration_years=10,
        )
        asset.source_transactions.add(entry)
        data = {
            "flow_type": "expense",
            "amount_0": "1200",
            "amount_1": "EUR",
            "entry_date": "2025-03-10",
            "management_category": "insurance",
            "recurrence_type": "none",
        }
        form = PropertyLedgerEntryEditForm(
            data, instance=entry, property_obj=property_obj
        )
        assert not form.is_valid()
        assert "capitalised" in str(form.errors)
        form = PropertyLedgerEntryEditForm(
            {**data, "management_category": "maintenance"},
            instance=entry,
            property_obj=property_obj,
        )
        assert form.is_valid(), form.errors
