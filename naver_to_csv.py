import os, csv, html, re
import requests
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

#test
# ── API 키 ────────────────────────────────────────────────────────────────────
CLIENT_ID     = os.environ.get("NAVER_CLIENT_ID",     "")
CLIENT_SECRET = os.environ.get("NAVER_CLIENT_SECRET", "")

# ── 병원별 검색 키워드 ────────────────────────────────────────────────────────
HOSPITAL_QUERIES = {
    # 재단 보도자료는 기사에 병원 이름이 안 나오는 경우가 많아 '서울아산병원'만으로는 빠진다
    # (2026-09 아산재단 네팔 구호 보도자료는 이 때문에 1건만 수집됐다).
    # 네이버는 공백을 AND로 처리하지 않아 '아산사회복지재단 심포지움'으로 검색하면
    # 재단과 무관한 심포지엄 기사가 쏟아진다. 그래서 재단 이름으로만 넓게 긁고
    # 아래 FOUNDATION_MUST_HAVE 로 추려 낸다.
    "아산":    ["서울아산병원", "아산병원", "아산사회복지재단", "아산재단"],
    # 울산의대 제거 → 의대입시/지역의사제/울산범죄 노이즈 주범
    # 성대의대/성균관의대 제거 → 삼성병원 제거 → 타병원/제약 노이즈
    "삼성":    ["삼성서울병원", "성균관의대"],
    # 연대병원/연세대병원 제거 → 무관 기사 유입
    "세브란스": ["세브란스병원", "연세암병원"],
    "서울대":  ["서울대학교병원", "서울대병원"],
    # 서울의대 제거 → "서울 의과대학 의대생" 등 무관 기사 대량 유입
    # 서울대학교병원 키워드로 충분히 커버됨
    "성모":    ["서울성모병원"],
}

# ── 제외 키워드 (제목+요약에 포함 시 수집 제외) ──────────────────────────────
EXCLUDE_KEYWORDS = {
    # 부고
    "부고", "부음", "별세", "타계", "빈소", "발인", "영결식",

    # 삼성 계열사 (병원 무관)
    "삼성전자", "삼성증권", "삼성물산", "삼성SDI", "삼성SDS",
    "삼성화재", "삼성생명", "삼성바이오",

    # 타병원 — 빅5 아닌 병원 (① 타병원 기사)
    "강북삼성병원", "분당서울대병원", "강남세브란스", "영동세브란스", "국제성모병원","인천성모병원","부천성모병원",
    "용인세브란스", "보라매병원", "세란병원", "강남베드로병원",
    "순천향대서울병원", "원주의료원", "소방병원", "서울의료원",
    "경기도의료원", "한림대성심병원", "고신대복음병원", "삼육보건대", "OK치과",

    # 연세유업 브랜드 (⑤ 세브란스 무관 브랜드)
    "연세유업", "세브란스케어",

    # 의대 입시/지역의사제 (④)
    "지역의사제", "수능최저", "수시 선발", "정시 선발", "의대 입시",
    "수시로 뽑", "편입학", "사주 컨설팅", "입결",

    # 제약/바이오 단순 홍보 (②)
    "ESG 보고서", "주요공시", "개장 전 주요", "제약 단신", "제약 브리핑",
    "제약공시", "바이오 브리핑", "제약소식", "제약업계 소식",
    "심포지엄 성료", "학술 심포지엄 개최", "MOU 체결", "업무협약 체결",

    # 부동산/지역개발 (③)
    "분양", "임대주택", "재건축", "스마트도시 조성", "복합문화중심도시",
    "배곧", "시흥시",

    # 범죄/사건사고 (⑥)
    "살인미수", "스토킹 살인", "살해미수",

    # 지자체/보건소 행사 (⑧)
    "왕진버스", "맨발걷기", "보건의료상생", "찾아가는 의료",

    # 주요공시/증권 (⑨)
    "주요공시", "개장 전",

    # ※ 기업·기관이 주체인 기사의 낱말은 아래 PARTNER_KEYWORDS로 옮겼습니다(2026-12-22).
    #    제목에 우리 병원 이름이 있으면 버리지 않습니다 — 제약사·VENDOR_RE와 같은 꼴입니다.
    # ※ 아이돌 이름은 2026-11-30에 뺐습니다 — 팀이 실적에 넣고 있어서입니다. 화면 쪽 주석 참조
    # ※ 다시 넣게 되면 '리노'·'아이엔'·'라이즈'는 넣지 말 것 — 리노베이션·넥스트라이즈·RISE 사업이 함께 걸린다
    # 스포츠 구단 — '삼성'·'아산'이 구단 이름과 겹쳐서 들어온다
    "충남아산FC", "라이온즈", "프로야구", "유격수", "[프로농구]", "하츠투하츠", "김상식",
    # ※ '감독'·'화백'·'병무청'은 넣지 말 것 — 금융감독원·관리감독, 황규백 화백 기부 기사,
    #    병역비리 관련 세브란스 기사가 함께 걸린다
    "박영대", "본인선택원",                                        # 보리작가 인터뷰 / 병무청 안내
    # ※ '썬더스'·'히어로즈'·'프로농구'는 넣지 말 것 — '아워히어로즈' 보도자료 기사가 걸린다

    # 인물/브랜드/기타 노이즈
    "김우빈", "김희선", "김동일", "파크로쉬", "추도사",
    "장미화", "홍수환", "조우신", "보령시장",
    "돌싱", "모친상", "부친상", "장례식장", "셀럽포토",
    "옥희", "서울시스터즈",
}

# ── 기업·기관이 주체인 기사의 낱말 (2026-12-22에 EXCLUDE_KEYWORDS에서 갈라냈습니다) ──
# 위 목록과 다른 점: **제목에 우리 병원 이름이 있으면 버리지 않습니다.**
# 갈라낸 이유 — 12/14 서울아산병원 암병원장 인사 단신이 통째로 빠졌습니다.
# 세계일보 `[인사] 현대해상 외`, 한국경제 `[인사] 교보생명 ; 현대해상 ; 현대C&R 등`은
# 본문에 우리 보직자 명단이 그대로 들어 있는데, 제목에 선 보험사 이름 하나 때문에
# 수집 단계에서 버려졌습니다. 조건 없는 낱말이라 `서울아산병원-현대해상 업무협약` 같은
# **우리가 주체인 기사도 함께 버립니다**(고치기 전 실제로 그랬습니다).
# 제약사(PHARMA_RE)·의료AI(VENDOR_RE)·부동산(REALTY_RE)이 이미 쓰는 것과 같은 가드입니다.
PARTNER_KEYWORDS = {
    "시몬스",                                                        # 침대 판매 연계 ESG 기부
    "한화생명", "NH농협생명", "농협생명", "현대해상", "교보생명", "DB손해보험", "메리츠화재",   # 보험사 제휴
    "신동국", "위약벌", "라데팡스", "송영숙", "임주현",                      # 한미약품 경영권 분쟁
    "KB국민은행", "신한금융", "하나은행", "우리은행", "IBK기업은행",            # 은행·금융 제휴
    "혁신도시", "랩허브", "대단지", "입주민", "아파트",                      # 부동산·단지 개발
    "비브레스트", "ICMRI", "듀켐바이오", "라덱셀", "쎄크",                   # 병원이 참여기관으로만 나오는 기업·학회 기사
    "레몬헬스케어", "GSK",
}

# ── 제외 매체 (이 매체의 기사는 수집 제외) ──────────────────────────────────
# vegannews(비건뉴스) — 병원 홈페이지의 질환백과를 통째로 베껴 하루 20~25건씩 쏟아낸다
# (2026-10-17 25건, 10-22 24건). 취재한 기사가 아니라 실적에도 들어가지 않는다.
EXCLUDE_MEDIA = {"celuvmedia", "vegannews"}

# ── 제외 패턴 (정규식 — 위 키워드로 못 잡는 케이스 보완) ─────────────────────
EXCLUDE_PATTERN = re.compile(
    r"(강북삼성|분당서울대|강남세브란스|영동세브란스|용인세브란스"
    r"|보라매병원|세란병원|강남베드로|삼육보건대"
    r"|연세유업|세브란스케어"
    r"|지역의사제|수능최저|의대\s*입시|수시\s*선발|편입학"
    r"|주요\s*공시|개장\s*전\s*주요|제약\s*단신|제약\s*브리핑|바이오\s*브리핑"
    r"|살인미수|스토킹\s*살인|살해미수|징역\s*\d+년"
    r"|속옷\s*훔|여성\s*속옷|도어록.*외워|옆집\s*침입|비밀번호\s*외워"
    r"|왕진버스|맨발걷기"
    r"|삼성전자|삼성증권|삼성바이오로직스"
    r"|LG화학|GC녹십자|대원제약|한미사이언스|에임드바이오"
    r"|분양\s*[0-9]|임대주택|재건축|스마트도시\s*조성|복합문화중심도시)"
)

CSV_PATH   = Path("docs/news.csv")
FIELDNAMES = ["날짜","병원그룹","검색어","매체","제목","교수명","요약","언론사원문","네이버링크","발행일시","수집일시",
              "기자명","지면","출입기자"]   # 뒤쪽 3개는 enrich_articles.py가 채움

KST         = timezone(timedelta(hours=9))
today       = datetime.now(KST).date()
target_date = today - timedelta(days=1)

MAX_BACKFILL_DAYS = 7   # 네이버 API가 되짚을 수 있는 현실적 한계

def _resolve_start_date():
    """CSV의 마지막 수집일 다음 날부터 수집.
    스케줄 실행이 지연·누락돼도 빠진 날짜를 다음 실행에서 자동으로 메운다.

    COLLECT_FROM=2026-06-11 처럼 날짜를 주면 그 날부터 다시 수집한다.
    검색어를 새로 넣었을 때 과거 기사를 한 번 채우려고 쓰는 수동 옵션이며,
    이미 저장된 기사는 링크·제목으로 걸러지므로 중복이 쌓이지 않는다."""
    forced = os.environ.get("COLLECT_FROM", "").strip()
    if forced:
        try:
            day = datetime.strptime(forced, "%Y-%m-%d").date()
            print(f"COLLECT_FROM 지정 — {day}부터 다시 수집합니다")
            return min(day, target_date)
        except ValueError:
            print(f"COLLECT_FROM 형식이 잘못됨({forced}) — 평소 규칙대로 진행")
    earliest = target_date - timedelta(days=MAX_BACKFILL_DAYS - 1)
    if not CSV_PATH.exists():
        return target_date
    last = None
    try:
        with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                d = (row.get("날짜") or "")[:10]
                if len(d) == 10 and (last is None or d > last):
                    last = d
    except Exception as e:
        print(f"CSV 마지막 날짜 확인 실패({e}) — 어제만 수집")
        return target_date
    if not last:
        return target_date
    nxt = datetime.strptime(last, "%Y-%m-%d").date() + timedelta(days=1)
    return max(min(nxt, target_date), earliest)

start_date = _resolve_start_date()
start_dt   = datetime(start_date.year, start_date.month, start_date.day, tzinfo=KST)
end_dt     = datetime(today.year,      today.month,      today.day,      tzinfo=KST)

# ── 매체 매핑 (출입기자리스트 기반) ──────────────────────────────────────────
MEDIA_MAP = {
    # 종합 일간지
    "chosun.com":"조선일보", "joongang.co.kr":"중앙일보", "joins.com":"중앙일보",
    "news.joins.com":"중앙일보", "donga.com":"동아일보", "hankookilbo.com":"한국일보",
    "hani.co.kr":"한겨레", "khan.co.kr":"경향신문", "kyunghyang.com":"경향신문",
    "seoul.co.kr":"서울신문", "kmib.co.kr":"국민일보", "segye.com":"세계일보",
    "munhwa.com":"문화일보", "naeil.com":"내일신문",
    # 경제지
    "hankyung.com":"한국경제", "mk.co.kr":"매일경제", "mkhealth.co.kr":"매경헬스",
    "sedaily.com":"서울경제", "fnnews.com":"파이낸셜뉴스", "mt.co.kr":"머니투데이",
    "heraldcorp.com":"헤럴드경제", "heraldm.com":"헤럴드경제",
    "asiae.co.kr":"아시아경제", "edaily.co.kr":"이데일리", "etnews.com":"전자신문",
    "ajunews.com":"아주경제", "chosunbiz.com":"조선비즈", "etoday.co.kr":"이투데이",
    "dt.co.kr":"디지털타임스",
    # 통신사
    "yna.co.kr":"연합뉴스", "news1.kr":"뉴스1", "newsis.com":"뉴시스",
    "newspim.com":"뉴스핌",
    # 공중파·종편
    "kbs.co.kr":"KBS", "news.kbs.co.kr":"KBS", "imbc.com":"MBC", "mbc.co.kr":"MBC",
    "imnews.imbc.com":"MBC", "news.sbs.co.kr":"SBS", "sbs.co.kr":"SBS",
    "jtbc.co.kr":"JTBC", "ytn.co.kr":"YTN", "mbn.co.kr":"MBN",
    "tvchosun.com":"TV조선", "ichannela.com":"채널A",
    "yonhapnewstv.co.kr":"연합뉴스TV", "obs.co.kr":"OBS", "ebs.co.kr":"EBS",
    # 일간지 헬스
    "healthchosun.com":"헬스조선", "k-health.com":"헬스경향",
    "kukinews.com":"쿠키뉴스", "kormedi.com":"코메디닷컴",
    # 주요 의료전문지
    "doctorsnews.co.kr":"의협신문", "bosa.co.kr":"의학신문",
    "whosaeng.com":"후생신보", "dailymedi.com":"데일리메디",
    "medicaltimes.com":"메디칼타임즈", "docdocdoc.co.kr":"청년의사",
    "monews.co.kr":"메디칼업저버", "medipana.com":"메디파나뉴스",
    "medigatenews.com":"메디게이트뉴스", "rapportian.com":"라포르시안",
    "mdtoday.co.kr":"메디컬투데이", "newsmp.com":"의약뉴스",
    "hitnews.co.kr":"히트뉴스", "koreabiomed.com":"코리아바이오메드",
    "pharmstoday.com":"메디팜스투데이", "ggmedinews.com":"경기메디뉴스",
    "bokuennews.com":"보건뉴스", "medicalworldnews.co.kr":"메디컬월드뉴스",
    "healthinnews.co.kr":"헬스인뉴스", "healtho.co.kr":"헬스오",
    "yakup.com":"약업신문", "kpanews.co.kr":"약사공론", "pharmnews.com":"팜뉴스",
    "ibric.org":"브릭", "medipharmtimes.com":"메디팜타임즈",
    # 인터넷 매체
    "wowtv.co.kr":"한경TV", "dailian.co.kr":"데일리안",
    "nocutnews.co.kr":"노컷뉴스", "cbs.co.kr":"CBS",
    "sisapress.com":"시사저널", "sisaweek.com":"시사위크",
    "newstomato.com":"뉴스토마토", "zdnet.co.kr":"지디넷코리아",
    "inews24.com":"아이뉴스24", "asiatoday.co.kr":"아시아투데이",
    "betanews.net":"베타뉴스", "newsway.co.kr":"뉴스웨이",
    "greened.kr":"녹색경제신문", "veritas-a.com":"베리타스알파",
    "paxnetnews.com":"팍스넷뉴스", "100ssd.co.kr":"백세시대",
    "healthi.kr":"헬스앤라이프", "econovill.com":"이코노믹리뷰",
    "newsquest.co.kr":"뉴스퀘스트", "biztribune.co.kr":"비즈트리뷴",
    "ebn.co.kr":"EBN", "mtn.co.kr":"머니투데이방송",
    "seoulwire.com":"서울와이어", "todaykorea.co.kr":"투데이코리아",
    "news2day.co.kr":"뉴스투데이", "mydaily.co.kr":"마이데일리",
    "g-enews.com":"글로벌이코노믹", "thedailypost.kr":"데일리포스트",
    "enewstoday.co.kr":"이뉴스투데이", "megaeconomy.co.kr":"메가경제",
    "wikileaks-kr.org":"위키리크스한국", "nbntv.co.kr":"NBN",
    "lifein.co.kr":"라이프인", "widedaily.com":"와이드데일리",
    "topstarnews.com":"탑스타뉴스", "thepowernews.co.kr":"더파워뉴스",
    "thepublic.kr":"더퍼블릭", "ziks.net":"직썰",
    "iusm.co.kr":"울산의대뉴스", "dongascience.com":"동아사이언스",
    "joins.co.kr":"중앙일보", "joynews24.com":"조이뉴스24",
    "kukinews.com":"쿠키뉴스", "newdailybiz.co.kr":"뉴데일리경제",
    "cbsnews.co.kr":"CBS", "menews.co.kr":"모닝경제",
    "kben.co.kr":"기업경제신문", "emoneynews.co.kr":"이머니뉴스",
    "wiznews.co.kr":"위즈뉴스", "aitimes.com":"인공지능신문",
    "mdcreport.naver.com":"메디컬리포트뉴스",
    "kmedinfo":"e-의료정보", "doctorstimes":"의사신문",
    "sportsworldi":"스포츠월드", "gukjenews":"국제뉴스",
    "dynews":"동양일보", "thefirstmedia":"더퍼스트",
    "lawissue.co.kr":"로이슈", "cnbizm.com":"CNB저널", "jemin.com":"제민일보",
    "starnewskorea.com":"스타뉴스", "biznews.co.kr":"비즈월드",
    "viva100.com":"브릿지경제", "worktoday.co.kr":"워크투데이",
    "ccdailynews.com":"충청데일리", "hidoc.co.kr":"하이닥", "sportsq.co.kr":"스포츠Q",
}

# 네이버 뉴스 링크일 때 originallink 없는 경우 처리용 도메인 블랙리스트
NAVER_DOMAINS = {"news.naver.com", "n.news.naver.com", "m.news.naver.com"}


def clean_text(t):
    return html.unescape(re.sub(r"<.*?>", "", t)).strip()

def extract_media(orig_url, naver_url=""):
    """언론사 원문 URL 우선, 없으면 빈 문자열 (네이버 도메인은 무의미)"""
    for url in [orig_url, naver_url]:
        if not url:
            continue
        try:
            domain = re.sub(r"https?://(www\.)?", "", url).split("/")[0].lower()
            if domain in NAVER_DOMAINS:
                continue
            # **가장 긴 키가 이긴다** — 화면의 `mediaName()`과 같은 기준이다.
            # 먼저 걸리는 키로 정하면 앞에 적힌 짧은 키가 남의 도메인을 먹는다:
            # `chosun.com`이 `news.tvchosun.com`을 가로채 TV조선 기사 107건이
            # 전부 `조선일보`로 저장돼 있었다(2026-12-07 발견).
            # CSV에 한글 이름이 박히면 화면에서 되돌릴 수 없으므로 여기서 막아야 한다
            best = max((k for k in MEDIA_MAP if k in domain), key=len, default=None)
            if best:
                return MEDIA_MAP[best]
            # 매핑 없으면 도메인 두 번째 파트 (co.kr 앞)
            parts = domain.split(".")
            if len(parts) >= 2:
                # example.co.kr → example / example.com → example
                if parts[-1] in ("kr","jp","cn","uk") and len(parts) >= 3:
                    return parts[-3]
                return parts[-2]
            return domain
        except Exception:
            continue
    return ""

# ── 교수명 추출 ──────────────────────────────────────────────────────────────
# docs/index.html의 isPersonName·extractProfessor와 같은 규칙이다. 한쪽만 고치지 말 것.
# 오탐 대부분은 '혈액종양내과 교수'의 꼬리를 이름으로 오인한 것이었다(→ 양내과).
# 그래서 이름 앞에 한글이 붙어 있으면 이름으로 보지 않는다(경계 검사)가 핵심 규칙이다.
SURNAMES = set("강견경계고공곽구국권근금기길김나남노다도동라류마맹명모목문민박반방배백범변복봉부빈"
               "사삼상서석선설성소손송승시신심안양어엄여연염예오옥온왕용우원위유육윤은음이인임장전정"
               "제조종주지진차창채천초최추탁태판팽편평표피하학한함해허현형호홍화황")
SURNAMES2 = {"남궁", "황보", "제갈", "사공", "선우", "서문", "독고", "동방", "어금", "강전", "망절"}
# 이름 자리에 자주 끼어드는 일반어·직함·진료과 어근 (수집 데이터에서 실제로 잡히던 것들)
NOT_NAME = set("""
서울 서울권 지방권 경인권 전국 지역 지방 지난 이번 이어 이후 이전 오전 오후 공동 신임 차기 최근 당시
기존 향후 현재 관련 대상 이날 이때 주요 국내 해외 국제 세계 우리 자신 사람 환자 의사 간호 진료
임상 명예 석좌 주임 초빙 겸임 객원 특임 전임 부임 담당 지도 발표 조사 분석 개발 초청 위촉 추대
취임 우수 고려해 이상 이하 미만 초과 대해 통해 위해 따라 함께 각각 이런 그런 어떤 이제 아직 이미
다시 매우 가장 더욱 아주 정말 바로 결국 물론 사실 우선 일단 제일 향년 본인 최고 최대 최초 최신
다음 처음 실제 특히 다만 또한 한편 아울러 동시 이용 사용 적용 포함 제외 확인 예상 전망 계획 예정
결정 시작 종료 소아 산부 정형 흉부 신경 비뇨 피부 정신 가정 응급 영상 병리 재활 마취 예방 종양
혈액 순환 호흡 소화 내분 감염 완화 중환 통증 부속 선정 명의 한국 미국 일본 중국 영국 독일 호주
대만 유럽 남미 북미 아시아
""".split())
NOT_NAME_RE = re.compile(r"병원|의원|센터|학과|학부|의대|대학|학교|연구|재단|학회|협회|공단|본부|지부|교실|클리닉|보건소|의료원")
# '이 부회장은', '장 박사는'처럼 직함이 이름 자리에 오는 경우 (조사가 붙어도 걸러낸다)
TITLE_WORD_RE = re.compile(r"(?:회장|이사장|원장|총장|학장|소장|실장|팀장|본부장|박사|교수|대표|위원|의원|장관|차관|사장|부장|국장)(?:은|는|이|가|도|의|를|을)?$")

_NAME = r"[가-힣]{2,4}"
# 신문은 이름 뒤에 괄호를 붙인다 — 나이 `원혜성(61)`, 사진 표시 `위성봉(사진)`,
# 여럿이 찍힌 사진이면 `(사진 왼쪽)`·`(사진 오른쪽)`. 이게 이름과 소속 사이를 끊어
# '위성봉(사진) 서울아산병원 심장내과 교수'가 통째로 안 잡혔다.
# 아무 괄호나 허용하면 '(서울아산병원 교수)'까지 삼키므로 아래로만 한정한다
_PAREN = r"(?:\d{1,3}|사진[^)]{0,10}|왼쪽|오른쪽|가운데)"
_AGE = r"(?:\s*\(" + _PAREN + r"\))?"
_CHAIN = _NAME + _AGE + r"(?:\s*[·ㆍ‧•]\s*" + _NAME + _AGE + r")*"      # 장윤혁·이순태 교수
_TITLE = r"(?:주임|책임|명예|석좌|특임|초빙|겸임|객원|임상|진료|전임|정|부|조)*"   # 임상조교수·명예교수
# '서준범 서울아산병원 교수'처럼 이름과 '교수' 사이에 소속이 끼는 형태가 많다.
# 아무 단어나 허용하면 '서울 아산병원 교수'가 이름 '서울'이 되므로, 소속으로 보이는 말만 허용한다.
_AFFIL = r"(?:[가-힣]{1,10}(?:병원|의원|센터|의대|대학교|대학|학교|교실|연구소|연구원|학부|의료원|보건소)|[가-힣]{1,8}[과대])"
_HOLDER = r"(?:이사장|학회장|부회장|회장|위원장|원장|소장|센터장|단장|실장|본부장|팀장|대표|교수)"
_SLASH_NAME = r"(?:[가-힣]{2,4}|[가-힣](?:\s[가-힣]){1,3})"   # 방송 자막의 이름 자리
_DEPT = r"[가-힣]{2,14}(?:센터|내과|외과|의학과|치과|병리과|소아과|산부인과|정형외과|신경과|피부과|안과|비뇨의학과|이비인후과|응급의학과|재활의학과|가정의학과|핵의학과|신장내과)"   # 요약이 잘린 자리에서 이름 뒤에 오는 진료과·센터
PROF_PATTERNS = [
    re.compile(r"(?:^|[^가-힣])(" + _CHAIN + r")\s+(?:" + _AFFIL + r"\s+){0,2}" + _TITLE + r"교수"),
    re.compile(r"(?:^|[^가-힣])(" + _CHAIN + r")\s+(?:전문의|과장|원장)(?![가-힣])"),
    # '김민선 대한비만학회 이사장(서울아산병원 내분비내과 교수)' — 학회 직함을 앞에 적고
    # 소속과 '교수'는 괄호에 넣는 형태. 괄호 앞을 아무 말이나 허용하면 '마련해야'·'위태로운'
    # 같은 조각이 이름으로 잡히므로 직함 낱말이 바로 앞에 오는 것만 인정한다.
    re.compile(r"(?:^|[^가-힣])(" + _CHAIN + r")\s+(?:[가-힣]{2,12}\s*)?" + _HOLDER
               + r"\s*\(\s*[가-힣]{0,12}(?:병원|의대|대학교|의료원)[^)]{0,15}교수\s*\)"),
    # 방송 자막은 '[김효원/서울아산병원 소아정신건강의학과 교수 : …]' 꼴로 적고,
    # YTN은 '[이 동 윤 / 서울아산병원 핵의학과 교수 : …]'처럼 이름을 한 음절씩 띄운다.
    # 이름 자리를 '붙여 쓴 2~4자'와 '한 음절씩 띄운 것' 둘로만 한정한다 — 음절 사이에
    # 아무 공백이나 허용하면 '누적환자 1399명 박채령 / …'이 '명박채령'으로 잡힌다.
    re.compile(r"(?:^|[^가-힣])(" + _SLASH_NAME + r")\s*/\s*(?:" + _AFFIL + r"\s*){0,2}" + _TITLE + r"교수"),
    # 요약이 '…이범희 의학유전학센터…'에서 잘려 '교수'가 날아간 경우. 네이버 요약은
    # 길이로 자르기 때문에 소속 한가운데서 끊기는 일이 잦다. 잘린 끝자리에서만,
    # 그리고 진료과·센터 이름이 바로 뒤따를 때만 인정한다 — 그래야 '교수'라는 근거가
    # 없는데도 이름으로 보는 범위가 요약 맨 끝 한 자리로 묶인다.
    re.compile(r"(?:^|[^가-힣])(" + _NAME + r")\s+" + _DEPT + r"\s*(?:\.\.\.|…)\s*$"),
]

def is_person_name(name):
    if not name or not (2 <= len(name) <= 4):
        return False
    if name in NOT_NAME or NOT_NAME_RE.search(name) or TITLE_WORD_RE.search(name):
        return False
    if name.endswith("과"):      # 내과·안과·신경과
        return False
    if name.endswith("대"):      # 연세대·충남대 같은 대학 약칭
        return False
    # 조사·어미로 끝나는 조각 — '전임의와'·'전문의로'·'시작으로'·'방문해'가 이름으로 잡혔다.
    # '서'는 뺄 수 없다 (이준서·구용서·박원서가 실제 이름이다)
    if re.search(r"[로와해고며]$", name):
        return False
    return name[:2] in SURNAMES2 or name[0] in SURNAMES

def extract_professor(title, summary):
    """제목+요약에서 교수명 추출 (최대 3명)"""
    combined = title + " " + summary
    found = []
    for pat in PROF_PATTERNS:
        for m in pat.finditer(combined):
            # 공백을 먼저 지우므로 '(사진 왼쪽)'은 '(사진왼쪽)'이 된다. 괄호 안은
            # 위 _PAREN이 허용한 것만 들어올 수 있어 통째로 떼어도 안전하다
            for name in re.split(r"[·ㆍ‧•]+",
                                 re.sub(r"\([^)]*\)", "", re.sub(r"\s+", "", m.group(1)))):
                if is_person_name(name) and name not in found:
                    found.append(name)
    return ", ".join(found[:3])

# '아산사회복지재단'으로 긁으면 재단 이름이 스쳐 갈 뿐인 기업·지자체 기사도 딸려 온다
# (쿠팡 가전행사, HD현대 정기선 회장, 천안시 소식 등). 재단이 실제로 주체인 기사만 남긴다.
# '아산재단'은 네이버가 '아산'+'재단'으로 쪼개 찾아 충남 아산시 기사(소상공인 특례보증,
# 학교급식)를 쏟아낸다. 그래도 검색어로 넣는 이유는, 재단을 줄여 쓴 기사가 긴 이름으로는
# 안 걸리기 때문이다. 쏟아지는 쪽은 keep_foundation()이 막는다 —
# FOUNDATION_MUST_HAVE에 재단 이름이 그대로 들어 있어야 하므로 아산시 기사는 통과하지 못한다
FOUNDATION_QUERIES = ("아산사회복지재단", "아산재단")
FOUNDATION_MUST_HAVE = ("아산사회복지재단", "아산재단")
# 주의: '복지'·'재단'·'사회'는 넣지 말 것 — '아산사회복지재단' 자체에 들어 있어 조건이 무력해진다
FOUNDATION_TOPICS = ("아산의학상", "아산상", "심포지", "장학", "수여식", "학술",
                     "구호", "성금", "기부", "후원", "봉사", "지원사업", "의료봉사")


# 화면 쪽 isNoise()에도 같은 규칙이 있다 — 한쪽만 고치지 말 것
MED_SCHOOL_RE = re.compile(r"의대|의과대학|의예과")
ADMISSION_RE  = re.compile(r"지역선발|지역인재|수시|정시|합격선|등급컷|모집요강|증원|입시|내신")
OTHER_ASAN_RE = re.compile(r"강릉아산병원|정선아산병원|보성아산병원|홍천아산병원|영덕아산병원|보령아산병원"
                           r"|금강아산병원|정읍아산병원|아산충무병원|아산시|아산소방서|아산경찰|충남 아산"
                           r"|아산 경찰병원|현대아산|아산 탕정|아산캠퍼스|아산의학관")
PHARMA_RE = re.compile(r"유한양행|대웅제약|한미약품|종근당|녹십자|제일약품|동아에스티|JW중외제약|셀트리온"
                       r"|HK이노엔|일동제약|삼일제약|보령제약|광동제약|휴젤|메디톡스|온코닉|시지바이오"
                       r"|아스트라제네카|로슈|화이자|MSD|노바티스|길리어드|애브비|베링거|암젠|사노피|얀센")
# 의료 AI·진단 기업이 주체인 기사 — 제약사와 달리 '교수 코멘트' 예외를 두지 않는다.
# 에이아이트릭스 대표가 세브란스병원 교수라, 예외를 두면 회사 경영 기사까지 남는다.
# 화면 쪽 VENDOR_RE에도 같은 목록이 있다
VENDOR_RE = re.compile(r"에이아이트릭스")
# 부동산 분양·임대 기사 — 병원이 '○○병원 인접' 같은 입지 설명으로만 나온다.
# 모델하우스 탐방·견본주택 개관·임차인 모집 기사가 같은 단지로 수십 건씩 들어온다
# (청라 아크원 푸르지오 10건, 이대역 마포 프론티어 14건).
# 제목에 병원 이름이 있으면 남긴다 — 송도 세브란스 사업비 기사처럼 진짜 병원 기사가 있다.
# ※ '청약'·'역세권'·'시행사'·'지식산업센터'·'웃돈'은 넣지 말 것. 전부 재 보고 뺐다 —
#    코스닥 공모주 청약(스카이랩스 4건), 월곶 역세권 현장 점검, 길리어드 행사의 '시행사',
#    광교덴티움지식산업센터(덴티움 4건), '전국 평균 웃돈'(웃돌다)이 함께 걸린다
# 화면 쪽 REALTY_RE에도 같은 목록이 있다
REALTY_RE = re.compile(r"모델하우스|견본주택|분양홍보관|전용면적|분양가|분양권|입주자 모집|주상복합|생활숙박|타운하우스|테라스하우스|미분양|청약통장|특별공급|조합원 모집|오피스텔|임차인 모집|단기임대|민간임대")
HOSP_NAME_RE = re.compile(r"아산병원|삼성서울병원|세브란스|서울대병원|서울대학교병원|서울성모병원|연세암병원")
# 인사·부고 단신 — 여러 기관의 인사를 한 기사에 몰아 적는 꼴 (2026-12-22)
# 이런 기사에 걸리는 제외 낱말은 **거의 다 남의 기관 이야기**다. 12/14 암병원장 인사가
# 세계일보·한국경제·디지털타임스·이데일리에서 보험사 이름 때문에 통째로 빠졌다.
# ※ '인사이트'·'인사이드'·'인사청문'·'인사혁신처'는 인사 단신이 아니다 — 빼야 한다
#   (`[인사이트 뉴스]`·`[재계 인사이드]`·`홍익표 인사청문회`가 실제로 걸렸다).
ROSTER_TITLE_RE = re.compile(
    r"^\s*\[[^\]]*인사(?!이트|이드|청문|혁신)[^\]]*\]"   # [인사] / [인사종합·14일] / [경제계 인사] / [오늘의 인사 및 동정]
    r"|^\s*인사(?!이트|이드|청문|혁신)[\s\-·:]"          # 인사-이종원 암병원장 외 서울아산병원 보직
    r"|^\s*\d{1,2}월\s*\d{1,2}일\s*인사"                 # 12월15일 인사
    r"|인사\s*종합"                                      # 오늘의 인사 종합
)
# 단신 예외는 **우리 병원 이름이 글자 그대로 있을 때만** 연다.
# HOSP_NAME_RE의 느슨한 `아산병원`을 쓰면 강릉아산병원 인사까지 들어온다.
OURS_NAME_RE = re.compile(r"서울아산병원|삼성서울병원|신촌세브란스|세브란스병원|연세암병원"
                          r"|서울대학교병원|서울대병원|서울성모병원")
HOSP_PROF_RE = re.compile(r"(아산병원|삼성서울병원|세브란스|서울대병원|서울대학교병원|서울성모병원|연세암병원)[^.]{0,40}교수")
# 분원 기사 — 본원 이름이 함께 나오지 않으면 그 분원 기사로 본다
BRANCH_RULES = [
    (re.compile(r"은평성모병원|여의도성모병원|의정부성모병원|대전성모병원|성빈센트병원"
                r"|성바오로병원|동두천성모병원|포천성모병원"), "서울성모병원"),
    # 원주세브란스기독병원 — 연세대 원주캠퍼스 소속 별개 병원. 원주 지역 기사가 대량으로 딸려 온다
    (re.compile(r"원주세브란스|세브란스기독병원"), "세브란스병원"),
]


# 다른 병원이 제목의 주인공인 기사 — 네이버가 '서울대학교병원'을 '서울대학교'+'병원'으로
# 쪼개 찾는 탓에 서울성모병원·순천향대 기사가 서울대 기사로 딸려 온다.
# 화면 쪽 isOtherHospitalStory()에도 같은 규칙이 있다
OTHER_HOSP_RE = re.compile(
    r"순천향|고려대학교병원|고대안암|고대구로|한양대병원|중앙대병원|건국대병원|경희대병원"
    r"|이대목동|이대서울|가천대길병원|아주대병원|인하대병원|단국대병원|원광대병원|조선대병원"
    r"|전남대병원|전북대병원|충남대병원|충북대병원|경북대병원|부산대병원|강원대병원|제주대병원"
    r"|차병원|국립암센터|국립중앙의료원|백병원|강북삼성병원|한림대성심|명지병원|제생병원"
    r"|양지병원|을지대병원|동아대병원")
# loose는 공동연구로 이름만 올린 경우를 살리기 위한 것 —
# '아주대병원·서울대, 체내 분해형 무선 전자약 개발'처럼 제목에 우리 약칭이 있으면 남긴다.
# 빅5를 나열한 정책 기사('서울아산·세브란스…')를 지키는 것도 이 loose다
GROUP_NAME = {
    "아산":    (re.compile(r"서울아산병원|아산병원|아산사회복지재단"), re.compile(r"아산|울산대")),
    "삼성":    (re.compile(r"삼성서울병원"),                       re.compile(r"삼성|성균관")),
    "세브란스": (re.compile(r"세브란스|연세암병원"),                  re.compile(r"세브란스|연세")),
    "서울대":  (re.compile(r"서울대병원|서울대학교병원"),              re.compile(r"서울대|서울의대")),
    "성모":    (re.compile(r"서울성모병원"),                       re.compile(r"성모|가톨릭")),
}


def is_other_hospital_story(group: str, title: str, combined: str) -> bool:
    """다른 병원이 주인공인 기사인가 — 화면 isOtherHospitalStory()와 같은 규칙"""
    pair = GROUP_NAME.get(group)
    if not pair:
        return False
    full, loose = pair

    def other(s: str) -> bool:
        return bool(OTHER_HOSP_RE.search(s)) or any(
            f.search(s) for k, (f, _) in GROUP_NAME.items() if k != group)

    # (1) 제목에 다른 병원이 박혀 있고, 우리 이름이 요약에도 없을 때
    if not full.search(combined) and not loose.search(title) and other(title):
        return True
    # (2) 제목엔 아무 병원도 없고 요약의 주인공이 다른 병원일 때 —
    #     '혈액형 다른 아내가 신장 기증…새 삶 찾은 남편'(요약이 가톨릭대 서울성모병원)이
    #     서울대 기사로 남아 있었다. 여기서는 우리 약칭도 요약까지 넓혀 본다.
    #     제목만 보고 가리면 빅5를 나열한 정책 기사('서울아산·세브란스…'처럼 '병원'이
    #     안 붙은 표기)가 통째로 날아간다
    return not loose.search(combined) and other(combined)


def is_branch_article(title: str, combined: str) -> bool:
    return any((pat.search(combined) and main not in combined)
               or (pat.search(title) and main not in title)
               for pat, main in BRANCH_RULES)


def keep_foundation(title: str, summary: str = "") -> bool:
    """재단 기사인지 — 재단 이름이 있고, 재단이 하는 일에 해당하는 말이 함께 있어야 한다"""
    combined = title + " " + summary
    if not any(k in combined for k in FOUNDATION_MUST_HAVE):
        return False
    return any(k in combined for k in FOUNDATION_TOPICS)


def is_roster_notice(title: str, combined: str) -> bool:
    """여러 기관 인사를 몰아 적은 단신이고, 우리 병원 이름이 글자 그대로 들어 있는가.
    이런 기사는 제외 낱말이 걸려도 남긴다 — 걸리는 낱말이 남의 기관 이야기다."""
    return bool(ROSTER_TITLE_RE.search(title) and OURS_NAME_RE.search(combined))


def is_excluded(title: str, summary: str = "", group: str = "") -> bool:
    combined = title + " " + summary
    # 인사 단신 예외 — 가장 먼저 본다 (아래 규칙이 전부 남의 기관 이름에 걸리기 때문)
    if is_roster_notice(title, combined):
        return False
    # 다른 병원이 주인공인 기사 (병원그룹을 알 때만 판정한다)
    if group and is_other_hospital_story(group, title, combined):
        return True
    # 연예인·팬덤 생일 기부는 2026-11-30에 가리지 않기로 했습니다 — 실적 엑셀과 맞춰 보니
    # 팀이 실적에 넣고 있었습니다. 화면 쪽 isNoise()에서도 같이 뺐습니다
    # 의대 입시 기사 — 병원 뉴스가 아니라 입시 뉴스다 (지역선발·수시 합격선 등)
    if MED_SCHOOL_RE.search(combined) and ADMISSION_RE.search(combined):
        return True
    # 강릉·정읍아산병원, 충남 아산시 등 — 서울아산병원이 함께 나오면 우리 기사일 수 있어 남긴다
    if OTHER_ASAN_RE.search(combined) and "서울아산병원" not in combined:
        return True
    # 제약사가 주체인 기사 — 병원 이름이 제목에 없고 '○○병원 … 교수' 코멘트도 없으면
    # 병원이 스쳐 지나갈 뿐이다. 교수가 나오는 기사는 실적에 잡히므로 남긴다
    if (PHARMA_RE.search(combined) and not HOSP_NAME_RE.search(title)
            and not HOSP_PROF_RE.search(combined)):
        return True
    # 의료 AI·진단 기업 — 교수 코멘트 예외 없이, 제목에 병원 이름이 없으면 뺀다
    if VENDOR_RE.search(combined) and not HOSP_NAME_RE.search(title):
        return True
    # 부동산 분양·임대 기사 (위 REALTY_RE 참조)
    if REALTY_RE.search(combined) and not HOSP_NAME_RE.search(title):
        return True
    if is_branch_article(title, combined):
        return True
    # 기업·기관이 주체인 기사 — 제목에 병원 이름이 있으면 우리 기사라 남긴다
    if (not HOSP_NAME_RE.search(title)
            and any(kw in combined for kw in PARTNER_KEYWORDS)):
        return True
    # 키워드 제외
    if any(kw in combined for kw in EXCLUDE_KEYWORDS):
        return True
    # 패턴 제외
    if EXCLUDE_PATTERN.search(combined):
        return True
    return False

def title_key(title, media=""):
    """제목 정규화: 특수문자 모두 제거 후 앞 30자로 중복 감지.

    **매체까지 묶어서 봅니다**(2026-12-22). 전에는 제목만 봐서, 신문 여럿이 똑같은 제목으로
    내는 단신이 하루에 한 건만 남았습니다 — 인사·부고·운세가 전부 그렇습니다.
    12/14~12/16 지면기사 5,082건을 세어 보니 같은 날 두 신문이 똑같은 키를 쓴 짝이 17건이고
    (`인사`, `인사 고용노동부 외`, `인사 법제처 外`, `부고`, `오늘의 운세`),
    문화일보 `[인사]서울아산병원`과 전자신문 `[인사] 서울아산병원`도 그 짝이었습니다.
    매체가 다르면 별개 실적이므로 둘 다 남겨야 맞습니다.
    같은 매체 안에서는 전과 똑같이 한 건만 남습니다(모바일·데스크톱 중복 주소 등).
    **화면 쪽 parseCSV의 중복 제거도 같은 기준입니다. 한쪽만 고치지 마세요.**
    """
    t = re.sub(r"[^\w가-힣a-zA-Z0-9]", "", title)
    if not t:
        return ""
    return (media or "") + "|" + t.lower()[:30]

def collect_news(query, group=""):
    collected, now = [], datetime.now(KST)
    for start in range(1, 1001, 100):
        try:
            resp = requests.get(
                "https://openapi.naver.com/v1/search/news.json",
                headers={"X-Naver-Client-Id":CLIENT_ID,"X-Naver-Client-Secret":CLIENT_SECRET},
                params={"query":query,"display":100,"start":start,"sort":"date"},
                timeout=10,
            )
            resp.raise_for_status()
        except Exception as e:
            print(f"  API 오류: {e}"); break

        items = resp.json().get("items", [])
        if not items: break

        for item in items:
            pub_dt = parsedate_to_datetime(item["pubDate"]).astimezone(KST)
            if start_dt <= pub_dt < end_dt:
                title = clean_text(item.get("title",""))
                summ  = clean_text(item.get("description",""))
                if query in FOUNDATION_QUERIES and not keep_foundation(title, summ):
                    continue
                if not is_excluded(title, summ, group):
                    orig  = item.get("originallink","")
                    naver = item.get("link","")
                    # 제외 매체 체크
                    url_check = (orig or naver or "").lower()
                    if any(em in url_check for em in EXCLUDE_MEDIA):
                        continue
                    collected.append({
                        "날짜":     pub_dt.strftime("%Y-%m-%d"),
                        "검색어":   query,
                        "매체":     extract_media(orig, naver),
                        "제목":     title,
                        "교수명":   extract_professor(title, summ),
                        "요약":     summ,
                        "언론사원문": orig,
                        "네이버링크": naver,
                        "발행일시": pub_dt.strftime("%Y-%m-%d %H:%M"),
                        "수집일시": now.strftime("%Y-%m-%d %H:%M"),
                    })

        last_pub = parsedate_to_datetime(items[-1]["pubDate"]).astimezone(KST)
        if last_pub < start_dt: break
    return collected

def load_saved_urls():
    """이미 저장된 기사 링크. 백필로 같은 날짜를 다시 수집해도 중복으로 쌓이지 않게 한다.
    제목은 쓰지 않는다 — '[오늘의 인사]'처럼 매번 같은 제목으로 나오는 연재가 영영 빠지기 때문"""
    urls = set()
    if not CSV_PATH.exists():
        return urls
    try:
        with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                url = (row.get("언론사원문") or row.get("네이버링크") or "").strip()
                if url:
                    urls.add(url)
    except Exception as e:
        print(f"기존 기사 링크 확인 실패({e}) — 중복 검사 없이 진행")
    return urls


def collect_all():
    all_items = []
    # 이미 저장된 링크 + 이번 실행에서 본 링크·제목
    seen_urls   = load_saved_urls()
    seen_titles = set()
    print(f"기존 저장 기사 {len(seen_urls)}건은 건너뜁니다\n")

    for group, queries in HOSPITAL_QUERIES.items():
        group_count = 0
        for query in queries:
            news = collect_news(query, group)
            added = 0
            for item in news:
                url_key = item["언론사원문"] or item["네이버링크"]
                t_key   = title_key(item["제목"], item["매체"])

                if url_key and url_key in seen_urls:
                    continue
                if t_key and t_key in seen_titles:
                    continue

                if url_key: seen_urls.add(url_key)
                if t_key:   seen_titles.add(t_key)

                item["병원그룹"] = group
                all_items.append(item)
                added += 1
            group_count += added
            print(f"  [{group}] {query}: {len(news)}건 → 신규 {added}건")
        print(f"  ▶ [{group}] 합계: {group_count}건\n")
    return all_items

def save_to_csv(items):
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    has_content = CSV_PATH.exists() and CSV_PATH.stat().st_size > 0
    fieldnames = FIELDNAMES
    if has_content:
        # 기존 파일의 열 순서를 따라야 이어 붙인 행이 한 칸씩 밀리지 않는다
        with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
            fieldnames = next(csv.reader(f), None) or FIELDNAMES
    with open(CSV_PATH, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore", restval="")
        if not has_content:
            writer.writeheader()
        writer.writerows(items)
    print(f"CSV 저장 완료: {len(items)}건")

if __name__ == "__main__":
    print(f"수집 기간: {start_dt} ~ {end_dt}\n")
    news = collect_all()
    print(f"\n총 {len(news)}건 (중복 제거 후)")
    if news:
        save_to_csv(news)
