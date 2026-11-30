---
name: prompt-tuning-workflow
description: Tune and evaluate an LLM prompt or DSPy program (instructions, schema text, optimizer, thinking/effort, model, cascade) with a frozen topic-disjoint test and a paired cluster-bootstrap acceptance test. Use when a prompt, DSPy Signature/Module or LLM configuration is the thing being improved.
---

# Prompt tuning workflow (router)

Tags: [S#] = source in the Sources list of the page (index.html).
[ours] = our own rule or threshold, not taken from a source.
If the thing being trained is a model on data (not a prompt), use ml-workflow-router.

## Step 0: route
State, or ask for: one example (input -> expected output); what "good" means;
which error costs more; real vs synthetic data; how cases group into topics;
provider + model; budget per call; whether a deterministic check of the
answer exists (code, exact answer, schema validator).
- DSPy available -> stages S1-S6 below with dspy.GEPA.
- No DSPy -> same stages; replace S3 by "Without DSPy" at the end.
- Only a cost/latency question (prompt is fixed) -> P1-P10, then S5 only.
- Goal is fine-tuning weights -> out of scope; say so.

## Common rules (every stage)
P1 Roles: dataset builder, optimizer, reviewer are separate (sub-agents if
   possible). The optimizer never creates or edits labels. [ours]
P2 Data rows record source (real/synthetic) and label_tier
   (1 code/known answer, 2 generated + human review, 3 model only).
   Test = real cases, tier 1-2 only. [ours]
P3 Split by topic/cluster, never at random; no topic in two splits [S topic-
   disjoint protocol]. Default train 50 / val_pareto 15 / val_select 10 /
   test 25 [ours]. val_pareto goes to GEPA; val_select is never given to any
   optimizer and is used only to pick finalists [S harness elicitation:
   separate selection set]. DSPy advises the smallest valset that matches the
   task distribution and as large a trainset as possible [S DSPy GEPA source].
P4 Test is frozen in its own folder. Only scripts/eval_test.py reads it; it
   prints aggregates and writes per-case rows to results/test/, which only
   compare_programs.py reads. Count every test look in decisions.md
   ("test looks: n"). Plan for exactly ONE look (S6). [ours]
P5 Metric returns a score plus per-dimension feedback text, not one scalar
   (collapsing it made held-out transfer negative in one study, 2-seed
   ablation: directional) [S topic-disjoint protocol]. Exceptions inside the
   metric -> "error": true, because Evaluate scores them as failure_score
   (0.0) silently [S DSPy Evaluate; checked on 3.5.0].
P6 LLM judge: validate against human labels on a sample. A judge from another
   model family is NOT enough: optimized wrong answers fooled cross-family and
   larger judges [S self-play judge]. Make the judge answer first, then grade;
   keep a deterministic or reference-based audit with veto power and a few
   canary cases no honest prompt can pass [S judge-not-oracle].
P7 Selection bias: the best val score after a search is optimistic. Never use
   it as evidence. Accept only on data the search never saw (val_select for
   picking, test for accepting). Log in decisions.md the number of GEPA runs,
   proposed candidates (len(result.candidates)) and metric calls. [ours,
   same rule as ml-workflow-router C6]
P8 --n-candidates = number of finalists compared on the test split (at most 3),
   NOT the number of trials, seeds or GEPA candidates. Bonferroni with a huge
   N makes every interval useless. [ours]
P9 Variance: at least 3 optimizer seeds (seed= set explicitly; default 0)
   [S topic-disjoint protocol]; report mean and spread; if the spread across
   seeds exceeds --min-gain, run 5 seeds [S MAGE recommends >= 5]. Run every
   evaluated case 3 times with cache=False (or a distinct rollout_id with
   temperature > 0) and average per case. [ours]
P10 Strong baselines: compare against (a) the minimal baseline AND (b) a
   carefully hand-written prompt; fixed good scaffolds beat reflective
   optimizers with ~30 training examples in one study [S MAGE]. Also report a
   stronger reference (bigger model or higher effort) [S harness elicitation].
P11 Generality: no answers, names, numbers or label phrases from the data in
   the prompt. The reflection LM sees train labels through feedback, so the
   reviewer runs an n-gram overlap check of the prompt against train labels.
   [ours]
P12 Reproducibility: pin dspy, gepa, provider SDK and model versions; save
   seeds, budgets, adapter name and dspy.inspect_history() samples. DSPy 3.5
   changed default prompts (re-evaluate after any upgrade) [S DSPy 3.5.0
   release notes].
P13 decisions.md for every choice (alternatives, evidence file + numbers,
   reason) incl. REJECT/INCONCLUSIVE; report.html built by a script, no
   hand-typed numbers. Never change test cases or labels without telling the
   user. [ours]

## Stages
S1 Provider and schema check (before any tuning)
- Read current provider docs (web, not memory): which of thinking/effort,
  temperature, top_p, max tokens work, are ignored or rejected (e.g. Claude
  Sonnet 5 ignores temperature/top_p/top_k; adaptive thinking; effort is the
  dial [S OpenRouter migration]). Structured output mode and supported JSON-
  schema keywords. Cite pages in decisions.md.
- Adapter: DSPy 3.5.0 default is XMLAdapter [S DSPy 3.5.0 notes]. In our
  dummy-LM check on 3.5.0, XMLAdapter sent Signature instructions, OutputField
  desc and enum values but dropped the Pydantic class docstring, nested field
  descriptions, examples and ge/le; ChatAdapter and JSONAdapter sent all of
  them. [ours, measured] Confirm with one real call + inspect_history().
- Schema text reaches the model -> tune it as a separate component
  (schema_descriptions.json, one file = one candidate). It does not -> all
  rules in Signature instructions; Pydantic for types/enums/structure only.
S2 Baseline + Stage A: build Signature + Module; score minimal and hand-written
  baselines on val (not test). Run the baseline on train, analyse failures
  with code, write a rule list citing measured counts -> one candidate.
  (Inspired by CASD; its ~$1.60/prompt is the paper's figure, not ours
  [S CASD].)
S3 Stage B: dspy.GEPA(metric, reflection_lm=strong LM, auto="light", seed=k)
  .compile(program, trainset=train, valset=val_pareto), from the baseline and
  from the Stage A candidate, k in 3 seeds. auto light/medium/heavy = 6/12/18
  candidates [S DSPy GEPA in depth]. The optimizer agent sees only aggregate
  scores. Note: GEPA re-evaluates val_pareto many times; its val score is
  biased (P7).
S4 Select + accept: score all candidates on val_select once; pick at most 3
  finalists. Reviewer checks memorized content, length/token cost,
  topic-specific rules, P11 overlap. Do NOT open test yet if S5 will run.
S5 Configuration (prompt fixed): only settings that work (S1). Each on
  val_select (or a fresh val block), 3 repeats, cost incl. thinking tokens,
  latency. Reference = best score. For each cheaper setting:
  compare_programs.py ref.json cheap.json --noninferior-margin 0.01
  --n-candidates <number of cheaper settings compared>. Pick the cheapest
  NON_INFERIOR. Cascade: cheapest first, escalate on a failed check; tune the
  rule on val, report escalation share. Laddering matched fixed top effort at
  lower cost for most proprietary models but needs a reliable verifier
  [S effort economics]. Native n>1 requests may bill input tokens per sample
  [S DSPy 3.4.0 notes]. One module = one setting for multi-step programs.
S6 Frozen test, once: baseline vs each finalist under its chosen setting:
  compare_programs.py base.json final.json --min-gain 0.02
  --n-candidates <finalists>. ACCEPT only. INCONCLUSIVE: say so; estimate
  extra topics needed as topics x (mde / (expected_gain - min_gain))^2
  [ours, rough]. Also NON_INFERIOR vs the reference setting and cost_ratio.
  Report errors, train-to-test gap, seed spread, per-topic aggregates (info
  only). If test must be looked at again, add new real cases first.
S7 Report + new data: scripts/make_report.py -> report.html (one-line result,
  before/after, score-vs-cost chart, why-table, rejected options, limits,
  rerun commands). New data: keep the original test share and topic grouping,
  itemized rule edits, re-run all, list regressions, log results.csv.

## Without DSPy
Same P-rules. Stage B: standalone `pip install gepa` with a custom adapter
[S GEPA repo], or an agent loop: propose a prompt edit from failed train
cases, score on val_pareto, keep a small Pareto set per topic, stop at a
fixed budget. Write rows {id, topic, score, error, cost} yourself; S5-S6 are
identical. [ours]

## Scripts
- scripts/compare_programs.py: paired, topic-clustered bootstrap; ACCEPT /
  REJECT / INCONCLUSIVE, NON_INFERIOR / INFERIOR; flags --min-gain,
  --n-candidates, --noninferior-margin. Every row MUST carry "topic"; with
  fewer than ~20 topics the interval is too narrow (warn) [ours].
- tests/sim.py, tests/sim_cfg.py: synthetic checks of the script only.
- The agent writes eval_test.py and make_report.py per project.
- Full agent prompt: agent_prompt.txt.
