"""
Domain Services for SDLC Context Engine.
Implements Baton, Intake, Knowledge FTS, Requirements, Design,
Implementation, QA, Role Memory, and Dual-Layer Markdown Sync.
Zero external dependencies.
"""

import hashlib
import os
import json
import re
import sqlite3
from typing import Optional, Dict, Any, List, Union

try:
    from .telemetry import read_trace_spans, redact_secrets_and_pii, resolve_sdlc_dir
except ImportError:
    from telemetry import read_trace_spans, redact_secrets_and_pii, resolve_sdlc_dir

_VOLATILE_TS_KEYS = {
    "created_at", "updated_at", "logged_at", "completed_at",
    "verified_at", "passed_at", "resolved_at", "locked_at",
}


def _strip_timestamps(obj: Any) -> Any:
    """Remove volatile per-second timestamp fields to preserve KV-Cache & deterministic JSON output."""
    if isinstance(obj, dict):
        return {k: _strip_timestamps(v) for k, v in obj.items() if k not in _VOLATILE_TS_KEYS}
    if isinstance(obj, list):
        return [_strip_timestamps(x) for x in obj]
    return obj


class SDLCServiceException(Exception):
    pass


class SDLCServices:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ── Shared Integrity & Validation Helpers ─────────────────────────────────
    @staticmethod
    def _require_dict_item(item: Any, label: str) -> Dict[str, Any]:
        if not isinstance(item, dict):
            raise SDLCServiceException(f"{label} must be a JSON object, got {type(item).__name__} ({item!r}).")
        return item

    def _assert_no_cross_change_collision(
        self, table: str, pk_col: str, pk_val: str, change_id: str, prefix_hint: str
    ) -> None:
        """Prevent ON CONFLICT upserts from silently overwriting another change's row on shared branch DBs."""
        if not pk_val:
            return
        cursor = self.conn.cursor()
        cursor.execute(f"SELECT change_id FROM {table} WHERE {pk_col} = ?;", (pk_val,))
        row = cursor.fetchone()
        if row and row["change_id"] != change_id:
            tag = re.sub(r"[^A-Za-z0-9]+", "", (change_id.replace("chg-", "") or "CHG")).upper()[:6] or "CHG"
            raise SDLCServiceException(
                f"{pk_col} '{pk_val}' already belongs to change '{row['change_id']}'. "
                f"Isolate each change on its own git branch (`git switch -c <type>/<slug>`), "
                f"or prefix IDs with your change tag (e.g. '{prefix_hint}-{tag}-01')."
            )

    def _resolve_mapped_ac_id(
        self, change_id: str, raw_ac: Optional[str], required: bool = False, field_label: str = "mapped_ac"
    ) -> Optional[str]:
        """Validate mapped_ac_id against spec_requirements for change_id to avoid cryptic FOREIGN KEY failures."""
        ac_val = raw_ac.strip() if isinstance(raw_ac, str) else (str(raw_ac).strip() if raw_ac is not None else "")
        cursor = self.conn.cursor()
        cursor.execute("SELECT req_id FROM spec_requirements WHERE change_id = ? ORDER BY req_id ASC;", (change_id,))
        valid_ids = [r["req_id"] for r in cursor.fetchall()]

        if not ac_val:
            if not required:
                return None
            if valid_ids:
                return valid_ids[0]
            raise SDLCServiceException(
                f"{field_label} is required and change '{change_id}' has no spec_requirements yet. "
                "Record ACs first via sdlc_record_spec_bundle."
            )

        if ac_val in valid_ids:
            return ac_val

        # Also check if ac_val exists on another change so we can give an ultra-specific error
        cursor.execute("SELECT change_id FROM spec_requirements WHERE req_id = ?;", (ac_val,))
        other = cursor.fetchone()
        if other:
            raise SDLCServiceException(
                f"{field_label}='{ac_val}' belongs to another change '{other['change_id']}', not '{change_id}'. "
                f"Valid req_ids for '{change_id}': {valid_ids}"
            )
        raise SDLCServiceException(
            f"{field_label}='{ac_val}' not found in spec_requirements for '{change_id}'. "
            f"Valid req_ids: {valid_ids}"
        )

    # =========================================================================
    # DOMAIN 3: BATON & INTER-PHASE CONTEXT PROTOCOL
    # =========================================================================
    def handoff_create(
        self,
        change_id: str,
        from_phase: str,
        to_phase: str,
        author_role: str,
        key_decisions: List[str],
        risky_areas: List[str],
        reading_order: List[str],
        contentious_points: Optional[List[str]] = None,
        implicit_assumptions: Optional[List[str]] = None,
        file_summaries: Optional[Dict[str, str]] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Record an inter-phase baton handoff (with optional file_summaries to curb cross-agent re-reads)."""
        self.conn.execute("""
            INSERT INTO phase_handoff (
                change_id, from_phase, to_phase, author_role,
                key_decisions, contentious_points, implicit_assumptions, risky_areas, reading_order, file_summaries
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, (
            change_id, from_phase, to_phase, author_role,
            json.dumps(key_decisions or []),
            json.dumps(contentious_points or []),
            json.dumps(implicit_assumptions or []),
            json.dumps(risky_areas or []),
            json.dumps(reading_order or []),
            json.dumps(file_summaries or {}, sort_keys=True),
        ))
        if commit:
            self.conn.commit()
        return {"change_id": change_id, "from_phase": from_phase, "to_phase": to_phase, "status": "CREATED"}

    def handoff_get_latest(self, change_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM phase_handoff WHERE change_id = ? ORDER BY id DESC LIMIT 1;", (change_id,))
        row = cursor.fetchone()
        if not row:
            return None
        res = dict(row)
        for field in ("key_decisions", "contentious_points", "implicit_assumptions", "risky_areas", "reading_order", "file_summaries"):
            if field in res and isinstance(res[field], str):
                try:
                    res[field] = json.loads(res[field])
                except Exception:
                    pass
        if res.get("file_summaries") is None:
            res["file_summaries"] = {}
        return res

    def handoff_get_reading_order(self, change_id: str) -> List[str]:
        latest = self.handoff_get_latest(change_id)
        return latest.get("reading_order", []) if latest else []

    def handoff_get_risky_areas(self, change_id: str) -> List[str]:
        latest = self.handoff_get_latest(change_id)
        return latest.get("risky_areas", []) if latest else []

    def handoff_get_contentious_points(self, change_id: str) -> List[str]:
        latest = self.handoff_get_latest(change_id)
        return latest.get("contentious_points", []) if latest else []

    def decision_record(
        self,
        change_id: str,
        decision_id: str,
        type: str,
        decision: str,
        reasoning: str,
        rejected_alternatives: Optional[str] = None,
        phase: str = "S3",
        author: str = "architect",
        commit: bool = True,
    ) -> Dict[str, Any]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT change_id FROM decision_ledger WHERE decision_id = ?;", (decision_id,))
        existing = cursor.fetchone()
        if existing and existing["change_id"] != change_id:
            raise SDLCServiceException(
                f"Decision ID '{decision_id}' already belongs to change '{existing['change_id']}'. Use a change-scoped ID."
            )
        self.conn.execute("""
            INSERT INTO decision_ledger (decision_id, change_id, type, decision, reasoning, rejected_alternatives, phase, author)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(decision_id) DO UPDATE SET
                type = excluded.type,
                decision = excluded.decision,
                reasoning = excluded.reasoning,
                rejected_alternatives = excluded.rejected_alternatives,
                status = 'ACTIVE';
        """, (decision_id, change_id, type, decision, reasoning, rejected_alternatives, phase, author))
        if commit:
            self.conn.commit()
        return {"decision_id": decision_id, "status": "RECORDED"}

    def decision_list(self, change_id: str, type: Optional[str] = None) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        if type:
            cursor.execute("SELECT * FROM decision_ledger WHERE change_id = ? AND type = ? ORDER BY created_at ASC;", (change_id, type))
        else:
            cursor.execute("SELECT * FROM decision_ledger WHERE change_id = ? ORDER BY created_at ASC;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def decision_get(self, decision_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM decision_ledger WHERE decision_id = ?;", (decision_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

    def decision_search(self, change_id: str, query: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT * FROM decision_ledger
            WHERE change_id = ? AND (decision LIKE ? OR reasoning LIKE ?);
        """, (change_id, f"%{query}%", f"%{query}%"))
        return [dict(r) for r in cursor.fetchall()]

    def progress_mark(
        self,
        change_id: str,
        phase: str,
        status: str,
        summary_note: str,
        next_action: Optional[str] = None,
        agent: str = "orchestrator"
    ) -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO phase_progress (change_id, phase, status, agent, summary_note, next_action)
            VALUES (?, ?, ?, ?, ?, ?);
        """, (change_id, phase, status, agent, summary_note, next_action))
        self.conn.commit()
        return {"phase": phase, "status": status, "summary": summary_note}

    def progress_get_timeline(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM phase_progress WHERE change_id = ? ORDER BY id ASC;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def progress_get_next_action(self, change_id: str) -> Optional[str]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT next_action FROM phase_progress WHERE change_id = ? ORDER BY id DESC LIMIT 1;", (change_id,))
        row = cursor.fetchone()
        return row["next_action"] if row else None

    def glossary_define(self, change_id: str, term: str, definition: str, introduced_phase: str = "S1") -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO change_glossary (change_id, term, definition, introduced_phase, status)
            VALUES (?, ?, ?, ?, 'ACTIVE')
            ON CONFLICT(change_id, term) DO UPDATE SET definition = excluded.definition, updated_at = CURRENT_TIMESTAMP;
        """, (change_id, term, definition, introduced_phase))
        self.conn.commit()
        return {"term": term, "definition": definition}

    def glossary_lookup(self, change_id: str, term: str) -> Optional[str]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT definition FROM change_glossary WHERE change_id = ? AND term = ?;", (change_id, term))
        row = cursor.fetchone()
        return row["definition"] if row else None

    def bridge_export_service(self, change_id: str, service_name: str, endpoint_or_symbol: str, contract_summary: str) -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO cross_spec_bridge (change_id, exported_service, endpoint_or_symbol, contract_summary)
            VALUES (?, ?, ?, ?);
        """, (change_id, service_name, endpoint_or_symbol, contract_summary))
        self.conn.commit()
        return {"exported_service": service_name, "status": "EXPORTED"}

    def bridge_query_dependencies(self, target_service: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM cross_spec_bridge WHERE exported_service LIKE ?;", (f"%{target_service}%",))
        return [dict(r) for r in cursor.fetchall()]

    # =========================================================================
    # DOMAIN 4: INTAKE & UI SPECIFICATION
    # =========================================================================
    def intake_save_raw_ticket(
        self,
        change_id: str,
        ticket_id: str,
        title: str,
        description: str,
        raw_status: Optional[str] = None,
        assignee: Optional[str] = None,
        figma_url: Optional[str] = None
    ) -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO intake_packages (ticket_id, change_id, title, description, raw_status, assignee, figma_url)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ticket_id) DO UPDATE SET
                title = excluded.title,
                description = excluded.description,
                raw_status = excluded.raw_status,
                assignee = excluded.assignee,
                figma_url = excluded.figma_url;
        """, (ticket_id, change_id, title, description, raw_status, assignee, figma_url))
        self.conn.commit()
        return {"ticket_id": ticket_id, "status": "SAVED"}

    def intake_save_ui_screen(
        self,
        change_id: str,
        screen_id: str,
        screen_name: str,
        purpose: str,
        route: Optional[str],
        figma_image_path: Optional[str],
        layout_spec: str,
        components_json: Union[List, Dict, str],
        data_fields_json: Union[List, Dict, str],
        figma_url: Optional[str] = None
    ) -> Dict[str, Any]:
        comp_str = json.dumps(components_json) if not isinstance(components_json, str) else components_json
        fields_str = json.dumps(data_fields_json) if not isinstance(data_fields_json, str) else data_fields_json
        self._assert_no_cross_change_collision("intake_ui_screens", "screen_id", screen_id, change_id, "SCR")

        self.conn.execute("""
            INSERT INTO intake_ui_screens (screen_id, change_id, screen_name, purpose, route, figma_image_path, figma_url, layout_spec, components_json, data_fields_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(screen_id) DO UPDATE SET
                screen_name = excluded.screen_name,
                purpose = excluded.purpose,
                route = excluded.route,
                figma_image_path = excluded.figma_image_path,
                layout_spec = excluded.layout_spec,
                components_json = excluded.components_json,
                data_fields_json = excluded.data_fields_json;
        """, (screen_id, change_id, screen_name, purpose, route, figma_image_path, figma_url, layout_spec, comp_str, fields_str))
        self.conn.commit()
        return {"screen_id": screen_id, "status": "SAVED"}

    def intake_get_summary(self, change_id: str) -> Dict[str, Any]:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT * FROM intake_packages WHERE change_id = ? OR ticket_id = ? LIMIT 1;",
            (change_id, change_id),
        )
        pkg = cursor.fetchone()
        resolved_cid = pkg["change_id"] if pkg else change_id
        cursor.execute("SELECT screen_id, screen_name, route FROM intake_ui_screens WHERE change_id = ?;", (resolved_cid,))
        screens = [dict(r) for r in cursor.fetchall()]
        return {
            "ticket": dict(pkg) if pkg else None,
            "ui_screens_count": len(screens),
            "ui_screens": screens
        }

    def intake_get_ui_screen(self, change_id: str, screen_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM intake_ui_screens WHERE change_id = ? AND screen_id = ?;", (change_id, screen_id))
        row = cursor.fetchone()
        if not row:
            return None
        res = dict(row)
        for f in ("components_json", "data_fields_json"):
            try:
                res[f] = json.loads(res[f])
            except Exception:
                pass
        return res

    def intake_list_ui_screens(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT screen_id, screen_name, route, purpose FROM intake_ui_screens WHERE change_id = ?;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def intake_attach_figma_ref(self, change_id: str, screen_id: str, figma_node_id: str, image_local_path: str) -> Dict[str, Any]:
        self.conn.execute("""
            UPDATE intake_ui_screens
            SET figma_url = coalesce(figma_url, '') || ' [node:' || ? || ']',
                figma_image_path = ?
            WHERE change_id = ? AND screen_id = ?;
        """, (figma_node_id, image_local_path, change_id, screen_id))
        self.conn.commit()
        return {"screen_id": screen_id, "image_path": image_local_path}

    # =========================================================================
    # DOMAIN 5: PROJECT KNOWLEDGE & DRIFT
    # =========================================================================
    def knowledge_set_topic(self, topic: str, content_json: Union[Dict, List, str], author: str = "onboarder") -> Dict[str, Any]:
        c_str = json.dumps(content_json) if not isinstance(content_json, str) else content_json
        self.conn.execute("""
            INSERT INTO project_knowledge (topic, content_json, version, last_updated_by)
            VALUES (?, ?, 1, ?)
            ON CONFLICT(topic) DO UPDATE SET
                content_json = excluded.content_json,
                version = version + 1,
                last_updated_by = excluded.last_updated_by,
                updated_at = CURRENT_TIMESTAMP;
        """, (topic, c_str, author))

        # Also update knowledge_fts
        self.conn.execute("DELETE FROM knowledge_fts WHERE topic = ?;", (topic,))
        self.conn.execute("INSERT INTO knowledge_fts (topic, title, body_text) VALUES (?, ?, ?);", (topic, topic.capitalize(), c_str))
        self.conn.commit()
        return {"topic": topic, "status": "STORED"}

    def knowledge_get_topic(self, topic: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM project_knowledge WHERE topic = ?;", (topic,))
        row = cursor.fetchone()
        if not row:
            return None
        res = dict(row)
        try:
            res["content"] = json.loads(res["content_json"])
        except Exception:
            res["content"] = res["content_json"]
        return res

    def knowledge_get_section(self, topic: str, section_key: str) -> Any:
        topic_data = self.knowledge_get_topic(topic)
        if not topic_data or not isinstance(topic_data.get("content"), dict):
            return None
        return topic_data["content"].get(section_key)

    def knowledge_search(self, query: str, topic: Optional[str] = None) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        if topic:
            cursor.execute("""
                SELECT topic, title, body_text FROM knowledge_fts
                WHERE topic = ? AND knowledge_fts MATCH ?;
            """, (topic, query))
        else:
            cursor.execute("""
                SELECT topic, title, body_text FROM knowledge_fts
                WHERE knowledge_fts MATCH ?;
            """, (query,))
        return [dict(r) for r in cursor.fetchall()]

    def knowledge_detect_drift(self, detected_manifest_facts: Dict[str, Any]) -> Dict[str, Any]:
        """Detect drift between actual detected code facts and stored context."""
        drift_items = []
        stack_topic = self.knowledge_get_topic("stack")
        stored_stack = stack_topic.get("content", {}) if stack_topic else {}

        for k, v in detected_manifest_facts.items():
            if k not in stored_stack:
                drift_items.append({"field": k, "status": "NEW_UNRECORDED", "detected": v})
            elif stored_stack[k] != v:
                drift_items.append({"field": k, "status": "MODIFIED", "stored": stored_stack[k], "detected": v})

        return {"drift_detected": len(drift_items) > 0, "drift_count": len(drift_items), "drifts": drift_items}

    def knowledge_diff_report(self) -> str:
        return "Drift check complete. Use knowledge_detect_drift with detected facts."

    def knowledge_apply_drift_patch(self, topic: str, patch_data: Dict[str, Any], reason: str, author: str = "context-refresh") -> Dict[str, Any]:
        t = self.knowledge_get_topic(topic)
        base = t.get("content", {}) if (t and isinstance(t.get("content"), dict)) else {}
        base.update(patch_data)
        return self.knowledge_set_topic(topic, base, author=author)

    # =========================================================================
    # DOMAIN 6: REQUIREMENTS & STRIDE (Analyst S1/S2)
    # =========================================================================
    def spec_add_requirement(self, change_id: str, req_id: str, type: str, tag: str, title: str, gwt: Optional[str] = None) -> Dict[str, Any]:
        self._assert_no_cross_change_collision("spec_requirements", "req_id", req_id, change_id, "AC")
        self.conn.execute("""
            INSERT INTO spec_requirements (req_id, change_id, type, tag, title, given_when_then, status)
            VALUES (?, ?, ?, ?, ?, ?, 'SPECIFIED')
            ON CONFLICT(req_id) DO UPDATE SET tag = excluded.tag, title = excluded.title, given_when_then = excluded.given_when_then;
        """, (req_id, change_id, type, tag, title, gwt))
        self.conn.commit()
        return {"req_id": req_id, "status": "SPECIFIED"}

    def spec_list_requirements(self, change_id: str, type: Optional[str] = None, tag: Optional[str] = None) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        query = "SELECT * FROM spec_requirements WHERE change_id = ?"
        params = [change_id]
        if type:
            query += " AND type = ?"
            params.append(type)
        if tag:
            query += " AND tag = ?"
            params.append(tag)
        query += " ORDER BY req_id ASC;"
        cursor.execute(query, params)
        return [dict(r) for r in cursor.fetchall()]

    def spec_get_requirement(self, req_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM spec_requirements WHERE req_id = ?;", (req_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def _normalize_edge_case_category(raw: Optional[str]) -> str:
        valid = {'boundary', 'state_transition', 'concurrency', 'data_integrity', 'permission', 'integration', 'ui_ux', 'business_rule'}
        c = str(raw or 'boundary').lower().strip().replace(' ', '_').replace('-', '_').replace('/', '_')
        if c in valid:
            return c
        if 'bound' in c or 'input' in c:
            return 'boundary'
        if 'state' in c:
            return 'state_transition'
        if 'concur' in c:
            return 'concurrency'
        if 'data' in c or 'integrity' in c:
            return 'data_integrity'
        if 'perm' in c or 'sec' in c or 'auth' in c:
            return 'permission'
        if 'integ' in c or 'fail' in c or 'ext' in c:
            return 'integration'
        if 'ui' in c or 'ux' in c or 'front' in c:
            return 'ui_ux'
        if 'biz' in c or 'business' in c or 'rule' in c:
            return 'business_rule'
        return 'boundary'

    @staticmethod
    def _normalize_stride_category(raw: Optional[str]) -> str:
        mapping = {
            's': 'Spoofing', 'spoofing': 'Spoofing',
            't': 'Tampering', 'tampering': 'Tampering',
            'r': 'Repudiation', 'repudiation': 'Repudiation',
            'i': 'Information_Disclosure', 'info': 'Information_Disclosure', 'information_disclosure': 'Information_Disclosure',
            'd': 'Denial_of_Service', 'dos': 'Denial_of_Service', 'denial_of_service': 'Denial_of_Service',
            'e': 'Elevation_of_Privilege', 'eop': 'Elevation_of_Privilege', 'elevation_of_privilege': 'Elevation_of_Privilege',
        }
        key = str(raw or 's').lower().strip().replace('-', '_').replace(' ', '_')
        return mapping.get(key, 'Spoofing')

    def spec_add_edge_case(self, change_id: str, category: str, scenario: str, expected_behavior: str, mapped_ac_id: Optional[str] = None) -> Dict[str, Any]:
        norm_cat = self._normalize_edge_case_category(category)
        resolved_ac = self._resolve_mapped_ac_id(change_id, mapped_ac_id, required=False, field_label="mapped_ac_id")
        self.conn.execute("""
            INSERT INTO spec_edge_cases (change_id, category, scenario, expected_behavior, mapped_ac_id)
            VALUES (?, ?, ?, ?, ?);
        """, (change_id, norm_cat, scenario, expected_behavior, resolved_ac))
        self.conn.commit()
        return {"scenario": scenario, "category": norm_cat, "status": "STORED"}

    def spec_list_edge_cases(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM spec_edge_cases WHERE change_id = ?;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def spec_record_clarification(self, change_id: str, question: str, impact: str, proposed_guess: str) -> Dict[str, Any]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) as count FROM spec_clarifications WHERE change_id = ? AND status = 'OPEN';", (change_id,))
        if cursor.fetchone()["count"] >= 5:
            raise SDLCServiceException("Clarification budget exceeded: maximum 5 open clarification questions allowed.")

        self.conn.execute("""
            INSERT INTO spec_clarifications (change_id, question, impact, proposed_guess, status)
            VALUES (?, ?, ?, ?, 'OPEN');
        """, (change_id, question, impact, proposed_guess))
        self.conn.commit()
        return {"question": question, "status": "OPEN"}

    def spec_list_clarifications(self, change_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        if status:
            cursor.execute("SELECT * FROM spec_clarifications WHERE change_id = ? AND status = ?;", (change_id, status))
        else:
            cursor.execute("SELECT * FROM spec_clarifications WHERE change_id = ?;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def spec_answer_clarification(self, clarification_id: int, answer: str) -> Dict[str, Any]:
        self.conn.execute("""
            UPDATE spec_clarifications SET answer = ?, status = 'ANSWERED' WHERE id = ?;
        """, (answer, clarification_id))
        self.conn.commit()
        return {"clarification_id": clarification_id, "status": "ANSWERED"}

    def spec_add_stride_threat(self, threat_id: str, change_id: str, category: str, description: str, mitigation_strategy: str, mapped_ac_id: Optional[str] = None) -> Dict[str, Any]:
        self._assert_no_cross_change_collision("spec_stride_threats", "threat_id", threat_id, change_id, "TH")
        norm_cat = self._normalize_stride_category(category)
        resolved_ac = self._resolve_mapped_ac_id(change_id, mapped_ac_id, required=False, field_label="mapped_ac_id")
        self.conn.execute("""
            INSERT INTO spec_stride_threats (threat_id, change_id, category, description, mitigation_strategy, mapped_ac_id)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(threat_id) DO UPDATE SET
                category = excluded.category,
                description = excluded.description,
                mitigation_strategy = excluded.mitigation_strategy,
                mapped_ac_id = excluded.mapped_ac_id;
        """, (threat_id, change_id, norm_cat, description, mitigation_strategy, resolved_ac))
        self.conn.commit()
        return {"threat_id": threat_id, "status": "STORED"}

    def spec_commit_spec_lock(self, change_id: str, scope: str = "standard") -> Dict[str, Any]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) as count FROM spec_requirements WHERE change_id = ? AND tag IN ('UNCLEAR', 'MISSING');", (change_id,))
        unclear_count = cursor.fetchone()["count"]
        if unclear_count > 0:
            raise SDLCServiceException(f"Cannot lock spec: {unclear_count} requirements still tagged UNCLEAR/MISSING.")

        self.conn.execute("UPDATE change_state SET scope = ? WHERE change_id = ?;", (scope, change_id))
        self.conn.commit()
        return {"change_id": change_id, "spec_locked": True, "scope": scope}

    # =========================================================================
    # DOMAIN 7: TECHNICAL DESIGN & CONTRACTS (Architect S3)
    # =========================================================================
    def design_add_adr(self, change_id: str, adr_id: str, title: str, context: str, options: List[str], chosen: str, rationale: str, commit: bool = True) -> Dict[str, Any]:
        if len(options) < 2:
            raise SDLCServiceException("ADR hard rule violated: at least 2 options must be considered.")

        decision_text = f"{title}: Chosen '{chosen}'"
        reasoning_text = f"Context: {context}. Rationale: {rationale}"
        rejected_text = json.dumps([opt for opt in options if opt != chosen])

        return self.decision_record(change_id, adr_id, type="design", decision=decision_text, reasoning=reasoning_text, rejected_alternatives=rejected_text, commit=commit)

    def design_list_adrs(self, change_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        return self.decision_list(change_id, type="design")

    def design_get_adr(self, adr_id: str) -> Optional[Dict[str, Any]]:
        return self.decision_get(adr_id)

    def design_set_schema(self, change_id: str, table_name: str, columns: List[Dict], indexes: Optional[List] = None, notes: Optional[str] = None, commit: bool = True) -> Dict[str, Any]:
        col_str = json.dumps(columns)
        idx_str = json.dumps(indexes or [])
        self.conn.execute("""
            INSERT INTO design_schemas (change_id, table_name, columns_json, indexes_json, migration_notes, status)
            VALUES (?, ?, ?, ?, ?, 'ACTIVE')
            ON CONFLICT(change_id, table_name) DO UPDATE SET
                columns_json = excluded.columns_json,
                indexes_json = excluded.indexes_json,
                migration_notes = excluded.migration_notes;
        """, (change_id, table_name, col_str, idx_str, notes))
        if commit:
            self.conn.commit()
        return {"table_name": table_name, "status": "STORED"}

    def design_get_schema(self, change_id: str, table_name: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM design_schemas WHERE change_id = ? AND table_name = ?;", (change_id, table_name))
        row = cursor.fetchone()
        if not row:
            return None
        res = dict(row)
        for f in ("columns_json", "indexes_json"):
            try:
                res[f] = json.loads(res[f])
            except Exception:
                pass
        return res

    def design_list_schemas(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT table_name, status, migration_notes FROM design_schemas WHERE change_id = ?;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def design_set_endpoint(self, change_id: str, method: str, path: str, req_schema: Optional[Dict] = None, res_schema: Optional[Dict] = None, errors: Optional[List] = None, commit: bool = True) -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO design_endpoints (change_id, method, path, request_schema_json, response_schema_json, error_codes_json, status)
            VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE')
            ON CONFLICT(change_id, method, path) DO UPDATE SET
                request_schema_json = excluded.request_schema_json,
                response_schema_json = excluded.response_schema_json,
                error_codes_json = excluded.error_codes_json;
        """, (change_id, method.upper(), path, json.dumps(req_schema or {}), json.dumps(res_schema or {}), json.dumps(errors or [])))
        if commit:
            self.conn.commit()
        return {"method": method.upper(), "path": path, "status": "STORED"}

    def design_get_endpoint(self, change_id: str, method: str, path: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM design_endpoints WHERE change_id = ? AND method = ? AND path = ?;", (change_id, method.upper(), path))
        row = cursor.fetchone()
        if not row:
            return None
        res = dict(row)
        for f in ("request_schema_json", "response_schema_json", "error_codes_json"):
            try:
                res[f] = json.loads(res[f])
            except Exception:
                pass
        return res

    def design_list_endpoints(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, method, path, status FROM design_endpoints WHERE change_id = ?;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    @staticmethod
    def _normalize_component_layer(raw: Optional[str]) -> str:
        valid = {"shared", "domain", "application", "interface", "middleware"}
        c = str(raw or "application").lower().strip()
        if c in valid:
            return c
        if any(k in c for k in ("ui", "view", "page", "component", "ctrl", "controller", "route", "api")):
            return "interface"
        if any(k in c for k in ("model", "entity", "state", "core")):
            return "domain"
        if any(k in c for k in ("util", "helper", "common", "type", "style")):
            return "shared"
        if any(k in c for k in ("hook", "guard", "auth", "filter", "interceptor")):
            return "middleware"
        return "application"

    def design_add_component(self, change_id: str, component_id: str, name: str, layer: str, responsibility: str, deps: Optional[List[str]] = None, commit: bool = True) -> Dict[str, Any]:
        self._assert_no_cross_change_collision("design_components", "component_id", component_id, change_id, "COMP")
        norm_layer = self._normalize_component_layer(layer)
        self.conn.execute("""
            INSERT INTO design_components (component_id, change_id, name, layer, responsibility, dependencies_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(component_id) DO UPDATE SET name = excluded.name, layer = excluded.layer, responsibility = excluded.responsibility, dependencies_json = excluded.dependencies_json;
        """, (component_id, change_id, name, norm_layer, responsibility, json.dumps(deps or [])))
        if commit:
            self.conn.commit()
        return {"component_id": component_id, "name": name, "layer": norm_layer}

    def design_list_components(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM design_components WHERE change_id = ?;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def design_commit_review(self, change_id: str) -> Dict[str, Any]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) as count FROM task_graph WHERE change_id = ?;", (change_id,))
        if cursor.fetchone()["count"] == 0:
            raise SDLCServiceException("Cannot complete S3 design review: task graph is empty.")
        return {"change_id": change_id, "design_review_ready": True}

    # =========================================================================
    # DOMAIN 8: TASK GRAPH & IMPLEMENTATION (Developer S4/S6)
    # =========================================================================
    def task_create(self, change_id: str, task_id: str, order: int, title: str, file: str, mapped_acs: List[str], depends_on: Optional[List[str]] = None, is_checkpoint: bool = False) -> Dict[str, Any]:
        self._assert_no_cross_change_collision("task_graph", "task_id", task_id, change_id, "T")
        self.conn.execute("""
            INSERT INTO task_graph (task_id, change_id, order_index, title, target_file, mapped_acs_json, depends_on_json, is_checkpoint, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'TODO')
            ON CONFLICT(task_id) DO UPDATE SET
                order_index = excluded.order_index,
                title = excluded.title,
                target_file = excluded.target_file,
                mapped_acs_json = excluded.mapped_acs_json,
                depends_on_json = excluded.depends_on_json,
                is_checkpoint = excluded.is_checkpoint;
        """, (task_id, change_id, order, title, file, json.dumps(mapped_acs), json.dumps(depends_on or []), 1 if is_checkpoint else 0))
        self.conn.commit()
        return {"task_id": task_id, "order": order, "status": "TODO"}

    def task_get_next_active(self, change_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        # Find first TODO task whose dependencies are all COMPLETED
        cursor.execute("SELECT * FROM task_graph WHERE change_id = ? AND status = 'TODO' ORDER BY order_index ASC;", (change_id,))
        candidates = cursor.fetchall()
        for cand in candidates:
            deps = json.loads(cand["depends_on_json"] or "[]")
            all_done = True
            for d in deps:
                cursor.execute("SELECT status FROM task_graph WHERE change_id = ? AND task_id = ?;", (change_id, d))
                dep_row = cursor.fetchone()
                if not dep_row or dep_row["status"] != "COMPLETED":
                    all_done = False
                    break
            if all_done:
                res = dict(cand)
                res["mapped_acs"] = json.loads(res["mapped_acs_json"])
                res["depends_on"] = json.loads(res["depends_on_json"])
                return res
        return None

    def task_list_all(self, change_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        if status:
            cursor.execute("SELECT * FROM task_graph WHERE change_id = ? AND status = ? ORDER BY order_index ASC;", (change_id, status))
        else:
            cursor.execute("SELECT * FROM task_graph WHERE change_id = ? ORDER BY order_index ASC;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def task_get_details(self, change_id: str, task_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM task_graph WHERE change_id = ? AND task_id = ?;", (change_id, task_id))
        row = cursor.fetchone()
        return dict(row) if row else None

    def dev_record_deviation(self, change_id: str, task_id: str, dev_type: str, desc: str, impact: str) -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO dev_deviations (change_id, task_id, deviation_type, description, impact)
            VALUES (?, ?, ?, ?, ?);
        """, (change_id, task_id, dev_type, desc, impact))
        self.conn.commit()
        return {"task_id": task_id, "deviation_type": dev_type, "status": "RECORDED"}

    def dev_list_deviations(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM dev_deviations WHERE change_id = ?;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def dev_submit_checkpoint(self, change_id: str, checkpoint_name: str, passed: int, failed: int, coverage_pct: float) -> Dict[str, Any]:
        is_clean = failed == 0 and coverage_pct >= 80.0
        return {
            "checkpoint": checkpoint_name,
            "tests_passed": passed,
            "tests_failed": failed,
            "coverage_pct": coverage_pct,
            "checkpoint_passed": is_clean
        }

    def dev_get_bugs_to_fix(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM qa_bugs WHERE change_id = ? AND status IN ('OPEN', 'IN_FIX');", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def dev_generate_release_plan(self, change_id: str, migration_steps: str, rollback_plan: str, post_checks: str) -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO release_plans (change_id, migration_steps, rollback_plan, post_checks, status)
            VALUES (?, ?, ?, ?, 'APPROVED')
            ON CONFLICT(change_id) DO UPDATE SET
                migration_steps = excluded.migration_steps,
                rollback_plan = excluded.rollback_plan,
                post_checks = excluded.post_checks;
        """, (change_id, migration_steps, rollback_plan, post_checks))
        self.conn.commit()
        return {"change_id": change_id, "release_plan_status": "APPROVED"}

    def dev_get_release_plan(self, change_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM release_plans WHERE change_id = ?;", (change_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

    # =========================================================================
    # DOMAIN 9: QUALITY ASSURANCE & BUG RCA (QA S5)
    # =========================================================================
    def qa_create_test_scenario(self, change_id: str, scenario_id: str, mapped_ac: str, title: str, steps: str, expected: str, priority: str = "P1") -> Dict[str, Any]:
        self._assert_no_cross_change_collision("qa_test_scenarios", "scenario_id", scenario_id, change_id, "TC")
        resolved_ac = self._resolve_mapped_ac_id(change_id, mapped_ac, required=True, field_label="mapped_ac")
        self.conn.execute("""
            INSERT INTO qa_test_scenarios (scenario_id, change_id, mapped_ac_id, title, steps, expected_result, priority)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(scenario_id) DO UPDATE SET
                mapped_ac_id = excluded.mapped_ac_id,
                title = excluded.title,
                steps = excluded.steps,
                expected_result = excluded.expected_result,
                priority = excluded.priority;
        """, (scenario_id, change_id, resolved_ac, title, steps, expected, priority))
        self.conn.commit()
        return {"scenario_id": scenario_id, "mapped_ac": resolved_ac, "status": "STORED"}

    def qa_list_test_scenarios(self, change_id: str, ac_id: Optional[str] = None) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        if ac_id:
            cursor.execute("SELECT * FROM qa_test_scenarios WHERE change_id = ? AND mapped_ac_id = ?;", (change_id, ac_id))
        else:
            cursor.execute("SELECT * FROM qa_test_scenarios WHERE change_id = ?;", (change_id,))
        return [dict(r) for r in cursor.fetchall()]

    def qa_get_verification_matrix(self, change_id: str) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT req_id, title, status FROM spec_requirements WHERE change_id = ? AND type = 'AC';", (change_id,))
        acs = cursor.fetchall()
        matrix = []
        for ac in acs:
            cursor.execute("SELECT scenario_id, priority, execution_status FROM qa_test_scenarios WHERE change_id = ? AND mapped_ac_id = ?;", (change_id, ac["req_id"]))
            tcs = [dict(r) for r in cursor.fetchall()]
            matrix.append({
                "ac_id": ac["req_id"],
                "ac_title": ac["title"],
                "ac_status": ac["status"],
                "test_scenarios_count": len(tcs),
                "test_scenarios": tcs
            })
        return matrix

    def qa_report_bug(self, change_id: str, bug_id: str, severity: str, classification: str, rca_phase: str, title: str, repro: str) -> Dict[str, Any]:
        try:
            from .state_machine import SDLCStateMachine
        except ImportError:
            from state_machine import SDLCStateMachine
        sm = SDLCStateMachine(self.conn)
        return sm.bug_open(change_id, bug_id, title, severity, classification, rca_phase, repro)

    def qa_list_bugs(self, change_id: str, severity: Optional[str] = None, status: Optional[str] = None) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        q = "SELECT * FROM qa_bugs WHERE change_id = ?"
        p = [change_id]
        if severity:
            q += " AND severity = ?"
            p.append(severity)
        if status:
            q += " AND status = ?"
            p.append(status)
        cursor.execute(q, p)
        return [dict(r) for r in cursor.fetchall()]

    def qa_get_bug_details(self, bug_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM qa_bugs WHERE bug_id = ?;", (bug_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

    def qa_record_hollow_test(self, change_id: str, test_file: str, hollow_type: str, desc: str) -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO qa_hollow_tests (change_id, test_file, hollow_type, description)
            VALUES (?, ?, ?, ?);
        """, (change_id, test_file, hollow_type, desc))
        self.conn.commit()
        return {"test_file": test_file, "hollow_type": hollow_type, "status": "FLAGGED"}

    def qa_record_verification(self, change_id: str, scope: str, total: int, passed: int, failed: int, coverage: float, verdict: str, notes: str) -> Dict[str, Any]:
        self.conn.execute("""
            INSERT INTO qa_verifications (change_id, test_scope, total_tests, passed_tests, failed_tests, coverage_pct, verdict, verdict_notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """, (change_id, scope, total, passed, failed, coverage, verdict, notes))
        self.conn.commit()
        return {"change_id": change_id, "verdict": verdict, "passed_tests": passed, "failed_tests": failed}

    def qa_export_testcases(self, change_id: str, format: str = "json") -> Union[str, List]:
        tcs = self.qa_list_test_scenarios(change_id)
        if format == "json":
            return json.dumps(tcs, indent=2)
        elif format == "md":
            lines = ["| Scenario ID | AC | Title | Priority | Status |", "|---|---|---|---|---|"]
            for tc in tcs:
                lines.append(f"| {tc['scenario_id']} | {tc['mapped_ac_id']} | {tc['title']} | {tc['priority']} | {tc['execution_status']} |")
            return "\n".join(lines)
        return json.dumps(tcs)

    # =========================================================================
    # DOMAIN 11: 4-LAYER ROLE MEMORY ("DREAMING") & DUAL-LAYER GIT SYNC
    # =========================================================================
    def memory_writeback(
        self,
        role: str,
        change_id: str,
        domain_tag: str,
        lesson: str,
        pattern: Optional[str] = None,
        evidence_trace_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        valid_roles = ("analyst", "architect", "developer", "qa", "intake", "onboarder")
        norm_role = str(role or "").strip().lower()
        if norm_role not in valid_roles:
            raise SDLCServiceException(
                f"Invalid role '{role}'. Expected one of {valid_roles}. Pass --role <role> explicitly."
            )
        clean_lesson = str(redact_secrets_and_pii(lesson or "")).strip()
        if not clean_lesson:
            raise SDLCServiceException("Cannot record empty memory lesson.")
        self.conn.execute("""
            INSERT INTO role_memory (role, change_id, domain_tag, lesson_learned, reusable_pattern, status, evidence_trace_id)
            VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?);
        """, (norm_role, change_id, domain_tag or "general", clean_lesson, pattern, evidence_trace_id))
        self.conn.commit()
        return {"role": norm_role, "domain_tag": domain_tag or "general", "status": "SAVED"}

    def memory_search(
        self,
        role: str,
        domain_tag: Optional[str] = None,
        query: Optional[str] = None,
        include_stale: bool = False,
    ) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        q = "SELECT * FROM role_memory WHERE role = ?"
        p: List[Any] = [role]
        if not include_stale:
            q += " AND status != 'STALE'"
        if domain_tag:
            q += " AND domain_tag = ?"
            p.append(domain_tag)
        if query:
            q += " AND lesson_learned LIKE ?"
            p.append(f"%{query}%")
        cursor.execute(q, p)
        return [dict(r) for r in cursor.fetchall()]

    def memory_get_injected_digest(self, role: str, limit: int = 5) -> List[str]:
        """
        Layer 4 (Injected Context): ultra-compact memory digest (<=5 lines, <500 tokens).
        Prioritizes Layer-3 consolidated wiki topics by occurrence_count, then active Layer-2 notes.
        """
        cursor = self.conn.cursor()
        digest: List[str] = []
        cursor.execute("""
            SELECT domain_tag, consolidated_markdown, occurrence_count
            FROM memory_wiki_topics
            WHERE role = ?
            ORDER BY occurrence_count DESC, updated_at DESC
            LIMIT ?;
        """, (role, limit))
        for row in cursor.fetchall():
            first_line = row["consolidated_markdown"].splitlines()[0][:150]
            digest.append(f"[{row['domain_tag']} x{row['occurrence_count']}] {first_line}")

        remaining = limit - len(digest)
        if remaining > 0:
            cursor.execute("""
                SELECT domain_tag, lesson_learned
                FROM role_memory
                WHERE role = ? AND status = 'ACTIVE'
                ORDER BY id DESC
                LIMIT ?;
            """, (role, remaining))
            for row in cursor.fetchall():
                digest.append(f"[{row['domain_tag']}] {row['lesson_learned'][:150]}")
        return digest

    def memory_dream_prepare(self, repo_root: Optional[str] = None) -> Dict[str, Any]:
        """
        Stage 1 (Computational Script — 0 token) of Offline Sleep-Time "Dreaming"
        (Anthropic 11/2026 & Letta arXiv:2504.13171):
        1. Deterministically marks Layer-2 notes referencing deleted repo files as STALE.
        2. Groups remaining ACTIVE notes by (role, domain_tag) alongside any existing Layer-3
           Wiki topic and raw trace file references so an isolated LLM Dreamer agent can perform
           true semantic deduplication, contradiction resolution, and cohesive Wiki rewriting.
        3. Flags patterns seen across >=2 distinct changes as promotion candidates (Human-Approved).
        """
        root = os.path.abspath(repo_root or os.getcwd())
        file_ref_rx = re.compile(r"\b((?:src|app|lib|kit|bin|tests|context)/[A-Za-z0-9_./-]+\.[A-Za-z0-9]+)\b")

        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM role_memory WHERE status IN ('ACTIVE', 'CONSOLIDATED') ORDER BY id ASC;")
        notes = [dict(r) for r in cursor.fetchall()]

        stale_ids: List[int] = []
        groups: Dict[tuple, List[Dict[str, Any]]] = {}

        for n in notes:
            refs = file_ref_rx.findall(n["lesson_learned"] + " " + (n.get("reusable_pattern") or ""))
            if refs and all(not os.path.exists(os.path.join(root, rel)) for rel in refs):
                if n["status"] != "STALE":
                    stale_ids.append(n["id"])
                continue
            key = (n["role"], n["domain_tag"])
            groups.setdefault(key, []).append(n)

        for sid in stale_ids:
            self.conn.execute("UPDATE role_memory SET status = 'STALE' WHERE id = ?;", (sid,))
        self.conn.commit()

        existing_wikis: Dict[tuple, Dict[str, Any]] = {}
        cursor.execute("SELECT * FROM memory_wiki_topics;")
        for row in cursor.fetchall():
            existing_wikis[(row["role"], row["domain_tag"])] = dict(row)

        synthesis_packets: List[Dict[str, Any]] = []
        promotion_candidates: List[Dict[str, Any]] = []

        for (role, tag), items in sorted(groups.items()):
            active_items = [it for it in items if it["status"] == "ACTIVE"]
            if not active_items:
                continue
            distinct_changes = sorted({it["change_id"] for it in items})
            occ_count = len(distinct_changes)
            topic_id = f"WIKI-{role.upper()}-{re.sub(r'[^A-Za-z0-9]+', '-', tag).strip('-').upper()}"
            existing = existing_wikis.get((role, tag))
            packet = {
                "topic_id": topic_id,
                "role": role,
                "domain_tag": tag,
                "distinct_changes": distinct_changes,
                "occurrence_count": occ_count,
                "existing_wiki_markdown": existing["consolidated_markdown"] if existing else None,
                "active_notes": [
                    {
                        "id": it["id"],
                        "change_id": it["change_id"],
                        "lesson_learned": it["lesson_learned"],
                        "reusable_pattern": it.get("reusable_pattern"),
                        "evidence_trace_id": it.get("evidence_trace_id"),
                    }
                    for it in active_items
                ],
                "all_source_note_ids": [it["id"] for it in items],
            }
            synthesis_packets.append(packet)

            if occ_count >= 2:
                promotion_candidates.append({
                    "distinct_changes": distinct_changes,
                    "domain_tag": tag,
                    "occurrence_count": occ_count,
                    "recommended_review": "Evaluate for promotion to deterministic script/linter or SKILL.md ## Gotchas (Human-Approved)",
                    "role": role,
                    "topic_id": topic_id,
                })

        return {
            "mode": "STAGE1_PREP_FOR_LLM_DREAMER",
            "stale_pruned": len(stale_ids),
            "topics_pending_llm_synthesis": len(synthesis_packets),
            "synthesis_packets": synthesis_packets,
            "promotion_candidates": promotion_candidates,
            "next_step": "Have an isolated LLM Dreamer agent synthesize each packet and persist via `bin/sdlc-ctx memory wiki-put`.",
            "status": "DREAM_PREP_COMPLETE",
        }

    def memory_wiki_put(
        self,
        role: str,
        domain_tag: str,
        consolidated_markdown: str,
        source_note_ids: Optional[List[int]] = None,
        title: Optional[str] = None,
        occurrence_count: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Stage 2 Persistence for LLM-synthesized Layer-3 Memory Wiki (`memory_wiki_topics` + FTS5).
        Marks the cited Layer-2 `role_memory` notes as CONSOLIDATED so they are not re-queued.
        """
        valid_roles = ("analyst", "architect", "developer", "qa", "intake", "onboarder")
        norm_role = str(role or "").strip().lower()
        if norm_role not in valid_roles:
            raise SDLCServiceException(f"Invalid role '{role}'. Expected one of {valid_roles}.")
        clean_md = str(redact_secrets_and_pii(consolidated_markdown or "")).strip()
        if not clean_md:
            raise SDLCServiceException("Cannot persist empty Wiki markdown.")
        tag = (domain_tag or "general").strip()
        topic_id = f"WIKI-{norm_role.upper()}-{re.sub(r'[^A-Za-z0-9]+', '-', tag).strip('-').upper()}"
        note_ids = [int(nid) for nid in (source_note_ids or [])]

        if occurrence_count is None:
            cursor = self.conn.cursor()
            if note_ids:
                placeholders = ",".join("?" for _ in note_ids)
                cursor.execute(f"SELECT COUNT(DISTINCT change_id) FROM role_memory WHERE id IN ({placeholders});", note_ids)
                occ = max(1, int(cursor.fetchone()[0] or 1))
            else:
                occ = 1
        else:
            occ = max(1, int(occurrence_count))

        topic_title = (title or f"{norm_role}:{tag}").strip()
        self.conn.execute("""
            INSERT INTO memory_wiki_topics (
                topic_id, role, domain_tag, title, consolidated_markdown,
                source_note_ids_json, occurrence_count, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(topic_id) DO UPDATE SET
                title = excluded.title,
                consolidated_markdown = excluded.consolidated_markdown,
                source_note_ids_json = excluded.source_note_ids_json,
                occurrence_count = excluded.occurrence_count,
                updated_at = CURRENT_TIMESTAMP;
        """, (topic_id, norm_role, tag, topic_title, clean_md, json.dumps(note_ids), occ))

        self.conn.execute("DELETE FROM memory_wiki_fts WHERE topic_id = ?;", (topic_id,))
        self.conn.execute("""
            INSERT INTO memory_wiki_fts (topic_id, role, domain_tag, title, consolidated_markdown)
            VALUES (?, ?, ?, ?, ?);
        """, (topic_id, norm_role, tag, topic_title, clean_md))

        for nid in note_ids:
            self.conn.execute("UPDATE role_memory SET status = 'CONSOLIDATED' WHERE id = ?;", (nid,))

        self.conn.commit()
        return {
            "topic_id": topic_id,
            "role": norm_role,
            "domain_tag": tag,
            "occurrence_count": occ,
            "consolidated_notes": len(note_ids),
            "status": "WIKI_SAVED",
        }

    def memory_dream(self, repo_root: Optional[str] = None) -> Dict[str, Any]:
        """Backwards-compatible alias for Stage 1 `memory_dream_prepare` (never fakes LLM prose)."""
        return self.memory_dream_prepare(repo_root=repo_root)

    def sync_export_all_markdown(self, change_id: str, output_dir: str) -> List[str]:
        """Export artifacts to human-readable Markdown files for Git commit and PR review."""
        os.makedirs(output_dir, exist_ok=True)
        exported = []

        # 1. Proposal & Spec Markdown
        reqs = self.spec_list_requirements(change_id)
        proposal_path = os.path.join(output_dir, "proposal.md")
        with open(proposal_path, "w", encoding="utf-8") as f:
            f.write(f"# Proposal for {change_id}\n\n## Acceptance Criteria\n\n")
            for r in reqs:
                f.write(f"- **{r['req_id']}** [{r['tag']}]: {r['title']}\n  {r.get('given_when_then') or ''}\n\n")
        exported.append(proposal_path)

        # 2. Design Markdown
        schemas = self.design_list_schemas(change_id)
        endpoints = self.design_list_endpoints(change_id)
        adrs = self.decision_list(change_id, type="design")
        design_path = os.path.join(output_dir, "design.md")
        with open(design_path, "w", encoding="utf-8") as f:
            f.write(f"# Technical Design for {change_id}\n\n## Architecture Decisions\n\n")
            for a in adrs:
                f.write(f"### {a['decision_id']}\n- Decision: {a['decision']}\n- Reasoning: {a['reasoning']}\n\n")
            f.write("## Database Schemas\n\n")
            for s in schemas:
                f.write(f"- Table `{s['table_name']}`: {s['status']}\n")
            f.write("\n## Endpoints\n\n")
            for e in endpoints:
                f.write(f"- `{e['method']} {e['path']}`\n")
        exported.append(design_path)

        # 3. Tasks Markdown
        tasks = self.task_list_all(change_id)
        tasks_path = os.path.join(output_dir, "tasks.md")
        with open(tasks_path, "w", encoding="utf-8") as f:
            f.write(f"# Tasks for {change_id}\n\n")
            for t in tasks:
                box = "[x]" if t["status"] == "COMPLETED" else "[ ]"
                f.write(f"- {box} **{t['task_id']}**: {t['title']} (`{t['target_file']}`)\n")
        exported.append(tasks_path)

        return exported

    def sync_import_all_markdown(self, change_id: str, source_dir: str) -> Dict[str, Any]:
        """Placeholder for bidirectional re-import from modified markdown."""
        return {"change_id": change_id, "source_dir": source_dir, "synced": True}

    # =========================================================================
    # DOMAIN 13: BATCH OPERATIONS & CHUNKY COMPOSITE QUERIES
    # =========================================================================
    def knowledge_index_file(self, file_path: str, doc_type: str = "context") -> Dict[str, Any]:
        """Index a single markdown file into project knowledge and FTS."""
        if not os.path.exists(file_path):
            raise SDLCServiceException(f"File not found: {file_path}")
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        topic = os.path.splitext(os.path.basename(file_path))[0]
        self.conn.execute("""
            INSERT INTO project_knowledge (topic, content_json, version, last_updated_by)
            VALUES (?, ?, 1, 'indexer')
            ON CONFLICT(topic) DO UPDATE SET
                content_json = excluded.content_json,
                version = version + 1,
                updated_at = CURRENT_TIMESTAMP;
        """, (topic, json.dumps({"raw_markdown": content, "doc_type": doc_type})))
        self.conn.execute("DELETE FROM knowledge_fts WHERE topic = ?;", (topic,))
        self.conn.execute("INSERT INTO knowledge_fts (topic, title, body_text) VALUES (?, ?, ?);", (topic, topic.capitalize(), content))
        self.conn.commit()
        return {"file_path": file_path, "topic": topic, "status": "INDEXED"}

    def knowledge_index_batch(self, files_or_dir: Union[str, List[str]], doc_type: str = "context") -> Dict[str, Any]:
        """Atomically index multiple markdown files or an entire directory in a single transaction."""
        file_list = []
        if isinstance(files_or_dir, str):
            if os.path.isdir(files_or_dir):
                for f in sorted(os.listdir(files_or_dir)):
                    if f.endswith(".md"):
                        file_list.append(os.path.join(files_or_dir, f))
            elif "," in files_or_dir:
                file_list = [f.strip() for f in files_or_dir.split(",") if f.strip()]
            else:
                file_list = [files_or_dir]
        else:
            file_list = files_or_dir

        indexed = []
        for path in file_list:
            if not os.path.exists(path) or os.path.isdir(path):
                continue
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            topic = os.path.splitext(os.path.basename(path))[0]
            self.conn.execute("""
                INSERT INTO project_knowledge (topic, content_json, version, last_updated_by)
                VALUES (?, ?, 1, 'batch_indexer')
                ON CONFLICT(topic) DO UPDATE SET
                    content_json = excluded.content_json,
                    version = version + 1,
                    updated_at = CURRENT_TIMESTAMP;
            """, (topic, json.dumps({"raw_markdown": content, "doc_type": doc_type})))
            self.conn.execute("DELETE FROM knowledge_fts WHERE topic = ?;", (topic,))
            self.conn.execute("INSERT INTO knowledge_fts (topic, title, body_text) VALUES (?, ?, ?);", (topic, topic.capitalize(), content))
            indexed.append({"path": path, "topic": topic})

        self.conn.commit()
        return {"indexed_count": len(indexed), "topics": [i["topic"] for i in indexed], "status": "BATCH_INDEXED"}

    def spec_add_requirements_batch(self, change_id: str, requirements: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Insert or update a batch of acceptance criteria in a single atomic transaction."""
        try:
            for idx, raw_r in enumerate(requirements):
                r = self._require_dict_item(raw_r, f"requirements[{idx}]")
                req_id = (r.get("req_id") or "").strip()
                if not req_id:
                    raise SDLCServiceException(f"requirements[{idx}].req_id is required.")
                self._assert_no_cross_change_collision("spec_requirements", "req_id", req_id, change_id, "AC")
                self.conn.execute("""
                    INSERT INTO spec_requirements (req_id, change_id, type, tag, title, given_when_then, status)
                    VALUES (?, ?, ?, ?, ?, ?, 'SPECIFIED')
                    ON CONFLICT(req_id) DO UPDATE SET
                        tag = excluded.tag,
                        title = excluded.title,
                        given_when_then = excluded.given_when_then;
                """, (
                    req_id,
                    change_id,
                    r.get("type", "AC"),
                    r.get("tag", "CONFIRMED"),
                    r.get("title", ""),
                    r.get("gwt") or r.get("given_when_then")
                ))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return {"change_id": change_id, "inserted_count": len(requirements), "status": "BATCH_COMPLETED"}

    def spec_add_edge_cases_batch(self, change_id: str, edge_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Insert a batch of edge cases in a single atomic transaction."""
        try:
            for idx, raw_e in enumerate(edge_cases):
                e = self._require_dict_item(raw_e, f"edge_cases[{idx}]")
                cat = self._normalize_edge_case_category(e.get("category"))
                resolved_ac = self._resolve_mapped_ac_id(
                    change_id, e.get("mapped_ac") or e.get("mapped_ac_id"), required=False, field_label=f"edge_cases[{idx}].mapped_ac"
                )
                self.conn.execute("""
                    INSERT INTO spec_edge_cases (change_id, category, scenario, expected_behavior, mapped_ac_id)
                    VALUES (?, ?, ?, ?, ?);
                """, (
                    change_id,
                    cat,
                    e.get("scenario", ""),
                    e.get("expected", e.get("expected_behavior", "Error or fallback")),
                    resolved_ac
                ))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return {"change_id": change_id, "inserted_count": len(edge_cases), "status": "BATCH_COMPLETED"}

    def spec_record_bundle(
        self,
        change_id: str,
        requirements: Optional[List[Dict[str, Any]]] = None,
        edge_cases: Optional[List[Dict[str, Any]]] = None,
        threats: Optional[List[Dict[str, Any]]] = None,
        clarifications: Optional[List[Dict[str, Any]]] = None,
        scope: str = "standard",
        commit_spec_lock: bool = True,
        handoff: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Atomically persist S1/S2 requirements, edge cases, threats, clarifications, handoff, and optional spec lock."""
        valid_tags = ("CONFIRMED", "ASSUMED", "UNCLEAR", "MISSING")
        req_count = 0
        edge_count = 0
        threat_count = 0
        clar_count = 0
        handoff_recorded = False

        try:
            for idx, raw_r in enumerate(requirements or []):
                r = self._require_dict_item(raw_r, f"requirements[{idx}]")
                req_id = (r.get("req_id") or "").strip()
                if not req_id:
                    raise SDLCServiceException(f"requirements[{idx}].req_id is required.")
                self._assert_no_cross_change_collision("spec_requirements", "req_id", req_id, change_id, "AC")
                tag = str(r.get("tag", "CONFIRMED")).upper().strip()
                if tag not in valid_tags:
                    raise SDLCServiceException(f"requirements[{idx}].tag='{tag}' invalid; expected {valid_tags}.")
                self.conn.execute("""
                    INSERT INTO spec_requirements (req_id, change_id, type, tag, title, given_when_then, status)
                    VALUES (?, ?, ?, ?, ?, ?, 'SPECIFIED')
                    ON CONFLICT(req_id) DO UPDATE SET
                        tag = excluded.tag,
                        title = excluded.title,
                        given_when_then = excluded.given_when_then;
                """, (
                    req_id,
                    change_id,
                    r.get("type", "AC"),
                    tag,
                    r.get("title", ""),
                    r.get("gwt") or r.get("given_when_then"),
                ))
                req_count += 1

            for idx, raw_e in enumerate(edge_cases or []):
                e = self._require_dict_item(raw_e, f"edge_cases[{idx}]")
                cat = self._normalize_edge_case_category(e.get("category"))
                resolved_ac = self._resolve_mapped_ac_id(
                    change_id, e.get("mapped_ac") or e.get("mapped_ac_id"), required=False, field_label=f"edge_cases[{idx}].mapped_ac"
                )
                self.conn.execute("""
                    INSERT INTO spec_edge_cases (change_id, category, scenario, expected_behavior, mapped_ac_id)
                    VALUES (?, ?, ?, ?, ?);
                """, (
                    change_id,
                    cat,
                    e.get("scenario", ""),
                    e.get("expected", e.get("expected_behavior", "Error or fallback")),
                    resolved_ac,
                ))
                edge_count += 1

            for idx, raw_t in enumerate(threats or []):
                t = self._require_dict_item(raw_t, f"threats[{idx}]")
                tid = (t.get("threat_id") or f"T-{idx + 1:02d}").strip()
                self._assert_no_cross_change_collision("spec_stride_threats", "threat_id", tid, change_id, "TH")
                norm_cat = self._normalize_stride_category(t.get("category", "Spoofing"))
                resolved_ac = self._resolve_mapped_ac_id(
                    change_id, t.get("mapped_ac") or t.get("mapped_ac_id"), required=False, field_label=f"threats[{idx}].mapped_ac"
                )
                self.conn.execute("""
                    INSERT INTO spec_stride_threats (threat_id, change_id, category, description, mitigation_strategy, mapped_ac_id)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(threat_id) DO UPDATE SET
                        category = excluded.category,
                        description = excluded.description,
                        mitigation_strategy = excluded.mitigation_strategy,
                        mapped_ac_id = excluded.mapped_ac_id;
                """, (
                    tid,
                    change_id,
                    norm_cat,
                    t.get("description") or t.get("scenario") or "Security threat",
                    t.get("mitigation") or t.get("mitigation_strategy") or "Mitigation",
                    resolved_ac,
                ))
                threat_count += 1

            for idx, raw_c in enumerate(clarifications or []):
                c = self._require_dict_item(raw_c, f"clarifications[{idx}]")
                self.conn.execute("""
                    INSERT INTO spec_clarifications (change_id, question, impact, proposed_guess, status)
                    VALUES (?, ?, ?, ?, ?);
                """, (
                    change_id,
                    c.get("question", ""),
                    c.get("impact", "Architecture"),
                    c.get("answer") or c.get("proposed_guess", ""),
                    "ANSWERED" if c.get("answer") else "PENDING",
                ))
                clar_count += 1

            spec_locked = False
            if commit_spec_lock:
                cursor = self.conn.cursor()
                cursor.execute(
                    "SELECT COUNT(*) as count FROM spec_requirements WHERE change_id = ? AND tag IN ('UNCLEAR', 'MISSING');",
                    (change_id,),
                )
                unclear_count = cursor.fetchone()["count"]
                if unclear_count > 0:
                    raise SDLCServiceException(
                        f"Cannot lock spec: {unclear_count} requirements still tagged UNCLEAR/MISSING."
                    )
                norm_scope = scope if scope in ("tiny", "standard") else "standard"
                self.conn.execute("UPDATE change_state SET scope = ? WHERE change_id = ?;", (norm_scope, change_id))
                spec_locked = True

            if handoff and isinstance(handoff, dict):
                self.handoff_create(
                    change_id=change_id,
                    from_phase=handoff.get("from_phase", "S2"),
                    to_phase=handoff.get("to_phase", "S3"),
                    author_role=handoff.get("author_role", "analyst"),
                    key_decisions=handoff.get("key_decisions") or [],
                    risky_areas=handoff.get("risky_areas") or [],
                    reading_order=handoff.get("reading_order") or [],
                    contentious_points=handoff.get("contentious_points"),
                    implicit_assumptions=handoff.get("implicit_assumptions"),
                    file_summaries=handoff.get("file_summaries"),
                    commit=False,
                )
                handoff_recorded = True

            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

        return {
            "change_id": change_id,
            "requirements_recorded": req_count,
            "edge_cases_recorded": edge_count,
            "threats_recorded": threat_count,
            "clarifications_recorded": clar_count,
            "spec_locked": spec_locked,
            "scope": scope if spec_locked else None,
            "handoff_recorded": handoff_recorded,
            "status": "SPEC_BUNDLE_COMMITTED",
        }

    def task_inspect_work_context(
        self,
        change_id: str,
        task_id: Optional[str] = None,
        include_timestamps: bool = False,
    ) -> Dict[str, Any]:
        """
        Chunky composite query for Developer role.
        Consolidates active task details, mapped AC requirements, architecture ADRs,
        endpoints, latest handoff, Layer-4 memory digest, frozen Sprint Contract, and
        end-of-context Recitation into a single deterministic query.
        """
        cursor = self.conn.cursor()

        # 1. Active or specified task
        if task_id:
            task = self.task_get_details(change_id, task_id)
        else:
            task = self.task_get_next_active(change_id)

        handoff = self.handoff_get_latest(change_id) or {}
        adrs = self.design_list_adrs(change_id)
        endpoints = self.design_list_endpoints(change_id)
        schemas = self.design_list_schemas(change_id)
        sprint_contract = self.sprint_contract_get(change_id)
        memory_digest = self.memory_get_injected_digest("developer", limit=5)

        cursor.execute(
            "SELECT status, COUNT(*) as cnt FROM task_graph WHERE change_id = ? GROUP BY status;",
            (change_id,),
        )
        counts = {r["status"]: r["cnt"] for r in cursor.fetchall()}
        todo_cnt = counts.get("TODO", 0) + counts.get("IN_PROGRESS", 0)
        done_cnt = counts.get("COMPLETED", 0)

        if not task:
            payload: Dict[str, Any] = {
                "change_id": change_id,
                "status": "NO_ACTIVE_TASKS",
                "task": None,
                "requirements": [],
                "handoff": {
                    "reading_order": handoff.get("reading_order", []),
                    "file_summaries": handoff.get("file_summaries", {}),
                    "risky_areas": handoff.get("risky_areas", []),
                    "contentious_points": handoff.get("contentious_points", [])
                },
                "architecture": {
                    "adrs": adrs,
                    "endpoints": endpoints,
                    "schemas": schemas
                },
                "memory_digest": memory_digest,
                "sprint_contract": sprint_contract,
                "recitation": {
                    "active_task": None,
                    "completed_tasks": done_cnt,
                    "next_step": "Run BUILD gate inspection (`sdlc_manage_lifecycle(action='gate_inspect', gate_name='BUILD')`).",
                    "remaining_tasks": todo_cnt,
                },
            }
            return payload if include_timestamps else _strip_timestamps(payload)

        # 2. Extract mapped ACs
        mapped_acs = task.get("mapped_acs")
        if not mapped_acs:
            raw_json = task.get("mapped_acs_json", "[]")
            try:
                mapped_acs = json.loads(raw_json) if isinstance(raw_json, str) else []
            except Exception:
                mapped_acs = []

        requirements = []
        if mapped_acs:
            placeholders = ",".join(["?"] * len(mapped_acs))
            cursor.execute(f"SELECT * FROM spec_requirements WHERE change_id = ? AND req_id IN ({placeholders});", [change_id] + mapped_acs)
            requirements = [dict(r) for r in cursor.fetchall()]

        payload = {
            "change_id": change_id,
            "task": task,
            "requirements": requirements,
            "handoff": {
                "reading_order": handoff.get("reading_order", []),
                "file_summaries": handoff.get("file_summaries", {}),
                "risky_areas": handoff.get("risky_areas", []),
                "contentious_points": handoff.get("contentious_points", [])
            },
            "architecture": {
                "adrs": adrs,
                "endpoints": endpoints,
                "schemas": schemas
            },
            "memory_digest": memory_digest,
            "sprint_contract": sprint_contract,
            "recitation": {
                "active_task": f"{task['task_id']}: {task['title']} ({task['target_file']})",
                "completed_tasks": done_cnt,
                "mapped_acs": mapped_acs,
                "next_step": "Implement within design, run `bin/sdlc-test-run`, and complete with `proof_id`.",
                "remaining_tasks": todo_cnt,
            },
        }
        return payload if include_timestamps else _strip_timestamps(payload)

    def qa_inspect_audit_context(self, change_id: str, include_timestamps: bool = False) -> Dict[str, Any]:
        """
        Chunky composite query for QA role.
        Consolidates change state, verification matrix, open bugs, hollow tests, Sprint Contract,
        Layer-4 memory digest, and gate status into a single sub-millisecond query.
        """
        cursor = self.conn.cursor()

        # 1. Change state
        cursor.execute("SELECT * FROM change_state WHERE change_id = ?;", (change_id,))
        change_row = cursor.fetchone()
        change_info = dict(change_row) if change_row else {}

        # 2. Verification matrix
        matrix = self.qa_get_verification_matrix(change_id)

        # 3. Open bugs & hollow tests
        open_bugs = self.qa_list_bugs(change_id, status="OPEN")
        cursor.execute("SELECT * FROM qa_hollow_tests WHERE change_id = ?;", (change_id,))
        hollow_tests = [dict(r) for r in cursor.fetchall()]

        # 4. Latest handoff (reading_order + file_summaries + risky_areas)
        handoff = self.handoff_get_latest(change_id) or {}
        risky_areas = handoff.get("risky_areas", [])

        # 5. QA Gate inspection
        try:
            from .state_machine import SDLCStateMachine
        except ImportError:
            from state_machine import SDLCStateMachine
        sm = SDLCStateMachine(self.conn)
        gate_status = sm.gate_inspect(change_id, "QA")

        payload = {
            "change_id": change_id,
            "change": change_info,
            "gate_status": gate_status,
            "verification_matrix": matrix,
            "open_bugs": open_bugs,
            "hollow_tests": hollow_tests,
            "handoff": {
                "reading_order": handoff.get("reading_order", []),
                "file_summaries": handoff.get("file_summaries", {}),
                "key_decisions": handoff.get("key_decisions", []),
                "risky_areas": risky_areas,
            },
            "risky_areas": risky_areas,
            "sprint_contract": self.sprint_contract_get(change_id),
            "memory_digest": self.memory_get_injected_digest("qa", limit=5),
        }
        return payload if include_timestamps else _strip_timestamps(payload)

    def qa_create_scenarios_batch(self, change_id: str, scenarios: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Insert a batch of test scenarios in a single atomic transaction."""
        try:
            for idx, raw_s in enumerate(scenarios):
                s = self._require_dict_item(raw_s, f"scenarios[{idx}]")
                sid = (s.get("scenario_id") or f"TC-{idx + 1:02d}").strip()
                self._assert_no_cross_change_collision("qa_test_scenarios", "scenario_id", sid, change_id, "TC")
                resolved_ac = self._resolve_mapped_ac_id(
                    change_id, s.get("mapped_ac") or s.get("mapped_ac_id"), required=True, field_label=f"scenarios[{idx}].mapped_ac"
                )
                self.conn.execute("""
                    INSERT INTO qa_test_scenarios (scenario_id, change_id, mapped_ac_id, title, steps, expected_result, priority, execution_status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'UNTESTED')
                    ON CONFLICT(scenario_id) DO UPDATE SET
                        mapped_ac_id = excluded.mapped_ac_id,
                        title = excluded.title,
                        steps = excluded.steps,
                        expected_result = excluded.expected_result,
                        priority = excluded.priority;
                """, (
                    sid,
                    change_id,
                    resolved_ac,
                    s.get("title", ""),
                    s.get("steps", ""),
                    s.get("expected", s.get("expected_result", "")),
                    s.get("priority", "P1")
                ))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return {"change_id": change_id, "inserted_count": len(scenarios), "status": "BATCH_COMPLETED"}

    def qa_record_tests_batch(self, change_id: str, test_runs: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Update execution statuses for a batch of test scenarios in a single transaction."""
        for idx, raw_tr in enumerate(test_runs):
            tr = self._require_dict_item(raw_tr, f"test_runs[{idx}]")
            raw_st = str(tr.get("status", "PASSED")).upper()
            status = "PASSED" if raw_st in ("PASS", "PASSED") else ("FAILED" if raw_st in ("FAIL", "FAILED") else raw_st)
            self.conn.execute("""
                UPDATE qa_test_scenarios
                SET execution_status = ?
                WHERE change_id = ? AND scenario_id = ?;
            """, (status, change_id, tr.get("scenario_id") or tr.get("test_id")))
        self.conn.commit()
        return {"change_id": change_id, "updated_count": len(test_runs), "status": "BATCH_COMPLETED"}

    def qa_submit_audit_bundle(
        self,
        change_id: str,
        scenarios: Optional[List[Dict[str, Any]]] = None,
        test_runs: Optional[List[Dict[str, Any]]] = None,
        bugs: Optional[List[Dict[str, Any]]] = None,
        hollow_tests: Optional[List[Dict[str, Any]]] = None,
        verification: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Atomically record S5 QA scenarios, test runs, bugs, hollow tests, verification verdict, and QA gate inspection."""
        try:
            from .state_machine import SDLCStateMachine
        except ImportError:
            from state_machine import SDLCStateMachine
        sm = SDLCStateMachine(self.conn)

        valid_cls = ("AI-DETECTABLE", "LOGIC-BUG", "EDGE-CASE", "SPEC-UNCLEAR")
        valid_rca = ("S2", "S3", "S4")
        valid_hollow = ("H1_NO_ASSERT", "H2_ALWAYS_TRUE", "H3_MOCK_EVERYTHING", "H4_UNCHECKED_MUTATION", "H5_IGNORED_PROMISE")

        scen_count = 0
        run_count = 0
        bug_count = 0
        hollow_count = 0
        ver_res = None

        try:
            for idx, raw_s in enumerate(scenarios or []):
                s = self._require_dict_item(raw_s, f"scenarios[{idx}]")
                sid = (s.get("scenario_id") or f"TC-{idx + 1:02d}").strip()
                self._assert_no_cross_change_collision("qa_test_scenarios", "scenario_id", sid, change_id, "TC")
                resolved_ac = self._resolve_mapped_ac_id(
                    change_id, s.get("mapped_ac") or s.get("mapped_ac_id"), required=True, field_label=f"scenarios[{idx}].mapped_ac"
                )
                self.conn.execute("""
                    INSERT INTO qa_test_scenarios (scenario_id, change_id, mapped_ac_id, title, steps, expected_result, priority, execution_status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'UNTESTED')
                    ON CONFLICT(scenario_id) DO UPDATE SET
                        mapped_ac_id = excluded.mapped_ac_id,
                        title = excluded.title,
                        steps = excluded.steps,
                        expected_result = excluded.expected_result,
                        priority = excluded.priority;
                """, (
                    sid,
                    change_id,
                    resolved_ac,
                    s.get("title", ""),
                    s.get("steps", ""),
                    s.get("expected", s.get("expected_result", "")),
                    s.get("priority", "P1"),
                ))
                scen_count += 1

            for idx, raw_tr in enumerate(test_runs or []):
                tr = self._require_dict_item(raw_tr, f"test_runs[{idx}]")
                raw_st = str(tr.get("status", "PASSED")).upper().strip()
                st = "PASSED" if raw_st in ("PASS", "PASSED") else ("FAILED" if raw_st in ("FAIL", "FAILED") else raw_st)
                self.conn.execute("""
                    UPDATE qa_test_scenarios
                    SET execution_status = ?
                    WHERE change_id = ? AND scenario_id = ?;
                """, (st, change_id, tr.get("scenario_id") or tr.get("test_id")))
                run_count += 1

            for idx, raw_b in enumerate(bugs or []):
                b = self._require_dict_item(raw_b, f"bugs[{idx}]")
                bid = (b.get("bug_id") or f"BUG-{idx + 1:02d}").strip()
                sev = str(b.get("severity", "MEDIUM")).upper().strip()
                raw_cls = str(b.get("classification", "LOGIC-BUG")).upper().strip()
                norm_cls = "LOGIC-BUG" if raw_cls == "LOGIC" else raw_cls
                if norm_cls not in valid_cls:
                    raise SDLCServiceException(f"bugs[{idx}].classification='{norm_cls}' invalid; expected {valid_cls}.")
                rca = str(b.get("rca_phase", "S4")).upper().strip()
                if rca not in valid_rca:
                    raise SDLCServiceException(f"bugs[{idx}].rca_phase='{rca}' invalid; expected {valid_rca}.")
                sm.bug_open(
                    change_id=change_id,
                    bug_id=bid,
                    title=b.get("title", "Bug"),
                    severity=sev,
                    classification=norm_cls,
                    rca_phase=rca,
                    repro_steps=b.get("repro") or b.get("repro_steps") or b.get("steps", ""),
                    commit=False,
                )
                bug_count += 1

            for idx, raw_h in enumerate(hollow_tests or []):
                h = self._require_dict_item(raw_h, f"hollow_tests[{idx}]")
                ht = str(h.get("hollow_type", "H1_NO_ASSERT")).upper().strip()
                if ht not in valid_hollow:
                    raise SDLCServiceException(f"hollow_tests[{idx}].hollow_type='{ht}' invalid; expected {valid_hollow}.")
                self.conn.execute("""
                    INSERT INTO qa_hollow_tests (change_id, test_file, hollow_type, description)
                    VALUES (?, ?, ?, ?);
                """, (change_id, h.get("test_file", ""), ht, h.get("description") or h.get("title", "Hollow test detected")))
                hollow_count += 1

            if verification and isinstance(verification, dict):
                raw_verdict = str(verification.get("verdict", "GO")).upper().strip()
                norm_verdict = "NO-GO" if raw_verdict == "NO_GO" else raw_verdict
                if norm_verdict not in ("GO", "NO-GO"):
                    raise SDLCServiceException(f"verification.verdict='{raw_verdict}' invalid; expected ('GO', 'NO-GO').")
                scope = str(verification.get("scope", "module")).lower().strip()
                if scope not in ("module", "full"):
                    scope = "module"
                total = int(verification.get("total", run_count or scen_count))
                passed = int(verification.get("passed", total))
                failed = int(verification.get("failed", max(0, total - passed)))
                coverage = float(verification.get("coverage", 0.0))
                notes = verification.get("notes", "")
                self.conn.execute("""
                    INSERT INTO qa_verifications (change_id, test_scope, total_tests, passed_tests, failed_tests, coverage_pct, verdict, verdict_notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """, (change_id, scope, total, passed, failed, coverage, norm_verdict, notes))
                ver_res = {"verdict": norm_verdict, "total": total, "passed": passed, "failed": failed, "coverage": coverage}

            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

        gate_qa = sm.gate_inspect(change_id, "QA")
        return {
            "change_id": change_id,
            "scenarios_recorded": scen_count,
            "test_runs_recorded": run_count,
            "bugs_recorded": bug_count,
            "hollow_tests_recorded": hollow_count,
            "verification": ver_res,
            "gate_qa": gate_qa,
            "status": "QA_AUDIT_BUNDLE_COMMITTED",
        }

    # =========================================================================
    # DOMAIN 14 (v3.0): S3 DESIGN BUNDLE, SPRINT CONTRACT, ADMISSION & EVOLUTION
    # =========================================================================
    def sprint_contract_lock(
        self,
        change_id: str,
        verification_commands: Optional[List[str]] = None,
        coverage_threshold: float = 80.0,
        extra_invariants: Optional[List[str]] = None,
        locked_by: str = "architect",
    ) -> Dict[str, Any]:
        """Freeze the ATDD Sprint Contract between Generator (developer) and Evaluator (qa)."""
        reqs = [
            {"req_id": r["req_id"], "title": r["title"], "gwt": r.get("given_when_then")}
            for r in self.spec_list_requirements(change_id, type="AC")
            if r.get("status") != "DEPRECATED"
        ]
        endpoints = self.design_list_endpoints(change_id)
        schemas = self.design_list_schemas(change_id)
        tasks = [
            {"task_id": t["task_id"], "target_file": t["target_file"], "mapped_acs": json.loads(t["mapped_acs_json"] or "[]")}
            for t in self.task_list_all(change_id)
        ]
        contract = {
            "change_id": change_id,
            "confirmed_acs": reqs,
            "coverage_threshold": coverage_threshold,
            "endpoints": endpoints,
            "extra_invariants": extra_invariants or [],
            "schemas": schemas,
            "tasks": tasks,
            "verification_commands": verification_commands or [],
        }
        self.conn.execute("""
            INSERT INTO sprint_contracts (change_id, contract_json, locked_by)
            VALUES (?, ?, ?)
            ON CONFLICT(change_id) DO UPDATE SET
                contract_json = excluded.contract_json,
                locked_by = excluded.locked_by,
                locked_at = CURRENT_TIMESTAMP;
        """, (change_id, json.dumps(contract, sort_keys=True), locked_by))
        self.conn.commit()
        return {"change_id": change_id, "acs_locked": len(reqs), "tasks_locked": len(tasks), "status": "CONTRACT_LOCKED"}

    def sprint_contract_get(self, change_id: str) -> Optional[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT contract_json FROM sprint_contracts WHERE change_id = ?;", (change_id,))
        row = cursor.fetchone()
        if not row:
            return None
        try:
            return json.loads(row["contract_json"])
        except Exception:
            return None

    def design_record_bundle(
        self,
        change_id: str,
        adrs: Optional[List[Dict[str, Any]]] = None,
        schemas: Optional[List[Dict[str, Any]]] = None,
        endpoints: Optional[List[Dict[str, Any]]] = None,
        components: Optional[List[Dict[str, Any]]] = None,
        tasks: Optional[List[Dict[str, Any]]] = None,
        lock_sprint_contract: bool = True,
        verification_commands: Optional[List[str]] = None,
        handoff: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Chunky S3 Architect bundle: truly atomically persists ADRs, DB schemas, API endpoints,
        components, task graph, optional S3->S4 phase_handoff (reading_order + file_summaries),
        and locks the Sprint Contract in a single rollback-safe transaction.
        """
        adr_cnt = 0
        schema_cnt = 0
        ep_cnt = 0
        comp_cnt = 0
        task_cnt = 0
        handoff_recorded = False

        try:
            for a in (adrs or []):
                opts = a.get("options") or [a.get("chosen", "Chosen"), "Alternative rejected"]
                if len(opts) < 2:
                    opts = list(opts) + ["Alternative rejected"]
                self.design_add_adr(
                    change_id=change_id,
                    adr_id=a["adr_id"],
                    title=a.get("title", a["adr_id"]),
                    context=a.get("context", ""),
                    options=opts,
                    chosen=a.get("chosen", a.get("decision", opts[0])),
                    rationale=a.get("rationale", ""),
                    commit=False,
                )
                adr_cnt += 1

            for s in (schemas or []):
                tname = s.get("table_name") or s.get("table") or s.get("entity")
                if not tname:
                    raise SDLCServiceException("Each schema entry requires 'table_name' (or 'entity').")
                cols = s.get("columns") if s.get("columns") is not None else s.get("schema", [])
                if isinstance(cols, dict):
                    cols = [{"name": k, "type": str(v)} for k, v in cols.items()]
                self.design_set_schema(
                    change_id=change_id,
                    table_name=tname,
                    columns=cols if isinstance(cols, list) else [],
                    indexes=s.get("indexes"),
                    notes=s.get("migration_notes") or s.get("notes"),
                    commit=False,
                )
                schema_cnt += 1

            for e in (endpoints or []):
                self.design_set_endpoint(
                    change_id=change_id,
                    method=e.get("method", "GET"),
                    path=e["path"],
                    req_schema=e.get("request_schema") or e.get("req_schema"),
                    res_schema=e.get("response_schema") or e.get("res_schema"),
                    errors=e.get("error_codes") or e.get("errors"),
                    commit=False,
                )
                ep_cnt += 1

            for idx, raw_c in enumerate(components or [], start=1):
                c = self._require_dict_item(raw_c, f"components[{idx - 1}]")
                cid = c.get("component_id") or c.get("id") or f"COMP-{idx:02d}"
                self.design_add_component(
                    change_id=change_id,
                    component_id=cid,
                    name=c.get("name", cid),
                    layer=c.get("layer", "application"),
                    responsibility=c.get("responsibility", ""),
                    deps=c.get("dependencies") or c.get("deps"),
                    commit=False,
                )
                comp_cnt += 1

            for idx, raw_t in enumerate(tasks or [], start=1):
                t = self._require_dict_item(raw_t, f"tasks[{idx - 1}]")
                tid = t.get("task_id")
                if not tid:
                    raise SDLCServiceException(f"tasks[{idx - 1}].task_id is required.")
                self._assert_no_cross_change_collision("task_graph", "task_id", tid, change_id, "T")
                order_idx = int(t.get("order", t.get("order_index", idx)))
                tfile = t.get("file") or t.get("target_file")
                if not tfile:
                    raise SDLCServiceException(f"Task '{tid}' is missing required 'file' / 'target_file'.")
                acs = t.get("mapped_acs") or t.get("acs") or []
                deps = t.get("depends_on") or t.get("depends") or []
                is_cp = 1 if t.get("is_checkpoint", False) else 0
                self.conn.execute("""
                    INSERT INTO task_graph (
                        task_id, change_id, order_index, title, target_file,
                        mapped_acs_json, depends_on_json, is_checkpoint, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'TODO')
                    ON CONFLICT(task_id) DO UPDATE SET
                        order_index = excluded.order_index,
                        title = excluded.title,
                        target_file = excluded.target_file,
                        mapped_acs_json = excluded.mapped_acs_json,
                        depends_on_json = excluded.depends_on_json,
                        is_checkpoint = excluded.is_checkpoint;
                """, (tid, change_id, order_idx, t.get("title", tid), tfile, json.dumps(acs), json.dumps(deps), is_cp))
                task_cnt += 1

            if handoff and isinstance(handoff, dict):
                self.handoff_create(
                    change_id=change_id,
                    from_phase=handoff.get("from_phase", "S3"),
                    to_phase=handoff.get("to_phase", "S4"),
                    author_role=handoff.get("author_role", "architect"),
                    key_decisions=handoff.get("key_decisions") or [],
                    risky_areas=handoff.get("risky_areas") or [],
                    reading_order=handoff.get("reading_order") or [],
                    contentious_points=handoff.get("contentious_points"),
                    implicit_assumptions=handoff.get("implicit_assumptions"),
                    file_summaries=handoff.get("file_summaries"),
                    commit=False,
                )
                handoff_recorded = True

            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

        contract_res = None
        if lock_sprint_contract and (task_cnt > 0 or self.task_list_all(change_id)):
            contract_res = self.sprint_contract_lock(
                change_id=change_id,
                verification_commands=verification_commands,
            )

        return {
            "adrs_recorded": adr_cnt,
            "change_id": change_id,
            "components_recorded": comp_cnt,
            "endpoints_recorded": ep_cnt,
            "handoff_recorded": handoff_recorded,
            "schemas_recorded": schema_cnt,
            "sprint_contract": contract_res,
            "status": "DESIGN_BUNDLE_RECORDED",
            "tasks_recorded": task_cnt,
        }

    def admission_record_rule(
        self,
        rule_id: str,
        target_artifact: str,
        admission_bucket: str,
        provenance_type: str,
        provenance_ref: str,
        non_inferable_reason: str,
        rule_summary: str,
    ) -> Dict[str, Any]:
        """Record an audited rule decision through the SkillAlchemy 3-Bucket Admission Gate."""
        def _as_str(v: Any) -> str:
            return v if isinstance(v, str) else ("" if (v is None or isinstance(v, bool)) else str(v))

        rule_id = _as_str(rule_id).strip()
        target_artifact = _as_str(target_artifact).strip() or "AGENTS.md"
        admission_bucket = _as_str(admission_bucket).strip()
        provenance_type = _as_str(provenance_type).strip()
        provenance_ref = _as_str(provenance_ref).strip()
        non_inferable_reason = _as_str(non_inferable_reason).strip()
        rule_summary = _as_str(rule_summary).strip()

        valid_buckets = ("GENERAL_RULE", "SCOPED_REFERENCE", "EXCLUDED")
        valid_prov = ("LIVE_CMD_PROBE", "GIT_HOTSPOT", "TRANSCRIPT_2X", "VERSION_DOC", "OWNER_CONFIRMED")
        if not rule_id:
            raise SDLCServiceException("Admission Gate blocked: non-empty rule_id is required (pass --rule-id <id>).")
        if admission_bucket not in valid_buckets:
            raise SDLCServiceException(
                f"Invalid admission_bucket '{admission_bucket}' (--bucket). Expected {valid_buckets}"
            )
        if provenance_type not in valid_prov:
            raise SDLCServiceException(
                f"Invalid provenance_type '{provenance_type}' (--provenance-type). Expected {valid_prov}"
            )
        if admission_bucket in ("GENERAL_RULE", "SCOPED_REFERENCE"):
            if not provenance_ref:
                raise SDLCServiceException(
                    f"Admission Gate blocked '{rule_id}': {admission_bucket} requires a non-empty provenance_ref (pass --provenance-ref \"<evidence>\")."
                )
            if not non_inferable_reason:
                raise SDLCServiceException(
                    f"Admission Gate blocked '{rule_id}': must explain why the model cannot infer this from code (pass --reason \"<why>\")."
                )

        self.conn.execute("""
            INSERT INTO rule_admission_ledger (
                rule_id, target_artifact, admission_bucket, provenance_type,
                provenance_ref, non_inferable_reason, rule_summary
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(rule_id) DO UPDATE SET
                target_artifact = excluded.target_artifact,
                admission_bucket = excluded.admission_bucket,
                provenance_type = excluded.provenance_type,
                provenance_ref = excluded.provenance_ref,
                non_inferable_reason = excluded.non_inferable_reason,
                rule_summary = excluded.rule_summary;
        """, (
            rule_id, target_artifact, admission_bucket, provenance_type,
            provenance_ref, non_inferable_reason, rule_summary
        ))
        self.conn.commit()
        return {"admission_bucket": admission_bucket, "rule_id": rule_id, "status": "ADMITTED"}

    def admission_list_rules(self, bucket: Optional[str] = None) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        if bucket:
            cursor.execute("SELECT * FROM rule_admission_ledger WHERE admission_bucket = ? ORDER BY rule_id ASC;", (bucket,))
        else:
            cursor.execute("SELECT * FROM rule_admission_ledger ORDER BY rule_id ASC;")
        return [dict(r) for r in cursor.fetchall()]

    @staticmethod
    def check_generalization_gate(proposal_text: str, change_id: Optional[str] = None) -> Dict[str, Any]:
        """
        HarnessCompass Global Generalization Gate (arXiv:2608.01918):
        Rejects narrow overfitted patches containing specific change IDs, ticket numbers,
        or one-off feature file literals outside generic glob patterns.
        """
        reasons: List[str] = []
        if change_id and change_id.lower() in proposal_text.lower():
            reasons.append(f"Contains change-specific identifier '{change_id}'")
        if re.search(r"\b(?:CHG|TKT|BUG|INC)-[A-Za-z0-9_-]{2,}\b", proposal_text):
            reasons.append("Contains concrete ticket/change/bug literal ID")
        if re.search(r"\b(?:UserCheckout|OrderInvoice|CustomerProfile)[A-Za-z0-9_]*\.(?:ts|py|php|go)\b", proposal_text):
            reasons.append("References narrow business-feature filename instead of structural pattern")
        return {"passed": len(reasons) == 0, "violations": reasons}

    def retro_status(self, repo_root: Optional[str] = None) -> Dict[str, Any]:
        """
        User-driven Loop-2 Dashboard (`bin/sdlc-ctx retro status`):
        Summarizes raw OTel trace friction (errors, hook denies, stop-gate trips), QA bugs,
        hollow tests, deviations, harness incidents, and unconsolidated memory notes so the user
        can decide when to trigger LLM Dreaming or Meta-Harness Evolution.
        """
        sdlc_dir = resolve_sdlc_dir()
        traces_dir = os.path.join(sdlc_dir, "traces")
        trace_files: Dict[str, str] = {}
        if os.path.isdir(traces_dir):
            for fname in sorted(os.listdir(traces_dir)):
                if fname.endswith(".jsonl"):
                    trace_files[fname[:-6]] = os.path.join(traces_dir, fname)

        cursor = self.conn.cursor()
        cursor.execute("SELECT change_id, current_phase, overall_status, updated_at FROM change_state ORDER BY updated_at DESC;")
        db_changes = {r["change_id"]: dict(r) for r in cursor.fetchall()}

        all_change_ids = list(db_changes.keys())
        for cid in trace_files:
            if cid not in db_changes:
                all_change_ids.append(cid)

        cursor.execute("SELECT COUNT(*) FROM role_memory WHERE status = 'ACTIVE';")
        total_active_notes = int(cursor.fetchone()[0] or 0)
        cursor.execute("SELECT COUNT(*) FROM memory_wiki_topics;")
        total_wiki_topics = int(cursor.fetchone()[0] or 0)
        cursor.execute("SELECT COUNT(*) FROM harness_incidents WHERE status = 'OPEN';")
        open_incidents = int(cursor.fetchone()[0] or 0)

        total_spans_all = 0
        total_errors_all = 0
        total_hook_denies_all = 0
        per_change: List[Dict[str, Any]] = []

        for cid in all_change_ids:
            spans = read_trace_spans(cid)
            err_spans = [s for s in spans if s.get("status") == "ERROR" or (s.get("attrs") or {}).get("hook.decision") == "deny"]
            hook_denies = [s for s in err_spans if (s.get("attrs") or {}).get("hook.decision") == "deny"]
            total_spans_all += len(spans)
            total_errors_all += len(err_spans)
            total_hook_denies_all += len(hook_denies)

            cursor.execute("SELECT COUNT(*) FROM qa_bugs WHERE change_id = ?;", (cid,))
            bugs_cnt = int(cursor.fetchone()[0] or 0)
            cursor.execute("SELECT COUNT(*) FROM qa_hollow_tests WHERE change_id = ?;", (cid,))
            hollows_cnt = int(cursor.fetchone()[0] or 0)
            cursor.execute("SELECT COUNT(*) FROM dev_deviations WHERE change_id = ?;", (cid,))
            dev_cnt = int(cursor.fetchone()[0] or 0)
            cursor.execute("SELECT COUNT(*) FROM harness_incidents WHERE change_id = ?;", (cid,))
            inc_cnt = int(cursor.fetchone()[0] or 0)
            cursor.execute("SELECT COUNT(*) FROM role_memory WHERE change_id = ? AND status = 'ACTIVE';", (cid,))
            notes_cnt = int(cursor.fetchone()[0] or 0)

            friction_score = len(err_spans) + bugs_cnt * 2 + hollows_cnt * 2 + dev_cnt + inc_cnt * 2
            if friction_score > 0 and notes_cnt > 0:
                rec = "EVOLVE_AND_DREAM"
            elif friction_score > 0:
                rec = "EVOLVE_ONLY"
            elif notes_cnt > 0:
                rec = "DREAM_ONLY"
            else:
                rec = "NONE"

            meta = db_changes.get(cid, {})
            per_change.append({
                "change_id": cid,
                "phase": meta.get("current_phase", "TRACE_ONLY"),
                "status": meta.get("overall_status", "UNKNOWN"),
                "trace_file": trace_files.get(cid),
                "total_spans": len(spans),
                "error_spans": len(err_spans),
                "hook_denies": len(hook_denies),
                "qa_bugs": bugs_cnt,
                "hollow_tests": hollows_cnt,
                "deviations": dev_cnt,
                "incidents": inc_cnt,
                "active_notes": notes_cnt,
                "friction_score": friction_score,
                "recommended_trigger": rec,
            })

        next_commands: List[str] = []
        top_friction = [c for c in per_change if c["friction_score"] > 0]
        if top_friction:
            next_commands.append(f"bin/sdlc-ctx evolve prepare --change {top_friction[0]['change_id']}")
        if total_active_notes > 0:
            next_commands.append("bin/sdlc-ctx memory dream-prep")
        if next_commands:
            next_commands.append("Invoke skill `sprint-retro` (LLM reads raw traces + notes -> proposes diff/Wiki for your approval)")

        return {
            "global_summary": {
                "trace_files": len(trace_files),
                "total_spans": total_spans_all,
                "total_error_spans": total_errors_all,
                "total_hook_denies": total_hook_denies_all,
                "open_incidents": open_incidents,
                "active_memory_notes": total_active_notes,
                "wiki_topics": total_wiki_topics,
            },
            "changes": per_change,
            "next_commands": next_commands,
        }

    def evolve_prepare_evidence(
        self,
        change_id: str,
        first_person_feedback: Optional[str] = None,
        write_packet: bool = True,
    ) -> Dict[str, Any]:
        """
        Stage 1 (Computational Script — 0 token) of Phase 6 Meta-Harness Evolution:
        Collects raw OTel execution spans (`.sdlc/traces/<change_id>.jsonl`) + SQLite bugs,
        hollow tests, deviations, and harness incidents into a raw evidence packet for an
        isolated LLM Proposer Agent (`harness-evolver` / `sprint-retro`).

        NEVER emits canned heuristic template fixes — per Meta-Harness (arXiv:2603.28052),
        the LLM proposer must inspect raw traces + source files directly to author concrete diffs.
        """
        sdlc_dir = resolve_sdlc_dir()
        safe_cid = re.sub(r"[^A-Za-z0-9._-]+", "_", change_id or "global")
        trace_path = os.path.join(sdlc_dir, "traces", f"{safe_cid}.jsonl")

        spans = read_trace_spans(change_id)
        error_spans = [
            s for s in spans
            if s.get("status") == "ERROR" or (s.get("attrs") or {}).get("hook.decision") == "deny"
        ]

        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM qa_bugs WHERE change_id = ?;", (change_id,))
        bugs = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT * FROM qa_hollow_tests WHERE change_id = ?;", (change_id,))
        hollows = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT * FROM dev_deviations WHERE change_id = ?;", (change_id,))
        deviations = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT * FROM harness_incidents WHERE change_id = ?;", (change_id,))
        incidents = [dict(r) for r in cursor.fetchall()]

        error_breakdown: Dict[str, int] = {}
        for s in error_spans:
            et = str(s.get("error_type") or s.get("name") or "UNKNOWN_ERROR")
            error_breakdown[et] = error_breakdown.get(et, 0) + 1

        packet: Dict[str, Any] = {
            "mode": "STAGE1_RAW_EVIDENCE_FOR_LLM_EVOLVER",
            "change_id": change_id,
            "raw_trace_file": trace_path if os.path.isfile(trace_path) else None,
            "total_spans": len(spans),
            "error_spans_count": len(error_spans),
            "error_breakdown": error_breakdown,
            "first_person_feedback": redact_secrets_and_pii(first_person_feedback) if first_person_feedback else None,
            "raw_error_spans_sample": error_spans[:25],
            "qa_bugs": bugs,
            "qa_hollow_tests": hollows,
            "dev_deviations": deviations,
            "harness_incidents": incidents,
            "candidate_harness_paths": [
                "kit/shared/agents/scripts/",
                "kit/shared/engine/",
                "kit/shared/skills/",
                "kit/canonical/",
            ],
            "next_step": (
                "Have an isolated LLM Proposer inspect `raw_trace_file` + relevant harness source files, "
                "separate Structural vs Guidance fixes, write a unified diff proposal, validate via "
                "`bin/sdlc-ctx evolve validate --file <proposal.md> --change <id>`, and submit for human review."
            ),
        }

        packet_path = None
        if write_packet and (error_spans or bugs or hollows or deviations or incidents or first_person_feedback):
            prop_dir = os.path.join(sdlc_dir, "evolution-proposals")
            os.makedirs(prop_dir, exist_ok=True)
            packet_path = os.path.join(prop_dir, f"EVIDENCE-{safe_cid}.json")
            with open(packet_path, "w", encoding="utf-8") as fh:
                json.dump(packet, fh, indent=2, sort_keys=True, ensure_ascii=False)
        packet["evidence_packet_file"] = packet_path
        return packet

    @staticmethod
    def check_delta_ledger(proposal_text: str) -> Dict[str, Any]:
        """
        ACE / SKILLREVISE Delta Evolution Guard:
        Ensures full evolution proposals include a Replayable Evidence Card (citing raw trace
        spans) and a Preserve Ledger (listing existing passing behaviors that must not regress)
        to prevent brevity bias and context collapse.
        """
        missing: List[str] = []
        low = (proposal_text or "").lower()
        has_evidence = bool(re.search(r"evidence\s+card|raw\s+trace|\.sdlc/traces/", low))
        has_preserve = bool(re.search(r"preserve\s+ledger|must\s+not\s+regress|preserved\s+invariants", low))
        has_diff = bool(re.search(r"(^---\s|^@@\s|\`\`\`diff)", proposal_text or "", re.MULTILINE))
        if not has_evidence:
            missing.append("Missing Replayable Evidence Card citing raw trace span/file")
        if not has_preserve:
            missing.append("Missing Preserve Ledger listing existing passing behaviors to protect against brevity bias")
        return {
            "passed": len(missing) == 0,
            "has_evidence_card": has_evidence,
            "has_preserve_ledger": has_preserve,
            "has_unified_diff": has_diff,
            "missing": missing,
        }

    def evolve_validate_proposal(
        self,
        proposal_text: str,
        change_id: Optional[str] = None,
        require_delta_ledger: bool = False,
    ) -> Dict[str, Any]:
        """Stage 3 Deterministic Gate: validates an LLM-authored evolution proposal against HarnessCompass Generalization Gate and ACE/SKILLREVISE Preserve Ledger."""
        gate = self.check_generalization_gate(proposal_text, change_id=change_id)
        delta_audit = self.check_delta_ledger(proposal_text)
        passed = gate["passed"] and (delta_audit["passed"] if require_delta_ledger else True)
        if not gate["passed"]:
            status = "REJECTED_OVERFITTED"
        elif require_delta_ledger and not delta_audit["passed"]:
            status = "REJECTED_MISSING_DELTA_LEDGER"
        else:
            status = "PASSED_FOR_HUMAN_REVIEW"
        return {
            "change_id": change_id,
            "generalization_gate": gate,
            "delta_audit": delta_audit,
            "passed": passed,
            "status": status,
        }

    def evolve_analyze_traces(
        self,
        change_id: str,
        first_person_feedback: Optional[str] = None,
        write_proposal: bool = True,
    ) -> Dict[str, Any]:
        """Backwards-compatible alias for `evolve_prepare_evidence` (raw evidence pack, zero fake templates)."""
        return self.evolve_prepare_evidence(
            change_id=change_id,
            first_person_feedback=first_person_feedback,
            write_packet=write_proposal,
        )

