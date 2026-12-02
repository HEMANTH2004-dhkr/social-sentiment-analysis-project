const $ = id => document.getElementById(id);
const tabs = [...document.querySelectorAll(".tab")];
const sentiments = ["Positive", "Negative", "Neutral"];

tabs.forEach(button => button.addEventListener("click", () => {
  tabs.forEach(tab => tab.classList.toggle("active", tab === button));
  ["single", "dataset", "dashboard", "about"].forEach(id =>
    $(id).classList.toggle("hidden", id !== button.dataset.tab));
  if (button.dataset.tab === "dashboard") loadDashboard();
}));

fetch("/health")
  .then(response => response.json())
  .then(data => $("health").textContent = data.engine)
  .catch(() => $("health").textContent = "API unavailable");

$("singleText").addEventListener("input", () =>
  $("charCount").textContent = `${$("singleText").value.length} / 20000`);

$("dashboardFilters").addEventListener("submit", event => {
  event.preventDefault();
  loadDashboard();
});
$("clearDashboardFilters").addEventListener("click", () => {
  $("dashboardFilters").reset();
  loadDashboard();
});

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[character]));
}

function error(element, message) {
  element.classList.remove("hidden");
  element.innerHTML = `<div class="error">${esc(message)}</div>`;
}

async function responseJson(response) {
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Request failed");
  return data;
}

function scoreCards(percentages) {
  return `<div class="scoregrid">${sentiments.map(name => {
    const percent = Math.max(0, Math.min(100, Number(percentages[name]) || 0));
    return `<div class="score">${name}<strong>${percent.toFixed(2)}%</strong>
      <div class="bar"><span style="width:${percent}%"></span></div></div>`;
  }).join("")}</div>`;
}

function csvCell(value) {
  let text = String(value ?? "");
  if (typeof value === "string" && /^\s*[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

function sentimentChart(summary) {
  return `<section class="sentiment-chart" aria-label="Sentiment distribution">
    <h3>Sentiment distribution</h3>${sentiments.map(name => {
      const item = summary[name] || {};
      const percent = Math.max(0, Math.min(100, Number(item.percentage) || 0));
      return `<div class="chart-row"><span class="chart-label">${name}</span>
        <div class="chart-track" role="progressbar" aria-label="${name} reviews"
          aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent}">
          <span class="chart-fill ${name.toLowerCase()}" style="width:${percent}%"></span>
        </div><span class="chart-value">${Number(item.count) || 0}
          <small>(${percent.toFixed(2)}%)</small></span></div>`;
    }).join("")}</section>`;
}

function emotionChart(items) {
  if (!items.length) return `<p class="muted">No supported emotion words were detected.</p>`;
  const maximum = Math.max(...items.map(item => Number(item.count) || 0), 1);
  return `<div class="signal-chart">${items.map(item => {
    const count = Number(item.count) || 0;
    return `<div class="signal-row"><span class="chart-label">${esc(item.emotion)}</span>
      <div class="chart-track"><span class="chart-fill emotion" style="width:${count / maximum * 100}%"></span></div>
      <span class="chart-value">${count}<small> (${Number(item.percentage || 0).toFixed(2)}%)</small></span></div>`;
  }).join("")}</div>`;
}

function aspectChart(items) {
  if (!items.length) return `<p class="muted">No known product or service aspects were detected.</p>`;
  return `<div class="aspect-list">${items.map(item => {
    const total = Number(item.count) || 0;
    const counts = item.sentiments || {
      Positive: item.positive, Negative: item.negative, Neutral: item.neutral
    };
    return `<div class="aspect-row"><span class="chart-label">${esc(item.aspect)}</span>
      <div class="aspect-stacks" aria-label="${esc(item.aspect)} sentiment counts">
        ${sentiments.map(name => {
          const count = Number(counts[name]) || 0;
          const width = total ? count / total * 100 : 0;
          return width ? `<span class="aspect-segment ${name.toLowerCase()}" style="width:${width}%"
            title="${name}: ${count}" aria-label="${name}: ${count}"></span>` : "";
        }).join("")}
      </div><span class="chart-value">${total} <small>reviews</small></span></div>`;
  }).join("")}<p class="muted">Stack colors show positive, negative, and neutral predictions.</p></div>`;
}

function comparisonMarkup(report) {
  if (!report.ready) return `<p class="muted">${esc(report.message)}</p>`;
  const evaluated = Object.entries(report.models || {});
  const rows = evaluated.map(([name, model]) => {
    if (model.status !== "evaluated") {
      return `<tr><th>${esc(name)}</th><td colspan="4">${esc(model.reason || "Not evaluated")}</td></tr>`;
    }
    const metrics = model.metrics;
    return `<tr><th>${esc(name)}</th><td>${metrics.accuracy_percent}%</td>
      <td>${metrics.macro_precision_percent}%</td><td>${metrics.macro_recall_percent}%</td>
      <td>${metrics.macro_f1_percent}%</td></tr>`;
  }).join("");
  const details = evaluated.filter(([, model]) => model.status === "evaluated").map(([name, model]) => {
    const metrics = model.metrics;
    const labels = metrics.confusion_matrix_labels || [];
    const matrix = metrics.confusion_matrix || [];
    const reportRows = labels.map(label => {
      const item = metrics.classification_report?.[label] || {};
      return `<tr><th>${esc(label)}</th><td>${Number(item.precision || 0).toFixed(3)}</td>
        <td>${Number(item.recall || 0).toFixed(3)}</td><td>${Number(item["f1-score"] || 0).toFixed(3)}</td>
        <td>${Number(item.support || 0)}</td></tr>`;
    }).join("");
    const matrixRows = matrix.map((row, index) => `<tr><th>${esc(labels[index])}</th>
      ${row.map(value => `<td>${Number(value) || 0}</td>`).join("")}</tr>`).join("");
    return `<details><summary>${esc(name)} · confusion matrix and classification report</summary>
      <div class="tablewrap"><table><caption>Confusion matrix · actual rows, predicted columns</caption>
        <thead><tr><th>Actual / predicted</th>${labels.map(label => `<th>${esc(label)}</th>`).join("")}</tr></thead>
        <tbody>${matrixRows}</tbody></table>
        <table><caption>Classification report</caption><thead><tr><th>Class</th><th>Precision</th>
          <th>Recall</th><th>F1</th><th>Support</th></tr></thead><tbody>${reportRows}</tbody></table></div>
      </details>`;
  }).join("");
  return `<p>Dataset: ${esc(report.dataset)} · ${Number(report.total_rows) || 0} rows ·
    ${Number(report.test_rows) || 0} held-out test rows</p>
    <div class="tablewrap"><table><thead><tr><th>Model</th><th>Accuracy</th>
      <th>Macro precision</th><th>Macro recall</th><th>Macro F1</th></tr></thead>
      <tbody>${rows}</tbody></table></div>${details}
    <p class="muted">${esc(report.warning || "")}</p>`;
}

function emotionTags(items) {
  return items.length
    ? items.map(item => `<span class="tag">${esc(item.emotion)}${item.evidence?.length ? `: ${item.evidence.map(esc).join(", ")}` : ""}</span>`).join(" ")
    : `<span class="muted">No supported emotion words detected.</span>`;
}

function aspectTags(items) {
  return items.length
    ? items.map(item => `<span class="tag">${esc(item.aspect)} · ${esc(item.sentiment)} (${Number(item.compound_score).toFixed(2)})</span>`).join(" ")
    : `<span class="muted">No known aspects detected.</span>`;
}

function limeMarkup(explanation) {
  if (!explanation?.features?.length) return `<p class="muted">LIME found no influential words for this text.</p>`;
  return `<p><b>Word influence for ${esc(explanation.sentiment)} result</b></p>
    <div class="lime-features">${explanation.features.map(item =>
    `<span class="lime-feature ${item.effect === "supports" ? "supports" : "opposes"}">
      ${esc(item.term)} <small>${esc(item.effect)} (${Number(item.weight).toFixed(3)})</small></span>`
  ).join("")}</div><p class="muted">${esc(explanation.scope_note)}</p>`;
}

function persistenceNote(persistence) {
  if (!persistence?.configured) return `<p class="muted">Not saved: configure MySQL to store analysis history.</p>`;
  return `<p class="muted">Saved ${Number(persistence.saved_records) || 0} record(s) to MySQL.</p>`;
}

$("analyzeBtn").addEventListener("click", async () => {
  const text = $("singleText").value.trim();
  if (!text) return error($("singleResult"), "Enter some text first.");
  const button = $("analyzeBtn");
  button.disabled = true;
  button.textContent = "Analyzing…";
  try {
    const response = await fetch("/api/analyze", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({text})
    });
    const data = await responseJson(response);
    $("singleResult").classList.remove("hidden");
    $("singleResult").innerHTML = `<div class="sentiment">${esc(data.sentiment)}</div>
      <p>${esc(data.explanation)}</p>${scoreCards(data.percentages)}
      <div class="insight-grid">
        <section><h3>Aspect-based sentiment</h3><div class="tag-list">${aspectTags(data.aspects || [])}</div></section>
        <section><h3>Emotion signals</h3><div class="tag-list">${emotionTags(data.emotions || [])}</div></section>
      </div>
      <section class="lime-panel"><h3>Explainable AI · LIME</h3>${limeMarkup(data.lime_explanation)}</section>
      <p class="muted">Compound score: ${Number(data.compound_score).toFixed(4)} · ${esc(data.engine)}</p>
      <p class="muted">${esc(data.note)}</p>${persistenceNote(data.persistence)}`;
  } catch (exception) {
    error($("singleResult"), exception.message);
  } finally {
    button.disabled = false;
    button.textContent = "Analyze sentiment";
  }
});

function bindReviewExplanations(reviews) {
  document.querySelectorAll(".explain-review").forEach(button => button.addEventListener("click", async () => {
    const index = Number(button.dataset.reviewIndex);
    const output = $(`lime-${index}`);
    button.disabled = true;
    output.textContent = "Generating LIME explanation…";
    try {
      const response = await fetch("/api/explain", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({text: reviews[index].review})
      });
      output.innerHTML = limeMarkup(await responseJson(response));
    } catch (exception) {
      output.innerHTML = `<span class="error">${esc(exception.message)}</span>`;
    } finally {
      button.disabled = false;
    }
  }));
}

$("datasetBtn").addEventListener("click", async () => {
  const file = $("datasetFile").files[0];
  if (!file) return error($("datasetResult"), "Choose a CSV, Excel, or JSON file first.");
  const button = $("datasetBtn");
  button.disabled = true;
  button.textContent = "Analyzing rows…";
  $("datasetResult").classList.remove("hidden");
  $("datasetResult").innerHTML = "<p>Processing file…</p>";
  try {
    const formData = new FormData();
    formData.append("file", file);
    const response = await fetch("/api/analyze-dataset", {method: "POST", body: formData});
    const data = await responseJson(response);
    let html = `<h3>${esc(data.filename)} — ${data.rows_analyzed} reviews</h3>
      <p>Received ${Number(data.rows_received) || data.rows_analyzed} rows ·
        ${Number(data.unique_reviews) || data.rows_analyzed} unique reviews ·
        ${Number(data.duplicate_reviews) || 0} duplicates ·
        ${Number(data.rows_skipped_missing) || 0} missing and ${Number(data.rows_skipped_empty) || 0} empty rows skipped.</p>
      <p>Text column: <code>${esc(data.text_column)}</code> · ${esc(data.engine)}</p>
      <p class="customer-summary">${esc(data.customer_summary || "")}</p>
      ${data.negative_alert?.triggered
        ? `<p class="negative-alert" role="alert">${esc(data.negative_alert.message)}</p>`
        : `<p class="muted">${esc(data.negative_alert?.message || "")}</p>`}
      <div class="summarygrid">`;
    for (const name of sentiments) {
      const item = data.summary[name];
      html += `<div class="summarycard">${name}<strong>${item.count}</strong>
        <span>${item.percentage}% of reviews</span></div>`;
    }
    html += `</div>${sentimentChart(data.summary)}
      <h3>Emotion signals by review</h3>${emotionChart(data.emotion_summary || [])}
      <h3>Aspect sentiment by review</h3>${aspectChart(data.aspect_summary || [])}
      <h3>Trending topics and sentiment keywords</h3>
      <div class="insight-grid">
        <section><h4>Frequently discussed terms</h4><div class="tag-list">${(data.trending_topics || [])
          .map(item => `<span class="tag">${esc(item.term)} (${Number(item.count) || 0})</span>`).join("") || "No frequent terms"}</div></section>
        <section><h4>Positive keywords</h4><div class="tag-list">${(data.keywords?.positive || [])
          .map(item => `<span class="tag">${esc(item.term)} (${Number(item.count) || 0})</span>`).join("") || "No frequent terms"}</div>
          <h4>Negative keywords</h4><div class="tag-list">${(data.keywords?.negative || [])
          .map(item => `<span class="tag">${esc(item.term)} (${Number(item.count) || 0})</span>`).join("") || "No frequent terms"}</div></section>
      </div>
      <h3>Frequent terms by predicted sentiment</h3><div class="summarygrid">`;
    for (const name of sentiments) {
      html += `<div class="summarycard"><b>${name}</b><p>${(data.themes[name] || [])
        .map(item => `<span class="tag">${esc(item.term)} (${item.count})</span>`).join(" ") || "No frequent terms"}</p></div>`;
    }
    html += "</div>";
    if (data.label_comparison) {
      html += `<p><b>Existing label comparison:</b> ${data.label_comparison.agreement_percentage}% agreement across
        ${data.label_comparison.compared_rows} rows. ${esc(data.label_comparison.warning)}</p>`;
    }
    html += `${persistenceNote(data.persistence)}
      <div class="actions"><h3>Review-by-review details</h3>
        <button id="exportCsv" class="primary">Download results CSV</button></div>
      ${data.reviews.length > 250 ? `<p class="muted">Showing the first 250 of ${data.reviews.length} reviews here. The CSV export includes every analyzed review.</p>` : ""}
      <div class="tablewrap"><table><thead><tr><th>#</th><th>Review</th><th>Sentiment</th>
        <th>Aspects</th><th>Emotions</th><th>Positive</th><th>Negative</th><th>Neutral</th><th>Explain</th></tr></thead><tbody>`;
    data.reviews.slice(0, 250).forEach((review, index) => {
      html += `<tr><td>${review.row}</td><td>${esc(review.review)}</td><td>${esc(review.sentiment)}</td>
        <td>${aspectTags(review.aspects || [])}</td><td>${emotionTags(review.emotions || [])}</td>
        <td>${review.percentages.Positive}%</td><td>${review.percentages.Negative}%</td>
        <td>${review.percentages.Neutral}%</td><td><button class="secondary explain-review"
          data-review-index="${index}">Explain</button><div id="lime-${index}" class="row-lime"></div></td></tr>`;
    });
    html += `</tbody></table></div><h3>Notes</h3><ul>${data.notes.map(note => `<li>${esc(note)}</li>`).join("")}</ul>`;
    $("datasetResult").innerHTML = html;
    bindReviewExplanations(data.reviews);
    $("exportCsv").addEventListener("click", () => {
      const headers = ["record_type", "row", "review", "existing_label", "predicted_sentiment",
        "positive_pct", "negative_pct", "neutral_pct", "compound_score", "explanation",
        "aspects", "emotions", "metric", "value"];
      const summaryRows = sentiments.flatMap(name => [
        ["summary", "", "", "", name, "", "", "", "", "", "", "", `${name} count`, data.summary[name].count],
        ["summary", "", "", "", name, "", "", "", "", "", "", "", `${name} percentage`, data.summary[name].percentage]
      ]);
      const insightRows = [
        ...[["Dataset", data.filename], ["Rows received", data.rows_received],
          ["Rows analyzed", data.rows_analyzed], ["Unique reviews", data.unique_reviews],
          ["Duplicate reviews", data.duplicate_reviews], ["Skipped missing rows", data.rows_skipped_missing],
          ["Skipped empty rows", data.rows_skipped_empty], ["Customer summary", data.customer_summary],
          ["Negative alert", data.negative_alert?.message]].map(([metric, value]) =>
          ["insight", "", "", "", "", "", "", "", "", "", "", "", metric, value ?? ""]),
        ...(data.trending_topics || []).map(item =>
          ["insight", "", "", "", "", "", "", "", "", "", "", "", `Trending term: ${item.term}`, item.count]),
        ...(data.keywords?.positive || []).map(item =>
          ["insight", "", "", "", "", "", "", "", "", "", "", "", `Positive keyword: ${item.term}`, item.count]),
        ...(data.keywords?.negative || []).map(item =>
          ["insight", "", "", "", "", "", "", "", "", "", "", "", `Negative keyword: ${item.term}`, item.count]),
        ...(data.aspect_summary || []).map(item =>
          ["insight", "", "", "", "", "", "", "", "", "", "", "", `Aspect: ${item.aspect}`,
            JSON.stringify(item.sentiments || {})]),
        ...(data.emotion_summary || []).map(item =>
          ["insight", "", "", "", "", "", "", "", "", "", "", "", `Emotion: ${item.emotion}`,
            `${item.count} (${item.percentage}%)`]),
        ...(data.label_comparison ? [["insight", "", "", "", "", "", "", "", "", "", "", "",
          "Existing-label agreement", `${data.label_comparison.agreement_percentage}% across ${data.label_comparison.compared_rows} rows`]] : [])
      ];
      const reviewRows = data.reviews.map(review => ["review", review.row, review.review, review.existing_label || "",
          review.sentiment, review.percentages.Positive, review.percentages.Negative,
          review.percentages.Neutral, review.compound_score, review.explanation,
          (review.aspects || []).map(item => `${item.aspect}: ${item.sentiment} (${item.compound_score}; mentions=${item.mentions})`).join("; "),
          (review.emotions || []).map(item => `${item.emotion} (${item.count}; evidence=${(item.evidence || []).join("|")})`).join("; "),
          "", ""]);
      const rows = [headers, ...insightRows, ...summaryRows, ...reviewRows];
      const csv = rows.map(row => row.map(csvCell).join(",")).join("\r\n");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([csv], {type: "text/csv"}));
      link.download = "sentiment_results.csv";
      document.body.appendChild(link);
      link.click();
      setTimeout(() => {
        URL.revokeObjectURL(link.href);
        link.remove();
      }, 1000);
    });
  } catch (exception) {
    error($("datasetResult"), exception.message);
  } finally {
    button.disabled = false;
    button.textContent = "Analyze dataset";
  }
});

function dashboardTrend(trend) {
  if (!trend.length) return `<p class="muted">No saved analyses match the selected date range.</p>`;
  const byDay = new Map();
  for (const point of trend) {
    if (!byDay.has(point.day)) byDay.set(point.day, {});
    byDay.get(point.day)[point.sentiment] = Number(point.count) || 0;
  }
  return `<div class="trend-list">${[...byDay.entries()].map(([day, counts]) => {
    const total = sentiments.reduce((sum, name) => sum + (counts[name] || 0), 0);
    return `<div class="trend-row"><span>${esc(day)}</span><div class="aspect-stacks">
      ${sentiments.map(name => {
        const count = counts[name] || 0;
        const width = total ? count / total * 100 : 0;
        return width ? `<span class="aspect-segment ${name.toLowerCase()}" style="width:${width}%"
          title="${name}: ${count}"></span>` : "";
      }).join("")}</div><span class="chart-value">${total}</span></div>`;
  }).join("")}</div>`;
}

function dashboardQuery() {
  const params = new URLSearchParams(new FormData($("dashboardFilters")));
  for (const [key, value] of params) if (!value) params.delete(key);
  return params.toString();
}

function historyMarkup(records) {
  if (!records.length) return `<p class="muted">No saved records match these filters.</p>`;
  return `<div class="tablewrap"><table><thead><tr><th>Date</th><th>Review</th><th>Sentiment</th>
    <th>Aspects</th><th>Emotions</th><th>Action</th></tr></thead><tbody>
    ${records.map(record => {
      const payload = record.analysis_payload || {};
      return `<tr><td>${esc(record.created_at)}</td><td>${esc(String(record.review_text || "").slice(0, 240))}</td>
        <td>${esc(record.sentiment)}</td><td>${aspectTags(payload.aspects || [])}</td>
        <td>${emotionTags(payload.emotions || [])}</td>
        <td><button class="secondary delete-history" data-record-id="${Number(record.id)}">Delete</button></td></tr>`;
    }).join("")}</tbody></table></div>`;
}

async function loadModelComparison() {
  const target = $("modelComparisonResult");
  target.innerHTML = "<p>Loading model evaluation…</p>";
  try {
    const data = await responseJson(await fetch("/api/model-comparison"));
    target.innerHTML = comparisonMarkup(data);
  } catch (exception) {
    error(target, exception.message);
  }
}

async function loadDashboard() {
  const target = $("dashboardResult");
  target.innerHTML = "<p>Loading saved analysis history…</p>";
  loadModelComparison();
  try {
    const query = dashboardQuery();
    const data = await responseJson(await fetch(`/api/dashboard${query ? `?${query}` : ""}`));
    if (!data.configured) {
      target.innerHTML = `<p>${esc(data.message || data.error || "MySQL is not configured.")}</p>
        <p>Set <code>MYSQL_HOST</code>, <code>MYSQL_USER</code>, and <code>MYSQL_DATABASE</code>,
        plus <code>MYSQL_PASSWORD</code> if needed, then reload this tab.</p>`;
      return;
    }
    const history = await responseJson(await fetch(`/api/history${query ? `?${query}&` : "?"}limit=100`));
    target.innerHTML = `<div class="summarycard">Reviews analyzed<strong>${data.total_reviews}</strong></div>
      <div class="summarygrid">${sentiments.map(name => `<div class="summarycard">${name}
        <strong>${data.summary[name].count}</strong><span>${data.summary[name].percentage}% overall</span></div>`).join("")}</div>
      ${sentimentChart(data.summary)}<h3>Daily sentiment trend</h3>${dashboardTrend(data.trend)}
      <h3>Aspect-wise sentiment comparison</h3>${aspectChart(data.aspect_summary || [])}
      <h3>Emotion distribution</h3>${emotionChart(data.emotion_summary || [])}
      <h3>Recent analysis batches</h3>${data.recent.length
        ? `<div class="tablewrap"><table><thead><tr><th>Date</th><th>Type</th><th>Source</th><th>Reviews</th></tr></thead><tbody>
          ${data.recent.map(item => `<tr><td>${esc(item.created_at)}</td><td>${esc(item.analysis_type)}</td>
          <td>${esc(item.source_name || "Single text")}</td><td>${Number(item.records) || 0}</td></tr>`).join("")}
          </tbody></table></div>` : `<p class="muted">No saved analyses yet.</p>`}
      <h3>Review history · latest 100 matching records</h3><div id="historyRows">${historyMarkup(history.records)}</div>`;
    document.querySelectorAll(".delete-history").forEach(button => button.addEventListener("click", async () => {
      if (!confirm("Delete this saved analysis record?")) return;
      button.disabled = true;
      try {
        await responseJson(await fetch(`/api/history/${button.dataset.recordId}`, {method: "DELETE"}));
        loadDashboard();
      } catch (exception) {
        button.disabled = false;
        const historyTarget = $("historyRows");
        historyTarget.insertAdjacentHTML("afterbegin", `<p class="error">${esc(exception.message)}</p>`);
      }
    }));
  } catch (exception) {
    error(target, exception.message);
  }
}
