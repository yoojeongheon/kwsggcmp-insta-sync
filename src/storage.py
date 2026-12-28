"""Instagram이 가져갈 수 있도록 이미지를 잠시 공개 URL에 올려두는 곳 (Supabase Storage).
게시가 끝나면 바로 삭제한다."""
from __future__ import annotations

import requests

from . import config


def _headers(extra: dict | None = None) -> dict:
    key = config.SUPABASE_SERVICE_KEY
    h = {"apikey": key}
    # 구형 service_role 키(JWT)는 Authorization 헤더도 필요, 신형 secret 키(sb_secret_...)는 apikey 헤더만
    if not key.startswith("sb_"):
        h["Authorization"] = f"Bearer {key}"
    if extra:
        h.update(extra)
    return h


def upload(path: str, data: bytes) -> str:
    url = f"{config.SUPABASE_URL}/storage/v1/object/{config.SUPABASE_BUCKET}/{path}"
    r = requests.post(url, data=data, timeout=60,
                      headers=_headers({"Content-Type": "image/jpeg", "x-upsert": "true"}))
    r.raise_for_status()
    return f"{config.SUPABASE_URL}/storage/v1/object/public/{config.SUPABASE_BUCKET}/{path}"


def delete(paths: list[str]) -> None:
    if not paths:
        return
    url = f"{config.SUPABASE_URL}/storage/v1/object/{config.SUPABASE_BUCKET}"
    try:
        requests.delete(url, json={"prefixes": paths}, headers=_headers(), timeout=30)
    except requests.RequestException as e:
        print(f"  ! 임시 이미지 삭제 실패(다음에 수동 정리): {config.redact(e)}")


def ping() -> None:
    """무료 Supabase 프로젝트가 장기간 미사용으로 일시정지되지 않도록 매 실행마다 가볍게 호출."""
    if not (config.SUPABASE_URL and config.SUPABASE_SERVICE_KEY):
        return
    try:
        requests.post(
            f"{config.SUPABASE_URL}/storage/v1/object/list/{config.SUPABASE_BUCKET}",
            json={"prefix": "", "limit": 1}, headers=_headers(), timeout=20,
        )
    except requests.RequestException as e:
        print(f"  ! Supabase 연결 확인 실패: {config.redact(e)}")
