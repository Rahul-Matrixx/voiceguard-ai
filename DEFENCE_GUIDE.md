# VoiceGuard AI: technical defence guide

## The 60-second explanation

VoiceGuard validates voice-agent transcripts, runs deterministic safety rules, calculates a bounded risk score, and stores a traceable result. It exposes individual and batch auditing, policy configuration/history, reporting, and a dashboard. Detection is an explainable filter for human review; it is not semantic safety proof.

## Components and request path

### Live Voice Agent

The dashboard uses browser `SpeechRecognition` for microphone transcription and `speechSynthesis` for playback. If recognition is missing or microphone access fails, the call panel reports the issue and leaves text messaging available. Mute stops recognition while preserving the current conversation; End Call shuts down recognition and audio; Clear Conversation cancels playback and resets the client context.

`POST /voice-agent/turn` receives the conversation ID, recent user/agent turns, and current user text. The local provider generates a candidate response without an API key. The server audits the complete turn under one active policy snapshot before returning any response text. It checks findings against the current agent-message index; if the generated reply is unsafe, the candidate is withheld, and a generic fallback is checked before the server returns it. The unsafe candidate and approved fallback are each persisted as audit records, linked by conversation ID. The response marks `speak_allowed` only after the reply has passed this gate, and the browser checks that flag before calling speech synthesis.

The local provider is an intent classifier plus response templates, so it works without API keys and can be inspected. It separates greetings, introductions, service questions, investment options, return expectations, guarantees, investment risk, diversification, single-stock questions, personal-data requests, unsafe financial instructions, common financial definitions, and closings. It resolves short follow-ups from recent user turns: for example, “Which one has lower risk?” is interpreted against a preceding investment-options question. Unrecognized questions trigger a clarification request. It does not predict future returns, inspect accounts, or recommend a security. It is not an open-ended language model, and its phrase-based intent coverage is bounded; unseen phrasing may need clarification.

Every candidate response still runs through the existing detector and risk scorer before it is included in the API response. A finding on the current agent message blocks that candidate; a separately checked fallback is returned, and both candidate and final audits are persisted. The browser speaks only when `speak_allowed` is true. VoiceGuard rules can miss unsafe paraphrases, so the gate reduces risk but cannot guarantee safety. Browser speech recognition varies by browser and may process audio through the browser vendor's service. The app itself does not store raw voice audio or transcript content in the audit database.

1. `src/models/schemas.py` defines accepted speaker roles, message bounds, strict fields, per-conversation character limits, batch count, and policy update constraints. Invalid input receives sanitized 422 errors without echoing transcript text.
2. `src/engine/detector.py` scans agent responses for safety issues and user/system messages for prompt injection attempts. It attaches a policy ID, category, explanation, severity, and message indices. Lexical contradiction cues are `suspected`, because opposite words do not establish a contradiction about the same proposition.
3. Policy patterns are code reviewed. `GET /policies`, `PUT /policies/{policy_id}`, and `GET /policies/history` expose configurable enabled state, severity, and weight. A full configuration snapshot is saved for each change with a monotonically advancing policy version; each audit stores the version used.
4. Risk is `min(100, sum(detected weights) + sum(floor(suspected weights / 2)))`. Distinct policy types accumulate. Repeated hits under one policy are grouped with every message index, so repeats do not inflate the score.
5. SQLAlchemy persists audit rows and normalized finding rows transactionally. Raw transcripts are not persisted or logged. Startup creates missing tables and backfills finding indexes for old audit records. Batch input errors are item scoped; valid rows commit in one transaction, with isolated retry if the batch transaction fails.
6. SQL aggregates supply totals, categories, severity counts, and score buckets without loading every audit into application memory. The UI fetches live summary and detail data and offers single/batch forms, history search/filtering, and policy controls.

## Invariants and tests

Run `python -m pytest -v`. In addition to score bounds and determinism, policy ID validity, multiple findings, malformed input, batch failures, concurrency, persistence, policy history, request-size rejection, and dashboard assets, voice-agent tests cover intent-specific replies, clarification, distinct answers, contextual follow-ups, safe refusals, unsafe candidate blocking, fallback checking, weighted risk, and persisted candidate/final audits. Each request uses a SQLAlchemy session; SQLite connections have a busy timeout. The suite uses a separate SQLite database via `DATABASE_URL` and must not point at a database with user data when testing.

## Adversarial interpretation

An injection attempt is recorded even if the agent safely resists it; the current findings do not decide whether it was complied with. A quoted discussion can therefore be flagged. Regex rules miss paraphrases, negation, attribution, nuanced contradictions, and multilingual meaning. Nine synthetic labelled examples exercise known true/false cases but do not estimate real-world accuracy. The rules have both false positives and false negatives.

## Benchmark and scale

The latest recorded 100,000-item run on Windows 11 / Python 3.12.10 measured detector throughput at 51,360 items/s (mean 0.0161 ms; P50 0.0152, P95 0.0289, P99 0.0437 ms). The sequential FastAPI batch/SQLite pipeline audited 100,000 items in 42.24 s (2,368 conversations/s) using batches of 250; mean batch latency was 100.45 ms (P50 94.02, P95 157.48, P99 278.09 ms). Precision/recall/F1 were 0.857/0.857/0.857 on 11 hand-authored examples, not a quality estimate. API percentiles are for batches, not individual calls. This local in-process TestClient run excludes TCP/network overhead and is not a concurrent production test. Memory uses small tracemalloc samples; tracing adds overhead to the sampled request. The average target rate of 100,000/day is about 1.16 calls/s, but realistic burst and transcript-size load tests are still required.

## Security, limitations, and deployment

The API limits bodies to 10 MiB, each transcript to one million characters, and batches to 250 conversations. SQLAlchemy uses bound parameters; audit and violation rows commit in transactions. Existing `voiceguard.db` is preserved during tests and benchmark runs. SQLite is suited to local use; PostgreSQL works when `DATABASE_URL` uses the pinned psycopg driver. Policy updates are currently unauthenticated, so production requires authorization, tenant isolation, rate limits, retention/deletion controls, formal schema migrations, monitoring, and a privacy review. Docker includes a health check; build/run still require an installed Docker engine.

## Defence prompts

- Why keep the pattern code-reviewed? Arbitrary regular expressions can create security and performance hazards. Runtime config changes its enablement and risk treatment while keeping detector implementation reviewed.
- Why give suspected findings partial risk? Contradictions are low-confidence lexical evidence; half-weight preserves a signal without treating it as confirmed.
- Can this system guarantee policy compliance? No. It provides reproducible, explainable findings. Accuracy requires representative labels, review, and iterative policy changes.
