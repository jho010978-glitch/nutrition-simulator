"""
FatSecret Korea 영양성분 크롤러 v3
─────────────────────────────────────────────────────────────
변경사항 (v2 → v3):
  1. MAX_PER_CATEGORY: 25 → 33  (목표 30~33개)
  2. MIN_PER_CATEGORY: 30       (미달 시 콘솔 경고)
  3. MAX_PER_BRAND:    3  → 4   (브랜드 다양성 유지하면서 확대)
  4. is_valid() 강화:
       콜레스테롤 > 1,000mg 제외
       나트륨 > 5,000mg 제외
  5. 대분류/중분류 명칭 확정본 v1.1 기준으로 전면 수정
       견과 및 유지류 → 견과류 / 유지류·소스 (2개 대분류 분리)
       샐러드 / 밀키트 → 밥 / 식사류 (통합)
       소스 및 드레싱류 → 유지류·소스
       시리얼/그래놀라/오트밀 → 곡류, 시리얼 대분류로 이동
  6. 수산물 쿼리 대폭 보강
  7. 표본 부족 카테고리 쿼리 확장:
       식물성 대체육 / 대체 면류 / 저당·저칼로리 소스 /
       다이어트 도시락 / 제로·저칼로리 음료
  8. 출력 파일: PFS_DB_v3.xlsx

실행: python fatsecret_crawler_v3.py
"""

import sys
import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
import re
import random

# Windows 콘솔 UTF-8 출력
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# ══════════════════════════════════════════════════════════════
# 설정값
# ══════════════════════════════════════════════════════════════
MAX_PER_CATEGORY = 33   # 카테고리당 최대 수집 수 (목표 30~33)
MIN_PER_CATEGORY = 30   # 미달 시 경고 출력
MAX_PER_BRAND    = 4    # 브랜드당 최대 4개 (v2: 3개)
MAX_PER_QUERY    = 5    # 쿼리당 최대 5개 (v2: 4개)
OUTPUT_FILE      = "PFS_DB_v3.xlsx"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://www.fatsecret.kr/",
}

# 딜레이 (차단 방지 — 수정 금지)
DELAY_SEARCH   = (2.5, 4.0)
DELAY_DETAIL   = (2.0, 3.0)
BLOCK_COOLDOWN = 180  # 차단 감지 시 대기(초)

# 일반 요리·외식 제외 키워드
MEAL_EXCLUDES = [
    "찌개", "파스타", "피자", "버거", "샌드위치", "국", "탕",
    "핫도그", "만두", "전골", "무침", "된장찌개", "순두부",
    "비빔밥", "냉면", "국밥", "설렁탕", "삼계탕", "보쌈", "족발",
    "치킨", "피자헛", "맥도날드", "롯데리아", "버거킹", "스타벅스",
    "이디야", "김밥나라", "떡볶이",
]

# ══════════════════════════════════════════════════════════════
# 확정 분류표 v1.1 — 대분류 13개 / 중분류 38개
# ══════════════════════════════════════════════════════════════
CATEGORIES = [

    # ── 스낵, 빵, 디저트 ─────────────────────────────────────
    {
        "large": "스낵, 빵, 디저트",
        "middle": "단백질바 / 영양바",
        "queries": [
            "단백질바", "프로틴바", "에너지바", "견과바", "시리얼바",
            "뉴트리바", "프로틴 초코바", "하이프로틴바", "단백질 영양바",
            "프로틴 에너지바", "저당 단백질바", "고단백 영양바",
        ],
        "exclude": [],
        "use_meal_excludes": True,
    },
    {
        "large": "스낵, 빵, 디저트",
        "middle": "빵류",
        "queries": [
            "식빵", "단팥빵", "베이글", "호밀빵", "바게트", "소금빵",
            "크로와상", "모닝롤", "카스테라", "피자빵", "크림빵",
            "잡곡빵", "통밀빵", "치아바타", "포카치아",
        ],
        "exclude": ["샌드위치", "버거", "핫도그"],
        "use_meal_excludes": True,
    },
    {
        "large": "스낵, 빵, 디저트",
        "middle": "일반 스낵 / 디저트",
        "queries": [
            "감자칩", "쿠키", "크래커", "초코파이", "팝콘", "젤리",
            "초콜릿", "비스킷", "웨하스", "나쵸", "포테이토칩",
            "허니버터칩", "고구마칩", "뻥튀기", "새우깡",
        ],
        "exclude": [],
        "use_meal_excludes": True,
    },
    {
        "large": "스낵, 빵, 디저트",
        "middle": "푸드 업사이클링 / 대체 원료 스낵",
        "queries": [
            "프로틴 칩", "단백질 칩", "두부 과자", "비지 스낵",
            "황태 스낵", "프로틴 스낵", "고단백 과자", "귀리 과자",
            "현미 스낵", "병아리콩 스낵", "렌틸콩 과자", "저칼로리 스낵",
        ],
        "exclude": [],
        "use_meal_excludes": True,
    },

    # ── 곡류, 시리얼 ──────────────────────────────────────────
    {
        "large": "곡류, 시리얼",
        "middle": "시리얼 / 그래놀라 / 오트밀",
        "queries": [
            "그래놀라", "오트밀", "시리얼", "콘플레이크", "뮤슬리",
            "현미 시리얼", "아몬드 후레이크", "초코링", "첵스", "켈로그",
            "퀘이커 오트밀", "인스턴트 오트밀", "저당 그래놀라",
        ],
        "exclude": ["바"],
        "use_meal_excludes": True,
    },
    {
        "large": "곡류, 시리얼",
        "middle": "가공밥 / 즉석밥 (백미/잡곡/현미)",
        "queries": [
            "현미 즉석밥", "잡곡 즉석밥", "백미 즉석밥", "귀리밥",
            "흑미밥", "발아현미밥", "찰보리밥", "CJ 햇반",
            "오곡밥", "곤약밥", "저칼로리 즉석밥", "렌틸콩밥",
        ],
        "exclude": [],
        "use_meal_excludes": False,
    },

    # ── 면류 ──────────────────────────────────────────────────
    {
        "large": "면류",
        "middle": "저칼로리 / 단백질 면 (곤약/두부면 등)",
        "queries": [
            "곤약면", "두부면", "천사채", "미역면", "해초면",
            "곤약파스타", "우무채", "실곤약", "두부 파스타", "다시마면",
            "저칼로리 면", "글루텐프리 면",
        ],
        "exclude": ["소시지", "미역국", "샐러드", "국수전골"],
        "use_meal_excludes": True,
    },
    {
        "large": "면류",
        "middle": "일반 건면",
        "queries": [
            "소면", "스파게티 면", "쌀국수 면", "당면", "칼국수 면",
            "메밀면", "파스타 면", "우동 면", "국수", "중면",
            "세면", "펜네", "리가토니",
        ],
        "exclude": ["소스", "볶음", "완제품"],
        "use_meal_excludes": True,
    },
    {
        "large": "면류",
        "middle": "유탕면 (일반 라면)",
        "queries": [
            "봉지라면", "컵라면", "짜장라면", "비빔면", "짬뽕라면",
            "볶음면", "신라면", "진라면", "너구리", "팔도라면",
            "불닭볶음면", "삼양라면", "안성탕면",
        ],
        "exclude": [],
        "use_meal_excludes": False,
    },

    # ── 음료류 ────────────────────────────────────────────────
    {
        "large": "음료류",
        "middle": "RTD 단백질 음료",
        "queries": [
            "단백질 음료", "마시는 프로틴", "프로틴 드링크", "하이뮨",
            "더단백", "셀렉스 드링크", "마시는 단백질", "RTD 프로틴",
            "단백질 우유", "고단백 음료", "프로틴 밀크", "단백질 쉐이크 RTD",
        ],
        "exclude": ["바", "칩", "분말", "가루"],
        "use_meal_excludes": True,
    },
    {
        "large": "음료류",
        "middle": "제로 / 저칼로리 음료",
        "queries": [
            "제로콜라", "제로 사이다", "탄산수", "제로 음료",
            "다이어트 콜라", "제로 펩시", "칼로리 제로",
            "제로 스프라이트", "제로 환타", "제로 에이드",
            "제로 과일 음료", "무칼로리 탄산", "슈거프리 음료",
        ],
        "exclude": ["젤리", "시럽"],
        "use_meal_excludes": True,
    },
    {
        "large": "음료류",
        "middle": "과채주스 / 스무디",
        "queries": [
            "착즙주스", "오렌지주스", "사과주스", "토마토주스",
            "당근주스", "포도주스", "망고주스", "녹즙",
            "블루베리주스", "복숭아주스", "석류주스", "스무디",
        ],
        "exclude": ["사탕", "젤리", "젤"],
        "use_meal_excludes": True,
    },
    {
        "large": "음료류",
        "middle": "두유",
        "queries": [
            "두유", "검은콩 두유", "고단백 두유", "무가당 두유",
            "아몬드 두유", "약콩두유", "순두유", "귀리 두유",
            "저당 두유", "현미 두유", "삼육 두유", "베지밀",
        ],
        "exclude": ["아이스크림"],
        "use_meal_excludes": True,
    },
    {
        "large": "음료류",
        "middle": "일반 가당 음료",
        "queries": [
            "밀크티", "바닐라라떼", "에이드", "카페모카",
            "초코라떼", "딸기라떼", "카라멜라떼", "아이스티",
            "레모네이드", "자몽 에이드", "복숭아 아이스티", "콜라",
        ],
        "exclude": ["케이크", "빙수"],
        "use_meal_excludes": True,
    },

    # ── 쉐이크, 프로틴 ────────────────────────────────────────
    {
        "large": "쉐이크, 프로틴",
        "middle": "체중조절용 조제식품 (분말 쉐이크 등)",
        "queries": [
            "다이어트 쉐이크", "단백질 보충제", "프로틴 파우더",
            "WPI 단백질", "WPC 단백질", "대두단백 분말", "웨이프로틴",
            "카제인 단백질", "식사대용 쉐이크", "체중조절 쉐이크",
            "슬림 쉐이크", "다이어트 분말",
        ],
        "exclude": ["음료", "바", "RTD", "쿠키"],
        "use_meal_excludes": True,
    },

    # ── 닭고기 ────────────────────────────────────────────────
    {
        "large": "닭고기",
        "middle": "닭가슴살 원물 (스팀/훈제 등)",
        "queries": [
            "스팀 닭가슴살", "훈제 닭가슴살", "수비드 닭가슴살",
            "저염 닭가슴살", "그릴 닭가슴살", "오리지널 닭가슴살",
            "담백 닭가슴살", "플레인 닭가슴살", "닭가슴살 스팀",
        ],
        "exclude": ["소시지", "스테이크", "볼", "칩", "소스", "큐브"],
        "use_meal_excludes": True,
    },
    {
        "large": "닭고기",
        "middle": "소스 닭가슴살",
        "queries": [
            "양념 닭가슴살", "매콤 닭가슴살", "한끼통살",
            "바베큐 닭가슴살", "데리야끼 닭가슴살", "갈릭 닭가슴살",
            "불닭 닭가슴살", "마라 닭가슴살", "허브 닭가슴살",
        ],
        "exclude": ["소시지", "볼", "꼬치", "육포"],
        "use_meal_excludes": True,
    },
    {
        "large": "닭고기",
        "middle": "닭가슴살 가공품 (소시지/스테이크 등)",
        "queries": [
            "닭가슴살 소시지", "닭가슴살 스테이크", "닭가슴살 볼",
            "닭가슴살 큐브", "닭가슴살 떡갈비", "닭가슴살 핫바",
            "닭가슴살 패티", "닭가슴살 육포",
        ],
        "exclude": [],
        "use_meal_excludes": True,
    },

    # ── 돼지, 소, 오리고기 ────────────────────────────────────
    {
        "large": "돼지, 소, 오리고기",
        "middle": "원물",
        "queries": [
            "우둔살", "돼지 목살", "소고기 안심", "앞다리살",
            "오리 훈제", "홍두깨살", "부채살", "차돌박이",
            "돼지 등심", "소 갈비살", "오리 가슴살",
        ],
        "exclude": ["양념", "소시지", "베이컨", "스팸", "햄"],
        "use_meal_excludes": True,
    },
    {
        "large": "돼지, 소, 오리고기",
        "middle": "양념육",
        "queries": [
            "양념불고기", "제육볶음 양념육", "소불고기", "돼지갈비 양념",
            "오리주물럭", "간장 불고기", "소갈비 양념",
            "돼지 양념 구이", "불고기 양념",
        ],
        "exclude": [],
        "use_meal_excludes": False,
    },
    {
        "large": "돼지, 소, 오리고기",
        "middle": "일반 육가공품 (베이컨/비엔나 등)",
        "queries": [
            "비엔나 소시지", "베이컨", "프랑크 소시지", "스팸",
            "리챔", "살라미", "페퍼로니", "햄",
            "칠리 소시지", "통조림 햄", "런천미트",
        ],
        "exclude": [],
        "use_meal_excludes": True,
    },

    # ── 수산물 (신설, 쿼리 대폭 보강) ─────────────────────────
    {
        "large": "수산물",
        "middle": "생선 원물 / 훈제 (연어, 참치 등)",
        "queries": [
            "훈제연어", "통조림 참치", "고등어 통조림", "황태채",
            "연어 스테이크", "참치 포케용", "명태포", "가다랑어포",
            "훈제 고등어", "참치 통조림", "연어포", "건새우",
            "건어물 명태", "황태포", "청어 통조림",
        ],
        "exclude": ["샐러드", "초밥", "회"],
        "use_meal_excludes": True,
    },
    {
        "large": "수산물",
        "middle": "어패류 가공품 (어묵, 맛살 등)",
        "queries": [
            "어묵", "맛살", "게맛살", "오징어링", "새우튀김",
            "피쉬볼", "어묵바", "어묵 소시지", "크래미",
            "어묵 꼬치", "새우 가공품", "오징어채", "쥐포",
            "새우깡 원료 새우", "오징어 조미포",
        ],
        "exclude": ["즉석", "라면"],
        "use_meal_excludes": True,
    },

    # ── 유제품 ────────────────────────────────────────────────
    {
        "large": "유제품",
        "middle": "그릭 / 무가당 요거트",
        "queries": [
            "그릭요거트", "플레인 요거트", "무가당 요거트",
            "저지방 요거트", "수제 그릭요거트", "단백질 요거트",
            "오이코스", "다논 플레인", "남양 그릭", "빙그레 요거트",
        ],
        "exclude": ["아이스크림", "케이크"],
        "use_meal_excludes": True,
    },
    {
        "large": "유제품",
        "middle": "치즈류",
        "queries": [
            "슬라이스 치즈", "스트링치즈", "모짜렐라 치즈",
            "체다 치즈", "크림치즈", "고다 치즈", "브리 치즈",
            "까망베르 치즈", "파르메산 치즈", "코티지 치즈",
        ],
        "exclude": ["케이크", "과자", "스낵"],
        "use_meal_excludes": True,
    },
    {
        "large": "유제품",
        "middle": "우유",
        "queries": [
            "저지방 우유", "멸균우유", "고칼슘 우유", "흰우유",
            "무지방 우유", "소화가 잘되는 우유", "유기농 우유",
            "락토프리 우유", "서울우유", "남양우유",
        ],
        "exclude": ["식빵"],
        "use_meal_excludes": True,
    },

    # ── 밥 / 식사류 ───────────────────────────────────────────
    {
        "large": "밥 / 식사류",
        "middle": "볶음밥 / 주먹밥 / 컵밥",
        "queries": [
            "냉동 볶음밥", "컵밥", "주먹밥", "김치볶음밥",
            "새우볶음밥", "낙지볶음밥", "햄볶음밥", "치킨마요 덮밥",
            "비빔밥 컵밥", "참치마요 주먹밥",
        ],
        "exclude": [],
        "use_meal_excludes": False,
    },
    {
        "large": "밥 / 식사류",
        "middle": "김밥 / 삼각김밥류",
        "queries": [
            "삼각김밥", "참치 삼각김밥", "전주비빔 삼각김밥",
            "제육 김밥", "소고기 김밥", "치즈 김밥", "돈까스 김밥",
            "참치마요 김밥", "야채 김밥", "닭가슴살 김밥",
        ],
        "exclude": [],
        "use_meal_excludes": False,
    },
    {
        "large": "밥 / 식사류",
        "middle": "다이어트 / 건강 도시락 (HMR)",
        "queries": [
            "다이어트 도시락", "건강 도시락", "단백질 도시락",
            "닭가슴살 도시락", "저칼로리 도시락", "현미 도시락",
            "곤약 도시락", "다이어트 HMR", "건강 HMR",
            "저당 도시락", "발란스 도시락", "고단백 도시락",
        ],
        "exclude": [],
        "use_meal_excludes": False,
    },
    {
        "large": "밥 / 식사류",
        "middle": "신선 샐러드 / 포케",
        "queries": [
            "닭가슴살 샐러드", "연어 포케", "단호박 샐러드",
            "참치 포케", "콥 샐러드", "그린 샐러드", "리코타 샐러드",
            "포케 볼", "닭가슴살 포케", "시저 샐러드",
        ],
        "exclude": ["드레싱", "소스"],
        "use_meal_excludes": True,
    },
    {
        "large": "밥 / 식사류",
        "middle": "일반 밀키트 / 레토르트",
        "queries": [
            "레토르트 카레", "마라탕 밀키트", "부대찌개 밀키트",
            "스테이크 밀키트", "감바스 밀키트", "레토르트 짜장",
            "즉석 카레", "레토르트 된장찌개", "즉석 짬뽕",
            "오뚜기 3분 카레", "햇반 컵반",
        ],
        "exclude": ["밀키스", "음료", "과자"],
        "use_meal_excludes": False,
    },

    # ── 대체식품 및 식물성 단백질 ─────────────────────────────
    {
        "large": "대체식품 및 식물성 단백질",
        "middle": "식물성 대체육 (콩고기 등)",
        "queries": [
            "비건 패티", "콩고기", "식물성 고기", "대체육",
            "비건 소시지", "언리미트", "식물성 패티", "비건 미트",
            "두부 패티", "비욘드 미트", "식물성 햄버거 패티",
            "콩단백 고기", "TVP 대체육", "템페", "세이탄",
        ],
        "exclude": [],
        "use_meal_excludes": True,
    },
    {
        "large": "대체식품 및 식물성 단백질",
        "middle": "대체 면류 (두부면 등)",
        "queries": [
            "두부면", "천사채 면", "미역국수", "다시마면",
            "두부 면", "콩단백면", "저칼로리 두부면",
            "해초면", "글루텐프리 파스타", "현미 파스타",
            "콩국수 면", "비건 라면",
        ],
        "exclude": ["샐러드", "국"],
        "use_meal_excludes": True,
    },

    # ── 견과류 ────────────────────────────────────────────────
    {
        "large": "견과류",
        "middle": "견과류 원물 (아몬드, 호두 등)",
        "queries": [
            "구운 아몬드", "하루견과", "호두", "피칸", "캐슈넛",
            "마카다미아", "피스타치오", "헤이즐넛", "믹스넛",
            "브라질너트", "잣", "해바라기씨", "호박씨",
        ],
        "exclude": ["초콜릿", "사탕", "빵", "쿠키", "호두과자"],
        "use_meal_excludes": True,
    },
    {
        "large": "견과류",
        "middle": "스프레드 / 버터류 (100% 피넛버터 등)",
        "queries": [
            "땅콩버터", "아몬드버터", "100% 피넛버터", "넛버터",
            "카카오버터", "해바라기씨 버터", "캐슈 버터",
            "저당 땅콩버터", "무가당 아몬드버터",
        ],
        "exclude": ["빵", "쿠키", "케이크", "과자", "크래커"],
        "use_meal_excludes": True,
    },

    # ── 유지류·소스 ───────────────────────────────────────────
    {
        "large": "유지류·소스",
        "middle": "식물성 유지류 (올리브오일 등)",
        "queries": [
            "엑스트라버진 올리브오일", "아보카도 오일", "카놀라유",
            "참기름", "들기름", "포도씨유", "해바라기씨유",
            "코코넛 오일", "MCT 오일", "올리브유",
        ],
        "exclude": ["마요네즈"],
        "use_meal_excludes": True,
    },
    {
        "large": "유지류·소스",
        "middle": "저당 / 저칼로리 소스",
        "queries": [
            "스리라차", "저칼로리 드레싱", "저당 소스", "저당 케찹",
            "무설탕 머스타드", "저당 굴소스", "제로 드레싱",
            "저당 간장", "저칼로리 케찹", "제로 칼로리 소스",
            "저당 바베큐 소스", "무설탕 소스",
        ],
        "exclude": [],
        "use_meal_excludes": True,
    },
    {
        "large": "유지류·소스",
        "middle": "일반 드레싱 / 양념류",
        "queries": [
            "마요네즈", "오리엔탈 드레싱", "케찹", "고추장",
            "쌈장", "데리야끼 소스", "발사믹 드레싱", "참깨 드레싱",
            "된장", "간장 드레싱", "스위트 칠리 소스",
        ],
        "exclude": [],
        "use_meal_excludes": True,
    },
]


# ══════════════════════════════════════════════════════════════
# 영양소 추출 함수 (v2 패턴 유지)
# ══════════════════════════════════════════════════════════════
def extract_nutrient(text: str, keywords: list, unit: str) -> float:
    for keyword in keywords:
        pattern = rf"{keyword}\s*[:]?\s*([\d.,]+)\s*(?:{unit})"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                return float(match.group(1).replace(",", ""))
            except ValueError:
                continue
    return 0.0


# ══════════════════════════════════════════════════════════════
# 데이터 무결성 검증 (v3 — 콜레스테롤·나트륨 이상값 추가)
# ══════════════════════════════════════════════════════════════
def is_valid(middle: str, kcal: float, carbs: float, prot: float,
             fat: float, chol: float = 0, sodium: float = 0) -> bool:
    # 핵심 영양소 모두 0 → 기입 누락
    if carbs == 0 and prot == 0 and fat == 0:
        if "제로" not in middle and "음료" not in middle:
            return False
    # 생물학적 한계 초과
    if kcal > 950:
        return False
    if any(v > 100 for v in [carbs, prot, fat]):
        return False
    # 4-4-9 법칙 (30% 오차 & 50kcal 초과 시 폐기)
    if kcal > 0:
        calc = carbs * 4 + prot * 4 + fat * 9
        diff = abs(kcal - calc)
        if (diff / kcal) > 0.30 and diff > 50:
            return False
    # ── v3 추가: 이상값 차단 ──
    if chol > 1000:     # 콜레스테롤 > 1,000mg → 파싱 오류 제거
        return False
    if sodium > 5000:   # 나트륨 > 5,000mg → 파싱 오류 제거
        return False
    return True


# ══════════════════════════════════════════════════════════════
# 차단 감지
# ══════════════════════════════════════════════════════════════
def is_blocked(resp) -> bool:
    if resp.status_code in [403, 429, 503]:
        return True
    if "접근이 제한" in resp.text or "blocked" in resp.text.lower():
        return True
    return False


# ══════════════════════════════════════════════════════════════
# FatSecret 검색
# ══════════════════════════════════════════════════════════════
def search_products(query: str, max_results: int = MAX_PER_QUERY) -> list:
    url = f"https://www.fatsecret.kr/칼로리-영양소/search?q={requests.utils.quote(query)}"
    try:
        time.sleep(random.uniform(*DELAY_SEARCH))
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if is_blocked(resp):
            print(f"  ⛔ 차단 감지. {BLOCK_COOLDOWN}초 대기...")
            time.sleep(BLOCK_COOLDOWN)
            resp = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")
        results = []
        for a in soup.select("a.prominent")[:max_results * 2]:
            href = a.get("href", "")
            name = a.get_text(strip=True)
            if href and name:
                results.append({"name": name, "url": "https://www.fatsecret.kr" + href})
        return results[:max_results]
    except Exception as e:
        print(f"  ⚠️ 검색 오류 ({query}): {e}")
        return []


# ══════════════════════════════════════════════════════════════
# 상세 페이지 영양소 파싱
# ══════════════════════════════════════════════════════════════
def parse_detail(url: str) -> dict | None:
    try:
        time.sleep(random.uniform(*DELAY_DETAIL))
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if is_blocked(resp):
            print(f"  ⛔ 차단 감지. {BLOCK_COOLDOWN}초 대기...")
            time.sleep(BLOCK_COOLDOWN)
            resp = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")
        text = soup.get_text(" ", strip=True)

        # 제품명
        name_tag = soup.select_one("h1") or soup.select_one(".product-name")
        name = name_tag.get_text(strip=True) if name_tag else ""

        # 브랜드 추출 (괄호 안)
        brand_match = re.search(r"\[(.+?)\]", name)
        brand = brand_match.group(1) if brand_match else "기타"

        # 서빙사이즈
        serving = ""
        serving_match = re.search(r"1\s*인분\s*\(([^)]+)\)|1\s*회\s*\(([^)]+)\)|서빙\s*\(([^)]+)\)", text)
        if serving_match:
            serving = serving_match.group(1) or serving_match.group(2) or serving_match.group(3)

        kcal   = extract_nutrient(text, ["칼로리", "열량", "에너지"], r"kcal|cal")
        carbs  = extract_nutrient(text, ["탄수화물", "당질"], "g")
        sugar  = extract_nutrient(text, ["당류", "설탕당", "설탕"], "g")
        prot   = extract_nutrient(text, ["단백질"], "g")
        fat    = extract_nutrient(text, ["지방", "총 지방", "총지방"], "g")
        satfat = extract_nutrient(text, ["포화 지방", "포화지방", "포화 fatty"], "g")
        trans  = extract_nutrient(text, ["트랜스 지방", "트랜스지방"], "g")
        sodium = extract_nutrient(text, ["나트륨", "소금"], "mg")
        chol   = extract_nutrient(text, ["콜레스테롤"], "mg")
        fiber  = extract_nutrient(text, ["식이 섬유", "식이섬유", "섬유질"], "g")

        return {
            "제품명": name,
            "브랜드": brand,
            "서빙사이즈": serving,
            "칼로리(kcal)": kcal,
            "탄수화물(g)": carbs,
            "당류(g)": sugar,
            "단백질(g)": prot,
            "지방(g)": fat,
            "포화지방(g)": satfat,
            "트랜스지방(g)": trans,
            "나트륨(mg)": sodium,
            "콜레스테롤(mg)": chol,
            "식이섬유(g)": fiber,
        }
    except Exception as e:
        print(f"  ⚠️ 파싱 오류 ({url}): {e}")
        return None


# ══════════════════════════════════════════════════════════════
# 메인 크롤링 루프
# ══════════════════════════════════════════════════════════════
def crawl() -> pd.DataFrame:
    all_rows = []
    total_cats = len(CATEGORIES)

    for idx, cat in enumerate(CATEGORIES, 1):
        large  = cat["large"]
        middle = cat["middle"]
        queries = cat["queries"]
        excludes = cat.get("exclude", [])
        use_meal = cat.get("use_meal_excludes", True)
        max_cat  = cat.get("max_per_category", MAX_PER_CATEGORY)

        print(f"\n[{idx:02d}/{total_cats}] {large} / {middle}")

        collected = []       # 최종 수집 목록
        seen_names = set()   # 중복 제품명 방지
        brand_count: dict[str, int] = {}  # 브랜드별 카운터

        for query in queries:
            if len(collected) >= max_cat:
                break

            results = search_products(query, MAX_PER_QUERY)

            for r in results:
                if len(collected) >= max_cat:
                    break

                name = r["name"]

                # 중복 체크
                if name in seen_names:
                    continue

                # 제외 키워드 체크
                skip = False
                for ex in excludes:
                    if ex in name:
                        skip = True
                        break
                if skip:
                    continue

                # MEAL_EXCLUDES 체크
                if use_meal:
                    for ex in MEAL_EXCLUDES:
                        if ex in name:
                            skip = True
                            break
                if skip:
                    continue

                # 상세 파싱
                detail = parse_detail(r["url"])
                if not detail:
                    continue

                brand = detail["브랜드"]

                # 브랜드 제한
                if brand_count.get(brand, 0) >= MAX_PER_BRAND:
                    continue

                # 무결성 검증 (v3: 콜레스테롤·나트륨 포함)
                if not is_valid(
                    middle,
                    detail["칼로리(kcal)"],
                    detail["탄수화물(g)"],
                    detail["단백질(g)"],
                    detail["지방(g)"],
                    chol=detail["콜레스테롤(mg)"],
                    sodium=detail["나트륨(mg)"],
                ):
                    print(f"  ✗ 무결성 실패: {name}")
                    continue

                # 수집 확정
                row = {
                    "제품명":    name,
                    "대분류":    large,
                    "중분류":    middle,
                    **{k: v for k, v in detail.items() if k not in ("제품명",)},
                }
                collected.append(row)
                seen_names.add(name)
                brand_count[brand] = brand_count.get(brand, 0) + 1
                print(f"  ✓ [{len(collected):02d}] {name[:50]}")

        # 표본 수 경고
        n = len(collected)
        if n < MIN_PER_CATEGORY:
            print(f"  ⚠️ 표본 부족: {n}개 (목표 {MIN_PER_CATEGORY}개)")
        else:
            print(f"  ✅ {n}개 수집 완료")

        all_rows.extend(collected)

    return pd.DataFrame(all_rows)


# ══════════════════════════════════════════════════════════════
# 실행 진입점
# ══════════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("=" * 60)
    print("FatSecret Korea 크롤러 v3")
    print(f"목표: 카테고리당 {MIN_PER_CATEGORY}~{MAX_PER_CATEGORY}개")
    print(f"브랜드 제한: {MAX_PER_BRAND}개")
    print(f"총 카테고리: {len(CATEGORIES)}개")
    print("=" * 60)

    df = crawl()

    # ── 컬럼 순서 정리 ──
    col_order = [
        "제품명", "대분류", "중분류", "브랜드", "서빙사이즈",
        "칼로리(kcal)", "탄수화물(g)", "당류(g)", "단백질(g)",
        "지방(g)", "포화지방(g)", "트랜스지방(g)", "나트륨(mg)",
        "콜레스테롤(mg)", "식이섬유(g)",
    ]
    for c in col_order:
        if c not in df.columns:
            df[c] = 0
    df = df[col_order]

    df.to_excel(OUTPUT_FILE, index=False)
    print("\n" + "=" * 60)
    print(f"✅ 저장 완료: {OUTPUT_FILE}")
    print(f"   총 {len(df)}개 식품, {df['중분류'].nunique()}개 중분류")
    print()

    # 카테고리별 수집 결과 요약
    summary = df.groupby(["대분류", "중분류"]).size().reset_index(name="n")
    print("[수집 결과 요약]")
    for _, row in summary.iterrows():
        flag = " ⚠️" if row["n"] < MIN_PER_CATEGORY else ""
        print(f"  {row['대분류']} / {row['중분류']}: {row['n']}개{flag}")
