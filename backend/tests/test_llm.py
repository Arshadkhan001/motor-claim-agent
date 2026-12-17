"""Offline Gemini failure and retry regressions (no real API requests)."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_app  # Sets fake credentials before importing application modules.
import llm
from google.genai import errors


class GeminiTests(unittest.TestCase):
    def test_transient_error_retries_then_parses(self):
        response = SimpleNamespace(text='{"estimated_amount":12000,"confidence":0.9}')
        with patch.object(llm._client.models, "generate_content", side_effect=[errors.ServerError(503, {"message":"busy"}), response]) as call, \
             patch.object(llm.time, "sleep") as sleep:
            result = llm.extract_claim("demo", [])
        self.assertEqual(result.estimated_amount, 12000)
        self.assertEqual(call.call_count, 2)
        sleep.assert_called_once_with(2)

    def test_retries_are_bounded_and_provider_text_is_not_exposed(self):
        with patch.object(llm._client.models, "generate_content", side_effect=errors.ServerError(503, {"message":"private provider text"})) as call, \
             patch.object(llm.time, "sleep"):
            with self.assertRaises(llm.ExtractionError) as raised:
                llm.extract_claim("demo", [])
        self.assertEqual(call.call_count, 3)
        self.assertEqual(raised.exception.code, 503)
        self.assertNotIn("private provider text", str(raised.exception))

    def test_bad_key_and_quota_are_not_retried(self):
        for code in (400, 401, 403, 404, 429):
            with self.subTest(code=code), \
                 patch.object(llm._client.models, "generate_content", side_effect=errors.ClientError(code, {"message":"failure"})) as call, \
                 patch.object(llm.time, "sleep") as sleep:
                with self.assertRaises(llm.ExtractionError):
                    llm.extract_claim("demo", [])
                self.assertEqual(call.call_count, 1)
                sleep.assert_not_called()

    def test_empty_response_is_actionable(self):
        with patch.object(llm._client.models, "generate_content", return_value=SimpleNamespace(text=None)):
            with self.assertRaisesRegex(llm.ExtractionError, "no extraction text"):
                llm.extract_claim("demo", [])

    def test_failure_saved_with_safe_status_and_reason(self):
        import agent
        with patch.object(agent.llm, "extract_claim", side_effect=llm.ExtractionError(503, "Gemini temporarily unavailable")), \
             patch.object(agent.db, "log_event") as log, patch.object(agent.db, "update_claim") as update:
            result = agent.process_claim("demo-id", "demo", [])
        detail = next(call.args[2] for call in log.call_args_list if call.args[1] == "agent_error")
        self.assertEqual(detail["status_code"], 503)
        self.assertEqual(detail["provider"], "gemini")
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("Gemini temporarily unavailable", result["ai_reason"])
        update.assert_called_once()
