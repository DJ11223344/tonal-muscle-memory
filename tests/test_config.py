from pathlib import Path

import pytest

from toneget import config

REPO_ROOT = Path(__file__).resolve().parents[1]


def _no_prompt(*_a, **_k):
    raise AssertionError("must not prompt")


def test_credentials_from_env(monkeypatch):
    monkeypatch.setenv("TONAL_EMAIL", "a@example.com")
    monkeypatch.setenv("TONAL_PASSWORD", "pw")
    monkeypatch.setattr("builtins.input", _no_prompt)
    monkeypatch.setattr("getpass.getpass", _no_prompt)
    assert config.get_credentials(interactive=True) == ("a@example.com", "pw")


def test_credentials_missing_noninteractive_raises(monkeypatch):
    monkeypatch.setattr("builtins.input", _no_prompt)
    with pytest.raises(config.MissingCredentialsError):
        config.get_credentials(interactive=False)


def test_credentials_missing_interactive_prompts(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt="": " b@example.com ")
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "secret")
    assert config.get_credentials(interactive=True) == ("b@example.com", "secret")


def test_credentials_interactive_empty_email_raises(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt="": "  ")
    with pytest.raises(config.MissingCredentialsError, match="Email is required"):
        config.get_credentials(interactive=True)


def test_load_env_file_sets_missing_vars(monkeypatch, tmp_path):
    f = tmp_path / ".env"
    f.write_text('# comment\n\nTONAL_EMAIL = a@example.com\nTONAL_PASSWORD="p=w #1"\nexport TONEGET_PORT=9001\n',
                 encoding="utf-8")
    assert config.load_env_file(f) == {"TONAL_EMAIL", "TONAL_PASSWORD", "TONEGET_PORT"}
    assert config.get_credentials(interactive=False) == ("a@example.com", "p=w #1")
    assert config.web_port() == 9001


def test_load_env_file_does_not_override(monkeypatch, tmp_path):
    monkeypatch.setenv("TONAL_EMAIL", "real@example.com")
    f = tmp_path / ".env"
    f.write_text("TONAL_EMAIL=file@example.com\n", encoding="utf-8")
    assert config.load_env_file(f) == set()
    import os
    assert os.environ["TONAL_EMAIL"] == "real@example.com"


def test_load_env_file_missing_is_ok(tmp_path):
    assert config.load_env_file(tmp_path / "nope.env") == set()


def test_load_env_file_default_uses_env_file(monkeypatch, tmp_path):
    f = tmp_path / "custom.env"
    f.write_text("TONAL_EMAIL=x@example.com\n", encoding="utf-8")
    monkeypatch.setattr(config, "ENV_FILE", f)
    assert config.load_env_file() == {"TONAL_EMAIL"}


def test_env_file_is_gitignored_repo_dotenv():
    import subprocess
    assert config.REPO_ROOT / ".env" == REPO_ROOT / ".env"
    r = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=REPO_ROOT)
    assert r.returncode == 0, ".env must be gitignored"


def test_db_path_default():
    assert config.db_path() == REPO_ROOT / "toneget.db"


def test_db_path_env(monkeypatch, tmp_path):
    monkeypatch.setenv("TONEGET_DB", str(tmp_path / "x.db"))
    assert config.db_path() == tmp_path / "x.db"


def test_web_port_default():
    assert config.web_port() == 8081


def test_web_port_env(monkeypatch):
    monkeypatch.setenv("TONEGET_PORT", "9000")
    assert config.web_port() == 9000


@pytest.mark.parametrize("value", ["0", "70000", "abc"])
def test_web_port_invalid(monkeypatch, value):
    monkeypatch.setenv("TONEGET_PORT", value)
    with pytest.raises(ValueError):
        config.web_port()
