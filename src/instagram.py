"""Instagram Content Publishing API (Instagram 로그인 방식)."""
from __future__ import annotations

import time

import requests

from . import config


def _url(path: str) -> str:
    return f"{config.IG_HOST}/{config.IG_API_VERSION}/{path}"


def _post(path: str, data: dict) -> dict:
    data = {**data, "access_token": config.IG_ACCESS_TOKEN}
    r = requests.post(_url(path), data=data, timeout=60)
    if not r.ok:
        raise RuntimeError(f"Instagram API 오류 {r.status_code}: {r.text[:500]}")
    return r.json()


def _get(path: str, params: dict) -> dict:
    params = {**params, "access_token": config.IG_ACCESS_TOKEN}
    r = requests.get(_url(path), params=params, timeout=60)
    if not r.ok:
        raise RuntimeError(f"Instagram API 오류 {r.status_code}: {r.text[:500]}")
    return r.json()


def _wait_ready(container_id: str, timeout_s: int = 120) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        st = _get(container_id, {"fields": "status_code"}).get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"컨테이너 처리 실패: {st}")
        time.sleep(3)
    raise RuntimeError("컨테이너 처리 시간 초과")


def publish(image_urls: list[str], caption: str) -> str:
    uid = config.IG_USER_ID
    if len(image_urls) == 1:
        cid = _post(f"{uid}/media", {"image_url": image_urls[0], "caption": caption})["id"]
    else:
        children = []
        for u in image_urls[:10]:
            children.append(_post(f"{uid}/media", {"image_url": u, "is_carousel_item": "true"})["id"])
        for c in children:
            _wait_ready(c)
        cid = _post(f"{uid}/media", {
            "media_type": "CAROUSEL",
            "children": ",".join(children),
            "caption": caption,
        })["id"]
    _wait_ready(cid)
    return _post(f"{uid}/media_publish", {"creation_id": cid})["id"]


def publishing_quota() -> dict:
    return _get(f"{config.IG_USER_ID}/content_publishing_limit", {"fields": "quota_usage,config"})
