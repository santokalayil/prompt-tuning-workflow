"""A fake runner for trying the scripts without any model.

Replace the body of run() with a call to your prompt or program and return
a score. A real runner gets one case (dict) and returns a number, a bool or
{"score": ..., "cost": ..., "feedback": "why it failed"}.
"""
import random

KEYWORDS = {"refund_request": ("send back", "money back"),
            "billing_issue": ("charged", "invoice"),
            "tracking": ("where is",),
            "policy_question": ("how long", "can you ship")}


def run(case):
    text = case["input"].lower()
    guess = next((label for label, words in KEYWORDS.items()
                  if any(w in text for w in words)), "unknown")
    if random.random() < 0.05:      # a little noise, like a real model
        guess = "unknown"
    ok = guess == case["expected"]
    return {"score": 1.0 if ok else 0.0, "cost": 0.0004,
            "feedback": None if ok else f"{case['rule']}: got {guess}"}
