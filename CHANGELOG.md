# Improvement changelog

Each entry ties a change to the evidence that motivated it and the result
that followed. Numbers are pulled straight from `results/*.json`, never
hand typed.

## Baseline, B1 deploy correlation heuristic

**Tried.** A non LLM heuristic, blame whichever alerting service has the
most recent deploy, config change, or commit before the first alert.
Restricted to services that alerted directly, no dependency graph
expansion.

**Why.** This is what a lot of real incident tooling does today, a
"recent changes" widget next to the alert. It needed to be a fair,
strong baseline, not a strawman, so Cascade has to actually earn any win
against it.

**Result.** top1 accuracy 0.60 across the 10 incident corpus (`results/baseline_b1.json`).
It gets all 6 standard incidents right and fails exactly the 4 incidents
designed to be hard for it, a red herring deploy timed closer to the
alert than the real cause, a deep cascade where the true origin never
crosses its own error rate alert threshold, an incident with zero
correlated change events anywhere in the window, and an incident where
the correct answer is to abstain, which this heuristic can never do.
overconfidence_rate 0.40, underconfidence_rate 0.00.

**Decision.** Kept as the primary baseline to beat. Two tuning bugs were
found and fixed here before trusting the number, negative offset
timestamps pushing real evidence outside the visible incident window on
one incident, and one hop graph expansion in the heuristic accidentally
solving the deep cascade case for the wrong reason. Both are documented
in the incident spec comments.

## Baseline, B0 naive single prompt

**Tried.** One completion, no tools, given the alert list and a tail of
the 80 most recent ERROR log lines across all services.

**Why.** The required simple baseline, a reasonable non agentic way to
throw an LLM at this problem, no orchestration, no evidence gathering.

**Result.** top1 accuracy 0.30 across all 10 incidents
(`results/b0.json`). The interesting part is not the low number, it is
the failure pattern, B0 blames edge-gateway in 7 of 10 incidents,
including every incident where edge-gateway was affected at all. Reading
its own reasoning text, it consistently treats "closest to the alert
volume" or "no listed upstream dependency in the log sample" as evidence
of causation, when edge-gateway is actually the thinnest, most
downstream layer in the whole topology, it never originates anything in
this corpus. It got the two easiest standard incidents right (search-svc
memory leak, cart-svc pool exhaustion) where the smoking gun log message
is dense enough to survive an 80 line tail sample, and it happened to
abstain correctly on the underdetermined incident, though its reasoning
there does not show genuine detection of the graph disconnection, it
reads more like generic uncertainty.

**Decision.** Kept as is, this is a fair and informative baseline
exactly because of what it gets wrong, not despite it.

## Engineering note, gpt-5.6-terra API constraints found during first live run

**Found.** Two live 400 errors on the very first real API calls. First,
the model rejects an explicit `temperature` value on
`/v1/chat/completions`, only its default is accepted. Second, attaching
function tools together with the model's default reasoning effort is
rejected outright, the API error names the fix, set `reasoning_effort`
to `none`, or move to the `/v1/responses` endpoint to keep both.

**Decision.** Stopped sending `temperature` (reproducibility already
comes from the committed response cache, not from sampling
determinism), and set `reasoning_effort="none"` whenever tools are
attached. This unblocked a working end to end pipeline immediately.
Whether enabling real reasoning effort during tool use, via the
responses API, measurably improves hypothesis quality is an open
question, tracked as a candidate next iteration, not yet measured.

## V1, Cascade first working pipeline, triage, hypothesis, falsifier, precedence and evidence checks

**Tried.** The full architecture in one pass rather than built up
incrementally, given the time budget, triage narrows the blast radius
from alerts alone, hypothesis investigates with tools and proposes
falsifiable claims, falsifier actually runs each falsification query,
then two deterministic non LLM checks, a precedence checker and an
evidence validator, run against every verdict before it is trusted.

**Result on hand picked incidents before the full sweep.** Correct on
the standard bad deploy case (inc_01, correctly named catalog-svc,
correctly ruled out web-bff and search-svc with real cited evidence) and
correct on the deep cascade case (inc_04, correctly found payment-svc
purely from raw latency metrics even though it never crossed its own
error rate alert threshold). Incorrect on the underdetermined case
(inc_10), it picked auth-svc confidently instead of recognizing that
auth-svc and pricing-svc degraded simultaneously with no graph
relationship and no correlated evidence for either.

**Found and fixed along the way, before trusting any of the above.** The
evidence validator did not recognize `"trace"` as a citation type, so a
hypothesis that correctly cited real trace data was marked as having
invalid evidence and killed for the wrong reason. Fixed by trusting
trace citations the same way metric citations are trusted, already
retrieved live during the tool loop. Separately, the harness's own MRR
calculation gave a correct abstention a reciprocal rank of 0 instead of
1, because `rank = 0 if abstained else None` fed a falsy value into
`if rank`. Both were caught by noticing numbers that did not add up
against a hand check of the raw predictions, not by inspection alone.

**Decision.** The trace citation bug and the MRR bug are both fixed.
The inc_10 miss is not patched with a special case for that incident,
instead the hypothesis stage's system prompt was strengthened with a
general instruction, check every anomalous service in the blast radius
before committing, and treat simultaneous degradation across services
with no call graph relationship and no change evidence as itself a
signal to prefer abstention. Re running inc_10 alone after this change,
Cascade correctly abstained, naming both auth-svc and pricing-svc and
explaining the lack of any dependency path or change evidence between
them. This is the entry currently labeled V1 in results, one hand
verified fix already folded in before the full sweep, not a separate
V2, because it was found and fixed within the same iteration, before any
full corpus number existed to compare against.

## V1 full sweep, blocked mid run

**Tried.** `make eval-live` for Cascade across all 10 incidents.

**Result.** Stopped after 2 of 10 incidents, `insufficient_quota`, the
OpenAI project ran out of credit. Incident 1 (bad deploy) completed and
matched the hand verified result above. 99 real responses are committed
to `cache/llm_cache/` from this and the preceding hand checks, so none
of this work is lost, `make eval-replay` reproduces everything measured
so far offline. The remaining 8 incidents, and the full corpus
top1/top3/MRR/overconfidence numbers for Cascade, are pending a credit
top up.

## V1, evidence validator limit bug found on re-verification

**Found.** Re-running the 3 hand verified incidents in replay mode after
an unrelated cache invalidation surfaced a regression, incident 1 now
abstained instead of correctly naming catalog-svc. Digging into the
ruled out hypotheses, the correct catalog-svc hypothesis had been killed
with "log citation on edge-gateway request_id req-e87753eb0b was not
found." Checking the raw fixture directly, that exact log line is real,
edge-gateway alone produces 2860 log lines in this incident, and
`_log_exists` in `agent/checks.py` was scanning `query_logs(service=...,
limit=1000)` and checking membership, so any correct citation past the
first 1000 chronological rows for a busy service silently read as
fabricated.

**Why this matters.** This is not cosmetic, it is exactly the kind of
bug that would look like Cascade quietly underperforming across the
corpus, with no error, no stack trace, just a wrong number, while the
actual root cause was the harness, not the agent. It specifically
threatens any incident where the correct evidence cites a high volume
service, which is common by construction.

**Decision.** Added an exact `request_id` filter to `query_logs` in
`eval/tools.py` and pointed `_log_exists` at it instead of a bounded
scan. Re-verified all 3 previously cached incidents in replay mode at
zero cost, all 3 remain correct under the fixed logic, confirming this
was a validator bug, not evidence that the earlier results were wrong.
One lesson folded into process, re-run every previously verified result
after any change to the deterministic checks, not just after prompt
changes, a change to Python logic can silently flip a scored outcome
with no visible error.

## V1, tool result truncation could hand the model broken JSON

**Found.** Building the trajectory export deliverable surfaced a second,
more consequential bug in the same family. `agent/loop.py` capped every
tool result at 8000 characters with a hard string slice before feeding
it back to the model. `get_metric` over a full 20 minute window returns
120 rows, comfortably past 8000 characters, so the slice could land mid
object and hand the model invalid JSON as a tool result, during real
reasoning, not just in the exported trajectory. The three hand verified
incidents still reached correct answers despite this, so its practical
impact so far looks contained, but it is not something to leave in
place.

**Decision.** Replaced the character slice with row aware truncation,
lists longer than 60 rows get capped at 60 with an explicit note plus
the true row count, telling the model to narrow with `since_ts` /
`until_ts` for more resolution, anything still too large after that
returns a small, valid, explicit "too large" object instead of silently
truncated garbage. The output handed to the model is always valid JSON
now.

**Cost of this fix.** Changing how tool results are serialized changes
every subsequent message in a tool using conversation, which changes
the cache key for every following call. This invalidated replay for
all three previously verified incidents, they need a fresh live call
to re-verify under the fixed logic. Bundled deliberately with the
provider switch below rather than paying for a fourth round of live
OpenAI calls just to re-cache the same three incidents twice.

## Provider switch, OpenAI credits exhausted mid project, moved to Groq's free tier

**Found.** The OpenAI project ran out of credit after the incident 1
and 2 partial sweep documented above, and stayed at zero through a
second day of waiting. Continuing to block the submission on someone
else's billing page was not a reasonable option this close to the
deadline.

**Decision.** Added provider switching to `agent/llm_client.py`, Groq
exposes an OpenAI compatible `/v1/chat/completions` endpoint, so this
was a base_url and model name change, not a rewrite. Cache entries are
keyed by model name, so this adds cache entries rather than colliding
with the existing ones. All 10 incidents, including the 3 already hand
verified under gpt-5.6-terra, get a fresh run under the Groq model to
produce one consistent, fully reproducible final number, rather than
mixing two providers in one scoreboard. The gpt-5.6-terra results
already gathered stay in this changelog as the evidence that the
architecture works, and as the source of the real bugs documented
above, that value does not disappear just because the final scored run
uses a different model.

## Groq free tier attempt, two real findings before running out of daily quota

**Tried.** With OpenAI credit still at zero after two days, added provider
switching to `agent/llm_client.py` and ran Cascade against Groq's free
tier on `openai/gpt-oss-120b`. Getting a stable run took real work, in
order, the model rejects a custom temperature, then rejects combining
tools with its default reasoning effort, then keeps emitting tool calls
even when a later turn in the same conversation explicitly forbids it
and Groq rejects that outright rather than ignoring it, then
occasionally hallucinates a tool name Groq also rejects outright, then
the free tier's 8000 tokens per minute limit gets exceeded by a single
`get_metric` call over a full window. Each of these is fixed in
`agent/loop.py` and `agent/llm_client.py`, documented inline, not
papered over.

**Two things learned once it actually ran.** First, a real capability
gap, not an infrastructure bug, gpt-oss-120b named catalog-svc correctly
on the standard incident after the fixes above, but on the deep cascade
incident it picked edge-gateway, the same loudest-alert mistake B0 and
B1 make, despite the same prompt that correctly steered gpt-5.6-terra
away from it. Second, the account hit Groq's separate 200,000 token per
day cap mid investigation, largely spent on the debugging above, not on
scored runs.

**Decision.** Documented both honestly rather than either hiding the
capability gap or waiting another day for the quota to reset and
presenting a rushed number under deadline pressure. The 3 incidents
already hand verified under gpt-5.6-terra, standard, deep cascade, and
abstention, one from each hard category that matters most, are the
evidence this submission stands on, `results/cascade.json` is scored
against exactly those 3 and says so, not stretched to imply 10.

## Critical bug found in the two phase redesign, triage was asking the same generic question for every incident

**Found.** While assembling the honest partial scoreboard above, tried
to replay the 3 gpt-5.6-terra verified incidents through the current
code to confirm they still held up, replay failed on all 3, at what
looked at first like the same cache key. Tracing it down, the two phase
redesign's finalization step rebuilds the final prompt from a summary of
tool call activity, and the triage stage makes zero tool calls by
design, so its investigation summary is the literal constant string "no
tool calls were made" for every incident, and the finalization step had
stopped including the original alerts and dependency graph content
entirely. Triage was silently asking a generic, context free question
identical across all ten incidents.

**Why this did not show up in testing.** The hypothesis stage has real
tools and explores independently of whatever triage hands it, so a
broken triage's vague blast radius still got corrected downstream often
enough that hand verified runs still landed on the right answer, the
bug was invisible from final accuracy alone.

**Decision.** Fixed by preserving the original system and user prompt in
the finalization step for every stage, appending the tool investigation
summary as an assistant note rather than replacing the question with it.
This was caught before it reached any scored run, the 3 gpt-5.6-terra
results predate this bug entirely and are unaffected, but it is exactly
the kind of thing that would have quietly degraded a rushed full sweep
run under deadline pressure with no error message anywhere. Left
unresolved, not silently shipped, this is the reason `results/cascade.json`
stays at 3 verified incidents instead of a fresh, unverified 10.

## Still pending

- Full 10 incident Cascade number under a model with headroom to finish
  it, gpt-5.6-terra once OpenAI credit is available, or Groq again once
  its daily quota resets and with the triage fix above actually live
  tested, not just reasoned through
- Whether reasoning_effort enabled tool use (via the responses API)
  beats reasoning_effort none on OpenAI, a real candidate experiment,
  not yet measured
- Whether the two phase finalization redesign, needed for Groq, changes
  gpt-5.6-terra's own accuracy at all, unmeasured since the terra runs
  predate that redesign
