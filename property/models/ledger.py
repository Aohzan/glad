"""Model for unified financial flows: PropertyLedgerEntry."""

import builtins
import datetime
import enum
from typing import Any, ClassVar, Self

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _
from djmoney.models.fields import MoneyField
from djmoney.money import Money

from base.models import BaseModel
from property.utils import generate_recurring_occurrences

# How far past the covered range an occurrence paid early is looked for: one
# period of the longest recurrence (yearly).
EARLY_PAYMENT_LOOKAHEAD = datetime.timedelta(days=366)


class ManagementCategory(str, enum.Enum):
    """
    Categories for dashboard statistics and LMNP cerfa 2033-B mapping.

    Each member carries LMNP fiscal metadata:
      - lmnp_section: "recettes", "charges", or None (off-tax result)
      - lmnp_line: cerfa 2033-B line number (e.g. "218", "242"), or None
      - lmnp_label: French label used in cerfa output

    Having all data in one place ensures that adding a new category forces the
    author to specify its tax treatment immediately — no silent omissions.

    2033-B cerfa line reference (2033-SD 2026):
      218 = Production vendue (services) — loyers et charges refacturées
      230 = Autres produits
      242 = Autres charges externes — gestion, charges, travaux, assurance, etc.
      244 = Impôts, taxes et versements assimilés — taxe foncière, CFE
      294 = Charges financières — intérêts emprunteur
    """

    def __new__(
        cls,
        value: str,
        label: str,
        lmnp_section: str | None = None,
        lmnp_line: str | None = None,
        lmnp_label: str = "",
    ) -> Self:
        obj = str.__new__(cls, value)
        obj._value_ = value
        obj._label_ = label
        obj.lmnp_section = lmnp_section
        obj.lmnp_line = lmnp_line
        obj.lmnp_label = lmnp_label
        return obj

    # Instance attribute annotations (set in __new__; needed for static type checkers)
    _label_: str
    lmnp_section: str | None
    lmnp_line: str | None
    lmnp_label: str

    # Class-level choices list (set after class definition for Django compatibility)
    choices: ClassVar[list]

    @property
    def label(self) -> str:
        return str(self._label_)

    def __str__(self) -> str:
        return self._value_

    # ── Income ────────────────────────────────────────────────────────────────
    RENT_COLLECTED = (  # ty: ignore[invalid-assignment]
        "rent_collected",
        _("Rent collected"),
        "recettes",
        "218",
        "Loyers meublés",
    )
    CHARGES_COLLECTED = (  # ty: ignore[invalid-assignment]
        "charges_collected",
        _("Charges collected"),
        "recettes",
        "218",
        "Charges refacturées",
    )
    OTHER_INCOME = (  # ty: ignore[invalid-assignment]
        "other_income",
        _("Other income"),
        "recettes",
        "230",
        "Autres produits",
    )
    DEPOSIT_IN = (  # ty: ignore[invalid-assignment]
        "deposit_in",
        _("Deposit received"),
        None,
        None,
        "Dépôt de garantie encaissé",
    )  # codespell:ignore garantie
    MANAGER_REVERSAL = (  # ty: ignore[invalid-assignment]
        "manager_reversal",
        _("Manager reversal"),
        "recettes",
        "218",
        "Reversement gestionnaire",
    )
    # ── Deductible expenses (LMNP réel cerfa 2033-B) ──────────────────────────
    MANAGEMENT_FEES = (  # ty: ignore[invalid-assignment]
        "management_fees",
        _("Management fees"),
        "charges",
        "242",
        "Frais de gestion",
    )
    LETTING_FEES = (  # ty: ignore[invalid-assignment]
        "letting_fees",
        _("Letting fees"),
        "charges",
        "242",
        "Frais de mise en location",
    )
    OTHER_GENERAL_FEES = (  # ty: ignore[invalid-assignment]
        "other_general_fees",
        _("Other general fees"),
        "charges",
        "242",
        "Autres frais généraux",
    )
    # Deductible (2033-B line 242) but excluded from the art. 39 C amortization cap:
    # accounting fees are not "charges afférentes au bien" (BOI-BIC-AMT-20-40-10-20 § 70).
    ACCOUNTING_FEES = (  # ty: ignore[invalid-assignment]
        "accounting_fees",
        _("Accounting fees"),
        "charges",
        "242",
        "Frais de comptabilité",
    )
    COOWNERSHIP = (  # ty: ignore[invalid-assignment]
        "coownership",
        _("Co-ownership fees"),
        "charges",
        "242",
        "Charges de copropriété",
    )
    MAINTENANCE = (  # ty: ignore[invalid-assignment]
        "maintenance",
        _("Routine maintenance"),
        "charges",
        "242",
        "Entretien et réparations",
    )
    WORKS = ("works", _("Works"), "charges", "242", "Travaux")  # ty: ignore[invalid-assignment]
    FURNITURES = (  # ty: ignore[invalid-assignment]
        "furnitures",
        _("Furnitures"),
        "charges",
        "242",
        "Mobilier et équipements",
    )
    INSURANCE = ("insurance", _("Insurance"), "charges", "242", "Assurance PNO")  # ty: ignore[invalid-assignment]
    PROPERTY_TAX = (  # ty: ignore[invalid-assignment]
        "property_tax",
        _("Property tax"),
        "charges",
        "244",
        "Taxe foncière",
    )
    CFE = ("cfe", _("CFE"), "charges", "244", "CFE")  # ty: ignore[invalid-assignment]
    MISC_DEDUCTIBLE = (  # ty: ignore[invalid-assignment]
        "misc_deductible",
        _("Miscellaneous deductible"),
        "charges",
        "242",
        "Charges diverses déductibles",
    )
    ACQUISITION_FEES = (  # ty: ignore[invalid-assignment]
        "acquisition_fees",
        _("Acquisition fees"),
        "charges",
        "242",
        "Frais d'acquisition (notaire, agence)",
    )
    LOAN_INTEREST = (  # ty: ignore[invalid-assignment]
        "loan_interest",
        _("Loan interest"),
        "charges",
        "294",
        "Charges financières (intérêts)",
    )
    LOAN_INSURANCE = (  # ty: ignore[invalid-assignment]
        "loan_insurance",
        _("Loan insurance"),
        "charges",
        "242",
        "Assurance emprunteur",
    )
    RENTAL_GUARANTEE = (  # ty: ignore[invalid-assignment]
        "rental_guarantee",
        _("Rental guarantee"),
        "charges",
        "242",
        "Garantie loyers impayés (GLI)",
    )  # codespell:ignore garantie
    # ── Off tax result ─────────────────────────────────────────────────────────
    LOAN_REPAYMENT = (  # ty: ignore[invalid-assignment]
        "loan_repayment",
        _("Loan capital repayment"),
        None,
        None,
        "Capital remboursé (non déductible)",
    )
    DEPOSIT_OUT = (  # ty: ignore[invalid-assignment]
        "deposit_out",
        _("Deposit returned"),
        None,
        None,
        "Dépôt de garantie restitué",
    )  # codespell:ignore garantie
    NON_DEDUCTIBLE = (  # ty: ignore[invalid-assignment]
        "non_deductible",
        _("Other non-deductible"),
        None,
        None,
        "Charge non déductible",
    )
    ALUR_WORKS_FUND = (  # ty: ignore[invalid-assignment]
        "alur_works_fund",
        _("ALUR works fund"),
        None,
        None,
        "Fonds travaux (non déductible)",
    )


# Django-compatible choices list: [(value, label), ...]
ManagementCategory.choices = [(m.value, m._label_) for m in ManagementCategory]

#: Categories of the rent and charges a lease collects.
LEASE_RENT_CATEGORIES = (
    ManagementCategory.RENT_COLLECTED.value,
    ManagementCategory.CHARGES_COLLECTED.value,
)


class PropertyLedgerEntry(BaseModel):
    """
    Unified financial flow for a property.

    - flow_type=INCOME: rent collected, charges recovered, deposit received, etc.
    - flow_type=EXPENSE: maintenance, insurance, management fees, loan interest, etc.
    - amount is always positive.
    - management_category drives both dashboard statistics and LMNP cerfa 2033-B mapping.
    """

    class FlowType(models.TextChoices):
        INCOME = "income", _("Income")
        EXPENSE = "expense", _("Expense")

    # Expose module-level enum as class attribute for backward compatibility
    # (code using PropertyLedgerEntry.ManagementCategory.XXX continues to work)
    ManagementCategory = ManagementCategory

    # Income categories — used in clean() to validate flow_type coherence.
    # DEPOSIT_IN is income for cash-flow purposes even though it is off-tax (lmnp_section=None).
    _INCOME_CATEGORIES = frozenset(
        c
        for c in ManagementCategory
        if c.lmnp_section == "recettes" or c == ManagementCategory.DEPOSIT_IN
    )

    class RecurrenceType(models.TextChoices):
        """Recurrence type for ledger entries."""

        NONE = "none", _("None")
        MONTHLY = "monthly", _("Monthly")
        QUARTERLY = "quarterly", _("Quarterly")
        BIANNUAL = "biannual", _("Biannual")
        YEARLY = "yearly", _("Yearly")

    # Backward-compatible aliases (used in generate_occurrences and tests)
    NONE = RecurrenceType.NONE
    MONTHLY = RecurrenceType.MONTHLY
    QUARTERLY = RecurrenceType.QUARTERLY
    BIANNUAL = RecurrenceType.BIANNUAL
    YEARLY = RecurrenceType.YEARLY
    RECURRENCE_TYPE_CHOICES = RecurrenceType.choices

    class Meta:
        verbose_name = _("ledger entry")
        verbose_name_plural = _("ledger entries")
        ordering = ["-entry_date"]
        indexes = [
            models.Index(fields=["property", "entry_date"]),
            models.Index(fields=["property", "management_category"]),
            models.Index(fields=["flow_type", "entry_date"]),
        ]

    property = models.ForeignKey(
        "property.Property",
        on_delete=models.PROTECT,
        related_name="ledger_entries",
        verbose_name=_("Property"),
    )
    lease = models.ForeignKey(
        "property.Lease",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_entries",
        verbose_name=_("Lease"),
    )
    flow_type = models.CharField(
        max_length=10,
        choices=FlowType.choices,
        verbose_name=_("Flow type"),
    )
    amount = MoneyField(
        max_digits=12,
        decimal_places=2,
        verbose_name=_("Amount"),
        help_text=_("Always positive. Use flow_type to indicate income or expense."),
    )
    entry_date = models.DateField(
        verbose_name=_("Date"),
        help_text=_("Date of the entry (or start date for recurring entries)."),
    )
    reference_period = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("Reference period"),
        help_text=_(
            "The month/period this entry covers, e.g. first day of March 2024."
        ),
    )
    management_category = models.CharField(
        max_length=30,
        choices=ManagementCategory.choices,
        verbose_name=_("Category"),
    )
    description = models.CharField(max_length=500, blank=True)
    third_party = models.CharField(
        max_length=200,
        blank=True,
        verbose_name=_("Third party"),
        help_text=_("Optional. Name of the third party (tenant, supplier, etc.)."),
    )
    notes = models.TextField(blank=True)
    is_recoverable = models.BooleanField(
        default=False,
        verbose_name=_("Recoverable from the tenant"),
        help_text=_(
            "An expense the tenant reimburses through the charges (décret n° 87-713): "
            "water, collective heating, lift, upkeep of the common parts, household "
            "waste tax… Counted in the yearly charges reconciliation."
        ),
    )

    # Recurrence — same pattern as former PropertyRevenue/PropertyExpense
    recurrence_type = models.CharField(
        max_length=20,
        choices=RecurrenceType.choices,
        default=RecurrenceType.NONE,
        verbose_name=_("Recurrence type"),
    )
    recurrence_end_date = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("Recurrence end date"),
        help_text=_("End date for recurring entries (leave empty for indefinite)."),
    )

    def __str__(self) -> str:
        name = f"{self.get_management_category_display()} — {self.amount} — {self.entry_date}"
        if self.notes:
            name += f" — {self.notes.splitlines()[0][:30]}"  # first line, max 30 chars
        if self.recurrence_type != self.NONE:
            recurrence_label = dict(self.RecurrenceType.choices).get(
                self.recurrence_type, self.recurrence_type
            )
            name += f" ({recurrence_label})"
        return name

    def clean(self) -> None:
        """Validate amount positivity and flow_type / management_category coherence."""
        if (
            self.amount is not None
            and hasattr(self.amount, "amount")
            and self.amount.amount <= 0
        ):
            raise ValidationError({"amount": _("Amount must be positive.")})

        if self.flow_type and self.management_category:
            is_income_category = self.management_category in self._INCOME_CATEGORIES
            if self.flow_type == self.FlowType.INCOME and not is_income_category:
                raise ValidationError(
                    _(
                        "Category '%(cat)s' is not valid for an INCOME entry."
                        " Use a revenue category or set flow_type to EXPENSE."
                    )
                    % {"cat": self.management_category}
                )
            if self.flow_type == self.FlowType.EXPENSE and is_income_category:
                raise ValidationError(
                    _(
                        "Category '%(cat)s' is not valid for an EXPENSE entry."
                        " Use an expense category or set flow_type to INCOME."
                    )
                    % {"cat": self.management_category}
                )

    def get_management_category_display(self) -> str:
        return str(
            dict(ManagementCategory.choices).get(
                self.management_category, self.management_category
            )
        )

    @builtins.property
    def display_label(self) -> str:
        """Human-readable label: third party - description - lease name."""
        parts = [self.description] if self.description else []
        if self.third_party:
            parts.insert(0, self.third_party)
        if self.lease_id and self.lease:
            parts.append(self.lease.name)
        return " - ".join(parts)

    def generate_occurrences(self, end_date: datetime.date | None = None) -> list[dict]:
        """Generate all occurrences, applying any saved exception overrides/deletions.

        Each occurrence dict holds ``date`` (effective date: the actual date when the
        occurrence has been checked with a different date, otherwise the scheduled
        date) and, for recurring entries, ``occurrence_date`` (the scheduled date,
        which identifies the occurrence), ``is_checked`` and ``actual_date``.

        Without *end_date*, recurring occurrences stop at today (or at the end of
        the recurrence when set). An occurrence scheduled later is still listed
        once checked with an actual date of today or earlier (paid early).

        Uses Django's prefetch cache when ``prefetch_related('exceptions')`` has been
        called on the queryset, otherwise falls back to one extra DB query per entry.
        Callers that do not prefetch still get correct results; prefetching is only
        needed for performance.
        """
        is_recurring_entry = bool(self.pk) and self.recurrence_type != self.NONE
        today = datetime.date.today()
        generation_end = end_date
        covered_until: datetime.date | None = None
        if is_recurring_entry:
            # Actual dates are never in the future, so an occurrence scheduled after
            # end_date may have been paid within the range: one scheduled before
            # today, or a later one paid early. Generate a year past the covered
            # range to reach the early ones; the others beyond it are dropped below.
            if end_date is None:
                covered_until = self.recurrence_end_date or today
            else:
                covered_until = max(end_date, today)
            generation_end = covered_until + EARLY_PAYMENT_LOOKAHEAD
        raw: list[dict[str, Any]] = generate_recurring_occurrences(
            start_date=self.entry_date,
            amount=self.amount,
            recurrence_type=self.recurrence_type,
            recurrence_none=self.NONE,
            recurrence_monthly=self.MONTHLY,
            recurrence_quarterly=self.QUARTERLY,
            recurrence_biannual=self.BIANNUAL,
            recurrence_yearly=self.YEARLY,
            recurrence_end_date=self.recurrence_end_date,
            end_date=generation_end,
        )
        # Only look up exceptions for saved, recurring entries
        if not is_recurring_entry:
            return raw

        exceptions_qs = self.exceptions.all()  # ty: ignore[missing-attribute]  # uses prefetch cache if available
        exc_map = {exc.occurrence_date: exc for exc in exceptions_qs}
        assert covered_until is not None
        if raw[0]["date"] > covered_until:
            # Starts after the covered range: listed once, like a single entry.
            raw = [{**raw[0], "is_recurring": False}]
        result = []
        for occurrence in raw:
            updated: dict[str, Any] = {
                **occurrence,
                "occurrence_date": occurrence["date"],
                "is_checked": False,
                "actual_date": None,
            }
            exc = exc_map.get(occurrence["date"])
            if exc is not None:
                if exc.is_deleted:
                    continue
                if exc.amount_override is not None:
                    updated["amount"] = exc.amount_override
                if exc.description_override is not None:
                    updated["description_override"] = exc.description_override
                if exc.notes_override is not None:
                    updated["notes_override"] = exc.notes_override
                if exc.actual_date is not None:
                    updated["date"] = exc.actual_date
                    updated["actual_date"] = exc.actual_date
                updated["is_checked"] = exc.is_checked
                updated["has_exception"] = True
            if not updated["is_checked"] and (
                exc is None or exc.amount_override is None
            ):
                # Only planned amounts are prorated: checked without an
                # override, an occurrence keeps the full amount it always had.
                updated["amount"] = self.planned_amount(occurrence["date"])
                if updated["amount"].amount == 0 and self.amount.amount != 0:
                    continue  # A rent due after the end of its lease.
            if (
                occurrence["is_recurring"]
                and occurrence["date"] > covered_until
                and not (updated["is_checked"] and updated["date"] <= today)
            ):
                continue
            if end_date is not None and updated["date"] > end_date:
                continue
            result.append(updated)
        return result

    def is_lease_rent(self) -> bool:
        """True for the recurring rent or charges a lease collects."""
        return (
            self.lease_id is not None
            and self.recurrence_type != self.NONE
            and self.flow_type == self.FlowType.INCOME
            and self.management_category in LEASE_RENT_CATEGORIES
        )

    def planned_amount(self, occurrence_date: datetime.date) -> Money:
        """Amount planned for the occurrence of the entry on *occurrence_date*.

        The rent and charges of a lease are due for the period starting in the
        month of the occurrence: a period the lease starts or ends in expects
        only the days it covers.
        """
        if not self.is_lease_rent():
            return self.amount
        prorated = self.lease.prorate(self.amount.amount, occurrence_date)
        return Money(prorated, self.amount.currency)

    def get_lmnp_line(self) -> str | None:
        """Return the cerfa 2033-B line number for this entry's category."""
        try:
            return ManagementCategory(self.management_category).lmnp_line
        except ValueError:
            return None


class PropertyLedgerEntryException(BaseModel):
    """
    Override or deletion marker for a single occurrence of a recurring entry.

    - is_deleted=True: the occurrence on occurrence_date is hidden.
    - Override fields replace the parent values when set.
    """

    parent_entry = models.ForeignKey(
        PropertyLedgerEntry,
        on_delete=models.CASCADE,
        related_name="exceptions",
        verbose_name=_("Parent entry"),
    )
    occurrence_date = models.DateField(verbose_name=_("Occurrence date"))
    is_deleted = models.BooleanField(default=False, verbose_name=_("Is deleted"))
    amount_override = MoneyField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("Amount override"),
    )
    description_override = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        verbose_name=_("Description override"),
    )
    notes_override = models.TextField(
        blank=True,
        null=True,
        verbose_name=_("Notes override"),
    )
    is_checked = models.BooleanField(
        default=False,
        verbose_name=_("Is checked"),
        help_text=_("The planned transfer has been verified on the bank account."),
    )
    actual_date = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("Actual date"),
        help_text=_("Actual transfer date, when it differs from the planned date."),
    )

    class Meta:
        verbose_name = _("ledger entry exception")
        verbose_name_plural = _("ledger entry exceptions")
        unique_together = [("parent_entry", "occurrence_date")]

    def __str__(self) -> str:
        prefix = "Deleted" if self.is_deleted else "Override"
        return f"{prefix}: {self.parent_entry} @ {self.occurrence_date}"
