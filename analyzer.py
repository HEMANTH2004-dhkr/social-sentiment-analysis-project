from pathlib import Path
import joblib, os
import re
from lime.lime_text import LimeTextExplainer
import numpy as np
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

ROOT = Path(__file__).resolve().parent
MODEL_PATH = ROOT / "models" / "sentiment_model.joblib"
SENTIMENTS = ["Positive", "Negative", "Neutral"]
ASPECT_PATTERNS = {
    "Battery": r"battery(?: life)?|charge",
    "Camera": r"camera|photos?|pictures?|videos?",
    "Screen": r"screen|display",
    "Price": r"price|cost|value",
    "Delivery": r"delivery|shipping|shipment",
    "Customer service": r"customer service|support|staff",
    "Quality": r"quality|build|durability|durable",
    "Performance": r"performance|speed|lag",
    "Design": r"design|appearance",
    "Sound": r"sound|audio|speakers?",
    "Comfort": r"comfort|comfortable|fit",
    "Food": r"food|taste|flavou?r",
    "App": r"\bapp\b|software|interface",
}
EMOTION_WORDS = {
    "Joy": {"happy", "love", "delighted", "glad", "excited", "enjoy", "pleased", "joyful"},
    "Anger": {"angry", "furious", "frustrated", "frustrating", "annoyed", "irritated", "outraged"},
    "Sadness": {"sad", "disappointed", "unhappy", "upset", "heartbroken", "miserable"},
    "Fear": {"afraid", "scared", "worried", "anxious", "nervous", "terrified"},
    "Disgust": {"disgusting", "gross", "revolting", "nasty", "repulsive"},
    "Surprise": {"surprised", "shocked", "astonished", "unexpected", "amazed"},
}

class SentimentAnalyzer:
    def __init__(self):
        self._vader = SentimentIntensityAnalyzer()
        self._model = None
        if MODEL_PATH.exists() and os.environ.get("MSKE_USE_TRAINED_MODEL", "0") == "1":
            try:
                self._model = joblib.load(MODEL_PATH)
            except Exception:
                self._model = None
        self.engine_name = "TF-IDF + Logistic Regression (demo-trained model)" if self._model else "VADER (fast lexicon baseline)"

    @staticmethod
    def _label_for_score(compound):
        return "Positive" if compound >= .05 else "Negative" if compound <= -.05 else "Neutral"

    @staticmethod
    def _emotions(text):
        tokens = re.findall(r"[a-z']+", text.lower())
        blocked = {"not", "no", "never", "hardly"}
        found = []
        for emotion, words in EMOTION_WORDS.items():
            evidence = [word for index, word in enumerate(tokens)
                        if word in words and (index == 0 or tokens[index - 1] not in blocked)]
            if evidence:
                found.append({"emotion": emotion, "count": len(evidence), "evidence": sorted(set(evidence))[:3]})
        return found

    def _aspects(self, text):
        clauses = re.split(r"(?<=[.!?;,])\s+|\s+\b(?:but|however|although|while)\b\s+", text, flags=re.IGNORECASE)
        aspects = []
        for name, pattern in ASPECT_PATTERNS.items():
            scores = [self._vader.polarity_scores(clause)["compound"] for clause in clauses
                      if re.search(rf"\b(?:{pattern})\b", clause, flags=re.IGNORECASE)]
            if scores:
                score = sum(scores) / len(scores)
                aspects.append({"aspect": name, "sentiment": self._label_for_score(score),
                                "compound_score": round(score, 4), "mentions": len(scores)})
        return aspects

    def analyze(self, text):
        vader = self._vader.polarity_scores(text)
        if self._model is not None:
            probabilities = self._model.predict_proba([text])[0]
            classes = list(self._model.classes_)
            pct = {name: 0.0 for name in ["Positive", "Negative", "Neutral"]}
            for label, prob in zip(classes, probabilities):
                if label in pct:
                    pct[label] = round(float(prob) * 100, 2)
            # Ensure display percentages sum to 100 despite rounding.
            total = sum(pct.values()) or 1
            pct = {k: round(v * 100 / total, 2) for k, v in pct.items()}
            label = max(pct, key=pct.get)
            method_note = "Percentages are model scores from a small demonstration training set; they are not guaranteed to be calibrated."
        else:
            compound = float(vader["compound"])
            label = "Positive" if compound >= .05 else "Negative" if compound <= -.05 else "Neutral"
            raw = {"Positive": max(0.0, vader["pos"]), "Negative": max(0.0, vader["neg"]), "Neutral": max(0.0, vader["neu"])}
            total = sum(raw.values()) or 1.0
            pct = {k: round(v / total * 100, 2) for k, v in raw.items()}
            method_note = "Percentages are normalized VADER lexical proportions, not calibrated probabilities."
        signals = [f"{k.lower()} lexical signal ({vader[key]:.2f})" for k,key in
                   [("Positive","pos"),("Negative","neg"),("Neutral","neu")] if vader[key] > 0]
        explanation = f"{label} sentiment. " + (", ".join(signals) if signals else "No strong sentiment words detected.") + " Context, sarcasm, and domain-specific meanings can still cause errors."
        return {"text": text, "sentiment": label, "percentages": pct,
                "compound_score": round(float(vader["compound"]),4),
                "engine": self.engine_name, "explanation": explanation, "note": method_note,
                "aspects": self._aspects(text), "emotions": self._emotions(text)}

    def _lime_probabilities(self, texts):
        return np.asarray([
            [self.analyze(text)["percentages"][sentiment] / 100 for sentiment in SENTIMENTS]
            for text in texts
        ])

    def explain(self, text):
        result = self.analyze(text)
        target = SENTIMENTS.index(result["sentiment"])
        scope = text[:4000]
        explanation = LimeTextExplainer(class_names=SENTIMENTS, random_state=13).explain_instance(
            scope, self._lime_probabilities, labels=(target,), num_features=8, num_samples=150
        )
        return {
            "sentiment": result["sentiment"],
            "features": [
                {"term": term, "weight": round(float(weight), 4),
                 "effect": "supports" if weight >= 0 else "opposes"}
                for term, weight in explanation.as_list(label=target)
            ],
            "scope_note": "LIME shows local word-level influence, not causal evidence."
            + (" Explanation covers only the first 4,000 characters." if len(text) > 4000 else ""),
        }
