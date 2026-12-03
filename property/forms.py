"""Forms for property management actions."""

import datetime
from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _
from moneyed import Money

from base.forms import (
    MoneyInputGroupMixin,
    OwnersFormMixin,
    date_field,
    recurrence_end_field,
)
from base.widgets import SuggestionsTextInput
from finance.forms import INSTITUTION_SOURCES
from property.models import (
    SCPI,
    AmortizationAsset,
    AmortizationSetup,
    Lease,
    LeaseParty,
    ManagementMandate,
    Property,
    PropertyLedgerEntry,
    PropertyLedgerEntryException,
    PropertyLoan,
    PropertyValue,
    SCPIBareOwnershipTheoreticalValue,
    SCPIDividend,
    SCPIInvestment,
    SCPISharePrice,
)
from property.utils import calculate_monthly_payment, due_date

# ─── Property value ──────────────────────────────────────────────────────────


class PropertyValueQuickCreateForm(MoneyInputGroupMixin, forms.ModelForm):
    """Quick create form for property value updates."""

    class Meta:
        model = PropertyValue
        fields = ["value", "valuation_date", "source"]
        widgets = {
            "valuation_date": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "source": forms.HiddenInput(),
        }


# ─── Ledger entries (unified income + expense) ────────────────────────────────

#: Expense categories that can be capitalised as an immobilisation (LMNP).
CAPITALIZABLE_CATEGORIES = ("works", "maintenance")


class PropertyLedgerEntryBaseForm(MoneyInputGroupMixin, forms.ModelForm):
    """Shared base for ledger entry create/edit forms."""

    entry_date = date_field(with_class=True)
    recurrence_end_date = recurrence_end_field(with_class=True)
    reference_period = forms.DateField(
        required=False,
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
        ),
        input_formats=["%Y-%m-%d"],
        label=_("Reference period"),
    )

    class Meta:
        model = PropertyLedgerEntry
        fields = [
            "flow_type",
            "amount",
            "entry_date",
            "reference_period",
            "management_category",
            "third_party",
            "lease",
            "description",
            "recurrence_type",
            "recurrence_end_date",
            "is_recoverable",
            "notes",
        ]
        widgets = {
            "flow_type": forms.Select(attrs={"class": "form-select"}),
            "management_category": forms.Select(attrs={"class": "form-select"}),
            "recurrence_type": forms.Select(attrs={"class": "form-select"}),
            "description": forms.TextInput(attrs={"class": "form-control"}),
            "third_party": SuggestionsTextInput(
                [(PropertyLedgerEntry, "third_party")], attrs={"class": "form-control"}
            ),
            "lease": forms.Select(attrs={"class": "form-select"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, property_obj=None, **kwargs):
        super().__init__(*args, **kwargs)
        lease_field = self.fields["lease"]
        assert isinstance(lease_field, forms.ModelChoiceField)
        if property_obj is not None:
            lease_field.queryset = Lease.objects.filter(property=property_obj)
        else:
            lease_field.queryset = Lease.objects.none()
        lease_field.required = False

    def clean(self):
        cleaned_data = super().clean() or {}
        entry = self.instance
        if (
            entry.pk
            and entry.capitalized_as.exists()
            and not (
                cleaned_data.get("flow_type") == PropertyLedgerEntry.FlowType.EXPENSE
                and cleaned_data.get("management_category") in CAPITALIZABLE_CATEGORIES
                and cleaned_data.get("recurrence_type")
                == PropertyLedgerEntry.RecurrenceType.NONE
            )
        ):
            raise forms.ValidationError(
                _(
                    "This expense is capitalised as an immobilisation: it must stay "
                    "a non-recurring works or maintenance expense. Unlink it from "
                    "the immobilisation first."
                )
            )
        return cleaned_data


class PropertyLedgerEntryQuickCreateForm(PropertyLedgerEntryBaseForm):
    """Quick create form for ledger entries (modal on detail view)."""


class PropertyLedgerEntryEditForm(PropertyLedgerEntryBaseForm):
    """Full edit form for ledger entries."""


class PropertyLedgerEntryOccurrenceForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for overriding a single occurrence of a recurring ledger entry."""

    class Meta:
        model = PropertyLedgerEntryException
        fields = ["amount_override", "description_override", "notes_override"]
        widgets = {
            "description_override": forms.TextInput(attrs={"class": "form-control"}),
            "notes_override": forms.Textarea(
                attrs={"class": "form-control", "rows": 2}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["amount_override"].required = False
        self.fields["description_override"].required = False
        self.fields["notes_override"].required = False


# ─── Property ─────────────────────────────────────────────────────────────────


class PropertyEditForm(MoneyInputGroupMixin, OwnersFormMixin, forms.ModelForm):
    """Form for editing property details."""

    class Meta:
        model = Property
        fields = [
            "property_type",
            "name",
            "street_number",
            "street_name",
            "additional_address",
            "postal_code",
            "city",
            "country",
            "latitude",
            "longitude",
            "insee_code",
            "cadastral_section",
            "cadastral_parcel_number",
            "is_active",
            "tax_regime",
            "lmnp_start_date",
            "floor_area",
            "total_surface",
            "number_of_rooms",
            "dpe_rating",
            "dpe_date",
            "construction_year",
            "is_tight_zone",
            "landlord_name",
            "landlord_address",
            "buying_value",
            "notary_fees",
            "agency_fees",
            "other_fees",
            "credit_fees",
            "voting_tantiemes",
            "voting_tantiemes_total",
            "charges_tantiemes",
            "charges_tantiemes_total",
            "buying_date",
            "selling_date",
            "selling_value",
        ]
        widgets = {
            "buying_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "selling_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "lmnp_start_date": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "dpe_rating": forms.Select(attrs={"class": "form-select"}),
            "dpe_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "landlord_address": forms.Textarea(attrs={"rows": 2}),
            "street_number": forms.TextInput(attrs={"class": "form-control"}),
            "street_name": forms.TextInput(attrs={"class": "form-control"}),
            "additional_address": forms.TextInput(attrs={"class": "form-control"}),
            "postal_code": forms.TextInput(attrs={"class": "form-control"}),
            "city": forms.TextInput(attrs={"class": "form-control"}),
            "country": forms.TextInput(attrs={"class": "form-control"}),
            "latitude": forms.HiddenInput(),
            "longitude": forms.HiddenInput(),
            "insee_code": forms.TextInput(attrs={"class": "form-control"}),
            "cadastral_section": forms.TextInput(attrs={"class": "form-control"}),
            "cadastral_parcel_number": forms.TextInput(attrs={"class": "form-control"}),
        }


class PropertyLoanForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for editing property loan details.

    monthly_payment and insurance are computed automatically from original_amount,
    interest_rate, insurance_rate and duration_months.
    """

    duration_months = forms.IntegerField(
        min_value=1,
        max_value=600,
        required=True,
        label=_("Duration (months)"),
        help_text=_("e.g. 240 for 20 years"),
        widget=forms.NumberInput(attrs={"placeholder": "240", "class": "form-control"}),
    )

    class Meta:
        model = PropertyLoan
        fields = [
            "name",
            "lender",
            "bank_reference",
            "start_date",
            "first_payment_date",
            "duration_months",
            "original_amount",
            "interest_rate",
            "insurance_rate",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "lender": SuggestionsTextInput(
                INSTITUTION_SOURCES, attrs={"class": "form-control"}
            ),
            "bank_reference": forms.TextInput(attrs={"class": "form-control"}),
            "start_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
            "first_payment_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
            "interest_rate": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01"}
            ),
            "insurance_rate": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # interest_rate and insurance_rate are optional (default to 0)
        self.fields["interest_rate"].required = False
        self.fields["insurance_rate"].required = False
        # Add form-control to the MoneyField amount sub-widget
        original_amount = self.fields.get("original_amount")
        if original_amount and hasattr(original_amount.widget, "widgets"):
            amount_widget = original_amount.widget.widgets[0]
            existing_class = amount_widget.attrs.get("class", "")
            if "form-control" not in existing_class:
                amount_widget.attrs["class"] = f"{existing_class} form-control".strip()
        # Pre-fill duration_months from existing instance
        if self.instance and self.instance.pk:
            duration = self.instance.get_duration_months()
            if duration:
                self.fields["duration_months"].initial = duration

    #: Fields the monthly payment is computed from.
    PAYMENT_FIELDS = ("original_amount", "interest_rate", "duration_months")
    #: Fields the monthly insurance is computed from.
    INSURANCE_FIELDS = ("original_amount", "insurance_rate")

    def _computed_from_changed(self, fields: tuple[str, ...]) -> bool:
        """Whether a new loan is created or one of *fields* was edited.

        An unchanged loan keeps its stored amounts, which may have been set
        by hand (e.g. in the admin) to match the bank's offer.
        """
        return self.instance.pk is None or any(
            name in self.changed_data for name in fields
        )

    def clean(self):
        cleaned_data = super().clean() or {}
        # An empty rate means no interest or no insurance (both columns are
        # NOT NULL, so None cannot be saved).
        for rate in ("interest_rate", "insurance_rate"):
            if rate in cleaned_data and cleaned_data[rate] is None:
                cleaned_data[rate] = Decimal(0)
        start_date = cleaned_data.get("start_date")
        first_payment_date = cleaned_data.get("first_payment_date")
        duration_months = cleaned_data.get("duration_months")
        original_amount = cleaned_data.get("original_amount")
        interest_rate = cleaned_data.get("interest_rate")
        insurance_rate = cleaned_data.get("insurance_rate")

        if start_date and first_payment_date and first_payment_date <= start_date:
            self.add_error(
                "first_payment_date",
                _("The first payment date must be after the start date."),
            )

        if start_date and duration_months:
            # The end date is the date of the last installment.
            cleaned_data["end_date"] = due_date(
                start_date, first_payment_date, duration_months - 1
            )

        if original_amount and interest_rate is not None and duration_months:
            monthly_pi, monthly_ins, _total = calculate_monthly_payment(
                original_amount=original_amount.amount,
                annual_interest_rate=interest_rate,
                annual_insurance_rate=insurance_rate or Decimal(0),
                duration_months=duration_months,
            )
            currency = str(original_amount.currency)
            if (
                self._computed_from_changed(self.PAYMENT_FIELDS)
                or self.instance.monthly_payment is None
            ):
                cleaned_data["monthly_payment"] = Money(monthly_pi, currency)
            if self._computed_from_changed(self.INSURANCE_FIELDS):
                cleaned_data["insurance"] = (
                    Money(monthly_ins, currency) if insurance_rate else None
                )

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        # Apply computed end_date and monthly_payment from clean()
        if "end_date" in self.cleaned_data:
            instance.end_date = self.cleaned_data["end_date"]
        if "monthly_payment" in self.cleaned_data:
            instance.monthly_payment = self.cleaned_data["monthly_payment"]
        if "insurance" in self.cleaned_data:
            instance.insurance = self.cleaned_data["insurance"]
        if commit:
            instance.save()
        return instance


class PropertyLoanAmortizationImportForm(forms.Form):
    """Form for uploading a bank amortization table CSV."""

    csv_file = forms.FileField(
        label=_("CSV file"),
        help_text=_("Columns: date, capital, interets, capital_restant"),
        widget=forms.FileInput(attrs={"class": "form-control", "accept": ".csv,.txt"}),
    )


# ─── Lease ────────────────────────────────────────────────────────────────────


class LeaseForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for creating and editing a lease."""

    class Meta:
        model = Lease
        fields = [
            "lease_type",
            "status",
            "start_date",
            "end_date",
            "notice_date",
            "signed_date",
            "duration_months",
            "rent_amount",
            "charges_amount",
            "charges_mode",
            "deposit_amount",
            "periodicity",
            "payment_day",
            "irl_reference_quarter",
            "irl_reference_value",
            "last_rent_revision_date",
            "send_rent_calls",
            "send_receipts",
            "notes",
        ]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notice_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "signed_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "lease_type": forms.Select(attrs={"class": "form-select"}),
            "charges_mode": forms.Select(attrs={"class": "form-select"}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "periodicity": forms.Select(attrs={"class": "form-select"}),
            "irl_reference_quarter": forms.Select(attrs={"class": "form-select"}),
            "irl_reference_value": forms.NumberInput(attrs={"step": "0.01"}),
            "last_rent_revision_date": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }


class FirstTenantForm(forms.ModelForm):
    """Tenant entered with a new lease; the others are added on the lease page."""

    class Meta:
        model = LeaseParty
        fields = ["first_name", "last_name", "email", "phone"]


class LeasePartyForm(forms.ModelForm):
    """Form for a tenant or a guarantor of a lease."""

    class Meta:
        model = LeaseParty
        fields = [
            "role",
            "first_name",
            "last_name",
            "email",
            "phone",
            "birth_date",
            "birth_place",
            "address",
            "guarantee_type",
        ]
        widgets = {
            "birth_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "address": forms.Textarea(attrs={"rows": 2}),
        }
        help_texts = {
            "guarantee_type": _(
                "For a guarantor only. Visale is added as a guarantor, without a name."
            )
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Required except for a Visale guarantor, checked in clean().
        self.fields["last_name"].required = False

    def clean(self):
        cleaned = super().clean() or {}
        guarantee = cleaned.get("guarantee_type")
        if cleaned.get("role") == LeaseParty.Role.TENANT:
            if guarantee:
                # Dropping it silently looked like a lost choice.
                self.add_error(
                    "guarantee_type",
                    _(
                        "A guarantee belongs to a guarantor: add a guarantor with "
                        "this guarantee (Visale needs no name)."
                    ),
                )
        elif not guarantee:
            self.add_error(
                "guarantee_type", _("Choose the kind of guarantee of the guarantor.")
            )
        if not cleaned.get("last_name") and "last_name" not in self.errors:
            if guarantee == LeaseParty.GuaranteeType.VISALE and not cleaned.get(
                "first_name"
            ):
                # Visale is an organisation (Action Logement), not a person.
                cleaned["last_name"] = "Visale"
            else:
                self.add_error(
                    "last_name", forms.Field.default_error_messages["required"]
                )
        return cleaned


# ─── Management ───────────────────────────────────────────────────────────────


class ManagementMandateForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for creating and editing a management mandate."""

    class Meta:
        model = ManagementMandate
        fields = [
            "manager_name",
            "manager_address",
            "manager_phone",
            "manager_email",
            "start_date",
            "end_date",
            "fee_type",
            "fee_percentage",
            "fixed_fee",
            "notes",
        ]
        widgets = {
            "manager_name": SuggestionsTextInput([(ManagementMandate, "manager_name")]),
            "manager_address": forms.Textarea(attrs={"rows": 2}),
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fee_type": forms.Select(attrs={"class": "form-select"}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }


class AmortizationAssetForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for creating and editing an amortizable asset / immobilisation (LMNP)."""

    class Meta:
        model = AmortizationAsset
        fields = [
            "label",
            "cerfa_category",
            "beginning_date",
            "value_total",
            "duration_years",
            "source_transactions",
            "notes",
        ]
        widgets = {
            "label": forms.TextInput(attrs={"class": "form-control"}),
            "cerfa_category": forms.Select(attrs={"class": "form-select"}),
            "beginning_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
            "duration_years": forms.NumberInput(
                attrs={"class": "form-control", "min": "1", "id": "id_amort_duration"}
            ),
            "source_transactions": forms.SelectMultiple(attrs={"class": "form-select"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": "3"}),
        }
        input_formats = {
            "beginning_date": ["%Y-%m-%d"],
        }

    def __init__(self, *args, property_obj=None, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["source_transactions"]
        assert isinstance(field, forms.ModelMultipleChoiceField)
        field.required = False
        self.fields["duration_years"].required = False
        if property_obj is not None:
            # Works/maintenance expenses, non-recurring only.
            # M2M allows linking the same transaction to multiple assets.
            qs = PropertyLedgerEntry.objects.filter(
                property=property_obj,
                flow_type=PropertyLedgerEntry.FlowType.EXPENSE,
                management_category__in=CAPITALIZABLE_CATEGORIES,
                recurrence_type=PropertyLedgerEntry.RecurrenceType.NONE,
            ).order_by("-entry_date")
            field.queryset = qs
        else:
            field.queryset = PropertyLedgerEntry.objects.none()

    def clean(self):
        cleaned_data = super().clean() or {}
        cerfa_category = cleaned_data.get("cerfa_category")
        duration_years = cleaned_data.get("duration_years")
        if (
            cerfa_category != AmortizationAsset.CerfaCategory.TERRAINS
            and not duration_years
        ):
            self.add_error(
                "duration_years",
                _("Duration is required for depreciable assets."),
            )
        return cleaned_data


class AmortizationSetupForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for initialising the amortization setup of a LMNP property."""

    class Meta:
        model = AmortizationSetup
        fields = ["total_value", "land_percentage"]
        widgets = {
            "land_percentage": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0",
                    "max": "100",
                }
            ),
        }


class AmortizationInitForm(forms.Form):
    """Form for one-click amortization initialisation with optional acquisition fees."""

    extra_amount = forms.DecimalField(
        label=_("Acquisition fees to include"),
        help_text=_(
            "Acquisition fees (notary, agency, other) added to the purchase price "
            "and depreciated with it. Set to 0 to deduct them as an expense of the "
            "first year instead. The choice is irrevocable and covers every "
            "property of the LMNP activity. Loan fees are not acquisition fees: "
            "record them as a deductible expense."
        ),
        min_value=Decimal(0),
        decimal_places=2,
        max_digits=12,
        initial=Decimal(0),
        required=False,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "step": "1",
                "min": "0",
            }
        ),
    )
    land_percentage = forms.DecimalField(
        label=_("Land percentage (%)"),
        help_text=_(
            "Non-depreciable land share as a percentage of total value. Default: 15 %."
        ),
        min_value=Decimal(0),
        max_value=Decimal(100),
        decimal_places=2,
        max_digits=5,
        initial=Decimal("15.00"),
        required=False,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "step": "0.01",
                "min": "0",
                "max": "100",
            }
        ),
    )

    service_date = forms.DateField(
        required=False,
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
        ),
        input_formats=["%Y-%m-%d"],
        label=_("Date of entry into service"),
        help_text=AmortizationSetup.service_date.field.help_text,
    )

    def __init__(self, *args, property_obj: Property | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.property_obj = property_obj

    def clean_extra_amount(self) -> Decimal:
        value = self.cleaned_data.get("extra_amount")
        if value is None:
            value = Decimal(0)
        if self.property_obj is None or not self.property_obj.acquisition_fees:
            return value
        setup = AmortizationSetup.objects.filter(property=self.property_obj).first()
        if setup is not None and setup.capitalizes_fees == (value > 0):
            # The option was taken when the property was set up: changing the
            # land share or the service date does not choose it again.
            return value
        option = AmortizationSetup.activity_capitalizes_fees(exclude=self.property_obj)
        if option is True and not value:
            raise forms.ValidationError(
                _(
                    "The other LMNP properties capitalise their acquisition fees, "
                    "and the option covers the whole activity: include the fees "
                    "of this property too."
                )
            )
        if option is False and value:
            raise forms.ValidationError(
                _(
                    "The other LMNP properties deduct their acquisition fees as "
                    "expenses, and the option covers the whole activity: set them "
                    "to 0 here, they are deducted in the first year."
                )
            )
        return value

    def clean_land_percentage(self) -> Decimal:
        value = self.cleaned_data.get("land_percentage")
        return value if value is not None else Decimal("15.00")


# ─── SCPI ────────────────────────────────────────────────────────────────────────────────


class SCPIForm(MoneyInputGroupMixin, OwnersFormMixin, forms.ModelForm):
    """Form for creating and editing a SCPI fund.

    Once the fund has investments, its owners are set on all of them at once.
    """

    owners_after = "name"

    def owned_assets(self) -> list:
        """The investments of the fund (none while it is created)."""
        if self.instance.pk is None:
            return []
        return list(self.instance.investments.all())

    class Meta:
        model = SCPI
        fields = [
            "name",
            "management_company",
            "entry_fee_rate",
            "exit_fee_rate",
            "management_fee_rate",
            "dividend_recurrence",
            "notes",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "management_company": SuggestionsTextInput(
                [(SCPI, "management_company")], attrs={"class": "form-control"}
            ),
            "entry_fee_rate": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.0001",
                    "min": "0",
                    "max": "100",
                }
            ),
            "exit_fee_rate": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.0001",
                    "min": "0",
                    "max": "100",
                }
            ),
            "management_fee_rate": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.0001",
                    "min": "0",
                    "max": "100",
                }
            ),
            "dividend_recurrence": forms.Select(attrs={"class": "form-select"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["management_company"].required = False
        self.fields["entry_fee_rate"].required = False
        self.fields["exit_fee_rate"].required = False
        self.fields["management_fee_rate"].required = False
        self.fields["notes"].required = False


class SCPISharePriceForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for recording a new share price for a SCPI fund."""

    class Meta:
        model = SCPISharePrice
        fields = ["date", "subscription_value", "withdrawal_value"]
        widgets = {
            "date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["withdrawal_value"].required = False


class SCPIInvestmentForm(MoneyInputGroupMixin, OwnersFormMixin, forms.ModelForm):
    """Form for creating and editing a SCPI investment line.

    Dismemberment fields are conditionally required when ownership_type is BARE or USUFRUCT.
    The template uses JS to show/hide these fields based on the selected ownership type.
    """

    class Meta:
        model = SCPIInvestment
        fields = [
            "scpi",
            "subscription_date",
            "shares_count",
            "unit_purchase_price",
            "enjoyment_date",
            "sold_date",
            "ownership_type",
            "dismemberment_start_date",
            "dismemberment_end_date",
            "bare_ownership_ratio",
            "notes",
        ]
        widgets = {
            "scpi": forms.Select(attrs={"class": "form-select"}),
            "subscription_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
            "shares_count": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.000001", "min": "0"}
            ),
            "enjoyment_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
            "sold_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
            "ownership_type": forms.Select(
                attrs={"class": "form-select", "id": "id_ownership_type"}
            ),
            "dismemberment_start_date": forms.DateInput(
                attrs={
                    "type": "date",
                    "class": "form-control",
                    "id": "id_dismemberment_start_date",
                },
                format="%Y-%m-%d",
            ),
            "dismemberment_end_date": forms.DateInput(
                attrs={
                    "type": "date",
                    "class": "form-control",
                    "id": "id_dismemberment_end_date",
                },
                format="%Y-%m-%d",
            ),
            "bare_ownership_ratio": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0",
                    "max": "100",
                    "id": "id_bare_ownership_ratio",
                }
            ),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["enjoyment_date"].required = False
        self.fields["dismemberment_start_date"].required = False
        self.fields["dismemberment_end_date"].required = False
        self.fields["bare_ownership_ratio"].required = False
        self.fields["notes"].required = False


class SCPIBareOwnershipTheoreticalValueForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for recording a theoretical value for a bare ownership investment."""

    class Meta:
        model = SCPIBareOwnershipTheoreticalValue
        fields = ["date", "value", "notes"]
        widgets = {
            "date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["notes"].required = False


class SCPIDividendForm(MoneyInputGroupMixin, forms.ModelForm):
    """Form for recording a dividend payment for a SCPI fund."""

    class Meta:
        model = SCPIDividend
        fields = ["payment_date", "gross_amount", "net_amount", "notes"]
        widgets = {
            "payment_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
            ),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gross_amount"].required = False
        self.fields["notes"].required = False
        if not self.instance.pk and not self.is_bound:
            self.fields["payment_date"].initial = datetime.date.today()


class SCPIDividendBatchGlobalForm(forms.Form):
    """Global form providing the shared payment date for the batch dividend view."""

    payment_date = forms.DateField(
        label=_("Payment date"),
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound or not self.data.get("payment_date"):
            self.fields["payment_date"].initial = datetime.date.today()


class SCPIDividendBatchForm(forms.Form):
    """Per-SCPI row form for the batch dividend entry view."""

    update_dividend = forms.BooleanField(
        label=_("Update"),
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    scpi_id = forms.IntegerField(widget=forms.HiddenInput())
    scpi_name = forms.CharField(widget=forms.HiddenInput())
    gross_amount = forms.DecimalField(
        label=_("Gross amount"),
        max_digits=12,
        decimal_places=2,
        required=False,
        localize=True,
        widget=forms.TextInput(attrs={"class": "form-control", "inputmode": "decimal"}),
    )
    net_amount = forms.DecimalField(
        label=_("Net amount"),
        max_digits=12,
        decimal_places=2,
        required=False,
        localize=True,
        widget=forms.TextInput(attrs={"class": "form-control", "inputmode": "decimal"}),
    )


# ─── Property cash flow report ───────────────────────────────────────────────


class PropertyReportFilterForm(forms.Form):
    """Filter form for the income & expenses report."""

    properties = forms.ModelMultipleChoiceField(
        queryset=Property.objects.none(),
        required=False,
        label=_("Properties"),
        widget=forms.SelectMultiple(attrs={"class": "form-select"}),
    )
    start_date = forms.DateField(
        required=False,
        label=_("Start date"),
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
        ),
        input_formats=["%Y-%m-%d"],
    )
    end_date = forms.DateField(
        required=False,
        label=_("End date"),
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
        ),
        input_formats=["%Y-%m-%d"],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["properties"]
        assert isinstance(field, forms.ModelMultipleChoiceField)
        field.queryset = Property.objects.filter(is_active=True).order_by("name")


# ─── CSV Import ───────────────────────────────────────────────────────────────


class PropertyCSVImportForm(forms.Form):
    """Form for importing property ledger entries from a CSV file."""

    csv_file = forms.FileField(
        label=_("CSV File"),
        help_text=_(
            "CSV file with the columns date, amount, category and description, "
            "separated by ; or ,"
        ),
        widget=forms.FileInput(attrs={"class": "form-control", "accept": ".csv"}),
    )


# ─── Resale simulation ────────────────────────────────────────────────────────


class ResaleSimulationForm(forms.Form):
    """Hypotheses of a simulated property sale."""

    sale_price = forms.DecimalField(
        label=_("Sale price"),
        min_value=0,
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "1000"}),
    )
    sale_date = forms.DateField(
        label=_("Sale date"),
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
        ),
    )
    seller_fees = forms.DecimalField(
        label=_("Fees paid by the seller"),
        help_text=_("Agency fees paid by the seller, diagnostics…"),
        required=False,
        min_value=0,
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "100"}),
    )
    actual_works = forms.DecimalField(
        label=_("Works not already deducted"),
        help_text=_(
            "Construction, extension or improvement works with invoices, not "
            "deducted from rental income nor amortized."
        ),
        required=False,
        min_value=0,
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "100"}),
    )
    main_residence = forms.BooleanField(
        label=_("Main residence at the time of the sale (exempt)"),
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    service_residence = forms.BooleanField(
        label=_("Student, senior or care residence (no LMNP reintegration)"),
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
