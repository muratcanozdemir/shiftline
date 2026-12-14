import io

import pytest

from shiftline.cli import main


def test_generated_events_run_cleanly(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["generate", "--couriers", "3", "--seed", "7"]) == 0
    events = capsys.readouterr().out
    monkeypatch.setattr("sys.stdin", io.StringIO(events))
    assert main(["run"]) == 0
    result = capsys.readouterr()
    assert result.out.count("\n") > 10
    assert result.err == ""


def test_invalid_line_sets_exit_code(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("nonsense\n"))
    assert main(["summary"]) == 1
    assert "line 1" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["-1", "nan", "inf", "soon"])
def test_bad_lateness_is_a_usage_error(value: str) -> None:
    with pytest.raises(SystemExit) as error:
        main(["run", f"--lateness={value}"])
    assert error.value.code == 2


def test_summary_counts_are_numbers(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    line = (
        '{"event":"place","actor_id":"u","order_id":"o","restaurant_id":"r",'
        '"at":"2030-01-01T00:00:00+00:00"}'
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(line))
    assert main(["summary"]) == 0
    out = capsys.readouterr().out
    assert "u orders=1 cancelled=0 sent_back=0" in out
