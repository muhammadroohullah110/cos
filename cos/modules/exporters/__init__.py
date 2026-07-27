from cos.modules.exporters.base import Exporter, lead_to_row, ROW_FIELDS


def create_exporter(name: str, config):
    """Factory — the one place that knows which exporters exist."""
    if name == "csv":
        from cos.modules.exporters.csv_exporter import CsvExporter
        return CsvExporter(config)
    if name in ("gsheets", "google_sheets"):
        from cos.modules.exporters.gsheets_exporter import GSheetsExporter
        return GSheetsExporter(config)
    raise ValueError(f"unknown exporter: {name!r}")


__all__ = ["Exporter", "create_exporter", "lead_to_row", "ROW_FIELDS"]
