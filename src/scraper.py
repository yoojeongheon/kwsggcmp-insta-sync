"""kwsggcmp.co.kr (Classic ASP 게시판) 목록·본문·이미지 수집."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, quote, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from . import config

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; kwsggcmp-insta-sync/1.0)",
    "Accept-Language": "ko-KR,ko;q=0.9",
})


@dataclass
class PostRef:
    board: str
    idx: int
    title: str
    url: str

    @property
    def key(self) -> str:
        return f"{self.board}:{self.idx}"


@dataclass
class Post:
    ref: PostRef
    title: str
    date: str
    body: str
    image_urls: list[str] = field(default_factory=list)


def _get_html(url: str) -> BeautifulSoup:
    r = session.get(url, timeout=30)
    r.raise_for_status()
    # 사이트가 EUC-KR(CP949)로 응답한다
    r.encoding = "cp949"
    return BeautifulSoup(r.text, "lxml")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def list_posts(board: str) -> list[PostRef]:
    """게시판 첫 페이지의 글 목록 (최신순)."""
    list_url = f"{config.SITE_BASE}/{board}/board_list.asp"
    soup = _get_html(list_url)
    refs: dict[int, PostRef] = {}
    for a in soup.select('a[href*="board_content.asp"]'):
        href = urljoin(list_url, a.get("href", ""))
        qs = parse_qs(urlparse(href).query)
        if "board_idx" not in qs:
            continue
        try:
            idx = int(qs["board_idx"][0])
        except ValueError:
            continue
        li = a.find_parent("li") or a.find_parent("tr")
        p = li.find("p") if li else None
        if p:
            for b in p.find_all("b"):  # 댓글 수 "(0)" 제거
                b.decompose()
            title = re.sub(r"\(\s*\)\s*$", "", _clean(p.get_text())).strip()
        else:
            title = _clean(a.get_text())
        refs[idx] = PostRef(board, idx, title, href)
    return sorted(refs.values(), key=lambda r: r.idx, reverse=True)


def _encode_url(url: str) -> str:
    """한글 파일명이 들어간 이미지 경로를 퍼센트 인코딩."""
    u = urlparse(url)
    return urlunparse(u._replace(path=quote(u.path, safe="/%")))


def get_post(ref: PostRef) -> Post:
    soup = _get_html(ref.url)
    table = soup.select_one("table.tableList")
    title, date = ref.title, ""
    if table:
        th = table.find("th")
        if th:
            title = _clean(th.get_text()) or title
        for h in table.find_all("th"):
            if "등록일" in h.get_text():
                td = h.find_next_sibling("td")
                if td:
                    date = _clean(td.get_text())
                break

    content = soup.select_one(".vw_content")
    if content is None and table:
        rows = table.find_all("tr")
        content = rows[-1] if rows else None
    if content is None:
        raise RuntimeError(f"본문을 찾지 못했습니다: {ref.url}")

    images = []
    for img in content.find_all("img"):
        src = img.get("src") or ""
        if not src or src.startswith("data:"):
            continue
        full = _encode_url(urljoin(ref.url, src))
        if full not in images:
            images.append(full)

    # 줄바꿈 보존해서 텍스트 추출
    for br in content.find_all("br"):
        br.replace_with("\n")
    for blk in content.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "tr"]):
        blk.append("\n")
    lines = [ln.replace("\xa0", " ").strip() for ln in content.get_text("").split("\n")]
    body = "\n".join(lines)
    return Post(ref=ref, title=title, date=date, body=body, image_urls=images)


def download(url: str) -> bytes:
    r = session.get(url, timeout=60)
    if r.status_code == 404:
        # 서버가 CP949로 인코딩된 경로를 기대하는 경우 재시도
        u = urlparse(url)
        from urllib.parse import unquote
        raw = unquote(u.path)
        alt = urlunparse(u._replace(path=quote(raw.encode("cp949"), safe="/")))
        r = session.get(alt, timeout=60)
    r.raise_for_status()
    return r.content
