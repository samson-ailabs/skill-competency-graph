from pathlib import Path

import pytest

from skillgraph.config import Settings


def test_empty_api_keys_count_as_unset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "NEO4J_URI=bolt://unused\nNEO4J_PASSWORD=unused\nANTHROPIC_API_KEY=\nTYPESAFE_API_KEY=\n"
    )

    settings = Settings(_env_file=env_file)

    assert settings.anthropic_api_key is None
    assert settings.typesafe_api_key is None
