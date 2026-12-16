import importlib.util
import os
import subprocess
import sys
from unittest.mock import patch

from django.test import SimpleTestCase

from maxkb.conf import PROJECT_DIR


def load_main_module():
    saved_cwd = os.getcwd()
    spec = importlib.util.spec_from_file_location("maxkb_main_entrypoint", os.path.join(PROJECT_DIR, "main.py"))
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    finally:
        os.chdir(saved_cwd)
    return module


class MainEntrypointTests(SimpleTestCase):
    def test_collect_static_propagates_failure_instead_of_silent_degradation(self):
        main_module = load_main_module()
        with patch.object(main_module.management, "call_command", side_effect=RuntimeError("collectstatic failed")):
            with self.assertLogs(level="ERROR") as logs:
                with self.assertRaises(RuntimeError):
                    main_module.collect_static()
        self.assertIn("Collect static files failed", "\n".join(logs.output))

    def test_production_entrypoint_refuses_missing_secret_key(self):
        env = os.environ.copy()
        env.pop("MAXKB_SECRET_KEY", None)
        env["MAXKB_CONFIG_TYPE"] = "ENV"
        env["MAXKB_DEBUG"] = "false"
        env["PYTHONWARNINGS"] = "ignore::SyntaxWarning"
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_DIR, "main.py"), "upgrade_db"],
            cwd=PROJECT_DIR,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        self.assertNotEqual(result.returncode, 0)
        output = (result.stdout or "") + (result.stderr or "")
        self.assertIn("SECRET_KEY is missing", output)
