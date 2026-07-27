"""Selector Healer — the mechanic for the bike.

When Google changes its DOM, the Extractor's per-field miss rate spikes.
This module takes the drifting fields plus a few sample HTML captures and
asks the AI to propose replacement CSS-selector rules for selectors.yaml.

It never writes the file itself — it returns a proposal the user reviews and
applies (a selectors change is a config change, so it stays a manual step).
"""

from __future__ import annotations

import json
import logging

import yaml

from cos.core.config import CosConfig
from cos.modules.extractor.extractor import SELECTORS_PATH
from cos.ai.provider import AiProvider

log = logging.getLogger("cos.ai.healer")

# Only fields with at least this miss rate are considered "drifting".
DRIFT_THRESHOLD = 0.6
# Trim each HTML sample so prompts stay affordable.
MAX_HTML_CHARS = 12000


class SelectorHealer:
    def __init__(self, config: CosConfig):
        self._provider = AiProvider(config)

    @property
    def ready(self) -> bool:
        return self._provider.ready

    def drifting_fields(self, drift_report: dict[str, float]) -> list[str]:
        return [f for f, rate in drift_report.items() if rate >= DRIFT_THRESHOLD]

    def propose(self, drift_report: dict[str, float],
                html_samples: list[str]) -> dict | None:
        """Return {field: [rule, ...]} proposed replacements, or None."""
        if not self._provider.ready:
            return None
        fields = self.drifting_fields(drift_report)
        if not fields or not html_samples:
            return None

        current = yaml.safe_load(SELECTORS_PATH.read_text(encoding="utf-8"))
        samples = "\n\n---PAGE---\n\n".join(h[:MAX_HTML_CHARS] for h in html_samples[:2])

        system = (
            "You repair CSS selector rules for a Google Maps place-page scraper. "
            "Given the current failing rules and sample HTML, propose new rules "
            "for the listed fields. Each rule is an object with keys: selector "
            "(CSS), attr ('text' or an attribute name), and optional regex "
            "(group 1 = value). Reply ONLY with a JSON object mapping each field "
            "to an array of 1-3 rule objects, best first. No prose.")
        prompt = (
            f"Fields needing repair: {fields}\n\n"
            f"Current rules for those fields: "
            f"{json.dumps({f: current['fields'].get(f) for f in fields})}\n\n"
            f"Sample HTML:\n{samples}")

        out = self._provider.complete(system, prompt, max_tokens=1500)
        if not out:
            return None
        try:
            start, end = out.find("{"), out.rfind("}")
            proposal = json.loads(out[start:end + 1])
        except (ValueError, json.JSONDecodeError):
            log.info("could not parse healer proposal")
            return None

        # keep only known fields with well-formed rules
        clean = {}
        for field in fields:
            rules = proposal.get(field)
            if isinstance(rules, list) and all(
                    isinstance(r, dict) and "selector" in r for r in rules):
                clean[field] = rules
        return clean or None

    def apply(self, proposal: dict) -> None:
        """Merge a reviewed proposal into selectors.yaml and bump the version.
        Called only after the user approves the proposal."""
        data = yaml.safe_load(SELECTORS_PATH.read_text(encoding="utf-8"))
        for field, rules in proposal.items():
            data["fields"][field] = rules
        data["version"] = int(data.get("version", 0)) + 1
        SELECTORS_PATH.write_text(yaml.safe_dump(data, sort_keys=False),
                                  encoding="utf-8")
