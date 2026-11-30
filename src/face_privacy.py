"""아동 얼굴 비식별화: 검출 → 블러/모자이크, 클로즈업 사진 제외."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from . import config

_detector = None


def _get_detector():
    global _detector
    if _detector is None:
        _detector = cv2.FaceDetectorYN.create(
            str(config.MODEL_PATH), "", (320, 320), config.FACE_SCORE_THRESHOLD, 0.3, 5000
        )
    return _detector


def _detect_once(img: np.ndarray) -> list[tuple[float, float, float, float]]:
    det = _get_detector()
    h, w = img.shape[:2]
    det.setInputSize((w, h))
    _, faces = det.detect(img)
    if faces is None:
        return []
    return [(float(f[0]), float(f[1]), float(f[2]), float(f[3])) for f in faces]


def detect_faces(img: np.ndarray) -> list[tuple[int, int, int, int]]:
    """여러 조건에서 검출해 합친다(놓치는 얼굴을 줄이기 위해 일부러 넉넉하게)."""
    h, w = img.shape[:2]
    boxes: list[tuple[float, float, float, float]] = []

    # 1) 원본 크기 (너무 크면 축소)
    scale = min(1.0, 1600 / max(h, w))
    base = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1 else img
    for (x, y, bw, bh) in _detect_once(base):
        boxes.append((x / scale, y / scale, bw / scale, bh / scale))

    # 2) 좌우 반전 (옆얼굴 보완)
    flipped = cv2.flip(base, 1)
    bw_base = base.shape[1]
    for (x, y, bw, bh) in _detect_once(flipped):
        boxes.append(((bw_base - x - bw) / scale, y / scale, bw / scale, bh / scale))

    # 3) 확대 (멀리 있는 작은 얼굴 보완)
    up = 2.0 if max(h, w) * scale <= 1600 else 1.0
    if up > 1:
        big = cv2.resize(base, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
        for (x, y, bw, bh) in _detect_once(big):
            s = scale * up
            boxes.append((x / s, y / s, bw / s, bh / s))

    boxes = [b for b in boxes if b[2] > 2 and b[3] > 2]
    if not boxes:
        return []
    # 여러 조건에서 중복으로 잡힌 같은 얼굴을 하나로 합침(가장 큰 박스 유지)
    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
    kept: list[tuple[float, float, float, float]] = []
    for b in boxes:
        if all(_iou(b, k) < 0.3 for k in kept):
            kept.append(b)
    return [(int(x), int(y), int(bw), int(bh)) for (x, y, bw, bh) in kept]


def _iou(a, b) -> float:
    ax1, ay1, ax2, ay2 = a[0], a[1], a[0] + a[2], a[1] + a[3]
    bx1, by1, bx2, by2 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    iw, ih = max(0, min(ax2, bx2) - max(ax1, bx1)), max(0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union else 0.0


def _blur_region(img: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> None:
    roi = img[y0:y1, x0:x1]
    if roi.size == 0:
        return
    rh, rw = roi.shape[:2]
    # 모자이크(강) + 가우시안 블러 두 번 적용 → 복원 어렵게
    small = cv2.resize(roi, (max(1, rw // 12), max(1, rh // 12)), interpolation=cv2.INTER_LINEAR)
    mosaic = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_NEAREST)
    k = max(31, (min(rw, rh) // 2) | 1)
    img[y0:y1, x0:x1] = cv2.GaussianBlur(mosaic, (k, k), 0)


@dataclass
class PrivacyResult:
    image: np.ndarray | None  # None 이면 사용하지 않음
    faces: int
    reason: str


def anonymize(img: np.ndarray) -> PrivacyResult:
    h, w = img.shape[:2]
    faces = detect_faces(img)
    if not faces:
        return PrivacyResult(img, 0, "얼굴 없음")

    if config.FACE_POLICY == "drop":
        return PrivacyResult(None, len(faces), "얼굴 포함 사진 제외(drop 정책)")

    biggest = max(bw * bh for (_, _, bw, bh) in faces) / float(w * h)
    if biggest > config.MAX_FACE_AREA_RATIO:
        return PrivacyResult(None, len(faces), f"클로즈업 사진 제외(얼굴 면적 {biggest:.1%})")

    out = img.copy()
    for (x, y, bw, bh) in faces:
        # 머리카락·귀까지 덮도록 여유를 크게
        px, py_top, py_bot = int(bw * 0.45), int(bh * 0.6), int(bh * 0.35)
        x0, y0 = max(0, x - px), max(0, y - py_top)
        x1, y1 = min(w, x + bw + px), min(h, y + bh + py_bot)
        _blur_region(out, x0, y0, x1, y1)
    return PrivacyResult(out, len(faces), f"얼굴 {len(faces)}개 블러")
