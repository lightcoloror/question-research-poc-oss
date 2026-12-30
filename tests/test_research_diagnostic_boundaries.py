"""Real local cache, bridge, log and traceback paths with synthetic transports."""
from __future__ import annotations

import hashlib
import json
import subprocess
import traceback
from pathlib import Path

import pytest

from question_research_poc import ai_research_bridge as ai
from question_research_poc import bridge_runs, cli, research_loop, tool_executor, topic_research, web_fetch_bridge
from question_research_poc.bounded_deep_loop import BoundedDeepLoopError
from question_research_poc.orchestrator import init_project


def marker():
    return "zz" + "local" + str(207)


def assert_private_absent(directory, value):
    files = [file for file in directory.rglob("*") if file.is_file()]
    assert files
    for file in files:
        assert value not in file.name
        if value.encode() in file.read_bytes():
            pytest.fail(f"unmasked test marker in {file.name}")


def test_capture_binds_original_and_redacted_bytes_separately(tmp_path):
    value = marker()
    root = tmp_path / "run"
    url = "https://docs.invalid/page?id=8"
    sample = tmp_path / "source.json"
    data = {"final_url": url, "status": "ok", "content_ok": True, "extracted_text": "original quote",
            "metadata": {"headers": [{"X-API-Key": value}], "token_count": 54}}
    raw = json.dumps(data).encode()
    sample.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    index = tmp_path / "index.json"
    index.write_text(json.dumps({"captures": [{"path": sample.name, "sha256": digest, "url": url}]}),
                     encoding="utf-8")
    args = (root, url, 1, {"max_text_bytes": len(raw), "max_sources": 1}, None, 1)
    first = topic_research._wcf_read(*args, saved_capture_index=index)
    second = topic_research._wcf_read(*args, saved_capture_index=index)
    hit = topic_research._wcf_read(*args)
    cached = root / hit["path"]
    stored = json.loads(cached.read_bytes())
    assert stored["extracted_text"] == data["extracted_text"] and stored["metadata"]["token_count"] == 54
    assert first["sha256"] == second["sha256"] == hit["sha256"] == hashlib.sha256(cached.read_bytes()).hexdigest()
    ledger = json.loads((root / "acquisition-ledger.json").read_bytes())
    assert ledger["bytes_read"] == len(raw) and len(ledger["saved_imports"]) == 1
    assert ledger["saved_imports"][0]["sha256"] == digest and sample.read_bytes() == raw
    assert not ledger["requests"] and hit["cache_hit"]
    assert_private_absent(root, value)
    cached.write_bytes(raw)
    with pytest.raises(BoundedDeepLoopError, match="not bound"):
        topic_research._wcf_read(*args)
    assert cached.read_bytes() == raw


def test_private_acquisition_url_never_enters_budget_ledger(tmp_path):
    with pytest.raises(BoundedDeepLoopError) as raised:
        topic_research._wcf_read(tmp_path, "https://docs.invalid/?api%5Fkey=" + marker(), 1, {}, None, 1)
    assert raised.value.code == "public_url_required"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("fail", [True, False])
def test_fetch_caches_and_legacy_run_do_not_record_private_url(tmp_path, monkeypatch, fail):
    value = marker()
    url = "https://docs.invalid/?token=" + value + "&page=2"

    def fake(target, **opts):
        assert target == url
        if fail:
            raise RuntimeError("provider failed token=" + value)
        return {"status": "ok", "text": "public quote", "errors": ["token=" + value],
                "final_url": url, "metadata": {"cookies": {"sid": value}, "source_count": 27}}

    monkeypatch.setattr(web_fetch_bridge, "_run_fetch_command", fake)
    if fail:
        with pytest.raises(RuntimeError, match="recovery:") as caught:
            web_fetch_bridge.fetch_source_content(tmp_path, url=url)
        assert value not in "".join(traceback.format_exception(caught.value))
        assert caught.value.__context__ is None
    else:
        result = web_fetch_bridge.fetch_source_content(tmp_path, url=url)
        assert "public quote" in Path(result["markdown_path"]).read_text(encoding="utf-8")
        assert result["result"]["metadata"]["source_count"] == 27
        assert value not in json.dumps(result)
    assert_private_absent(tmp_path, value)


def test_bridge_update_and_legacy_retry_do_not_mutate_request_or_legacy_file(tmp_path):
    value = marker()
    request = {"query": "公开", "headers": [{"Authorization": "Bearer " + value}], "max_tokens": 12}
    run = bridge_runs.create_bridge_run(tmp_path, tool="search", action="search", request=request)
    path = Path(run["path"])
    assert value not in path.read_text(encoding="utf-8")
    bridge_runs.update_bridge_run(run, status="failed", error="Cookie: sid=" + value, response=request)
    assert value not in json.dumps(run) and value in json.dumps(request)
    assert_private_absent(tmp_path, value)
    legacy = {**run, "request": request}
    path.write_text(json.dumps(legacy), encoding="utf-8")
    original = path.read_bytes()
    retry = bridge_runs.retry_bridge_run_plan(tmp_path, run["id"])
    assert retry["request"]["max_tokens"] == 12 and retry["execute"] is False
    assert value not in json.dumps(retry) and path.read_bytes() == original


def test_tool_diagnostic_files_and_timeout(tmp_path, monkeypatch):
    value = marker()
    command = "example --api-key " + value + " --limit 3"
    monkeypatch.setattr(tool_executor, "_read_registry", lambda p: {
        "tools": {"ai-research-workflow": {"health_check": {"command": command}}}})

    def fake(args, **opts):
        assert args[-1] == command
        return subprocess.CompletedProcess(args, 7, json.dumps({"apiKey": value, "count": 8}), "token=" + value)

    monkeypatch.setattr(tool_executor.subprocess, "run", fake)
    for folder in (None, tmp_path):
        result = tool_executor.run_local_tool_action("ai-research-workflow", "health", execute=True, project_root=folder)
        assert result["returncode"] == 7 and "--limit 3" in result["command"]
        assert value not in json.dumps(result)
        if folder:
            assert json.loads(Path(result["stdout_path"]).read_bytes())["count"] == 8
        else:
            assert json.loads(result["stdout"])["count"] == 8
    assert_private_absent(tmp_path, value)

    def timeout(args, **opts):
        raise subprocess.TimeoutExpired(args, 2, stderr="token=" + value)

    monkeypatch.setattr(tool_executor.subprocess, "run", timeout)
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        tool_executor.run_local_tool_action("ai-research-workflow", "health", execute=True, project_root=tmp_path)
    assert caught.value.timeout == 2
    assert value not in "".join(traceback.format_exception(caught.value))
    assert value not in repr(caught.value.stderr)
    assert_private_absent(tmp_path, value)


def test_agent_errors_loop_and_cli_keep_actionable_status(tmp_path, monkeypatch, capsys):
    value = marker()
    init_project(tmp_path, "公开问题")

    def crash(*args, **kwargs):
        raise RuntimeError("connection refused, token=" + value)

    monkeypatch.setattr(ai, "_post_json", crash)
    failure = ai.run_ai_research_agent_research(tmp_path, query="query token=" + value, base_url="https://docs.invalid")
    assert not failure["ok"] and "服务未启动" in failure["next_action"]
    assert value not in json.dumps(failure)
    folder = tmp_path / "diagnostics"
    result = research_loop._result(tmp_path, folder, topic="public", status="blocked_bridge_down",
                                   stop_reason="connection refused", preflight={"error": "token=" + value},
                                   rounds=[], gaps=[], latest_job_id="", latest_run_id="",
                                   fallback_used=False, human_review_required=True)
    research_loop._write_loop_artifacts(result, folder)
    assert result["human_review_required"] and not result["verified_evidence_created"]
    assert_private_absent(tmp_path, value)
    monkeypatch.setattr(cli, "_dispatch", crash)
    monkeypatch.setattr(cli, "build_parser", lambda: type("Parser", (), {"parse_args": lambda *args: None})())
    assert cli.main([]) == 1
    error = json.loads(capsys.readouterr().err)
    assert error["ok"] is False and "connection refused" in error["error"]
    assert value not in error["error"]


def test_vane_candidate_markdown_and_json_preserve_public_model_key(tmp_path):
    from question_research_poc import vane_perplexica_bridge as vane

    value = marker()
    plan = {"query": "archive token=" + value, "payload": {"sources": ["web"], "model": {"key": "model-a"}}}
    response = {"message": "source selected, api_key=" + value, "sources": [
        {"title": "public article", "url": "https://docs.invalid/?token=" + value + "&page=4"}]}
    paths = vane._write_vane_artifacts(tmp_path, plan=plan, response=response)
    markdown = Path(paths["markdown_path"]).read_text(encoding="utf-8")
    raw = json.loads(Path(paths["json_path"]).read_bytes())
    assert raw["request"]["model"]["key"] == "model-a" and raw["candidate"] is True
    assert "source selected" in markdown and "public article" in markdown and "&page=4" in markdown
    assert value in response["message"] and value in plan["query"]
    assert_private_absent(tmp_path, value)


def test_agent_success_does_not_republish_live_query_or_event_headers(tmp_path, monkeypatch):
    value = marker()
    init_project(tmp_path, "公开问题")
    query = "archive api_key=" + value
    calls = []

    def post(url, payload, **kwargs):
        calls.append(payload["query"])
        return {"job_id": "job-1", "events_url": "https://docs.invalid/events?token=" + value}

    def poll(accepted, **kwargs):
        assert value in accepted["events_url"]
        return ({"status": "succeeded", "result": {"run_id": "run-1", "token_count": 12}},
                [{"status": "saved", "headers": {"Authorization": "Bearer " + value}}])

    monkeypatch.setattr(ai, "_post_json", post)
    monkeypatch.setattr(ai, "_poll_agent_job", poll)
    result = ai.run_ai_research_agent_research(tmp_path, query=query, base_url="https://docs.invalid")
    assert calls == [query] and result["ok"] and result["result"]["token_count"] == 12
    assert result["run_id"] == "run-1" and result["events"][0]["status"] == "saved"
    assert value not in json.dumps(result)
    assert_private_absent(tmp_path, value)


def test_tool_metadata_sanitized_without_changing_executed_working_directory(tmp_path, monkeypatch):
    value = marker()
    folder = "synthetic/region/token=" + value
    command = "echo synthetic"
    registry = {"tools": {"ai-research-workflow": {"health_check": {"command": command,
                                                                   "working_directory": folder}}}}
    monkeypatch.setattr(tool_executor, "_read_registry", lambda path: registry)
    seen = []

    def execute(args, **options):
        seen.append(options["cwd"])
        return subprocess.CompletedProcess(args, 0, "success", "")

    monkeypatch.setattr(tool_executor.subprocess, "run", execute)
    dry = tool_executor.run_local_tool_action("ai-research-workflow", "health")
    result = tool_executor.run_local_tool_action("ai-research-workflow", "health", execute=True,
                                                 project_root=tmp_path, task_id="public token=" + value)
    assert seen == [folder] and dry["dry_run"] and result["ok"]
    assert value not in json.dumps([dry, result])
    assert_private_absent(tmp_path, value)
