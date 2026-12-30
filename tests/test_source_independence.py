from __future__ import annotations

import json

import pytest

from question_research_poc import source_independence
from question_research_poc.ai_research_bridge import import_ai_research_result
from question_research_poc.completeness_audit import audit_research_completeness
from question_research_poc.final_answer import export_final_answer
from question_research_poc.orchestrator import (
    add_claim, add_evidence, add_source, init_project, list_records, review_evidence,
)
from question_research_poc.research_gaps import analyze_research_gaps
from question_research_poc.research_plan import build_research_plan
from question_research_poc.source_independence import GATE, claim_independence
from question_research_poc.workflow_engine import (
    audit_research_gates, route_research_task, run_multi_perspective_review, run_reader_persona_review,
)


requires_engine = pytest.mark.skipif(
    source_independence.assess_source_independence is None,
    reason="The installed AI Research Workflow has no source independence engine",
)


CLAIM = "白塔港本季完成了三轮航道测量。"
ORIGINAL = CLAIM + "水文组在退潮前沿两列红色浮标布点，原始记录附有夜班船长的手写批注。"
SEPARATE = CLAIM + "导航站导出独立记录的声呐轨迹，逐次校验三条航线，数据归档于南区机房。"


def project(root, *, risk="high"):
    init_project(root, "航道测了几次？")
    return add_claim(root, text=CLAIM, notes=f"risk_level: {risk}\nverdict: supported")


def record(root, claim, text, path, *, relation="supports", status="verified"):
    source = add_source(root, title="船运月报", url=f"https://{path}.example/news", quality="good")
    card = add_evidence(root, claim_id=claim.id, source_id=source.id, quote_or_note=text, relation=relation)
    if status != "candidate":
        review_evidence(root, evidence_id=card.id, status=status, reviewer="synthetic-fixture")
    return card


@requires_engine
def test_real_delivery_gate_stops_mirrors_and_recovers_after_new_evidence(tmp_path):
    claim = project(tmp_path)
    record(tmp_path, claim, ORIGINAL, "east")
    record(tmp_path, claim, "快讯。" + ORIGINAL, "syndicate")
    route_research_task(tmp_path)
    build_research_plan(tmp_path)
    run_multi_perspective_review(tmp_path)
    run_reader_persona_review(tmp_path)
    audit_research_gates(tmp_path)  # writes the two required workflow notes

    gate = audit_research_gates(tmp_path, target_stage="final_answer")
    assert not gate["can_proceed"] and [g["id"] for g in gate["blockers"]] == [GATE]
    step, = [s for s in gate["next_steps"] if s["gate_id"] == GATE]
    assert step["requires_human_confirmation"] and not step["can_agent_execute"]
    stale = {"claim_quality": [{"claim_id": claim.id, "source_diversity": 8}]}
    gaps = analyze_research_gaps(tmp_path, ai_quality=stale)
    assert any(g["record_id"] == claim.id and g["priority"] == "P0" for g in gaps["gaps"])
    result = export_final_answer(tmp_path)
    assert result["blocked"] and not result["exported"] and result["blocking_gates"] == [GATE]
    assert not (tmp_path / "exports/final-answer/final-answer.md").exists()
    draft = export_final_answer(tmp_path, tmp_path / "preview", allow_incomplete=True)
    assert not draft["ready_for_answer"] and draft["human_review_required"]
    assert "Status: incomplete_export" in (tmp_path / "preview/final-answer.md").read_text("utf8")

    record(tmp_path, claim, SEPARATE, "separate")
    assert audit_research_gates(tmp_path, target_stage="final_answer")["ok"]
    passed = export_final_answer(tmp_path)
    assert passed["ready_for_answer"] and passed["exported"]
    audit = json.loads((tmp_path / "exports/final-answer/completeness-audit.json").read_text("utf8"))
    lineage = audit["source_independence"][claim.id]
    assert lineage["support_count"] == 2 and lineage["source_count"] == 3
    assert len(list_records(tmp_path, "evidence")) == 3


@pytest.mark.parametrize(("relation", "status"), [
    ("contradicts", "verified"), ("context", "verified"), ("unknown", "verified"),
    ("supports", "candidate"), ("supports", "rejected"),
])
@requires_engine
def test_only_verified_support_for_this_claim_counts(tmp_path, relation, status):
    claim = project(tmp_path)
    record(tmp_path, claim, ORIGINAL, "east")
    record(tmp_path, claim, SEPARATE, "west", relation=relation, status=status)
    other = add_claim(tmp_path, text="港内水位符合要求。")
    record(tmp_path, other, SEPARATE, "other")
    result = audit_research_completeness(tmp_path)
    assert not result["ready_for_answer"] and GATE in result["blocking_gates"]
    lineage = result["source_independence"][claim.id]
    assert lineage["support_count"] == 1
    assert lineage["independent_counter_count"] == int(relation == "contradicts")
    assert len(list_records(tmp_path, "evidence")) == 3


@pytest.mark.parametrize("parent", [None, "original_url", "parent_source_id", "press_release_id"])
@requires_engine
def test_bridge_keeps_distinct_documents_and_maps_explicit_lineage(tmp_path, parent):
    init_project(tmp_path, "船运记录")
    sources = [{"id": s, "title": "同一标题", "url": f"https://{s}.example/notes", "quality": "good"}
               for s in ("east", "west")]
    if parent == "parent_source_id":
        sources[1]["provider_metadata"] = {parent: "east"}
    elif parent == "original_url":
        sources[1][parent] = sources[0]["url"]
    elif parent:
        for row in sources:
            row["provider_metadata"] = {parent: "release-099"}
    report = {
        "sources": sources,
        "claims": [{"id": "c", "text": CLAIM, "risk_level": "high", "evidence_ids": ["a", "b"]}],
        "evidence": [{"id": e, "source_id": s, "quote": t, "support_direction": "supported"}
                     for e, s, t in [("a", "east", ORIGINAL), ("b", "west", SEPARATE)]],
    }
    imported = import_ai_research_result(tmp_path, report)
    assert imported["counts"] == {"claims": 1, "sources": 2, "evidence": 2}
    assert import_ai_research_result(tmp_path, report)["counts"] == dict.fromkeys(imported["counts"], 0)
    assert GATE in audit_research_completeness(tmp_path)["blocking_gates"]
    for card in imported["imported_evidence"]:
        assert card["status"] == "candidate"
        review_evidence(tmp_path, evidence_id=card["id"], status="verified", reviewer="synthetic-fixture")
    result = export_final_answer(tmp_path)
    assert result["ready_for_answer"] is (parent is None)
    assert (GATE in result["blocking_gates"]) is (parent is not None)


def test_unavailable_engine_fails_closed_only_where_independence_is_required(tmp_path, monkeypatch):
    monkeypatch.setattr(source_independence, "assess_source_independence", None)
    for risk in ["high", "normal"]:
        root = tmp_path / risk
        claim = project(root, risk=risk)
        record(root, claim, ORIGINAL, "east")
        record(root, claim, SEPARATE, "west")
        audit = audit_research_completeness(root)
        assert audit["source_independence"][claim.id]["status"] == "engine_unavailable"
        assert audit["ready_for_answer"] is (risk == "normal")


def test_rejected_or_unbound_source_never_resolves_another_claim():
    claims = [{"id": "x", "text": CLAIM}, {"id": "z", "text": CLAIM}]
    evidence = [{"id": "e", "claim_id": "x", "source_id": "a", "status": "verified",
                 "relation": "supports", "quote_or_note": ORIGINAL}]
    for sources in ([], [{"id": "a", "title": "A"}, {"id": "a", "title": "B"}]):
        result = claim_independence(claims, sources, evidence)
        assert result["x"]["support_count"] == result["z"]["support_count"] == 0


@requires_engine
def test_normal_risk_warns_without_rewriting_or_rejecting_evidence(tmp_path):
    claim = project(tmp_path, risk="normal")
    record(tmp_path, claim, ORIGINAL, "east")
    record(tmp_path, claim, ORIGINAL, "west")
    before = list_records(tmp_path, "evidence")
    result = audit_research_completeness(tmp_path)
    assert result["ready_for_answer"] and not result["blocking_gates"]
    assert any(item["item_type"] == "shared_origin" for item in result["items"])
    assert list_records(tmp_path, "evidence") == before


@requires_engine
def test_rejected_counter_cannot_clear_the_counter_search_gap(tmp_path):
    claim = project(tmp_path)
    record(tmp_path, claim, ORIGINAL, "east")
    record(tmp_path, claim, SEPARATE, "west", relation="contradicts", status="rejected")
    audit = audit_research_completeness(tmp_path)
    assert audit["coverage"]["claims_with_counter_or_context"] == 1  # historical v1 search coverage
    assert audit["source_independence"][claim.id]["independent_counter_count"] == 0
    assert any(row["type"] == "counter_evidence_gap" for row in analyze_research_gaps(tmp_path)["gaps"])


@requires_engine
def test_source_quality_and_the_local_review_decision_are_binding():
    sources = [{"id": "a", "quality": "good"}, {"id": "b", "quality": "poor"}]
    evidence = [{"id": sid, "source_id": sid, "status": "verified", "claim_id": "c",
                 "relation": "supports", "quote_or_note": text} for sid, text in [("a", ORIGINAL), ("b", SEPARATE)]]
    claims = [{"id": "c", "text": CLAIM}]
    assert claim_independence(claims, sources, evidence)["c"]["support_count"] == 1
    sources[1]["quality"] = "good"
    evidence[1]["notes"] = "machine-generated synthesis"
    assert claim_independence(claims, sources, evidence)["c"]["support_count"] == 1
    evidence[1].update(notes="", relation="contradicts", support_direction="supported")
    result = claim_independence(claims, sources, evidence)["c"]
    assert result["support_count"] == result["independent_counter_count"] == 1


@requires_engine
def test_pair_uses_the_same_allowlist_as_the_offline_engine():
    from research_workflow.source_independence import ORIGIN_FIELDS

    assert set(source_independence.ORIGIN_FIELDS) == set(ORIGIN_FIELDS)
