"""Compare available sentiment baselines on one reproducible stratified test split."""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from textblob import TextBlob
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from model_evaluation import SENTIMENT_LABELS, evaluate_predictions, majority_vote

DEFAULT_DATASET = ROOT / "examples" / "sample_reviews_labeled.csv"
OUTPUT = ROOT / "models" / "model_comparison.json"
ROBERTA_MODEL = "cardiffnlp/twitter-roberta-base-sentiment-latest"


def normalize_label(value):
    label = str(value).strip().lower()
    if label in {"positive", "pos"}:
        return "Positive"
    if label in {"negative", "neg"}:
        return "Negative"
    if label in {"neutral", "neu"}:
        return "Neutral"
    return None


def vader_predictions(texts):
    analyzer = SentimentIntensityAnalyzer()
    predictions = []
    for text in texts:
        compound = analyzer.polarity_scores(text)["compound"]
        predictions.append("Positive" if compound >= 0.05 else "Negative" if compound <= -0.05 else "Neutral")
    return predictions


def textblob_predictions(texts):
    predictions = []
    for text in texts:
        polarity = TextBlob(text).sentiment.polarity
        predictions.append("Positive" if polarity >= 0.1 else "Negative" if polarity <= -0.1 else "Neutral")
    return predictions


def roberta_predictions(texts):
    try:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
    except ImportError as exc:
        return None, f"Install the optional RoBERTa dependencies from requirements-roberta.txt ({exc.name})."

    try:
        tokenizer = AutoTokenizer.from_pretrained(ROBERTA_MODEL)
        model = AutoModelForSequenceClassification.from_pretrained(ROBERTA_MODEL)
    except OSError as exc:
        return None, f"Could not load {ROBERTA_MODEL}: {exc}"

    model.eval()
    predictions = []
    id_to_label = model.config.id2label
    fallback_labels = ["Negative", "Neutral", "Positive"]
    with torch.inference_mode():
        for start in range(0, len(texts), 16):
            batch = texts[start:start + 16]
            inputs = tokenizer(batch, return_tensors="pt", padding=True, truncation=True, max_length=512)
            scores = torch.softmax(model(**inputs).logits, dim=-1).argmax(dim=-1).tolist()
            for class_id in scores:
                raw_label = str(id_to_label.get(class_id, "")).lower()
                if "positive" in raw_label or raw_label == "pos":
                    label = "Positive"
                elif "negative" in raw_label or raw_label == "neg":
                    label = "Negative"
                elif "neutral" in raw_label or raw_label == "neu":
                    label = "Neutral"
                elif raw_label.startswith("label_") and len(fallback_labels) == len(id_to_label):
                    label = fallback_labels[class_id]
                else:
                    raise ValueError(f"Unsupported RoBERTa sentiment label: {raw_label}")
                predictions.append(label)
    return predictions, None


def load_evaluation_data(path):
    if path.suffix.lower() != ".csv":
        raise ValueError("The evaluation dataset must be a labeled CSV.")
    df = pd.read_csv(path)
    columns = {str(column).strip().lower(): column for column in df.columns}
    text_column = columns.get("review") or columns.get("text")
    label_column = columns.get("sentiment") or columns.get("label")
    if text_column is None or label_column is None:
        raise ValueError("CSV must contain a review/text column and a sentiment/label column.")
    df = df.dropna(subset=[text_column, label_column]).copy()
    df["review_text"] = df[text_column].astype(str).str.strip()
    df["sentiment_label"] = df[label_column].map(normalize_label)
    df = df[(df["review_text"].str.len() > 0) & df["sentiment_label"].notna()]
    if df.empty or df["sentiment_label"].nunique() != len(SENTIMENT_LABELS):
        raise ValueError("Evaluation data must contain non-empty examples for all three sentiment labels.")
    if df["sentiment_label"].value_counts().min() < 2:
        raise ValueError("Each sentiment class needs at least two labeled examples for a stratified split.")
    return df


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--skip-roberta", action="store_true", help="Do not load or download the optional model.")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()

    df = load_evaluation_data(args.dataset)
    train_texts, test_texts, train_labels, test_labels = train_test_split(
        df["review_text"], df["sentiment_label"], test_size=0.24, random_state=42,
        stratify=df["sentiment_label"],
    )
    tfidf = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True, strip_accents="unicode")),
        ("classifier", LogisticRegression(max_iter=1500, class_weight="balanced", random_state=42)),
    ])
    tfidf.fit(train_texts, train_labels)
    test_texts = test_texts.tolist()
    test_labels = test_labels.tolist()

    predictions = {
        "VADER": vader_predictions(test_texts),
        "TextBlob": textblob_predictions(test_texts),
        "TF-IDF + Logistic Regression": tfidf.predict(test_texts).tolist(),
    }
    comparison = {
        name: {"status": "evaluated", "metrics": evaluate_predictions(test_labels, labels)}
        for name, labels in predictions.items()
    }

    rob_preds = None
    if args.skip_roberta:
        rob_reason = "Skipped by --skip-roberta."
    else:
        rob_preds, rob_reason = roberta_predictions(test_texts)
    if rob_preds is not None:
        predictions["CardiffNLP Twitter RoBERTa"] = rob_preds
        comparison["CardiffNLP Twitter RoBERTa"] = {
            "status": "evaluated", "metrics": evaluate_predictions(test_labels, rob_preds),
        }
        ensemble = [majority_vote([vader, textblob, roberta])
                    for vader, textblob, roberta in zip(
                        predictions["VADER"], predictions["TextBlob"], rob_preds
                    )]
        comparison["Three-model majority vote"] = {
            "status": "evaluated", "metrics": evaluate_predictions(test_labels, ensemble),
        }
    else:
        comparison["CardiffNLP Twitter RoBERTa"] = {"status": "unavailable", "reason": rob_reason}
        comparison["Three-model majority vote"] = {
            "status": "unavailable", "reason": "Requires available predictions from all three models.",
        }

    report = {
        "dataset": args.dataset.name,
        "total_rows": int(len(df)),
        "train_rows": int(len(train_texts)),
        "test_rows": int(len(test_texts)),
        "random_state": 42,
        "labels": SENTIMENT_LABELS,
        "models": comparison,
        "warning": "The included hand-written dataset is small and not representative. Metrics are diagnostic, not a production accuracy claim.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        name: model.get("metrics", model.get("reason"))
        for name, model in comparison.items()
    }, indent=2))
    print(f"\nSaved model comparison: {args.output}")


if __name__ == "__main__":
    main()
