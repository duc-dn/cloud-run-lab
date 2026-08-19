"""Train and persist a minimal Iris classification model."""

import json
from pathlib import Path

import joblib
from sklearn.datasets import load_iris
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_DIR = PROJECT_ROOT / "artifacts"
MODEL_PATH = ARTIFACT_DIR / "iris_model.joblib"
METRICS_PATH = ARTIFACT_DIR / "metrics.json"


def train() -> dict:
    """Train the model, save its artifact and return evaluation metrics."""
    iris = load_iris()
    x_train, x_test, y_train, y_test = train_test_split(
        iris.data,
        iris.target,
        test_size=0.2,
        random_state=42,
        stratify=iris.target,
    )

    model = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("classifier", LogisticRegression(max_iter=500, random_state=42)),
        ]
    )
    model.fit(x_train, y_train)
    predictions = model.predict(x_test)

    metrics = {
        "accuracy": float(accuracy_score(y_test, predictions)),
        "train_samples": len(x_train),
        "test_samples": len(x_test),
        "classification_report": classification_report(
            y_test, predictions, target_names=iris.target_names, output_dict=True
        ),
    }
    artifact = {
        "model": model,
        "feature_names": [
            "sepal_length",
            "sepal_width",
            "petal_length",
            "petal_width",
        ],
        "target_names": iris.target_names.tolist(),
    }

    ARTIFACT_DIR.mkdir(exist_ok=True)
    joblib.dump(artifact, MODEL_PATH)
    METRICS_PATH.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    result = train()
    print(f"Model saved to {MODEL_PATH}")
    print(f"Test accuracy: {result['accuracy']:.3f}")
