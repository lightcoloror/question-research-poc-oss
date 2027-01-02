# Question Research POC（问题驱动的本地研究编排与证据门禁工作台）

[English](README.md) · [中文](README.zh-CN.md) · [更多开源工具](https://tuyujia.com.cn/acan/tools.html#repos)

## 30 秒看懂痛点

做跨工具深度调研时，把资料收齐到导出最终结论之间，最容易断在四个环节：

1. **未审材料直接混进终稿**：刚抓下来的候选片段没经过人工复核，就被直接拼进最终回答或对外简报。
2. **高风险结论单源拍板**：高犯错成本主张只靠一条来源（或同源多条转载）就放行导出。
3. **断点重跑与状态不明时重复发请求**：外部检索上次结果未知，重跑时盲目重发或复用已漂移的旧抓取账本。
4. **诊断日志泄漏本地细节**：排障导出时不小心把敏感字段或路径原文带出工作区。

`question-research-poc` 以**问题（Question）**为中心，把**来源收集、候选摘录、主张建档、人工复核、双独立来源硬门禁与受保护终稿导出**拆为独立状态机（`research-poc` 101 个子命令 + `research-poc-mcp`），并支持零联网产出 6 份哈希绑定的离线候选交接产物。

## 架构流程

```mermaid
flowchart LR
    A["立项与问题拆解 (init / plan-research)"] --> B["来源与摘录捕获 (add-source / source-inbox / saved-capture)"]
    B --> C["有界深研循环与缺口审计 (run-bounded-deep-loop / completeness-audit)"]
    C --> D["人工复核与双独立来源门禁 (review-source / review-evidence / source_independence)"]
    D --> E["诊断脱敏与离线候选投影 (redaction / run-offline-evidence-brief)"]
    E --> F["受保护终稿与知识库交接 (export-final-answer / Obsidian / Logseq / MCP)"]
```

## 1 行上手命令

> 零外部密钥即可安装、验证纯离线 6 产物哈希交接投影并跑无写元数据体检（`Python 3.11+`）：

```sh
git clone https://github.com/lightcoloror/question-research-poc-oss.git && cd question-research-poc-oss && python -m pip install . && research-poc run-offline-evidence-brief --fixture tests/fixtures/bounded-deep-loop/synthetic-readiness-question.v1.json --output-root .runtime/offline-brief --closure-run-id public-synthetic-example && python scripts/owner_manifest_doctor.py --tool-id question-research-poc
```

## 核心特性与实测/源码实数

- **2 个 CLI 入口 + 101 个 `research-poc` 子命令**：覆盖项目初始化、研究规划、外部研究桥接、有界深研循环、证据自动流、候选知识图谱复核、Obsidian/Logseq 交接导出与 `research-poc-mcp`。
- **离线 6 产物哈希绑定交接（`v0.1.1`）**：`run-offline-evidence-brief` 在不搜网、不调模型、不发布的前提下产出 6 份哈希绑定候选件；证据包保持 `candidate`，受保护答案保持 `blocked`，内容简报强制人工复核。详见 [docs/offline-evidence-brief-consumer-guide.md](docs/offline-evidence-brief-consumer-guide.md) 与 [PROJECTION_PROVENANCE.json](PROJECTION_PROVENANCE.json)。
- **高风险主张双独立来源门禁 + 诊断脱敏（`HEAD@54fb2e7`）**：
  - 高风险主张终稿导出强制要求 **2 条独立来源且已人工复核的证据**；当可选依赖尚未提供 `research_workflow.source_independence` 时，fail-closed 返回 `engine_unavailable`（普通项目操作不受影响）。
  - `src/question_research_poc/redaction.py`（321 行）为诊断与传输层提供结构化脱敏。
- **可核查验证与源码实数**：
  - **离线无写实跑**：`python -B scripts/owner_manifest_doctor.py --tool-id question-research-poc` → 退出码 **`0`**（返回 `ready_metadata_only`）。详见 [docs/owner-manifest-doctor.md](docs/owner-manifest-doctor.md) 与 [OWNER_MANIFEST_PROVENANCE.json](OWNER_MANIFEST_PROVENANCE.json)。
  - **仓内既有回归记录**（[TOPIC_TEST_PROVENANCE.json](TOPIC_TEST_PROVENANCE.json)）：`tests/test_topic_driven_loop.py`（**6 个测试函数 / 11 个参数化合成场景**）在本机公开源码验证中 **11/11 通过**。
  - **静态测试盘点**（零虚构通过率）：仓库包含 **23 个** Python 测试文件、共 **294 个** `def test_` 测试函数 + **1 个** Windows PowerShell 5.1 契约脚本（`tests/test_qrp_wrappers_synthetic.ps1`，仓内如实记录因 Windows `AuthorizationManager` 拦阻为 `0` 用例运行，未作绕过）。

## 适用边界

- **适用**：需要把多工具调研过程做成可审计项目账本、强制区分“候选材料”与“已核实结论”、并在高风险导出前卡死双独立来源门禁的团队。
- **不适用**：全自动无人值守生成并直接发布的写作机器人；另注意当前 `pyproject.toml` 可选依赖仍固定在较早的 `ai-research-workflow-oss` 提交（`9f1b2c03`），开启高风险独立性校验前需升级至含 `source_independence` 的版本（如 `a6626ef`）。

## 许可与作者

本仓采用 [Apache-2.0](LICENSE) 许可证；组件级条款见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

作者：[黄炳灿 Lucas](https://tuyujia.com.cn/acan/) · [更多开源工具](https://tuyujia.com.cn/acan/tools.html) · [个人简历](https://tuyujia.com.cn/acan/cv/index.html)
