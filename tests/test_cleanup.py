from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backup_curator.models import MonthSelection, Profile
from backup_curator.services.cleanup import execute_cleanup


def _touch_with_mtime(path: Path, timestamp: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(path.name, encoding="utf-8")
    os.utime(path, (timestamp, timestamp))


class CleanupTests(unittest.TestCase):
    def test_curate_monthly_keeps_three_files_per_month(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _touch_with_mtime(root / "01.nb3", 1735718400)  # 2025-01-01
            _touch_with_mtime(root / "10.nb3", 1736496000)  # 2025-01-10
            _touch_with_mtime(root / "20.nb3", 1737360000)  # 2025-01-20
            _touch_with_mtime(root / "31.nb3", 1738281600)  # 2025-01-31

            profile = Profile(
                name="test",
                mode="curate_monthly",
                root_path=str(root),
                recursive=False,
                patterns=["*.nb3"],
                month_selection=MonthSelection(kind="all"),
                keep_per_month=3,
            )
            result = execute_cleanup(profile, dry_run=True)

            self.assertEqual(result.deleted_count, 1)
            self.assertEqual(result.kept_count, 3)

    def test_delete_month_from_subfolders_removes_only_target_month(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            folder = root / "cliente-a"
            _touch_with_mtime(folder / "agosto.sql.gz", 1722470400)  # 2024-08-01
            _touch_with_mtime(folder / "septiembre.sql.gz", 1725148800)  # 2024-09-01

            profile = Profile(
                name="test-bigdata",
                mode="delete_month_from_subfolders",
                root_path=str(root),
                recursive=False,
                patterns=["*.sql.gz"],
                month_selection=MonthSelection(kind="explicit", value=8),
            )
            result = execute_cleanup(profile, dry_run=True)

            self.assertEqual(result.deleted_count, 1)
            self.assertEqual(result.kept_count, 1)


if __name__ == "__main__":
    unittest.main()
