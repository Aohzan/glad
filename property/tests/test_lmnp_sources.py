"""The LMNP help page and the links to the legal sources."""

import pytest
from django.template import Context, Template
from django.urls import reverse

from property.services.lmnp_sources import SOURCES


def _render(code: str) -> str:
    return Template("{% load lmnp_sources %}" + code).render(Context())


def test_a_source_with_a_url_is_a_link():
    html = _render('{% source "boi_amt_20_10" "§ 240" %}')
    assert 'href="https://bofip.impots.gouv.fr/doctrine/BOI-BIC-AMT-20-10"' in html
    assert ">BOI-BIC-AMT-20-10 § 240</a>" in html
    assert 'rel="noopener noreferrer"' in html


def test_a_source_without_a_url_is_plain_text():
    assert _render('{% source "cgi_156" "I 1° ter" %}').startswith("<span")


def test_an_unknown_source_fails():
    with pytest.raises(KeyError):
        _render('{% source "nope" %}')


def test_every_source_is_https():
    assert all(not s.url or s.url.startswith("https://") for s in SOURCES.values())


@pytest.mark.django_db
def test_the_help_page_lists_the_rules(admin_client):
    response = admin_client.get(reverse("property:lmnp_help"))
    content = response.content.decode()
    assert response.status_code == 200
    assert "BOI-BIC-CHAMP-40-20 § 58" in content
    assert SOURCES["cgi_39c"].url in content
