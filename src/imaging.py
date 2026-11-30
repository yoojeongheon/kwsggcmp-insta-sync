"""카드 이미지 생성과 사진 정사각형 맞춤."""
from __future__ import annotations

import io
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import config

S = config.IMAGE_SIZE
_KR_INDEX = 1  # NotoSansCJK .ttc 안의 KR 서체 인덱스


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size, index=_KR_INDEX)
    except OSError:
        return ImageFont.truetype(path, size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines, cur = [], ""
    for ch in text:
        trial = cur + ch
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            # 가능하면 공백에서 줄바꿈
            cut = cur.rfind(" ")
            if cut > len(cur) * 0.5:
                lines.append(cur[:cut])
                cur = cur[cut + 1:] + ch
            else:
                lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines


def split_tag(title: str) -> tuple[str, str]:
    """'[교육] 성교육 체험' → ('교육', '성교육 체험')"""
    m = re.match(r"^\s*\[([^\]]+)\]\s*(.*)$", title)
    if m:
        return re.sub(r"\s+", "", m.group(1)), m.group(2).strip()
    return "", title.strip()


def make_card(title: str, board_label: str, date: str, logo: Image.Image | None = None) -> Image.Image:
    img = Image.new("RGB", (S, S), config.CARD_BG)
    d = ImageDraw.Draw(img)
    margin = 96
    tag, main = split_tag(title)

    # 상단 강조 바
    d.rectangle([0, 0, S, 18], fill=config.CARD_ACCENT)

    # 제목 (길이에 따라 글자 크기 조정)
    size = 92
    while size > 52:
        f_title = _font(config.FONT_BOLD, size)
        lines = _wrap(d, main or title, f_title, S - margin * 2)
        if len(lines) <= 4:
            break
        size -= 6
    lines = lines[:5]

    # 라벨+제목+날짜 블록을 세로 가운데 정렬
    block_h = 66 + 60 + len(lines) * int(size * 1.32) + 30 + 80
    top = max(110, (S - 120 - block_h) // 2)

    # 게시판 라벨 (알약 모양)
    f_label = _font(config.FONT_BOLD, 34)
    label = board_label + (f"  ·  {tag}" if tag else "")
    lw = d.textlength(label, font=f_label)
    d.rounded_rectangle([margin, top, margin + lw + 56, top + 66], radius=33, fill=config.CARD_ACCENT)
    d.text((margin + 28, top + 33), label, font=f_label, fill="#FFFFFF", anchor="lm")
    y = top + 66 + 60
    for ln in lines:
        d.text((margin, y), ln, font=f_title, fill=config.CARD_TEXT)
        y += int(size * 1.32)

    # 구분선 + 날짜
    y += 30
    d.line([margin, y, margin + 120, y], fill=config.CARD_ACCENT, width=6)
    if date:
        d.text((margin, y + 34), date, font=_font(config.FONT_REGULAR, 34), fill="#7A7A7A")

    # 하단 기관명 / 로고
    f_foot = _font(config.FONT_BOLD, 34)
    if logo is not None:
        lg = logo.copy()
        lg.thumbnail((360, 100))
        img.paste(lg, (margin, S - margin - lg.height), lg if lg.mode == "RGBA" else None)
    else:
        d.text((margin, S - margin), config.FACILITY_NAME, font=f_foot, fill=config.CARD_TEXT, anchor="ls")
    d.text((S - margin, S - margin), "kwsggcmp.co.kr", font=_font(config.FONT_REGULAR, 30),
           fill="#7A7A7A", anchor="rs")
    return img


def decode(data: bytes) -> np.ndarray | None:
    arr = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:  # gif 등 OpenCV가 못 여는 형식
        try:
            pil = Image.open(io.BytesIO(data)).convert("RGB")
            img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
        except Exception:
            return None
    return img


def fit_square(img_bgr: np.ndarray) -> Image.Image:
    """사진을 자르지 않고 1080x1080 정사각형 안에 맞춘다(인스타 비율 제한 회피)."""
    pil = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    pil.thumbnail((S, S), Image.LANCZOS)
    canvas = Image.new("RGB", (S, S), config.PAD_BG)
    canvas.paste(pil, ((S - pil.width) // 2, (S - pil.height) // 2))
    return canvas


def to_jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=90, optimize=True)
    return buf.getvalue()
