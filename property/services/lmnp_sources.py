"""Legal sources of the LMNP rules, cited by the help page and the liasse tabs.

Each source is the text that sets a rule: an article of the Code général des
impôts (CGI), a BOFiP commentary or an official form and its notice. The
``source`` template tag of ``property.templatetags.lmnp_sources`` renders one
as a link, with the paragraph that applies.

BOFiP links use the ``/doctrine/<identifier>`` form, which serves the version
in force. Légifrance only gets a link when the identifier of the article in
force was checked; the other articles are cited without one.
"""

from dataclasses import dataclass

_BOFIP = "https://bofip.impots.gouv.fr/doctrine/"
_LEGIFRANCE = "https://www.legifrance.gouv.fr/codes/article_lc/"
_FORMS = "https://www.impots.gouv.fr/sites/default/files/formulaires/"


@dataclass(frozen=True)
class Source:
    #: Short citation, e.g. "art. 39 C CGI".
    label: str
    #: What the text covers, shown as the link title.
    title: str
    url: str = ""


def _bofip(identifier: str, title: str) -> Source:
    return Source(identifier, title, _BOFIP + identifier)


SOURCES: dict[str, Source] = {
    # ── Code général des impôts ──────────────────────────────────────────────
    "cgi_38_2bis": Source(
        "art. 38-2 bis CGI", "Rattachement des produits à l'exercice"
    ),
    "cgi_39c": Source(
        "art. 39 C CGI",
        "Amortissement des biens donnés en location",
        _LEGIFRANCE + "LEGIARTI000029355753",
    ),
    "cgi_150vb": Source(
        "art. 150 VB CGI",
        "Prix d'acquisition et réintégration des amortissements dans la plus-value",
        _LEGIFRANCE + "LEGIARTI000053544785",
    ),
    "cgi_155": Source("art. 155 CGI", "Loueur en meublé professionnel (IV)"),
    "cgi_156": Source("art. 156 CGI", "Imputation des déficits (I 1° ter)"),
    "cgi_158_7": Source("art. 158-7 CGI", "Fin de la majoration de 25 %"),
    "cgi_302_septies": Source(
        "art. 302 septies A ter A CGI", "Comptabilité super-simplifiée"
    ),
    # ── BOFiP ────────────────────────────────────────────────────────────────
    "boi_amt_10_40_10": _bofip(
        "BOI-BIC-AMT-10-40-10", "Durée d'utilisation des immobilisations"
    ),
    "boi_amt_20_10": _bofip(
        "BOI-BIC-AMT-20-10", "Amortissement linéaire : point de départ, prorata"
    ),
    "boi_amt_20_40_10_20": _bofip(
        "BOI-BIC-AMT-20-40-10-20",
        "Biens donnés en location : plafond de l'amortissement déductible",
    ),
    "boi_amt_20_40_10_40": _bofip(
        "BOI-BIC-AMT-20-40-10-40",
        "Biens donnés en location : report et suivi des amortissements différés",
    ),
    "boi_form_38": _bofip(
        "BOI-FORM-000038", "Modèle d'état de suivi des amortissements différés"
    ),
    "boi_champ_40_10": _bofip(
        "BOI-BIC-CHAMP-40-10",
        "Location meublée : caractère professionnel ou non professionnel",
    ),
    "boi_champ_40_20": _bofip(
        "BOI-BIC-CHAMP-40-20", "Location meublée : régime fiscal, terrain, déficits"
    ),
    "boi_chg_20_20_10": _bofip(
        "BOI-BIC-CHG-20-20-10", "Coût d'acquisition et frais d'acquisition"
    ),
    "boi_chg_20_30_10": _bofip(
        "BOI-BIC-CHG-20-30-10", "Petits matériels et mobiliers de moins de 500 € HT"
    ),
    "boi_chg_20_30_40": _bofip("BOI-BIC-CHG-20-30-40", "Frais d'émission d'emprunt"),
    # ── Forms, notices and brochures (2026 editions) ─────────────────────────
    "form_2031": Source(
        "2031-SD",
        "Déclaration de résultats BIC",
        _FORMS + "2031-sd/2026/2031-sd_5396.pdf",
    ),
    "form_2033": Source(
        "2033-SD",
        "Liasse du régime simplifié (2033-A à G)",
        _FORMS + "2033-sd/2026/2033-sd_5394.pdf",
    ),
    "notice_2033": Source(
        "notice 2033-NOT-SD",
        "Notice de la liasse 2033",
        _FORMS + "2033-sd/2026/2033-sd_5395.pdf",
    ),
    "brochure_ir": Source(
        "brochure IR 2026",
        "Brochure pratique de l'impôt sur le revenu (2042-C PRO, p. 173-174)",
        "https://www.impots.gouv.fr/sites/default/files/media/3_Documentation/"
        "brochures/ir/ir_2026/pdf_integral/Brochure-IR-2026.pdf",
    ),
    "actu_2025_63": Source(
        "BOFiP ACTU-2025-00063",
        "Suppression de la réduction d'impôt pour frais de comptabilité (LF 2025)",
        "https://bofip.impots.gouv.fr/bofip/14647-PGP.html/ACTU-2025-00063",
    ),
}
