import os

from reviewer.config import load_dotenv


def test_load_dotenv_parses_and_never_overrides(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(
        "# comment\n\nA_KEY=sk-123\nexport B_KEY='quoted value'\nC_KEY=\"x=y\"\nKEEP=from-file\n"
    )
    for k in ("A_KEY", "B_KEY", "C_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("KEEP", "from-env")
    load_dotenv(env)
    assert os.environ["A_KEY"] == "sk-123"
    assert os.environ["B_KEY"] == "quoted value"
    assert os.environ["C_KEY"] == "x=y"
    assert os.environ["KEEP"] == "from-env"


def test_missing_file_is_ignored(tmp_path):
    load_dotenv(tmp_path / "nope.env")
