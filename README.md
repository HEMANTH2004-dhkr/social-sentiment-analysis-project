# MSKE-CAF Integrated Sentiment System

Includes:
1. Single-text analysis with VADER sentiment, aspect signals, emotion indicators, and LIME word-level explanations.
2. CSV/Excel/JSON review collection analysis with sentiment, emotion, and aspect charts, row-level explanations, frequent terms, optional existing-label agreement, and CSV export.
3. Optional MySQL persistence with filtered history, per-review deletion, and a dashboard of saved sentiment history.
4. Chrome extension: select text, click the nearby action, then open the extension popup and analyze using the same local API.
5. Model comparison evaluator for VADER, TextBlob, TF-IDF + Logistic Regression, and optional CardiffNLP Twitter RoBERTa.

## Important scope note
Your guidance describes MSKE-CAF as RoBERTa + external symbolic knowledge (ConceptNet/SenticNet) + cross-attention. This deliverable prioritizes fast startup and low prediction latency using VADER, a lexicon/rule-based baseline. It is **not a complete trained MSKE-CAF reproduction** and does not claim the guidance's reported 96.8% accuracy. Default per-class percentages are normalized lexical proportions, **not calibrated probabilities**. Aspect detection uses a built-in vocabulary, emotion signals use a small lexicon, and LIME explanations show local word influence rather than causal evidence. These features may miss domain-specific language. The included 75-example hand-written dataset is a UI/demo fixture, not a representative benchmark. Its 18-row held-out results vary substantially by model and split design; evaluate on a larger, domain-representative labeled dataset before drawing accuracy conclusions or selecting a production model. The default predictor remains VADER; evaluation alone does not switch the application's prediction engine.

## Windows setup
Requirements: Windows 10/11, Python 3.11 recommended (3.10+ supported), Chrome/Chromium for extension.

1. Extract the ZIP.
2. Open the extracted project folder in VS Code.
3. Open Terminal → New Terminal. The terminal must be in the folder containing `app.py`.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, run this once in the same terminal and then activate again:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```
If `py -3.11` is unavailable, install Python 3.11 from https://www.python.org/downloads/windows/ and tick **Add python.exe to PATH**.

Optionally copy `.env.example` to `.env` and edit the settings there. The app loads `.env` on startup; environment variables already present in the terminal take precedence. Keep `.env` private and never commit real passwords.

## Start app and API
With `.venv` activated, run:
```powershell
python app.py
```

### Compare sentiment models

The separate benchmark compares VADER, TextBlob, and a TF-IDF + Logistic Regression model on one reproducible stratified split. It writes `models/model_comparison.json`, which the Dashboard tab displays with accuracy, macro precision/recall/F1, confusion matrices, and per-class classification reports:

```powershell
python scripts/evaluate_models.py --skip-roberta
```

To include the selected CardiffNLP Twitter RoBERTa checkpoint (first run downloads model weights and requires a compatible PyTorch installation):

```powershell
pip install -r requirements-roberta.txt
python scripts/evaluate_models.py
```

The optional model can be unavailable offline; the report records this without changing the app's default VADER engine. The included dataset has only 18 held-out rows in this benchmark, so its score estimates are highly uncertain and are not production accuracy claims.
Keep this terminal open. Open http://127.0.0.1:5000 in Chrome. `/health` should respond with JSON status `ok`.

## Optional MySQL history

The analysis pages work without MySQL, but results will not be saved and the Dashboard tab will explain that storage is not configured. To enable history, create a database once:

```powershell
mysql -u root -p -e "CREATE DATABASE sentiment_app CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
```

Set the connection settings in the same PowerShell terminal before starting the app:

```powershell
$env:MYSQL_HOST = "127.0.0.1"
$env:MYSQL_PORT = "3306"
$env:MYSQL_USER = "root"
$env:MYSQL_DATABASE = "sentiment_app"
$env:MYSQL_PASSWORD = Read-Host "MySQL password"
python app.py
```

The app creates the `sentiment_analyses` table on first use. Use MySQL 8.0+ for the dashboard's JSON aspect/emotion summaries. The Dashboard tab supports date, sentiment, emotion, and aspect filters; lists recent analysis records; and allows individual history records to be deleted. When MySQL settings are supplied but the connection fails, the API reports a persistence error rather than silently discarding results.

Run the optional live MySQL insert/retrieve/delete integration test after configuring the database:

```powershell
python -m pytest tests/test_mysql_integration.py -q
```

Without MySQL configuration, this integration test is skipped and analysis remains available without persistence. Mock-backed unit tests cover query construction and CRUD behavior; they do not prove compatibility with an actual MySQL server.

## Included sample dataset and optional model training

The sample dataset is at `examples/sample_reviews_labeled.csv` and is also downloadable from the Dataset analysis tab. It contains 75 manually written examples (25 per sentiment class) for testing the UI and training pipeline. It is too small to establish real-world accuracy.

To train and evaluate the lightweight classifier:

```powershell
python scripts/train_model.py
```

This writes `models/sentiment_model.joblib` and `models/evaluation_metrics.json`, including held-out accuracy, macro-F1, per-class precision/recall, and a confusion matrix. The current held-out result on the included sample is 44.44% accuracy and 41.11% macro-F1. That low result is reported honestly; it means the sample is inadequate for reliable model training.

To use the trained demo model in the app, set the environment variable in the same PowerShell terminal before starting:

```powershell
$env:MSKE_USE_TRAINED_MODEL = "1"
python app.py
```

For the fast VADER baseline, close the server and start it without that environment variable:

```powershell
Remove-Item Env:MSKE_USE_TRAINED_MODEL -ErrorAction SilentlyContinue
python app.py
```

## Single text
Use the Single text tab, paste a sentence/review, and click Analyze sentiment.

## Dataset analysis
1. Include a text column named `review`, `text`, `content`, `comment`, `feedback`, `sentence`, `message`, or `body`.
2. Open Dataset analysis and upload CSV, XLSX/XLS, or JSON.
3. Review sentiment, emotion, and aspect charts, frequent terms, and row-level predictions.
4. Review missing/empty rows and duplicate totals, the deterministic feedback summary, frequently discussed terms, and configurable negative-sentiment alert (`MSKE_NEGATIVE_ALERT_THRESHOLD`, default `25` percent).
5. Click Download results CSV for summary, insights, labels, sentiment scores, explanations, aspects, and emotion details. The page limits the rendered review table to 250 rows while CSV export includes all analyzed rows.
6. Use Explain on any rendered row to generate its LIME explanation.

Sample dataset: `examples/sample_reviews.csv`. Maximum 100,000 rows. If a known `sentiment`, `label`, `polarity`, `class`, or `target` column exists, the app may calculate agreement with recognized labels. This is not automatically a valid accuracy estimate; labels need to be trusted ground truth.

## Install Chrome extension
1. Start `python app.py` and leave it running.
2. In Chrome visit `chrome://extensions`.
3. Turn on Developer mode.
4. Click Load unpacked and choose the project's `extension` folder (not the project root).
5. Refresh the webpage you want to analyze.
6. Highlight text; click the small Analyze sentiment chip that appears.
7. Click the browser's Extensions puzzle-piece icon and open/pin **MSKE-CAF Sentiment Selection**.
8. The selected text should be in the popup. Click Analyze sentiment. You can also paste text manually.

Browser security prevents a webpage content script from automatically opening an extension popup, so the flow requires clicking the toolbar extension after selecting text. Chrome internal pages, Chrome Web Store and some PDF viewers do not allow extensions to inject content scripts.

## API
- `GET /health`
- `POST /api/analyze` JSON: `{"text":"I love it"}`
- `POST /api/explain` JSON: `{"text":"I love it"}`
- `POST /api/analyze-dataset` multipart upload field `file`
- `GET /api/dashboard` MySQL-backed filtered history summary, trends, aspects, and emotions
- `GET /api/history` filtered records (`limit` from 1 to 200)
- `DELETE /api/history/<id>` delete one saved analysis
- `GET /api/model-comparison` evaluation report (generate it with the evaluator script)

Dashboard filter query parameters: `start_date`, `end_date` (`YYYY-MM-DD`), `sentiment`, `emotion`, and `aspect`.

PowerShell API example (backend running):
```powershell
Invoke-RestMethod -Uri http://127.0.0.1:5000/api/analyze -Method Post -ContentType "application/json" -Body '{"text":"The service was excellent!"}'
```

## Tests
```powershell
python -m pytest -q
```

The default test configuration limits discovery to the root `tests` folder so the duplicate nested project copy is not collected as a second test package.

## Project structure
```text
MSKE-CAF-Integrated-Sentiment-System/
├── app.py
├── analyzer.py
├── dataset_analyzer.py
├── model_evaluation.py
├── storage.py
├── scripts/
│   ├── evaluate_models.py
│   └── train_model.py
├── requirements-roberta.txt
├── requirements.txt
├── pyproject.toml
├── README.md
├── templates/index.html
├── static/app.js
├── static/style.css
├── extension/ (Chrome MV3 extension)
├── examples/
│   ├── sample_reviews.csv
│   └── sample_reviews_labeled.csv
└── tests/
    ├── test_analyzer.py
    ├── test_features.py
    ├── test_model_evaluation.py
    ├── test_mysql_integration.py
    └── test_storage.py
```

## Architecture and analysis workflow

```mermaid
flowchart LR
  Browser[Browser dashboard] --> API[Flask API]
  Extension[Chrome extension] --> API
  API --> Analyzer[Sentiment analyzer]
  Analyzer --> Vader[VADER default]
  Analyzer --> Lexical[Aspect and emotion signals]
  Analyzer --> Lime[LIME explanations]
  API --> Dataset[CSV Excel JSON analysis]
  Dataset --> Export[CSV report]
  API --> Storage{MySQL configured?}
  Storage -->|Yes| DB[(MySQL history)]
  Storage -->|No| Optional[Analysis continues without persistence]
  API --> Eval[Model comparison report]
  Eval --> Models[VADER TextBlob TF-IDF optional RoBERTa]
```

```mermaid
flowchart TD
  Upload[Upload dataset] --> Validate[Validate format rows and review column]
  Validate --> Clean[Skip empty values and count normalized duplicates]
  Clean --> Predict[Analyze unique review text]
  Predict --> Enrich[Aggregate sentiment aspects emotions and terms]
  Enrich --> Alert[Compute feedback summary and negative alert]
  Alert --> Persist{MySQL available?}
  Persist -->|Yes| Save[Save review records]
  Persist -->|No| Return[Return analysis without saving]
  Save --> Return
  Return --> Dashboard[Charts filters history and CSV export]
```

## Troubleshooting
- `py` not recognized: install Python, enable PATH, restart VS Code.
- Missing module: activate `.venv` and run `pip install -r requirements.txt`.
- Port 5000 in use: stop the other process or update the port in `app.py`, `extension/popup.js`, and `extension/manifest.json`.
- Extension cannot connect: keep backend running and check `http://127.0.0.1:5000/health`.
- File column not recognized: rename the review column to `review` or `text`.
