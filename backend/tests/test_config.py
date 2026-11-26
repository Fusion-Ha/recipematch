from recipematch.config import DEFAULT_DATABASE_URL, REPO_ROOT, load_settings


def test_environment_variable_is_used(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@db:5432/example")
    assert load_settings(tmp_path / "absent.env").database_url.endswith("@db:5432/example")


def test_env_file_is_used_when_variable_is_not_set(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\n\nDATABASE_URL=postgresql://from:file@host:5432/db\n")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert load_settings(env_file).database_url == "postgresql://from:file@host:5432/db"


def test_environment_variable_wins_over_env_file(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DATABASE_URL=postgresql://from:file@host:5432/db\n")
    monkeypatch.setenv("DATABASE_URL", "postgresql://from:env@host:5432/db")
    assert load_settings(env_file).database_url == "postgresql://from:env@host:5432/db"


def test_default_is_used_without_variable_or_file(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert load_settings(tmp_path / "absent.env").database_url == DEFAULT_DATABASE_URL


def test_data_folders_are_inside_the_repository():
    settings = load_settings()
    assert settings.raw_dir == REPO_ROOT / "data" / "raw"
    assert settings.lexicon_dir == REPO_ROOT / "data" / "lexicon"
