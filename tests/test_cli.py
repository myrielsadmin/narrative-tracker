import pytest

from nt.cli import main


def test_collect_refuses_unresolved_watchlist(tmp_path, capsys):
    wl = tmp_path / "w.yaml"
    wl.write_text("stocks:\n  - name: 보로노이\n", encoding="utf-8")
    with pytest.raises(SystemExit) as ei:
        main(["--watchlist", str(wl), "--db", str(tmp_path / "x.db"), "collect", "--mode", "daily"])
    assert ei.value.code == 2
    assert "nt resolve" in capsys.readouterr().err


def test_backfill_requires_since(tmp_path):
    with pytest.raises(SystemExit):
        main(["collect", "--mode", "backfill"])
