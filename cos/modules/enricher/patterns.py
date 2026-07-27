"""Contact-detail extraction patterns shared by the enricher.

Kept separate from the network code so parsing is unit-testable against
saved HTML without any HTTP.
"""

from __future__ import annotations

import re
from html import unescape
from urllib.parse import urljoin, urlparse

# Email: standard-ish, then filtered against junk below.
EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.IGNORECASE)

# WhatsApp click-to-chat with a REAL number: wa.me/<digits> or
# api.whatsapp.com/send?phone=<digits>. Excludes empty "share" buttons
# like wa.me/?text=... which carry no contact number.
WHATSAPP_RE = re.compile(
    r"(?:https?:)?//"
    r"(?:wa\.me/\+?(\d{7,15})"
    r"|api\.whatsapp\.com/send\?phone=\+?(\d{7,15}))",
    re.IGNORECASE)

# Obfuscated "name [at] domain [dot] com" style.
#
# The "at"/"dot" words MUST be standalone tokens (\bat\b / \bdot\b) or
# bracketed — otherwise ordinary words like "tre-at-ment" and "d-at-aLayer"
# in page text / minified JS get mangled into fake emails. This strictness
# is deliberate: for outreach, a false email is worse than a missed one.
OBFUSCATED_RE = re.compile(
    r"([a-zA-Z0-9._%+\-]+)"
    r"\s*(?:[\[\(]\s*)?(?:@|\bat\b)(?:\s*[\]\)])?\s*"        # at
    r"([a-zA-Z0-9\-]+)"                                       # single domain label
    r"\s*(?:[\[\(]\s*)?(?:\bdot\b)(?:\s*[\]\)])?\s*"          # dot (word only)
    r"([a-zA-Z]{2,})",                                        # tld
    re.IGNORECASE)

SOCIAL_HOSTS = {
    "facebook.com": "facebook", "fb.com": "facebook",
    "instagram.com": "instagram",
    "twitter.com": "twitter", "x.com": "twitter",
    "linkedin.com": "linkedin",
    "youtube.com": "youtube", "youtu.be": "youtube",
    "tiktok.com": "tiktok",
    "t.me": "telegram", "telegram.me": "telegram",
    "pinterest.com": "pinterest",
}

# Emails we never want: asset filenames, placeholders, and third-party
# platform/CDN/tooling domains that show up in page source but are never a
# business's real contact address.
_EMAIL_JUNK = re.compile(
    r"(\.(png|jpe?g|gif|webp|svg|css|js|mp4|woff2?|ico)$|"
    r"@2x|placeholder|your-?email|example\.(com|org)|"
    r"\b(sentry|wixpress|parastorage|wixstatic|gravatar|rankmath|"
    r"schema|w3|googleapis|gstatic|cloudflare|jsdelivr|unpkg|"
    r"cloudfront|shopify|squarespace|mysite)\.)", re.IGNORECASE)

# Domain labels that indicate the match is code, not a real address.
_CODE_LOCALPART = re.compile(r"[^a-zA-Z0-9._%+\-]")

# Links that usually lead to a contact/about page (crawled one hop deeper).
CONTACT_HINTS = ("contact", "about", "reach", "connect", "get-in-touch",
                 "kontakt", "impressum")


def _is_plausible_email(email: str) -> bool:
    if not (5 <= len(email) <= 60) or email.count("@") != 1:
        return False
    local, _, domain = email.partition("@")
    if not (1 <= len(local) <= 40) or local.startswith(".") or ".." in email:
        return False
    if "." not in domain or len(domain) > 40:
        return False
    return not _EMAIL_JUNK.search(email)


def find_emails(html: str) -> list[str]:
    text = unescape(html)
    found: dict[str, None] = {}
    for match in EMAIL_RE.findall(text):
        email = match.strip().lower().rstrip(".")
        if _is_plausible_email(email):
            found.setdefault(email)
    for user, domain, tld in OBFUSCATED_RE.findall(text):
        email = f"{user}@{domain}.{tld}".lower()
        if _is_plausible_email(email):
            found.setdefault(email)
    return list(found)


def find_whatsapp(html: str) -> str | None:
    match = WHATSAPP_RE.search(unescape(html))
    if not match:
        return None
    number = match.group(1) or match.group(2)
    return f"https://wa.me/{number}"


# Non-profile paths on social hosts: login walls, share/intent widgets,
# platform chrome. These are not a business's actual page.
_SOCIAL_JUNK_PATH = re.compile(
    r"^/?(accounts/login|login|sharer|share|intent|home|help|about|"
    r"privacy|policies|tr\b|plugins|dialog|oauth|signup|explore|hashtag)",
    re.IGNORECASE)


def find_socials(html: str, base_url: str) -> dict[str, str]:
    socials: dict[str, str] = {}
    for href in re.findall(r"href=[\"']([^\"']+)[\"']", html, re.IGNORECASE):
        url = urljoin(base_url, href)
        parsed = urlparse(url)
        host = parsed.netloc.lower().removeprefix("www.")
        for domain, platform in SOCIAL_HOSTS.items():
            if host == domain or host.endswith("." + domain):
                path = parsed.path.strip("/")
                if not path or _SOCIAL_JUNK_PATH.match(parsed.path):
                    continue                    # login/share page, not a profile
                socials.setdefault(platform, url.split("?")[0])
    return socials


def find_contact_links(html: str, base_url: str) -> list[str]:
    """Same-site links whose path/text hints at a contact/about page."""
    base_host = urlparse(base_url).netloc.lower().removeprefix("www.")
    out: dict[str, None] = {}
    for href in re.findall(r"href=[\"']([^\"']+)[\"']", html, re.IGNORECASE):
        url = urljoin(base_url, href)
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            continue
        if parsed.netloc.lower().removeprefix("www.") != base_host:
            continue
        if any(hint in url.lower() for hint in CONTACT_HINTS):
            out.setdefault(url.split("#")[0])
    return list(out)
