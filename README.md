# Question Research

[English](README.md) · [中文](README.zh-CN.md) · [More Open-Source Tools](https://tuyujia.com.cn/acan/tools.html#repos)

Question Research is a local-first research workspace for organizing questions, sources, claims and evidence. It keeps source collection, human review and answer export as separate steps.

## 30-Second Problem

Moving from raw multi-tool collection to a defensible final answer breaks down in four predictable ways:

1. **Unreviewed excerpts leak into final output**: raw scraped passages slip directly into answers or content briefs without human sign-off.
2. **High-risk claims pass on a single source**: critical assertions ship with one source—or syndicated copies of the same origin.
3. **Unsafe retries & stale-ledger reuse**: rerunning after an unknown external outcome duplicates requests or reuses drifted capture ledgers.
4. **Unredacted diagnostic dumps**: troubleshooting logs accidentally leak sensitive local fields or paths.

`question-research-poc` organizes research around explicit **Questions -> Sources -> Claims -> Reviewed Evidence -> Guarded Exports** (`research-poc` with 101 subcommands + `research-poc-mcp`), supports zero-network 6-artifact hash-bound offline handoffs, enforces two independent reviewed sources for high-risk claims, and redacts diagnostics.

## Architecture

```mermaid
flowchart LR
    A["Question Intake & Planning (init / plan-research)"] --> B["Sources & Saved Captures (add-source / source-inbox)"]
    B --> C["Bounded Deep Loop & Audits (run-bounded-deep-loop / completeness-audit)"]
    C --> D["Human Review & Independence Gate (review-evidence / source_independence)"]
    D --> E["Diagnostic Redaction & Offline Brief (redaction / run-offline-evidence-brief)"]
    E --> F["Guarded Exports & Handoffs (export-final-answer / Obsidian / Logseq / MCP)"]
```

## 1-Line Quickstart

> Installs the base package, generates the 6 hash-bound offline candidate artifacts from the bundled synthetic fixture, and runs the zero-write owner-manifest doctor (`Python 3.11+`, no API keys):

```sh
git clone https://github.com/lightcoloror/question-research-poc-oss.git && cd question-research-poc-oss && python -m pip install . && research-poc run-offline-evidence-brief --fixture tests/fixtures/bounded-deep-loop/synthetic-readiness-question.v1.json --output-root .runtime/offline-brief --closure-run-id public-synthetic-example && python scripts/owner_manifest_doctor.py --tool-id question-research-poc
```

## Key Capabilities & Verified Evidence

- **2 Entrypoints, 101 Subcommands**: `research-poc` and `research-poc-mcp`, including candidate graph review and Obsidian/Logseq handoff exporters.
- **Offline 6-Artifact Projection (`0.1.1`)**: produces hash-bound candidate handoff bundles with zero search, model, or publish side effects (guarded answer remains `blocked` pending human review). See [docs/offline-evidence-brief-consumer-guide.md](docs/offline-evidence-brief-consumer-guide.md) and [PROJECTION_PROVENANCE.json](PROJECTION_PROVENANCE.json).
- **High-Risk Independence Gate & Redaction (`HEAD@54fb2e7`)**: requires 2 independently sourced, reviewed evidence items per high-risk claim (fails closed with `engine_unavailable` if optional `research_workflow.source_independence` is missing) plus `redaction.py` (321 lines).
- **Verified Checks & Honest Inventory**:
  - Offline no-write check verified: `python -B scripts/owner_manifest_doctor.py --tool-id question-research-poc` exited **`0`** (`ready_metadata_only`). See [docs/owner-manifest-doctor.md](docs/owner-manifest-doctor.md) and [OWNER_MANIFEST_PROVENANCE.json](OWNER_MANIFEST_PROVENANCE.json).
  - Recorded regression ([TOPIC_TEST_PROVENANCE.json](TOPIC_TEST_PROVENANCE.json)): `tests/test_topic_driven_loop.py` (**6 `def test_` functions with 3 parametrize groups = 11 synthetic cases**) passed **11/11** on local public-source validation.
  - Repository inventory: **23** Python test modules (**294** `def test_` functions) + **1** PowerShell 5.1 contract driver (`0` executed due to retained Windows `AuthorizationManager` block).

## Scope & Boundaries

- **Good fit**: auditable question-led research ledgers, human-in-the-loop evidence gating, hash-bound offline briefs, and redacted bridge diagnostics.
- **Not a fit**: unattended auto-publishing pipelines. Several `docs/*-source.md` scripts are source-only records without live browser/provider claims. Note that optional `pyproject.toml` pins currently point to an earlier `ai-research-workflow-oss` commit (`9f1b2c03`) predating `research_workflow.source_independence`; upgrade that pin (e.g., to `a6626ef`) before running high-risk exports.

## Synthetic project example

```sh
research-poc init "Which conditions affect a fictional seed trial?" --project ./demo-research
research-poc add-source --project ./demo-research --title "Fictional sample" --url https://example.com/ --quality unknown
research-poc plan-research --project ./demo-research
```

> Note: `https://example.com/` is an RFC 2606 synthetic placeholder URL used solely for offline demonstration (no network call is made).

## Incremental Provenance & Source-Only Notes

- **Saved capture increment (`0.1.2`)**: [docs/saved-capture-interfaces.md](docs/saved-capture-interfaces.md).
- **MCP config & PowerShell helpers**: [docs/mcp-config-helper.md](docs/mcp-config-helper.md), [docs/powershell-helpers.md](docs/powershell-helpers.md).
- **Research Evidence Lifecycle Adapter**: [docs/research-evidence-lifecycle.md](docs/research-evidence-lifecycle.md).
- **Source-only launchers & regressions**: [docs/aggregate-research-launcher-source.md](docs/aggregate-research-launcher-source.md), [docs/capability-closure-regressions-source.md](docs/capability-closure-regressions-source.md), [docs/gateway-bridge-regressions-source.md](docs/gateway-bridge-regressions-source.md), [docs/release-portability-regressions-source.md](docs/release-portability-regressions-source.md), [docs/webui-smoke-source.md](docs/webui-smoke-source.md).

Apache-2.0. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## About the Author

I’m [Bingcan (Lucas) Huang](https://tuyujia.com.cn/acan/), an insurance broker with a background in Chinese medicine who builds software with AI in his spare time.

You can also browse [my other tools](https://tuyujia.com.cn/acan/tools.html) or read [how I got here](https://tuyujia.com.cn/acan/cv/index.html).
