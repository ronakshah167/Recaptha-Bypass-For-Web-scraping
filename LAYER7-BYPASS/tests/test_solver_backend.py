import unittest

from captcha_solver_backend import get_solver_status, solve_recaptcha_task


class SolverBackendTests(unittest.TestCase):
    def test_reports_unavailable_without_credentials(self):
        result = solve_recaptcha_task(
            {"provider": "openai", "image_paths": ["/tmp/tile.png"]},
            env={}
        )
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("missing", result["message"].lower())

    def test_reports_available_when_provider_key_is_present(self):
        status = get_solver_status(env={"OPENAI_API_KEY": "sk-test"})
        self.assertTrue(status["ready"])
        self.assertIn("openai", status["providers"])


if __name__ == "__main__":
    unittest.main()
