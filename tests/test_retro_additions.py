"""docs/retro/ADDITIONS.md carries the stale-main metric row for /retro."""
from pathlib import Path

ADDITIONS = Path(__file__).resolve().parent.parent / "docs" / "retro" / "ADDITIONS.md"


def test_additions_has_stale_main_row():
    text = ADDITIONS.read_text()
    assert "behind `origin/main`" in text
    assert "not on main" in text
    assert "target 0 per run" in text
    assert "baseline run #26 = 8" in text
