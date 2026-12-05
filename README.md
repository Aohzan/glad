# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/Aohzan/glad/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                                       |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|----------------------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| accounts/\_\_init\_\_.py                                   |        0 |        0 |        0 |        0 |    100% |           |
| accounts/admin.py                                          |       30 |        0 |        2 |        0 |    100% |           |
| accounts/apps.py                                           |        6 |        0 |        0 |        0 |    100% |           |
| accounts/backends.py                                       |       13 |        0 |        0 |        0 |    100% |           |
| accounts/context\_processors.py                            |       11 |        0 |        2 |        0 |    100% |           |
| accounts/forms.py                                          |      110 |        0 |       32 |        0 |    100% |           |
| accounts/household\_views.py                               |       23 |        0 |        4 |        0 |    100% |           |
| accounts/middleware.py                                     |       39 |        0 |       10 |        1 |     98% |   54-\>59 |
| accounts/models.py                                         |       47 |        2 |        2 |        0 |     96% |   65, 118 |
| accounts/notifications.py                                  |        3 |        0 |        0 |        0 |    100% |           |
| accounts/signals.py                                        |       23 |        0 |        2 |        0 |    100% |           |
| accounts/urls.py                                           |        5 |        0 |        0 |        0 |    100% |           |
| accounts/views.py                                          |      232 |        7 |       30 |        1 |     97% |246-248, 348-\>351, 354-356, 389 |
| base/\_\_init\_\_.py                                       |        0 |        0 |        0 |        0 |    100% |           |
| base/admin.py                                              |        0 |        0 |        0 |        0 |    100% |           |
| base/api\_views.py                                         |      148 |        8 |       34 |        1 |     95% |164-165, 175-\>174, 182-183, 190-191, 218-219 |
| base/apps.py                                               |        8 |        0 |        0 |        0 |    100% |           |
| base/choices.py                                            |       20 |        0 |        0 |        0 |    100% |           |
| base/context\_processors.py                                |       39 |        0 |       10 |        0 |    100% |           |
| base/csv\_utils.py                                         |       69 |        0 |       24 |        0 |    100% |           |
| base/dashboard\_views.py                                   |       25 |        0 |        0 |        0 |    100% |           |
| base/document\_views.py                                    |       29 |        0 |        2 |        0 |    100% |           |
| base/forms.py                                              |      131 |        0 |       36 |        3 |     98% |56-\>58, 68-\>70, 299-\>309 |
| base/jobs.py                                               |       26 |        0 |        6 |        0 |    100% |           |
| base/log\_filters.py                                       |        6 |        0 |        0 |        0 |    100% |           |
| base/management/\_\_init\_\_.py                            |        0 |        0 |        0 |        0 |    100% |           |
| base/management/commands/\_\_init\_\_.py                   |        0 |        0 |        0 |        0 |    100% |           |
| base/management/commands/rebuild\_net\_worth\_snapshots.py |       15 |        0 |        0 |        0 |    100% |           |
| base/management/commands/refresh\_economic\_indices.py     |       17 |        0 |        4 |        0 |    100% |           |
| base/management/commands/run\_scheduler.py                 |       47 |        0 |       12 |        1 |     98% |   60-\>58 |
| base/models.py                                             |      179 |        1 |        4 |        0 |     99% |       244 |
| base/notifications.py                                      |      103 |        1 |       26 |        1 |     98% |        68 |
| base/ownership\_views.py                                   |       48 |        0 |        8 |        0 |    100% |           |
| base/scheduler.py                                          |       76 |        0 |       14 |        0 |    100% |           |
| base/search\_views.py                                      |       31 |        1 |       12 |        1 |     95% |        43 |
| base/services/\_\_init\_\_.py                              |        0 |        0 |        0 |        0 |    100% |           |
| base/services/allocation.py                                |      112 |        0 |       36 |        0 |    100% |           |
| base/services/crypto.py                                    |       14 |        0 |        0 |        0 |    100% |           |
| base/services/dashboard.py                                 |      150 |        1 |       34 |        1 |     99% |       334 |
| base/services/deadlines.py                                 |       93 |        1 |       32 |        2 |     98% |152-\>122, 177 |
| base/services/documents.py                                 |       48 |        0 |       14 |        0 |    100% |           |
| base/services/insee.py                                     |       65 |        0 |       16 |        0 |    100% |           |
| base/services/mailer.py                                    |       41 |        0 |        4 |        0 |    100% |           |
| base/services/network.py                                   |       23 |        0 |        8 |        0 |    100% |           |
| base/services/operations.py                                |       73 |        0 |       10 |        0 |    100% |           |
| base/services/ownership.py                                 |      230 |        1 |       88 |        1 |     99% |       320 |
| base/services/pdf.py                                       |       54 |        0 |        8 |        0 |    100% |           |
| base/services/snapshots.py                                 |       83 |        0 |       30 |        0 |    100% |           |
| base/services/timeline.py                                  |       18 |        0 |        4 |        0 |    100% |           |
| base/signals.py                                            |       37 |        0 |       12 |        1 |     98% | 87-\>exit |
| base/templatetags/\_\_init\_\_.py                          |        0 |        0 |        0 |        0 |    100% |           |
| base/templatetags/capture.py                               |       19 |        0 |        2 |        0 |    100% |           |
| base/templatetags/format\_money.py                         |       27 |        2 |       10 |        2 |     89% |    15, 38 |
| base/templatetags/glad\_format.py                          |       96 |        0 |       28 |        0 |    100% |           |
| base/templatetags/icons.py                                 |       12 |        0 |        0 |        0 |    100% |           |
| base/templatetags/ownership.py                             |        7 |        0 |        0 |        0 |    100% |           |
| base/tracking\_views.py                                    |       24 |        0 |        2 |        0 |    100% |           |
| base/urls.py                                               |        6 |        0 |        0 |        0 |    100% |           |
| base/views.py                                              |       94 |        0 |       16 |        0 |    100% |           |
| base/widgets.py                                            |       43 |        0 |        4 |        0 |    100% |           |
| budget/\_\_init\_\_.py                                     |        0 |        0 |        0 |        0 |    100% |           |
| budget/apps.py                                             |        4 |        0 |        0 |        0 |    100% |           |
| budget/forms.py                                            |       71 |        0 |        8 |        0 |    100% |           |
| budget/models.py                                           |      112 |        0 |       22 |        0 |    100% |           |
| budget/services/\_\_init\_\_.py                            |        0 |        0 |        0 |        0 |    100% |           |
| budget/services/categories.py                              |       35 |        0 |       10 |        0 |    100% |           |
| budget/services/comparison.py                              |       46 |        0 |       12 |        0 |    100% |           |
| budget/services/copy.py                                    |       12 |        0 |        0 |        0 |    100% |           |
| budget/services/csv\_io.py                                 |      183 |        0 |       74 |        0 |    100% |           |
| budget/services/finance\_flows.py                          |      111 |        0 |       38 |        0 |    100% |           |
| budget/services/perspective.py                             |       33 |        0 |       10 |        0 |    100% |           |
| budget/services/property\_flows.py                         |       72 |        0 |       16 |        0 |    100% |           |
| budget/services/sankey.py                                  |       41 |        0 |        8 |        0 |    100% |           |
| budget/services/summary.py                                 |      235 |        0 |       56 |        0 |    100% |           |
| budget/urls.py                                             |        9 |        0 |        0 |        0 |    100% |           |
| budget/views.py                                            |      180 |        0 |       40 |        0 |    100% |           |
| finance/\_\_init\_\_.py                                    |        0 |        0 |        0 |        0 |    100% |           |
| finance/admin.py                                           |       94 |        0 |        4 |        1 |     99% |   57-\>68 |
| finance/apps.py                                            |       10 |        0 |        0 |        0 |    100% |           |
| finance/context\_processors.py                             |        9 |        0 |        2 |        0 |    100% |           |
| finance/envelopes.py                                       |       45 |        0 |        2 |        0 |    100% |           |
| finance/forms.py                                           |      193 |        1 |       34 |        2 |     99% |535-\>546, 541 |
| finance/jobs.py                                            |       85 |        0 |       32 |        0 |    100% |           |
| finance/models/base.py                                     |      116 |        0 |       16 |        0 |    100% |           |
| finance/models/investment\_account.py                      |      223 |        2 |       40 |        0 |     99% |  482, 537 |
| finance/models/other\_asset.py                             |       77 |        0 |        2 |        0 |    100% |           |
| finance/models/saving\_account.py                          |       73 |        0 |       12 |        0 |    100% |           |
| finance/notifications.py                                   |       56 |        0 |       28 |        0 |    100% |           |
| finance/services/\_\_init\_\_.py                           |        0 |        0 |        0 |        0 |    100% |           |
| finance/services/history.py                                |       37 |        0 |       12 |        0 |    100% |           |
| finance/services/interest.py                               |       46 |        0 |       16 |        0 |    100% |           |
| finance/services/market\_data.py                           |      144 |        5 |       40 |        5 |     95% |57, 60-61, 79, 159-\>168, 165-\>168, 215 |
| finance/services/performance.py                            |      115 |        0 |       42 |        0 |    100% |           |
| finance/signals.py                                         |       34 |        0 |       10 |        0 |    100% |           |
| finance/urls.py                                            |        8 |        0 |        0 |        0 |    100% |           |
| finance/utils.py                                           |       28 |        1 |       14 |        1 |     95% |        31 |
| finance/views.py                                           |        8 |        0 |        0 |        0 |    100% |           |
| finance/views/\_\_init\_\_.py                              |       10 |        0 |        0 |        0 |    100% |           |
| finance/views/api\_views.py                                |      123 |        1 |       38 |        1 |     99% |       137 |
| finance/views/chart\_views.py                              |      128 |        1 |       54 |        4 |     97% |44, 118-\>98, 269-\>276, 281-\>288 |
| finance/views/crud\_views.py                               |       29 |        0 |        6 |        0 |    100% |           |
| finance/views/csv\_views.py                                |      263 |       15 |      112 |       16 |     92% |53-\>79, 60-64, 67-\>54, 72-76, 80-81, 91-\>90, 118-\>150, 129-\>128, 166-\>309, 224-\>251, 267-\>258, 269-\>258, 271-\>258, 314-\>528, 355-\>352, 412-\>359, 447, 450-453, 468-471, 486 |
| finance/views/euro\_fund\_views.py                         |       29 |        0 |        2 |        0 |    100% |           |
| finance/views/index\_views.py                              |       90 |        0 |       30 |        2 |     98% |104-\>106, 121-\>123 |
| finance/views/investment\_views.py                         |      158 |        6 |       38 |        4 |     95% |101, 309, 425, 438-439, 447 |
| finance/views/live\_price\_views.py                        |       24 |        0 |        4 |        0 |    100% |           |
| finance/views/other\_asset\_views.py                       |       74 |        0 |       12 |        0 |    100% |           |
| finance/views/saving\_views.py                             |       62 |        1 |       10 |        1 |     97% |        88 |
| finance/views/update\_views.py                             |      117 |        9 |       60 |        5 |     90% |135-\>319, 184-\>175, 198-201, 209-212, 303 |
| notifications/\_\_init\_\_.py                              |        0 |        0 |        0 |        0 |    100% |           |
| notifications/admin.py                                     |       11 |        0 |        0 |        0 |    100% |           |
| notifications/apps.py                                      |       15 |        0 |        0 |        0 |    100% |           |
| notifications/checks.py                                    |       37 |        0 |        8 |        0 |    100% |           |
| notifications/context\_processors.py                       |        6 |        0 |        2 |        0 |    100% |           |
| notifications/forms.py                                     |       39 |        0 |       12 |        0 |    100% |           |
| notifications/models.py                                    |       75 |        1 |        6 |        0 |     99% |        92 |
| notifications/receivers.py                                 |       14 |        0 |        0 |        0 |    100% |           |
| notifications/registry.py                                  |       89 |        0 |       24 |        0 |    100% |           |
| notifications/services.py                                  |      181 |        1 |       76 |        2 |     99% |62, 325-\>318 |
| notifications/urls.py                                      |        9 |        0 |        0 |        0 |    100% |           |
| notifications/views.py                                     |      106 |        0 |       24 |        1 |     99% |   45-\>48 |
| property/\_\_init\_\_.py                                   |        0 |        0 |        0 |        0 |    100% |           |
| property/admin.py                                          |      135 |        2 |        0 |        0 |     99% |  135, 165 |
| property/apps.py                                           |        4 |        0 |        0 |        0 |    100% |           |
| property/context\_processors.py                            |        7 |        0 |        2 |        0 |    100% |           |
| property/forms.py                                          |      287 |        1 |       64 |        5 |     98% |289-\>295, 292-\>295, 297-\>exit, 364-\>366, 672 |
| property/models/\_\_init\_\_.py                            |        7 |        0 |        0 |        0 |    100% |           |
| property/models/asset.py                                   |      435 |        9 |       90 |        8 |     97% |131, 139, 153, 626, 669, 676, 792, 902, 1250 |
| property/models/fiscal.py                                  |       18 |        0 |        0 |        0 |    100% |           |
| property/models/lease.py                                   |      138 |        0 |       10 |        0 |    100% |           |
| property/models/ledger.py                                  |      190 |        3 |       48 |        1 |     98% |378, 551-552 |
| property/models/management.py                              |       32 |        3 |        0 |        0 |     91% | 77-78, 85 |
| property/models/scpi.py                                    |      233 |        3 |       74 |        4 |     98% |373, 496-\>513, 506-509, 514-\>520 |
| property/notifications.py                                  |       52 |        0 |       18 |        0 |    100% |           |
| property/services/\_\_init\_\_.py                          |        0 |        0 |        0 |        0 |    100% |           |
| property/services/capital\_gain.py                         |      113 |        0 |       28 |        0 |    100% |           |
| property/services/cashflow.py                              |       75 |        0 |       20 |        1 |     99% | 155-\>162 |
| property/services/checks.py                                |      108 |        0 |       28 |        0 |    100% |           |
| property/services/dvf\_estimation.py                       |       87 |        0 |       24 |        0 |    100% |           |
| property/services/energy.py                                |       44 |        0 |       10 |        0 |    100% |           |
| property/services/geocoding.py                             |       81 |        0 |       18 |        0 |    100% |           |
| property/services/history.py                               |       14 |        0 |        0 |        0 |    100% |           |
| property/services/ledger\_csv.py                           |      109 |        0 |       36 |        0 |    100% |           |
| property/services/lmnp\_pdf.py                             |      129 |        3 |       20 |        2 |     97% |220-221, 386 |
| property/services/lmnp\_rules.py                           |       33 |        0 |        4 |        0 |    100% |           |
| property/services/lmnp\_snapshot.py                        |       48 |        2 |       24 |        2 |     94% |    44, 51 |
| property/services/lmnp\_sources.py                         |       10 |        0 |        0 |        0 |    100% |           |
| property/services/loans.py                                 |      128 |        0 |       40 |        0 |    100% |           |
| property/services/monthly\_flows.py                        |       40 |        0 |        8 |        0 |    100% |           |
| property/services/rent\_revision.py                        |      130 |        2 |       38 |        2 |     98% |  171, 184 |
| property/services/report.py                                |       48 |        1 |       24 |        1 |     97% |        90 |
| property/services/scpi.py                                  |       99 |        7 |       42 |        8 |     89% |40-\>43, 48-57, 62-\>36, 81-\>87, 104-\>108, 117, 120-\>130, 157 |
| property/services/tax\_lmnp.py                             |      496 |        4 |      154 |        3 |     99% |501-\>509, 508, 648-649, 661 |
| property/templatetags/\_\_init\_\_.py                      |        0 |        0 |        0 |        0 |    100% |           |
| property/templatetags/lmnp\_sources.py                     |       12 |        0 |        2 |        0 |    100% |           |
| property/urls.py                                           |        7 |        0 |        0 |        0 |    100% |           |
| property/utils/\_\_init\_\_.py                             |        5 |        0 |        0 |        0 |    100% |           |
| property/utils/date\_utils.py                              |       39 |        5 |       10 |        3 |     80% |70-72, 74, 76 |
| property/utils/loan\_utils.py                              |      119 |        0 |       28 |        1 |     99% | 254-\>280 |
| property/utils/progression.py                              |       21 |        0 |        6 |        0 |    100% |           |
| property/utils/recurrence\_utils.py                        |       32 |        0 |       16 |        0 |    100% |           |
| property/views/\_\_init\_\_.py                             |       18 |        0 |        0 |        0 |    100% |           |
| property/views/api\_views.py                               |       86 |        0 |       22 |        1 |     99% |   46-\>50 |
| property/views/check\_views.py                             |      148 |        0 |       54 |        0 |    100% |           |
| property/views/crud\_views.py                              |      211 |        3 |       68 |        4 |     97% |206, 273-\>308, 356-357, 372-\>376 |
| property/views/csv\_views.py                               |       69 |        0 |       18 |        0 |    100% |           |
| property/views/detail\_views.py                            |      301 |        4 |       56 |        4 |     98% |294, 296, 336-\>341, 467, 538 |
| property/views/edit\_views.py                              |      143 |       13 |       48 |        7 |     90% |88, 143-144, 150-151, 166-\>158, 173-176, 183, 192, 238-241 |
| property/views/fiscal\_views.py                            |      160 |        0 |       36 |        1 |     99% |   71-\>63 |
| property/views/index\_views.py                             |       70 |        0 |       20 |        2 |     98% |22-\>21, 56-\>60 |
| property/views/loans\_views.py                             |       26 |        0 |        4 |        0 |    100% |           |
| property/views/rent\_revision\_views.py                    |       30 |        0 |        6 |        0 |    100% |           |
| property/views/resale\_views.py                            |       21 |        0 |        2 |        0 |    100% |           |
| property/views/scpi\_views.py                              |      194 |       11 |       66 |        4 |     92% |60-73, 92, 357-360, 394 |
| rental/\_\_init\_\_.py                                     |        0 |        0 |        0 |        0 |    100% |           |
| rental/application\_views.py                               |       75 |        0 |       18 |        0 |    100% |           |
| rental/apps.py                                             |       11 |        0 |        0 |        0 |    100% |           |
| rental/charges\_views.py                                   |       73 |        0 |       14 |        0 |    100% |           |
| rental/departure\_views.py                                 |       73 |        0 |       10 |        0 |    100% |           |
| rental/emails.py                                           |       47 |        0 |        8 |        0 |    100% |           |
| rental/forms.py                                            |       68 |        0 |        6 |        0 |    100% |           |
| rental/inventory\_views.py                                 |      108 |        0 |       16 |        0 |    100% |           |
| rental/jobs.py                                             |       33 |        0 |       14 |        0 |    100% |           |
| rental/models.py                                           |      194 |        0 |        2 |        0 |    100% |           |
| rental/notifications.py                                    |       93 |        0 |       36 |        0 |    100% |           |
| rental/parsing.py                                          |       27 |        0 |        6 |        0 |    100% |           |
| rental/rules.py                                            |       54 |        0 |       16 |        0 |    100% |           |
| rental/services/\_\_init\_\_.py                            |        0 |        0 |        0 |        0 |    100% |           |
| rental/services/applications.py                            |       17 |        0 |        4 |        0 |    100% |           |
| rental/services/charges.py                                 |      116 |        0 |       30 |        1 |     99% |   52-\>54 |
| rental/services/compliance.py                              |      144 |        0 |       54 |        0 |    100% |           |
| rental/services/dashboard.py                               |       47 |        0 |        8 |        0 |    100% |           |
| rental/services/departure.py                               |      124 |        0 |       28 |        0 |    100% |           |
| rental/services/documenso.py                               |       41 |        0 |        6 |        0 |    100% |           |
| rental/services/inventories.py                             |       99 |        0 |       26 |        0 |    100% |           |
| rental/services/landlord.py                                |       19 |        0 |        2 |        0 |    100% |           |
| rental/services/lease\_pdf.py                              |       98 |        0 |       26 |        0 |    100% |           |
| rental/services/move\_in.py                                |       24 |        0 |        2 |        0 |    100% |           |
| rental/services/payments.py                                |      115 |        0 |       26 |        0 |    100% |           |
| rental/services/receipts.py                                |       53 |        0 |        4 |        0 |    100% |           |
| rental/services/sending.py                                 |       40 |        0 |       12 |        0 |    100% |           |
| rental/services/signature.py                               |      114 |        0 |       24 |        0 |    100% |           |
| rental/signature\_views.py                                 |       59 |        0 |        6 |        0 |    100% |           |
| rental/uploads.py                                          |       18 |        0 |        2 |        0 |    100% |           |
| rental/urls.py                                             |        9 |        0 |        0 |        0 |    100% |           |
| rental/views.py                                            |      148 |        0 |       34 |        0 |    100% |           |
| **TOTAL**                                                  | **14345** |  **145** | **3478** |  **126** | **98%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/Aohzan/glad/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/Aohzan/glad/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/Aohzan/glad/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/Aohzan/glad/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2FAohzan%2Fglad%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/Aohzan/glad/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.