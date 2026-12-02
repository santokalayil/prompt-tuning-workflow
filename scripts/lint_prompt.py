#!/usr/bin/env python3
"""Lint a prompt file before and after tuning (P14, P17-P19, P11).

  python lint_prompt.py --prompt prompt.txt
  python lint_prompt.py --prompt prompt.txt --cases train.jsonl \
      --fields input,expected --ngram 5

Checks
  1. Soft words that make a rule vague: consider, try, may, might, also,
     similar, roughly, usually, perhaps, possibly, generally, typically,
     "if appropriate". Reported with line numbers.
  2. Rule IDs: a line that starts with R<number> defines a rule; the same
     ID defined twice is reported; if the prompt has no rule IDs at all,
     that is reported (P17).
  3. Leaked data: any run of --ngram consecutive words (default 5) from a
     value of the chosen --fields in the cases file that also appears in
     the prompt. Use free-text fields (inputs, free-text expected values).
     Values shorter than --ngram words are skipped, because enum labels
     and field names legitimately appear in a prompt. Run it on the train
     cases at the review step, and on every case before the test (P11,
     P19).

Exit code 1 if anything is reported, so it can gate a commit or a run.
It finds candidates; a human decides whether each one is a real problem.
"""
import argparse
import json
import re
import sys

SOFT = ["consider", "try", "may", "might", "also", "similar", "roughly",
        "usually", "perhaps", "possibly", "generally", "typically",
        "if appropriate"]


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def flatten(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from flatten(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from flatten(x)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--cases", help="JSONL cases file")
    ap.add_argument("--fields", default="input,expected",
                    help="comma-separated case fields to check for leaks")
    ap.add_argument("--ngram", type=int, default=5)
    a = ap.parse_args()

    with open(a.prompt, encoding="utf-8") as f:
        lines = f.read().splitlines()
    found = 0

    rx = re.compile(r"\b(" + "|".join(re.escape(w) for w in SOFT) +
                    r")\b", re.I)
    for n, line in enumerate(lines, 1):
        for m in rx.finditer(line):
            print(f"{a.prompt}:{n}: soft word {m.group(1)!r}: "
                  f"{line.strip()[:80]}")
            found += 1

    ids = {}
    for n, line in enumerate(lines, 1):
        m = re.match(r"\s*[-*#>\s]*(R\d+)\b", line)
        if m:
            if m.group(1) in ids:
                print(f"{a.prompt}:{n}: rule ID {m.group(1)} already "
                      f"defined on line {ids[m.group(1)]}")
                found += 1
            else:
                ids[m.group(1)] = n
    if not ids:
        print(f"{a.prompt}: no rule IDs (R1, R2, ...) found (P17)")
        found += 1

    if a.cases:
        pw = words("\n".join(lines))
        grams = {}
        for i in range(len(pw) - a.ngram + 1):
            grams.setdefault(tuple(pw[i:i + a.ngram]), i)
        shown = 0
        with open(a.cases, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                c = json.loads(line)
                for fld in a.fields.split(","):
                    for text in flatten(c.get(fld, "")):
                        w = words(text)
                        for i in range(len(w) - a.ngram + 1):
                            g = tuple(w[i:i + a.ngram])
                            if g in grams:
                                found += 1
                                if shown < 20:
                                    print(f"leak: case {c.get('id')} field "
                                          f"{fld!r} shares {a.ngram} words: "
                                          f"'{' '.join(g)}'")
                                    shown += 1
                                break
        if found and shown == 20:
            print("(only the first 20 leaks are listed)")
    print(f"{found} finding(s)")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
