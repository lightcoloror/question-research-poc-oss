"""Use ARW's offline provenance rules on claim-bound, reviewed QRP records."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

try:
    from research_workflow.source_independence import assess_source_independence
except ModuleNotFoundError as exc:
    if exc.name not in {"research_workflow", "research_workflow.source_independence"}:
        raise
    # Basic project operations are available without the optional topic extra.
    # A missing provenance engine can never satisfy a high-risk delivery gate.
    assess_source_independence = None

Row = dict[str, Any]
GATE = "high_risk_source_independence"
ACTION = "为每项高风险主张核实两条不同原始来源的支持证据，保留反证并单独复核。"
# These are the only extra fields carried through the existing bridge notes.
ORIGIN_FIELDS = (
    "original_url", "origin_url", "upstream_url", "canonical_url", "syndicated_from",
    "original_source_id", "origin_source_id", "parent_source_id", "upstream_source_id",
    "origin_id", "press_release_id", "dataset_id", "artifact_id", "artifact_sha256",
    "content_hash", "doi",
)


def is_ai_synthesis(notes: str) -> bool:
    normalized = notes.lower()
    return any(marker in normalized for marker in ("ai synthesis", "ai-synthesis", "machine-generated synthesis", "model synthesis", "模型综合", "ai生成综合"))


def high_risk(claim: Row) -> bool:
    return (str(claim.get("risk_level") or "").strip().lower() == "high"
            or bool(re.search(r"\brisk_level\s*[:：]\s*high\b", str(claim.get("notes") or ""), re.I)))


def _with_notes(row: Row) -> Row:
    # ARW imports already store source details as key/value lines. Do not
    # reinterpret a publisher, search engine, or quoted text as a lineage ID.
    result = dict(row)
    for line in str(row.get("notes") or "").splitlines():
        key, _, value = line.partition(":")
        if key in {"arw_snippet_json", "arw_quote_context_json"}:
            try:
                excerpt = json.loads(value)
            except (ValueError, RecursionError):
                continue
            if isinstance(excerpt, str) and excerpt.strip():
                result.setdefault(key.removeprefix("arw_").removesuffix("_json"), excerpt)
        elif (key in ORIGIN_FIELDS or key in {"arw_source_id", "snippet"}) and value.strip():
            result.setdefault(key, value.strip())
    return result


def claim_independence(claims: list[Row], sources: list[Row], evidence: list[Row]) -> dict[str, Row]:
    """Assess each claim separately, never promote a candidate or context card."""
    source_index: dict[str, Row] = {}
    ambiguous: set[str] = set()
    aliases: dict[str, str] = {}
    for source in sources:
        sid = str(source.get("id") or "")
        item = _with_notes(source)
        if sid and source_index.setdefault(sid, item) != item:
            ambiguous.add(sid)
        if isinstance(item.get("arw_source_id"), str) and item["arw_source_id"]:
            aliases[item["arw_source_id"]] = sid
    for sid in ambiguous:
        source_index.pop(sid)

    def resolve_ids(item: Row) -> None:
        for field in ORIGIN_FIELDS:
            if field.endswith("_source_id") and isinstance(item.get(field), str):
                item[field] = aliases.get(item[field], item[field])

    for source in source_index.values():
        resolve_ids(source)

    grouped: dict[str, list[Row]] = defaultdict(list)
    for row in evidence:
        if row.get("status") != "verified" or row.get("relation") not in {"supports", "contradicts"}:
            continue
        # The local review decision, not an imported direction, is authoritative.
        if is_ai_synthesis(str(row.get("notes") or "")) or row.get("ai_synthesis") is True:
            continue
        if source_index.get(str(row.get("source_id")), {}).get("quality") == "poor":
            continue
        item = _with_notes(row)
        resolve_ids(item)
        item["support_direction"] = row["relation"]
        item["quote_or_paraphrase"] = row.get("quote_or_note")
        grouped[str(row.get("claim_id") or "")].append(item)

    results = {}
    for claim in claims:
        cid = str(claim.get("id") or "")
        if assess_source_independence is None:
            results[cid] = {"status": "engine_unavailable", "support_count": 0}
            continue
        results[cid] = assess_source_independence(
            grouped.get(cid, []) if cid else [], source_index, claim=str(claim.get("text") or ""),
        )
    return results
