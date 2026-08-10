import ast
import unittest
from pathlib import Path

PYTHON_ROOT = Path(__file__).resolve().parent.parent
MINIMUM_VERSION = (3, 10)
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "dist", "build"}


def _source_files():
    for path in sorted(PYTHON_ROOT.rglob("*.py")):
        if SKIP_DIRS.isdisjoint(part for part in path.parts):
            yield path


class Python310CompatibilityTests(unittest.TestCase):
    """pyproject declares requires-python = ">=3.10".

    CI runs a matrix, but this parses every file against the floor directly, so
    a newer-syntax accident fails immediately rather than only on the oldest
    interpreter in the matrix.
    """

    def test_sources_parse_against_the_declared_floor(self):
        files = list(_source_files())
        self.assertTrue(files, "found no Python sources to check")

        for path in files:
            with self.subTest(path=str(path.relative_to(PYTHON_ROOT))):
                try:
                    ast.parse(
                        path.read_text(),
                        filename=str(path),
                        feature_version=MINIMUM_VERSION,
                    )
                except SyntaxError as exc:
                    self.fail(
                        f"{path.relative_to(PYTHON_ROOT)} is not valid on Python "
                        f"{MINIMUM_VERSION[0]}.{MINIMUM_VERSION[1]}: {exc}"
                    )


if __name__ == "__main__":
    unittest.main()
