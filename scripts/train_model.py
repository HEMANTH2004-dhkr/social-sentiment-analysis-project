"""Train a lightweight text classifier on the included labeled sample and report held-out metrics."""
from pathlib import Path
import json
import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "sample_reviews_labeled.csv"
MODEL_DIR = ROOT / "models"
MODEL_DIR.mkdir(exist_ok=True)

def main():
    df = pd.read_csv(DATA).dropna(subset=["review", "sentiment"])
    df["review"] = df["review"].astype(str).str.strip()
    df["sentiment"] = df["sentiment"].astype(str).str.strip().str.title()
    df = df[df["review"].str.len() > 0]
    if df["sentiment"].nunique() < 2:
        raise SystemExit("Need at least two sentiment classes in the dataset.")
    x_train, x_test, y_train, y_test = train_test_split(
        df["review"], df["sentiment"], test_size=0.24, random_state=42, stratify=df["sentiment"]
    )
    model = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1,2), min_df=1, sublinear_tf=True, strip_accents="unicode")),
        ("classifier", LogisticRegression(max_iter=1500, class_weight="balanced", random_state=42))
    ])
    model.fit(x_train, y_train)
    pred = model.predict(x_test)
    report = {
        "dataset": str(DATA.relative_to(ROOT)),
        "total_rows": int(len(df)),
        "train_rows": int(len(x_train)),
        "test_rows": int(len(x_test)),
        "accuracy_percent": round(accuracy_score(y_test, pred)*100, 2),
        "macro_f1_percent": round(f1_score(y_test, pred, average="macro")*100, 2),
        "classification_report": classification_report(y_test, pred, output_dict=True, zero_division=0),
        "confusion_matrix_labels": list(model.classes_),
        "confusion_matrix": confusion_matrix(y_test, pred, labels=model.classes_).tolist(),
        "warning": "This is a small hand-curated demonstration dataset. Its held-out scores are not representative of real-world performance."
    }
    joblib.dump(model, MODEL_DIR / "sentiment_model.joblib")
    (MODEL_DIR / "evaluation_metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "classification_report"}, indent=2))
    print("\\nPer-class metrics:")
    print(classification_report(y_test, pred, zero_division=0))
    print(f"\\nSaved model: {MODEL_DIR / 'sentiment_model.joblib'}")
    print(f"Saved metrics: {MODEL_DIR / 'evaluation_metrics.json'}")
if __name__ == "__main__":
    main()
