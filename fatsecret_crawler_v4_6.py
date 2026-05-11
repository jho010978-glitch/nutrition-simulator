"""
FatSecret Korea 영양성분 크롤러 v4.6
v4.5 → v4.6 변경사항:
  [1] 중분류 30개 미만 카테고리만 추가 수집 (40개까지)
      - MIN_PER_CATEGORY: 40 → 30
      - MAX_PER_CATEGORY: 45 → 40
  [2] '원물' 중분류는 브랜드 없어도(기타) 수집 허용
"""

import requests
from bs4 import BeautifulSoup
import pandas as pd
import time, re, random, os

try:
    from tqdm import tqdm
    HAS_TQDM = True
except ImportError:
    HAS_TQDM = False

# ══════════════════════════════════════════════════════════════
# ★ 설정값
# ══════════════════════════════════════════════════════════════
TEST_MODE = False

if TEST_MODE:
    MAX_PER_CATEGORY = 3;  MIN_PER_CATEGORY = 1
    OUTPUT_FILE = "PFS_DB_v5_test.xlsx";  BACKUP_FILE = "PFS_DB_v5_test_backup.xlsx"
else:
    # ★ v4.6: 30개 미만 카테고리만 → 40개까지 수집
    MAX_PER_CATEGORY = 40
    MIN_PER_CATEGORY = 30
    OUTPUT_FILE = "PFS_DB_v6.xlsx"
    BACKUP_FILE = "PFS_DB_v6_backup.xlsx"

MAX_PER_BRAND = 4
MAX_PER_BRAND_RELAXED = 6
MAX_PER_QUERY = 8
MAX_SEARCH_PAGES = 3
CONSECUTIVE_FAIL_LIMIT = 5
SAVE_INTERVAL = 100

# ★ v4.6: 원물 카테고리는 브랜드 없어도 허용
NO_BRAND_REQUIRED_CATEGORIES = {"원물"}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": "https://www.fatsecret.kr/",
    "Connection": "keep-alive",
}

DELAY_SEARCH   = (2.0, 3.5)
DELAY_DETAIL   = (1.5, 2.5)
BLOCK_COOLDOWN = 180

MEAL_EXCLUDES = [
    "국밥","국수전골","설렁탕","삼계탕","탕수육","탕후루",
    "찌개","전골","비빔밥","냉면","보쌈","족발","무침",
    "버거","피자","파스타","샌드위치","핫도그","만두","순두부","떡볶이",
    "치킨","교촌","BBQ","bhc","굽네","컴포즈","빽다방","투썸","할리스",
    "던킨","배스킨","롯데리아","파리바게트","뚜레쥬르","맥도날드","버거킹","김밥나라",
    "스타벅스","Starbucks","Compose","읍천리","베러먼데이","디저트39",
    "브레댄코","블랑제리코팡","노아베이커리","태극당","널담","크라상점",
    "Burger King","써브웨이","서브웨이","김밥천국","고봉민김밥","한솥",
    "바르다김선생","바바김밥","김가네","성수동분식","로봇김밥","샐러리아",
    "슬로우캘리","샐러데이즈","피그인더가든","포케올데이","샐러드박스",
    "크리스피프레시","스윗밸런스","리틀넥","메이크샐러드","Fresh Basket",
    "굽네치킨","푸라닭","오빠닭","빕스","VIPS","발재반점","크라제",
    "광화문 미진","애슐리","바디쉐프","11시 45분",
    "Tall", "Grande", "Venti", "톨사이즈", "그란데", "벤티",
    "세트", "단품", "1인분", "한그릇", "매장용", "테이크아웃"
]

# ══════════════════════════════════════════════════════════════
# CATEGORIES — v4.5와 동일 (생략 없이 유지)
# ══════════════════════════════════════════════════════════════
# NOTE: 카테고리 정의는 v4.5에서 그대로 사용. 별도 import 또는 직접 복사.
from fatsecret_categories import CATEGORIES  # v4.5 카테고리 정의를 별도 파일로 분리해서 import


# ══════════════════════════════════════════════════════════════
# HTML 파싱 / 검증 함수들 — v4.5와 동일
# ══════════════════════════════════════════════════════════════
_NON_KR_PATTERNS = [
    r"\d+\s*온스", r"\d+\s*oz", r"low.?fat", r"non.?fat",
    r"reduced.?fat", r"skim\s*milk", r"per\s*serving",
    r"^[A-Za-z0-9 ()\-_.,:]+$",
]

def _has_korean(text):
    return bool(re.search(r"[가-힣]", text))

def _is_non_korean_product(name):
    return not _has_korean(name)

def _is_likely_irrelevant(name):
    if not _has_korean(name):
        return True
    irrelevant_patterns = [
        r"조리[,)]", r"익힘", r"삶은", r"구워먹는", r"껍질\s*제외",
        r"냉동농축", r"물로\s*희석", r"소금\s*제외", r"소금간",
        r"물기제거", r"건식\s*혼합", r"건조\s*혼합",
        r"\d+\s*%\s*지방", r"지방\s*\d+\s*%",
        r"캔\s*또는\s*병", r"씨가없는",
        r"나트륨\s*황산", r"더블액팅",
        r"얇게\s*썰어", r"도수\s*\d+",
        r"(?i)\b(tall|grande|venti)\b",
        r"\d+인분",
        r"사이즈\s*[SML]",
    ]
    for pat in irrelevant_patterns:
        if re.search(pat, name):
            return True
    paren = re.findall(r"\([^)]{15,}\)", name)
    if paren:
        return True
    return False


def extract_brand(name, soup):
    breadcrumbs = soup.select("div.breadcrumb_link a")
    brand = None
    for i, a in enumerate(breadcrumbs):
        title = a.get("title", "").strip()
        text  = a.get_text(strip=True)
        if title == "브랜드리스트" or text == "브랜드리스트":
            if i + 1 < len(breadcrumbs):
                next_a = breadcrumbs[i + 1]
                candidate = next_a.get("title", "").strip() or next_a.get_text(strip=True)
                if candidate and candidate != "브랜드리스트":
                    brand = candidate
            break
    if brand: return brand
    if _is_non_korean_product(name): return None
    return "기타"


def parse_nutrient_from_html(soup):
    result = {
        "서빙사이즈":"","칼로리(kcal)":0.0,"탄수화물(g)":0.0,"당류(g)":0.0,
        "단백질(g)":0.0,"지방(g)":0.0,"포화지방(g)":0.0,
        "트랜스지방(g)":0.0,"나트륨(mg)":0.0,"콜레스테롤(mg)":0.0,"식이섬유(g)":0.0,
    }
    sv_el = soup.select_one("div.serving_size_value")
    if sv_el: result["서빙사이즈"] = sv_el.get_text(strip=True)
    else:
        opt = soup.select_one("select option[selected]")
        if opt: result["서빙사이즈"] = opt.get_text(strip=True)
    for el in soup.select("div.nutrient"):
        t = el.get_text(strip=True)
        m = re.search(r"(\d+(?:\.\d+)?)\s*kcal", t, re.I)
        if m:
            val = float(m.group(1))
            if 0 < val < 2000: result["칼로리(kcal)"] = val; break
    if result["칼로리(kcal)"] == 0:
        fv = soup.select_one("div.factValue")
        if fv:
            m = re.search(r"(\d+(?:\.\d+)?)", fv.get_text(strip=True))
            if m:
                val = float(m.group(1))
                if 0 < val < 2000: result["칼로리(kcal)"] = val
    if result["칼로리(kcal)"] == 0:
        fp = soup.select_one("div.factPanel")
        if fp:
            t = fp.get_text(strip=True)
            for pat in [r"Cal(\d+)", r"(\d+)\s*kcal", r"(\d+)\s*칼로리"]:
                m = re.search(pat, t, re.I)
                if m:
                    val = float(m.group(1))
                    if 0 < val < 2000: result["칼로리(kcal)"] = val; break
    text = soup.get_text(" ", strip=True)
    nm = {
        "탄수화물(g)":(["탄수화물","당질"],"g"),"당류(g)":(["설탕당","당류","총 당류"],"g"),
        "단백질(g)":(["단백질"],"g"),"지방(g)":(["지방"],"g"),
        "포화지방(g)":(["포화 지방","포화지방"],"g"),"트랜스지방(g)":(["트랜스 지방","트랜스지방"],"g"),
        "나트륨(mg)":(["나트륨"],"mg"),"콜레스테롤(mg)":(["콜레스테롤"],"mg"),
        "식이섬유(g)":(["식이 섬유","식이섬유","섬유질"],"g"),
    }
    for col, (kws, unit) in nm.items():
        result[col] = _en(text, kws, unit)
    return result


def _en(text, keywords, unit="g"):
    for kw in keywords:
        m = re.search(rf"{kw}\s+([\d,]+(?:\.\d+)?)\s*{unit}", text, re.I)
        if m:
            try:
                val = float(m.group(1).replace(",",""))
                if _in_range(val, unit): return val
            except: pass
        m = re.search(rf"{kw}\s*[:：]\s*([\d,]+(?:\.\d+)?)\s*{unit}?", text, re.I)
        if m:
            try:
                val = float(m.group(1).replace(",",""))
                if _in_range(val, unit): return val
            except: pass
    return 0.0


def _in_range(val, unit):
    if unit == "mg": return 0 < val < 50000
    if unit == "g":  return 0 <= val < 200
    return True


def is_valid(middle, kcal, carbs, prot, fat,
             sugar=0, sat_fat=0, chol=0, sodium=0, name=""):
    label = f"[{name[:25]}]" if name else ""
    ZERO_OK = ["제로", "음료", "저칼로리", "곤약"]
    if carbs == 0 and prot == 0 and fat == 0:
        if not any(kw in middle for kw in ZERO_OK):
            print(f"  ✗ 무결성 실패 {label}: 탄단지 모두 0"); return False
    if kcal > 950:
        print(f"  ✗ 무결성 실패 {label}: 칼로리 초과 ({kcal}kcal)"); return False
    for nutrient, val in [("탄수화물", carbs), ("단백질", prot), ("지방", fat)]:
        if val > 150:
            print(f"  ✗ 무결성 실패 {label}: {nutrient} 비정상값 ({val}g)"); return False
    if kcal > 50:
        calc = carbs * 4 + prot * 4 + fat * 9
        diff = abs(kcal - calc)
        ratio = diff / kcal
        if ratio > 0.30 and diff > 80:
            print(f"  ✗ 무결성 실패 {label}: 4-4-9 오차 (표기={kcal}, 역산={calc:.0f}, diff={diff:.0f}kcal)"); return False
    if chol > 800:
        print(f"  ✗ 무결성 실패 {label}: 콜레스테롤 ({chol}mg > 800mg)"); return False
    if sodium > 5000:
        print(f"  ✗ 무결성 실패 {label}: 나트륨 ({sodium}mg > 5000mg)"); return False
    if sugar > carbs + 0.1 and sugar > 0:
        print(f"  ✗ 무결성 실패 {label}: 당류({sugar}g) > 탄수화물({carbs}g)"); return False
    if sat_fat > fat + 0.1 and sat_fat > 0:
        print(f"  ✗ 무결성 실패 {label}: 포화지방({sat_fat}g) > 지방({fat}g)"); return False
    if kcal == 0 and (carbs + prot + fat) > 5:
        if not any(kw in middle for kw in ZERO_OK):
            print(f"  ✗ 무결성 실패 {label}: 칼로리 0인데 영양소합 {carbs+prot+fat:.1f}g"); return False
    return True


CATEGORY_CROSS_RULES = {
    "수산물":     ["요거트","그릭","우유","두유","치즈","베이글","빵","케이크"],
    "유지류":     ["요거트","그릭","우유","두유","도시락","비빔면"],
    "돼지":       ["우유","두유","김밥"],
    "대체식품":   ["무항생제 닭가슴살","국내산 닭가슴살","소고기 스테이크"],
    "면류":       ["타르트","케이크","빵","볶음밥","MCT오일","브라우니","카스테라",
                   "단백질 칩","단백질 번","단백질바","키토바"],
    "소스":       ["도시락","볶음밥","비빔면","함박스테이크(냉장)"],
}

def is_category_match(name, large, middle):
    for large_kw, blocked_name_kws in CATEGORY_CROSS_RULES.items():
        if large_kw in large or large_kw in middle:
            for nkw in blocked_name_kws:
                if nkw in name:
                    print(f"  ✗ 카테고리 미스매치 [{name[:30]}]: '{large}'에 '{nkw}' 부적합")
                    return False
    return True


def is_blocked(resp):
    if resp.status_code in [403,429,503]: return True
    if "접근이 제한" in resp.text or "blocked" in resp.text.lower(): return True
    if len(resp.text) < 500: return True
    return False


def search_products(query, session, max_pages=1):
    all_results = []
    for page in range(max_pages):
        url = f"https://www.fatsecret.kr/칼로리-영양소/search?q={requests.utils.quote(query)}"
        if page > 0: url += f"&pg={page}"
        try:
            time.sleep(random.uniform(*DELAY_SEARCH))
            resp = session.get(url, headers=HEADERS, timeout=15)
            if is_blocked(resp):
                print(f"  ⛔ 차단. {BLOCK_COOLDOWN}초 대기...")
                time.sleep(BLOCK_COOLDOWN)
                resp = session.get(url, headers=HEADERS, timeout=15)
            soup = BeautifulSoup(resp.text, "html.parser")
            page_results = []
            for a in soup.select("a.prominent"):
                href = a.get("href",""); name = a.get_text(strip=True)
                if href and name:
                    page_results.append({"name":name, "url":"https://www.fatsecret.kr"+href})
            all_results.extend(page_results)
            if len(page_results) < 10: break
            if len(all_results) >= MAX_PER_QUERY: break
        except Exception as e:
            print(f"  ⚠️ 검색 오류 ({query} pg={page}): {e}"); break
    return all_results[:MAX_PER_QUERY]


def _to_100g(nutrients: dict) -> dict:
    sv_str = nutrients.get("서빙사이즈", "")
    m = re.search(r"([\d.]+)\s*(?:g|ml|mL)", sv_str, re.I) if sv_str else None
    sv_g = float(m.group(1)) if m else None
    cols = ["칼로리(kcal)","탄수화물(g)","당류(g)","단백질(g)","지방(g)",
            "포화지방(g)","트랜스지방(g)","나트륨(mg)","콜레스테롤(mg)","식이섬유(g)"]
    out = dict(nutrients)
    if sv_g and abs(sv_g - 100) > 1:
        ratio = 100.0 / sv_g
        for col in cols: out[col] = round(float(out.get(col, 0)) * ratio, 2)
    out["서빙사이즈"] = "100g"
    return out


def parse_detail(url, name, session, allow_gita=False):
    try:
        time.sleep(random.uniform(*DELAY_DETAIL))
        resp = session.get(url, headers=HEADERS, timeout=15)
        if is_blocked(resp):
            print(f"  ⛔ 차단. {BLOCK_COOLDOWN}초 대기...")
            time.sleep(BLOCK_COOLDOWN)
            resp = session.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")
        brand = extract_brand(name, soup)
        if brand is None:
            print(f"  ✗ 비한국 제품 제외: {name[:40]}"); return None
        if brand == "기타" and not allow_gita:
            print(f"  ✗ 브랜드 미등록 제외: {name[:40]}"); return None
        nutrients = parse_nutrient_from_html(soup)
        nutrients_100g = _to_100g(nutrients)
        return {"브랜드": brand, **nutrients_100g}
    except Exception as e:
        print(f"  ⚠️ 파싱 오류: {e}"); return None


def _save(df, path, quiet=False, download=False):
    cols = ["제품명","대분류","중분류","브랜드","서빙사이즈",
            "칼로리(kcal)","탄수화물(g)","당류(g)","단백질(g)","지방(g)",
            "포화지방(g)","트랜스지방(g)","나트륨(mg)","콜레스테롤(mg)","식이섬유(g)"]
    for c in cols:
        if c not in df.columns: df[c] = 0
    df = df.drop_duplicates(subset=["제품명","중분류"], keep="first")
    df[cols].to_excel(path, index=False)
    if not quiet: print(f"  💾 저장: {path} ({len(df)}행)")


def _validate_row(row):
    try:
        mid   = str(row.get("중분류", ""))
        large = str(row.get("대분류", ""))
        name  = str(row.get("제품명", ""))
        brand = str(row.get("브랜드", ""))
        kcal  = float(row.get("칼로리(kcal)", 0))
        carbs = float(row.get("탄수화물(g)", 0))
        prot  = float(row.get("단백질(g)", 0))
        fat   = float(row.get("지방(g)", 0))
        sugar = float(row.get("당류(g)", 0))
        sat   = float(row.get("포화지방(g)", 0))
        chol  = float(row.get("콜레스테롤(mg)", 0))
        sod   = float(row.get("나트륨(mg)", 0))
    except (ValueError, TypeError):
        return False
    # ★ v4.6: 원물 카테고리는 브랜드='기타' 허용
    if brand == "기타" and mid not in NO_BRAND_REQUIRED_CATEGORIES:
        return False
    for large_kw, blocked in CATEGORY_CROSS_RULES.items():
        if large_kw in large or large_kw in mid:
            for nkw in blocked:
                if nkw in name: return False
    ZERO_OK = ["제로", "음료", "저칼로리", "곤약"]
    if carbs == 0 and prot == 0 and fat == 0:
        if not any(kw in mid for kw in ZERO_OK): return False
    if kcal > 950: return False
    for val in [carbs, prot, fat]:
        if val > 150: return False
    if kcal > 50:
        calc = carbs * 4 + prot * 4 + fat * 9
        diff = abs(kcal - calc)
        if diff / kcal > 0.30 and diff > 80: return False
    if chol > 800: return False
    if sod > 5000: return False
    if sugar > carbs + 0.1 and sugar > 0: return False
    if sat > fat + 0.1 and sat > 0: return False
    if kcal == 0 and (carbs + prot + fat) > 5:
        if not any(kw in mid for kw in ZERO_OK): return False
    return True


def _load_backup(path):
    try:
        df = pd.read_excel(path)
        if df.empty:
            print(f"  ℹ️ 백업 파일 비어있음"); return set(), [], {}
    except FileNotFoundError:
        print(f"  ℹ️ 백업 파일 없음 — 처음부터 시작"); return set(), [], {}
    except Exception as e:
        print(f"  ⚠️ 백업 로드 실패: {e}"); return set(), [], {}
    df = df.drop_duplicates(subset=["제품명","중분류"], keep="first")
    total = len(df)
    valid_mask = df.apply(_validate_row, axis=1)
    df_valid = df[valid_mask]
    removed = total - len(df_valid)
    valid_rows = df_valid.to_dict("records")
    counts = df_valid.groupby("중분류").size()
    # ★ v4.6: MIN_PER_CATEGORY=30 이상이면 완료로 간주
    done = set(counts[counts >= MIN_PER_CATEGORY].index)
    mid_to_rows = {}
    for _, row in df_valid.iterrows():
        mid = row["중분류"]
        if mid not in mid_to_rows: mid_to_rows[mid] = []
        mid_to_rows[mid].append(row.to_dict())
    print(f"  📂 백업 로드: {path}")
    print(f"     원본 {total}개 → 검증 통과 {len(df_valid)}개 (불량 {removed}개 제거)")
    print(f"     ≥{MIN_PER_CATEGORY}개 카테고리(스킵): {len(done)}개 / 보충 필요: {len(counts) - len(done)}개")
    need = counts[counts < MIN_PER_CATEGORY]
    if len(need) > 0:
        print(f"     ─── 보충 필요 카테고리 (<{MIN_PER_CATEGORY}개) ───")
        for mid, cnt in need.items():
            print(f"       {mid}: {cnt}개 → 목표 {MAX_PER_CATEGORY}개 (부족 {MAX_PER_CATEGORY - cnt}개)")
    return done, valid_rows, mid_to_rows


def _collect_category(cat, session, global_seen, existing_rows,
                      max_brand, allow_gita=False, search_pages=1):
    large = cat["large"]; middle = cat["middle"]
    queries = cat["queries"]
    excludes = cat.get("exclude", [])
    use_meal = cat.get("use_meal_excludes", True)

    # ★ v4.6: 원물 카테고리는 강제로 기타 브랜드 허용
    if middle in NO_BRAND_REQUIRED_CATEGORIES:
        allow_gita = True

    existing_count = len(existing_rows)
    target = MAX_PER_CATEGORY - existing_count
    if target <= 0: return []

    seen = set(global_seen)
    brand_count = {}
    for er in existing_rows:
        n = er.get("제품명", "")
        b = er.get("브랜드", "기타")
        seen.add(n)
        brand_count[b] = brand_count.get(b, 0) + 1

    collected = []
    for query in queries:
        if len(collected) >= target: break
        consecutive_fails = 0
        results = search_products(query, session, max_pages=search_pages)
        for r in results:
            if len(collected) >= target: break
            if consecutive_fails >= CONSECUTIVE_FAIL_LIMIT:
                print(f"  ⏩ 연속 {CONSECUTIVE_FAIL_LIMIT}회 실패 → 쿼리 '{query[:20]}' 스킵")
                break
            name = r["name"]
            if name in seen:
                continue
            if _is_likely_irrelevant(name):
                global_seen.add(name); seen.add(name); consecutive_fails += 1; continue
            if any(ex in name for ex in excludes):
                global_seen.add(name); seen.add(name); consecutive_fails += 1; continue
            if use_meal and any(ex in name for ex in MEAL_EXCLUDES):
                global_seen.add(name); seen.add(name); consecutive_fails += 1; continue
            detail = parse_detail(r["url"], name, session, allow_gita=allow_gita)
            if not detail:
                global_seen.add(name); seen.add(name); consecutive_fails += 1; continue
            brand = detail["브랜드"]
            if use_meal and any(ex.lower() in brand.lower() for ex in MEAL_EXCLUDES):
                global_seen.add(name); seen.add(name); consecutive_fails += 1; continue
            if brand_count.get(brand, 0) >= max_brand:
                global_seen.add(name); seen.add(name); consecutive_fails += 1; continue
            if not is_category_match(name, large, middle):
                global_seen.add(name); seen.add(name); consecutive_fails += 1; continue
            if not is_valid(middle, detail["칼로리(kcal)"], detail["탄수화물(g)"],
                            detail["단백질(g)"], detail["지방(g)"],
                            sugar=detail["당류(g)"], sat_fat=detail["포화지방(g)"],
                            chol=detail["콜레스테롤(mg)"], sodium=detail["나트륨(mg)"],
                            name=name):
                global_seen.add(name); seen.add(name); consecutive_fails += 1; continue

            row = {"제품명": name, "대분류": large, "중분류": middle, **detail}
            collected.append(row)
            seen.add(name); global_seen.add(name)
            brand_count[brand] = brand_count.get(brand, 0) + 1
            consecutive_fails = 0
            print(f"  ✓ [{existing_count + len(collected):02d}] {name[:45]} ({brand})")
    return collected


def crawl(resume_from_backup=True):
    total = len(CATEGORIES)
    session = requests.Session(); session.headers.update(HEADERS)
    global_seen = set()

    done_middles, all_rows, mid_to_rows = _load_backup(BACKUP_FILE)
    for row in all_rows:
        global_seen.add(row.get("제품명", ""))

    print(f"\n[v4.6] 트리거: <{MIN_PER_CATEGORY}개 카테고리만 → {MAX_PER_CATEGORY}개까지 보충")
    print(f"원물 카테고리: 브랜드 없어도 수집 허용\n")

    print("━" * 60)
    print(f"★ 보충 수집 시작")
    print("━" * 60)

    for idx, cat in enumerate(CATEGORIES, 1):
        middle = cat["middle"]
        existing_rows = mid_to_rows.get(middle, [])
        existing_count = len(existing_rows)

        # ★ v4.6: 30개 이상이면 스킵
        if existing_count >= MIN_PER_CATEGORY:
            print(f"[{idx:02d}/{total}] ⏭️  스킵 ({existing_count}개 ≥ {MIN_PER_CATEGORY}): {middle}")
            continue

        print(f"[{idx:02d}/{total}] {cat['large']} / {middle} (현재 {existing_count}개 → 목표 {MAX_PER_CATEGORY}개)")

        collected = _collect_category(
            cat, session, global_seen, existing_rows,
            max_brand=MAX_PER_BRAND_RELAXED,
            allow_gita=(middle in NO_BRAND_REQUIRED_CATEGORIES),
            search_pages=MAX_SEARCH_PAGES
        )
        final_count = existing_count + len(collected)
        status = "✅" if final_count >= MAX_PER_CATEGORY else "⚠️"
        print(f"  {status} 결과: {final_count}개 (기존 {existing_count} + 신규 {len(collected)})\n")

        all_rows.extend(collected)
        if middle not in mid_to_rows: mid_to_rows[middle] = []
        mid_to_rows[middle].extend(collected)
        _save(pd.DataFrame(all_rows), BACKUP_FILE, quiet=True)

    return pd.DataFrame(all_rows)


if __name__ == "__main__":
    print("=" * 65)
    print(f"FatSecret Korea 크롤러 v4.6 | 카테고리: {len(CATEGORIES)}개")
    print(f"트리거: <{MIN_PER_CATEGORY}개 → 목표 {MAX_PER_CATEGORY}개 | 원물 브랜드 없음 허용")
    print("=" * 65)

    df = crawl(resume_from_backup=True)
    _save(df, OUTPUT_FILE)

    print(f"\n✅ 완료: {OUTPUT_FILE} | 총 {len(df)}개")
    summary = df.groupby(["대분류","중분류"]).size().reset_index(name="n")
    for _, r in summary.iterrows():
        flag = "  ⚠️" if r["n"] < MIN_PER_CATEGORY else ""
        print(f"  {r['대분류']} / {r['중분류']}: {r['n']}개{flag}")
