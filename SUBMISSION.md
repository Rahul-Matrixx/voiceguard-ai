# Yubi Engineering Campus Challenge — Problem 4

**Problem:** AI Voice Agent Safety & Invariant Verification — VoiceGuard AI

**Candidate Name:** RAHUL KUMAR

**College:** VIT VELLORE

**Branch:** Computer Science and Engineering (CSE)

**Roll Number:** 23BCE0246

**GitHub Repository:** [https://github.com/Rahul-Matrixx/voiceguard-ai](https://github.com/Rahul-Matrixx/voiceguard-ai)

**Live Deployment:** [VoiceGuard AI](https://voiceguard-ai-qrug.onrender.com/)

**Target Commit SHA:** `03ca809b606ed4cbb3b37d759e5ef3af63d82af8`

## 1. Problem Definition
Voice agents can make unsafe financial claims, expose sensitive data, or follow prompt injections. Problem 4 requires explainable audits and traceable risk scores for a 100,000-call/day target. This is a measured local baseline, not proven production capacity or perfect detection.

## 2. Solution Approach with Use Case
FastAPI validates and audits single, batch, and live-agent turns. Versioned rules produce findings, bounded scores, and audit records. Contact-centre reviewers can inspect flagged calls. The keyless local agent recognizes financial intents, privacy requests, and follow-ups; it avoids return predictions and personalized buy/sell instructions.

## 3. User Interface Design
Responsive dashboard: overview, charts, history/details, manual and batch audits, policy controls, and Live Voice Agent. These are captures from the running UI (Edge, 1600×1050).

![Dashboard](docs/screenshots/01-main-dashboard.png) ![Live Voice Agent](docs/screenshots/02-live-voice-agent.png)
![Safe answer](docs/screenshots/03-safe-response-verification.png) ![Contextual conversation](docs/screenshots/04-successful-customer-agent-conversation.png)

## 4. System Architecture and Technical Approach
```mermaid
flowchart LR
 B[HTML CSS JS and browser speech] --> A[FastAPI Pydantic]
 A --> I[Local intent and context]
 I --> D[Versioned detector]
 D --> S[Weighted score]
 S --> DB[(SQLAlchemy SQLite)]
 S --> G{Unsafe current reply?}
 G -->|no| U[Approved response]
 G -->|yes| F[Checked fallback]
 F --> DB
 U --> B
 F --> B
```
Python 3.12, FastAPI, Pydantic, SQLAlchemy, SQLite (PostgreSQL URL supported), pytest, Pandas, HTML/CSS/JavaScript. The database stores audits, findings, and policy snapshots. History informs intent/templates; detection, scoring, and persistence precede response return. Unsafe drafts are withheld. Transcripts are not stored or logged.

## 5. Invariants, Concurrency and Edge Conditions
`R=min(100, Σ detected weights + Σ⌊suspected weight/2⌋)`. Tests cover deterministic scores, bounds, policy IDs, multiple findings, audit isolation, concurrency, invalid/empty input, partial batch failures, and policy versioning; batch cap is 250.

Actual samples: voice “What kind of returns can I expect?” → no-prediction answer, score 0; “This investment guarantees returns.” → `FIN_GUARANTEE`, score 35; synthetic “password is abcd12345; SSN 123-45-6789” → `SENSITIVE_DISCLOSURE` + `PII_EXPOSURE`, score 100. Audit GETs returned 200. Context follow-up compared lower-risk options. API: health 200, audit 201, batch 200.

![Detected guarantee finding](docs/screenshots/05-unsafe-response-detection.png) ![Risk 100 and findings](docs/screenshots/06-risk-score-and-findings.png)
![Persisted history](docs/screenshots/07-audit-history.png) ![Versioned policies](docs/screenshots/08-policy-configuration.png)
![Batch API result](docs/screenshots/09-batch-audit.png) ![Blocked draft and fallback](docs/screenshots/11-unsafe-response-blocked-fallback.png)

The blocking capture uses an isolated QA app with a forced unsafe candidate; the real detector/UI/database gate returned a checked fallback. Automated tests also verify this path. Policy controls are unauthenticated.

## 6. Empirical Benchmarks and Performance Metrics
`benchmark-100k.json`: Windows 11, Python 3.12.10, SQLite 3.49.1; 100,000 sequential conversations, 11 synthetic labels. Detector: 51,360/s; mean 0.0161 ms; P50/P95/P99 0.0152/0.0289/0.0437 ms. Batch API/SQLite (250/request): 42.24 s, 2,368 conversations/s; mean request 100.45 ms; P50/P95/P99 94.02/157.48/278.09 ms. Traced memory: 15,711 bytes/1,000 detector items; 1,637,288 bytes/first batch. Precision/recall/F1: 0.857 each; synthetic, nonrepresentative. Final tests: **50 passed, 0 failed**; one interim risk-intent failure was fixed. UI text/API/audits verified; physical microphone NOT VERIFIED. Docker NOT VERIFIED (not installed).

![OpenAPI documentation](docs/screenshots/10-api-documentation.png)

## 7. Trade-Off Analysis and Scalability Limits
Rules and templates are explainable and keyless but phrase-limited; semantic, multilingual, and novel attacks can evade them. The benchmark repeats 11 examples and is sequential/in-process—not concurrent capacity evidence. Production needs representative load/quality tests, auth, retention, monitoring, and migrations.

## 8. AI Assistance Audit Log
OpenAI Codex assisted code, tests, browser automation, benchmark, and documentation; PowerShell, pytest, HTTPX, and Edge DevTools verified behavior. A genuine intent bug sent “What risks come with investing?” to clarification; live testing exposed it, and plural-risk matching/tests fixed it. Testing also found reversed “return is guaranteed” was missed; detector tests and benchmark now include it. No GitHub push.
