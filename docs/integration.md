# Plugging the statistics into a harness you already have

You do not have to replace your test harness. `compare_programs.py` only
needs one thing from it: the result of each case, grouped by topic.

## 1. What to export

One row per case or per trial:

| field | meaning |
|---|---|
| `id` | the case id (repeat runs of one case share it) |
| `topic` | the group the case belongs to |
| `score` | 0..1 (1 = pass). Several rows with the same id are averaged |
| `error` | true if the trial failed because of the infrastructure (timeout, 429, TLS), not the prompt |
| `cost` | optional, per call |

If your harness writes CSV or JSONL, `scripts/to_rows.py` makes the rows:

```
python scripts/to_rows.py trials.csv --id-col case --passed-col ok \
    --topic-col source --out results/test/baseline.json
python scripts/to_rows.py counts.jsonl --id-col id --passes-col passes \
    --trials-col n --topic-regex '^([A-Za-z]+)-' --out base.json
```

If it only keeps counts per case (passes out of trials), use
`--passes-col` and `--trials-col`: the score is passes / trials.

## 2. Choose the topic with care

Cases written from the same requirement, document or customer problem are
alike: if the prompt fixes one, it usually fixes its siblings. Counting
them as independent makes every interval too narrow. Use the source the
case was written from as its topic (a requirement ID, a document, a
scenario family). Rules of thumb:

- at least ~20 topics, or the script warns that the interval is too narrow;
- repeats of one case do not count as new cases;
- a case with no natural source gets a topic of its own.

## 3. Compare

```
python scripts/compare_programs.py baseline.json candidate.json \
    --min-gain 0.02 --n-candidates 2
```

`--n-candidates` is the number of finalists you compare on this split, not
the number of tuning trials. ACCEPT means the whole (1 - 0.05/n) interval of the
paired gain is above `--min-gain`, where n is `--n-candidates`.

## 4. What must stay true (or the numbers mean nothing)

- The candidate was chosen on other data than the data you compare on.
  If your harness picks the winner on train and also computes its p-value
  on train, that p-value is optimistic: accept on a split the search never
  saw.
- A holdout that is looked at after every tuning round stops being
  unseen. Keep a frozen test for a single acceptance look; use paraphrase
  and regression sets (new wordings, old cases) as validation in between.
- Error trials are rerun and reported on their own line. They are not
  evidence about the prompt. Mark infrastructure errors (timeouts, 429/5xx)
  with `error_kind: infrastructure` (`to_rows.py --error-col` does it; use
  `--status-col` to skip cases that are not confirmed); `compare_programs.py`
  leaves them out of the means. Refill them with
  `measure_runs.py --rerun-errors FILE`; `--aggregate-only` keeps per-case
  text out of the result file.
- Store the prompt hash and model with every result file
  (`measure_runs.py --prompt-file` does it).

## 5. Try it without a model

```
python scripts/measure_runs.py --cases examples/cases.jsonl \
    --runner examples.demo_runner:run --repeats 5 --workers 4 \
    --setting demo --prompt-file examples/prompt.txt --out results/demo/run1.json
python scripts/iteration_log.py add --log results/demo/iterations.jsonl \
    --kind baseline --label "demo run" --run results/demo/run1.json
```

(run from the repository root; `examples/demo_runner.py` is a fake runner,
replace it with your own).
