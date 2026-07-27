"""Phase 4 tests: row mapping, CSV exporter, and Google Sheets helpers
(no real Google API calls)."""

import csv

import pytest

from cos.core.config import CosConfig
from cos.core.contracts import BusinessRecord, Enrichment, GeoPoint, Lead
from cos.core.errors import SheetsAuthError
from cos.modules.exporters import create_exporter, lead_to_row, ROW_FIELDS
from cos.modules.exporters.gsheets_exporter import (
    GSheetsExporter,
    extract_sheet_id,
    service_account_email,
)


def _lead():
    return Lead(
        business=BusinessRecord(
            place_id="p1", name="Bright Smile", category="Dental clinic",
            phone="+92 21 111", phone_e164="+9221111", website="https://x.pk",
            address="Karachi", rating=4.7, review_count=120,
            coords=GeoPoint(lat=24.8, lng=67.0), source_url="https://maps/x",
            keyword="dentist"),
        enrichment=Enrichment(emails=["a@x.pk", "b@x.pk"], whatsapp="https://wa.me/1",
                              socials={"facebook": "https://fb.com/x"}),
    )


# -- row mapping ------------------------------------------------------------

def test_lead_to_row_shape_and_values():
    row = lead_to_row(_lead())
    assert set(row.keys()) == set(ROW_FIELDS)
    assert row["name"] == "Bright Smile"
    assert row["email"] == "a@x.pk"
    assert row["extra_emails"] == "b@x.pk"
    assert row["facebook"] == "https://fb.com/x"
    assert row["latitude"] == "24.8"


# -- CSV --------------------------------------------------------------------

def test_csv_exporter_writes_file(tmp_path):
    cfg = CosConfig()
    exporter = create_exporter("csv", cfg)
    exporter.out_dir = tmp_path                 # redirect output

    path = exporter.export("run1", [_lead(), _lead()])
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    assert rows[0]["name"] == "Bright Smile"
    assert rows[0]["whatsapp"] == "https://wa.me/1"


# -- Google Sheets helpers --------------------------------------------------

def test_extract_sheet_id_from_url_and_bare_id():
    url = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit#gid=0"
    assert extract_sheet_id(url) == "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"
    assert extract_sheet_id("1AbCdEfGhIjKlMnOpQrStUvWxYz012345") == "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"
    assert extract_sheet_id("not a sheet") is None
    assert extract_sheet_id("") is None


def test_service_account_email_reads_json(tmp_path):
    creds = tmp_path / "sa.json"
    creds.write_text('{"client_email": "cos@proj.iam.gserviceaccount.com"}')
    assert service_account_email(creds) == "cos@proj.iam.gserviceaccount.com"
    assert service_account_email(tmp_path / "missing.json") is None


def test_gsheets_export_raises_friendly_error_without_config():
    exporter = GSheetsExporter(CosConfig())     # no creds / sheet configured
    with pytest.raises(SheetsAuthError) as exc:
        exporter.export("run1", [_lead()])
    assert exc.value.hint                        # carries a user-facing hint
