from unittest import mock

import pytest

import sync_workouts
from toneget import api


def test_auth_error_message_has_no_body():
    resp = mock.Mock(status_code=500, text="SECRET-TOKEN")
    resp.json.return_value = {"access_token": "SECRET-TOKEN"}
    with mock.patch("requests.post", return_value=resp):
        with pytest.raises(Exception) as exc:
            api.authenticate("a@example.com", "pw")
    assert "SECRET-TOKEN" not in str(exc.value)
    assert "500" in str(exc.value)


def test_trim_export_tolerates_null_sets():
    data = {"workouts": [{"id": "w1", "deletedAt": None, "workoutSetActivity": None},
                         {"id": "w2", "workoutSetActivity": [{"movementId": "m", "userId": "u"}]}]}
    out = sync_workouts.trim_export(data)
    assert out["workouts"][0] == {"id": "w1", "workoutSetActivity": None}
    assert out["workouts"][1]["workoutSetActivity"] == [{"movementId": "m"}]


def test_wrapper_keeps_public_functions():
    for name in ("main", "authenticate", "download_workouts", "trim_export",
                 "save_export", "print_summary", "is_custom_workout"):
        assert callable(getattr(sync_workouts, name)), name


def test_wrapper_env_credentials_skip_prompt(monkeypatch, tmp_path, capsys):
    """With env vars set, main() logs in without prompting and keeps the banner."""
    monkeypatch.setenv("TONAL_EMAIL", "a@example.com")
    monkeypatch.setenv("TONAL_PASSWORD", "pw")
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("prompted"))
    monkeypatch.setattr("sys.argv", ["sync_workouts.py"])
    seen = {}

    def fake_auth(email, password):
        seen["creds"] = (email, password)
        raise ValueError("Invalid email or password")

    monkeypatch.setattr(sync_workouts, "authenticate", fake_auth)
    with pytest.raises(SystemExit) as e:
        sync_workouts.main()
    assert e.value.code == 1
    assert seen["creds"] == ("a@example.com", "pw")
    out = capsys.readouterr().out
    assert "TONEGET v" in out and "Export your Tonal workout data" in out
    assert "pw" not in out.replace("password", "")
