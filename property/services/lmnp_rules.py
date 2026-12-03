"""
Dated LMNP (location meublée non professionnelle) tax rules.

Every constant carries the legal source it comes from so that a human can
cross-check the value. Values are keyed by the year of the *revenues*, not by
the year of the declaration (revenues 2025 are declared in spring 2026).

Update this module, and only this module, when a finance act changes a rule.
"""

import datetime
from decimal import Decimal

# Version of the rule set embedded in frozen declarations (see LmnpDeclarationSnapshot).
RULES_VERSION = "2026"

# ── Filing ────────────────────────────────────────────────────────────────────

# The liasse of a calendar year is due on the second working day after 1 May
# of the next year (notice of the 2033-SD), plus 15 days when it is
# filed online, as it must be.
ONLINE_FILING_EXTENSION_DAYS = 15

# Activity thresholds of the LMP status (art. 155 IV CGI): above this amount
# of rents, the activity is professional if the rents also exceed the other
# earned income of the household. Glad only handles the LMNP status.
LMP_REVENUE_THRESHOLD = Decimal(23000)


def _easter(year: int) -> datetime.date:
    """Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (h + m + 90) // 25
    return datetime.date(year, n, (h + m + n + 19) % 32)


def filing_deadline(fiscal_year: int) -> datetime.date:
    """Due date of the online LMNP return of *fiscal_year*."""
    year = fiscal_year + 1
    easter = _easter(year)
    holidays = {
        datetime.date(year, 5, 1),
        datetime.date(year, 5, 8),
        easter + datetime.timedelta(days=1),
        easter + datetime.timedelta(days=39),  # Ascension
        easter + datetime.timedelta(days=50),  # Pentecost Monday
    }
    day, working_days = datetime.date(year, 5, 1), 0
    while working_days < 2:
        day += datetime.timedelta(days=1)
        if day.weekday() < 5 and day not in holidays:
            working_days += 1
    return day + datetime.timedelta(days=ONLINE_FILING_EXTENSION_DAYS)


# ── Régime réel ───────────────────────────────────────────────────────────────

# LMNP deficits can only be offset against LMNP income of the following ten
# years (art. 156 I 1° ter CGI, BOI-BIC-CHAMP-40-20 § 240-250).
DEFICIT_CARRYFORWARD_YEARS = 10

# Amortization deferred under art. 39 C II CGI (amortissements réputés différés)
# is carried forward without time limit (art. 39 C II 3 CGI,
# BOI-BIC-AMT-20-40-10-40 § 50).
ARD_CARRYFORWARD_YEARS: int | None = None

# Social levies on rental income: CSG 10.6 % + CRDS 0.5 % + prélèvement de
# solidarité 7.5 % = 18.6 % since revenues 2025 (LFSS 2026). Informational only.
SOCIAL_LEVIES_RATE = Decimal("0.186")

# Since finance act 2025 (art. 84), amortization deducted under the régime réel is
# added back to the taxable capital gain on sales made from 15 February 2025
# (art. 150 VB III CGI, see property.services.capital_gain).
AMORTIZATION_RECAPTURE_ON_SALE_SINCE = "2025-02-15"

# ── Micro-BIC (informational: Glad only computes the régime réel) ─────────────
#
# Thresholds are revalued every three years in line with the income tax scale
# (art. 50-0 CGI). Meublés de tourisme non classés were cut to 15 000 € / 30 %
# by the loi "Le Meur" of 19 November 2024 (revenues 2025 onwards).
# Each entry: (revenue ceiling in €, flat-rate allowance).
MICRO_BIC: dict[int, dict[str, tuple[int, Decimal]]] = {
    2025: {
        "long_term": (77_700, Decimal("0.50")),
        "classified_tourism": (77_700, Decimal("0.50")),
        "unclassified_tourism": (15_000, Decimal("0.30")),
    },
    2026: {
        "long_term": (83_600, Decimal("0.50")),
        "classified_tourism": (83_600, Decimal("0.50")),
        "unclassified_tourism": (15_000, Decimal("0.30")),
    },
}
# The flat-rate allowance can never be lower than 305 € (art. 50-0 1 CGI).
MICRO_BIC_MIN_ABATEMENT = Decimal(305)

# ── Amortization by components ───────────────────────────────────────────────
#
# Default breakdown of a dwelling into components, with the share of the total
# value and the useful life in years. Land is never depreciated. No text sets
# these values: they are a common practice, the one of the reference workbook
# used to validate Glad, within the useful lives of BOI-BIC-AMT-10-40-10 § 80,
# 130 and 240 (the land share comes from the user, BOI-BIC-CHAMP-40-20 § 58).
# The land share is replaced by AmortizationSetup.land_percentage; the other
# shares are rescaled proportionally to the remaining depreciable share.
DEFAULT_COMPONENTS: tuple[dict, ...] = (
    {"label": "Terrain", "pct": 15, "duration": None, "cerfa_category": "terrains"},
    {
        "label": "Gros œuvre",
        "pct": 45,
        "duration": 70,
        "cerfa_category": "constructions",
    },
    {
        "label": "Étanchéité",
        "pct": 7,
        "duration": 25,
        "cerfa_category": "constructions",
    },
    {"label": "Toiture", "pct": 8, "duration": 25, "cerfa_category": "constructions"},
    {
        "label": "Agencements intérieurs",
        "pct": 19,
        "duration": 12,
        "cerfa_category": "installations",
    },
    {
        "label": "Installations électriques",
        "pct": 6,
        "duration": 30,
        "cerfa_category": "installations",
    },
)

# Ledger categories (ManagementCategory values) that are deductible but are not
# "charges afférentes au bien" for the art. 39 C cap: BOI-BIC-AMT-20-40-10-20 § 70
# explicitly excludes accounting fees.
CAP_39C_EXCLUDED_CATEGORIES = frozenset({"accounting_fees"})

# Equipment and furniture worth at most this amount excl. VAT per item may be
# expensed instead of being capitalised; the tolerance does not cover the
# initial furnishing (BOI-BIC-CHG-20-30-10).
SMALL_EQUIPMENT_THRESHOLD = Decimal(500)
