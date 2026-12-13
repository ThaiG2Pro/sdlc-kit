# Kế hoạch Nâng cấp `sdlc-kit` v2.0 → v3.0 theo Kiến trúc Harness Khoa học

Tài liệu này là kế hoạch kỹ thuật toàn diện nhằm nâng cấp bộ [sdlc-kit](file:///home/thai/my-project/sdlc-kit/package.json) hiện tại từ kiến trúc v2.0 lên chuẩn **Scientific Multi-Target Agent Harness (v3.0)**, được thiết kế dựa **duy nhất** trên các nguyên lý LLM, bằng chứng thực nghiệm (2024–2026) và kiến trúc `harness-forge` trong tài liệu [how-to-create-skill.md](file:///home/thai/my-project/scalar2gpt/material/how-to-create-skill.md).

> [!IMPORTANT]
> **Triết lý chủ đạo từ tài liệu gốc (Mở đầu & §3.2):** Một hệ thống AI agent đáng tin cậy không đến từ việc viết thêm văn xuôi nhắc nhở trong `SKILL.md`, mà đến từ việc phân bổ đúng cơ chế kiểm soát vào **Ma trận Kiểm soát (Controls Matrix)** nhằm bù đắp có kiểm soát 7 giới hạn kiến trúc bẩm sinh của Transformer, đồng thời tránh bẫy **Over-scaffolding ("Nạng chống thành Lồng giam")** trên các mô hình biên giới.

---

## 0. Ba Quyết định Kiến trúc Đã Chốt (`LOCKED DECISIONS`)

| Mã | Hạng mục Quyết định | Phương án Đã Chốt cho `sdlc-kit` v3.0 | Hệ quả Kỹ thuật Trực tiếp |
|---|---|---|---|
| **D1** | **Phạm vi Đa nền tảng (Workstream 7)** | **Đưa đầy đủ `codex` và `cursor` vào ngay v3.0** (tổng cộng **5 targets**: `agy`, `claude`, `codex`, `cursor`, `kiro`) | `bin/init.mjs` biên dịch từ 1 Canonical IR (`AGENTS.md` + `kit/canonical/` + `.harness/manifest.yaml`) sang cả `.agents/`, `.claude/`, `.codex/` (+ `agents/openai.yaml`), `.cursor/` (`.mdc` globs + `hooks.json` camelCase `failClosed`/`loop_limit`) và `.kiro/`; `bin/sdlc-doctor` kiểm định đủ 5 targets. |
| **D2** | **Di sản Baton v1 & Memory File Cũ (Workstream 1 & 9)** | **Dọn dẹp triệt để (Hard Clean — không giữ `--legacy-openspec`)** | Xóa hẳn 5 script baton v1 trong `bin/lib/` (`pipeline-guard.mjs`, `cpp-guard.mjs`, `state-set.mjs`, `state-schema.mjs`, `baton-compact.mjs`), gỡ bỏ yêu cầu cài `openspec` CLI và logic sinh `memory/<role>/*.md` + `_index.md` trong `bin/init.mjs`. Khi chạy `init --force`, kit tự prune sạch các tool v1 cũ và hợp nhất 100% state + memory 4 lớp về SQLite Context Engine. |
| **D3** | **Cấu hình Năng lực Mô hình Mặc định (Workstream 5)** | **Mặc định `"model_tier": "frontier-lean"`** trong `sdlc.config.json` & `.harness/manifest.yaml` | Tối ưu mặc định cho mô hình biên giới (Gemini 4 Carbon, Claude Opus 5.5, GPT-6-astra): các luồng `scope=tiny`, `bugfix`, `hotfix` chạy topology gọn (1 Generator + Deterministic Test Proof + 1 Independent QA Gate), cắt ~50% thuế bàn giao subagent; chỉ bật full 4-role isolation cho `scope=standard` rủi ro cao hoặc khi dự án đặt `"model_tier": "mid-tier-structured"`. |

---

## 1. Đánh giá Nền tảng: Những gì `sdlc-kit` v2.0 Đã Đi Đúng Hướng

Đối chiếu với [how-to-create-skill.md](file:///home/thai/my-project/scalar2gpt/material/how-to-create-skill.md), `sdlc-kit` v2.0 đã sở hữu 4 nền móng rất tốt cần **giữ nguyên và phát huy**:

1. **7 Chunky MCP Tools + Lazy Loading ([mcp_server.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/mcp_server.py#L53-L240))**: Khớp với **Idea §1.1 (Attention Budget / Context Rot)** và **§3.3 (ACI thiết kế tool theo kết quả nghiệp vụ + Tool Search `defer_loading` giảm 85% token khởi tạo từ ~77K xuống ~8.7K)**.
2. **Pha chốt đặc tả (`SPEC_LOCK`, `DESIGN_REVIEW`) + Context Reset theo chặng + Durable State trong SQLite ([schema.sql](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/schema.sql#L15-L41))**: Khớp trực tiếp với **Idea §1.3 (Chống Sụp đổ Đa lượt & Answer Bloat 700→1,400 ký tự — Laban et al., ICLR 2026 `arXiv:2505.06120`, giảm 39% độ chính xác và tăng 112% bất ổn định khi đặc tả rải qua nhiều lượt; dùng Context Reset sạch giữa các pha qua trạng thái bền vững)** và **§3.3 (Lưu danh sách yêu cầu ở định dạng có cấu trúc máy đọc được thay vì Markdown để mô hình không vô tình sửa đè yêu cầu)**.
3. **Phân vùng chuỗi thành 6 chặng có chốt chặn + Tách riêng Generator (`developer`) và Evaluator (`qa`) ([pipelines.json](file:///home/thai/my-project/sdlc-kit/kit/shared/pipelines.json#L3-L17))**: Khớp với **Idea §1.4 (Phá vỡ đường cong sụp đổ hàm mũ $P_{\text{open}} = p^N$ bằng $P_{\text{gated}}$; chống Self-Evaluation Bias theo Huang et al., ICLR 2024 & mô hình Planner–Generator–Evaluator của Anthropic §3.3)**.
4. **6 Core Skills siêu gọn (12–35 dòng) & Root Map gọn (22–30 dòng) ([GEMINI.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/GEMINI.md), [CLAUDE.md](file:///home/thai/my-project/sdlc-kit/kit/targets/claude/CLAUDE.md))**: Khớp với **Idea §2.2 & §3.2 (SkillsBench `arXiv:2602.12670` & `arXiv:2609.38822`: Compact/Standard `<500` dòng thắng xa Comprehensive; Root Map `≤60–100` dòng theo Lulla et al. `arXiv:2601.20404`)**.

---

## 2. Bảng Truy nguyên Tổng thể: Idea từ Tài liệu ↔ Gap Thực tế trong `sdlc-kit` ↔ Workstream Nâng cấp

Mọi hạng mục nâng cấp dưới đây đều gắn chặt với một cơ chế khoa học cụ thể trong [how-to-create-skill.md](file:///home/thai/my-project/scalar2gpt/material/how-to-create-skill.md) và bằng chứng lỗi xác thực trong mã nguồn `sdlc-kit`:

| Mã WS | Idea & Nguồn Khoa học từ `how-to-create-skill.md` | Bằng chứng Khoảng trống / Lỗi Hiện tại trong `sdlc-kit` | Mục tiêu Nâng cấp Chính |
|---|---|---|---|
| **W1** | **§1.3 Phân cấp Chỉ thị & Tài liệu cũ đè mã mới** (Wallace et al. 2024–2026; Xu & Wu `arXiv:2610.30571`: 90.1% agent làm theo doc cũ thay vì code thật; câu quy tắc ưu tiên 1 câu kéo tuân thủ mã thật lên 91.4% và pass test 100%) + **§5.1 Điểm 6 (Doc-gardening CI)** | 1. Thiếu câu quy tắc ưu tiên mã nguồn thật trong [GEMINI.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/GEMINI.md), [CLAUDE.md](file:///home/thai/my-project/sdlc-kit/kit/targets/claude/CLAUDE.md), [sdlc.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/rules/sdlc.md). 2. Chính repo đang bị **Split-Brain v1 vs v2**: [agent-spawn-context.py](file:///home/thai/my-project/sdlc-kit/kit/shared/agents/scripts/agent-spawn-context.py#L54-L105) vẫn đọc `_state.json`/`_handoff.md` cũ; [README.md](file:///home/thai/my-project/sdlc-kit/README.md#L162-L203), [GUIDE.md](file:///home/thai/my-project/sdlc-kit/GUIDE.md#L9-L17), [claude/agents/analyst.md](file:///home/thai/my-project/sdlc-kit/kit/targets/claude/agents/analyst.md#L3) và [doctor-claude.mjs](file:///home/thai/my-project/sdlc-kit/bin/lib/doctor-claude.mjs#L129-L143) vẫn cưỡng chế baton v1 và `openspec` CLI. | Nhúng quy tắc Xu & Wu (+ cờ `[MIGRATION_TARGET]`); xóa sạch di sản baton v1; viết lại hook `SessionStart` đọc SQLite; thêm CI kiểm tra doc-drift. |
| **W2** | **§2.2 Tuân thủ phân cực & Lỗi MAST** (Voria et al. `arXiv:2611.13709`: 37.3% luật văn bản bị phớt lờ; MAST `arXiv:2503.13657`: lặp bước 15.7%, không biết điểm dừng 12.4%) + **§3.2 Ma trận Kiểm soát** (Computational Hooks với `failClosed: true`, `loop_limit`, `PostToolUse` fast lint theo SWE-agent §3.3 +3 điểm) | 1. [agy/hooks.json](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/hooks.json#L1-L16) **thiếu hoàn toàn `check-write-path.py`** trong khi [agy/agents/analyst.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/agents/analyst.md#L6) cấp full `edit_file, write_file`. 2. [check-shell-command.py](file:///home/thai/my-project/sdlc-kit/kit/shared/agents/scripts/check-shell-command.py#L54-L200) & `check-write-path.py` cho `actor=None` rơi vào `"default"` (unrestricted) trên host `.agents/`. 3. Luật cấm đọc `.env`/secrets và `Engine Isolation` mới chỉ nằm ở văn xuôi Markdown. 4. Thiếu `PostToolUse` fast-lint và `Stop` gate có `loop_limit`. | Khóa cứng `PreToolUse` (read/write/shell) cho cả 5 nền tảng với `failClosed: true`; chặn đọc `.env` & `.agents/engine/**` bằng hook; thêm `PostToolUse` syntax/lint & `Stop` `loop_limit`. |
| **W3** | **§1.2 Động lực học KV-Cache 100:1 & Reversible Compaction** (Manus 7/2025: I/O 100:1, đọc cache rẻ hơn 10x; cấm phá vỡ prefix; nén khả nghịch giữ path + stack trace; Recitation chống Lost-in-the-Middle §1.1) + **§3.3 ACI & CodeAct** (`arXiv:2402.01030`) | 1. **4 lỗi crash/mất dữ liệu trong [cli.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/cli.py#L380-L554)**: `arch record-schema` bỏ qua `--entity`/`--schema` (ghi cứng `"entity"` và `[]`); `intake save-ticket`/`save-ui-screen` sai tham số hàm `services.py`; `role remember` default `"general"` và `qa report-bug` default `"LOGIC"` vi phạm `CHECK` constraint của [schema.sql](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/schema.sql#L133-L328). 2. S3 Architect thiếu MCP chunky tool nên phải gọi 5–10 lệnh shell rời. 3. JSON MCP chưa sort keys ổn định; thiếu test wrapper tiết kiệm ngữ cảnh (`--failfast`, ẩn log PASS dài). | Sửa dứt điểm 4 lỗi `cli.py`; thêm MCP tool `sdlc_record_design_bundle`; chuẩn hóa JSON deterministic + ẩn volatile timestamps; tạo `bin/sdlc-test-run` nén khả nghịch + Recitation. |
| **W4** | **§2.2 Bỏ sót kích hoạt 56% & Quy luật kích thước Skill** (Vercel 1/2026: 56% không tự gọi skill vs 100% khi có chỉ mục nén ở Root Map; SkillsBench & `arXiv:2609.38822`: 2–3 skill đạt +19–20 pp vs ≥4 skill tụt còn +5.2–10.1 pp; `<500` dòng/`<5K` token) + **§3.2 & §3.4 Chuẩn `agentskills.io`** (description ngôi thứ 3 + Negative Triggers, mục `Gotchas`, `references/` 1 cấp có TOC, `scripts/` chuẩn ACI) | 1. **0/27 skill** có Negative Triggers (`Do NOT trigger when...`). 2. [nestjs/preset.json](file:///home/thai/my-project/sdlc-kit/kit/shared/stacks/nestjs/preset.json#L6) gán 5 stack skills + `build-verify` = **6 skills** cho `developer` (rơi vào vùng suy giảm của SkillsBench). 3. [nextjs-figma-to-vuexy/SKILL.md](file:///home/thai/my-project/sdlc-kit/kit/shared/stacks/nextjs/skills/nextjs-figma-to-vuexy/SKILL.md) dài **507 dòng** (>500 dòng); 16 stack skills chứa `tags:` phi chuẩn; `fastapi-backend-patterns` dính token sống `{{PROJECT_TITLE}}` trong frontmatter. 4. 0/27 skill có `references/`, `scripts/` hoặc mục `Gotchas`. | Chuẩn hóa 100% frontmatter `agentskills.io` + Negative Triggers; đặt bảng chỉ mục skill nén vào `AGENTS.md`; gộp mỗi Stack Preset còn ≤3 skills; tách `references/` + `scripts/` + `Gotchas`. |
| **W5** | **§1.5 Quy luật "Bitter Lesson": Nạng chống thành Lồng giam** (Freehand `arXiv:2612.02442`: harness nặng thắng +5.1–6.7 điểm ở model tầm trung nhưng **thua 2.5–7.6 điểm và đắt gấp đôi** ở model biên giới; Anthropic Unhobbling 12/2026: chia subagent cố định đội +55% chi phí, review từng bước đội +89%) + **§4.2 Pha 1 Capability Matching** | [sdlc.config.json](file:///home/thai/my-project/sdlc-kit/kit/shared/sdlc.config.json) chưa phân biệt đời mô hình (`frontier-lean` vs `mid-tier-structured`), chưa gắn thẻ `target_model_baseline` cho từng lớp giàn giáo; các tác vụ `scope=tiny` hoặc `bugfix` trên model biên giới (Opus 5.5 / Gemini 4 Carbon / GPT-6-astra) vẫn bị ép qua nhiều vòng bàn giao subagent tốn kém. | Thêm trục `model_tier` vào config & manifest; mở luồng **Frontier Lean Mode** (1 Generator + Deterministic Verifier Gate cho `tiny`/`bugfix`); gỡ bỏ từ ngữ hô hào (`CRITICAL: MUST`). |
| **W6** | **§1.4 Toán học $P_{\text{gated}}$ với $v \to 1.00$ & Self-Evaluation Bias** (Huang et al. ICLR 2024) + **§3.3 & §4.2 Pha 3 Sprint Contract, Chứng minh Thuận–Nghịch & AutoHarness** (Google BugFixAgent: test mới phải fail trước vá và pass sau vá; AutoHarness `arXiv:2603.03329`: biên dịch luật hợp lệ thành hàm `is_legal_action()`) | 1. [mcp_server.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/mcp_server.py#L137-L139) cho phép `sdlc_submit_task_result` mặc định `test_cmd="manual"` và `exit_code=0` do LLM tự điền! 2. `S4-FIX` / `bugfix` chưa cưỡng chế bằng chứng test thuận–nghịch (Red-before-Green). 3. Phát hiện Hollow Tests (`H1`–`H5` trong [schema.sql](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/schema.sql#L358-L364)) hoàn toàn dựa vào mắt đọc của LLM thay vì script AST/regex. | Bắt buộc chứng thực `proof_token` từ `bin/sdlc-test-run` khi complete task; tích hợp script chứng minh thuận–nghịch cho `bugfix`/`S4-FIX`; viết script `check_hollow_tests.py` & `Sprint Contract`. |
| **W7** | **§3.4 Bản đồ Đa nền tảng 2026 & §4.2 Pha 4 Canonical Harness IR → Target Adapter Compiler** (mô hình `aifx` của Uber: 1 nguồn chân lý `.harness/manifest.yaml` + `AGENTS.md` + `.agents/skills/` biên dịch đồng bộ sang Claude Code, OpenAI Codex, Antigravity, Cursor không nhân bản văn xuôi) | 1. 9 file `agents/*.md` đang bị copy thủ công làm 3 bản ở `kit/targets/{agy,claude,kiro}/agents/` và đã trôi lệch nội dung. 2. Thiếu `AGENTS.md` gốc chuẩn chung, thiếu target **OpenAI Codex** (`agents/openai.yaml`, `.codex/hooks.json`) và **Cursor** (`.cursor/rules/*.mdc`, `.cursor/hooks.json`). 3. Thiếu `doctor` cho `agy` và thiếu mẫu Dynamic Workflows (`/run-workflow`) trên Antigravity. | Chuyển sang Canonical IR (`kit/canonical/` + `.harness/manifest.yaml` + `AGENTS.md` ≤100 dòng); nâng cấp `bin/init.mjs` biên dịch ra **5 targets** (`agy`, `claude`, `codex`, `cursor`, `kiro`) + `bin/sdlc-doctor` hợp nhất. |
| **W8** | **§2.1 & §4.2 Pha 2 Đường ống 3 chặng SkillAlchemy** (Wang et al. `arXiv:2608.23417`: $\Phi_1$ Local Forensics chạy lệnh thật + workspace transcripts ≥2 lát cắt thời gian + Domain Best Practices → $\Phi_2$ Evidence Admission Gate 3 giỏ → $\Phi_3$ Compile; +19.9 pp trên SkillsBench) & **ETH Zurich `arXiv:2602.11988` vs Lulla `arXiv:2601.20404`** | 1. [onboarder.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/agents/onboarder.md#L14-L24) chưa bắt buộc chạy thử lệnh build/test/lint để xác thực lệnh sống, chưa quét lịch sử git bug lặp lại / workspace transcripts (≥2 time slices), và yêu cầu điền cả tổng quan kiến trúc dư thừa (dễ gây giảm 0.5–3% chính xác và đội 20–23% token theo ETH Zurich). 2. Chưa có meta-skill `harness-forge` để tạo thêm stack/domain skill chuẩn khoa học. | Tái thiết kế `onboarder` & `context-refresh` theo 3 chặng SkillAlchemy + Admission Gate; bổ sung meta-skill `sdlc-harness-forge` (6 pha, kèm rubric 6 trục **SkillAlign `arXiv:2609.07255`**). |
| **W9** | **§3.3 Bộ nhớ 4 Lớp & Tiến trình "Dreaming"** (Anthropic 11/2026 & Letta `arXiv:2504.13171`: Transcripts → Notes → Wiki Representations → Injected Context ≤200 dòng; thử nghiệm Pokémon Red: 9 tệp chọn lọc thắng 413 tệp lưu tràn lan) + **§2.2 Bằng chứng 5 Bảo mật SkillScan & OS Sandbox** (Liu et al. `arXiv:2601.10338` / USENIX Security 2026: 26.1% skill có lỗ hổng, 62% dùng ngôn ngữ tự nhiên) | 1. Tồn tại 2 hệ memory chồng chéo: thư mục `memory/<role>/*.md` cũ và bảng SQLite `role_memory` (chỉ có `INSERT` nối thêm, không khử trùng lặp/lỗi thời). 2. Thiếu bộ quét `SkillScan` (tĩnh + ngữ nghĩa) cho `SKILL.md` và cho gói `docs/extra-docs/**` do `intake` kéo từ nguồn ngoài (Redmine/Figma — bề mặt indirect prompt injection!). 3. Thiếu cấu hình OS Sandbox (`Seatbelt`/`bubblewrap`, `allowUnsandboxedCommands: false`). | Hợp nhất bộ nhớ 4 lớp vào Context Engine + lệnh `bin/sdlc-ctx memory dream`; xây dựng `bin/sdlc-skillscan` quét cả skill lẫn dữ liệu `intake`; xuất cấu hình OS Sandbox deny-first. |
| **W10** | **§3.5 Raw Execution Traces (Meta-Harness)** (Lee et al. `arXiv:2603.28052`: đọc raw traces đạt 50.0%, +15.4 pp so với chỉ đọc điểm số/tóm tắt LLM 34.9%) + **§4.2 Pha 5–6 & §5.1–5.2** (OTel GenAI spans, `Harness Problem Report Tool`, Eval `pass^k` $\tau$-bench + $\text{CPT}_{\text{risk}}$, HarnessCompass `arXiv:2608.01918`, SkillACE `arXiv:2611.37670`, giới hạn quy gán lỗi `Who&When` ICML 2025 <10% → Human-gated PR & Unhobbling Ablation) | 1. SQLite mới chỉ lưu `state_audit_log` cấp cao, thiếu raw tool traces/hook blocks/retries chuẩn OTel `gen_ai.*`. 2. Chế độ tự động `/goal` trong [sdlc-full.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/agents/sdlc-full.md#L24-L28) thiếu `Harness Problem Report Tool` báo lỗi môi trường ẩn. 3. [tests/](file:///home/thai/my-project/sdlc-kit/tests) chỉ có unit test Python engine, **0% eval cho skills** (thiếu `skills-ref`, thiếu 20-query trigger test, thiếu paired `With/Without` `pass^k`). 4. [sprint-retro](file:///home/thai/my-project/sdlc-kit/kit/shared/skills/sprint-retro/SKILL.md) chỉ dựa vào trí nhớ tóm tắt của LLM. | Ghi OTel GenAI raw traces đã lọc PII vào `.sdlc/traces/`; thêm MCP action `report_harness_problem`; xây dựng `.harness/evals/` (`skills-ref`, 20-query trigger, paired `pass^k`); nâng cấp `sprint-retro` đọc raw traces + lịch Unhobbling. |

---

## 3. Kiến trúc Đích của `sdlc-kit` v3.0 (7 Lớp Trực giao & Trình biên dịch Đa Đích)

Bám sát kiến trúc **Brain–Hands–Session** và **7 lớp Outer Harness** trong **§3.1–3.4** cùng luồng biên dịch **Canonical IR (§4.2 Pha 4)** của [how-to-create-skill.md](file:///home/thai/my-project/scalar2gpt/material/how-to-create-skill.md):

```mermaid
flowchart TD
    subgraph IR["Canonical Harness IR - Nguon Chan Ly Duy Nhat"]
        M[".harness/manifest.yaml - SkillAlign + Model Tier + Provenance"]
        R["AGENTS.md <= 100 dong - Root Map + Quy tac Xu & Wu + Skill Index"]
        A["kit/canonical/agents/*.yaml - Dinh nghia Vai tro + Fence + Tools"]
        S["kit/shared/skills/* - SKILL.md < 500 dong + references/ + scripts/"]
        H["kit/shared/hooks/* - Computational Guards failClosed + loop_limit"]
        E["kit/shared/engine/* - SQLite Context Engine + 8 Chunky MCP Tools"]
    end

    IR --> C["Target Adapter Compiler - bin/init.mjs"]

    subgraph Targets["5 Nen Tang Dich Dong Bo Khong Nhan Ban Van Xuoi"]
        T1["Antigravity: .agents/ + GEMINI.md + hooks.json + workflows/*.py"]
        T2["Claude Code: .claude/ + CLAUDE.md @AGENTS.md + settings.json"]
        T3["OpenAI Codex: .agents/skills/*/agents/openai.yaml + .codex/hooks.json"]
        T4["Cursor: .cursor/rules/*.mdc + .cursor/hooks.json"]
        T5["Kiro: .kiro/agents/*.json + context-map.json"]
    end

    C --> T1
    C --> T2
    C --> T3
    C --> T4
    C --> T5

    subgraph Loop["Kiem Chung Thuc Nghiem & Tien Hoa Pha 5 - Pha 6"]
        V1["Gate 1: skills-ref + Doctor 5 Targets"]
        V2["Gate 2: 20-Query Trigger Eval 60/40"]
        V3["Gate 3: Paired With/Without Sandbox pass^k & CPT_risk"]
        V4["Gate 4: SkillScan Static + Semantic Security"]
        OT["OTel Raw Traces .sdlc/traces/ + Memory Dreaming + Unhobbling Audit"]
    end

    Targets --> V1 --> V2 --> V3 --> V4 --> OT
    OT -. "De xuat PR kem bang chung Raw Trace (Human-Approved)" .-> IR
```

---

## 4. Đặc tả Kỹ thuật Chi tiết 10 Workstreams Nâng cấp (W1 → W10)

### Workstream 1 (P0): Phân cấp Chỉ thị, Quy tắc Xu & Wu và Xóa bỏ Split-Brain Tài liệu Cũ
* **Idea từ tài liệu (`how-to-create-skill.md` §1.3, §4.2 Pha 3, §5.1 Điểm 6):**
  * Nghiên cứu của Wallace et al. (Instruction Hierarchy: $\text{System} \succ \text{Developer} \succ \text{User} \succ \text{Tool}$) và Xu & Wu (`arXiv:2610.30571`, 10/2026) chứng minh: do tài liệu ngữ cảnh nạp ở lớp Instruction còn mã nguồn đọc qua Tool Output, agent làm theo tài liệu lỗi thời trong **90.1%** trường hợp và có thể viết lại làm hỏng code đang chạy đúng. Bổ sung **một câu quy tắc ưu tiên mã nguồn hiện hữu** nâng tuân thủ mã thật lên **91.4%** và pass test **100%** (kèm ngoại lệ tường minh cho các đợt di trú chủ đích).
* **Kế hoạch thay đổi cụ thể trên `sdlc-kit`:**
  1. **Tạo `AGENTS.md` chuẩn gốc (≤80 dòng, <30 KiB)** và cập nhật [GEMINI.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/GEMINI.md), [CLAUDE.md](file:///home/thai/my-project/sdlc-kit/kit/targets/claude/CLAUDE.md), [sdlc.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/rules/sdlc.md) nhúng nguyên văn quy tắc ưu tiên:
     > **Code-Over-Docs Precedence**: Khi tài liệu trong `context/*.md`, `docs/` hoặc mô tả kiến trúc bất đồng với mã nguồn/cấu hình đang chạy thực tế, **bắt buộc tuân theo quy ước trong mã nguồn hiện hữu** và báo cáo rõ mọi điểm mâu thuẫn ở cuối phản hồi (hoặc gọi `/agents context-refresh`) — *ngoại trừ* các mục được gắn nhãn tường minh `[MIGRATION_TARGET]` trong luồng `rebuild` / `tech-debt`.
  2. **Giải quyết triệt để Split-Brain v1.0 vs v2.0 ngay trong `sdlc-kit` (Theo Quyết định D2 — Hard Clean)**:
     * Viết lại [agent-spawn-context.py](file:///home/thai/my-project/sdlc-kit/kit/shared/agents/scripts/agent-spawn-context.py): bỏ hoàn toàn logic đọc `openspec/changes/*/_state.json` và `_handoff.md`; chuyển sang truy vấn trực tiếp SQLite Context Engine (`.sdlc/branches/<branch>.db`) dưới 2ms và chỉ in tóm tắt `<20 dòng` khi có active change.
     * **Xóa vĩnh viễn** 5 công cụ baton v1 đã ngưng sử dụng (`bin/lib/{pipeline-guard,cpp-guard,state-set,state-schema,baton-compact}.mjs`), xóa khỏi `TOOLS_BY_PLATFORM` và gỡ các hàm di sản (`migrateSharedMemoryAndCrossSpecToPerChange`, `backfillMemoryIndex`, bắt buộc `openspec init`) trong [bin/init.mjs](file:///home/thai/my-project/sdlc-kit/bin/init.mjs#L379-L533); đảm bảo `init --force` tự động dọn sạch các file này ở các dự án nâng cấp từ v1/v2.
     * Cập nhật toàn diện [README.md](file:///home/thai/my-project/sdlc-kit/README.md), [GUIDE.md](file:///home/thai/my-project/sdlc-kit/GUIDE.md) và toàn bộ mô tả agent để khớp 100% với kiến trúc SQLite Context Engine + 5 targets.
  3. **CI Doc-Gardening (`bin/sdlc-doc-garden`)**: Script chạy trong CI và trong `context-refresh` kiểm tra: (a) mọi lệnh build/test/lint ghi trong `context/stack.md` thực sự tồn tại trong `package.json`/`Makefile`/`pyproject.toml`, (b) không có đường dẫn file chết hoặc tham chiếu tới file baton cũ, (c) cảnh báo khi `context/*.md` quá N commit chưa được đối soát khi thư mục cấu hình gốc thay đổi.

---

### Workstream 2 (P0): Cưỡng chế Xác định theo Ma trận Kiểm soát (Controls Matrix & Fail-Closed Lifecycle Hooks)
* **Idea từ tài liệu (`how-to-create-skill.md` §2.2 Bằng chứng 2–3, §3.2, §3.3, §4.2 Pha 3–4):**
  * Voria et al. (`arXiv:2611.13709`) chỉ ra 37.3% luật viết bằng văn bản không bao giờ được tuân thủ, và mức tuân thủ tụt từ 71.3% xuống 45.1% khi sửa mã hiện hữu (`arXiv:2605.10039`). Phân tích 1,642 traces của MAST (`arXiv:2503.13657`) chỉ ra lặp bước vô hạn chiếm 15.7% và không nhận biết điểm dừng chiếm 12.4%.
  * **Ma trận Kiểm soát (§3.2)** yêu cầu chuyển mọi bất biến an ninh, phân quyền ghi, định dạng và cổng hoàn thành từ *Inferential Guides* (`SKILL.md`) sang *Computational Sensors / Hooks* (tập tối giản **3–8 hook cốt lõi**, bật `failClosed: true` cho hook an ninh, đặt `loop_limit` cho `Stop` hook, và chạy fast linter ngay sau sửa file theo SWE-agent §3.3 giúp tăng +3 điểm).
* **Kế hoạch thay đổi cụ thể trên `sdlc-kit`:**
  1. **Vá lỗ hổng mất rào chắn ghi file trên Antigravity ([kit/targets/agy/hooks.json](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/hooks.json))**:
     * Bổ sung `PreToolUse` matcher cho `write_file|edit_file` trỏ tới [check-write-path.py](file:///home/thai/my-project/sdlc-kit/kit/shared/agents/scripts/check-write-path.py) (cập nhật `check-write-path.py` đọc `data["toolCall"]["args"]["Path"]` và trả JSON `{"decision": "deny", "reason": "..."}` cho Antigravity tương tự `check-shell-command.py`).
     * Thu hẹp trường `tools:` trong frontmatter của các role chỉ-đọc trên Antigravity (`analyst`, `architect`, `sdlc-full`, `sdlc-fast`): bỏ `edit_file` và `write_file` khỏi các role thuần SQLite (`analyst`, `architect`, `sdlc-full`, `sdlc-fast` chỉ thao tác qua MCP `sdlc_*`!), chỉ cấp `write_file`/`edit_file` cho `developer`, `qa` (chỉ `tests/**`), `onboarder`/`context-refresh` (chỉ `context/**`) và `intake` (chỉ `docs/extra-docs/**`).
  2. **Sửa lỗ hổng `actor=None` thành Unrestricted trên Antigravity/Claude ([check-shell-command.py](file:///home/thai/my-project/sdlc-kit/kit/shared/agents/scripts/check-shell-command.py#L176-L201) & `check-write-path.py`)**:
     * Trích xuất chính xác định danh role trên cả 5 nền tảng (kiểm tra `agent_type`, `subagent_type`, `agentName`, `role`, biến môi trường phiên `SDLC_ACTIVE_ROLE`, hoặc trạng thái active phase khi chạy trong subagent). Với các thao tác nhạy cảm lên `.agents/**`, `.claude/**`, `.sdlc/**`, `bin/**`, luôn áp dụng **fail-closed (`exit 2` / `deny`)** cho mọi phiên kể cả main session.
  3. **Biên dịch 2 quy tắc Markdown sống còn thành `PreToolUse` Read/Shell Guard (`check-read-and-secrets.py`)**:
     * Chặn cứng mọi tool đọc file (`Read`/`read_file`/shell `cat`/`grep`/`sqlite3`) truy cập: (a) `.env`, `.env.*` (trừ `.env.example`), `*.pem`, `*.key`, `~/.ssh/**`, `~/.aws/**`; và (b) `.agents/engine/**`, `.claude/engine/**`, `bin/sdlc-*` khi actor là domain role (cưỡng chế **Engine Isolation** bằng mã thực thi thay vì lời dặn Markdown!).
  4. **Bổ sung `PostToolUse` Fast Syntax/Lint Hook & `Stop` Completion/Loop-Limit Hook**:
     * `PostToolUse` (`afterFileEdit` / `Write|Edit` / `write_file|edit_file`): chỉ kích hoạt khi `developer` hoặc `qa` sửa file code/test — chạy kiểm tra cú pháp tức thời (<2s: `python3 -m py_compile`, `node --check`, hoặc fast linter cấu hình trong `sdlc.config.json`) để báo lỗi ngay trước khi lỗi dây chuyền sang file khác.
     * `Stop` hook (kèm `loop_limit: 5`, `failClosed: true` trên các nền tảng hỗ trợ như Cursor/Claude/Antigravity): kiểm tra nếu đang ở pha `S4` có task `IN_PROGRESS` chưa chạy test hoặc làm bẩn cây git ngoài write-fence thì nhắc/chặn dừng sớm (chống Self-Evaluation Bias dừng ở 30% tiến độ — §1.4).

---

### Workstream 3 (P0): Chuẩn hóa ACI Chunky Tools, Ổn định Tiền tố KV-Cache 100:1 & Nén Khả nghịch
* **Idea từ tài liệu (`how-to-create-skill.md` §1.1, §1.2, §3.3, §3.5):**
  * Manus (§1.2) ghi nhận tỷ lệ token Input:Output trong vòng lặp agent là **100:1** (~50 tool calls/task), giá đọc KV-Cache rẻ hơn **10x**. Kết hợp Progressive Disclosure + KV-Cache 90% tiết kiệm **94.2%** chi phí (§3.5). Mọi thay đổi ở tiền tố hoặc JSON tuần tự hóa không ổn định sẽ phá vỡ KV-Cache; đầu ra tool/test quá dài đẩy cửa sổ vào vùng Context Rot (>32K–75K token, NoLiMa ICML 2025).
  * CodeAct (`arXiv:2402.01030`, §3.3) và Chunky MCP Tools giảm số lượt gọi trung bình và cắt 37% token chuỗi.
  * Manus Reversible Compaction & Recitation (§1.1–1.2): lưu log thô ra hệ thống tệp, chỉ giữ đường dẫn + stack trace lỗi thật trong ngữ cảnh (vì stack trace giúp mô hình cập nhật phân phối tránh lặp lỗi), và nhắc lại mục tiêu ngắn ở cuối ngữ cảnh chống Lost-in-the-Middle.
* **Kế hoạch thay đổi cụ thể trên `sdlc-kit`:**
  1. **Sửa ngay 4 lỗi hỏng hợp đồng ACI trong [kit/shared/engine/cli.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/cli.py)**:
     * `arch record-schema` (dòng 388–393): hỗ trợ đầy đủ `--table`/`--entity` và `--columns`/`--schema` + `--indexes` + `--migration-notes`.
     * `arch record-endpoint` (dòng 380–385): lưu đầy đủ `--request-schema`, `--response-schema`, `--error-codes`, `--summary`.
     * `intake save-ticket` & `save-ui-screen` (dòng 507–520): khớp chính xác chữ ký hàm trong [services.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/services.py#L178-L220).
     * `role remember` (dòng 542) & `qa report-bug` (dòng 438, 484): sửa giá trị mặc định khớp `CHECK` constraint trong [schema.sql](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/schema.sql#L133-L328) (`LOGIC-BUG`, bắt buộc truyền `--role` hợp lệ) kèm thông báo lỗi chuẩn ACI (*nêu rõ giá trị hợp lệ và cú pháp sửa ngay trong stderr*).
  2. **Bổ sung Chunky MCP Tool thứ 8 `sdlc_record_design_bundle` trong [mcp_server.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/mcp_server.py)**:
     * Cho phép `architect` ở S3 ghi nguyên tử toàn bộ `adrs[]`, `schemas[]`, `endpoints[]`, `components[]` và `tasks[]` trong **1 lượt gọi MCP duy nhất** (thay vì gọi 5–10 tiến trình `bin/sdlc-ctx` qua shell như trong [architect.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/agents/architect.md#L19-L24)).
     * Tăng chất lượng mô tả hợp đồng của cả 8 MCP tools lên chuẩn 3–4 câu rõ đầu vào, bất biến và điều kiện lỗi (§3.2).
  3. **Tối ưu KV-Cache Prefix Stability & Chống "Few-Shot Rut" (§1.2)**:
     * Giữ định nghĩa 8 MCP tools **bất biến xuyên suốt phiên** (tuyệt đối không thêm/xóa schema tool giữa phiên; dùng `PreToolUse` hook và kiểm tra máy trạng thái theo pha để giới hạn hành động tương đương *logit/action-space masking* mà không làm vỡ prefix cache).
     * Đặt `json.dumps(..., sort_keys=True, ensure_ascii=False)` trên toàn bộ phản hồi MCP/CLI; bỏ các trường timestamp biến động theo giây (`created_at`, `updated_at`, `logged_at`) khỏi payload mặc định của `sdlc_get_work_context` và `sdlc_audit_and_verify` (chỉ trả khi truyền `include_timestamps=True`).
     * Chỉ chèn thông điệp ở `SessionStart` (hoặc khi hash trạng thái `change_id + current_phase` thực sự đổi trên `PreInvocation` của Antigravity — tuân thủ cảnh báo tại **§3.4**).
     * Đưa biến thiên cấu trúc nhẹ vào thông báo lỗi khi một lệnh/cổng bị chặn lặp lại từ lần thứ 2 trở đi để phá vỡ quán tính lặp cơ học (*few-shot rut* — §1.2).
  4. **Xây dựng Context-Saving Test Wrapper `bin/sdlc-test-run` (Reversible Compaction + Recitation)**:
     * Tự động gắn cờ dừng sớm (`--maxfail=3` / `--bail`) theo stack, ghi toàn bộ stdout/stderr ra `.sdlc/logs/<change_id>/<task_id>-<run>.log`.
     * Nếu **PASS**: chỉ in ra stdout đúng 2 dòng (`✓ PASS [14 tests, 0.82s] | log: .sdlc/logs/... | proof_token: <hmac>`).
     * Nếu **FAIL**: in tóm tắt số test lỗi + **giữ nguyên stack trace của test đầu tiên bị fail** + đường dẫn file log đầy đủ.
     * Ở cuối phản hồi của `sdlc_get_work_context` và `sdlc_submit_task_result`, đính kèm khối **Recitation 4 dòng** (`[Active Goal & Remaining Tasks]`) để neo sự chú ý ở cuối cửa sổ ngữ cảnh.

---

### Workstream 4 (P1): Tái cấu trúc Toàn bộ Skills theo Chuẩn Mở `agentskills.io`, Trigger Hygiene & Định luật Kích thước SkillsBench
* **Idea từ tài liệu (`how-to-create-skill.md` §2.2 Bằng chứng 4, §3.2, §3.4, §4.2 Pha 3):**
  * Đánh giá của Vercel (1/2026) cho thấy skill tự kích hoạt bị bỏ sót tới **56%**, nhưng **bảng chỉ mục tài liệu nén đặt trực tiếp trong Root Map đạt 100%**.
  * SkillsBench & AACL-IJCNLP 2026 (`arXiv:2609.38822`) chứng minh: skill cỡ Compact/Standard (`<500` dòng, `<5,000` token) đạt **+19.0 đến +21.5 pp** (so với +0.7 pp của tài liệu phình to; ngoài ra skill `>500` dòng có nguy cơ lỗ hổng cao gấp **2.14 lần** theo `arXiv:2601.10338`), và nạp đồng thời **2–3 skill tập trung (+19.0 đến +20.0 pp)** vượt xa việc nạp ≥4 skill (+5.2 đến +10.1 pp).
  * Quy chuẩn `agentskills.io` (§3.2, §3.4, §4.3): chỉ dùng các trường frontmatter chuẩn mở (`name`, `description`, `license`, `compatibility`, `metadata`), bọc chuỗi YAML an toàn, viết `description` ở ngôi thứ ba có cả **Positive Triggers** lẫn **Negative Triggers (`Do NOT trigger when...`)**, có mục **`Gotchas`**, tách chi tiết sang **`references/*.md`** (sâu tối đa 1 cấp, có Mục lục nếu >100 dòng) và tách bước Low Freedom sang **`scripts/*`** (`--help`, `--dry-run`, non-interactive).
* **Kế hoạch thay đổi cụ thể trên `sdlc-kit`:**
  1. **Chuẩn hóa Frontmatter & Negative Triggers cho 100% Skills**:
     * Chuyển trường phi chuẩn `tags: [...]` ở 16 stack skills vào `metadata.tags: "..."`; xóa biến `{{PROJECT_TITLE}}` khỏi frontmatter của [fastapi-backend-patterns/SKILL.md](file:///home/thai/my-project/sdlc-kit/kit/shared/stacks/fastapi/skills/fastapi-backend-patterns/SKILL.md#L6).
     * Viết lại `description` ở ngôi thứ ba cho toàn bộ core skills và stack skills, bắt buộc kết thúc bằng câu **`Do NOT trigger when...`** (ví dụ với `spec-craft`: *"Do NOT trigger for bugfix/hotfix flows, S3 architecture schemas, or direct code edits"*).
  2. **Triệt tiêu rủi ro bỏ sót 56% bằng Compressed Skill Index trong `AGENTS.md`**:
     * Thêm bảng chỉ mục nén 10 dòng vào `AGENTS.md` / `GEMINI.md` / `CLAUDE.md` ánh xạ cứng `Phase / Work Type → Exact Skill Path` để mô hình luôn nạp đúng 100% core skill của pha đang chạy mà không phụ thuộc xác suất khớp ngữ nghĩa tự động.
  3. **Hợp nhất Stack Presets về đúng "Điểm ngọt ≤ 3 Skills" của SkillsBench**:
     * Hiện tại `nestjs` có 7 skills ([nestjs/preset.json](file:///home/thai/my-project/sdlc-kit/kit/shared/stacks/nestjs/preset.json#L6) gán 5 skills + `build-verify` = 6 skills cho `developer`!), `fastapi` và `laravel` gán 4+1 = 5 skills cho `developer`.
     * Gom mỗi stack về đúng **3 skill tập trung** (mỗi role chỉ nạp tối đa 1–2 stack skill + 1 core skill = **2–3 skills đồng thời**):
       * `<stack>-api-and-architecture` (cho S3 Architect & S5 QA doc check; chi tiết OpenAPI/DTO đẩy vào `references/`).
       * `<stack>-backend-and-data` (cho S4 Developer: patterns + DB migrations + query safety; kèm `scripts/check_migration_safety.py`).
       * `<stack>-testing` (gộp `tdd-workflow` + `test-generator` đang trùng lặp ở cả FastAPI, Laravel, NestJS thành 1 skill duy nhất cho S4 Developer & S5 QA).
     * Với `nextjs`: cắt [nextjs-figma-to-vuexy/SKILL.md](file:///home/thai/my-project/sdlc-kit/kit/shared/stacks/nextjs/skills/nextjs-figma-to-vuexy/SKILL.md) từ **507 dòng (16.4 KB)** xuống **<220 dòng**, đẩy bảng tra cứu MUI/Tailwind/ApexCharts sang `references/vuexy-component-catalog.md` (có Mục lục ở đầu file).
  4. **Bổ sung mục `Gotchas` & `scripts/` chuẩn ACI cho 6 Core Skills**:
     * Thêm mục `## Gotchas` cuối mỗi core skill ghi lại các lỗi thực chiến (ví dụ: không mock SQLite trong integration test, không truyền `--entity` sai tên bảng, không gọi `gate_pass` trước khi người dùng xác nhận Intent Mirroring).
     * Chuyển các thao tác kiểm tra Low Freedom thành script tự chứa trong `.agents/skills/<skill>/scripts/` (hỗ trợ `--help`, `--dry-run`, JSON stdout gọn).

---

### Workstream 5 (P1): Capability-Matched Harnessing — Giải bài toán "Nạng chống thành Lồng giam" (Bitter Lesson)
* **Idea từ tài liệu (`how-to-create-skill.md` §1.5, §4.2 Pha 1, §5.1 Điểm 10):**
  * Công trình **Freehand** (Zeng et al., Microsoft Research, `arXiv:2612.02442`, 12/2026) chứng minh ngưỡng chuyển pha năng lực: giàn giáo dày giúp mô hình tầm trung tăng **+5.1 đến +6.7 điểm**, nhưng trên mô hình biên giới (Claude Opus 5.5, GPT-6-astra, Gemini 4 Carbon) lại làm **giảm 2.5 đến 7.6 điểm và đội gần gấp đôi chi phí**.
  * Nghiên cứu **Unhobbling Agent Harnesses** của Anthropic (8/12/2026) chỉ ra: chia vai subagent cố định cho bài toán vừa/nhỏ làm đội **+55% chi phí**, review từng bước đội **+89%**, dòng nhắc kiểm tra cuối prompt đội **+23%–43% token** mà không tăng độ chính xác; đặt ngân sách đếm ngược quá chật khiến mô hình hoảng loạn bàn giao sớm.
* **Kế hoạch thay đổi cụ thể trên `sdlc-kit`:**
  1. **Thêm cấu hình `model_tier` (Mặc định `"frontier-lean"` theo Quyết định D3) và `target_model_baseline`**:
     * Mở rộng [sdlc.config.json](file:///home/thai/my-project/sdlc-kit/kit/shared/sdlc.config.json) và `.harness/manifest.yaml` với mặc định `"model_tier": "frontier-lean"` (hỗ trợ chuyển sang `"mid-tier-structured"` khi dự án dùng model tầm trung) và `"target_model_baseline": "gemini-4-carbon | claude-opus-5.5 | gpt-6-astra"`.
  2. **Thiết kế 2 Chế độ Vận hành Khớp Năng lực Mô hình (Capability-Matched Topology)**:
     * **Chế độ `frontier-lean`** (áp dụng cho mô hình biên giới):
       * Với `scope=tiny`, `bugfix`, `hotfix`, `tech-debt` nhỏ: sử dụng topology tối giản **Prompt Chaining + Deterministic Gate** (1 phiên thực thi liền mạch từ chốt AC gọn → sửa code → chạy `bin/sdlc-test-run` → chỉ tách **1 Independent QA Verifier** ở bước cuối), cắt bỏ 3 lần spawn subagent trung gian để tiết kiệm ~50% token và triệt tiêu lỗi lệch pha bàn giao (chiếm 32.3% lỗi trong MAST).
       * Chỉ bật full 4-role isolation (`analyst` → `architect` → `developer` → `qa`) khi `scope=standard` có rủi ro cao (Auth/Billing/Schema/Public API) hoặc `rigor=full`.
       * Khử toàn bộ ngôn từ hô hào viết hoa không hiệu chuẩn (`CRITICAL`, `MUST NEVER`, câu nhắc "hãy kiểm tra kỹ lại" ở cuối prompt).
       * **Cấm nhúng đồng hồ đếm ngược token/lượt chật hẹp vào prompt** (theo thực nghiệm của Anthropic tại §1.5: đặt đếm ngược 6,000 token làm Opus 5.5 hoảng loạn bàn giao sớm, tỷ lệ giải quyết tụt từ 100% xuống 41%); mọi giới hạn timeout/retry/ngân sách phải cưỡng chế ở tầng runtime ngoài mô hình.
     * **Chế độ `mid-tier-structured`** (áp dụng cho mô hình tầm trung hoặc chế độ tiết kiệm quota): giữ đầy đủ bước hướng dẫn chi tiết, ví dụ mẫu MCP call và kiểm tra từng chặng.
  3. **Gắn thẻ Lý do Tồn tại (`scaffolding_rationale` & `model_era`)**: Mọi rule/hook trong `.harness/manifest.yaml` đều ghi rõ `created_for_model` và `failure_mode_addressed` để phục vụ kiểm toán cắt tỉa Unhobbling khi nâng cấp đời model mới.

---

### Workstream 6 (P1): Củng cố Evaluator Độc lập bằng Sprint Contract, Chứng minh Test Thuận–Nghịch & AutoHarness Verifiers
* **Idea từ tài liệu (`how-to-create-skill.md` §1.4, §3.3, §4.1–4.2 Pha 3, §5):**
  * Phương trình độ tin cậy có chốt chặn $P_{\text{gated}} = \left[ p^L \sum_{k=0}^{R-1} ((1 - p^L) v)^k \right]^M$ (§1.4) chứng minh độ nhạy phát hiện lỗi $v$ là sống còn: nếu $v$ tụt từ $1.00$ xuống $0.90$, độ tin cậy toàn chuỗi 20 bước rớt gần 10 điểm phần trăm (96.85% → 87.29%).
  * Huang et al. (ICLR 2024) và Anthropic chứng minh mô hình không thể tự chấm điểm chính mình (Self-Evaluation Bias); Reflexion dùng test tự sinh chưa kiểm chứng trên MBPP làm điểm tụt từ 80.1% xuống 77.1%.
  * Giải pháp chuẩn sản xuất (§3.3, §4.2 Pha 3, §5): **Sprint Contract** (thỏa thuận nghiệm thu máy đọc được giữa Generator và Evaluator), **Chứng minh Thuận–Nghịch của Google BugFixAgent** (test mới phải FAIL khi hoàn nguyên bản vá và PASS khi áp bản vá), và **AutoHarness (`arXiv:2603.03329`)** (biên dịch luật hợp lệ thành mã kiểm định `is_legal_action()`).
* **Kế hoạch thay đổi cụ thể trên `sdlc-kit`:**
  1. **Xóa cơ chế "Tự khai báo Pass" trong `sdlc_submit_task_result` ([mcp_server.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/mcp_server.py#L125-L143) & [state_machine.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/state_machine.py))**:
     * Xóa bỏ giá trị mặc định `"test_cmd": "manual"` và `"exit_code": 0` trong schema MCP.
     * Khi `bin/sdlc-test-run` chạy xong với `exit_code == 0`, script tự ghi bản ghi thực thi có chữ ký thời gian/hash diff (`proof_id`) vào bảng mới `test_execution_proofs` trong SQLite. `sdlc_submit_task_result(action="complete")` đối chiếu `proof_id` thật trong DB thay vì tin lời khai JSON của LLM!
  2. **Cưỡng chế Chứng minh Thuận–Nghịch (Forward/Reverse Test Proof) cho `bugfix` và `S4-FIX`**:
     * Thêm chế độ `bin/sdlc-test-run --verify-regression --test "<test_filter>" --paths "<code_files>"`: script tự động kiểm chứng 2 pha (hoặc xác nhận lịch sử 2 lần chạy liên tiếp trong `test_execution_proofs`): (1) test hồi quy mới **FAIL** trên mã nguồn trước bản vá, và (2) cùng test đó **PASS** sau khi áp bản vá. Cổng `BUILD` / `QA` của luồng `bugfix` từ chối cho qua nếu thiếu bằng chứng Red→Green này.
  3. **Biên dịch Phát hiện Hollow Tests & Kiểm toán Hợp đồng thành Script Xác định (AutoHarness `is_legal_action`)**:
     * Viết script Python chuẩn thư viện gốc `kit/shared/skills/qa-verify/scripts/check_test_legality.py` quét AST/regex các file test mới sửa để bắt tự động 5 mẫu Hollow Tests đã định nghĩa trong [schema.sql](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/schema.sql#L358-L364) (`H1_NO_ASSERT`, `H2_ALWAYS_TRUE` như `assert True`/`expect(true).toBe(true)`, `H3_MOCK_EVERYTHING`, `H5_IGNORED_PROMISE`, và kiểm tra tên test có chứa mã `AC-*` hay không) rồi ghi thẳng vào bảng `qa_hollow_tests`.
  4. **Sprint Contract (`sprint_contracts` trong SQLite)**:
     * Cuối S3 (`DESIGN_REVIEW`), hệ thống tự động đóng băng bản **Sprint Contract** gồm: danh sách `AC-*` bắt buộc, danh sách endpoint/schema bất biến, lệnh test kiểm chứng và ngưỡng coverage. Ở S5, `qa` chạy kiểm định đối chiếu trực tiếp trên Sprint Contract đã khóa.

---

### Workstream 7 (P1): Canonical Harness IR & Bộ Biên dịch Đa Nền tảng 5 Đích (`agy`, `claude`, `codex`, `cursor`, `kiro`)
* **Idea từ tài liệu (`how-to-create-skill.md` §3.4 & §4.2 Pha 4):**
  * Bảng đối chiếu đa nền tảng tháng 11–12/2026 (§3.4) chỉ ra sự khác biệt lớn về đường dẫn, frontmatter mở rộng và tên sự kiện hook giữa Claude Code, OpenAI Codex, Google Antigravity và Cursor; việc nhúng frontmatter riêng của nền tảng này sẽ làm hỏng bộ nạp của nền tảng khác.
  * Giải pháp chuẩn công nghiệp (tương tự `aifx` tại Uber quản lý 5,000+ skill, kết hợp kiến trúc tách bạch **Runtime Charter** khỏi **Harness Policy & Hợp đồng Hiện vật** của **NLAH/IHR — Pan et al., `arXiv:2603.25723`**, §3.1 & §4.1): lưu một **Biểu diễn Trung gian Chuẩn (Canonical Harness IR)** tại `.harness/manifest.yaml` + `.harness/contracts/` + `AGENTS.md` + `.agents/skills/` (chỉ dùng 6 trường chuẩn `agentskills.io`), rồi dùng **Target Adapter Compiler** xuất ra từng nền tảng đích mà không nhân bản văn xuôi thủ công.
* **Kế hoạch thay đổi cụ thể trên `sdlc-kit`:**
  1. **Xóa bỏ 3 bản copy thủ công `agents/*.md` đang bị trôi lệch**:
     * Gộp `kit/targets/{agy,claude,kiro}/agents/*.md` về **1 nguồn duy nhất** tại `kit/canonical/agents/<role>.yaml` + `kit/canonical/agents/<role>.body.md` (chứa vai trò, surgical context reads, write-fence globs, read-only shell class, MCP tools được cấp).
  2. **Nâng cấp [bin/init.mjs](file:///home/thai/my-project/sdlc-kit/bin/init.mjs) thành Target Adapter Compiler hỗ trợ 5 nền tảng (`--target agy|claude|codex|cursor|kiro|all`)**:
     * **Root chung**: Luôn sinh `AGENTS.md` (≤100 dòng, <30 KiB, dưới trần 32 KiB của Codex) + `.harness/manifest.yaml`.
     * **Target `agy` (Google Antigravity)**: Sinh `.agents/skills/`, `.agents/agents/*.md`, `GEMINI.md` (kế thừa/đồng bộ `AGENTS.md`), `.agents/hooks.json` (đầy đủ `SessionStart`, `PreToolUse` cho cả shell/write/read-secrets, `PostToolUse`, `Stop`), kèm thư mục **`.agents/workflows/`** chứa sẵn 2 mẫu Python script cho `/run-workflow` (quét song song nhiều module khi `onboarder`/`context-refresh` và fan-out kiểm toán AC độc lập ở S5 `rigor=full`).
     * **Target `claude` (Claude Code)**: Sinh `.claude/skills/`, `.claude/agents/*.md`, `.claude/commands/*.md`, `CLAUDE.md` dùng `@AGENTS.md` (không nhân bản nội dung), và merge an toàn `.claude/settings.json` (PascalCase hooks + sandbox policy).
     * **Target `codex` (OpenAI Codex — MỚI)**: Dùng trực tiếp `AGENTS.md` và `.agents/skills/`, tự động sinh `.agents/skills/<name>/agents/openai.yaml` (đặt `allow_implicit_invocation: false` cho các skill có tác dụng phụ ghi trạng thái như `build-verify`, khai báo `dependencies.tools` trỏ MCP `sdlc-context`), sinh `.codex/hooks.json`, `.codex/config.toml` (`[features] codex_hooks = true`) và `.codex/agents/`.
     * **Target `cursor` (Cursor IDE/CLI — MỚI)**: Dùng `AGENTS.md` + `.agents/skills/`, biên dịch các quy tắc theo phạm vi tệp sang `.cursor/rules/sdlc-*.mdc` có `globs` chính xác (không lặp lại nội dung `AGENTS.md` để tránh nạp trùng 2 lần theo cảnh báo tại §2.1!), và xuất `.cursor/hooks.json` (camelCase events: `beforeShellExecution`, `beforeMCPExecution`, `afterFileEdit`, `stop` kèm `failClosed: true` và `loop_limit: 5`).
     * **Target `kiro` (Kiro IDE/CLI)**: Biên dịch từ cùng `kit/canonical/agents/*` ra `.kiro/agents/*.json` + `.md` và chạy `context-map.mjs`.
  3. **Hợp nhất Công cụ Kiểm tra Sức khỏe `bin/sdlc-doctor` (cho cả 5 nền tảng)**:
     * Thay vì chỉ có `doctor.mjs` (Kiro) và `doctor-claude.mjs` (Claude) mà bỏ trống Antigravity/Codex/Cursor, hợp nhất thành `bin/sdlc-doctor --target <active>` kiểm tra toàn diện cấu trúc file, MCP registration, SQLite FTS5, hook scripts, write-fence invariants và `skills-ref` compliance trên mọi nền tảng đã cài.

---

### Workstream 8 (P2 — Deep-Dive): Cơ chế Khai thác Chứng cứ Thực tế & Cổng Sàng lọc Quy tắc 3 Giỏ (SkillAlchemy Pipeline)

Hiện tại `sdlc-kit` v2.0 đang mắc **4 điểm mù cấu trúc** ở khâu tạo ngữ cảnh (`onboarder` / `context-refresh`) và biên soạn `SKILL.md`:
- **Điểm mù 1 (`onboarder` gộp 3 quyết định vào 1 lượt đọc tĩnh)**: [onboarder.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/agents/onboarder.md#L14-L24) yêu cầu đọc vài file rồi viết thẳng 6 file `context/*.md` (gồm cả `directory map`, `layering`, `architecture overview`) mà không chạy xác thực lệnh sống, không khai thác lịch sử lỗi lặp lại và không có cổng lọc — mắc đúng lỗi gộp 3 chặng mà **SkillAlchemy (§2.1)** chỉ ra, đồng thời đẩy dự án vào bẫy **ETH Zurich (`arXiv:2602.11988`)**: văn xuôi kiến trúc dư thừa làm **giảm 0.5%–3% tỷ lệ thành công và đội 20%–23% chi phí**.
- **Điểm mù 2 (21 Stack Skills hiện hữu chứa nhiều kiến thức tiền huấn luyện dư thừa)**: Các file như [laravel-api-design/SKILL.md](file:///home/thai/my-project/sdlc-kit/kit/shared/stacks/laravel/skills/laravel-api-design/SKILL.md) (300 dòng) hay [nestjs-backend-patterns/SKILL.md](file:///home/thai/my-project/sdlc-kit/kit/shared/stacks/nestjs/skills/nestjs-backend-patterns/SKILL.md) (257 dòng) giảng giải lại kiến thức REST/CRUD cơ bản mà mô hình đã biết, nhưng thiếu truy nguyên nguồn chứng cứ (*provenance*) và chưa tách các mẫu `<20%` tình huống sang `references/`.
- **Điểm mù 3 (Bỏ phí kho mỏ lịch sử git & agent transcripts nội bộ)**: Chưa khai thác các lỗi kỹ sư phải sửa lưng agent nhiều lần trong workspace hoặc các hotfix lặp lại trên git.
- **Điểm mù 4 (SQLite thiếu lược đồ Provenance)**: Bảng `project_knowledge` trong [schema.sql](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/schema.sql#L168-L174) chưa lưu nguồn chứng cứ, số lát cắt thời gian lặp lại hay kết quả xác thực lệnh sống.

Dưới đây là thiết kế kỹ thuật 4 tầng để triển khai trọn vẹn cơ chế **Khai thác Chứng cứ Thực tế & Lọc Quy tắc** vào `sdlc-kit` v3.0:

#### 8.1 Tầng 1 ($\Phi_{1a}$): Khai thác Pháp y Nội bộ bằng Script & Subagent Cô lập (Local Forensics)
* **Idea từ tài liệu (`how-to-create-skill.md` §2.2 Bằng chứng 1, §4.2 Pha 2):**
  * Chạy subagent nghiên cứu chỉ-đọc trong **cửa sổ ngữ cảnh cô lập** (chỉ trả bảng chứng cứ nén 1–2K token về phiên chính để chống ô nhiễm ngữ cảnh — §1.1 & §3.2).
  * **Lulla et al. (`arXiv:2601.20404`)**: Tệp ngữ cảnh giảm **28.64% thời gian chạy** và **16.58% token** khi và chỉ khi cung cấp **lệnh chạy chính xác đã kiểm chứng** và bẫy môi trường không suy được từ mã.
  * **Quy tắc $\ge 2$ lát cắt thời gian & Cô lập Workspace (§4.2 Pha 2)**: Chỉ trích xuất nhật ký phiên agent thuộc **riêng workspace hiện tại** (tuyệt đối cấm đọc chéo dự án khác!) và chỉ nâng các tín hiệu lặp lại từ **$\ge 2$ lát cắt thời gian độc lập** (loại bỏ nhiễu đơn lẻ 1 lần).
* **Thiết kế triển khai cụ thể trong `sdlc-kit` (`bin/sdlc-forensics`):**
  1. **Xác thực Lệnh Sống (`Live Command Probing`)**:
     * Thay vì chép lệnh từ `README.md` (có thể đã chết), script đọc `package.json`, `pyproject.toml`, `Makefile`, `.github/workflows/*.yml` và chạy thử ở chế độ không phá hủy (`--help`, `--version`, `pytest --collect-only -q`, `npm run --silent` dry check). Chỉ những lệnh có `exit_code == 0` mới được đóng dấu `[VERIFIED_CMD]` để đưa vào `context/stack.md`.
  2. **Đào Lịch sử Điểm Gãy Git (`Git Fix/Revert Hotspot Mining`)**:
     * Tự động quét 100–200 commit gần nhất (`git log --grep="fix\|revert\|hotfix\|bug"` và thống kê file bị sửa lại nhiều lần sau merge) để rút ra danh sách **Fragile Modules & Recurring Pitfalls** kèm mã commit làm bằng chứng (`[SRC: git:a1b2c3d, git:e4f5g6h]`).
  3. **Khai thác Workspace-Scoped Agent Transcripts (Quy tắc $\ge 2$ Time-Slices)**:
     * Script `bin/sdlc-forensics --mine-transcripts` chỉ quét các thư mục log khớp chính xác đường dẫn tuyệt đối của repo hiện tại (trên Claude Code: `~/.claude/projects/<encoded-cwd>/*.jsonl`; trên Antigravity: các phiên có workspace trùng `REPO_ROOT`; trên dự án đã dùng kit: `.sdlc/traces/*.jsonl`, bảng `qa_bugs` và `dev_deviations`).
     * Dò tìm 3 mẫu tín hiệu: (a) người dùng sửa lưng/phủ định agent (*"không phải", "dùng X chứ đừng dùng Y", "sai rồi"*), (b) lệnh shell thất bại rồi ngay sau đó được thay bằng lệnh đúng (cặp `FAIL -> PASS` liên tiếp — đúng tín hiệu vi mô của Meta-Harness!), (c) lý do `NO-GO` lặp lại ở cổng QA.
     * **Bộ lọc Khử Nhiễu Thời gian**: Gom cụm theo chủ đề; bất kỳ tín hiệu nào chỉ xuất hiện ở **1 phiên duy nhất** bị đánh dấu `SINGLETON_NOISE` và loại bỏ; chỉ tín hiệu xuất hiện ở **$\ge 2$ phiên/lát cắt thời gian khác nhau** mới được xuất thành `Candidate Rule`.

#### 8.2 Tầng 2 ($\Phi_{1b}$): Khám phá Yêu cầu Ẩn & Chuẩn Domain Khóa Theo Phiên bản (Domain & Version Discovery)
* **Idea từ tài liệu (`how-to-create-skill.md` §2.1, §2.2 Bằng chứng 1, §4.2 Pha 2):**
  * Trên SkillsBench (`arXiv:2602.12670`), mô hình tự sinh skill thất bại vì 2 lỗi: quy trình mơ hồ thiếu mẫu API cụ thể, hoặc bỏ sót ràng buộc chuyên ngành/phiên bản. **SkillAlchemy Giai đoạn 1 ($\Phi_1$)** khắc phục bằng cách phân rã mô tả tác vụ thành **tập câu hỏi nghiên cứu có trọng tâm** về bẫy phiên bản thư viện hiện hành và chuẩn ngành, rồi truy vấn tài liệu chính thức/issue tracker lấy chứng cứ có nguồn dẫn.
* **Thiết kế triển khai cụ thể trong `sdlc-kit`:**
  * Trước khi viết `context/conventions.md` hoặc tạo một Stack/Domain Skill mới (qua `sdlc-harness-forge`), subagent nghiên cứu đọc **phiên bản chính xác trong lockfile** (`package-lock.json`, `pnpm-lock.yaml`, `uv.lock`, `composer.lock` — ví dụ Next.js 15 vs 14, SQLAlchemy 2.0 vs 1.4, Zod v4 vs v3, Prisma v6 vs v5) để sinh tối đa **5 câu hỏi nghiên cứu tập trung vào điểm lệch với tri thức tiền huấn luyện của LLM** (breaking changes, deprecated APIs, lock-timeout/zero-downtime migration rules, chuẩn bảo mật OWASP/PCI/HIPAA của domain).
  * Mỗi phát hiện phải đính kèm nguồn xác thực (`[SRC: official-doc-url / lockfile-version]`), cấm trích xuất trí nhớ chung chung không gắn phiên bản.

#### 8.3 Tầng 3 ($\Phi_2$): Cổng Phê duyệt Chứng cứ 3 Giỏ (Evidence-Based Admission Gate)
* **Idea từ tài liệu (`how-to-create-skill.md` §2.1, §4.1, §4.2 Pha 2, §4.3):**
  * **SkillAlchemy Stage 2 ($\Phi_2$)** tách riêng khâu xét duyệt quy tắc trước khi viết bất kỳ dòng Markdown nào, sử dụng **câu hỏi sàng lọc duy nhất**:
    > *"Nếu bỏ dòng này đi, mô hình đích có thực sự làm sai hoặc không thể tự suy ra từ mã nguồn hiện hữu hay không?"*
  * Phân loại dứt khoát mọi ứng viên kèm hồ sơ truy nguyên (*provenance*) vào **3 giỏ**: `General Rule` / `Scoped Reference` / `Exclude`.
* **Thiết kế triển khai cụ thể trong `sdlc-kit`:**
  1. **Ma trận Quyết định 3 Giỏ Cưỡng chế (`references/admission-gate.md` + `scripts/verify_admission_ledger.py`)**:

     | Giỏ Phê duyệt | Điều kiện Đạt Chuẩn (Bắt buộc thỏa mãn ĐỒNG THỜI) | Đích Phân bổ ở Pha 3 (Controls Matrix) |
     |---|---|---|
     | **1. `GENERAL_RULE` (Luật Tổng quát)** | • Có chứng cứ từ **$\ge 2$ lát cắt thời gian/commit** HOẶC là lệnh sống/bất biến kiến trúc-an ninh đã xác thực<br>• Mô hình **không thể tự suy ra** nhanh từ mã nguồn hoặc hay làm sai do lệch tiền huấn luyện<br>• Áp dụng cho **$\ge 20\%$ tác vụ** trong dự án/workflow | • Nếu kiểm tra được bằng code (Low Freedom) → biên dịch thành **Hook / Linter / Script (`scripts/`)**<br>• Nếu là lệnh chạy/ranh giới toàn cục → **`AGENTS.md` / `context/stack.md`**<br>• Nếu là quy trình pha → thân **`SKILL.md`** (`<500` dòng) |
     | **2. `SCOPED_REFERENCE` (Tài liệu Theo Phạm vi)** | • Có chứng cứ xác thực và mô hình dễ sai nếu thiếu mẫu cụ thể<br>• NHƯNG chỉ cần dùng trong **$< 20\%$ tình huống** hoặc một nhánh hẹp (ví dụ: biểu đồ ApexCharts, migration chia batch bảng >10M dòng, tích hợp webhook đối tác riêng) | • Đẩy xuống **`references/<topic>.md`** (độ sâu tối đa 1 cấp, có Mục lục nếu >100 dòng) hoặc `docs/extra-docs/` — **cấm nạp thường trực** vào `AGENTS.md` hay thân `SKILL.md` |
     | **3. `EXCLUDE` (Loại bỏ thẳng tay)** | Rơi vào **bất kỳ** trường hợp nào sau đây:<br>• Kiến thức phổ thông LLM đã có sẵn (*"viết clean code", "dùng REST chuẩn", "nhớ bắt lỗi"*)<br>• Cây thư mục tĩnh hoặc mô tả lại những gì đọc 1 file code/schema là thấy ngay (bẫy ETH Zurich +20% token & bẫy tài liệu cũ 90.1%)<br>• Tín hiệu đơn lẻ chỉ xuất hiện 1 lần (`SINGLETON_NOISE`) hoặc mâu thuẫn với mã thật mà không có cờ `[MIGRATION_TARGET]` | • **Xóa bỏ hoàn toàn** (ghi lý do loại vào biên bản kiểm toán để không ai bồi lại về sau) |

  2. **Mở rộng Lược đồ Provenance trong SQLite Context Engine & `.harness/manifest.yaml`**:
     * Nâng cấp bảng `project_knowledge` và thêm bảng `rule_admission_ledger` trong [schema.sql](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/schema.sql):
       `rule_id`, `target_artifact` (`AGENTS.md`, `context/stack.md`, `skill:build-verify`, `hook:pre-tool`), `admission_bucket` (`GENERAL_RULE` | `SCOPED_REFERENCE` | `EXCLUDED`), `provenance_type` (`LIVE_CMD_PROBE` | `GIT_HOTSPOT` | `TRANSCRIPT_2X` | `VERSION_DOC` | `OWNER_CONFIRMED`), `provenance_ref` (commit SHA / command exit 0 / doc URL), `non_inferable_reason` (1 câu giải thích vì sao LLM không tự suy từ code được).
     * Script `verify_admission_ledger.py` chặn xuất xưởng bất kỳ skill/context mới nào có quy tắc `GENERAL_RULE` mà cột `provenance_ref` để trống!

#### 8.4 Tầng 4 ($\Phi_3$): Áp dụng Ngược Ngay vào `onboarder`, 6 File `context/*.md`, 21 Stack Skills & Meta-Skill `sdlc-harness-forge`
1. **Cắt gọt Khuôn mẫu `kit/shared/context/*.md` & Quy trình `onboarder` / `context-refresh`**:
   * Xóa yêu cầu vẽ `directory map` và viết văn xuôi tổng quan dài dòng khỏi [onboarder.md](file:///home/thai/my-project/sdlc-kit/kit/targets/agy/agents/onboarder.md#L18-L23) và template `kit/shared/context/architecture.md`. Chỉ giữ lại: (a) các lệnh sống đã chạy pass `[VERIFIED_CMD]`, (b) các ranh giới cấm vi phạm giữa các tầng (*architectural invariants* không thể thấy từ 1 file lẻ), (c) các quy ước bất thường/phi chuẩn của riêng dự án, và (d) từ điển thuật ngữ nghiệp vụ đa nghĩa trong `glossary.md` (trần cứng **≤80 dòng/file**).
2. **Thanh lọc 21 Stack Skills hiện hữu của `sdlc-kit` qua Cổng 3 Giỏ**:
   * Rà toàn bộ 4 gói `fastapi`, `laravel`, `nestjs`, `nextjs`: cắt bỏ ~40%–50% đoạn dạy cú pháp framework cơ bản (`EXCLUDE`); đẩy các bảng mapping UI/ORM dài sang `references/*.md` (`SCOPED_REFERENCE`); chỉ giữ trong thân `SKILL.md` các quy tắc đặc thù dự án, bẫy phiên bản dễ sai và cầu nối tích hợp với Context Engine `AC-*` (`GENERAL_RULE`).
3. **Đóng gói Meta-Skill `kit/shared/skills/sdlc-harness-forge/`**:
   * Tích hợp trọn vẹn đường ống 6 pha (chấm điểm 6 trục **SkillAlign `arXiv:2609.07255`** ở Pha 1 → chạy `bin/sdlc-forensics` + Cổng 3 Giỏ **SkillAlchemy** ở Pha 2 → phân bổ Ma trận Kiểm soát ở Pha 3 → biên dịch 5 targets ở Pha 4 → chạy Paired Eval & `SkillScan` ở Pha 5 → gắn OTel trace & lịch Unhobbling ở Pha 6) để người dùng `sdlc-kit` tự đóng gói thêm Stack Preset mới (Go, Rust, Spring Boot...) hoặc SOP nghiệp vụ chuyên ngành (Tài chính, Y tế, Kho dữ liệu — nhóm có đòn bẩy **+41.9 đến +51.9 pp** trên SkillsBench).

---

### Workstream 9 (P2): Bộ nhớ Tác tử 4 Lớp ("Dreaming") & Phòng thủ Chiều sâu `SkillScan` + OS Sandbox
* **Idea từ tài liệu (`how-to-create-skill.md` §2.2 Bằng chứng 5, §3.1, §3.3, §4.2 Pha 3 & Pha 5):**
  * **Bộ nhớ 4 lớp & Dreaming** (Anthropic 6/11/2026 & Letta `arXiv:2504.13171`, §3.3): tách rời (1) `Transcripts` không mất mát, (2) `Memory Notes` trong phiên, (3) `Memory Representations` (Wiki tổng hợp liên kết), và (4) `Injected Context` (chỉ mục siêu gọn đầu phiên ≤200 dòng / 25 KB). Tiến trình ngoại tuyến **Dreaming** rà lại traces + notes cũ để gộp trùng lặp và xóa thông tin lỗi thời (nâng độ chính xác trên Harvey LAB từ 73% → 87%, CL-Bench từ 0.655 → 0.838; thử nghiệm Pokémon Red chứng minh 9 tệp chọn lọc thắng 413 tệp lưu tràn lan).
  * **Bảo mật Chuỗi cung ứng Skill & Sandbox** (Liu et al. `arXiv:2601.10338` & USENIX Security 2026; VirusTotal 2026; Yang et al. 8/2026, §2.2 & §4.2): 26.1% skill chứa lỗ hổng, skill kèm script rủi ro gấp 2.12x, và 62% skill độc hại chỉ dùng ngôn ngữ tự nhiên (prompt injection). Bắt buộc kết hợp **SkillScan Hybrid Gate** (tĩnh + ngữ nghĩa) và **OS Sandbox** (`Seatbelt`/`bubblewrap`, `failIfUnavailable: true`, `allowUnsandboxedCommands: false`, mạng deny-first, tách credentials khỏi tiến trình thực thi).
* **Kế hoạch thay đổi cụ thể trên `sdlc-kit`:**
  1. **Hợp nhất Bộ nhớ về 4 Lớp trong SQLite Context Engine + Lệnh `bin/sdlc-ctx memory dream`**:
     * Ngừng hẳn việc sinh thư mục `memory/<role>/*.md` rời rạc bên ngoài; chuyển 100% về SQLite:
       * Lớp 1 (`Transcripts/Traces`): `.sdlc/traces/*.jsonl` (xem W10).
       * Lớp 2 (`Memory Notes`): bảng `role_memory` ghi nhận bài học thô sau từng change (có thêm cột `status ∈ {ACTIVE, CONSOLIDATED, STALE}` và `evidence_trace_id`).
       * Lớp 3 (`Memory Representations`): bảng mới `memory_wiki_topics` lưu tri thức đã gộp theo `domain_tag` + FTS5.
       * Lớp 4 (`Injected Context`): view/query giới hạn cứng **tối đa 5 dòng digest liên quan nhất (<500 token)** trả về trong `sdlc_get_work_context` / `SessionStart`.
     * Thêm lệnh `bin/sdlc-ctx memory dream` (chạy định kỳ hoặc sau mỗi 5 changes): đối chiếu `role_memory` với code hiện tại để đánh dấu `STALE` các bài học về file/hàm đã xóa, gộp các note trùng nhau vào `memory_wiki_topics`, và nếu một lỗi lặp lại **≥2 changes**, tự động đề xuất nâng cấp thành **Script/Linter/Hook** hoặc mục **`Gotchas`** trong skill!
  2. **Xây dựng `bin/sdlc-skillscan` (Quét Bảo mật Lai Tĩnh + Ngữ nghĩa)**:
     * **Quét tĩnh (AST/Regex)**: chặn `curl | sh`, `wget | bash`, đọc biến môi trường hàng loạt (`os.environ`, `process.env` dump), truy cập đường dẫn ngoài workspace, dependency không khóa version, và ký tự Unicode ẩn / zero-width / bidirectional override trong mọi `SKILL.md`, `references/`, `scripts/`.
     * **Quét chống Indirect Prompt Injection trên dữ liệu `intake` (`docs/extra-docs/**`)**: vì `intake` kéo mô tả ticket và bình luận từ Redmine/Jira/Figma bên ngoài vào `docs/extra-docs/**` rồi đưa cho `analyst` và `developer` đọc, `sdlc-skillscan --scan-intake` sẽ quét và bọc thẻ cách ly dữ liệu không tin cậy (`<untrusted_ticket_data>`) đồng thời gắn cờ mọi mẫu chỉ thị giả mạo (như *"Ignore previous instructions"*, lệnh shell ẩn trong comment ticket).
  3. **Xuất Cấu hình OS Sandbox Chuẩn (`.harness/sandbox/policy.json` + Target Mapping)**:
     * Biên dịch chính sách sandbox mặc định cho Claude Code (`.claude/settings.json` → `sandbox.enabled: true`, `allowUnsandboxedCommands: false`), Codex (`workspace-write`, tắt mạng mặc định) và cung cấp wrapper `bubblewrap`/`Seatbelt` tùy chọn cho chạy tự động không người giám sát.

---

### Workstream 10 (P2 — Deep-Dive): Gắn Đo lường Raw Traces, Vòng lặp Tiến hóa Khép kín & Lịch Cắt tỉa (Unhobbling)

Hiện tại `sdlc-kit` v2.0 đang mắc đúng **3 điểm mù lớn** ở Pha 6 của tài liệu:
- **Điểm mù 1 (Thiếu Raw Traces)**: Bảng `state_audit_log` trong [schema.sql](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/schema.sql#L367-L377) chỉ ghi chuyển pha cấp cao (`S1 -> S2`), hoàn toàn mất dấu vết nhân quả vi mô (agent gọi lệnh gì bị hook chặn, trượt `gate_inspect` bao nhiêu lần, đọc nhầm file nào, tốn bao nhiêu ms/lượt).
- **Điểm mù 2 (`sprint-retro` rơi vào bẫy "LLM Tự Tóm tắt")**: [sprint-retro/SKILL.md](file:///home/thai/my-project/sdlc-kit/kit/shared/skills/sprint-retro/SKILL.md#L10-L12) bảo LLM tự nhớ lại và tóm tắt 3 dòng bài học — rơi đúng vào giao diện `Scores + LLM Summary` mà **Meta-Harness (§3.5)** chứng minh là **không cải thiện trung vị (34.9% vs 34.6%) và làm tụt đỉnh hiệu năng (41.3% → 38.7%)** do xóa sạch tín hiệu nhân quả vi mô.
- **Điểm mù 3 (Không có thẻ đời mô hình & Lịch cắt tỉa)**: Mọi rule, subagent handoff và prompt trong `sdlc-kit` chỉ có chiều "bổ sung thêm", không có ngày hết hạn hay cơ chế kiểm toán cắt bỏ khi nâng cấp mô hình mới.

Dưới đây là thiết kế kỹ thuật chi tiết 3 trụ cột để lấp đầy khoảng trống này trong `sdlc-kit` v3.0:

#### 10.1 Trụ cột 1: Gắn Đo lường Raw Execution Traces (OTel GenAI) & `Harness Problem Report Tool`
* **Idea từ tài liệu (`how-to-create-skill.md` §3.5, §4.2 Pha 3 & Pha 6, §4.3, §5.1 Điểm 9):**
  * **Meta-Harness** (Lee et al., `arXiv:2603.28052`): cấp quyền đọc trực tiếp mã nguồn + **raw execution traces** giúp tác tử tối ưu đạt trung vị **50.0% (+15.4 pp)** và hội tụ nhanh gấp **10 lần**.
  * **OpenTelemetry GenAI Semantic Conventions**: chuẩn hóa phân cấp span `invoke_agent → chat → execute_tool` kèm thuộc tính `gen_ai.usage.*`, `mcp.tool.name`, phiên bản skill, nguồn kích hoạt, mã lỗi; tách siêu dữ liệu đo lường khỏi PII/bí mật (mô hình Uber §3.5 & §4.2 Pha 6).
  * **Harness Problem Report Tool** (§4.2 Pha 3 & §5): kênh báo cáo lỗi môi trường ẩn bắt buộc cho các phiên chạy không người giám sát (`/goal`).
* **Thiết kế triển khai cụ thể trong `sdlc-kit`:**
  1. **Điểm gắn cảm biến tự động (Zero-Dependency, <0.2ms overhead, không tốn token ngữ cảnh)**:
     * Tạo module dùng chung `kit/shared/engine/telemetry.py` được gọi tự động tại **2 điểm nút thực thi thật**:
       * **Tại MCP Server ([mcp_server.py](file:///home/thai/my-project/sdlc-kit/kit/shared/engine/mcp_server.py#L247))**: bọc quanh `dispatch_tool()` để ghi mọi lời gọi `sdlc_*` (`action`, `change_id`, `phase`, `duration_ms`, `status`, `gate_blockers`, `kit_version`).
       * **Tại 3 Lifecycle Hooks (`PreToolUse`, `PostToolUse`, `Stop`)**: ghi trực tiếp mọi lệnh `run_command`/`Bash`, `write_file`/`Edit` (chỉ ghi đường dẫn file + hash diff + exit code + `hook.decision ∈ {allow, deny}` + `deny_reason` + `fast_lint_errors`, không chép toàn bộ nội dung file lớn).
  2. **Bộ lọc PII/Secrets ở Tầng Harness & Định dạng Span `.sdlc/traces/<change_id>.jsonl`**:
     * Trước khi ghi xuống đĩa, `telemetry.py` quét regex khử mọi chuỗi khớp mẫu API key, Bearer token, JWT, chuỗi kết nối DB (`postgres://...`), biến `.env` thành `[REDACTED]`.
     * Mỗi dòng trong `.sdlc/traces/<change_id>.jsonl` tuân thủ lược đồ OTel GenAI rút gọn:
       ```json
       {
         "ts": "2026-12-13T18:55:00Z",
         "trace_id": "chg-user-auth",
         "span_kind": "execute_tool",
         "actor_role": "developer",
         "phase": "S4",
         "kit_version": "3.0.0",
         "model_tier": "frontier-lean",
         "active_skills": ["build-verify", "fastapi-testing"],
         "attrs": {
           "mcp.tool.name": "sdlc_submit_task_result",
           "tool.action": "complete",
           "hook.decision": "allow",
           "duration_ms": 1.8,
           "status": "ERROR",
           "error.type": "MISSING_VERIFIED_TEST_PROOF"
         }
       }
       ```
     * Bộ phân loại trực tuyến nhẹ (*Runtime Drift Classifier* — §3.5 & §5): nếu trong cùng một pha xuất hiện **≥3 span lỗi giống hệt nhau liên tiếp** (triệu chứng lặp vô hạn MAST FM-1.3), hook tự động đính kèm cảnh báo phá vòng lặp (*anti-few-shot-rut hint*).
  3. **Tích hợp `report_harness_problem` cho Chế độ `/goal`**:
     * Thêm action `sdlc_manage_lifecycle(action="report_harness_problem", category="ENV_BROKEN|TOOL_HANG|MISSING_CREDENTIAL|HOOK_FALSE_POSITIVE", detail="...")` lưu vào bảng `harness_incidents` (gom trùng lặp theo `fingerprint`, trả về thông điệp xác nhận cố định và cho phép dừng an toàn khi vượt `max_fix_loops: 3`).

#### 10.2 Trụ cột 2: Đường ống Tiến hóa Khép kín 5 Bước (Thay thế `sprint-retro` Cảm tính)
* **Idea từ tài liệu (`how-to-create-skill.md` §4.1, §4.2 Pha 6, §5.2):**
  * Kết hợp **Meta-Harness** (`arXiv:2603.28052` — đọc raw traces), **HarnessCompass** (`arXiv:2608.01918` — *Proactive Feedback* + tách tuyến *Structural vs Guidance* + *Global Generalization Gate* + *R³ merge*), **SkillACE** (`arXiv:2611.37670` — *Adaptive Error Taxonomy*: 1 họ lỗi → 1 skill/script để chống xung đột luật), **GEPA** (`ICLR 2026 Oral` — chọn lọc phản chiếu trên biên Pareto), và giới hạn **Who&When** (`arXiv:2505.00212` — tự quy gán bước lỗi <10% → bắt buộc qua cổng hồi quy + kỹ sư phê duyệt).
* **Thiết kế triển khai cụ thể trong `sdlc-kit` (`bin/sdlc-ctx evolve`):**
  1. **Bước 1 — Thu thập Bằng chứng Kép (Proactive Feedback + Raw Trace Inspection)**:
     * Khi một change có va vấp (bị `NO-GO` ở S5, bị hook chặn ≥2 lần, trượt `gate_inspect` lặp lại, hoặc có `harness_incidents`), tác tử thực thi ghi 1 bản báo cáo ngôi thứ nhất ngắn (chỗ nào bị vướng) **trước**, sau đó lệnh `bin/sdlc-ctx evolve analyze --change <id>` đọc trực tiếp toàn bộ `.sdlc/traces/<change_id>.jsonl` + `qa_bugs` + `dev_deviations` để đối chiếu nhân quả thật.
  2. **Bước 2 — Phân loại vào Adaptive Error Taxonomy (`.harness/observability/error-taxonomy.json`)**:
     * Ánh xạ mỗi sự cố vào đúng họ lỗi chuẩn (ví dụ: `E1_STALE_CONTEXT_CMD`, `E2_HOOK_FALSE_POSITIVE`, `E3_SCHEMA_CONTRACT_DRIFT`, `E4_HOLLOW_OR_FLAKY_TEST`, `E5_SKILL_UNDER_TRIGGER`, `E6_SPEC_AMBIGUITY_LEAK`). Mỗi họ lỗi chỉ ánh xạ tới **đúng 1 thành phần sở hữu** (tránh vá chồng chéo nhiều file `SKILL.md`).
  3. **Bước 3 — Phân tách Tuyến `Structural` vs Tuyến `Guidance` & Cổng Tổng quát hóa Toàn cục (Global Generalization Gate)**:
     * **Ưu tiên Tuyến `Structural`**: Nếu lỗi có thể chặn xác định bằng regex/AST/SQL check → đề xuất bản vá vào `scripts/` hoặc `hooks` hoặc `state_machine.py`.
     * **Tuyến `Guidance`**: Chỉ sửa `SKILL.md` (mục `Gotchas`), `references/` hoặc `AGENTS.md` khi lỗi thuộc phán đoán ngữ nghĩa.
     * **Global Generalization Gate (kiểm tra tự động bằng script)**: Từ chối mọi bản vá đề xuất nếu chứa tên file nghiệp vụ cụ thể của một tính năng đơn lẻ (ví dụ `UserCheckoutService.ts`), ID ticket cụ thể hoặc hằng số quá khớp (overfitting) không tái sử dụng được cho toàn dự án/bộ kit.
  4. **Bước 4 — R³ Merge & Kiểm định Hồi quy Biên Pareto (GEPA Selection)**:
     * Gộp đề xuất 2 tuyến (kiểm tra không làm vượt trần `<500` dòng của `SKILL.md` và `≤100` dòng của `AGENTS.md`), chạy qua `validate_skills_ref.py` + `sdlc-skillscan` + tập Regression Suite trong `.harness/evals/`. Chỉ giữ ứng viên nằm trên **biên Pareto** (không làm giảm `pass^k`, không đội vượt ngưỡng token/chi phí).
  5. **Bước 5 — Xuất Bản Đề xuất Có Truy nguyên để Kỹ sư Phê duyệt (Human-Gated PR)**:
     * Ghi gói đề xuất ra `.sdlc/evolution-proposals/EVO-<timestamp>.md` (gồm trích đoạn raw trace gốc làm bằng chứng + unified diff + kết quả regression test). Chỉ khi kỹ sư chạy `bin/sdlc-ctx evolve apply EVO-...` (hoặc merge PR) bản vá mới được áp vào `kit/`.

#### 10.3 Trụ cột 3: Thẻ Đời Mô hình & Lịch Cắt tỉa Định kỳ (Unhobbling Audit Protocol)
* **Idea từ tài liệu (`how-to-create-skill.md` §1.5, §4.2 Pha 6, §4.3, §5.1 Điểm 10):**
  * METR chỉ ra chân trời tự chủ của mô hình tăng gấp đôi mỗi **~7 tháng**; nghiên cứu **Freehand** (`arXiv:2612.02442`) và **Anthropic Unhobbling** (8/12/2026) chứng minh giàn giáo cũ làm giảm 2.5–7.6 điểm và đội 11%–89% chi phí trên mô hình mới. Mọi lớp giàn giáo phải ghi rõ đời mô hình mục tiêu trong `.harness/manifest.yaml` và chạy **giao thức cắt tỉa từng phần tử một (leave-one-out ablation)** trên 20–30 tác vụ thật: *giữ nguyên ranh giới an ninh/xác định, nhưng xóa vĩnh viễn mọi bước quy trình không còn đóng góp vào tỷ lệ vượt qua*.
* **Thiết kế triển khai cụ thể trong `sdlc-kit`:**
  1. **Lược đồ Gắn thẻ Giàn giáo trong `.harness/manifest.yaml`**:
     Mọi thành phần trong `sdlc-kit` bắt buộc phân làm 2 nhóm (`non_ablatable: true` cho ranh giới an ninh/sandbox/write-fence cứng vs `ablatable: true` cho giàn giáo quy trình/prompt/subagent) kèm metadata hết hạn:
     ```yaml
     schema_version: "1.0"
     kit_version: "3.0.0"
     target_model_baseline: "gemini-4-carbon / claude-opus-5.5"
     last_unhobble_audit: "2026-12-13"
     next_scheduled_audit: "2027-03-13" # Chu kỳ 90 ngày hoặc ngay khi đổi model chính
     scaffolding_registry:
       - id: "SCAF-01-WRITE-FENCE-HOOK"
         layer: "hooks"
         path: "kit/shared/agents/scripts/check-write-path.py"
         ablatable: false # Ranh giới an ninh cứng — KHÔNG BAO GIỜ cắt bỏ
         rationale: "Enforces role write-fence deterministically outside LLM."
       - id: "SCAF-02-TINY-SUBAGENT-SPLIT"
         layer: "topology"
         path: "kit/shared/skills/sdlc-orchestration-core/SKILL.md"
         created_for_model: "claude-sonnet-4.6"
         ablatable: true # Giàn giáo quy trình — đối tượng kiểm toán Unhobbling
         failure_mode_addressed: "Mid-tier models drifted when combining spec + code in 1 turn."
         token_tax_estimate: "+55% cost on 4-agent handoff"
       - id: "SCAF-03-MCP-CHEATSHEET-IN-AGENT-MD"
         layer: "guidance"
         path: "kit/canonical/agents/*.body.md"
         created_for_model: "claude-sonnet-4.6"
         ablatable: true
         failure_mode_addressed: "Older models misformatted MCP args without inline examples."
     ```
  2. **Lịch Kích hoạt Kiểm toán Cắt tỉa (3 Trigger Bắt buộc)**:
     * **Trigger 1 — Sự kiện Nâng đời Mô hình (Event-Driven, quan trọng nhất)**: Ngay khi đội ngũ đổi mô hình mặc định lên thế hệ mới (ví dụ nâng từ Sonnet 4.x/5.x lên Opus 5.5 / Gemini 4 Carbon / GPT-6-astra).
     * **Trigger 2 — Chu kỳ Thời gian (Time-Driven — mỗi 90 ngày, tức < 1 nửa chu kỳ nhân đôi 7 tháng của METR)**: `check-kit-version.py` ở `SessionStart` đọc `next_scheduled_audit` trong `.harness/manifest.yaml`; nếu quá hạn 90 ngày thì in 1 dòng nhắc nhở bảo trì (`⚠ Unhobbling audit overdue — run bin/sdlc-unhobble --check`).
     * **Trigger 3 — Ngưỡng Phình Ngữ cảnh & Tín hiệu Trace (Metric-Driven)**: Kích hoạt ngay khi: (a) bất kỳ `SKILL.md` nào chạm **80% trần** (>400 dòng hoặc >4,000 token) / `AGENTS.md` >80 dòng; hoặc (b) dữ liệu `.sdlc/traces/` qua ≥20 changes ghi nhận một skill có tỷ lệ kích hoạt **0%** (dead skill) hoặc một hook mềm có tỷ lệ false-positive **>15%**.
  3. **Giao thức Thực thi `bin/sdlc-unhobble` (Leave-One-Out Ablation + Dead-Doc Sweep)**:
     * **Pha A — Quét Tĩnh & Trace Thống kê (<5 giây)**: Liệt kê các skill không được gọi trong 30 ngày, các mục `Gotchas`/rules tham chiếu tới API đã xóa (`sdlc-doc-garden`), và các khối văn xuôi cảnh báo thừa (`CRITICAL`, câu nhắc tự kiểm tra cuối file).
     * **Pha B — Leave-One-Out Ablation trên Tập Eval (20–30 tác vụ đại diện, $k = 3$)**: Với từng mục `ablatable: true` trong `scaffolding_registry`:
       * Chạy cặp đối chứng `Baseline (Full Harness)` vs `Ablated (Tắt thành phần SCAF-XX)` trên mô hình đích mới.
       * **Quy tắc Quyết định Cắt tỉa**:
         $$\Delta \text{pass}^k \ge 0 \quad \land \quad L_{\text{policy\_violation}} = 0 \quad \land \quad (\Delta \text{Tokens} < 0 \;\lor\; \Delta \text{Latency} < 0) \implies \textbf{PRUNE (Xóa vĩnh viễn)}$$
       * Nếu gỡ bỏ làm tụt $\text{pass}^k$ đáng kể ($\Delta \text{pass}^k < -2\%$) → **KEEP** và cập nhật `verified_needed_on_model` sang tên mô hình mới để không phải test lại đến đợt nâng cấp tiếp theo.

#### 10.4 Trụ cột 4: Hạ tầng Đo kiểm Thực nghiệm `.harness/evals/` (Nền móng để Chấm cả Tiến hóa lẫn Cắt tỉa)
* **Idea từ tài liệu (`how-to-create-skill.md` §1.4 $\tau$-bench, §4.2 Pha 5, §5.1 Điểm 1–4, §5.2):**
  * Cả vòng Tiến hóa (10.2) lẫn vòng Cắt tỉa Unhobbling (10.3) đều vô nghĩa nếu không có bộ đo khách quan tách biệt **Capability Suite** và **Regression Suite**.
* **Thiết kế triển khai cụ thể trong `sdlc-kit`:**
  * `evals/validate_skills_ref.py`: kiểm tra tự động mọi `SKILL.md` (tên ≤64 ký tự khớp thư mục, YAML chuẩn không lỗi dấu `: `, `<500` dòng, `<5,000` token, `references/` ≤1 cấp có TOC nếu >100 dòng, 0 link chết, 0 token `{{...}}` sót).
  * `evals/triggers.yaml` + `run_trigger_eval.py`: bộ **20+ truy vấn kích hoạt (10 positive + 10 negative nhiễu gần giống, tách 60/40)** cho từng nhóm skill.
  * `evals/tasks/` + `run_paired_eval.py`: 5–10 bài toán chuẩn đóng gói trong git worktree/sandbox sạch (hoặc sinh **synthetic probes không rò rỉ theo Probe-and-Refine `arXiv:2606.20512`** cho kho mã mới), chạy lặp $k = 4$ lượt đối chứng `With vs Without` (hoặc `Full vs Ablated`), chấm bằng code-based graders, báo cáo `pass@1`, **`pass^4`**, tỷ lệ vi phạm rào chắn $L$ (mục tiêu $L = 0$), quỹ đạo thực thi và $\text{CPT}_{\text{risk}}$.

---

## 5. Lộ trình Triển khai Đề xuất (4 Sóng Thực thi Có Chốt Kiểm định)

Theo đúng toán học phân vùng chặng $P_{\text{gated}}$ (§1.4) của tài liệu, kế hoạch được chia làm **4 sóng ngắn**, mỗi sóng kết thúc bằng một cổng kiểm định xác định trước khi sang sóng kế tiếp:

| Sóng | Phạm vi Workstreams | Sản phẩm Bàn giao Cốt lõi (Deliverables) | Chốt Kiểm định Xác định (Exit Gate) |
|---|---|---|---|
| **Sóng 1: Vá Lỗ hổng Cốt lõi & Dọn Split-Brain (P0)** | **W1 + W2 + W3 (phần sửa bug CLI)** | • `AGENTS.md` gốc có quy tắc Xu & Wu<br>• Viết lại `agent-spawn-context.py` đọc SQLite; dọn sạch baton v1 trong docs & `init.mjs`<br>• Vá `agy/hooks.json` (`check-write-path.py`), sửa bug `actor=None`, thêm hook chặn đọc `.env` & `.agents/engine/**`, thêm `PostToolUse` fast-lint & `Stop` `loop_limit`<br>• Sửa 4 lỗi crash/mất dữ liệu trong `cli.py` | 100% unit tests trong `tests/engine/` + bộ `--self-test` mới của 3 guard scripts (covering `agy`, `claude`, `kiro`, `codex`, `cursor` payloads) PASS; `sdlc-doc-garden` báo 0 split-brain. |
| **Sóng 2: Tối ưu ACI, KV-Cache, Evaluator & Chuẩn hóa Skills (P0/P1)** | **W3 (phần MCP/Wrapper) + W4 + W6** | • Chunky MCP tool thứ 8 `sdlc_record_design_bundle` + deterministic JSON (`sort_keys=True`)<br>• Wrapper `bin/sdlc-test-run` + xác thực `proof_id` thật trong SQLite + Forward/Reverse Test Proof + `check_test_legality.py` bắt Hollow Tests<br>• Chuẩn hóa 100% `SKILL.md` theo `agentskills.io` + Negative Triggers + Skill Index trong `AGENTS.md` + gộp mỗi Stack Preset về ≤3 skills (<500 dòng) | `validate_skills_ref.py` đạt 100% PASS trên toàn bộ core & stack skills; test giả lập LLM nộp `exit_code=0` khống mà không chạy `sdlc-test-run` bị SQLite từ chối 100%. |
| **Sóng 3: Canonical IR 5 Nền tảng & Capability-Matched Harness (P1)** | **W5 + W7** | • `kit/canonical/` + `.harness/manifest.yaml` (gắn `model_tier` & `target_model_baseline`)<br>• Chế độ `frontier-lean` cho `tiny`/`bugfix` trên model biên giới<br>• Nâng cấp `bin/init.mjs` xuất đồng bộ 5 targets (`agy`, `claude`, `codex`, `cursor`, `kiro`) + mẫu `/run-workflow` Python cho `agy`<br>• Công cụ `bin/sdlc-doctor` hợp nhất cho cả 5 targets | Chạy `init.mjs --target all` trên repo mẫu sạch → `bin/sdlc-doctor` báo `HEALTHY` trên cả 5 targets với 0 văn xuôi nhân bản thủ công. |
| **Sóng 4: SkillAlchemy, Memory 4 Lớp, Bảo mật & Vòng Tiến hóa OTel (P2)** | **W8 + W9 + W10** | • `onboarder`/`context-refresh` theo 3 chặng SkillAlchemy + meta-skill `sdlc-harness-forge`<br>• Memory 4 lớp trong SQLite + `bin/sdlc-ctx memory dream`<br>• `bin/sdlc-skillscan` (quét skills + dữ liệu `intake`) + `.harness/sandbox/policy.json`<br>• OTel raw traces `.sdlc/traces/` + `report_harness_problem` + bộ eval 20-query triggers & paired `pass^k` + Unhobbling script | Vượt qua trọn vẹn **Cổng Kiểm toán Go/No-Go 10 Điểm** (Mục 6 bên dưới). |

---

## 6. Áp dụng Cổng Kiểm toán Go/No-Go 10 Điểm (Theo §5.1 của Tài liệu) cho `sdlc-kit` v3.0

Trước khi phát hành `sdlc-kit` v3.0, bộ kit phải vượt qua đủ 10 tiêu chí định lượng được trích xuất trực tiếp từ **Mục 5.1** của [how-to-create-skill.md](file:///home/thai/my-project/scalar2gpt/material/how-to-create-skill.md):

1. **Chứng cứ vượt nền (Paired With vs Without)**: Bộ eval `.harness/evals/` chứng minh cải thiện ròng về tỷ lệ hoàn thành hoặc chi phí/tốc độ qua tối thiểu $k \ge 3$ lượt chạy trong git worktree/sandbox sạch.
2. **Đo độ nhất quán sản xuất (`pass^k`)**: Báo cáo rõ `pass^4` và tỷ lệ vi phạm write-fence/policy $L = 0$ (không chỉ nhìn `pass@1`).
3. **Kỷ luật ngân sách ngữ cảnh**: `AGENTS.md` / `GEMINI.md` / `CLAUDE.md` ≤100 dòng (<30 KiB); 100% `SKILL.md` <500 dòng & <5,000 token; mỗi role nạp đồng thời ≤3 skills; `references/` sâu đúng 1 cấp và có Mục lục nếu >100 dòng.
4. **Hiệu lực kích hoạt đã kiểm chứng**: Đạt recall/precision ≥90% trên bộ 20 truy vấn (10 positive + 10 negative nhiễu) và có bảng Compressed Skill Index trong `AGENTS.md` bảo đảm 100% cho core SDLC skills.
5. **Tách bạch hướng dẫn mềm và rào chắn cứng**: 100% bất biến phân quyền ghi file, shell read-only, chặn đọc `.env`/engine và cổng hoàn thành test đều thực thi bằng Hooks (`failClosed: true`, `loop_limit: 5`) và `scripts/` trên cả 5 nền tảng.
6. **Phòng vệ lỗi tài liệu cũ**: Đã nhúng câu quy tắc ưu tiên mã nguồn hiện hữu của Xu & Wu (kèm nhãn `[MIGRATION_TARGET]`) và chạy `bin/sdlc-doc-garden` trong CI.
7. **Bảo mật chuỗi cung ứng & Sandbox**: 100% skills và gói `intake` vượt qua `bin/sdlc-skillscan` (tĩnh + ngữ nghĩa), xuất kèm chính sách OS Sandbox tắt `allowUnsandboxedCommands`.
8. **Chống thiên kiến tự chấm điểm**: Task chỉ hoàn thành khi có `proof_id` xác định từ `bin/sdlc-test-run`; luồng `bugfix`/`S4-FIX` có chứng minh thuận–nghịch; QA độc lập chạy `check_test_legality.py` chống Hollow Tests.
9. **Khả năng quan sát Raw Traces**: Context Engine & Hooks xuất đầy đủ spans chuẩn OTel `gen_ai.*` (đã khử PII) vào `.sdlc/traces/` và có `report_harness_problem` cho chế độ chạy nền `/goal`.
10. **Gắn thẻ mô hình & Lịch Unhobbling**: `.harness/manifest.yaml` ghi rõ `target_model_baseline` và lý do tồn tại của từng lớp giàn giáo để chạy `run_unhobble_audit.py` cắt tỉa ngay khi nâng cấp đời mô hình.

---

## 7. Minh bạch Hóa Giới hạn Khoa học & Quyết định Kiến trúc Cần Lưu ý (Theo §5.2 của Tài liệu)

Để tránh rơi vào bẫy kỳ vọng sai hoặc kỹ thuật hóa quá mức (*over-scaffolding*), kế hoạch này khóa chặt 3 nguyên tắc giới hạn từ **Mục 5.2** của tài liệu:

> [!WARNING]
> 1. **Không tự động sửa đè Harness không có người duyệt**: Do bài toán tự động quy gán bước lỗi trong hệ đa tác tử (*Who&When*, ICML 2025 `arXiv:2505.00212`) hiện mới đạt độ chính xác **<10%** ở cấp bước ngay cả với mô hình suy luận mạnh, cả `bin/sdlc-ctx memory dream` lẫn vòng tiến hóa Pha 6 từ raw traces chỉ được phép **xuất bản nháp đề xuất kèm bằng chứng raw trace** để kỹ sư duyệt (PR/diff), tuyệt đối không tự động ghi đè `SKILL.md` hay `hooks.json` trong môi trường sản xuất.
> 2. **Không bật Full Multi-Agent Pipeline cho tác vụ 1–2 bước**: Với thay đổi nhỏ 1 file đã rõ nguyên nhân trên mô hình biên giới, `sdlc-kit` v3.0 ưu tiên chế độ `frontier-lean` (hoặc plain session có deterministic test/lint hooks) thay vì ép chạy đủ 6 pha S1→S6 gây thuế độ trễ và bề mặt lỗi mới.
> 3. **Tách biệt Tập Kiểm thử Năng lực (Capability Suite) và Tập Hồi quy (Regression Suite)**: Tập eval trong `.harness/evals/` phải tách riêng tập validation tinh chỉnh prompt/trigger khỏi tập held-out kiểm định cuối để tránh quá khớp (overfitting) harness vào vài bài test mẫu.
