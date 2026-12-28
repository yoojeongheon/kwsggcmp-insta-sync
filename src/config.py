"""환경변수 기반 설정. GitHub Actions에서는 Secrets/Variables로 주입한다."""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    # GitHub Actions는 등록 안 된 변수를 빈 문자열로 넘기므로, 비어 있으면 기본값 사용
    v = os.environ.get(name, "").strip().strip('"').strip("'")
    # 시크릿에 "이름=값" 형태로 통째로 붙여넣은 경우 값만 사용
    if v.startswith(name + "="):
        v = v[len(name) + 1:].strip().strip('"').strip("'")
    return v or default


def redact(text: object) -> str:
    """로그에 토큰·키가 찍히지 않도록 가린다 (실행 로그는 공개될 수 있음)."""
    s = str(text)
    for secret in (IG_ACCESS_TOKEN, SUPABASE_SERVICE_KEY):
        if secret:
            s = s.replace(secret, "***")
    return re.sub(r"(access_token=)[^&\s'\")]+", r"\1***", s)


def _bool(name: str, default: bool = False) -> bool:
    v = _env(name)
    if not v:
        return default
    return v.lower() in ("1", "true", "yes", "y", "on")


# ── 사이트 ─────────────────────────────────────────────
SITE_BASE = _env("SITE_BASE", "https://kwsggcmp.co.kr")
FACILITY_NAME = _env("FACILITY_NAME", "경기북부아동일시보호소")
# "게시판코드:표시이름" 을 콤마로 구분
BOARDS = [
    tuple(x.split(":", 1))
    for x in _env("BOARDS", "board_gallery01:우리들 소식,board_notice03:후원 소식").split(",")
    if ":" in x
]

# ── 이미지 정책 ────────────────────────────────────────
# card_photos : 카드 표지 + 얼굴 블러 처리한 사진 (기본)
# photos      : 얼굴 블러 처리한 사진만 (사용 가능한 사진이 없으면 카드)
# card        : 사진은 쓰지 않고 카드 이미지만
IMAGE_MODE = _env("IMAGE_MODE", "card_photos")
# blur : 얼굴을 블러 처리해서 사용 / drop : 얼굴이 하나라도 잡힌 사진은 제외
FACE_POLICY = _env("FACE_POLICY", "blur")
# 얼굴 하나가 사진 면적의 이 비율보다 크면(클로즈업) 블러해도 식별 위험이 커서 사진을 제외
MAX_FACE_AREA_RATIO = float(_env("MAX_FACE_AREA_RATIO", "0.06"))
# 낮을수록 더 많이 잡음(오탐 증가). 아동 보호 목적이라 일부러 낮게 둔다.
FACE_SCORE_THRESHOLD = float(_env("FACE_SCORE_THRESHOLD", "0.35"))
# 사진 면적의 2%를 넘는 큰 얼굴에 적용하는 더 높은 기준 (배경을 얼굴로 착각하는 것 방지)
LARGE_FACE_SCORE = float(_env("LARGE_FACE_SCORE", "0.55"))
MAX_IMAGES = min(int(_env("MAX_IMAGES", "10")), 10)
IMAGE_SIZE = 1080
MODEL_PATH = ROOT / "models" / "face_detection_yunet_2023mar.onnx"

# ── 카드 디자인 ────────────────────────────────────────
# 기관 로고 색(남색·초록) 기반
CARD_BG = _env("CARD_BG", "#F5F8FC")
CARD_ACCENT = _env("CARD_ACCENT", "#1F3C88")   # 남색: 라벨, 구분선
CARD_ACCENT2 = _env("CARD_ACCENT2", "#7BB93C")  # 초록: 상단 바
CARD_TEXT = _env("CARD_TEXT", "#1B2338")
# 사진 여백 처리: blur = 같은 사진을 흐리게 깔아 채움 / 색상코드(#FFFFFF 등) = 단색 여백
PAD_MODE = _env("PAD_MODE", "blur")
FONT_BOLD = _env("FONT_BOLD", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
FONT_REGULAR = _env("FONT_REGULAR", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")

# ── 캡션 ──────────────────────────────────────────────
# HASHTAGS 변수를 설정하면 모든 게시판에 그 값만 사용. 비워두면 게시판별 기본값 사용
HASHTAGS = _env("HASHTAGS")
HASHTAGS_COMMON = "#경기북부아동일시보호소 #대한사회복지회"
BOARD_HASHTAGS = {
    "board_gallery01": "#아동보호 #의정부 #아이들의일상",
    "board_notice03": "#후원 #나눔 #감사합니다 #의정부",
}
CAPTION_FOOTER = _env(
    "CAPTION_FOOTER",
    "📍 경기북부아동일시보호소\n🔗 자세한 소식은 홈페이지(kwsggcmp.co.kr)에서 확인해 주세요.",
)
# 이 문자열로 시작하는 줄은 캡션에서 뺀다 (작성자·문의처 줄 등)
CAPTION_DROP_PREFIXES = [p for p in _env("CAPTION_DROP_PREFIXES", "※").split("|") if p]

# ── 실행 ──────────────────────────────────────────────
DRY_RUN = _bool("DRY_RUN", True)
MAX_POSTS_PER_RUN = int(_env("MAX_POSTS_PER_RUN", "2"))
MAX_FAILURES = 3
STATE_PATH = ROOT / "state" / "posted.json"
OUT_DIR = ROOT / "out"

# ── Instagram (통합 로그인 방식 API: graph.facebook.com + 시스템 사용자 토큰) ──
IG_USER_ID = re.sub(r"\D", "", _env("IG_USER_ID"))
# 토큰을 붙여넣을 때 줄바꿈·공백이 섞여 들어가는 경우 제거
IG_ACCESS_TOKEN = re.sub(r"\s+", "", _env("IG_ACCESS_TOKEN"))
IG_API_VERSION = _env("IG_API_VERSION", "v25.0")
IG_HOST = _env("IG_HOST", "https://graph.facebook.com")

# ── 임시 이미지 호스팅 (Supabase Storage, 공개 버킷) ──────
# "https://xxx.supabase.co/rest/v1/" 처럼 경로가 붙어 있어도 기본 주소만 사용
SUPABASE_URL = re.sub(r"(\.supabase\.co).*$", r"\1", _env("SUPABASE_URL").rstrip("/"))
SUPABASE_SERVICE_KEY = _env("SUPABASE_SERVICE_KEY")
SUPABASE_BUCKET = _env("SUPABASE_BUCKET", "insta-temp")
