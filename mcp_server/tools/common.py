"""Helpers of the write tools: they fill the forms of the application.

A write tool fills the form of the matching page of the application
(restricted to the changed fields for the updates), so the data goes through
the same validation, and the form errors are sent back to the model.
"""

import datetime
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db import models
from djmoney.money import Money

from base.models import household_members
from base.services.ownership import ownerships_of
from mcp_server.server import ToolInputError, current_key


def save_form(form: forms.BaseModelForm):
    """Save *form*, or raise its errors for the model."""
    if not form.is_valid():
        raise ValidationError(
            {field: list(errors) for field, errors in form.errors.items()}
        )
    return form.save()


def money_data(name: str, amount: Decimal, currency: str) -> dict:
    """Form data of a MoneyField (amount and currency sub-fields)."""
    return {f"{name}_0": str(amount), f"{name}_1": currency}


def field_data(name: str, value) -> dict:
    """Form data of one model field value."""
    if isinstance(value, Money):
        return money_data(name, value.amount, str(value.currency))
    if isinstance(value, bool):
        return {name: "on"} if value else {}
    if isinstance(value, datetime.date):
        return {name: value.isoformat()}
    if isinstance(value, models.Model):
        return {name: str(value.pk)}
    if isinstance(value, list | tuple):
        return {name: [str(item) for item in value]}
    return {name: "" if value is None else str(value)}


def _current(instance, name: str):
    """Value of the field *name* of *instance*, as a form takes it."""
    field = instance._meta.get_field(name)
    if field.many_to_many:
        return list(getattr(instance, name).values_list("pk", flat=True))
    return getattr(instance, name)


def edit_with_form(
    instance,
    form_class: type[forms.ModelForm],
    changes: dict,
    extra: dict | None = None,
    **kwargs,
):
    """Save *instance* through *form_class*, the form of its edit page (new or
    existing instance), filled with its current values and the *changes*
    (None: unchanged), plus the *extra* form data (the owners…)."""
    data = dict(extra or {})
    for name in form_class._meta.fields or ():
        value = changes.get(name)
        data.update(
            field_data(name, _current(instance, name) if value is None else value)
        )
    return save_form(form_class(data, instance=instance, **kwargs))


def update_fields(instance, fields: dict, form=forms.ModelForm):
    """Save *instance* with the new values of *fields* (None: unchanged)
    through a form of *form* restricted to those fields."""
    form_class = forms.modelform_factory(type(instance), form=form, fields=list(fields))
    data = {}
    for name, value in fields.items():
        data.update(
            field_data(name, getattr(instance, name) if value is None else value)
        )
    return save_form(form_class(data, instance=instance))


def owners_data(owner_ids: list[int] | None, asset=None) -> dict:
    """Form data of the owners of an asset: the household members
    *owner_ids*; by default, the current owners of an existing *asset*, else
    the owner of the API key."""
    if not owner_ids and asset is not None and asset.pk:
        owner_ids = sorted({row.user_id for row in ownerships_of(asset)})
    if not owner_ids:
        key = current_key.get()
        if key is None:
            raise ToolInputError("Give the owners of the asset.")
        owner_ids = [key.user_id]
    members = set(household_members().values_list("pk", flat=True))
    if unknown := sorted(set(owner_ids) - members):
        raise ToolInputError(
            f"Not household members: {unknown}; see list_household_members."
        )
    return {"owners": [str(pk) for pk in owner_ids]}


def day_of(value: datetime.date) -> datetime.date:
    return value.date() if isinstance(value, datetime.datetime) else value


def confirm_delete(
    instance: models.Model, name: str, described: dict, confirm: bool
) -> dict:
    """Delete *instance* when *confirm*, else only describe it under *name*,
    so that the model shows it to the user first."""
    if confirm:
        instance.delete()
    return {"deleted": confirm, name: described}
