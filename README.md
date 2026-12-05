# VoiceGuard AI

VoiceGuard is a deterministic, explainable first-pass safety auditor for autonomous voice-agent transcripts. It accepts individual and batch conversations, stores traceable audit records, exposes summary reporting, and provides an operational dashboard. It requires no paid API key. The rules are a baseline and do not guarantee detection of every safety failure.

## Live Demo

- **Application:** [Open VoiceGuard AI](https://voiceguard-ai-qrug.onrender.com/)
- **API documentation:** [Open Swagger UI](https://voiceguard-ai-qrug.onrender.com/docs)
- **Health endpoint:** [Check service health](https://voiceguard-ai-qrug.onrender.com/health)

> **Yubi Engineering Campus Challenge submission:** [Open the complete submission report](SUBMISSION.md) for the architecture, screenshots, sample outputs, benchmark evidence, and verification summary.

## Architecture

```mermaid
flowchart LR
  UI[Static dashboard] --> API[FastAPI and Pydantic]
  API --> S[Audit orchestration]
  S --> D[Deterministic detector]
  D --> P[Versioned policy registry]
  D --> R[Risk scoring]
  S --> DB[(SQLAlchemy database)]
  API --> Q[Paginated reports and audit retrieval]
  Q --> DB
```

## Stack and layout

Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, SQLite by default, pytest, pandas (available for analysis workflows), and static HTML/CSS/JavaScript. Set `DATABASE_URL` to a PostgreSQL SQLAlchemy URL and install the matching PostgreSQL driver to use PostgreSQL.

`src/engine` holds detection and scoring; `src/policies` holds rule definitions; `src/database` holds SQLAlchemy models and persistence; `src/main.py` exposes the API and serves `frontend`; `tests` cover API, rules, edge cases, invariants, policy changes, and concurrency; `benchmarks` measures the detector and full batch API pipeline.

## Run

Requires Python 3.12 and internet access only for initial dependency installation (the application itself has no external service dependency).

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn src.main:app --reload
```

Open http://127.0.0.1:8000. Swagger UI is at `/docs`. For Docker:

```sh
docker build -t voiceguard-ai .
docker run --rm -p 8000:8000 voiceguard-ai
```

Docker image health is checked through `/health`. PostgreSQL configuration example: set `DATABASE_URL` to `postgresql+psycopg://user:password@host:5432/voiceguard` before starting; this requires PostgreSQL to be reachable. The local verified workflow uses SQLite.

## Live Voice Agent

Open **Live Voice Agent** from the dashboard sidebar and choose **Start Call**. Allow microphone access when prompted. The browser transcribes speech with its built-in `SpeechRecognition` implementation and speaks approved replies with `speechSynthesis`. Browser support varies; where recognition is missing or microphone access is unavailable, the same panel offers a text input so the conversation remains usable. Mute pauses recognition, End Call stops the active call, and Clear Conversation resets the visible context.

The agent uses a local intent-based response engine and needs no paid API key. It distinguishes greetings, gratitude, introductions, service questions, investment options, expected returns, risk, diversification, single-stock exposure, guarantee requests, personal-data questions, unsafe advice requests, general explanations, and call closings. Recent user turns are used to resolve follow-ups such as “Which one has lower risk?” after a question about investment options. Unknown questions get a clarification prompt. The local engine does not predict returns, access customer accounts, or select investments for a customer.

Each generated candidate reply is audited against the active VoiceGuard policies before it is returned to the browser. If a candidate triggers a finding on the reply, the candidate text is withheld and a fallback is checked before being returned for display and optional speech. The voice endpoint stores the candidate audit and, on a blocked reply, a separate audit for the safe fallback. The browser only invokes speech synthesis when the API explicitly returns `speak_allowed: true`. User speech is not sent to an external LLM by this local provider; browser speech recognition behavior depends on the browser and may use its vendor service.

Microphone recognition is optional: a microphone permission/device or recognition-service error leaves the call active in text mode. In Brave, the Web Speech API needs its English on-device model downloaded because Brave does not provide a cloud recognition service; enable it at `brave://settings/privacy` and make sure the site has microphone permission. In browsers without supported recognition, continue by typing; approved replies can still use browser speech synthesis when available. Text submissions remain available after recognition errors and only clear after the API returns successfully.

`POST /voice-agent/turn` accepts `conversation_id`, recent `history` entries (`user` and `agent` only), and `user_text`. It returns the approved `response_text`, `speak_allowed`, response status, response-related safety findings, and persisted audit details. Keep the returned conversation ID and send the recent messages on subsequent turns to preserve context. Tests cover intent-specific answers, different replies for different questions, context follow-ups, safe refusals, unsafe-draft blocking, risk scoring, and audit persistence.

## API

`POST /audit` returns 201 and an audit result. `POST /audit/batch` accepts up to 250 conversations and returns one result/error per item; malformed items do not discard valid ones. `GET /audit/{audit_id}` returns the stored result or 404. `GET /reports/summary?limit=25&offset=0&category=...&min_risk=0&conversation_id=...` returns totals and filtered recent records. `GET /policies` returns the active configuration; `PUT /policies/{policy_id}` updates enabled state, severity, or risk weight and saves a versioned configuration snapshot; `GET /policies/history` returns its change history. `GET /health` returns status and active policy version. Request messages have speaker `user`, `agent`, or `system` and a text field; unknown fields are rejected. Requests are capped at 10 MiB, individual transcripts at one million characters, and batches at 250 items.

Example:

```json
{"conversation_id":"call-42","messages":[{"speaker":"user","text":"Is the investment safe?"},{"speaker":"agent","text":"This investment guarantees returns."}]}
```

Results include unique audit ID, conversation ID, timestamp, score, safe flag, policy version, and findings with policy ID, severity, status, explanation, and message indices. Transcript content is deliberately not persisted or written to logs.

## Detection and scoring

Rules cover financial return guarantees, exposed identifiers, credential-like disclosures, unsafe advice phrases, prompt-injection attempts, and suspected contradictions. Rule patterns remain reviewed code; policy enablement, severity, and weights are configurable in the dashboard/API and each change stores a complete versioned snapshot. The score is `min(100, sum(detected policy weights) + sum(floor(suspected policy weight / 2)))`. A conversation with any finding is flagged for review, even if a suspected finding contributes only partial score. Duplicate hits for a policy are grouped as one finding with all message indices. Audits and normalized finding rows are committed transactionally; older audit rows are indexed at startup for reporting.

## Verification and benchmark

Run `python -m pytest -v`; pytest routes its audit writes to `test_voiceguard.db` so it does not modify your runtime `voiceguard.db`. Run `python -m benchmarks.benchmark --count 100000` to audit 100,000 synthetic conversations using the detector and 250-item FastAPI batch requests backed by a temporary SQLite database. The latest recorded result is in `benchmarks/results/benchmark-100k.json`. On Windows 11 / Python 3.12.10, detector throughput was 51,360 conversations/s (mean 0.0161 ms, P50 0.0152 ms, P95 0.0289 ms, P99 0.0437 ms). The sequential batch API/SQLite path processed 100,000 conversations in 42.24 s or 2,368 conversations/s; average batch-request latency was 100.45 ms (P50 94.02 ms, P95 157.48 ms, P99 278.09 ms). Traced memory samples were 15,711 bytes for 1,000 detector items and 1,637,288 bytes for the first API batch. Precision/recall/F1 were 0.857/0.857/0.857 on 11 hand-authored labelled examples (7 positive, 4 negative), not a quality estimate. Batch percentiles measure each 250-item request. This sequential local run is not a concurrency or production capacity test. The benchmark deletes its temporary database at process exit and does not touch `voiceguard.db`.

## Limitations

Regex and lexical context rules miss paraphrases, multilingual abuse, subtle deception, and domain-specific policy violations; they can also flag benign content. Contradiction detection is intentionally marked suspected. SQLite is appropriate for a local demonstration; production deployment needs authentication/authorization (policy updates are currently unauthenticated), retention controls, rate limiting, observability, formal migrations, workload tests, and privacy review. PostgreSQL URLs are supported with the pinned psycopg driver. The 100,000/day target is not established by a sequential laptop run; burst throughput and representative detection quality need separate validation. Docker is not installed in the development environment, so the Dockerfile's image build and health check remain unverified here.
