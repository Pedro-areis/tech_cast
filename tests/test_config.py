from techcast.config import Settings


def test_settings_read_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    settings = Settings(_env_file=None)
    assert settings.database_url == "sqlite://"
    assert settings.log_level == "DEBUG"


def test_news_settings_have_defaults_and_read_environment(monkeypatch):
    assert Settings(_env_file=None).news_summary_max_chars == 500
    monkeypatch.setenv("NEWS_FEEDS_FILE", "/etc/techcast/feeds.toml")
    monkeypatch.setenv("NEWS_SUMMARY_MAX_CHARS", "300")
    settings = Settings(_env_file=None)
    assert settings.news_feeds_file == "/etc/techcast/feeds.toml"
    assert settings.news_summary_max_chars == 300
