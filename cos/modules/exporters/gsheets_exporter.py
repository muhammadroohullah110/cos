"""Google Sheets exporter via a service account.

Why a service account (not OAuth): a sellable desktop app cannot ship a
verified Google OAuth client for every buyer. A service account lets each
user create their own free credential in ~2 minutes and share one sheet
with it — no OAuth consent-screen verification, no COS-hosted secrets.

Setup wizard (surfaced in the dashboard):
  1. Google Cloud Console -> create project -> enable Google Sheets API.
  2. Create a Service Account -> add a JSON key -> download it.
  3. In Settings, select that JSON file (stored under credentials/).
  4. Create/open a Google Sheet and SHARE it (Editor) with the service
     account's client_email (shown in Settings after the file is loaded).
  5. Paste the sheet URL. Done.

Failures raise SheetsAuthError with a plain-language hint so a non-technical
user knows which wizard step to revisit.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from cos.core.config import APP_DIR, CosConfig
from cos.core.contracts import Lead
from cos.core.errors import ExportError, SheetsAuthError
from cos.modules.exporters.base import ROW_FIELDS, Exporter

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def service_account_email(credentials_file: str | Path) -> str | None:
    """Read the client_email from a service-account JSON (shown in the wizard
    so the user knows which address to share their sheet with)."""
    try:
        data = json.loads(Path(credentials_file).read_text(encoding="utf-8"))
        return data.get("client_email")
    except (OSError, json.JSONDecodeError):
        return None


def extract_sheet_id(url_or_id: str) -> str | None:
    if not url_or_id:
        return None
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9\-_]+)", url_or_id)
    if m:
        return m.group(1)
    if re.fullmatch(r"[a-zA-Z0-9\-_]{20,}", url_or_id.strip()):
        return url_or_id.strip()
    return None


class GSheetsExporter(Exporter):
    name = "gsheets"

    def __init__(self, config: CosConfig):
        self.creds_file = config.export.gsheets_credentials_file
        self.sheet_ref = config.export.gsheets_spreadsheet_url

    def _resolve_creds_path(self) -> Path:
        if not self.creds_file:
            raise SheetsAuthError("no service-account JSON configured")
        path = Path(self.creds_file)
        if not path.is_absolute():
            path = APP_DIR / path
        if not path.exists():
            raise SheetsAuthError(f"credentials file not found: {path}")
        return path

    def export(self, run_id: str, leads: list[Lead]) -> str:
        try:
            import gspread
            from google.oauth2.service_account import Credentials
        except ImportError as exc:                              # pragma: no cover
            raise ExportError(
                "Google Sheets support is not installed.",
                hint="Run the installer again, or `pip install gspread google-auth`.",
            ) from exc

        sheet_id = extract_sheet_id(self.sheet_ref or "")
        if not sheet_id:
            raise SheetsAuthError("no valid Google Sheet URL configured")

        creds_path = self._resolve_creds_path()
        try:
            creds = Credentials.from_service_account_file(str(creds_path), scopes=SCOPES)
            client = gspread.authorize(creds)
            spreadsheet = client.open_by_key(sheet_id)
        except Exception as exc:                                # noqa: BLE001
            raise SheetsAuthError(
                f"could not open the Google Sheet: {exc}",
                hint=("Check that the sheet is shared (Editor) with the service "
                      "account email shown in Settings, and the URL is correct."),
            ) from exc

        try:
            worksheet = spreadsheet.sheet1
            worksheet.clear()
            rows = [ROW_FIELDS] + [[r[f] for f in ROW_FIELDS]
                                   for r in self.rows(leads)]
            worksheet.update(rows, value_input_option="RAW")
            return spreadsheet.url
        except Exception as exc:                                # noqa: BLE001
            raise ExportError(f"could not write rows to the sheet: {exc}") from exc
