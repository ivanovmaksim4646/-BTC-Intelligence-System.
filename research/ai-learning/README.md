# AI Learning Engine v1 — isolated research
Purpose: collect experience from actual prospective paper journal; learn context/outcome relations without modifying trading logic. This is statistical ML, not an LLM or autonomous source-code editor.

Inputs: read-only main paper journal, immutable signal-time allowlisted features, status and net realized R only as outcomes. Deduplicate IDs; exclude cancelled, expired, pending, censored from outcome training; retain as experience. Missing context stays missing. No #13 annual results or reference target labels as model inputs. No absolute price features.

Stage 1: descriptive groups; fixed regularized regression on realized net R, chronological development/holdout, only labels closed before issuance. Minimum 50 train and 20 scored holdout are engineering smoke-test gates, not evidence of profitable deployment. No threshold tuning or live promotion. No claims of recognition correctness based on PnL. Historical journal may lack full original context.

Stage 2 (not implemented): independently labeled course and Notion recognition dataset, logs of all candidate decisions including no trade, missed opportunities and actual charts, research hypothesis registry, time-blocked walk-forward validation and paper shadow comparison. Distinguish rule compliance from stochastic outcome. Preserve frozen baseline; avoid lookahead, double counts and selecting on holdout. Test alternative hypotheses only in research.

Stage 3 (not implemented): bounded automated research loop using versioned experiment specifications, persistent experience ledger and monitoring, free compute budget, manual promotion approval. This branch's push-triggered workflow reads latest main without changing it and uploads report artifacts. Scheduled runs do not operate on a non-default branch; recurring trigger requires separate setup after validation. No paid API, no orders or account access. No changes to main, live manager or #25 gate.
