"""홈페이지 새 글 → (얼굴 블러/카드) → Instagram 피드 자동 게시.

사용법:
  python -m src.main                 # 새 글 확인 후 처리 (DRY_RUN=1 이면 게시하지 않고 out/ 에 미리보기만)
  python -m src.main --backfill 1    # 최신 글 1개를 '새 글'로 간주해 처리(테스트용)
  python -m src.main --preview 1532  # 특정 글 번호로 미리보기 생성(게시판은 첫 번째 BOARDS)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone, timedelta

from PIL import Image
import io

from . import config, face_privacy, imaging, scraper

KST = timezone(timedelta(hours=9))


# ── 상태 파일 ───────────────────────────────────────────
def load_state() -> dict:
    try:
        s = json.loads(config.STATE_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        s = {}
    s.setdefault("posted", {})
    s.setdefault("failures", {})
    return s


def save_state(s: dict) -> None:
    config.STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.STATE_PATH.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


# ── 캡션 ───────────────────────────────────────────────
def build_caption(post: scraper.Post) -> str:
    tag, main = imaging.split_tag(post.title)
    lines = []
    for ln in post.body.split("\n"):
        s = ln.strip()
        if any(s.startswith(p) for p in config.CAPTION_DROP_PREFIXES):
            continue
        lines.append(s)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

    head = f"[{tag}] {main}" if tag else main
    tags = config.HASHTAGS or " ".join(
        t for t in [config.HASHTAGS_COMMON, config.BOARD_HASHTAGS.get(post.ref.board, "")] if t)
    parts = [head, body, config.CAPTION_FOOTER, tags]
    caption = "\n\n".join(p for p in parts if p)

    # 인스타 제한: 2,200자, 해시태그 30개
    if len(caption) > 2200:
        tail = "\n\n".join(p for p in [config.CAPTION_FOOTER, tags] if p)
        room = 2200 - len(tail) - len(head) - 8
        caption = f"{head}\n\n{body[:max(0, room)].rstrip()}…\n\n{tail}"
    return caption


# ── 이미지 구성 ─────────────────────────────────────────
_logo_cache: list = []


def _logo() -> Image.Image | None:
    if not _logo_cache:
        try:
            data = scraper.download(f"{config.SITE_BASE}/images/button/btn_logo.png")
            _logo_cache.append(Image.open(io.BytesIO(data)).convert("RGBA"))
        except Exception:
            _logo_cache.append(None)
    return _logo_cache[0]


def build_images(post: scraper.Post, board_label: str) -> tuple[list[bytes], list[str]]:
    log: list[str] = []
    images: list[bytes] = []

    want_card = config.IMAGE_MODE in ("card", "card_photos")
    want_photos = config.IMAGE_MODE in ("photos", "card_photos")

    if want_card:
        images.append(imaging.to_jpeg(imaging.make_card(post.title, board_label, post.date, _logo())))
        log.append("카드 이미지 생성")

    if want_photos:
        for url in post.image_urls:
            if len(images) >= config.MAX_IMAGES:
                break
            name = url.rsplit("/", 1)[-1]
            try:
                img = imaging.decode(scraper.download(url))
            except Exception as e:
                log.append(f"{name}: 다운로드 실패({e.__class__.__name__}) → 제외")
                continue
            if img is None or min(img.shape[:2]) < 200:
                log.append(f"{name}: 작은 이미지/아이콘 → 제외")
                continue
            res = face_privacy.anonymize(img)
            log.append(f"{name}: {res.reason}")
            if res.image is not None:
                images.append(imaging.to_jpeg(imaging.fit_square(res.image)))

    if not images:  # 사진이 전부 제외되면 카드로 대체
        images.append(imaging.to_jpeg(imaging.make_card(post.title, board_label, post.date, _logo())))
        log.append("사용 가능한 사진 없음 → 카드로 대체")
    return images, log


# ── 처리 ───────────────────────────────────────────────
def process(post: scraper.Post, board_label: str) -> str | None:
    images, log = build_images(post, board_label)
    caption = build_caption(post)
    for line in log:
        print(f"    - {line}")

    outdir = config.OUT_DIR / f"{post.ref.board}_{post.ref.idx}"
    outdir.mkdir(parents=True, exist_ok=True)
    for i, data in enumerate(images, 1):
        (outdir / f"{i:02d}.jpg").write_bytes(data)
    (outdir / "caption.txt").write_text(caption, encoding="utf-8")

    if config.DRY_RUN:
        print(f"    [DRY_RUN] 미리보기 저장: {outdir} (이미지 {len(images)}장)")
        return None

    from . import instagram, storage
    stamp = int(time.time())
    paths = [f"{post.ref.board}/{post.ref.idx}/{stamp}_{i:02d}.jpg" for i in range(len(images))]
    try:
        urls = [storage.upload(p, d) for p, d in zip(paths, images)]
        media_id = instagram.publish(urls, caption)
    finally:
        storage.delete(paths)
    print(f"    ✓ 게시 완료 media_id={media_id}")
    return media_id


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", type=int, default=0, help="최신 글 N개를 새 글로 간주")
    ap.add_argument("--preview", type=int, default=0, help="특정 board_idx 미리보기(DRY_RUN 강제)")
    args = ap.parse_args()

    if args.preview:
        config.DRY_RUN = True
        board, label = config.BOARDS[0]
        ref = scraper.PostRef(board, args.preview, "",
                              f"{config.SITE_BASE}/{board}/board_content.asp?board_idx={args.preview}&tname={board}")
        post = scraper.get_post(ref)
        print(f"■ 미리보기 {ref.key} {post.title}")
        process(post, label)
        return 0

    if not config.DRY_RUN and not (config.IG_USER_ID and config.IG_ACCESS_TOKEN and config.SUPABASE_URL):
        print("IG_USER_ID / IG_ACCESS_TOKEN / SUPABASE_* 설정이 없습니다.", file=sys.stderr)
        return 2

    from . import storage
    storage.ping()

    state = load_state()
    bootstrapped = False
    queue: list[tuple[scraper.PostRef, str]] = []

    for board, label in config.BOARDS:
        try:
            refs = scraper.list_posts(board)
        except Exception as e:
            print(f"! {label} 목록 읽기 실패: {config.redact(e)}")
            continue
        print(f"● {label}: 목록 {len(refs)}건")
        board_seen = any(k.startswith(board + ":") for k in state["posted"])
        if not board_seen and not args.backfill:
            bootstrapped = True
            # 이 게시판 첫 실행: 기존 글은 올리지 않고 '이미 본 글'로 기록만 한다
            now = datetime.now(KST).isoformat(timespec="seconds")
            for r in refs:
                state["posted"][r.key] = {"media_id": None, "at": now, "note": "초기 기준점"}
            continue
        candidates = refs[: args.backfill] if args.backfill else refs
        for r in candidates:
            # 실제 게시 모드에서는 backfill 이라도 이미 올린 글은 다시 올리지 않음
            already = r.key in state["posted"]
            if (args.backfill and config.DRY_RUN) or not already:
                queue.append((r, label))

    if bootstrapped:
        save_state(state)
        print("첫 실행 게시판: 현재 글들을 기준점으로 저장했습니다. 다음 실행부터 새 글만 올립니다.")

    queue.sort(key=lambda x: x[0].idx)  # 오래된 글부터
    done = 0
    for ref, label in queue:
        if done >= config.MAX_POSTS_PER_RUN:
            print(f"이번 실행 한도({config.MAX_POSTS_PER_RUN}건) 도달, 나머지는 다음 실행에서 처리")
            break
        fails = state["failures"].get(ref.key, 0)
        if fails >= config.MAX_FAILURES:
            continue
        print(f"■ {ref.key} {ref.title}")
        try:
            post = scraper.get_post(ref)
            media_id = process(post, label)
            if not config.DRY_RUN:
                state["posted"][ref.key] = {
                    "media_id": media_id,
                    "at": datetime.now(KST).isoformat(timespec="seconds"),
                    "title": post.title,
                }
                state["failures"].pop(ref.key, None)
                save_state(state)
            done += 1
        except Exception as e:
            state["failures"][ref.key] = fails + 1
            print(f"    ✗ 실패({fails + 1}/{config.MAX_FAILURES}): {config.redact(e)}")
            if not config.DRY_RUN:
                save_state(state)

    if not queue:
        print("새 글 없음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
