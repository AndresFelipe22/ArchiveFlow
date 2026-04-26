from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backup_curator.models import MonthSelection, Profile
from backup_curator.pipeline import run_profile


def _touch(path: Path, timestamp: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(path.name, encoding="utf-8")
    os.utime(path, (timestamp, timestamp))


class PipelineTests(unittest.TestCase):
    def test_pipeline_creates_html_and_json_reports(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "backups"
            report_dir = Path(temp_dir) / "reports"
            _touch(root / "uno.nb3", 1735718400)
            _touch(root / "dos.nb3", 1736496000)
            _touch(root / "tres.nb3", 1737360000)
            _touch(root / "cuatro.nb3", 1738281600)

            profile = Profile(
                name="pipeline-test",
                mode="curate_monthly",
                root_path=str(root),
                recursive=False,
                patterns=["*.nb3"],
                month_selection=MonthSelection(kind="all"),
                keep_per_month=3,
                report_dir=str(report_dir),
            )

            result = run_profile(profile, dry_run=True)

            self.assertEqual(result.status, "success")
            self.assertTrue(Path(result.report_json_path).exists())
            self.assertTrue(Path(result.report_html_path).exists())


if __name__ == "__main__":
    unittest.main()
