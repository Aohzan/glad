# AI assistants (MCP)

Glad serves an [MCP](https://modelcontextprotocol.io) server at `<APP_URL>/mcp`, so that an AI assistant (Claude Code, Claude Desktop, Cursor…) can analyse the data, check it and enter new values. Each adult of the household creates their keys in **Settings › MCP access**.

## Keys

- A key is shown once, at its creation; only its SHA-256 hash is stored. It reads `glad_<prefix>_<secret>`, and the prefix listed in the settings identifies it.
- A key is **read-only** by default. With **Allow writing**, the client also sees the write tools; a read-only key neither lists nor calls them.
- A key sees the data of the whole household, as its owner does in the application. It stops working when it is disabled or deleted, when its owner is deactivated, or when its owner becomes a child of the household.
- Every tool call is logged with its arguments and result; the settings show the 50 latest calls of the user.

The client sends the key in the `Authorization: Bearer` header, for example with Claude Code:

```sh
claude mcp add --transport http glad https://glad.example.com/mcp --header "Authorization: Bearer glad_…"
```

Claude Desktop and Cursor take the same URL and header in their MCP configuration. The connectors of claude.ai and of the mobile application require OAuth, which Glad does not offer.

Serve the application over HTTPS: the reverse proxy must also protect `/mcp` and the uploads under `/mcp/upload/`, which the Django HTTPS redirect does not cover.

## Tools

### Read

| Tool | What it returns |
| --- | --- |
| `get_net_worth` | Net worth, its changes, every asset by class with the total and share of each class, the loans, the share of each member, and the assets in another currency (not converted) |
| `get_net_worth_history` | Net worth by asset class over a period, one point per month, week or day |
| `get_allocation` | Assets by class and by liquidity; the assets worth less than nothing are summed apart |
| `get_upcoming_deadlines` | Loan ends, rent revisions, lease ends, notices, DPE, account milestones… |
| `get_pending_checks` | Recurring ledger entries not checked yet, rent arrears, lease checklist issues |
| `list_household_members` | Members of the household, for the owners of an asset and the person of a budget line |
| `list_accounts`, `get_account` | Savings, investment accounts and other assets: holder, values (with their id), deposits, holdings, XIRR (or why it is missing), deposit ceiling |
| `get_holding` | A holding with its history of values and trades, and the yearly rates of a euro fund |
| `list_account_types` | Types of savings and investment accounts |
| `get_data_quality_issues` | Holdings without asset class or ISIN, accounts without deposit, savings without rate, ceilings exceeded |
| `list_properties`, `get_property` | Values, latest valuations, loans, management mandates, median monthly flows, leases, ledger totals of the year |
| `get_loan` | A loan and its installments over a period, from its amortization table or computed from its terms |
| `get_property_ledger` | Income and expenses of a property between two dates, by category and by occurrence |
| `get_lmnp_summary` | LMNP figures, cerfa boxes and checklist of a property for a year |
| `get_amortization` | LMNP amortization of a property: setup, immobilisations with their linked ledger entries, yearly schedule, expenses that can be linked |
| `list_leases`, `get_lease` | Terms, tenants and guarantors, next IRL revision, documents, rent periods, payments, arrears and checklist |
| `list_documents` | Documents of a lease, a property or a rental application, with their end of validity |
| `list_scpis`, `get_scpi` | SCPI funds: investments, invested amount, values, capital gain, dividends and yield, share prices |
| `get_budget`, `list_budget_categories` | Budget of a year with the previous year, budget categories |

### Write

| Domain | Tools |
| --- | --- |
| Accounts | `create_account`, `update_account` (closing or sale included), `add_account_value`, `delete_account_value`, `add_account_deposit`, `update_deposit`, `delete_deposit` |
| Holdings | `add_holding`, `update_holding`, `delete_holding`, `add_holding_value` (value at a date, cash unchanged), `record_trade` (cash updated unless `update_cash` is false), `delete_holding_history`, `save_euro_fund_rate`, `delete_euro_fund_rate` |
| Properties | `update_property` (purchase, LMNP start, DPE, sale), `add_property_value`, `delete_property_value`, `save_management_mandate`, `delete_management_mandate` |
| Loans | `save_loan`, `delete_loan`, `set_loan_schedule` (amortization table read from the bank, or computed from the terms) |
| Ledger | `add_ledger_entry`, `update_ledger_entry`, `delete_ledger_entry`, `check_ledger_occurrence`, `uncheck_ledger_occurrence`, `update_ledger_occurrence`, `delete_ledger_occurrence` (this one or this one and the later ones) |
| Leases | `update_lease`, `apply_rent_revision`, `give_notice`, `close_lease`, `save_lease_party`, `delete_lease_party` |
| Documents | `prepare_document_upload`, `update_document`, `delete_document` |
| LMNP | `initialize_amortization`, `save_amortization_asset`, `delete_amortization_asset` |
| SCPI | `add_scpi_dividend`, `update_scpi_dividend`, `delete_scpi_dividend`, `add_scpi_share_price`, `save_scpi_investment` (sale included), `add_scpi_theoretical_value` |
| Budget | `save_budget_line`, `delete_budget_line`, `save_budget_category`, `delete_budget_category` |

The descriptions of the tools, which the assistant reads, give their arguments and rules.

### Documents

The file of a document never goes through the assistant:

1. `prepare_document_upload` checks the lease, property or rental application, the kind of document (an insurance certificate, a diagnostic…), its title and its end of validity, and returns an upload URL `<APP_URL>/mcp/upload/<token>` with a ready `curl` command.
2. The client posts the file there, as the multipart field `file`: `curl -F 'file=@certificate.pdf' <url>`. The token is the only credential of this request: it works once, within 15 minutes, and only while the key that prepared it can still write. The file follows the rules of the application (PDF, JPEG, PNG, WebP or HEIC, 20 MB at most); a refused file leaves the token usable for another try.

The upload is logged with the other calls of the key. Without `APP_URL`, the URL follows the host the client used.

The write tools fill the same forms as the pages of the application (restricted to the changed fields for the updates), so the data goes through the same validation, and the errors go back to the assistant. The destructive tools (the deletions, `close_lease`, `set_loan_schedule` and `initialize_amortization`, which replace data) first describe what they would remove, act only when called again with `confirm=true`, and are flagged as destructive so that the client asks you first. Changing or deleting a deposit keeps the balance value it created when it was entered.

Amounts are rounded to the cent and percentages to 2 decimals, both as strings; dates are plain ISO dates.

Names, notes and descriptions entered in the application reach the assistant as they are: an assistant allowed to write may act on text planted in them, so give write access only to the assistants you watch.
