"""
Measure the input check on whole pictures, the way the app sees them: what share of real smear photos are accepted, and
what share of pictures that are not smears (cars, faces, anything) are refused, and by which layer.

It runs the finished pipeline (services/pipeline.py) exactly as the server does, so run it where the models and
models/ood_stats.npz are (the Azure server, or any machine that has the repo with its models).

Usage, from src/app/backend:

    python ../../evaluation/input_gate_check.py \
        --smear "Mendeley=<folder of Mendeley photos>" --smear "CRIC test=<folder of CRIC test photos>" \
        --other "Cars=<folder of car pictures>" --other "Other=<folder of anything else>" \
        [--per-folder 40] [--csv input_gate_results.csv]

Each folder is searched recursively for images and sampled at random with seed 42. A folder is given as NAME=PATH.
--smear folders should hold real Pap smear photos (the answer you want is "accepted"). --other folders should hold
pictures that are not smears (the answer you want is "refused"). A photo can take up to a few minutes on a CPU.

The summary table at the end is in the form used in Chapter 4 of the report.
"""

import argparse
import csv
import glob
import os
import random
import sys
import time

sys.path.insert(0, os.getcwd())
from services import pipeline                                  # noqa: E402  (src/app/backend)

EXT = ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.tif", "*.tiff", "*.webp")


def sample(folder, n):
    files = sorted(f for e in EXT for f in glob.glob(os.path.join(folder, "**", e), recursive=True))
    random.Random(42).shuffle(files)
    return files[:n]


def outcome(result):
    """accepted, or which part of the check refused the picture."""
    err = result.get("error")
    if not err:
        return "accepted"
    if err.startswith("Not graded. This does not look"):
        return "refused: unlike training cells (layer 2)"
    if err.startswith("Not graded."):
        return "refused: basic image check (layer 1)"
    if "no cells" in err.lower():
        return "refused: detector found no cells"
    return "error: " + err[:60]


def split(spec):
    name, _, path = spec.partition("=")
    return (name, path) if path else (os.path.basename(spec.rstrip("/\\")), spec)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--smear", action="append", default=[], help="NAME=folder of real smear photos (repeatable)")
    ap.add_argument("--other", action="append", default=[], help="NAME=folder of pictures that are not smears (repeatable)")
    ap.add_argument("--per-folder", type=int, default=40)
    ap.add_argument("--csv", default="input_gate_results.csv")
    a = ap.parse_args()
    if not (a.smear or a.other):
        ap.error("give at least one --smear or --other folder")

    rows, t0 = [], time.time()
    for kind, specs in (("smear", a.smear), ("other", a.other)):
        for spec in specs:
            name, folder = split(spec)
            for f in sample(folder, a.per_folder):
                r = pipeline.PIPELINE.analyze(open(f, "rb").read())
                rows.append({"set": name, "kind": kind, "file": os.path.basename(f), "outcome": outcome(r),
                             "grade": r.get("predicted_class"), "confidence": round(r.get("confidence") or 0, 3)})
                print(f"{len(rows):4d}  {name:14s} {rows[-1]['outcome']:44s} {time.time() - t0:5.0f}s", flush=True)
    if not rows:
        sys.exit("no images found")
    with open(a.csv, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{'Set':16s}{'Kind':8s}{'Pictures':>9s}{'Accepted':>10s}{'Refused':>9s}   by layer 1 / layer 2 / no cells")
    for name in dict.fromkeys(r["set"] for r in rows):
        sub = [r for r in rows if r["set"] == name]
        n_acc = sum(r["outcome"] == "accepted" for r in sub)
        by = [sum(r["outcome"].startswith(p) for r in sub) for p in ("refused: basic", "refused: unlike", "refused: detector")]
        print(f"{name:16s}{sub[0]['kind']:8s}{len(sub):9d}{n_acc:10d}{len(sub) - n_acc:9d}   {by[0]} / {by[1]} / {by[2]}")
    print(f"\nPer-picture results are in {a.csv}")


if __name__ == "__main__":
    main()
