#!/usr/bin/env python3
"""Build an Excel report from the iteration log (iteration_log.py).

  python build_report_xlsx.py --log iterations.jsonl --out report.xlsx \
      --title "Ticket-routing prompt" --open-item "R7 still fails on dates"

Run it at the end of every session, even if tuning stopped before a full
pass. It only reads the log (and the run files named in it, for failure
reasons); nothing is typed by hand. A value that was not measured shows
"n/a", never an invented number.

Sheets:
  Summary          title, headline, progression table + chart, one sentence
                   per iteration, open items
  Iterations       every log field per iteration
  Changes          file, change and reason per iteration
  Results          latest mean per case
  Row progression  mean per case per iteration (green 1.0, amber, red < 0.5)
  Failures         cases below 1.0 per iteration, with reasons if the run
                   file still exists

Needs openpyxl (pip install openpyxl). Check the report against the log
before you send it.
"""
import argparse
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from iteration_log import drops_for, read_log  # noqa: E402

try:
    from openpyxl import Workbook
    from openpyxl.chart import LineChart, Reference
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("openpyxl is missing: pip install openpyxl")

NA = "n/a"
GREEN = PatternFill("solid", fgColor="C6EFCE")
AMBER = PatternFill("solid", fgColor="FFEB9C")
RED = PatternFill("solid", fgColor="FFC7CE")
HEAD = PatternFill("solid", fgColor="D9E1F2")
BOLD = Font(bold=True)
COMPARABLE = ("baseline", "full", "verify")   # whole-set runs only
UNDONE = ("reverted", "rejected")
LOG_DIR = "."


def header(ws, row, names):
    for c, n in enumerate(names, 1):
        cell = ws.cell(row=row, column=c, value=n)
        cell.font, cell.fill = BOLD, HEAD


def widths(ws, ws_widths):
    for i, w in enumerate(ws_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def reasons_for(entry):
    """Distinct failure reasons from the run file, if it still exists."""
    for path in (entry.get("run_file_abs"), entry.get("run_file"),
                 os.path.join(LOG_DIR, entry.get("run_file") or "")):
        if path and os.path.isfile(path):
            break
    else:
        return {}
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    out = {}
    for r in rows:
        if r.get("feedback") and float(r["score"]) < 1.0:
            out.setdefault(r["id"], Counter())[str(r["feedback"])[:120]] += 1
    return {k: "; ".join(f"{t} (x{n})" for t, n in c.most_common(3))
            for k, c in out.items()}


def fill_for(m):
    if m is None:
        return None
    return GREEN if m >= 1 - 1e-9 else RED if m < 0.5 else AMBER


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--log", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="Prompt tuning report")
    ap.add_argument("--open-item", action="append", default=[])
    a = ap.parse_args()

    global LOG_DIR
    LOG_DIR = os.path.dirname(os.path.abspath(a.log))
    log = read_log(a.log)
    if not log:
        sys.exit("log is empty")
    drops = drops_for(log)
    wb = Workbook()

    # ---- Summary
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = a.title
    ws["A1"].font = Font(bold=True, size=14)
    whole = [e for e in log if e["kind"] in COMPARABLE
             and e.get("outcome") not in UNDONE and e["mean"] is not None]
    if len(whole) >= 2:
        first, last = whole[0], whole[-1]
        head = (f"Whole-set mean {first['mean']:.3f} (iteration "
                f"{first['n']}) -> {last['mean']:.3f} (iteration "
                f"{last['n']}), change {last['mean'] - first['mean']:+.3f}.")
    elif whole:
        head = f"One whole-set run so far: mean {whole[0]['mean']:.3f}."
    else:
        head = "No whole-set run in the log yet."
    total_drops = sum(len(d) for d in drops)
    head += (f" Cases that got worse at some point (candidate regressions, "
             f"confirm by rerun): {total_drops}. Means leave out "
             "infrastructure-error trials; see the errors column.")
    ws["A2"] = head
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A2:I2")
    ws.row_dimensions[2].height = 45

    names = ["n", "date", "kind", "label", "trials", "errors", "mean",
             "drops", "outcome"]
    header(ws, 4, names)
    for i, (e, d) in enumerate(zip(log, drops), 5):
        vals = [e["n"], e["date"], e["kind"], e["label"], e["trials"],
                e["errors"], NA if e["mean"] is None else e["mean"],
                len(d), e.get("outcome") or NA]
        for c, v in enumerate(vals, 1):
            ws.cell(row=i, column=c, value=v)
    last_row = 4 + len(log)

    # chart of whole-set runs only: a stress run covers a subset of cases
    ws["K4"] = "Whole-set runs (chart data)"
    ws["K4"].font = BOLD
    ws["K5"] = "n"
    ws["L5"] = "mean"
    for r, e in enumerate(whole, 6):
        ws.cell(row=r, column=11, value=e["n"])
        ws.cell(row=r, column=12, value=e["mean"])
    if len(whole) >= 2:
        ch = LineChart()
        ch.title, ch.y_axis.title, ch.x_axis.title = (
            "Mean score per whole-set run", "mean", "iteration")
        ch.y_axis.scaling.min, ch.y_axis.scaling.max = 0, 1
        ch.add_data(Reference(ws, min_col=12, min_row=5,
                              max_row=5 + len(whole)), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=11, min_row=6,
                                    max_row=5 + len(whole)))
        ch.height, ch.width = 7, 14
        ws.add_chart(ch, f"A{last_row + 3}")
        sent_row = last_row + 19
    else:
        sent_row = last_row + 3

    ws.cell(row=sent_row, column=1, value="What happened").font = BOLD
    for k, (e, d) in enumerate(zip(log, drops), sent_row + 1):
        mean = "n/a" if e["mean"] is None else f"{e['mean']:.3f}"
        text = (f"Iteration {e['n']} ({e['kind']}): {e['label']}. Mean "
                f"{mean} over {e['trials']} trials, {e['errors']} "
                f"errors, {len(d)} cases dropped. Outcome: "
                f"{e.get('outcome') or NA}.")
        ws.cell(row=k, column=1, value=text)
    k = sent_row + len(log) + 2
    ws.cell(row=k, column=1, value="Open items").font = BOLD
    items = a.open_item or [NA]
    for j, it in enumerate(items, k + 1):
        ws.cell(row=j, column=1, value=it)
    widths(ws, [6, 12, 10, 34, 8, 8, 8, 8, 14, 3, 10, 8])

    # ---- Iterations
    ws = wb.create_sheet("Iterations")
    cols = ["n", "date", "kind", "label", "run_file", "model", "prompt_hash",
            "repeats", "cases_n", "trials", "errors", "mean", "targets",
            "outcome", "notes", "updated_cases"]
    header(ws, 1, cols)
    for r, e in enumerate(log, 2):
        for c, k in enumerate(cols, 1):
            v = e.get(k)
            if isinstance(v, list):
                v = ", ".join(v)
            ws.cell(row=r, column=c, value=v if v not in (None, "") else NA)
    widths(ws, [5, 12, 10, 30, 34, 16, 16, 8, 8, 8, 8, 8, 24, 14, 40, 20])

    # ---- Changes
    ws = wb.create_sheet("Changes")
    header(ws, 1, ["iteration", "file", "change", "reason"])
    r = 2
    for e in log:
        for ch in e.get("changes") or []:
            for c, v in enumerate([e["n"], ch.get("file"),
                                   ch.get("change"), ch.get("reason")], 1):
                ws.cell(row=r, column=c, value=v or NA)
            r += 1
    if r == 2:
        ws.cell(row=2, column=1, value="no changes logged")
    widths(ws, [10, 26, 40, 50])

    # ---- Results (latest mean per case) and Row progression
    ids = []
    for e in log:
        for i in e["cases"]:
            if i not in ids:
                ids.append(i)
    ws = wb.create_sheet("Results")
    header(ws, 1, ["case", "latest mean", "from iteration"])
    for r, i in enumerate(ids, 2):
        last = next(e for e in reversed(log) if i in e["cases"])
        ws.cell(row=r, column=1, value=i)
        c = ws.cell(row=r, column=2, value=last["cases"][i])
        c.fill = fill_for(c.value)
        ws.cell(row=r, column=3, value=last["n"])
    widths(ws, [28, 12, 14])

    ws = wb.create_sheet("Row progression")
    header(ws, 1, ["case"] + [f"it {e['n']} ({e['kind']})" for e in log])
    for r, i in enumerate(ids, 2):
        ws.cell(row=r, column=1, value=i)
        for c, e in enumerate(log, 2):
            m = e["cases"].get(i)
            cell = ws.cell(row=r, column=c, value=m if m is not None
                           else None)
            if m is not None:
                cell.fill = fill_for(m)
    widths(ws, [28] + [14] * len(log))
    ws.freeze_panes = "B2"

    # ---- Failures
    ws = wb.create_sheet("Failures")
    header(ws, 1, ["iteration", "case", "mean", "reasons"])
    r = 2
    for e in log:
        why = reasons_for(e)
        for i, m in sorted(e["cases"].items()):
            if m < 1 - 1e-9:
                for c, v in enumerate([e["n"], i, m, why.get(i, NA)], 1):
                    ws.cell(row=r, column=c, value=v)
                r += 1
    if r == 2:
        ws.cell(row=2, column=1, value="no failing case in any iteration")
    widths(ws, [10, 28, 8, 90])

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    wb.save(a.out)
    print(f"wrote {a.out}: {len(log)} iterations, {len(ids)} cases")


if __name__ == "__main__":
    main()
