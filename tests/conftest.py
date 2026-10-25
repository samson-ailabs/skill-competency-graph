from pathlib import Path

import pytest


@pytest.fixture
def dataset_path() -> Path:
    return Path(__file__).parents[1] / "data" / "skillsfuture_dataset.json"
