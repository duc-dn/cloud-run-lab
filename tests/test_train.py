"""Tests for the Iris training job."""

import json

from iris_training import train as training


def test_train_creates_model_and_metrics(tmp_path, monkeypatch):
    """Training should persist both expected artifacts."""
    monkeypatch.setattr(training, "ARTIFACT_DIR", tmp_path)
    monkeypatch.setattr(training, "MODEL_PATH", tmp_path / "iris_model.joblib")
    monkeypatch.setattr(training, "METRICS_PATH", tmp_path / "metrics.json")

    metrics = training.train()

    assert training.MODEL_PATH.is_file()
    assert training.METRICS_PATH.is_file()
    assert metrics["train_samples"] == 120
    assert metrics["test_samples"] == 30
    assert 0.0 <= metrics["accuracy"] <= 1.0
    assert (
        json.loads(training.METRICS_PATH.read_text())["accuracy"] == metrics["accuracy"]
    )
