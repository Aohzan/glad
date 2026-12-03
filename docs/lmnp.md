# LMNP au régime réel : comment Glad calcule la liasse

Ce document décrit, étape par étape, le calcul réalisé par
`property/services/tax_lmnp.py` pour l'aide à la déclaration des revenus de
location meublée non professionnelle (LMNP) au régime réel simplifié.
Chaque étape cite la case du formulaire officiel, la formule, la cellule
équivalente du classeur de référence (simulateur LMNP.blog, onglet
`Calcul_Liasse`) et la source juridique. Les constantes datées (seuils, taux,
durées) sont dans `property/services/lmnp_rules.py`.

> Glad est une aide : il ne remplace ni la liasse officielle ni l'avis d'un
> expert-comptable.

## Vue d'ensemble

Le calcul est une **passe chronologique** : pour chaque exercice depuis le début
de l'activité, `compute_year()` transforme les entrées de l'année
(`LmnpYearInputs`) en résultat (`LmnpYearResult`) et transmet à l'année
suivante ce qui se reporte (`FiscalCarry` : amortissements différés et
déficits non imputés). La couche fiscale (plafond 39 C, reports, déficits) est
calculée pour l'ensemble des biens de l'activité (BOI-BIC-AMT-20-40-10-20
§ 100), le détail par bien ne sert qu'aux lignes du compte de résultat et au
2033-C. Un bien fait partie de l'activité d'une année quand son activité a
commencé et qu'il n'a pas été vendu avant cette année : un bien vendu est
déclaré l'année de sa cession, et ses reports passent aux années suivantes
(`in_activity`).

```
ledger + immobilisations ──► LmnpYearInputs(N) ──► compute_year ──► LmnpYearResult(N)
                                                        ▲   │
                                          FiscalCarry(N-1) FiscalCarry(N)
```

## 1. Immobilisations et amortissements (2033-C)

| Étape | Règle | Classeur | Source |
|---|---|---|---|
| Valeur immobilisée | prix d'achat, majoré des frais d'acquisition (notaire, agence, autres frais) si l'option « frais en amortissement » est retenue. L'option est irrévocable et vaut pour **tous** les biens de l'activité (`AmortizationSetup.activity_capitalizes_fees`, contrôlée à l'initialisation). Sans l'option, les frais sont déduits la première année du bien en ligne 242 (catégorie « Frais d'acquisition », `_add_expensed_acquisition_fees`), sauf écriture de cette catégorie au grand livre ou exercice figé. Le classeur ne retient les frais que pour un bien acheté l'année du début d'activité, condition qu'aucun texte ne prévoit | `1-Biens_Immos!Z277:Z278` | BOI-BIC-CHG-20-20-10 § 140-170 |
| Frais d'emprunt | frais de dossier et de garantie (`Property.credit_fees`) : frais d'émission d'emprunt, déductibles l'année du paiement, à saisir au grand livre (`misc_deductible`) ; jamais ajoutés à la valeur immobilisée | — | BOI-BIC-CHG-20-30-40 |
| Début d'activité | `max(date d'achat, date de début d'activité LMNP)` (`Property.amortization_start_date`) : premier exercice, et exercices où le bien figure dans la liasse | `1-Biens_Immos!Z280` | — |
| Début d'amortissement | date de début d'activité, ou date de mise en service si elle est postérieure (`AmortizationSetup.service_date`, par exemple après des travaux, avant le premier bail) ; les composants standard entrent au bilan (2033-A, 2033-C) dès le début d'activité, et ne sont amortis qu'à partir de la mise en service | — | BOI-BIC-AMT-20-10 § 120 |
| Ventilation par composants | terrain = `land_percentage` (non amorti), **saisi par l'utilisateur** : aucun texte ne fixe de forfait, la valeur se justifie par l'acte, une expertise ou des ventes comparables (BOI-BIC-CHAMP-40-20 § 58 ; le serveur MCP l'exige aussi) ; le reste est réparti au prorata des quotes-parts par défaut : gros œuvre 45 % / 70 ans, électricité 6 % / 30 ans, étanchéité 7 % / 25 ans, toiture 8 % / 25 ans, agencements 19 % / 12 ans | `1-Biens_Immos!F32:G38` | BOI-BIC-CHAMP-40-20 § 58 (terrain) ; BOI-BIC-AMT-10-40-10 § 80, 130, 240 (composants : quotes-parts et durées d'usage par défaut, une pratique, pas un barème) |
| Dotation annuelle | linéaire : `valeur / durée` | `1-Biens_Immos!Z8…` | art. 39-1-2° CGI |
| Première année | prorata temporis en **jours réels** : `valeur / durée × jours en service / jours de l'année`, du début d'amortissement au 31/12 inclus. Le classeur compte en base 30/360 (`DAYS360(début, 31/12) / 360`) : une immobilisation dont la première année a été déclarée ainsi le garde (`AmortizationAsset.prorata_360`, posé par la migration 0024 quand cette année est figée) | `DAYS360(...)` | BOI-BIC-AMT-20-10 § 240 |
| Dernière année | reliquat `valeur − Σ dotations précédentes`, pour que le cumul soit exactement égal à la valeur | `W − SUM(...)` | BOI-BIC-AMT-20-10 § 210 |
| Mobilier, travaux | immobilisés au-dessus de 500 € HT par bien (tolérance), sinon passés en charges ; la tolérance exclut l'équipement initial en mobilier | — | BOI-BIC-CHG-20-30-10 |

Cases : 2033-C 420/430/450/470 (valeurs début), 426/436/456/476 (fin),
572 (dotations de l'exercice = 2033-B 254), 576 (cumul fin d'exercice).

## 2. Compte de résultat (2033-B, partie A)

| Case | Contenu | Champ | Classeur |
|---|---|---|---|
| 218 | loyers, charges refacturées, reversements du gestionnaire | `revenue_218` | `E33` |
| 230 | autres produits | `other_income_230` | — |
| 242 | autres charges externes : gestion, copropriété, entretien, assurances (PNO, GLI, emprunteur), frais de comptabilité, petites dépenses | `external_charges_242` | `E34` |
| 244 | impôts et taxes : taxe foncière, CFE | `taxes_244` | `E35` |
| 243 | dont CFE | `cfe_243` | `E36` |
| 254 | dotations aux amortissements (= 2033-C 572) | `depreciation_254` | `E37` |
| **270** | résultat d'exploitation = 218 + 230 − 242 − 244 − 254 | `operating_result_270` | `E38` |
| 294 | charges financières (intérêts d'emprunt) | `financial_charges_294` | `E39` |
| **310** | bénéfice ou perte = 270 − 294 | `accounting_result_310` | `E40` |

Les catégories d'écritures (`ManagementCategory`) portent directement leur
ligne cerfa ; le dépôt de garantie, le capital remboursé et le fonds travaux
ALUR n'entrent pas dans le résultat.

Intérêts d'emprunt (294) et assurance emprunteur (242) : les écritures du grand
livre priment (par exemple l'attestation annuelle d'intérêts de la banque).
Sans écriture pour l'année, l'échéancier du prêt les fournit : le tableau
d'amortissement importé, ou, pour un exercice qui n'est pas encore figé,
l'échéancier calculé à partir des paramètres du prêt
(`_add_loan_schedule_costs`). Un exercice figé garde la règle avec laquelle il
a été déclaré (intérêts des tableaux d'amortissement seulement), pour que les
reports des années suivantes restent ceux des liasses déposées. La checklist
signale les intérêts estimés à partir des paramètres du prêt.

## 3. Plafonnement de l'amortissement (article 39 C)

L'amortissement d'un bien loué par une personne physique ne peut ni créer ni
augmenter un déficit (art. 39 C II CGI ; BOI-BIC-AMT-20-40-10-20 § 40 à 100).

| Étape | Formule | Champ | Classeur |
|---|---|---|---|
| Plafond | `max(0, 218 − (242 − frais de comptabilité) − 244 − 294)` : les loyers (§ 50, sans les autres produits) moins les charges afférentes aux biens (§ 60-70) | `depreciation_cap_39c` | `E44` |
| Amortissement déduit | `min(254, plafond)` | `depreciation_deducted` | `MIN(E37, E44)` |
| **318** réintégration | `254 − déduit` (jamais plus que la dotation) | `depreciation_reintegrated_318` | `E52` |
| **350** déduction | `min(stock différé début, plafond − déduit)` : les amortissements différés des années précédentes sont déduits dans la marge que laisse le plafond (art. 39 C II 3). Les frais de comptabilité, hors plafond, peuvent alors laisser un déficit | `deferred_depreciation_used_350` | `E59` |
| Stock différé fin | `début + 318 − 350`, reportable **sans limite de durée** (art. 39 C II 3), suivi dans l'état libre BOI-FORM-000038 | `deferred_depreciation_end` | `E61` |

Les frais de comptabilité restent déductibles mais ne sont pas des « charges
afférentes au bien » : ils n'abaissent pas le plafond (§ 70). Un déficit dû
aux charges elles-mêmes n'est **pas** réintégré : il devient un déficit
reportable (étape 4).

## 4. Résultat fiscal et déficits (2033-B, partie B)

| Case | Formule | Champ | Classeur |
|---|---|---|---|
| **352 / 354** | résultat fiscal avant imputation des déficits = 310 + 318 − 350 : bénéfice en 352, déficit en 354 | `fiscal_result_352` | `E63` |
| 360 | réservée aux sociétés à l'IS : **vide** pour un LMNP (notice 2033-NOT-SD) | — | `E66` |
| **370 / 372** | résultat fiscal = 352 / 354 | `fiscal_result_370` | `E69` |
| déficits disponibles | déficits des années N−1 à N−10 non encore imputés au début de l'année : cases 5GJ à 5GA | `prior_deficits_start` | `E65` |
| imputation | faite par l'administration sur le bénéfice de l'année, les plus anciens d'abord (information seulement) | `prior_deficits_used` | — |
| déficits fin | déficits restants + le déficit de l'année ; un déficit de l'année N est imputable de N+1 à N+10 puis perdu | `deficits_end` | `E98:E108` |

Source : art. 156 I 1° ter CGI et BOI-BIC-CHAMP-40-20 § 240-250 (déficits LMNP
imputables uniquement sur des revenus LMNP des dix années suivantes). Le
classeur de référence impute les déficits en ligne 360 ; la notice 2033 la
réserve aux sociétés à l'IS, d'où l'écart.

## 5. 2031 et 2042-C PRO

| Case | Contenu | Champ |
|---|---|---|
| 2031 C (1) | résultat fiscal = 2033-B 370 / 372 | `fiscal_result_370` |
| 2031 C (7a / 7b) | résultat BIC non professionnel avant imputation des déficits (total du cadre I de la 2031-bis) | `fiscal_result_352` |
| 2031-bis I | « Autres locations meublées non professionnelles » : 352 en bénéfice ou 354 en déficit | — |
| 2033-D | déposée **néant** : le cadre II des déficits ne concerne que l'IS | — |
| 2042-C PRO **5NA** | revenus imposables, régime réel, cas général = `max(0, 352)`, avant imputation des déficits | `case_5na` |
| 2042-C PRO **5NY** | déficit de l'année = `max(0, −352)` | `case_5ny` |
| 2042-C PRO **5CD** | durée de l'exercice en mois, seulement si elle est inférieure à 12 : `12 − mois de début + 1` la première année | `case_5cd` |
| 2042-C PRO **5GJ … 5GA** | déficits des années N−1 … N−10 non encore déduits au début de l'année (brochure IR 2026 p. 174) | `deficit_cases` |

Depuis les revenus 2023, il n'existe plus de majoration de 1,25 pour
non-adhésion à un organisme de gestion agréé (art. 158-7 CGI). La case 5NK
existe toujours, pour le micro-BIC des meublés de tourisme non classés.
Depuis les revenus 2025, la réduction d'impôt pour frais de comptabilité et
d'adhésion à un OGA (2/3 des frais, 915 € maximum) est supprimée par la loi de
finances 2025 (art. 11) ; les frais sont simplement déductibles en ligne 242.

## 6. Règles datées (revenus 2025 et 2026)

| Règle | Revenus 2025 (déclarés en 2026) | Revenus 2026 (déclarés en 2027) | Source |
|---|---|---|---|
| Micro-BIC longue durée et meublé de tourisme classé : plafond / abattement | 77 700 € / 50 % | 83 600 € / 50 % | art. 50-0 CGI, revalorisation triennale 2026 |
| Micro-BIC meublé de tourisme non classé | 15 000 € / 30 % | 15 000 € / 30 % | loi « Le Meur » du 19 novembre 2024 |
| Abattement minimum micro-BIC | 305 € | 305 € | art. 50-0 CGI |
| Prélèvements sociaux | 18,6 % | 18,6 % | LFSS 2026 |
| Report du déficit BIC non professionnel | 10 ans | 10 ans | art. 156 I 1° ter CGI |
| Report des amortissements différés (39 C) | illimité | illimité | art. 39 C II 3 CGI |
| Réintégration des amortissements dans la plus-value de cession | cessions à partir du 15 février 2025 | idem | LF 2025 art. 84, art. 150 VB III CGI |
| Plafonnement de l'amortissement (2,5 % / 7 000 €) et fin du report des ARD | non | en discussion, non adopté | PLF 2027 art. 7 |

Glad ne calcule que le régime réel ; les seuils micro-BIC sont conservés dans
`lmnp_rules.py` à titre documentaire.

## 7. Figer et exporter une année

Depuis la page « LMNP réel — Comptabilité », le bouton **Figer l'exercice**
enregistre une copie JSON de tous les chiffres calculés
(`LmnpDeclarationSnapshot`, service `property/services/lmnp_snapshot.py`).
Les liasses figées restent consultables avec les mêmes onglets que le tableau
de bord et se téléchargent en PDF (`property/services/lmnp_pdf.py`, fpdf2,
polices DejaVu embarquées). Le bouton **Télécharger le PDF** produit le même
document à partir des chiffres en direct, sans rien enregistrer.

## 8. Vérifier le calcul

`property/tests/test_lmnp_golden_excel.py` rejoue le scénario à deux biens du
classeur de référence (Orléans et Angers, exercice 2025) et compare chaque
ligne au classeur : dotation 4 460,82 €, résultat comptable −3 796,02 €,
plafond 39 C 664,80 €, réintégration 318 de 3 796,02 €, résultat fiscal 0,
dotation 2026 de 7 015,04 €. Les immobilisations du scénario gardent le prorata 30/360
du classeur (`prorata_360`).

```
ENV_FILE=.env.dev uv run pytest property/tests/test_lmnp_golden_excel.py property/tests/test_lmnp_conformity.py -q
```

## 9. Importer les écritures d'un bien en CSV

Depuis la page d'un bien, **Importer un CSV** charge des écritures
du grand livre en deux étapes : aperçu, puis confirmation. La lecture est
dans `property/services/ledger_csv.py`.

| Colonne | Autres noms acceptés | Obligatoire | Contenu |
|---|---|---|---|
| `date` | `date_operation`, `jour` | oui | `2024-01-15`, `15/01/2024`, `15 janvier 2024` |
| `amount` | `montant`, `montant_eur`, `somme`, `value` | oui | positif pour une recette, négatif pour une dépense ; `1 234,56 €` et `1,234.56` sont lus |
| `category` | `categorie`, `management_category` | oui | code (`rent_collected`) ou libellé de la catégorie en français ou en anglais, sans tenir compte des accents ni de la casse |
| `description` | `libelle`, `label`, `intitule`, `objet` | oui | libellé de l'écriture |
| `notes` | `note`, `commentaire`, `comment` | non | notes libres |
| `reference_period` | `periode`, `periode_de_reference`, `period` | non | date de la période comptable concernée |

- Séparateur `;`, `,` ou tabulation (détecté sur la ligne d'en-tête),
  encodage UTF-8 (avec ou sans BOM), UTF-16, Windows-1252 ou Latin-1.
- Les noms de colonnes sont comparés en minuscules et sans accents
  (`Libellé` = `libelle`) ; les colonnes inconnues sont ignorées.
- Le signe du montant donne le sens du flux et doit correspondre à la
  catégorie : une catégorie de recette exige un montant positif, une
  catégorie de dépense un montant négatif. Les lignes refusées sont listées
  après l'import, les autres sont enregistrées.

Pour un export d'un autre outil (Matera, relevé bancaire, tableur), la page
**Prompt pour une IA** donne des instructions à coller dans l'assistant de
son choix avec l'export : elles décrivent ce format, la règle de signe et la
liste des catégories, et l'assistant répond par un fichier prêt à importer.
Les écritures du bien sont alors envoyées à ce service.

## Sources

La page **Règles et sources** (`property:lmnp_help`, onglet de la liasse)
reprend chaque règle avec le texte qui la fixe. Les sources sont déclarées une
fois dans `property/services/lmnp_sources.py` et citées dans les gabarits par
`{% source "<clé>" "<paragraphe>" %}` (`{% load lmnp_sources %}`), qui rend un
lien vers le BOFiP en vigueur (`/doctrine/<identifiant>`), Légifrance ou le
formulaire officiel.


- [Article 39 C du CGI](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000029355753)
- [BOI-BIC-AMT-20-40-10-20 : amortissement fiscalement déductible des biens loués](https://bofip.impots.gouv.fr/bofip/4527-PGP.html/identifiant=BOI-BIC-AMT-20-40-10-20-20170301)
- [BOI-BIC-CHAMP-40-20 : déficits des loueurs en meublé non professionnels](https://bofip.impots.gouv.fr/bofip/3610-PGP.html)
- [Article 150 VB du CGI (réintégration des amortissements)](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000053544785)
- [Article 50-0 du CGI (micro-BIC)](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000050833584)
- [Suppression de la réduction d'impôt OGA (LF 2025)](https://www.legifiscal.fr/actualites-fiscales/4158-loi-finances-2025-suppression-reduction-impot-accorde-autoentrepreneurs-adherents-oga.html)
- [Seuils micro-BIC 2026](https://www.legifiscal.fr/actualites-fiscales/4436-nouveaux-seuils-micro-entreprises-annee-2026.html)
- Formulaires officiels enregistrés dans `declaration/` (2031, 2031-bis, 2033-A/B/C/D, annexe libre).
