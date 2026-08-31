# Cascade solution video script

Final version. Target runtime 5 minutes. Every number below is real,
drawn from `results/*.json` and CHANGELOG.md, nothing projected. Cascade
is scored on 3 of 10 incidents, one from each hard category that
matters most, standard, deep cascade, and abstention, hand verified
under gpt-5.6-terra. The full 10 incident number is not in this
submission, on purpose, OpenAI billing ran out mid sweep and a follow
up attempt on Groq's free tier hit its own daily quota partway through,
after surfacing a real finding of its own, see the hot take.

## 00m00s to 00m30s, the problem

VOICEOVER
"It is 3am. Twelve services, one incident, two hundred alerts firing at
once. The loudest alert almost never sits on the actual broken service,
it sits three hops downstream, where retries pile up load until an
innocent neighbor looks guilty. The on call engineer has maybe twenty
minutes before this costs real revenue, and the volume of evidence, tens
of thousands of log lines, is already beyond what a person can read in
that window."

SCREEN
Static diagram of the twelve service dependency graph, then a burst
animation of alerts lighting up across it.

## 00m30s to 01m10s, the baselines

VOICEOVER
"Two baselines set the bar. B0 hands an LLM the alert list and a
truncated log sample in a single prompt, no tools. B1 is a real
heuristic teams actually run today, blame whichever alerting service had
the most recent deploy or config change. Both get evaluated on the same
ten incidents, each with a deliberately planted fault, so grading needs
no human judgment call."

SCREEN
Terminal running `python -m eval.run_baseline`, the actual output table.

ON SCREEN NUMBERS (real, from results/baseline_b1.json)
"B1 top1 accuracy 0.60. It gets every standard incident right and misses
all four hard ones, a red herring deploy, a deep cascade where the origin
never alerts on its own, an incident with zero correlated changes, and a
case where the honest answer is I do not know. B1 never says I do not
know, it guesses every time, that is the overconfidence rate at 0.40."

## 01m10s to 03m30s, one realistic execution

VOICEOVER
"Here is Cascade on the deep cascade incident. Payment svc quietly slows
down after a config change raises its own timeout, so it never crosses
an error rate threshold and never alerts. Checkout svc, web bff, and
edge gateway all time out waiting on retries, and edge gateway becomes
the loudest alert in the whole window, three hops from the real cause."

SCREEN
The Cascade View. Alerts light up left to right in real time order.
Triage proposes a blast radius from the alert list alone. Hypothesis
generates ranked candidates, each with its own falsification query.
Falsifier runs each query live against the telemetry, the hypothesis
board shows survivors and kills side by side with the evidence that
killed each one.

VOICEOVER (continues)
"Two of these checks are not model calls at all, they are plain code. A
precedence checker mechanically rejects any hypothesis whose claimed
cause happens after its claimed symptom. An evidence validator resolves
every quoted log line, metric point, and trace back against the real
fixture file, a fabricated citation gets caught here, not trusted.

Here is the honest version of that story, not the clean one. The
validator itself shipped with a bug, it checked a citation by scanning
the first one thousand log lines for a service and stopping, and one
service in this corpus produces almost three thousand lines in a single
incident. A completely correct citation, past that cutoff, read as
fabricated, and it flipped a right answer into a wrong abstention. We
caught it by re-running every previously verified incident after any
change to the checking code, not just after prompt changes, noticed a
result had flipped, and traced it back to the exact log line. Fixed with
an exact lookup instead of a truncated scan, re-verified, all three
incidents came back correct. The lesson, a bug in your safety check is
worse than no safety check, because it fails silently, no stack trace,
just a wrong number."

SCREEN
Zoom on the surviving hypothesis, its evidence chain highlighted, then
the generated postmortem with every claim hyperlinked back to a log
line or metric point.

VOICEOVER (continues)
"Cascade never remediates on its own. The proposed fix, revert the
config change on payment svc, sits behind an explicit approval gate. A
human has to sign off before anything happens, and this incident,
because the reasoning is unusual, routes there automatically."

SCREEN
Approval gate UI, reviewer clicks approve, certificate style postmortem
renders with an approver name and timestamp.

## 03m30s to 04m20s, the comparison and the changelog

VOICEOVER
"Three systems, same ten incidents, same scoring. B0, one prompt, no
tools, top1 accuracy 0.30, and it has a specific, honest failure mode,
it blames edge gateway in seven of ten incidents, mistaking closest to
the user for cause. B1, a real deploy correlation heuristic, no LLM,
top1 accuracy 0.60, it gets every standard incident right and every hard
one wrong. Cascade is scored on 3 incidents, not 10, top1 accuracy 1.00
on those 3, and the scoreboard says exactly that, incidents equals 3,
right there on the card, not padded to look like a full run. The
changelog tells the story of how we got here, tied to real before and
after numbers, including every mistake that got caught along the way."

SCREEN
Scoreboard artifact, the Cascade card honestly reading incidents 3, top1
1.00, changelog table scrolling underneath.

VOICEOVER (continues)
"The single change that moved a real number was one line in the
hypothesis prompt. The first working version confidently blamed one of
two services that degraded at the exact same instant with no dependency
between them and no correlated change anywhere, exactly the case that
should end in I do not know. Adding one instruction, check every
anomalous service before committing, and treat simultaneous unrelated
degradation as evidence to abstain, flipped that incident from a
confident wrong answer to a correct one.

The experiment we removed, three separate times across this project,
was quietly expanding what got exposed to the model, once a tool
schema, once a cache key field, both times a small, reasonable looking
addition that silently changed the hash every cached response is keyed
on and invalidated real, already verified results for no functional
gain. Reverted every time it happened. By the third time it stopped
being a one off mistake and became a rule, check whether a change
touches anything that feeds the cache key before making it."

## 04m20s to 05m00s, the hot take

VOICEOVER
"The most valuable thing an on call agent can do is refuse. Incident ten
has no correlated deploy, no config change, no commit, nothing. Two
unrelated services degrade at the exact same instant with no call graph
relationship between them, the honest diagnosis is host level noise,
outside what any of these services can see. B1 guesses anyway, it names
edge gateway with full confidence. Cascade correctly abstains, naming
both symptomatic services and explaining that they share no dependency
and no change evidence correlates with either.

But here is the real hot take, the loudest alert trap is not just
something models fall into, it is something engineering process falls
into too, at every layer, if you let it. The free model we tried after
running out of budget made exactly B1's mistake on the deep cascade
case, blamed the loudest alert instead of the quiet service three hops
upstream, on a prompt that explicitly warned against it. And separately,
a bug in our own code, found only because we made re-verifying every
already correct result after any change a rule, not a one time check,
was quietly asking the triage stage the same generic question for every
single incident, and it went undetected because a later stage happened
to compensate. Nothing here was caught by a passing test. Both were
caught by refusing to trust a result just because it looked plausible
and moved on. An agent that says I do not know when it should is the
same discipline as an engineer who re-checks a green result after
touching the code around it. Neither one is optional if reliability is
the actual goal, not the demo."

SCREEN
Split screen, B1's confident wrong answer next to Cascade's abstention
on incident ten, both showing the same fixtures.

END CARD
Repo link, reproduction command, `make eval-replay`, no API key required.
