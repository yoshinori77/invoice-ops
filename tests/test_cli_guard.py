from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

import invoice_ops.cli as cli
from invoice_ops.cli import _previous_month, _write_token_file, main


class CliGuardTest(unittest.TestCase):
    def test_create_draft_blocks_without_execute_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "projects.json"
            evidence = root / "evidence"
            config.write_text(
                json.dumps(
                    {
                        "defaults": {"evidence_dir": str(evidence)},
                        "projects": {"p": {"freee": {}}},
                        "slack_workspaces": {},
                    }
                ),
                encoding="utf-8",
            )
            out_dir = evidence / "p" / "2026-05"
            out_dir.mkdir(parents=True)
            (out_dir / "freee_draft_payload.json").write_text("{}", encoding="utf-8")

            code = main(["--config", str(config), "freee", "create-draft", "--project", "p", "--month", "2026-05"])
            self.assertEqual(code, 3)

    def test_token_file_refuses_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path.cwd()
            try:
                os.chdir(tmp)
                with self.assertRaises(RuntimeError):
                    _write_token_file(Path(tmp) / "token.json", {"access_token": "x"})
            finally:
                os.chdir(cwd)

    def test_token_file_refuses_repo_root_even_from_other_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path.cwd()
            try:
                os.chdir(tmp)
                repo_token = Path(cli.__file__).resolve().parents[2] / "token.json"
                with self.assertRaises(RuntimeError):
                    _write_token_file(repo_token, {"access_token": "x"})
            finally:
                os.chdir(cwd)

    def test_previous_month_resolves_year_boundary(self) -> None:
        from datetime import date

        self.assertEqual(_previous_month(date(2027, 1, 2)), "2026-12")

    def test_launchd_script_requires_explicit_write_guard(self) -> None:
        script = Path(__file__).resolve().parents[1] / "tools" / "run-monthly-launchd.sh"
        text = script.read_text(encoding="utf-8")
        self.assertIn('CREATE_DRAFT="${INVOICE_OPS_CREATE_DRAFT:-0}"', text)
        self.assertIn('INVOICE_OPS_ALLOW_FREEE_WRITE:-0', text)
        self.assertNotIn('INVOICE_OPS_ALLOW_FREEE_WRITE:-1', text)


if __name__ == "__main__":
    unittest.main()
