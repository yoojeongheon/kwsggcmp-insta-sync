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


def _detect_once(img: np.ndarray) -> list[tuple[float, float, float, float, float]]:
    det = _get_detector()
    h, w = img.shape[:2]
    det.setInputSize((w, h))
    _, faces = det.detect(img)
    if faces is None:
        return []
    return [(float(f[0]), float(f[1]), float(f[2]), float(f[3]), float(f[14])) for f in faces]


def _rotated(img: np.ndarray, angle: float) -> tuple[np.ndarray, np.ndarray]:
    """잘리는 부분 없이 회전한 이미지와, 원래 좌표로 되돌리는 행렬."""
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(img, m, (nw, nh)), cv2.invertAffineTransform(m)


def detect_faces(img: np.ndarray) -> list[tuple[int, int, int, int, float]]:
    """여러 조건에서 검출해 합친다(놓치는 얼굴을 줄이기 위해 일부러 넉넉하게)."""
    h, w = img.shape[:2]
    boxes: list[tuple[float, float, float, float, float]] = []

    # 1) 전체 사진 (너무 크면 축소) + 좌우 반전
    scale = min(1.0, 1600 / max(h, w))
    base = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale < 1 else img
    bh_, bw_ = base.shape[:2]
    for (x, y, fw, fh, sc) in _detect_once(base):
        boxes.append((x / scale, y / scale, fw / scale, fh / scale, sc))
    for (x, y, fw, fh, sc) in _detect_once(cv2.flip(base, 1)):
        boxes.append(((bw_ - x - fw) / scale, y / scale, fw / scale, fh / scale, sc))

    # 2) 축소본 (화면을 크게 차지하는 얼굴 보완)
    s2 = min(1.0, 640 / max(h, w))
    if s2 < scale:
        small = cv2.resize(img, (int(w * s2), int(h * s2)), interpolation=cv2.INTER_AREA)
        for (x, y, fw, fh, sc) in _detect_once(small):
            boxes.append((x / s2, y / s2, fw / s2, fh / s2, sc))

    # 3) 기울어진 얼굴 (고개를 숙이거나 갸웃한 경우)
    for angle in (-35, 35):
        rot, inv = _rotated(base, angle)
        for (x, y, fw, fh, sc) in _detect_once(rot):
            cx, cy = inv @ np.array([x + fw / 2, y + fh / 2, 1.0])
            side = max(fw, fh)
            boxes.append(((cx - side / 2) / scale, (cy - side / 2) / scale, side / scale, side / scale, sc))

    # 4) 사진을 겹치게 나눠 2배 확대 (멀리 있는 작은 얼굴 보완)
    tile = 640
    step = tile - 160
    for ty in range(0, max(1, bh_ - 160), step):
        for tx in range(0, max(1, bw_ - 160), step):
            part = base[ty:ty + tile, tx:tx + tile]
            big = cv2.resize(part, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            for (x, y, fw, fh, sc) in _detect_once(big):
                boxes.append(((tx + x / 2) / scale, (ty + y / 2) / scale, fw / 2 / scale, fh / 2 / scale, sc))

    # 배경을 큰 얼굴로 착각하는 경우가 있어, 큰 영역은 확신도가 높을 때만 얼굴로 본다
    big = 0.02 * w * h
    boxes = [b for b in boxes if b[2] > 2 and b[3] > 2
             and (b[2] * b[3] < big or b[4] >= config.LARGE_FACE_SCORE)]
    if not boxes:
        return []
    # 여러 조건에서 중복으로 잡힌 같은 얼굴을 하나로 합침(가장 큰 박스 유지)
    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
    kept: list[tuple[float, float, float, float, float]] = []
    for b in boxes:
        if all(_iou(b, k) < 0.3 for k in kept):
            kept.append(b)
    return [(int(x), int(y), int(bw), int(bh), sc) for (x, y, bw, bh, sc) in kept]


def _iou(a, b) -> float:
    ax1, ay1, ax2, ay2 = a[0], a[1], a[0] + a[2], a[1] + a[3]
    bx1, by1, bx2, by2 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    iw, ih = max(0, min(ax2, bx2) - max(ax1, bx1)), max(0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union else 0.0


def _cover_face(img: np.ndarray, x: int, y: int, bw: int, bh: int) -> None:
    """얼굴을 동그란(타원) 모양으로 가린다. 이마·턱·귀까지 덮도록 얼굴보다 크게 잡는다."""
    h, w = img.shape[:2]
    cx, cy = x + bw / 2, y + bh * 0.46
    rx = max(bw, bh * 0.8) * 0.80
    ry = max(bh, bw) * 0.86
    x0, y0 = max(0, int(cx - rx)), max(0, int(cy - ry))
    x1, y1 = min(w, int(cx + rx) + 1), min(h, int(cy + ry) + 1)
    roi = img[y0:y1, x0:x1]
    if roi.size == 0:
        return
    rh, rw = roi.shape[:2]
    # 얼굴 크기와 상관없이 가로세로 5칸 정도로 뭉갠 뒤 흐리게 → 이목구비가 남지 않고 복원도 어렵다
    cells = (min(5, rw), min(6, rh))
    small_roi = cv2.resize(roi, cells, interpolation=cv2.INTER_AREA)
    cover = cv2.resize(small_roi, (rw, rh), interpolation=cv2.INTER_LINEAR)
    mask = np.zeros((rh, rw), np.uint8)
    cv2.ellipse(mask, (int(cx - x0), int(cy - y0)), (int(rx), int(ry)), 0, 0, 360, 255, -1, cv2.LINE_AA)
    a = mask[..., None].astype(np.float32) / 255
    img[y0:y1, x0:x1] = (cover * a + roi * (1 - a)).astype(np.uint8)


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

    biggest = max(bw * bh for (_, _, bw, bh, _) in faces) / float(w * h)
    if biggest > config.MAX_FACE_AREA_RATIO:
        return PrivacyResult(None, len(faces), f"클로즈업 사진 제외(얼굴 면적 {biggest:.1%})")

    out = img.copy()
    for (x, y, bw, bh, _) in faces:
        _cover_face(out, x, y, bw, bh)
    return PrivacyResult(out, len(faces), f"얼굴 {len(faces)}개 블러")
