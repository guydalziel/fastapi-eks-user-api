import re
import unittest
from pathlib import Path

import user_profile_service

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


class PackageTests(unittest.TestCase):
    def test_version_is_a_non_empty_string(self):
        self.assertIsInstance(user_profile_service.__version__, str)
        self.assertTrue(user_profile_service.__version__)

    def test_version_matches_pyproject(self):
        """Two copies of the version drift the moment one is bumped alone."""
        declared = re.search(
            r'^version\s*=\s*"([^"]+)"',
            PYPROJECT.read_text(),
            re.MULTILINE,
        )
        self.assertIsNotNone(declared, f"no project version found in {PYPROJECT}")
        self.assertEqual(user_profile_service.__version__, declared.group(1))


if __name__ == "__main__":
    unittest.main()
