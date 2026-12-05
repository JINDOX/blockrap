"""Runs the self-test that ships with the blockrap-bedrock-architect skill.

`selftest.py` checks the architect toolkit (NBT, block orientation maths, rotation, .mcstructure and pack export, the
pack validator, box merging, recipes, image tools). It needs numpy and Pillow, so the test is skipped when either is
missing. Set BLOCKRAP_REQUIRE_NUMPY=1 and BLOCKRAP_REQUIRE_PILLOW=1 to make that a failure (the CI job that installs
them does this). scipy is optional: the self-test skips only the floating-fragment check without it.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

SELFTEST = Path(__file__).resolve().parent.parent / "skills" / "blockrap-bedrock-architect" / "scripts" / "selftest.py"

try:
    import numpy  # noqa: F401
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False
try:
    import PIL  # noqa: F401
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False


class ArchitectSelfTest(unittest.TestCase):
    @unittest.skipUnless(HAS_NUMPY and HAS_PILLOW, "numpy or Pillow is not installed")
    def test_the_selftest_passes(self):
        done = subprocess.run([sys.executable, "-B", str(SELFTEST)], capture_output=True, text=True, timeout=300,
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        self.assertIn("ALL OK", done.stdout)

    def test_the_packages_are_installed_when_the_job_requires_them(self):
        if os.environ.get("BLOCKRAP_REQUIRE_NUMPY") == "1":
            self.assertTrue(HAS_NUMPY, "BLOCKRAP_REQUIRE_NUMPY=1 but numpy cannot be imported")
        if os.environ.get("BLOCKRAP_REQUIRE_PILLOW") == "1":
            self.assertTrue(HAS_PILLOW, "BLOCKRAP_REQUIRE_PILLOW=1 but Pillow cannot be imported")


if __name__ == "__main__":
    unittest.main()
