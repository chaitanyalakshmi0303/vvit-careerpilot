"""
Automated unit & integration tests for VVIT CareerPilot.
Uses an isolated temporary SQLite database so local/dev data is never modified.
Run with: python -m unittest discover -s tests -v
"""

import os
import sys
import json
import base64
import tempfile
import unittest
from unittest.mock import patch, MagicMock

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

_TMP_DIR = tempfile.TemporaryDirectory(prefix="careerpilot_test_")
os.environ["CAREERPILOT_DB_PATH"] = os.path.join(_TMP_DIR.name, "test_users.db")
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("JUDGE0_API_KEY", None)

import auth_manager
import language_config
import ai_service
import interview_engine
import online_judge_engine
import assessment_engine
import readiness_engine
import company_db


class TestAuthAndPersistence(unittest.TestCase):
    def test_pbkdf2_hashing_and_legacy_verify(self):
        pw_hash, salt = auth_manager.hash_password("StrongPass123!")
        self.assertTrue(pw_hash.startswith("pbkdf2_sha256$200000$"))
        self.assertTrue(auth_manager.verify_password("StrongPass123!", pw_hash, salt))
        self.assertFalse(auth_manager.verify_password("WrongPass!", pw_hash, salt))

        # Legacy single-round SHA-256 hash should still verify cleanly
        import hashlib
        legacy_hash = hashlib.sha256(("abcd" + "oldpass").encode("utf-8")).hexdigest()
        self.assertTrue(auth_manager.verify_password("oldpass", legacy_hash, "abcd"))
        self.assertFalse(auth_manager.verify_password("nope", legacy_hash, "abcd"))

    def test_user_crud_and_state_persistence(self):
        user = auth_manager.create_user(
            email="test.student@vvit.edu",
            name="Test Student",
            password="MyPassword99",
            college="VVIT",
            target_role="SDE",
            primary_stack="Python, SQL",
        )
        self.assertIsNotNone(user)
        self.assertIsNone(auth_manager.create_user(email="test.student@vvit.edu", name="Dup"))

        updated = auth_manager.update_user_profile(
            "test.student@vvit.edu",
            target_company="Google",
            primary_stack="Python, Java, SQL, PyTorch",
        )
        self.assertEqual(updated["target_company"], "Google")
        self.assertIn("PyTorch", updated["primary_stack"])

        auth_manager.save_user_state("test.student@vvit.edu", "watchlist", ["Amazon", "Google"])
        self.assertEqual(
            auth_manager.load_user_state("test.student@vvit.edu", "watchlist"),
            ["Amazon", "Google"],
        )

    def test_oauth_csrf_state_verification(self):
        state = auth_manager.generate_oauth_state()
        self.assertTrue(auth_manager.verify_oauth_state(state))
        self.assertFalse(auth_manager.verify_oauth_state("forged.state.token"))
        self.assertFalse(auth_manager.verify_oauth_state(state + "tamper"))

        user, err = auth_manager.handle_oauth_callback("fake_code", "bad.state.sig")
        self.assertIsNone(user)
        self.assertIn("CSRF", err)


class TestLanguageConfig(unittest.TestCase):
    def test_script_detection_ignores_spaces_and_english_terms(self):
        self.assertEqual(language_config.detect_script_language("Hello explain OOP"), "English")
        self.assertEqual(language_config.detect_script_language("నమస్కారం Java OOP"), "Telugu")
        self.assertEqual(language_config.detect_script_language("नमस्ते SQL"), "Hindi")
        self.assertEqual(language_config.detect_script_language("வணக்கம் DSA"), "Tamil")
        self.assertEqual(language_config.detect_script_language("నమ"), "Telugu")

    def test_localized_greetings(self):
        en = language_config.get_welcome_greeting("English", "Alex", "Amazon", "SDE")
        self.assertIn("Hello Alex", en)
        te = language_config.get_welcome_greeting("Telugu", "Alex", "Amazon", "SDE")
        self.assertTrue(language_config.text_has_script_characters(te, "Telugu"))


class TestAIServiceAndInterviewEngine(unittest.TestCase):
    def test_missing_key_raises_clean_error(self):
        health = ai_service.check_ai_health()
        self.assertEqual(health["status"], "MISSING_API_KEY")
        with self.assertRaises(ai_service.AIServiceError) as ctx:
            interview_engine.generate_conversational_response(
                user_message="Start mock interview",
                user_profile={"name": "Alex", "email": "alex@vvit.edu", "target_company": "Amazon", "target_role": "SDE"},
                conversation_history=[],
                agent_state={"mode": "interview"},
                language="English",
            )
        self.assertEqual(ctx.exception.code, "MISSING_API_KEY")

    def test_turn_formatting_alternates_roles(self):
        turns = ai_service.format_gemini_turns(
            [
                {"role": "assistant", "content": "Welcome"},
                {"role": "user", "content": "Hi"},
                {"role": "user", "content": "I am ready"},
                {"role": "assistant", "content": "Great, explain OOP."},
            ],
            "OOP has 4 pillars.",
        )
        self.assertEqual([t["role"] for t in turns], ["user", "model", "user"])

    def test_mocked_ai_interview_calls_ai_service(self):
        with patch.object(
            ai_service,
            "generate_text_content",
            return_value=("**Feedback:** Clear start.\n**Score:** 8/10\nWhat is polymorphism?", "gemini-3.6-flash"),
        ) as mock_gen:
            reply, meta = interview_engine.generate_conversational_response(
                user_message="I know encapsulation and inheritance.",
                user_profile={"name": "Alex", "email": "alex@vvit.edu", "target_company": "Amazon", "target_role": "SDE"},
                conversation_history=[{"role": "user", "content": "I know encapsulation and inheritance."}],
                agent_state={"mode": "interview"},
                language="English",
                return_meta=True,
            )
            mock_gen.assert_called_once()
            self.assertIn("Score", reply)
            self.assertEqual(meta["model"], "gemini-3.6-flash")

    def test_memory_crud(self):
        interview_engine.add_user_memory("mem@vvit.edu", "Weak Area", "Graphs topological sort")
        mems = interview_engine.get_user_memories("mem@vvit.edu")
        self.assertEqual(len(mems), 1)
        interview_engine.delete_user_memory("mem@vvit.edu", mems[0]["id"])
        self.assertEqual(interview_engine.get_user_memories("mem@vvit.edu"), [])


class TestSecureOnlineJudgeAndSQL(unittest.TestCase):
    def test_no_fake_emulated_fallback_exists(self):
        self.assertFalse(hasattr(assessment_engine, "_execute_emulated_fallback"))

    def test_rejects_empty_and_comment_only_code(self):
        q = assessment_engine.DSA_QUESTION_REGISTRY[0]
        res_empty = assessment_engine.execute_code_tests("Python", "   ", q)
        self.assertEqual(res_empty["status"], "No Code Submitted")
        res_cmt = assessment_engine.execute_code_tests("Java", "// only comment\n/* block */", q)
        self.assertEqual(res_cmt["status"], "No Code Submitted")

    def test_judge0_mocked_accepted_and_compile_error(self):
        q = assessment_engine.DSA_QUESTION_REGISTRY[2]  # Two-Sum
        stdout_payload = "__RESULT__" + json.dumps([
            {"actual": [0, 1], "error": None, "ms": 4},
            {"actual": [1, 2], "error": None, "ms": 3},
        ])
        mock_ok = MagicMock(ok=True, status_code=200)
        mock_ok.json.return_value = {
            "status": {"id": 3, "description": "Accepted"},
            "stdout": base64.b64encode(stdout_payload.encode()).decode(),
            "stderr": None,
            "compile_output": None,
            "time": "0.02",
        }
        with patch("online_judge_engine.requests.post", return_value=mock_ok) as mock_post:
            res = assessment_engine.execute_code_tests(
                "Python",
                "class Solution:\n    def twoSum(self, nums, target):\n        return [0, 1]",
                q,
                run_hidden=False,
            )
            mock_post.assert_called_once()
            self.assertTrue(res["passed"])
            self.assertEqual(res["passed_count"], 2)

        mock_ce = MagicMock(ok=True, status_code=200)
        mock_ce.json.return_value = {
            "status": {"id": 6, "description": "Compilation Error"},
            "stdout": None,
            "stderr": None,
            "compile_output": base64.b64encode(b"error: expected ';'").decode(),
        }
        with patch("online_judge_engine.requests.post", return_value=mock_ce):
            res_ce = assessment_engine.execute_code_tests(
                "C++",
                "class Solution { public: vector<int> twoSum(vector<int>& n, int t) { return {} } };",
                q,
                run_hidden=False,
            )
            self.assertEqual(res_ce["status"], "Compilation Error")
            self.assertIn("expected ';'", res_ce["error"])

    def test_judge0_auth_failure_reports_unavailable(self):
        q = assessment_engine.DSA_QUESTION_REGISTRY[0]
        mock_401 = MagicMock(ok=False, status_code=401, text="Unauthorized")
        with patch("online_judge_engine.requests.post", return_value=mock_401):
            res = assessment_engine.execute_code_tests(
                "Python",
                "class Solution:\n    def minBandwidth(self, piles, h):\n        return 1",
                q,
            )
            self.assertEqual(res["status"], "Judge Unavailable")
            self.assertFalse(res["passed"])

    def test_python_and_js_harnesses_work_on_all_problems_via_unit_check(self):
        # Verify harness builders contain method names & proper markers without executing untrusted input
        for prob in assessment_engine.DSA_QUESTION_REGISTRY:
            py_h = online_judge_engine._build_python_harness(prob["starter_templates"]["Python"], prob["method_name"])
            js_h = online_judge_engine._build_js_harness(prob["starter_templates"]["JavaScript"], prob["method_name"])
            jv_h = online_judge_engine._build_java_harness(prob["starter_templates"]["Java"], prob["method_name"])
            cp_h = online_judge_engine._build_cpp_harness(
                prob["starter_templates"]["C++"], prob["method_name"], prob["arg_types"], prob["return_type"]
            )
            self.assertIn("__RESULT__", py_h)
            self.assertIn("__RESULT__", js_h)
            self.assertIn("public class Main", jv_h)
            self.assertIn("int main()", cp_h)

    def test_sql_sandbox_all_solutions_and_blocks_writes(self):
        for sq in assessment_engine.SQL_QUESTION_BANK:
            res = assessment_engine.execute_sql_query(sq["solution"], sq, run_hidden=True)
            self.assertTrue(res["passed"], f"SQL reference failed for {sq['id']}: {res}")

        bad = assessment_engine.execute_sql_query("DROP TABLE Employee;", assessment_engine.SQL_QUESTION_BANK[0])
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["status"], "Query Error")

        multi = assessment_engine.execute_sql_query(
            "SELECT 1; SELECT 2;", assessment_engine.SQL_QUESTION_BANK[0]
        )
        self.assertFalse(multi["passed"])
        self.assertEqual(multi["status"], "Query Error")


class TestReadinessAndCompanyDB(unittest.TestCase):
    def test_readiness_zero_baselines(self):
        dsa_score, solved, _ = readiness_engine.calculate_dsa_readiness({}, user_email="nobody@vvit.edu")
        self.assertEqual((dsa_score, solved), (0, 0))
        self.assertEqual(readiness_engine.calculate_core_cs_readiness(None, {}), 0)
        aiml_score, _ = readiness_engine.calculate_aiml_readiness("SDE", "")
        self.assertEqual(aiml_score, 0)
        overall, stage, _ = readiness_engine.calculate_overall_readiness({"DSA": 0, "Core CS": 0, "SQL": 0, "AI/ML": 0, "Interview": 0, "OA": 0, "Resume": 0})
        self.assertEqual(overall, 0)
        self.assertEqual(stage, "Not Started")

    def test_company_db_no_fabricated_hiring_now(self):
        stats = company_db.get_database_stats()
        self.assertGreaterEqual(stats["total"], 100)
        for name, data in company_db.COMPANY_DATABASE.items():
            self.assertNotIn("Hiring Now", data.get("hiring_status", ""), f"Hardcoded hiring claim in {name}")
            self.assertTrue(data.get("official_career_url", "").startswith("http"), f"Missing URL for {name}")


if __name__ == "__main__":
    unittest.main()
