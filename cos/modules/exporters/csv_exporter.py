"""CSV exporter — the always-works target. No credentials, no network.

Writes UTF-8 with BOM so the file opens cleanly in Excel (which otherwise
mangles non-ASCII business names).
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from cos.core.config import APP_DIR, CosConfig
from cos.core.contracts import Lead
from cos.core.errors import ExportError
from cos.modules.exporters.base import ROW_FIELDS, Exporter


class CsvExporter(Exporter):
    name = "csv"

    def __init__(self, config: CosConfig):
        self.out_dir = (APP_DIR / config.export.csv_dir)

    def export(self, run_id: str, leads: list[Lead]) -> str:
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            path = self.out_dir / f"cos-{run_id}-{stamp}.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=ROW_FIELDS)
                writer.writeheader()
                writer.writerows(self.rows(leads))
            return str(path)
        except OSError as exc:
            raise ExportError(f"could not write CSV: {exc}") from exc
