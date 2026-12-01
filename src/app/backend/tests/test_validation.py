"""Layer 1 of the input check: the rules that need no model, tested on pictures made in the test."""

import cv2
import numpy as np

from services import validation


def picture(width=300, height=300, colour=(235, 225, 230), blobs=True):
    img = np.full((height, width, 3), colour, dtype="uint8")
    if blobs:
        cv2.circle(img, (width // 2, height // 2), 40, (160, 60, 130), -1)
        cv2.circle(img, (width // 4, height // 3), 20, (190, 90, 150), -1)
    return img


def test_a_pale_picture_with_stained_blobs_passes():
    assert validation.check_image(picture()) is None


def test_too_small_is_refused_and_says_the_size():
    msg = validation.check_image(picture(40, 40))
    assert "too small" in msg and "40 x 40" in msg


def test_one_flat_colour_is_refused():
    assert "flat" in validation.check_image(picture(blobs=False))


def test_a_sparse_field_with_a_few_faint_cells_is_not_mistaken_for_a_flat_picture():
    img = picture(1000, 800, blobs=False)
    for x in range(100, 900, 160):
        cv2.circle(img, (x, 400), 12, (200, 150, 190), -1)          # a handful of small, pale cells on a pale background
    assert validation.check_image(img) is None


def test_a_nearly_black_picture_is_refused():
    img = picture(colour=(10, 8, 12))
    cv2.circle(img, (150, 150), 60, (40, 20, 60), -1)
    assert "too dark" in validation.check_image(img)


def test_an_almost_white_picture_is_refused():
    img = picture(colour=(254, 254, 254), blobs=False)
    cv2.circle(img, (150, 150), 30, (240, 240, 244), -1)
    assert "white" in validation.check_image(img)


def test_a_grey_scale_picture_is_refused_because_the_grader_reads_stain_colour():
    grey = cv2.cvtColor(cv2.cvtColor(picture(), cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    assert "no colour" in validation.check_image(grey)


def test_a_very_large_picture_is_measured_on_a_small_copy():
    s = validation.stats(cv2.resize(picture(), (3000, 2000)))
    assert (s["width"], s["height"]) == (3000, 2000) and s["grey_std"] > validation.FLAT_STD
