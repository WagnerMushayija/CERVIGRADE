"""Layer 2 of the input check: the distance gate, fitted and used on small made-up features."""

import numpy as np
import pytest

from services.ood import FeatureGate


def clusters(seed=0, n=300):
    rng = np.random.default_rng(seed)
    a = rng.normal(0, 0.5, (n, 8))
    b = rng.normal(0, 0.5, (n, 8)) + 6
    return np.concatenate([a, b]), np.array([0] * n + [1] * n)


def fitted(percentile=99):
    feats, labels = clusters(0)
    gate = FeatureGate.fit(feats, labels, shrinkage=0.05)
    gate.calibrate(clusters(1)[0], percentile)
    return gate


def test_cells_like_the_training_cells_are_familiar_and_far_ones_are_not():
    gate = fitted()
    held_out = clusters(2)[0]
    assert gate.unfamiliar(held_out).mean() < 0.05
    far = np.full((20, 8), 30.0)
    assert gate.unfamiliar(far).all()


def test_the_limit_is_the_chosen_percentile_of_held_out_distances():
    gate = fitted(percentile=95)
    share = gate.unfamiliar(clusters(1)[0]).mean()
    assert share == pytest.approx(0.05, abs=0.01)


def test_the_gate_survives_saving_and_loading(tmp_path):
    gate = fitted()
    path = tmp_path / "stats.npz"
    gate.save(str(path))
    again = FeatureGate.load(str(path))
    probe = np.vstack([clusters(3)[0][:50], np.full((5, 8), 25.0)])
    assert (again.unfamiliar(probe) == gate.unfamiliar(probe)).all()


def test_a_missing_or_unfinished_file_gives_no_gate_instead_of_a_crash(tmp_path):
    assert FeatureGate.load(str(tmp_path / "nope.npz")) is None
    feats, labels = clusters(0)
    unfinished = FeatureGate.fit(feats, labels)              # the limit was never set
    unfinished.save(str(tmp_path / "unfinished.npz"))
    assert FeatureGate.load(str(tmp_path / "unfinished.npz")) is None


def test_one_group_is_enough_to_fit():
    feats = np.random.default_rng(0).normal(0, 1, (200, 4))
    gate = FeatureGate.fit(feats, np.zeros(200, dtype=int))
    gate.calibrate(feats, 99)
    assert gate.unfamiliar(np.full((3, 4), 40.0)).all()
