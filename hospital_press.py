# -*- coding: utf-8 -*-
"""병원 홈페이지에 올라온 보도자료 목록을 받아 docs/hospital_press.json에 둔다.

AI 분석 탭의 '보도자료로 나온 기사 (추정)'는 기사 모양만 보고 묶은 추정이다.
병원이 실제로 올린 보도자료와 맞춰 보면 그 묶음이 진짜 보도자료인지 확인할 수 있다.

받는 곳 (모두 공개 게시판, 날짜·제목과 그 글의 주소만 받는다):
  아산       https://news.amc.seoul.kr/news/con/list.do?pressChk=Y
  서울대     https://www.snuh.org/board/B003/list.do
  세브란스   https://sev.severance.healthcare/sev/news/press/report.do
  성모       https://www.cmcseoul.or.kr/page/board/news

삼성서울병원은 공개 보도자료 게시판을 찾지 못했다 — 홈페이지 메뉴·사이트맵에 없다.
그래서 삼성 묶음은 예전처럼 추정으로만 남는다.

가끔 손으로 돌린다. 기본은 2026-06-01까지(기사 수집 시작일 2026-06-11보다 앞) 거슬러 받는다.
    python hospital_press.py
    PRESS_FROM=2026-01-01 python hospital_press.py
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "hospital_press.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) hospital-news-dashboard"
FROM = os.environ.get("PRESS_FROM", "2026-06-01")
MAX_PAGES = 60     # 안전장치 — 날짜가 FROM 아래로 내려가면 그 전에 멈춘다
PAUSE = 0.4


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read().decode("utf-8", "replace")


def pull(site, i):
    """한 쪽을 받아 판다. 빈손이면 한 번 더 — 시간초과나 빈 쪽이 실제로 났다.

    2026-12-23에 돌렸을 때 서울대 7쪽이 시간초과로, 세브란스 2쪽이 빈 쪽으로 왔다.
    둘 다 `break`에 걸려 **거기서 멈췄고**, 서울대 98 → 60건 · 세브란스 58 → 12건으로
    줄어든 파일이 나왔습니다. 같은 주소를 바로 다시 부르면 둘 다 멀쩡히 옵니다.
    조용히 적게 받아 두는 것이 가장 나쁘므로 한 번 더 시도한다.
    """
    for attempt in (1, 2):
        try:
            got = site["parse"](fetch(site["page"](i), 30 if attempt == 1 else 60))
        except Exception as e:                      # noqa: BLE001
            print("  ! %s %d쪽 %s%s" % (site["group"], i + 1, e, " — 다시" if attempt == 1 else ""))
            got = []
        if got:
            return got
        if attempt == 1:
            time.sleep(2)
    return []


def clean(t):
    t = re.sub(r"<[^>]+>", " ", t)
    t = (t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<")
          .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))
    return re.sub(r"\s+", " ", t).strip()


# ── 아산: <ul class="contList"> 의 <li>, 날짜는 2026.11.09, 제목은 <strong> ──────
#    링크는 /news/con/detail.do?cntId=12657&pressChk=Y — 월간 리포트 카드의 '주요
#    보도자료' 줄이 기사가 아니라 이 뉴스룸 글로 가야 해서 함께 받는다.
def parse_asan(html):
    out = []
    for li in re.findall(r"<li>(.*?)</li>", html, re.S):
        d = re.search(r"(\d{4})\.(\d{2})\.(\d{2})", li)
        t = re.search(r"<strong>(.*?)</strong>", li, re.S)
        u = re.search(r'href="(/news/con/detail\.do\?[^"]+)"', li)
        if d and t:
            out.append(("%s-%s-%s" % d.groups(), clean(t.group(1)),
                        ASAN_HOST + u.group(1).replace("&amp;", "&") if u else ""))
    return out


# ── 서울대: <td class="board__tit"><a>제목</a></td> 뒤의 <td>에 2026-11-06 ──────
def parse_snuh(html):
    out = []
    for tr in re.findall(r"<tr>(.*?)</tr>", html, re.S):
        t = re.search(r'<td class="board__tit">\s*<a[^>]*>(.*?)</a>', tr, re.S)
        d = re.search(r"(\d{4}-\d{2}-\d{2})", tr)
        u = re.search(r'href="(https?://[^"]*view\.do\?[^"]+)"', tr)
        if d and t:
            out.append((d.group(1), clean(t.group(1)),
                        u.group(1).replace("&amp;", "&") if u else ""))
    return out


# ── 세브란스: <div class="bbs-item"> 안의 .subject 와 .date ─────────────────────
def parse_sev(html):
    out = []
    for item in re.findall(r'<div class="bbs-item.*?</a>', html, re.S):
        t = re.search(r'<strong class="subject">(.*?)</strong>', item, re.S)
        d = re.search(r'<span class="date">(\d{4}-\d{2}-\d{2})</span>', item)
        a = re.search(r'articleNo=(\d+)', item)
        if d and t:
            out.append((d.group(1), clean(t.group(1)),
                        SEV_VIEW % a.group(1) if a else ""))
    return out


# ── 성모: 게시판이 JSON API다. 화면은 Vue가 그려서 HTML에는 목록이 아예 없다 ──────
#    /api/article/41?p=쪽&s=개수&q={}
#    p·s·q라는 이름은 cmc.vue.js의 페이지 컴포넌트가 쓰는 것이고, 41은 보도자료
#    게시판 번호다(페이지의 <board-list board-no="41" board-id="news">).
#    총 건수는 응답 헤더 X-Cmc-Total-Count에 온다(2026-11-11 기준 1,906건).
#
#    날짜는 createdDt(epoch 밀리초)뿐이다. **KST로 읽어야 한다** — 돌리는 컴퓨터의
#    시간대로 읽으면 밤늦게 올린 보도자료의 날짜가 하루 밀린다.
#    응답에 기사 본문(content)까지 들어 있어 한 쪽이 1MB를 넘는다. 빼는 인자가 없어
#    그대로 받고 날짜·제목만 쓴다.
KST = timezone(timedelta(hours=9))
ASAN_HOST = "https://news.amc.seoul.kr"
SEV_VIEW = ("https://sev.severance.healthcare/sev/news/press/report.do"
            "?mode=view&articleNo=%s")
CMC_VIEW = "https://www.cmcseoul.or.kr/page/board/news/%s"


def parse_cmc(text):
    out = []
    for a in json.loads(text):
        ms, title = a.get("createdDt"), clean(a.get("title") or "")
        if not ms or not title:
            continue
        no = a.get("articleNo")
        out.append((datetime.fromtimestamp(ms / 1000, KST).strftime("%Y-%m-%d"), title,
                    CMC_VIEW % no if no else ""))
    return out


SITES = [
    {"group": "아산", "parse": parse_asan,
     "home": "https://news.amc.seoul.kr/news/con/list.do?pressChk=Y",
     "page": lambda i: "https://news.amc.seoul.kr/news/con/list.do?pressChk=Y&pageIndex=%d" % (i + 1)},
    {"group": "서울대", "parse": parse_snuh,
     "home": "https://www.snuh.org/board/B003/list.do",
     "page": lambda i: "https://www.snuh.org/board/B003/list.do?pageIndex=%d" % (i + 1)},
    {"group": "세브란스", "parse": parse_sev,
     "home": "https://sev.severance.healthcare/sev/news/press/report.do",
     "page": lambda i: ("https://sev.severance.healthcare/sev/news/press/report.do"
                        "?article.offset=%d&articleLimit=12" % (i * 12))},
    {"group": "성모", "parse": parse_cmc,
     "home": "https://www.cmcseoul.or.kr/page/board/news",
     "page": lambda i: ("https://www.cmcseoul.or.kr/api/article/41"
                        "?p=%d&s=100&q=%%7B%%7D" % (i + 1))},
]


def crawl(site):
    seen, rows = set(), []
    for i in range(MAX_PAGES):
        got = pull(site, i)
        if not got:
            break
        fresh = 0
        for ymd, title, url in got:
            key = (ymd, title)
            if not title or key in seen:
                continue
            seen.add(key)
            # 주소를 못 찾으면 빈 칸으로 둔다 — 게시판 구조가 바뀌어도 날짜·제목은 살린다
            rows.append([ymd, title, url] if url else [ymd, title])
            fresh += 1
        oldest = min(d for d, _, _ in got)
        print("  %s %d쪽 %d건 (새 %d, 가장 오래된 %s)" % (site["group"], i + 1, len(got), fresh, oldest))
        if oldest < FROM:
            break
        if fresh == 0:        # 같은 쪽을 계속 받고 있다 — 페이지 인자가 안 먹는 것
            break
        time.sleep(PAUSE)
    rows = [r for r in rows if r[0] >= FROM]
    rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
    return rows


def main():
    data, src = {}, {}
    for site in SITES:
        print("%s …" % site["group"])
        rows = crawl(site)
        if not rows:
            sys.exit("%s 보도자료를 한 건도 못 읽었습니다 — 게시판 구조가 바뀌었는지 보세요."
                     % site["group"])
        data[site["group"]] = rows
        src[site["group"]] = site["home"]
        print("  → %d건 (%s ~ %s)" % (len(rows), rows[-1][0], rows[0][0]))

    out = {
        "기준일": datetime.now().strftime("%Y-%m-%d"),
        "시작일": FROM,
        "출처": src,
        "없는곳": {"삼성": "공개 보도자료 게시판을 찾지 못했습니다"},
        "보도자료": data,
    }
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=0)
        f.write("\n")
    print("→ %s" % OUT)


if __name__ == "__main__":
    main()
