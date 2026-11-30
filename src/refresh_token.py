"""장기 액세스 토큰(60일) 갱신. 새 토큰을 stdout으로만 출력한다(로그에 남기지 않도록 워크플로에서 바로 파이프)."""
import sys

import requests

from . import config

r = requests.get(
    f"{config.IG_HOST}/refresh_access_token",
    params={"grant_type": "ig_refresh_token", "access_token": config.IG_ACCESS_TOKEN},
    timeout=30,
)
if not r.ok:
    print(f"토큰 갱신 실패 {r.status_code}: {r.text[:300]}", file=sys.stderr)
    sys.exit(1)
data = r.json()
print(f"토큰 갱신 완료, 유효기간 {data.get('expires_in', 0) // 86400}일", file=sys.stderr)
sys.stdout.write(data["access_token"])
