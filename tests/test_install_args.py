import os, shutil, subprocess, tempfile, unittest
from pathlib import Path

INSTALL = Path(__file__).resolve().parent.parent / "scripts" / "install.sh"


class InstallArgs(unittest.TestCase):
    """Runs a copy of install.sh with a throwaway HOME, so a regression installs nothing real."""

    def run_install(self, *args):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo, self.home = Path(tmp.name) / "repo", Path(tmp.name) / "home"
        (repo / "scripts").mkdir(parents=True)
        self.home.mkdir()
        shutil.copy(INSTALL, repo / "scripts")
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": tmp.name}
        return subprocess.run(["bash", str(repo / "scripts" / "install.sh"), *args],
                              capture_output=True, text=True, env=env, timeout=60)

    def test_help_prints_usage_and_changes_nothing(self):
        for flag in ("--help", "-h"):
            with self.subTest(flag=flag):
                r = self.run_install(flag)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("usage:", r.stdout)
                self.assertEqual(os.listdir(self.home), [])

    def test_unknown_arguments_are_rejected_before_any_change(self):
        for args in (["--chek"], ["--check", "--force"], [""]):
            with self.subTest(args=args):
                r = self.run_install(*args)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn("usage:", r.stderr)
                self.assertEqual(os.listdir(self.home), [])


if __name__ == "__main__":
    unittest.main()
