import os, shutil, subprocess, tempfile
from pathlib import Path

import pytest

INSTALL = Path(__file__).resolve().parent.parent / "scripts" / "install.sh"


class TestInstallArgs:
    """Runs a copy of install.sh with a throwaway HOME, so a regression installs nothing real."""

    @pytest.fixture(autouse=True)
    def scratch(self, tmp_path):
        self.tmp = tmp_path

    def run_install(self, *args):
        tmp = Path(tempfile.mkdtemp(dir=self.tmp))  # fresh repo and HOME per call
        repo, self.home = tmp / "repo", tmp / "home"
        (repo / "scripts").mkdir(parents=True)
        self.home.mkdir()
        shutil.copy(INSTALL, repo / "scripts")
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": str(tmp)}
        return subprocess.run(["bash", str(repo / "scripts" / "install.sh"), *args],
                              capture_output=True, text=True, env=env, timeout=60)

    def test_help_prints_usage_and_changes_nothing(self):
        for flag in ("--help", "-h"):
            r = self.run_install(flag)
            assert r.returncode == 0, (flag, r.stderr)
            assert "usage:" in r.stdout, flag
            assert os.listdir(self.home) == [], flag

    def test_unknown_arguments_are_rejected_before_any_change(self):
        for args in (["--chek"], ["--check", "--force"], [""]):
            r = self.run_install(*args)
            assert r.returncode == 2, (args, r.stdout)
            assert "usage:" in r.stderr, args
            assert os.listdir(self.home) == [], args
