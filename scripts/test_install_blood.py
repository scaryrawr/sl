"""Offline regression tests for the pinned Blood installer.

Run with: python3 -m unittest discover -s scripts -p 'test_install_blood.py'
"""

from pathlib import Path
import os
import subprocess
import tempfile
import unittest


INSTALLER = Path(__file__).with_name("install-blood.sh").resolve()


class InstallBloodTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="sl-blood-install-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.dest = self.root / "blood"
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"}

    def tool(self, name, text):
        script = self.bin / name
        script.write_text(f"#!/bin/sh\nset -eu\n{text}\n")
        script.chmod(0o755)

    def run_installer(self, destination=None):
        return subprocess.run(
            ["bash", str(INSTALLER), str(self.dest if destination is None else destination)],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def installed(self, version):
        self.dest.mkdir()
        binary = self.dest / "blood"
        binary.write_text(f"#!/bin/sh\nprintf 'blood {version} (test)\\n'\n")
        binary.chmod(0o755)
        store = self.dest / "std-store"
        store.mkdir()
        (store / "sysroot.k2").write_bytes(b"fixture")

    def test_existing_pinned_installation_needs_no_download(self):
        self.installed("0.0.19")
        self.tool("curl", "exit 99")
        result = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("already installed", result.stdout)

    def test_wrong_version_is_not_silently_accepted_or_overwritten(self):
        self.installed("0.0.18")
        before = (self.dest / "blood").read_bytes()
        result = self.run_installer()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Refusing to overwrite", result.stderr)
        self.assertEqual((self.dest / "blood").read_bytes(), before)

    def test_incomplete_installation_is_not_accepted(self):
        self.installed("0.0.19")
        (self.dest / "std-store/sysroot.k2").unlink()
        result = self.run_installer()
        self.assertNotEqual(result.returncode, 0)

    def test_unknown_platform_fails_before_download(self):
        self.tool("uname", "printf 'unsupported\\n'")
        result = self.run_installer()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported platform", result.stderr)
        self.assertFalse(self.dest.exists())

    def test_download_failure_has_time_limits_and_leaves_no_install(self):
        self.tool("uname", 'case "$1" in -s) echo Linux;; -m) echo aarch64;; esac')
        arguments = self.root / "curl-args"
        self.tool("curl", f'printf "%s\\n" "$@" > "{arguments}"; exit 22')
        result = self.run_installer()
        self.assertNotEqual(result.returncode, 0)
        argv = arguments.read_text().splitlines()
        self.assertIn("--max-time", argv)
        self.assertIn("--connect-timeout", argv)
        self.assertFalse(self.dest.exists())
        self.assertEqual(list(self.root.glob("blood.*")), [])

    def test_bad_checksum_is_rejected_before_extracting(self):
        self.tool("uname", 'case "$1" in -s) echo Linux;; -m) echo aarch64;; esac')
        self.tool("curl", 'while [ "$1" != "-o" ]; do shift; done; printf corrupt > "$2"')
        result = self.run_installer()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.dest.exists())
        self.assertEqual(list(self.root.glob("blood.*")), [])

    def test_trailing_slashes_reach_downloader_and_cleanup_staging(self):
        self.tool("uname", 'case "$1" in -s) echo Linux;; -m) echo aarch64;; esac')
        invoked = self.root / "download-attempted"
        self.tool("curl", f'touch "{invoked}"; exit 22')
        result = self.run_installer(f"{self.dest}///")
        self.assertEqual(result.returncode, 22, result.stderr)
        self.assertTrue(invoked.exists())
        self.assertFalse(self.dest.exists())
        self.assertEqual(list(self.root.glob("blood.*")), [])


if __name__ == "__main__":
    unittest.main()
