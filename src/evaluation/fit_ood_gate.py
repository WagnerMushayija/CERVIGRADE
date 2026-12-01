"""
Make models/ood_stats.npz: the statistics layer 2 of the input check needs (services/ood.py).

It runs the trained grader over cell crops, collects the 1,280 numbers the last layer reads for each, and stores
(1) the middle of each grade group, (2) how the training cells spread around those middles, and (3) a limit: the 99th
percentile of the distances of cells that were NOT used for the first two. The limit is therefore set on data the
statistics have not seen, and a cell beyond it is called unfamiliar.

The test crops are never used: they stay untouched, so the results in Chapter 4 are not affected.

Usage, from src/app/backend (so the models load the way the app loads them). Two ways to say where the crops are.

  A. On Kaggle, with the CRIC_cropped folder of the "cervigrade-cric-dataset" attached. This rebuilds exactly the
     slide-level 70 / 15 / 15 split the retrain notebook used (seed 42), fits on the training slides and sets the
     limit on the validation slides:

       python ../../evaluation/fit_ood_gate.py --cric-cropped /kaggle/input/<...>/CRIC_cropped \
              --out /kaggle/working/ood_stats.npz --other /kaggle/input/<pictures that are not smears>

  B. Any two folders of crops:

       python ../../evaluation/fit_ood_gate.py --fit <training crops> --held-out <validation crops> --out <file>

A crop folder may hold one sub-folder per grade, in which case each grade gets its own middle, or just images, in
which case all cells are one group. Sub-folders are searched recursively.
--other is optional and may be repeated: pictures of anything else (cars, faces, other microscope stains). They are
not used to build the statistics. They are only used to report how many of them the finished gate would refuse, and
the AUROC against the held-out cells.
"""

import argparse
import glob
import os
import random
import sys

import numpy as np

sys.path.insert(0, os.getcwd())
from services.classifiers import EfficientNetClassifier        # noqa: E402  (src/app/backend)
from services.grading import CLASS_NAMES, MODEL_PATH           # noqa: E402
from services.ood import FeatureGate                           # noqa: E402

EXT = ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.tif", "*.tiff", "*.webp")


def list_images(folder, limit, seed=42):
    files = sorted(f for e in EXT for f in glob.glob(os.path.join(folder, "**", e), recursive=True))
    random.Random(seed).shuffle(files)
    return files[:limit] if limit else files


def group_of(path):
    """The grade of a crop from its folder name (CRIC's folder for healthy cells is "Negative for intraepithelial lesion"). Unknown folders are one group."""
    name = os.path.basename(os.path.dirname(path))
    if name in CLASS_NAMES:
        return CLASS_NAMES.index(name)
    return CLASS_NAMES.index("Negative") if name.lower().startswith("negative") else 0


def cric_split(cropped_dir, seed=42, train_frac=0.7, val_frac=0.15):
    """The retrain notebook's split: whole slides (the part of the file name before the first underscore) go to one side only. Returns training, validation and test crop paths."""
    rows = [(os.path.join(cropped_dir, c, f), f.split("_")[0])
            for c in sorted(os.listdir(cropped_dir)) if os.path.isdir(os.path.join(cropped_dir, c))
            for f in os.listdir(os.path.join(cropped_dir, c))]
    groups = sorted({g for _, g in rows})
    random.Random(seed).shuffle(groups)
    n_train, n_val = round(len(groups) * train_frac), round(len(groups) * val_frac)
    side = {g: "train" for g in groups[:n_train]}
    side.update({g: "val" for g in groups[n_train:n_train + n_val]})
    train = [p for p, g in rows if side.get(g) == "train"]
    val = [p for p, g in rows if side.get(g) == "val"]
    test = [p for p, g in rows if side.get(g) not in ("train", "val")]
    return train, val, test


def features_of(classifier, files, batch=64):
    import cv2
    feats = []
    for i in range(0, len(files), batch):
        crops = []
        for f in files[i:i + batch]:
            img = cv2.imread(f, cv2.IMREAD_COLOR)
            if img is None:
                continue
            h, w = img.shape[:2]
            size = min(200, h, w)                               # the same centred window the grader sees in the app
            top, left = (h - size) // 2, (w - size) // 2
            crops.append(img[top:top + size, left:left + size])
        if crops:
            feats.append(classifier.predict_with_features(crops)[1])
        print(f"  {min(i + batch, len(files))}/{len(files)}", end="\r", flush=True)
    print()
    return np.concatenate(feats)


def auroc(low, high):
    """Chance that a random cell from `high` has a larger distance than one from `low` (1.0 is perfect separation)."""
    all_ = np.concatenate([low, high])
    ranks = all_.argsort().argsort() + 1
    return float((ranks[len(low):].sum() - len(high) * (len(high) + 1) / 2) / (len(low) * len(high)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cric-cropped", help="the CRIC_cropped folder: rebuilds the notebook's split and uses its training and validation slides")
    ap.add_argument("--fit", help="folder of training crops")
    ap.add_argument("--held-out", help="folder of validation crops (sets the limit)")
    ap.add_argument("--other", action="append", default=[], help="folder of pictures that are not smears (report only); may be repeated")
    ap.add_argument("--model", default=MODEL_PATH)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(MODEL_PATH), "ood_stats.npz"))
    ap.add_argument("--percentile", type=float, default=99.0)
    ap.add_argument("--max-fit", type=int, default=6000, help="most training crops to use (random, seed 42)")
    ap.add_argument("--max-held-out", type=int, default=2000)
    ap.add_argument("--max-other", type=int, default=500)
    a = ap.parse_args()

    if a.cric_cropped:
        train, val, test = cric_split(a.cric_cropped)
        for part in (train, val, test):
            random.Random(42).shuffle(part)
        fit_files, held_files, where = train[:a.max_fit], val[:a.max_held_out], a.cric_cropped
        test_files = test[:a.max_held_out]
        print(f"CRIC split rebuilt: {len(train)} training, {len(val)} validation and {len(test)} test crops (the test crops are only counted at the end)")
    elif a.fit and a.held_out:
        fit_files, held_files, where = list_images(a.fit, a.max_fit), list_images(a.held_out, a.max_held_out), a.fit
        test_files = []
    else:
        ap.error("give --cric-cropped, or both --fit and --held-out")

    clf = EfficientNetClassifier(a.model)
    print(f"Fitting on {len(fit_files)} crops from {where}")
    fit_feats = features_of(clf, fit_files)
    labels = np.array([group_of(f) for f in fit_files][:len(fit_feats)])
    gate = FeatureGate.fit(fit_feats, labels)

    print(f"Setting the limit on {len(held_files)} held-out crops")
    held = features_of(clf, held_files)
    limit = gate.calibrate(held, a.percentile)
    gate.save(a.out)
    print(f"\nSaved {a.out}\n  groups: {len(gate.means)}   fitted on: {len(fit_feats)} cells   limit ({a.percentile:g}th percentile): {limit:.1f}")
    d_held = gate.distances(held)
    print(f"  held-out cells flagged: {(d_held > limit).mean():.1%} (about {100 - a.percentile:g}% by design)")

    if test_files:
        print(f"\nCounting how many of {len(test_files)} CRIC TEST crops the finished gate would flag (nothing is tuned on them)")
        d_test = gate.distances(features_of(clf, test_files))
        test_groups = np.array([group_of(f) for f in test_files][:len(d_test)])
        print(f"  flagged: {(d_test > limit).mean():.1%} of all test crops")
        for g, name in enumerate(CLASS_NAMES):
            sel = test_groups == g
            if sel.any():
                print(f"    {name:9s} {(d_test[sel] > limit).mean():6.1%} of {int(sel.sum())}")

    for folder in a.other:
        files = list_images(folder, a.max_other)
        if not files:
            print(f"\n{folder}: no images found")
            continue
        print(f"\nChecking {len(files)} pictures from {folder}")
        d = gate.distances(features_of(clf, files))
        print(f"  flagged as unfamiliar: {(d > limit).mean():.1%} of {len(d)}   AUROC against held-out cells: {auroc(d_held, d):.3f}")


if __name__ == "__main__":
    main()
