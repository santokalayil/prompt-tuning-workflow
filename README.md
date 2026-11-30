# Prompt tuning workflow (DSPy + coding agent)

- `SKILL.md`: the skill (router, rules P1-P13, stages S1-S7) for a coding agent.
- `index.html`: the explainer page (optimizer comparison and the tuning workflow). Open it in a browser.
- `agent_prompt.txt`: the general prompt to give a coding agent. Edit only the `[TASK]` part.
- `scripts/compare_programs.py`: paired, topic-clustered bootstrap test. Decides ACCEPT / REJECT / INCONCLUSIVE, and NON_INFERIOR / INFERIOR for cheaper settings. Needs `numpy`.
- `tests/`: synthetic simulations of the script (not real model results).

```
python scripts/compare_programs.py baseline.json candidate.json --min-gain 0.02 --n-candidates 2
python scripts/compare_programs.py best.json cheaper.json --noninferior-margin 0.01 --n-candidates 5
```

No secrets or company data are in this repository.
