"""
Layer 1 of the input check: is this image usable at all?

Before any model runs, the server looks at the picture itself and refuses the ones that cannot be a stained
microscope photo: too small, one flat colour, nearly black, nearly pure white, or with no colour at all (a grey
scale picture has no stain to read). These rules need no trained weights, so they work the same on every machine.

They do not tell a cell photo from a car photo. That is layer 2 (services/ood.py), which compares each cell's
features with what the grader saw during training.

check_image() returns None when the image passes, or a short sentence a technician can act on.
"""

import os

import cv2
import numpy as np

MIN_SIDE = int(os.environ.get("CERVIGRADE_MIN_SIDE", "64"))              # pixels, shorter side
FLAT_STD = float(os.environ.get("CERVIGRADE_FLAT_STD", "2"))             # grey-level spread below this: one flat colour (a sparse real field is well above it)
DARK_MEAN = float(os.environ.get("CERVIGRADE_DARK_MEAN", "40"))          # average grey level below this: too dark
WHITE_MEAN = float(os.environ.get("CERVIGRADE_WHITE_MEAN", "250"))       # above this: nothing but white
GREY_SATURATION = float(os.environ.get("CERVIGRADE_GREY_SAT", "8"))      # average saturation (0 to 255) below this: no colour
_LOOK = 256                                                              # statistics are taken on a copy this many pixels wide at most


def stats(img_bgr):
    """The numbers the rules use, measured on a small copy of the image. Also handy when choosing the limits."""
    h, w = img_bgr.shape[:2]
    scale = _LOOK / max(h, w)
    small = cv2.resize(img_bgr, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA) if scale < 1 else img_bgr
    grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    return {
        "width": int(w), "height": int(h),
        "grey_mean": float(grey.mean()), "grey_std": float(grey.std()),
        "saturation_mean": float(hsv[..., 1].mean()),
        "sharpness": float(cv2.Laplacian(grey, cv2.CV_64F).var()),
    }


def check_image(img_bgr):
    """None if the image passes layer 1, else the reason in plain words."""
    s = stats(img_bgr)
    if min(s["width"], s["height"]) < MIN_SIDE:
        return f"This image is too small to read ({s['width']} x {s['height']} pixels). Use a photo at least {MIN_SIDE} pixels on each side."
    if s["grey_std"] < FLAT_STD:
        return "This image is almost a single flat colour, so there is nothing to grade."
    if s["grey_mean"] < DARK_MEAN:
        return "This image is too dark to read. Retake the photo with the microscope light on."
    if s["grey_mean"] > WHITE_MEAN:
        return "This image is almost completely white. Retake the photo with the cells in focus."
    if s["saturation_mean"] < GREY_SATURATION:
        return "This image has no colour. The grader reads the stain colours, so it needs a colour photo."
    return None
