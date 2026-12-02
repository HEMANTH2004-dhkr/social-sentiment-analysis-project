import io, json, os, re
from collections import Counter
import pandas as pd

TEXT_CANDIDATES = ["review","text","content","comment","feedback","sentence","message","body"]
LABEL_CANDIDATES = ["sentiment","label","polarity","class","target"]
MAX_ROWS = 100000
MAX_REVIEW_LENGTH = 20000

def choose(columns, candidates):
    by_lower = {str(c).strip().lower(): c for c in columns}
    return next((by_lower[x] for x in candidates if x in by_lower), None)

def read_upload(upload):
    name=(upload.filename or "").lower(); data=upload.read()
    if not data: raise ValueError("The uploaded file is empty.")
    try:
        if name.endswith(".csv"): return pd.read_csv(io.BytesIO(data))
        if name.endswith((".xlsx",".xls")): return pd.read_excel(io.BytesIO(data))
        if name.endswith(".json"):
            obj=json.loads(data.decode("utf-8-sig"))
            if isinstance(obj,list): return pd.DataFrame(obj)
            if isinstance(obj,dict):
                for key in ("data","reviews","records","items"):
                    if isinstance(obj.get(key),list): return pd.DataFrame(obj[key])
                return pd.DataFrame(obj)
            raise ValueError("JSON must contain a list of review objects or an object.")
    except ValueError: raise
    except Exception as e: raise ValueError(f"Could not read file: {e}") from e
    raise ValueError("Unsupported format. Upload CSV, XLSX, XLS, or JSON.")

def normalize_label(v):
    s=str(v).strip().lower()
    if s in {"positive","pos","1","4","5"}: return "Positive"
    if s in {"negative","neg","-1","0","1 star"}: return "Negative"
    if s in {"neutral","neu","2","3"}: return "Neutral"
    return None

def frequent_terms(texts, limit=12):
    stop=set("the a an and or but is are was were be been to of in on for with at by this that it i we they you he she my our your as from so not very really have has had do does did product review item service".split())
    counts=Counter()
    for t in texts:
        counts.update(w for w in re.findall(r"[a-zA-Z][a-zA-Z'-]{2,}",str(t).lower()) if w not in stop)
    return [{"term":w,"count":n} for w,n in counts.most_common(limit)]

def analyze_dataset(upload, analyzer):
    df=read_upload(upload)
    if df.empty: raise ValueError("The dataset has no rows.")
    if len(df)>MAX_ROWS: raise ValueError(f"Maximum upload size is {MAX_ROWS:,} rows; split the file.")
    rows_received=len(df)
    text_col=choose(df.columns,TEXT_CANDIDATES)
    if text_col is None:
        cols=[c for c in df.columns if df[c].dtype==object]
        if len(cols)==1: text_col=cols[0]
        else: raise ValueError("Cannot identify text column. Use review, text, content, comment, feedback, sentence, message, or body.")
    label_col=choose(df.columns,LABEL_CANDIDATES)
    rows_skipped_missing=int(df[text_col].isna().sum())
    df=df[df[text_col].notna()].copy()
    df[text_col]=df[text_col].astype("string").str.strip()
    rows_skipped_empty=int(df[text_col].eq("").sum())
    df=df[df[text_col].str.len()>0]
    if df.empty: raise ValueError("No non-empty review text found.")
    long_reviews=int(df[text_col].str.len().gt(MAX_REVIEW_LENGTH).sum())
    if long_reviews:
        raise ValueError(f"{long_reviews} review(s) exceed the {MAX_REVIEW_LENGTH:,}-character limit.")
    df["_normalized_text"]=df[text_col].str.casefold().str.replace(r"\s+"," ",regex=True)
    duplicate_reviews=int(df["_normalized_text"].duplicated().sum())
    unique_df=df.drop_duplicates(subset=["_normalized_text"],keep="first")
    analysis_by_text={
        normalized:analyzer.analyze(str(text))
        for normalized,text in unique_df[["_normalized_text",text_col]].itertuples(index=False,name=None)
    }
    analyses=[analysis_by_text[normalized] for normalized in df["_normalized_text"]]
    existing=[normalize_label(value) if label_col is not None else None for value in df[label_col]] if label_col is not None else [None]*len(df)
    predictions=[result["sentiment"] for result in analyses]
    df["predicted_sentiment"]=predictions
    total=len(predictions); counts=Counter(predictions)
    summary={k:{"count":counts.get(k,0),"percentage":round(counts.get(k,0)*100/total,2)} for k in ["Positive","Negative","Neutral"]}
    reviews=[]
    emotion_counts=Counter()
    aspect_counts={}
    for i,((_,row),r) in enumerate(zip(df.iterrows(),analyses)):
        item={"row":i+1,"review":str(row[text_col]),"sentiment":r["sentiment"],"percentages":r["percentages"],"compound_score":r["compound_score"],"explanation":r["explanation"],"aspects":r["aspects"],"emotions":r["emotions"]}
        emotion_counts.update({emotion["emotion"] for emotion in r["emotions"]})
        for aspect in r["aspects"]:
            stats=aspect_counts.setdefault(aspect["aspect"],{"count":0,"sentiments":Counter()})
            stats["count"]+=1
            stats["sentiments"][aspect["sentiment"]]+=1
        if label_col is not None: item["existing_label"]=normalize_label(row[label_col]) or str(row[label_col])
        reviews.append(item)
    emotion_summary=[{"emotion":emotion,"count":count,"percentage":round(count*100/total,2)}
                     for emotion,count in emotion_counts.most_common()]
    aspect_summary=[{"aspect":aspect,"count":stats["count"],"sentiments":dict(stats["sentiments"])}
                    for aspect,stats in sorted(aspect_counts.items(),key=lambda item:item[1]["count"],reverse=True)]
    themes={k:frequent_terms(df.loc[df["predicted_sentiment"]==k,text_col].tolist()) for k in ["Positive","Negative","Neutral"]}
    trending_topics=frequent_terms(df[text_col].tolist(),limit=10)
    positive_keywords=themes["Positive"][:8]
    negative_keywords=themes["Negative"][:8]
    comparison=None
    if label_col is not None:
        valid=[(a,p) for a,p in zip(existing,predictions) if a is not None]
        if valid:
            comparison={"label_column":str(label_col),"compared_rows":len(valid),
                        "agreement_percentage":round(sum(a==p for a,p in valid)*100/len(valid),2),
                        "warning":"Agreement is not automatically a valid accuracy estimate; labels must be verified ground truth."}
    try:
        alert_threshold=float(os.environ.get("MSKE_NEGATIVE_ALERT_THRESHOLD","25"))
    except ValueError as exc:
        raise ValueError("MSKE_NEGATIVE_ALERT_THRESHOLD must be a number from 0 to 100.") from exc
    if not 0 <= alert_threshold <= 100:
        raise ValueError("MSKE_NEGATIVE_ALERT_THRESHOLD must be a number from 0 to 100.")
    negative_percentage=summary["Negative"]["percentage"]
    most_common_aspect=aspect_summary[0]["aspect"] if aspect_summary else None
    customer_summary=(
        f"{total} reviews: {summary['Positive']['percentage']:.2f}% positive, "
        f"{negative_percentage:.2f}% negative, and {summary['Neutral']['percentage']:.2f}% neutral."
    )
    if most_common_aspect:
        customer_summary+=f" Most discussed aspect: {most_common_aspect}."
    negative_alert={
        "triggered":negative_percentage>=alert_threshold,
        "threshold_percentage":alert_threshold,
        "message":f"Negative sentiment is {negative_percentage:.2f}% (alert threshold: {alert_threshold:.2f}%).",
    }
    return {"filename":upload.filename,"rows_received":rows_received,"rows_analyzed":total,
            "unique_reviews":len(unique_df),"duplicate_reviews":duplicate_reviews,
            "rows_skipped_missing":rows_skipped_missing,"rows_skipped_empty":rows_skipped_empty,
            "text_column":str(text_col),
            "label_column":str(label_col) if label_col is not None else None,"engine":analyzer.engine_name,
            "summary":summary,"emotion_summary":emotion_summary,"aspect_summary":aspect_summary,
            "trending_topics":trending_topics,
            "keywords":{"positive":positive_keywords,"negative":negative_keywords},
            "negative_alert":negative_alert,"customer_summary":customer_summary,
            "themes":themes,"label_comparison":comparison,"reviews":reviews,
            "notes":["Predictions may not match a reviewer's true intent.","Per-review percentages are normalized lexical proportions, not calibrated probabilities.","Aspect extraction uses a built-in vocabulary and may miss domain-specific terms.","Emotion labels are lexicon-based and are not calibrated probabilities.","Exact duplicate reviews are retained in totals but analyzed once per normalized text.","Frequent terms are not validated topic labels."]}
