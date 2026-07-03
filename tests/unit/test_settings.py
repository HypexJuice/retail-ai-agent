from retail_agent.bootstrap.settings import DEFAULT_OPENAI_MODEL, Settings


def test_openai_model_defaults_to_mini() -> None:
    settings = Settings(_env_file=None)
    assert settings.openai_model == DEFAULT_OPENAI_MODEL


def test_openai_model_reads_from_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4.1")
    settings = Settings(_env_file=None)
    assert settings.openai_model == "gpt-4.1"
