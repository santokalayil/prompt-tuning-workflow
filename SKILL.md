---
name: prompt-tuning-workflow
description: Tune and evaluate an LLM prompt or DSPy program (instructions, schema text, optimizer, thinking/effort, model, cascade) with a frozen topic-disjoint test and a paired cluster-bootstrap acceptance test. Use when a prompt, DSPy Signature/Module or LLM configuration is the thing being improved.
---

# Prompt tuning workflow (router)

Tags: [S name] = a published source or documentation page named in the tag
(look it up before quoting it; the Sources list on index.html covers only the
optimizer comparison). [ours] = our own rule or threshold, not taken from a
source.
If the thing being trained is a model on data (not a prompt), use ml-workflow-router.

## Step 0: route
State, or ask for: one example (input -> expected output); what "good" means;
which error costs more; real vs synthetic data; how cases group into topics;
provider + model; budget per call; whether a deterministic check of the
answer exists (code, exact answer, schema validator).
- DSPy available -> stages S1-S6 below with dspy.GEPA.
- No DSPy -> same stages; replace S3 by "Without DSPy" at the end.
- Only a cost/latency question (prompt is fixed) -> P1-P10, then S5 only.
- Cases come from requirements, tickets or specs -> S1b before S2.
- Goal is fine-tuning weights -> out of scope; say so.
- Every prompt edit, in every route: P14 first.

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
   ("test looks: n"). Plan for exactly ONE look (S6). Run it with
   measure_runs.py --aggregate-only (totals only, no feedback stored), never
   open the result file, never log test runs in iteration_log.py. [ours]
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
P8 --n-candidates = the number of candidates compared on this data: finalists
   on the test split (at most 3), or cheaper settings in S5. NOT the number of
   trials, seeds or GEPA candidates. Bonferroni with a huge N makes every
   interval useless. [ours]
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
P14 Contradiction check first: before any prompt edit, search the whole
   prompt, its other sections, examples, word lists, schema field order and
   descriptions, and post-processing code for statements that conflict with
   the change. Settle each conflict in writing by rewriting the sentence,
   never by adding an exception beside it. After the edit run the new case
   AND every earlier case: anything that passed before must still pass, and
   any drop, even by one run, is listed. A drop is only a candidate: rerun
   that case 15-25 times (P15) to tell noise from a real regression. A
   confirmed regression means the change is not accepted. "Every earlier
   case" means train and check-set cases (P22), never the test split. [ours]
P15 Repeats: repeats reduce noise per case; they do not add cases. Sample
   size is the number of cases and topics, and the interval is clustered by
   topic. Whole set: 3 repeats, cache off, and 3-4 whole-set passes while
   iterating (one pass can hide a row that fails 40% of the time). A failing
   family: 15-25 repeats. A case at risk: 30. [ours]
P16 Owner per rule: model (understanding language) or code (matching,
   ordering, counting, deriving labels, building the reply). Deterministic
   work goes to code, and a code rule cannot be fixed with prompt text. Stop
   rule: after 3 single-change rounds with no gain on a failure family, stop,
   report the family, and propose moving the rule to code. Known problems are
   batched into one iteration only if they touch the same prompt and the real
   cause of each (prompt, word list or code) has been checked. [ours]
P17 Rule table: one rule = one statement = one ID (R1, R2, ...). Columns:
   ID, exact text, source, owner (model/code), rows that test it. The same
   IDs appear in the prompt, in the dataset "rule" column and in the
   iteration log. [ours]
P18 Wording: exact imperatives (must, must not, only if); no soft words
   (consider, try, may, might, also, similar, roughly, usually, if
   appropriate). Define every term and output field; give a derivation
   table for derived fields; close the output space (enums, required
   fields, null or empty per branch); write down precedence, order,
   duplicates and missing-data rules; label every input block and say
   whether list order matters. Use positive wording, one rule per statement,
   no negation of a negation. Unconfirmed rules stay out of the production
   prompt or sit in one marked block that can be deleted. [ours]
P19 Examples illustrate, never define. Each is unambiguous, follows every
   rule, names its rule ID, and a negative example is added where
   over-application is possible. Few and varied; add one only for a
   measured failure family. Never reuse a dataset input or expected value.
   One noun in an example can pull the model, in either direction: use
   nouns no case uses and state the rule for both directions. [ours]
P20 Evidence first: where it helps, add a structured-output field that makes
   the model write the evidence (a count, a list) before the decision
   fields. First check what reaches the model (S1): a class docstring is part
   of the prompt only if the adapter sends it; keep developer notes in code
   comments, and when a test subclass overrides the class, set its docstring
   on purpose. [ours]
P21 Harness before prompt: when a case fails, check the case first (fixture,
   stale expectation, quoting in YAML/JSON, encoding damage), then the
   metric, then the prompt. Timeouts, 429 and connection/TLS drops are not
   prompt failures: keep them as errors, rerun, report them separately, and
   lower the worker count instead of switching off certificate checks.
   [ours]
P22 Regression and paraphrase sets (the "check set"): compare old and new per
   case, not only totals. Cases changed on purpose are updated and listed, not
   counted as regressions. For every rule you touch write a paraphrase set
   (new wordings never used while tuning) and run it at 30 repeats. The check
   set (paraphrase and regression cases) is separate from val_pareto and
   val_select, may share topics with train, may be read per case (the
   optimizer agent still sees only aggregates), is a must-not-regress gate
   only, is never evidence for selecting or accepting a prompt (P7), and is
   never given to an optimizer. Only the frozen test is one look (P4). A
   rewrite that changes the output shape can drop an old rule silently:
   restate the old rule in the new vocabulary at the decision step and in
   the field description, and rerun the suspect family at 40-60 repeats (one
   15-repeat run can hide a small drop). [ours]
P23 One prompt version per run: store a hash of the rendered prompt, the
   model, deployment, settings and library versions with every result file
   (scripts/measure_runs.py stores the hash of --prompt-file plus --model,
   --setting and --meta; for a DSPy program save the rendered prompt or the
   program to a file and pass it as --prompt-file). Never edit the prompt or
   working code, or stash changes, while runs are in flight (with no run
   active it is fine). Read the TOTAL line of a run, not only rows below
   100%. [ours]
P24 Autonomy: do not stop to ask about expected results, close calls or a
   stalled round. Decide from the sources, label a case you cannot confirm
   exploratory (never tune toward a guess), and report close calls and best
   numbers in the final answer. Ask only about things that cannot be undone;
   never change labels or test cases without telling the user (P13). [ours]
P25 Apply the winner: put the final text into the real prompt file, keeping
   its line endings and layout; run the project's own tests with and without
   the change and compare the failure counts; restart any process that loads
   the prompt at start-up; do not change production code while measuring (if
   a rule moves to code, say so); do not commit or push unless asked; explain
   the trade-off before a wider design change. [ours]
P26 Results files: expected and actual values stay apart; excluded and
   exploratory cases carry an explicit status and are never reported as a
   confirmed pass (measure_runs.py runs only status "confirmed" unless
   --all-status); store date, repeats, totals, model and prompt hash. Load
   YAML with a safe loader. [ours]

## Stages
S1 Provider and schema check (before any tuning)
- Read current provider docs (web, not memory): which of thinking/effort,
  temperature, top_p, max tokens work, are ignored or rejected (e.g. Claude
  Sonnet 5 ignores temperature/top_p/top_k; adaptive thinking; effort is the
  dial [S OpenRouter migration]). Structured output mode and supported JSON-
  schema keywords. Cite pages in decisions.md. Temperature 0 and a fixed seed
  only if the deployment supports them; otherwise rely on repeats.
- Adapter: DSPy 3.5.0 default is XMLAdapter [S DSPy 3.5.0 notes]. In our
  dummy-LM check on 3.5.0, XMLAdapter sent Signature instructions, OutputField
  desc and enum values but dropped the Pydantic class docstring, nested field
  descriptions, examples and ge/le; ChatAdapter and JSONAdapter sent all of
  them. [ours, measured] Confirm with one real call + inspect_history().
- Schema text reaches the model -> tune it as a separate component
  (schema_descriptions.json, one file = one candidate). It does not -> all
  rules in Signature instructions; Pydantic for types/enums/structure only.
S1b Dataset from requirements (when cases come from specs, tickets or
  stories)
- Collect sources with IDs, links, dates and authors: title, description,
  acceptance criteria, relevant comments, parent and linked items,
  screenshots or design references. An image or a comment is not
  authoritative until its source and any conflict with other sources are
  recorded. Use the approved access path; no tokens or secrets in the data
  or notes.
- Keep evidence locally: source notes with the exact requirement text and
  relative links to saved screenshots. Keep verified source and your
  interpretation apart. No customer or unrelated personal data. If an
  attachment cannot be read, say which expectations could not be verified.
- Cases: positive, negative, boundary, ordering and language/wording
  variations. Per case: scenario, input, fixture, expected fields, source
  locator, rule ID, status (confirmed / exploratory / blocked or open
  question / invalid data). measure_runs.py and to_rows.py (--status-col)
  score only "confirmed" cases; the others are counted and listed as skipped.
  Expected values come from the source, never from model output; a confirmed
  expectation is not changed because the model disagrees. Exploratory cases
  never steer tuning. Contradictions stay visible and go to the user.
- Check: every confirmed case has a source and a defensible expectation;
  every significant acceptance criterion has at least one case; a case tests
  what its name says (exact vs fuzzy match); text fields are scanned for
  encoding damage (runs of "?" or U+FFFD) and repaired only from the source.
- Requirements move: refresh them at session start and before accepting a
  prompt. A removed or reversed requirement is not deleted: mark it blocked,
  keep the original expectation with reason and date, and keep run sizes
  (cases_n, trials) in the log so old runs keep their true size.
S2 Baseline + Stage A: build Signature + Module; score minimal and hand-written
  baselines on val (not test). Run the baseline on train, analyse failures
  with code, write a rule list citing measured counts -> one candidate.
  (Inspired by CASD; its ~$1.60/prompt is the paper's figure, not ours
  [S CASD].) Read the failure reasons, group them into failure families, and
  plan one change per family.
S2b Rule design (before the first GEPA run): write the rules as a table
  (P17), give each an owner (P16), apply P18 and P19, run P14 on the whole
  prompt. Lint: soft words, contradictions, examples that reuse dataset
  nouns. Porting check: every rule has an ID, a source, an owner and at
  least one test row.
S3 Stage B: dspy.GEPA(metric, reflection_lm=strong LM, auto="light", seed=k)
  .compile(program, trainset=train, valset=val_pareto), from the baseline and
  from the Stage A candidate, k in 3 seeds. auto light/medium/heavy = 6/12/18
  candidates [S DSPy GEPA in depth]. The optimizer agent sees only aggregate
  scores. Note: GEPA re-evaluates val_pareto many times; its val score is
  biased (P7).
S4 Select: score all candidates on val_select once; pick at most 3 finalists.
  Reviewer checks memorized content, length/token cost, topic-specific rules,
  P11 overlap; scripts/lint_prompt.py re-lints the GEPA output (soft words,
  rule IDs, text copied from train cases) and P14 is run again on it. S4 never
  opens the test split; S6 is the single test look.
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
  topics needed in total = topics x (mde / (expected_gain - min_gain))^2
  [ours, rough]; extra = that minus the current topics. Run with
  measure_runs.py --aggregate-only (P4). Also NON_INFERIOR vs the reference setting and cost_ratio.
  Report errors, train-to-test gap, seed spread, per-topic aggregates (info
  only). If test must be looked at again, add new real cases first.
S7 Report + new data: scripts/make_report.py -> report.html (one-line result,
  before/after, score-vs-cost chart, why-table, rejected options, limits,
  rerun commands). New data: about 80% to train/validation and about 20% to
  test, topics kept together; check new cases for near-duplicates of train
  cases (n-gram overlap); itemized rule edits, re-run all, list regressions,
  log results.csv. Iteration 0 is the baseline and the last run is a
  verification run with no change.
  Iteration log: right after every run append an entry with
  scripts/iteration_log.py add (prompt hash, changes with reasons, outcome),
  not from memory. report.html gets a progression table and the cases that
  dropped. Metrics that were not measured show n/a, never an invented value.
  At the end of every session build the spreadsheet: scripts/build_report_xlsx.py
  reads the log (needs openpyxl; ask the user before installing it) and builds
  Summary, Iterations, Changes, Results, Row progression and Failures sheets;
  check it against the log before sending.

## Without DSPy
Same P-rules. Stage B: standalone `pip install gepa` with a custom adapter
[S GEPA repo], or an agent loop: propose a prompt edit from failed train
cases, score on val_pareto, keep a small Pareto set per topic, stop at a
fixed budget. Write rows {id, topic, score, error, cost} yourself, or
use scripts/measure_runs.py with your own runner function; S5-S6 are
identical. [ours]

## Speed
Independent runs go in parallel; dependent steps stay in order. Model calls
inside one process: a thread pool of about 8-12 workers beats one tool call
per case. Several setups can run at once as separate processes. When the
prompt is rendered on every call, choose the setup per call (for example a
context variable) instead of patching modules at run time. 429 and
connection drops are errors (P21): lower the workers and rerun. Order of
work: whole set 3-4 times, fix the failing family, failing rows 15-25 times,
finish with a whole-set run (P15). Cheap checks first: before a full run, run
one representative case, parse the examples file and render the template. If
you can run sub-agents: start the full run, the stress run, the validation
(parse files, check links, lint, encoding scan) and the documentation in one
message, do not poll, and use one sub-agent per requirement group when
building the dataset.

## Scripts
- scripts/compare_programs.py: paired, topic-clustered bootstrap; ACCEPT /
  REJECT / INCONCLUSIVE, NON_INFERIOR / INFERIOR; flags --min-gain,
  --n-candidates, --noninferior-margin, --exit-code. Every row MUST carry
  "topic"; with fewer than ~20 topics the interval is too narrow (warn). Rows
  with error_kind "infrastructure" are left out of the means (a case left
  with no usable trial stops the script: rerun the errors) [ours].
- scripts/measure_runs.py: run cases x repeats with a thread pool through any
  runner function (thread-safe; gets the case plus "_setting"). Retries
  timeouts, 429s and connection drops; other exceptions are "runner" errors.
  --rerun-errors FILE fills infrastructure errors in place; --aggregate-only
  for the test split; runs only "confirmed" cases unless --all-status; rows
  carry prompt hash, model, --meta, date; prints a TOTAL line.
- scripts/lint_prompt.py: soft words, rule IDs, text copied from cases.
- scripts/judge_agreement.py: LLM judge vs human labels (agreement, kappa,
  canaries that must fail) for P6.
- scripts/iteration_log.py: append one entry per run; `show` prints the
  progression and names every case that got worse since an earlier run.
- scripts/build_report_xlsx.py: Excel report from the iteration log (summary
  with chart, per-iteration sentences, changes, row progression, failures).
- scripts/to_rows.py: CSV/JSONL results of any other harness -> rows for
  compare_programs.py (columns chosen by flags; topic from a column or an id
  pattern). docs/integration.md: how to plug the statistics into a harness you
  already have, and what must stay true. examples/: a fake runner and cases
  to try the scripts without a model.
- tests/sim.py, tests/sim_cfg.py: synthetic checks of the statistics script
  (the non-inferiority rule is slightly liberal at the margin, about 6% false
  NON_INFERIOR with 30 topics against 2.5% nominal).
  tests/check_harness.py, check_tools.py, check_to_rows.py, check_report.py:
  checks of the other scripts (fake runner, no model calls).
- The agent writes eval_test.py and make_report.py per project.
- Full agent prompt: agent_prompt.txt.
