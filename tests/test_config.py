from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bs_get_evidence.config import ConfigError, load_settings


class ConfigTests(unittest.TestCase):
    def test_loads_settings_from_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "\n".join(
                    [
                        "BROWSERSTACK_ID=user",
                        "BROWSERSTACK_KEY=key",
                        "BUILD_ID=build",
                        "SESSION_ID=session",
                        "OUTPUT_DIR=custom-output",
                    ]
                ),
                encoding="utf-8",
            )

            settings = load_settings(env_file, environ={})

            self.assertEqual(settings.browserstack_id, "user")
            self.assertEqual(settings.browserstack_key, "key")
            self.assertEqual(settings.build_id, "build")
            self.assertEqual(settings.session_id, "session")
            self.assertEqual(settings.output_dir, Path("custom-output"))

    def test_requires_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("BUILD_ID=build\nSESSION_ID=session\n", encoding="utf-8")

            with self.assertRaises(ConfigError):
                load_settings(env_file, environ={})

    def test_retry_mode_does_not_require_build_and_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("BROWSERSTACK_ID=user\nBROWSERSTACK_KEY=key\n", encoding="utf-8")

            settings = load_settings(env_file, environ={}, require_build_session=False)

            self.assertEqual(settings.build_id, "")
            self.assertEqual(settings.session_id, "")


if __name__ == "__main__":
    unittest.main()

