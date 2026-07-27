"""Phase 3 tests: contact-detail patterns (pure) and the enricher driven by
an httpx MockTransport (no real network)."""

import httpx

from cos.core.config import CosConfig
from cos.core.contracts import BusinessRecord, EnrichmentStatus, Lead
from cos.modules.enricher import Enricher
from cos.modules.enricher.patterns import (
    find_contact_links,
    find_emails,
    find_socials,
    find_whatsapp,
)


# -- patterns (no network) --------------------------------------------------

def test_find_emails_plain_and_obfuscated_and_junk():
    html = """
      <a href="mailto:Info@Clinic.PK">mail</a>
      contact us: hello (at) clinic (dot) com
      <img src="logo@2x.png"> tracking@sentry.io
    """
    emails = find_emails(html)
    assert "info@clinic.pk" in emails
    assert "hello@clinic.com" in emails
    assert not any("sentry" in e or "@2x" in e for e in emails)


def test_find_whatsapp():
    assert find_whatsapp('<a href="https://wa.me/923001234567">chat</a>') \
        == "https://wa.me/923001234567"
    assert find_whatsapp('<a href="https://api.whatsapp.com/send?phone=923001234567">x</a>') \
        == "https://wa.me/923001234567"
    assert find_whatsapp("<p>no whatsapp here</p>") is None


def test_find_whatsapp_ignores_empty_share_button():
    # a "share on WhatsApp" widget has no contact number
    assert find_whatsapp('<a href="https://wa.me/?text=Hello">share</a>') is None


def test_find_socials_ignores_login_and_share_pages():
    html = """
      <a href="https://instagram.com/accounts/login/">login</a>
      <a href="https://facebook.com/sharer/sharer.php?u=x">share</a>
      <a href="https://twitter.com/intent/tweet">tweet</a>
      <a href="https://facebook.com/realclinic">real</a>
    """
    socials = find_socials(html, "https://clinic.pk")
    assert socials == {"facebook": "https://facebook.com/realclinic"}


def test_find_socials_dedupes_by_platform():
    html = """
      <a href="https://facebook.com/clinic">fb</a>
      <a href="https://www.facebook.com/clinic/posts">fb2</a>
      <a href="https://instagram.com/clinic?hl=en">ig</a>
      <a href="https://x.com/clinic">x</a>
    """
    socials = find_socials(html, "https://clinic.pk")
    assert socials["facebook"] == "https://facebook.com/clinic"
    assert socials["instagram"] == "https://instagram.com/clinic"
    assert socials["twitter"] == "https://x.com/clinic"


def test_find_contact_links_same_site_only():
    html = """
      <a href="/contact-us">contact</a>
      <a href="https://other.com/about">external about</a>
      <a href="/services">services</a>
    """
    links = find_contact_links(html, "https://clinic.pk/")
    assert links == ["https://clinic.pk/contact-us"]


# -- enricher with mock transport -------------------------------------------

def _mock_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.rstrip("/") == "https://good.pk":
            return httpx.Response(200, headers={"content-type": "text/html"}, text="""
                <html><body>
                  <a href="/contact">Contact</a>
                  <a href="https://instagram.com/good">ig</a>
                </body></html>""")
        if url == "https://good.pk/contact":
            return httpx.Response(200, headers={"content-type": "text/html"}, text="""
                <html><body>
                  <a href="mailto:owner@good.pk">email</a>
                  <a href="https://wa.me/923009998877">wa</a>
                </body></html>""")
        if "boom.pk" in url:
            raise httpx.ConnectError("refused")
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def _enricher():
    cfg = CosConfig()
    cfg.enricher.concurrency = 4
    cfg.enricher.max_pages_per_site = 2
    return Enricher(cfg, transport=_mock_transport())


def test_enricher_collects_across_home_and_contact_page():
    lead = Lead(business=BusinessRecord(place_id="p1", name="Good",
                                        website="https://good.pk"))
    (out,) = list(_enricher().enrich_many([lead]))
    assert out.enrichment.status == EnrichmentStatus.DONE
    assert "owner@good.pk" in out.enrichment.emails
    assert out.enrichment.whatsapp == "https://wa.me/923009998877"
    assert out.enrichment.socials.get("instagram") == "https://instagram.com/good"


def test_enricher_marks_no_website():
    lead = Lead(business=BusinessRecord(place_id="p2", name="NoSite"))
    (out,) = list(_enricher().enrich_many([lead]))
    assert out.enrichment.status == EnrichmentStatus.NO_WEBSITE


def test_enricher_failure_is_isolated():
    leads = [
        Lead(business=BusinessRecord(place_id="a", name="Good", website="https://good.pk")),
        Lead(business=BusinessRecord(place_id="b", name="Boom", website="https://boom.pk")),
    ]
    results = {l.business.place_id: l for l in _enricher().enrich_many(leads)}
    assert results["a"].enrichment.status == EnrichmentStatus.DONE
    assert results["b"].enrichment.status == EnrichmentStatus.FAILED   # did not crash run
