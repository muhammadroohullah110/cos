"""Typed errors with user-friendly messages.

COS is a product for non-technical users: every error that can reach the
dashboard carries a plain-language `user_message` and a `hint` telling the
user what to do about it.
"""

from __future__ import annotations


class CosError(Exception):
    """Base for all COS errors."""

    user_message: str = "Something went wrong."
    hint: str = "Check the run log for details, then try again."

    def __init__(self, detail: str = "", *,
                 user_message: str | None = None,
                 hint: str | None = None):
        super().__init__(detail or self.user_message)
        self.detail = detail
        if user_message:
            self.user_message = user_message
        if hint:
            self.hint = hint

    def to_dict(self) -> dict:
        return {
            "error": type(self).__name__,
            "user_message": self.user_message,
            "hint": self.hint,
            "detail": self.detail,
        }


class ConfigError(CosError):
    user_message = "There is a problem with the configuration."
    hint = "Open Settings and check the highlighted values, or restore config.yaml defaults."


class GeocodeError(CosError):
    user_message = "Could not find that location on the map."
    hint = "Check the spelling of the city/area, or try adding the country (e.g. 'Karachi, Pakistan')."


class FetchBlockedError(CosError):
    user_message = "Google is temporarily limiting requests from this computer."
    hint = "Wait 15-30 minutes and try again. Using smaller runs also helps."


class FetchError(CosError):
    user_message = "Could not load results from Google Maps."
    hint = "Check your internet connection and try again."


class ExtractionDriftError(CosError):
    user_message = "Google Maps changed its page layout, so COS could not read the results."
    hint = "Update COS, or run the Selector Healer from Settings if you have an AI key configured."


class EnrichmentError(CosError):
    user_message = "Could not collect extra contact details from a business website."
    hint = "This does not stop the run — the business is kept without the extra details."


class ExportError(CosError):
    user_message = "The results were scraped but could not be exported."
    hint = "Your data is safe in the local database. Fix the export settings and export again from the Results page."


class SheetsAuthError(ExportError):
    user_message = "Google Sheets connection is not set up correctly."
    hint = "Open Settings > Google Sheets and follow the connection wizard again."


class StorageError(CosError):
    user_message = "Could not read or write the local database."
    hint = "Make sure the COS folder is not read-only and your disk is not full."
