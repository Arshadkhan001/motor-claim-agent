"""Offline regression tests: no real credentials, emails, or AI requests."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(SUPABASE_URL="https://example.supabase.co",
                  SUPABASE_ANON_KEY="sb_publishable_test",
                  SUPABASE_SERVICE_KEY="sb_secret_test", GEMINI_API_KEY="test")

from fastapi.testclient import TestClient
from pydantic import ValidationError
import agent
import main
from schemas import ExtractedClaim

CLAIM_ID = "11111111-1111-4111-8111-111111111111"
POLICY = dict(vehicle_reg="MH28AB1234", start_date="2026-01-01", end_date="2026-12-31",
              coverage="comprehensive", sum_insured=500000)


class RulesTests(unittest.TestCase):
    def extracted(self, **changes):
        values = dict(policy_number="MP-1001", vehicle_reg="MH28 AB1234",
                      incident_date="2026-01-02", incident_type="accident",
                      estimated_amount=20000, confidence=.95)
        return ExtractedClaim(**(values | changes))

    def assess(self, ex, policy=None, duplicates=None):
        with patch.object(agent.db, "get_policy", return_value=policy or POLICY), \
             patch.object(agent.db, "find_duplicates", return_value=duplicates or []):
            return agent.decide(agent.check_rules(CLAIM_ID, ex, 1), ex)

    def test_valid_claim_approved(self):
        self.assertEqual(self.assess(self.extracted())["status"], "approved")

    def test_uncertain_and_invalid_claims_go_to_review(self):
        for changes in [dict(confidence=.2), dict(incident_type="other"),
                        dict(estimated_amount=0), dict(estimated_amount=60000),
                        dict(incident_date="2099-01-01"), dict(vehicle_reg="OTHER"),
                        dict(inconsistencies=["Conflicting dates"])]:
            with self.subTest(changes=changes):
                self.assertEqual(self.assess(self.extracted(**changes))["status"], "needs_review")

    def test_duplicate_and_third_party(self):
        self.assertEqual(self.assess(self.extracted(), duplicates=[{"id":"other"}])["status"], "needs_review")
        self.assertEqual(self.assess(self.extracted(), POLICY | {"coverage":"third_party"})["status"], "needs_review")

    def test_empty_assessment_never_approves(self):
        self.assertEqual(agent.decide([], None)["status"], "needs_review")

    def test_invalid_amounts_rejected(self):
        for amount in [-1, float("nan"), float("inf")]:
            with self.assertRaises(ValidationError):
                self.extracted(estimated_amount=amount)

    def test_audit_failure_still_saves_fallback(self):
        with patch.object(agent.db, "log_event", side_effect=RuntimeError), \
             patch.object(agent.db, "update_claim") as update:
            outcome = agent.process_claim(CLAIM_ID, "test", [])
        self.assertEqual(outcome["status"], "needs_review")
        update.assert_called_once()


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def tearDown(self):
        main.app.dependency_overrides.clear()

    def customer(self):
        main.app.dependency_overrides[main.current_user] = lambda: dict(id="customer", email="test@example.com", role="customer")

    def test_auth_required(self):
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def test_customer_cannot_review(self):
        self.customer()
        self.assertEqual(self.client.get("/api/review/queue").status_code, 403)

    def test_other_customer_cannot_get_signed_documents(self):
        self.customer()
        with patch.object(main.db, "get_claim", return_value={"user_id":"someone-else"}), \
             patch.object(main.db, "get_claim_full") as full:
            response = self.client.get("/api/claims/" + CLAIM_ID)
        self.assertEqual(response.status_code, 404)
        full.assert_not_called()

    def test_empty_file_rejected_before_database(self):
        self.customer()
        with patch.object(main.db, "create_claim") as create:
            response = self.client.post("/api/claims", data={"description":"A detailed incident description"},
                                        files={"files":("proof.pdf", b"", "application/pdf")})
        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_claim_submission(self):
        self.customer()
        with patch.object(main.db, "create_claim", return_value=CLAIM_ID), \
             patch.object(main.db, "save_document"), patch.object(main.db, "log_event"), \
             patch.object(main.agent, "process_claim", return_value={"status":"needs_review"}):
            response = self.client.post("/api/claims", data={"description":"A detailed incident description"},
                                        files={"files":("proof.pdf", b"%PDF-1.4 test", "application/pdf")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], CLAIM_ID)

    def test_profile_permission_error_is_actionable(self):
        from postgrest.exceptions import APIError
        with patch.object(main.db, "user_from_token", return_value=SimpleNamespace(id="user",email="test@example.com")), \
             patch.object(main.db, "get_role", side_effect=APIError({"code":"42501","message":"denied","hint":None,"details":None})):
            response = self.client.get("/api/me", headers={"Authorization":"Bearer test"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("repair_permissions.sql", response.json()["detail"])

    def test_concurrent_review_conflict(self):
        main.app.dependency_overrides[main.current_user] = lambda: dict(id="reviewer",role="reviewer")
        with patch.object(main.db, "get_claim", return_value={"status":"needs_review","extracted":{"estimated_amount":100}}), \
             patch.object(main.db, "review_claim", return_value=False):
            response = self.client.post("/api/review/" + CLAIM_ID, json={"decision":"approved"})
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
