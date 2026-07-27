"""Validator: cleans and normalizes BusinessRecords before storage.

- normalizes phone numbers to E.164 (region guessed from the search
  location's country when Google didn't already show +XX format)
- rejects junk records (no name / obviously broken)

Dedupe itself happens in storage via the (run_id, place_id) primary key;
the validator's job is making records comparable and clean.
"""

from __future__ import annotations

import logging

import phonenumbers

from cos.core.contracts import BusinessRecord

log = logging.getLogger("cos.validator")


class Validator:
    def __init__(self, default_region: str | None = None):
        """default_region: ISO 3166-1 alpha-2 (e.g. "PK") used for numbers
        written without a country prefix."""
        self.default_region = default_region

    def clean(self, record: BusinessRecord) -> BusinessRecord | None:
        if not record.name or len(record.name.strip()) < 2:
            return None
        record.name = record.name.strip()

        if record.phone:
            record.phone = record.phone.strip()
            record.phone_e164 = self._to_e164(record.phone)

        if record.website:
            record.website = record.website.strip()
            # Maps sometimes wraps outbound links; keep only real http(s) URLs
            if not record.website.startswith(("http://", "https://")):
                record.website = "https://" + record.website

        return record

    def _to_e164(self, phone: str) -> str | None:
        try:
            parsed = phonenumbers.parse(phone, self.default_region)
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(
                    parsed, phonenumbers.PhoneNumberFormat.E164)
        except phonenumbers.NumberParseException:
            pass
        return None


# Common country names -> ISO alpha-2, for phone-region guessing. Numbers
# already written with +XX never need this; unknown countries just skip
# E.164 normalization instead of failing.
_COUNTRY_REGIONS = {
    "pakistan": "PK", "india": "IN", "bangladesh": "BD", "united kingdom": "GB",
    "uk": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
    "united states": "US", "usa": "US", "us": "US", "america": "US",
    "canada": "CA", "australia": "AU", "new zealand": "NZ", "ireland": "IE",
    "uae": "AE", "united arab emirates": "AE", "dubai": "AE", "saudi arabia": "SA",
    "qatar": "QA", "kuwait": "KW", "bahrain": "BH", "oman": "OM",
    "germany": "DE", "france": "FR", "spain": "ES", "italy": "IT",
    "netherlands": "NL", "belgium": "BE", "portugal": "PT", "poland": "PL",
    "turkey": "TR", "türkiye": "TR", "egypt": "EG", "south africa": "ZA",
    "nigeria": "NG", "kenya": "KE", "malaysia": "MY", "singapore": "SG",
    "indonesia": "ID", "philippines": "PH", "thailand": "TH", "japan": "JP",
    "china": "CN", "south korea": "KR", "brazil": "BR", "mexico": "MX",
    "argentina": "AR", "sweden": "SE", "norway": "NO", "denmark": "DK",
    "finland": "FI", "switzerland": "CH", "austria": "AT", "greece": "GR",
    "iran": "IR", "iraq": "IQ", "afghanistan": "AF", "sri lanka": "LK", "nepal": "NP",
}


def region_from_location(location_text: str) -> str | None:
    """Best-effort country guess from the location string ("Karachi, Pakistan"
    -> "PK"). Checks the last comma-separated part first, then the whole
    string. Returns None when unknown (numbers must then carry their own +XX)."""
    parts = [p.strip().lower() for p in location_text.split(",")]
    for candidate in (parts[-1], location_text.strip().lower()):
        if candidate in _COUNTRY_REGIONS:
            return _COUNTRY_REGIONS[candidate]
    return None
