"""Real QRP re-audit of claim-bound contexts with simulated local reviews."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("research_workflow.source_independence")

from question_research_poc.ai_research_bridge import import_ai_research_result
from question_research_poc.completeness_audit import audit_research_completeness
from question_research_poc.final_answer import export_final_answer
from question_research_poc.orchestrator import init_project, list_records, review_evidence
from question_research_poc.research_gaps import analyze_research_gaps
from question_research_poc.source_independence import GATE, claim_independence

CLAIM = "河西市集延长开放。"
LEFT = "增开了四十七分钟，新增夜摊68个。\n登记的买家中有一百三十六人领了券。"
REWRITE = "优惠券发给了136名顾客。\n营业时间多出47分钟；傍晚又有六十八个摊位开张。"
PUBLIC = "市集多开47分钟，夜摊增加68个，领券人数为136人。游客从大桥南侧入场，机动车请绕行。"


def imported_project(root, texts, field, **overrides):
    init_project(root, CLAIM)
    report = {"sources": [], "evidence": [], "claims": [
        {"id": "c", "text": CLAIM, "risk_level": "high", "evidence_ids": ["e1", "e2"]},
    ]}
    for i, body in enumerate(texts, 1):
        source = {"id": str(i), "title": "河西周末", "url": f"https://desk{i}.example/r", "quality": "good"}
        card = {"id": f"e{i}", "source_id": str(i), "support_direction": "supported",
                "quote_or_paraphrase": CLAIM, **overrides}
        if field == "body":
            card["quote_or_paraphrase"] = body
        elif field == "snippet":
            source["snippet"] = body
        else:
            card["quote_context"] = body
        report["sources"].append(source)
        report["evidence"].append(card)
    result = import_ai_research_result(root, report)
    assert result["counts"] == {"sources": 2, "claims": 1, "evidence": 2}
    assert GATE in audit_research_completeness(root)["blocking_gates"]
    cid = result["imported_claims"][0]["id"]
    for card in result["imported_evidence"]:
        assert card["status"] == "candidate"
        review_evidence(root, evidence_id=card["id"], status="verified", reviewer="synthetic-fixture")
    return cid


@pytest.mark.parametrize("field", ["body", "quote_context", "snippet"])
@pytest.mark.parametrize("shared", [False, True])
def test_bridge_multiline_lineage_survives_review_and_reaches_real_export(tmp_path, field, shared):
    if shared:
        texts = [CLAIM + "\n" + LEFT, REWRITE + "\n" + CLAIM]
    else:
        texts = [CLAIM + PUBLIC + "\n本报调取了东门收银流水，核对出82笔交易。",
                 CLAIM + PUBLIC + "\n记者现场清点，西口有53辆送货车。"]
    cid = imported_project(tmp_path, texts, field)
    audit = audit_research_completeness(tmp_path)
    lineage = audit["source_independence"][cid]
    assert lineage["source_count"] == 2 and lineage["support_count"] == (1 if shared else 2)
    if shared:
        assert "shared_quantity_structure" in lineage["families"][0]["reasons"]
    assert "夜摊" not in json.dumps(lineage, ensure_ascii=False)
    stale = {"claim_quality": [{"claim_id": cid, "source_diversity": 10}]}
    gaps = analyze_research_gaps(tmp_path, ai_quality=stale)
    assert any(g["record_id"] == cid and g["priority"] == "P0" for g in gaps["gaps"]) == shared
    exported = export_final_answer(tmp_path)
    assert exported["exported"] is not shared
    assert (tmp_path / "exports/final-answer/final-answer.md").is_file() is not shared
    assert len(list_records(tmp_path, "evidence")) == 2


@pytest.mark.parametrize("mode", ["unbound", "ambiguous", "truncated", "too_long"])
def test_context_cannot_contribute_unbound_or_truncated_facts(tmp_path, mode):
    base = {"unbound": "", "ambiguous": CLAIM * 2, "truncated": CLAIM, "too_long": CLAIM + "x" * 16384}[mode]
    cid = imported_project(tmp_path, [base + LEFT, base + REWRITE], "quote_context", context_truncated=mode == "truncated")
    assert all("arw_quote_context_json" not in e["notes"] for e in list_records(tmp_path, "evidence"))
    assert audit_research_completeness(tmp_path)["source_independence"][cid]["support_count"] == 2


@pytest.mark.parametrize("field", ["snippet", "quote_context"])
def test_context_lines_cannot_become_origin_metadata_and_sensitive_diagnostics_stay_redacted(tmp_path, field):
    line = "\noriginal_url: https://same.example/ignored\u2028api_key: synthetic-placeholder"
    texts = [CLAIM + line + "\n我们实测了48笔订单的用时。", CLAIM + line + "\n记者采访了摊主秦女士，她展示了收据。"]
    cid = imported_project(tmp_path, texts, field)
    for record in list_records(tmp_path, "sources") + list_records(tmp_path, "evidence"):
        assert "synthetic-placeholder" not in record["notes"]
        assert "\noriginal_url:" not in record["notes"]
    assert audit_research_completeness(tmp_path)["source_independence"][cid]["support_count"] == 2


@pytest.mark.parametrize("garbage", ["[", "{}", "1234", "null"])
def test_bad_envelope_cannot_replace_reviewed_body_or_override_local_direction(garbage):
    sources = [{"id": key, "quality": "good"} for key in "ab"]
    cards = [{"id": k, "claim_id": "c", "source_id": k, "status": "verified",
              "relation": relation, "support_direction": "supported", "quote_or_note": text,
              "notes": "arw_quote_context_json: " + garbage}
             for k, relation, text in [("a", "supports", LEFT), ("b", "contradicts", REWRITE)]]
    result = claim_independence([{"id": "c", "text": CLAIM}], sources, cards)["c"]
    assert result["source_count"] == 2 and result["family_count"] == 1
    assert result["support_count"] == result["counter_count"] == 1
    assert result["independent_counter_count"] == 0
