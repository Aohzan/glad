"""Yearly budget of the household."""

from typing import Literal

from django.db.models import ProtectedError

from budget.forms import BudgetCategoryForm
from budget.models import BudgetCategory, BudgetLine, BudgetYear
from budget.services.comparison import with_previous
from budget.services.summary import BudgetNode, build_budget
from mcp_server.serializers import decimal, money, ref, to_json
from mcp_server.server import ToolInputError, glad_tool
from mcp_server.tools.common import confirm_delete, edit_with_form


def _node(node: BudgetNode) -> dict:
    row = {
        "label": node.label,
        "source": node.source,
        "total": decimal(node.total),
    }
    if node.line is not None:
        row["line_id"] = node.line.pk
    if node.person:
        row["person"] = node.person
    if node.previous is not None:
        row["previous_year"] = decimal(node.previous)
    if node.children:
        row["children"] = [_node(child) for child in node.children]
    return row


@glad_tool()
def get_budget(year: int) -> dict:
    """Budget of a year for the whole household: resources, expenses and
    savings as a tree of categories (yearly amounts, budget lines and the
    flows computed from the accounts and properties), the key indicators,
    and the totals of the previous year with the inflation of the year."""
    budget_year = BudgetYear.objects.filter(year=year).first()
    if budget_year is None:
        years = list(BudgetYear.objects.values_list("year", flat=True))
        raise ToolInputError(f"No budget for {year}. Budget years: {years}.")
    summary = build_budget(budget_year)
    previous, inflation = with_previous(summary)
    return {
        "year": year,
        "currency": summary.currency,
        "notes": budget_year.notes,
        "indicators": to_json(summary.indicators),
        "previous_indicators": to_json(previous),
        "inflation_pct": to_json(inflation),
        "resources": [_node(node) for node in summary.resources],
        "expenses": [_node(node) for node in summary.expenses],
        "savings": [_node(node) for node in summary.savings],
        "balance": _node(summary.balance) if summary.balance else None,
    }


@glad_tool(write=True, destructive=True)
def delete_budget_line(line_id: int, confirm: bool = False) -> dict:
    """Delete a line of a budget (see line_id in get_budget). Without
    *confirm*, only describe it: show it to the user and call again with
    confirm=true once they agree."""
    line = BudgetLine.objects.select_related("budget_year", "category", "person").get(
        pk=line_id
    )
    described = {
        "id": line.pk,
        "year": line.budget_year.year,
        "category": ref(line.category),
        "label": line.label,
        "amount": money(line.amount),
        "person": ref(line.person),
    }
    return confirm_delete(line, "line", described, confirm)


def _category(category: BudgetCategory) -> dict:
    return {
        "id": category.pk,
        "name": category.name,
        "kind": category.kind,
        "parent_id": category.parent_id,
        "position": category.position,
        "counts_as_debt": category.counts_as_debt,
    }


@glad_tool(write=True)
def save_budget_category(
    category_id: int | None = None,
    name: str | None = None,
    kind: Literal["income", "expense", "saving"] | None = None,
    parent_id: int | Literal[""] | None = None,
    position: int | None = None,
    counts_as_debt: bool | None = None,
) -> dict:
    """Add a budget category, or change the category *category_id* (see
    list_budget_categories); the arguments left out keep their value. A
    sub-category takes the kind of its *parent_id* ("" moves it to the top
    level); the tree has at most 3 levels. *position* orders the categories
    of a level; *counts_as_debt* marks expenses that repay a debt."""
    category = (
        BudgetCategory.objects.get(pk=category_id) if category_id else BudgetCategory()
    )
    if category.pk is None and not name:
        raise ToolInputError("Give the name of the new category.")
    saved = edit_with_form(
        category,
        BudgetCategoryForm,
        {
            "name": name,
            "kind": kind,
            "parent": parent_id,
            "position": position,
            "counts_as_debt": counts_as_debt,
        },
    )
    return _category(saved)


@glad_tool(write=True, destructive=True)
def delete_budget_category(category_id: int, confirm: bool = False) -> dict:
    """Delete a budget category that holds neither sub-categories nor budget
    lines. Without *confirm*, only describe it: show it to the user and call
    again with confirm=true once they agree."""
    category = BudgetCategory.objects.get(pk=category_id)
    try:
        return confirm_delete(category, "category", _category(category), confirm)
    except ProtectedError as exc:
        raise ToolInputError(
            "This category still holds sub-categories or budget lines: move or "
            "delete them first."
        ) from exc
