"""
The photo-level rules of the pipeline, tested with a fake detector and a fake classifier so no model weights are needed.
(The real models are checked end to end by running the app; here the point is the logic around them.)
"""

import cv2
import numpy as np
import pytest

from services.classifiers import Classifier
from services.grading import CLASS_NAMES
from services.ood import FeatureGate
from services.pipeline import CellDetector, FieldPipeline, crop_at


def smear_like(width, height, seed=0):
    """A pale background with purple and pink blobs: not a real smear, but it passes the basic image check."""
    rng = np.random.default_rng(seed)
    img = np.full((height, width, 3), (235, 225, 230), dtype="uint8")                     # pale pink-grey background (BGR)
    for _ in range(12):
        centre = (int(rng.integers(0, width)), int(rng.integers(0, height)))
        colour = (int(rng.integers(120, 200)), int(rng.integers(40, 110)), int(rng.integers(100, 170)))
        cv2.circle(img, centre, int(rng.integers(8, 30)), colour, -1)
    noise = rng.normal(0, 4, img.shape)
    return np.clip(img + noise, 0, 255).astype("uint8")


def png(width, height, image=None):
    ok, data = cv2.imencode(".png", smear_like(width, height) if image is None else image)
    return data.tobytes()


class FakeDetector:
    ready = True
    conf = 0.25
    identity = "fake.pt"

    def __init__(self, boxes):
        self._boxes = np.array(boxes, dtype="float32").reshape(-1, 4)

    def find_cells(self, img):
        return self._boxes, np.full(len(self._boxes), 0.9, dtype="float32")


class FakeClassifier(Classifier):
    """Returns a fixed (grade, confidence) for each crop, in order."""
    is_real = True
    name, version = "fake", "1"

    def __init__(self, answers):
        self._answers = answers

    def predict(self, crops):
        rows = []
        for grade, conf in self._answers[:len(crops)]:
            row = np.full(6, (1 - conf) / 5)
            row[CLASS_NAMES.index(grade)] = conf
            rows.append(row)
        return np.array(rows)

    def explain(self, crop, class_index):
        return None


BOXES = [[100, 100, 150, 150], [300, 300, 350, 350], [500, 500, 550, 550]]


def run(answers, boxes=BOXES, size=(1000, 1000), detector=None):
    pipe = FieldPipeline(detector or FakeDetector(boxes), FakeClassifier(answers))
    return pipe.analyze(png(*size))


def test_a_sure_abnormal_cell_sets_the_photo_result():
    r = run([("Negative", 0.99), ("HSIL", 0.95), ("Negative", 0.9)])
    assert r["mode"] == "field" and r["predicted_class"] == "HSIL" and r["tier"] == "high"
    assert r["detections"]["counted"] == 3 and r["detections"]["set_aside"] == 0
    assert set(r["detections"]["timings"]) == {"detect_s", "classify_s"}      # how long each stage took, for performance testing


def test_an_unsure_abnormal_cell_is_set_aside_and_flags_the_photo():
    r = run([("Negative", 0.99), ("HSIL", 0.95), ("SCC", 0.6)])
    assert r["predicted_class"] == "HSIL"                     # the unsure SCC does not decide the result
    assert r["detections"]["set_aside"] == 1
    assert r["low_confidence"] is True                        # but a worse unsure cell means "look closer"


def test_when_nothing_abnormal_counts_the_photo_is_negative():
    r = run([("Negative", 0.99), ("LSIL", 0.5), ("HSIL", 0.4)])
    assert r["predicted_class"] == "Negative" and r["detections"]["decisive"] is None


def test_the_worst_counted_grade_wins():
    r = run([("LSIL", 0.95), ("SCC", 0.92), ("HSIL", 0.99)])
    assert r["predicted_class"] == "SCC"


def test_no_cells_found_gives_a_readable_error():
    r = run([], boxes=[])
    assert "no cells" in r["error"].lower()


def test_a_small_photo_is_graded_as_one_cell_without_the_detector():
    r = run([("LSIL", 0.8)], size=(200, 200))
    assert r["mode"] == "cell" and r["detections"] is None and r["predicted_class"] == "LSIL"


def test_a_big_photo_without_a_detector_is_graded_whole_and_flagged():
    pipe = FieldPipeline(CellDetector(path="/no/such/detector.pt"), FakeClassifier([("Negative", 0.99)]))
    r = pipe.analyze(png(1000, 1000))
    assert r["mode"] == "whole" and r["low_confidence"] is True


def test_the_placeholder_classifier_marks_results_as_mock():
    from services.classifiers import StubClassifier
    r = FieldPipeline(FakeDetector(BOXES), StubClassifier()).analyze(png(1000, 1000))
    assert r["mock"] is True and r["mode"] == "cell"


def test_a_file_that_is_not_an_image_is_an_error_not_a_crash():
    out = FieldPipeline(FakeDetector(BOXES), FakeClassifier([])).analyze_many([b"not an image"])
    assert out[0]["error"]


def test_one_bad_photo_does_not_stop_the_others():
    pipe = FieldPipeline(FakeDetector(BOXES), FakeClassifier([("Negative", 0.99)] * 3))
    out = pipe.analyze_many([b"junk", png(1000, 1000)])
    assert "error" in out[0] and out[1]["mode"] == "field"


def test_crops_stay_inside_the_photo_at_the_edges():
    img = np.zeros((300, 400, 3), dtype="uint8")
    for cx, cy in [(0, 0), (399, 299), (200, 150)]:
        assert crop_at(img, cx, cy).shape[:2] == (200, 200)


def test_the_server_refuses_to_start_on_made_up_numbers(monkeypatch):
    """No model files and no explicit placeholder switch: building the pipeline must fail with a clear message."""
    from services.pipeline import build_pipeline
    monkeypatch.delenv("CERVIGRADE_ALLOW_PLACEHOLDER", raising=False)
    with pytest.raises(RuntimeError, match="cannot start"):
        build_pipeline()


def test_placeholder_mode_starts_when_asked_for_on_purpose(monkeypatch):
    from services.pipeline import build_pipeline
    monkeypatch.setenv("CERVIGRADE_ALLOW_PLACEHOLDER", "1")
    assert build_pipeline().classifier.is_real is False


# ---- the input check (layer 1 in services/validation.py, layer 2 in services/ood.py)

def test_a_flat_grey_image_is_refused_before_any_model_runs():
    flat = np.full((1000, 1000, 3), 128, dtype="uint8")
    r = FieldPipeline(FakeDetector(BOXES), FakeClassifier([("HSIL", 0.99)] * 3)).analyze(png(1000, 1000, flat))
    assert r["error"].startswith("Not graded") and "flat" in r["error"]


def test_a_tiny_image_is_refused():
    r = FieldPipeline(FakeDetector(BOXES), FakeClassifier([("HSIL", 0.99)])).analyze(png(32, 32))
    assert "too small" in r["error"]


class FeatureClassifier(FakeClassifier):
    """A fake grader that also reports a feature vector for each crop: `features` is the vector every crop gets."""

    def __init__(self, answers, features):
        super().__init__(answers)
        self._features = np.asarray(features, dtype="float64")

    def predict_with_features(self, crops):
        return self.predict(crops), np.tile(self._features, (len(crops), 1))


def make_gate():
    """A gate fitted on tight clusters around (0, 0) and (5, 5), with its limit set from held-out points near them."""
    rng = np.random.default_rng(1)
    train = np.concatenate([rng.normal(0, 0.3, (200, 2)), rng.normal(5, 0.3, (200, 2))])
    labels = np.array([0] * 200 + [1] * 200)
    gate = FeatureGate.fit(train, labels, shrinkage=0.05)
    gate.calibrate(np.concatenate([rng.normal(0, 0.3, (100, 2)), rng.normal(5, 0.3, (100, 2))]), 99)
    return gate


def run_gated(features, answers=(("HSIL", 0.99),) * 3, size=(1000, 1000)):
    pipe = FieldPipeline(FakeDetector(BOXES), FeatureClassifier(list(answers), features), gate=make_gate())
    return pipe.analyze(png(*size))


def test_cells_that_look_like_the_training_cells_are_graded_as_usual():
    r = run_gated([0.1, -0.1])
    assert r["predicted_class"] == "HSIL" and r["detections"]["unfamiliar"] == 0


def test_a_photo_whose_cells_are_unlike_the_training_cells_is_refused_with_no_grade():
    r = run_gated([40.0, -30.0])                 # far from both groups, like a car photo
    assert r["error"].startswith("Not graded") and "predicted_class" not in r


def test_one_unfamiliar_cell_is_set_aside_and_cannot_decide_the_result():
    pipe = FieldPipeline(FakeDetector(BOXES), MixedFeatures([("Negative", 0.99), ("Negative", 0.99), ("SCC", 0.99)]), gate=make_gate())
    r = pipe.analyze(png(1000, 1000))
    assert r["predicted_class"] == "Negative"                   # the unfamiliar SCC does not count
    assert r["detections"]["unfamiliar"] == 1 and r["detections"]["cells"][2]["unfamiliar"] is True
    assert r["low_confidence"] is True                          # but a worse unsure cell still says "look closer"


class MixedFeatures(FakeClassifier):
    """Two ordinary cells, then one far-away cell."""

    def predict_with_features(self, crops):
        feats = np.array([[0.0, 0.0], [5.0, 5.0], [40.0, -30.0]])[:len(crops)]
        return self.predict(crops), feats


def test_a_small_image_that_is_unlike_the_training_cells_is_refused_too():
    pipe = FieldPipeline(FakeDetector([]), FeatureClassifier([("LSIL", 0.9)], [40.0, -30.0]), gate=make_gate())
    r = pipe.analyze(png(200, 200))
    assert r["error"].startswith("Not graded")


def test_without_a_gate_file_the_server_starts_with_layer_one_only(monkeypatch, tmp_path):
    monkeypatch.setenv("CERVIGRADE_ALLOW_PLACEHOLDER", "1")
    from services import ood
    assert ood.FeatureGate.load(str(tmp_path / "missing.npz")) is None
