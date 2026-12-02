# Prompt tuning workflow (DSPy + coding agent)

- `SKILL.md`: the skill (router, rules P1-P23, stages S1-S7 with S1b dataset-from-requirements and S2b rule design) for a coding agent.
- `index.html`: the explainer page (optimizer comparison and the tuning workflow). Open it in a browser.
- `agent_prompt.txt`: the general prompt to give a coding agent. Edit only the `[TASK]` part.
- `scripts/compare_programs.py`: paired, topic-clustered bootstrap test. Decides ACCEPT / REJECT / INCONCLUSIVE, and NON_INFERIOR / INFERIOR for cheaper settings. Needs `numpy`.
- `scripts/measure_runs.py`: runs cases x repeats through your own runner function (no DSPy needed), retries transient errors, keeps errors apart from prompt failures, writes rows for `compare_programs.py`.
- `scripts/iteration_log.py`: one log entry per run; `show` lists every case that got worse since an earlier run.
- `scripts/build_report_xlsx.py`: Excel report from the iteration log (summary with chart, changes, per-case progression, failures). Needs `openpyxl`.
- `scripts/to_rows.py`: turns CSV/JSONL results of any other harness into rows for `compare_programs.py`. See `docs/integration.md` for plugging the statistics into a harness you already have.
- `scripts/lint_prompt.py`: finds soft words, duplicate or missing rule IDs and wording copied from test cases in a prompt.
- `scripts/judge_agreement.py`: agreement and kappa of an LLM judge against human labels, plus canary cases that must fail.
- `examples/`: a fake runner and a few cases, to try the scripts without a model.
- `tests/`: synthetic simulations of the statistics script (not real model results) and smoke tests of the scripts above (`python tests/check_harness.py`, `python tests/check_to_rows.py`, `python tests/check_report.py`, `python tests/check_tools.py`, `python tests/sim.py`, `python tests/sim_cfg.py`).

```
python scripts/compare_programs.py baseline.json candidate.json --min-gain 0.02 --n-candidates 2
python scripts/compare_programs.py best.json cheaper.json --noninferior-margin 0.01 --n-candidates 5
```

