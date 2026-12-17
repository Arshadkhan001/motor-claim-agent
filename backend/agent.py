"""The claim agent: EXTRACT (LLM) -> CHECK (plain Python rules) -> DECIDE.

Design choice worth explaining in an interview:
the LLM only *reads* documents. The approve/escalate decision is made by
deterministic rules, so it is explainable and testable. The AI never rejects a
claim on its own - anything doubtful goes to a human.
"""
import re
import logging
from datetime import date

import db
import llm
from config import AUTO_APPROVE_LIMIT, MIN_CONFIDENCE
from schemas import ExtractedClaim

REQUIRED = ["policy_number", "vehicle_reg", "incident_date", "incident_type", "estimated_amount"]


def _rule(name: str, passed: bool, detail: str) -> dict:
    return {"rule": name, "passed": passed, "detail": detail}


def _normalize_reg(reg: str | None) -> str | None:
    return re.sub(r"[^A-Z0-9]", "", reg.upper()) if reg else None


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def check_rules(claim_id: str, ex: ExtractedClaim, n_docs: int) -> list[dict]:
    rules = []
    missing = [f for f in REQUIRED if getattr(ex, f) in (None, "")]
    rules.append(_rule("required_fields", not missing,
                       f"missing: {', '.join(missing)}" if missing else "all present"))
    rules.append(_rule("documents_attached", n_docs > 0, f"{n_docs} file(s) uploaded"))
    rules.append(_rule("ai_confident", ex.confidence >= MIN_CONFIDENCE,
                       f"confidence {ex.confidence:.2f}, needs {MIN_CONFIDENCE:.2f}"))
    rules.append(_rule("no_inconsistencies", not ex.inconsistencies,
                       "; ".join(ex.inconsistencies) or "none found"))

    policy = db.get_policy(ex.policy_number) if ex.policy_number else None
    rules.append(_rule("policy_found", policy is not None,
                       "policy exists" if policy else f"no policy '{ex.policy_number}'"))
    if not policy:
        return rules

    incident = _parse_date(ex.incident_date)
    start, end = date.fromisoformat(policy["start_date"]), date.fromisoformat(policy["end_date"])
    active = bool(incident) and start <= incident <= end and incident <= date.today()
    rules.append(_rule("policy_active_on_incident_date", active,
                       f"incident {ex.incident_date}, policy {start} to {end}"))

    same_vehicle = _normalize_reg(policy["vehicle_reg"]) == _normalize_reg(ex.vehicle_reg)
    rules.append(_rule("vehicle_matches_policy", same_vehicle,
                       f"claim {ex.vehicle_reg} vs policy {policy['vehicle_reg']}"))

    covered = ex.incident_type not in (None, "other") and (
        policy["coverage"] == "comprehensive" or ex.incident_type == "third_party_liability")
    rules.append(_rule("coverage_applies", covered,
                       f"{policy['coverage']} policy, incident '{ex.incident_type}'"))

    amount = ex.estimated_amount or 0
    limit = min(AUTO_APPROVE_LIMIT, float(policy["sum_insured"]))
    rules.append(_rule("amount_within_auto_limit", 0 < amount <= limit,
                       f"claimed {amount:,.0f}, auto-approve limit {limit:,.0f}"))

    if ex.vehicle_reg and ex.incident_date:
        dupes = db.find_duplicates(claim_id, ex.vehicle_reg, ex.incident_date)
        rules.append(_rule("not_duplicate", not dupes,
                           f"{len(dupes)} similar claim(s)" if dupes else "no duplicates"))
    return rules


def decide(rules: list[dict], ex: ExtractedClaim | None) -> dict:
    failed = [r for r in rules if not r["passed"]]
    if rules and not failed and ex is not None:
        return {"status": "approved", "approved_amount": ex.estimated_amount,
                "ai_reason": "All checks passed. Claim approved automatically."}
    reasons = "; ".join(f"{r['rule']} ({r['detail']})" for r in failed) or "No complete assessment available"
    return {"status": "needs_review", "approved_amount": None,
            "ai_reason": f"Sent to a human reviewer: {reasons}"}


def process_claim(claim_id: str, description: str, files: list[tuple[bytes, str]]) -> dict:
    """Extraction failures go to review; persistence failures must reach the caller."""
    try:
        db.log_event(claim_id, "extract_started", {"files": len(files)})
        ex = llm.extract_claim(description, files)
        ex.vehicle_reg = _normalize_reg(ex.vehicle_reg)
        if ex.policy_number:
            ex.policy_number = ex.policy_number.strip().upper()
        db.log_event(claim_id, "extracted", ex.model_dump())

        rules = check_rules(claim_id, ex, len(files))
        db.log_event(claim_id, "rules_checked", {"rules": rules})

        outcome = decide(rules, ex)
        fields = {**outcome, "extracted": ex.model_dump(), "rule_results": rules,
                  "ai_confidence": ex.confidence}
    except Exception as err:  # LLM down, bad JSON, DB hiccup... a human takes over
        detail = {"error_type": type(err).__name__}
        reason = "The automatic check failed, so a human reviewer will look at it."
        if isinstance(err, llm.ExtractionError):
            detail.update(provider="gemini", model=llm.GEMINI_MODEL,
                          status_code=err.code, reason=str(err))
            reason = str(err) + " Claim saved for human review."
        # Audit outages must not prevent saving the fallback decision.
        logging.getLogger(__name__).warning("Automatic assessment failed: %s", type(err).__name__)
        try:
            db.log_event(claim_id, "agent_error", detail)
        except Exception:
            logging.getLogger(__name__).warning("Could not write agent error audit event")
        fields = {"status": "needs_review", "approved_amount": None,
                  "ai_reason": reason}

    db.update_claim(claim_id, fields)
    try:
        db.log_event(claim_id, "decision", {"status": fields["status"], "reason": fields["ai_reason"]})
    except Exception:
        logging.getLogger(__name__).warning("Decision saved but audit event could not be written")
    return fields
