"""
Layer 2 of the input check: has the grader seen anything like this cell?

The grader turns every cell crop into 1,280 numbers (its features) just before the last layer picks a grade. For
cells like the ones it was trained on, those numbers sit close to the middle of one of the six grade groups. For a
picture of a car, a blurred smear or a stain from a different laboratory, they land far from all six.

The gate measures that distance (the Mahalanobis distance, Lee et al., 2018) from a cell's features to the nearest
grade group, using the spread of the training cells. A cell further away than the limit is called unfamiliar. The limit
is not guessed: it is the 99th percentile of the distances of held-out CRIC cells, so about 1 in 100 normal cells is
set aside by design.

What it needs is one file, models/ood_stats.npz, made once from the training crops by src/evaluation/fit_ood_gate.py.
Without that file the server still runs, with layer 1 only, and says so in the terminal and on /health.
"""

import os

import numpy as np

from core.config import REPO_ROOT

GATE_PATH = os.environ.get("CERVIGRADE_OOD_STATS", os.path.join(REPO_ROOT, "models", "ood_stats.npz"))
REJECT_SHARE = float(os.environ.get("CERVIGRADE_OOD_REJECT_SHARE", "0.5"))     # a photo is refused when this share of its cells is unfamiliar


class FeatureGate:
    """Distance of cell features from the training cells. Build one with fit() or load()."""

    def __init__(self, means, precision, threshold, percentile=99.0, n_fit=0):
        self.means = np.asarray(means, dtype="float64")                  # (groups, dim)
        self.precision = np.asarray(precision, dtype="float64")          # (dim, dim)
        self.threshold = float(threshold)
        self.percentile = float(percentile)
        self.n_fit = int(n_fit)

    @property
    def dim(self):
        return self.means.shape[1]

    # ---- use
    def distances(self, feats):
        """Squared Mahalanobis distance of each row of feats to its nearest group mean."""
        f = np.asarray(feats, dtype="float64")
        best = None
        for mu in self.means:
            d = f - mu
            dist = np.einsum("nd,dc,nc->n", d, self.precision, d, optimize=True)
            best = dist if best is None else np.minimum(best, dist)
        return best

    def unfamiliar(self, feats):
        """Boolean per row: True when the cell is further from every group than the limit."""
        return self.distances(feats) > self.threshold

    # ---- build
    @classmethod
    def fit(cls, feats, labels, shrinkage=0.1):
        """
        Group means and one shared covariance from training features. shrinkage pulls the covariance toward a plain
        diagonal so that it can be inverted safely. The limit is set later with calibrate().
        """
        f = np.asarray(feats, dtype="float64")
        labels = np.asarray(labels)
        groups = sorted(set(labels.tolist()))
        means = np.stack([f[labels == g].mean(axis=0) for g in groups])
        centred = np.concatenate([f[labels == g] - means[i] for i, g in enumerate(groups)])
        cov = centred.T @ centred / len(centred)
        cov = (1 - shrinkage) * cov + shrinkage * np.trace(cov) / cov.shape[0] * np.eye(cov.shape[0])
        return cls(means, np.linalg.inv(cov), threshold=np.inf, n_fit=len(f))

    def calibrate(self, held_out_feats, percentile=99.0):
        """Set the limit at this percentile of the distances of cells that were not used for fitting."""
        self.percentile = float(percentile)
        self.threshold = float(np.percentile(self.distances(held_out_feats), percentile))
        return self.threshold

    # ---- save and load
    def save(self, path):
        np.savez_compressed(path, means=self.means.astype("float32"), precision=self.precision.astype("float32"),
                            threshold=self.threshold, percentile=self.percentile, n_fit=self.n_fit)

    @classmethod
    def load(cls, path=GATE_PATH):
        """The saved gate, or None when there is no file or it cannot be read (the server then runs without layer 2)."""
        if not os.path.exists(path):
            print(f"[ood] No feature statistics at {path}. Layer 2 of the input check is off; run src/evaluation/fit_ood_gate.py to make them.")
            return None
        try:
            z = np.load(path)
            gate = cls(z["means"], z["precision"], float(z["threshold"]), float(z["percentile"]), int(z["n_fit"]))
            if not np.isfinite(gate.threshold):
                raise ValueError("the limit was never set (run calibrate)")
            print(f"[ood] Loaded feature statistics from {path} (limit {gate.threshold:.1f}, {gate.percentile:g}th percentile of held-out cells)")
            return gate
        except Exception as e:
            print(f"[ood] Found {path} but could not use it: {e}. Layer 2 of the input check is off.")
            return None
