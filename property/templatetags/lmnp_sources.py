"""``{% source "boi_amt_20_10" "§ 240" %}``: a legal source of an LMNP rule."""

from django import template
from django.utils.html import format_html
from django.utils.safestring import SafeString

from property.services.lmnp_sources import SOURCES

register = template.Library()


@register.simple_tag
def source(key: str, detail: str = "") -> SafeString:
    """The source *key* of ``SOURCES``, followed by *detail* (a paragraph),
    as a link when it has a URL. An unknown key raises a KeyError, so that a
    typo fails the tests that render the page."""
    cited = SOURCES[key]
    label = f"{cited.label} {detail}".strip()
    if not cited.url:
        return format_html('<span title="{}">{}</span>', cited.title, label)
    return format_html(
        '<a href="{}" target="_blank" rel="noopener noreferrer" title="{}">{}</a>',
        cited.url,
        cited.title,
        label,
    )
