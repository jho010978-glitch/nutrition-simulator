"""
PNS 4자 비교 시뮬레이션
======================
비교 시스템:
  1. PNS   — 내 알고리즘 (선형 수식)
  2. PFS — 논문 PFS (이차함수 수식, 서울대/국민대 2025 JFCA)
  3. NutriScore — 뉴트리스코어 2022 업데이트 (일반 식품 알고리즘)
  4. MFDS      — 식약처 고열량·저영양 기준 (어린이식생활안전관리특별법)

DB: PFS_Simulation_Merged.xlsx (1,069개, 39개 중분류)
EER: 2,300 kcal (KDRI 2025 L2839, 30대 남성 기준)

출처:
  - KDRI 2025: 2025_KDRI-1권_에너지와_다량영양소-편집_최종_1230_f.pdf
  - 논문 PFS:  PFS_5_compressed.pdf (Eq.1~5)
  - 뉴트리스코어: 2022_main_algorithm_report_update_FINAL_compressed.pdf (Annex 2.2~2.4)
  - 식약처: 어린이식생활안전관리특별법 + 고열량·저영양 식품 영양성분 기준 고시
"""

import pandas as pd
import numpy as np
from scipy import stats

# ─────────────────────────────────────────────
# 1. 확정 기준값 (EER = 2,300 kcal)
# ─────────────────────────────────────────────

EER = 2300  # kcal/day (KDRI 2025 L2839)

CRITERIA = {
    # 영양소: (타입, Nmin, Nmax)
    # KDRI 2025 L222: AMDR 성인 19세 이상 (탄수화물 50~65% — 2025년 개정으로 하한 55→50%)
    "탄수화물(g)":  (1, EER * 0.50 / 4,  EER * 0.65 / 4),   # 50~65%, ÷4 kcal/g
    "단백질(g)":    (1, EER * 0.10 / 4,  EER * 0.20 / 4),   # 10~20%
    "지방(g)":      (1, EER * 0.15 / 9,  EER * 0.30 / 9),   # 15~30%, ÷9 kcal/g
    "식이섬유(g)":  (2, EER * 12 / 1000, None),              # AI = EER×12/1000 (KDRI 2025 / PFS_5 p.5)
    "당류(g)":      (4, None, EER * 0.20 / 4),               # 총당류 20% (KDRI 2025 L242)
    "포화지방(g)":  (4, None, EER * 0.07 / 9),               # 7% 미만 (KDRI 2025 L222)
    "트랜스지방(g)":(4, None, EER * 0.01 / 9),               # 1% 미만 (KDRI 2025 L222)
    "나트륨(mg)":   (4, None, 2300),                          # CDRR (KDRI 2025 / PFS_5 p.5)
    "콜레스테롤(mg)":(3, None, 300),                          # 300mg/일 (KDRI 2025 L239)
}

# ─────────────────────────────────────────────
# 2. 내 알고리즘 (PNS) — 선형 수식
# ─────────────────────────────────────────────

def score_type1_linear(nx, nmin, nmax):
    """Type 1 선형 범위형: 범위 내=1, 범위 미달=선형 증가, 초과=선형 감소"""
    if nx <= 0:
        return 0.0
    elif nx < nmin:
        return nx / nmin
    elif nx <= nmax:
        return 1.0
    else:
        return max(0.0, 1.0 - (nx - nmax) / nmax)


def score_type2_linear(nx, nmin):
    """Type 2 선형 충분섭취형: nmin 이상=1, 미달=선형"""
    if nx <= 0:
        return 0.0
    elif nx < nmin:
        return nx / nmin
    else:
        return 1.0


def score_type3_linear(nx, nmax):
    """Type 3 선형 논쟁형 (콜레스테롤): nmax에서 0, 초과=-1 방향 (0~1 양수 스케일)"""
    if nx <= 0:
        return 1.0
    elif nx < nmax:
        return 1.0 - nx / nmax
    else:
        return 0.0


def score_type4_linear(nx, nmax):
    """Type 4 선형 제한형: 0=1, nmax=0
    트랜스지방 예외: DB 전체 0 → 결측으로 판단 → 만점(1.0)
    단, 실제값이 있으면 정상 계산
    (출처: FatSecret KR DB 특성 — 에스테르화유 대체 + 0.2g 미만 표시 기준)
    """
    if nx == 0:
        return 1.0  # 결측 또는 실제 0 → 만점
    elif nx < nmax:
        return 1.0 - nx / nmax
    else:
        return 0.0


def calc_pns(row):
    """내 알고리즘 PNS 계산 (0~100점)"""
    scores = []
    for nutrient, (ntype, nmin, nmax) in CRITERIA.items():
        nx = float(row.get(nutrient, 0) or 0)
        if ntype == 1:
            s = score_type1_linear(nx, nmin, nmax)
        elif ntype == 2:
            s = score_type2_linear(nx, nmin)
        elif ntype == 3:
            s = score_type3_linear(nx, nmax)
        else:  # type 4
            s = score_type4_linear(nx, nmax)
        scores.append(s)
    return sum(scores) / 9 * 100


# ─────────────────────────────────────────────
# 3. 논문 PFS — 이차함수 수식 (PFS_5 Eq.1~5)
# ─────────────────────────────────────────────

def score_type1_quad(nx, nmin, nmax):
    """Eq.1 이차함수 범위형 (PFS_5_compressed.pdf Eq.1)
    Nx < Nmin:  1 - ((Nx - Nmin)/Nmin)^2
    Nmin ≤ Nx ≤ Nmax: 1
    Nx > Nmax:  1 - ((Nx - Nmax)/Nmin)^2
    """
    if nx < nmin:
        return max(0.0, 1.0 - ((nx - nmin) / nmin) ** 2)
    elif nx <= nmax:
        return 1.0
    else:
        return max(0.0, 1.0 - ((nx - nmax) / nmin) ** 2)


def score_type2_quad(nx, nmin):
    """Eq.2 이차함수 충분섭취형 (PFS_5_compressed.pdf Eq.2)
    Nx < Nmin: 1 - ((Nx - Nmin)/Nmin)^2
    Nx ≥ Nmin: 1
    """
    if nx < nmin:
        return max(0.0, 1.0 - ((nx - nmin) / nmin) ** 2)
    else:
        return 1.0


def score_type3_quad(nx, nmax):
    """Eq.3 이차함수 논쟁형 콜레스테롤 (-1~0, PFS_5 Eq.3)
    Nx < Nmax: -((Nx - Nmax)/Nmax)^2
    Nx ≥ Nmax: -1
    """
    if nx < nmax:
        return -((nx - nmax) / nmax) ** 2
    else:
        return -1.0


def score_type4_linear_paper(nx, nmax):
    """Eq.4 선형 제한형 (-1~0, PFS_5 Eq.4)
    Score = -1/Nmax × Nx
    트랜스지방 0 → 결측 만점(0.0 in paper scale)
    """
    if nx == 0:
        return 0.0   # 결측 → 만점(논문 스케일 0)
    return max(-1.0, -1.0 / nmax * nx)


def calc_pfs(row):
    """논문 PFS 계산 후 0~100점으로 정규화
    이론적 범위: Type1(3개, 0~1) + Type2(1개, 0~1) + Type3(1개, -1~0) + Type4(4개, -1~0)
    최솟값 = -5, 최댓값 = 4  → (sum+5)/9 × 100
    """
    scores = []
    for nutrient, (ntype, nmin, nmax) in CRITERIA.items():
        nx = float(row.get(nutrient, 0) or 0)
        if ntype == 1:
            s = score_type1_quad(nx, nmin, nmax)
        elif ntype == 2:
            s = score_type2_quad(nx, nmin)
        elif ntype == 3:
            s = score_type3_quad(nx, nmax)
        else:  # type 4
            s = score_type4_linear_paper(nx, nmax)
        scores.append(s)
    raw = sum(scores)
    return (raw + 5) / 9 * 100  # 정규화: 최악=-5 → 0점, 최선=4 → 100점


# ─────────────────────────────────────────────
# 4. 뉴트리스코어 2022 업데이트
# ─────────────────────────────────────────────
# 출처: 2022_main_algorithm_report_update_FINAL_compressed.pdf Annex 2.2~2.4

# A points 배점 임계값 (L4046~4076)
# [에너지(포화지방기여kJ), 당류(g), 포화지방비율(%), 소금(g)]
NS_A_THRESHOLDS = {
    "energy_sat":   [120, 240, 360, 480, 600, 720, 840, 960, 1080, 1200],     # 0~10점
    "sugars":       [3.4, 6.8, 10, 14, 17, 20, 24, 27, 31, 34, 37, 41, 44, 48, 51],  # 0~15점
    "sat_ratio":    [10, 16, 22, 28, 34, 40, 46, 52, 58, 64],                  # 0~10점 (%)
    "salt":         [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0,
                     2.2, 2.4, 2.6, 2.8, 3.0, 3.2, 3.4, 3.6, 3.8, 4.0],      # 0~20점
}

# C points 배점 임계값 (L4087~4100)
NS_C_THRESHOLDS = {
    "protein": [2.4, 4.8, 7.2, 9.6, 12, 14, 17],   # 0~7점
    "fibre":   [3.0, 4.1, 5.2, 6.3, 7.4],            # 0~5점
    "fvnl":    [40, 60, 80],                           # 0~3점 → 최대 5점 (>80% = 5점)
}


def ns_points(value, thresholds):
    """임계값 배열로 포인트 계산 (초과 기준)"""
    pts = 0
    for t in thresholds:
        if value > t:
            pts += 1
        else:
            break
    return pts


def calc_nutriscore(row):
    """뉴트리스코어 2022 계산
    A points: energy_from_sat, sugars, sat_ratio, salt
    C points: protein, fibre, fvnl (0으로 처리)
    FNS = A - C (A≥7이면 단백질 포함, A<7이면 섬유+fvnl만)
    등급: ≤-6=A, -5~2=B, 3~10=C, 11~18=D, ≥19=E
    """
    sat_fat = float(row.get("포화지방(g)", 0) or 0)
    sugars  = float(row.get("당류(g)", 0) or 0)
    fat     = float(row.get("지방(g)", 0) or 0)
    sodium  = float(row.get("나트륨(mg)", 0) or 0)
    protein = float(row.get("단백질(g)", 0) or 0)
    fibre   = float(row.get("식이섬유(g)", 0) or 0)

    # A points
    energy_sat = sat_fat * 37        # kJ: sat_fat(g) × 37 kJ/g (보고서 L4078)
    sat_ratio  = (sat_fat / fat * 100) if fat > 0 else 0.0
    salt_g     = sodium * 2.5 / 1000  # mg → g salt (나트륨 × 2.5)

    a_energy_sat = ns_points(energy_sat, NS_A_THRESHOLDS["energy_sat"])
    a_sugars     = ns_points(sugars,     NS_A_THRESHOLDS["sugars"])
    a_sat_ratio  = ns_points(sat_ratio,  NS_A_THRESHOLDS["sat_ratio"])
    a_salt       = ns_points(salt_g,     NS_A_THRESHOLDS["salt"])
    a_total      = a_energy_sat + a_sugars + a_sat_ratio + a_salt

    # C points
    c_protein = ns_points(protein, NS_C_THRESHOLDS["protein"])
    c_fibre   = ns_points(fibre,   NS_C_THRESHOLDS["fibre"])
    c_fvnl    = 0  # FVNL 데이터 없음 → 0 처리 (보고서 p.5 명시)

    # 최종 점수 (보고서 Annex L4138~4143)
    if a_total >= 7:
        fns = a_total - (c_protein + c_fibre + c_fvnl)
    else:
        fns = a_total - (c_fibre + c_fvnl)

    # 등급 분류 (보고서 Annex L4132~4137)
    if fns <= -6:
        grade = "A"
    elif fns <= 2:
        grade = "B"
    elif fns <= 10:
        grade = "C"
    elif fns <= 18:
        grade = "D"
    else:
        grade = "E"

    return fns, grade


def nutriscore_to_0100(fns):
    """뉴트리스코어 FNS → 0~100 (비교용 정규화)
    이론 범위: A(최대 55) - C(최대 17) = -17 ~ 55
    0점(좋음) → 100점(나쁨) → 반전하여 100점(좋음) 방향으로
    """
    FNS_MIN = -17
    FNS_MAX = 55
    normalized = (fns - FNS_MIN) / (FNS_MAX - FNS_MIN) * 100
    return round(max(0, min(100, 100 - normalized)), 2)   # 반전: 낮을수록 좋음 → 높을수록 좋음


# ─────────────────────────────────────────────
# 5. 식약처 고열량·저영양 기준
# ─────────────────────────────────────────────
# 출처: 어린이식생활안전관리특별법 + 고열량·저영양 식품 영양성분 기준 고시
# 기준: 1회 제공량 기준 → 100g 기준 DB에 그대로 적용 (100g = 1회 제공량 가정)
# 실제 적용 시 1회 제공량 환산 필요하나, 시뮬레이션에서는 100g 기준 단일 적용 후 명시

MFDS_CATEGORIES = {
    "과자류": ["일반 스낵 / 디저트", "푸드 업사이클링 / 대체 원료 스낵"],
    "빵류":   ["빵류"],
    "음료류": ["일반 가당 음료", "RTD 단백질 음료", "과채주스 / 스무디",
               "두유", "제로 / 저칼로리 음료", "체중조절용 조제식품 (분말 쉐이크 등)"],
    "면류":   ["유탕면 (일반 라면)"],
}


def calc_mfds(row):
    """식약처 고열량·저영양 판정 (True = 고열량·저영양 해당)
    과자/빵: ① kcal>250 + prot<2 / ② sugar>17 + prot<2 / ③ satfat>4 + prot<2
    음료:   ① kcal>500 / ② sugar>34 / ③ satfat>8
    면류:   ① kcal>500 + prot<9 / ② kcal>500 + na>600 / ③ satfat>4 + prot<9 / ④ satfat>4 + na>600
    해당 없음(NA): 위 카테고리에 속하지 않음
    """
    middle = str(row.get("중분류", ""))
    kcal   = float(row.get("칼로리(kcal)", 0) or 0)
    prot   = float(row.get("단백질(g)", 0) or 0)
    sugar  = float(row.get("당류(g)", 0) or 0)
    satfat = float(row.get("포화지방(g)", 0) or 0)
    sodium = float(row.get("나트륨(mg)", 0) or 0)

    if middle in MFDS_CATEGORIES["과자류"] + MFDS_CATEGORIES["빵류"]:
        flag = ((kcal > 250 and prot < 2) or
                (sugar > 17 and prot < 2) or
                (satfat > 4 and prot < 2))
        return "해당" if flag else "비해당"

    elif middle in MFDS_CATEGORIES["음료류"]:
        flag = (kcal > 500 or sugar > 34 or satfat > 8)
        return "해당" if flag else "비해당"

    elif middle in MFDS_CATEGORIES["면류"]:
        flag = ((kcal > 500 and prot < 9) or
                (kcal > 500 and sodium > 600) or
                (satfat > 4 and prot < 9) or
                (satfat > 4 and sodium > 600))
        return "해당" if flag else "비해당"

    return "적용 외"


# ─────────────────────────────────────────────
# 6. 메인 실행
# ─────────────────────────────────────────────

def main():
    df = pd.read_excel("C:/Users/jho97/Downloads/PFS_Simulation_Merged.xlsx")
    print(f"DB 로드: {len(df)}개 식품, {df['중분류'].nunique()}개 중분류")

    # 점수 계산
    df["PNS"]          = df.apply(calc_pns,    axis=1).round(2)
    df["PFS_raw"]   = df.apply(calc_pfs,  axis=1).round(2)
    fns_results           = df.apply(calc_nutriscore, axis=1)
    df["NS_FNS"]          = [r[0] for r in fns_results]
    df["NS_Grade"]        = [r[1] for r in fns_results]
    df["NS_Score_0100"]   = df["NS_FNS"].apply(nutriscore_to_0100)
    df["MFDS"]            = df.apply(calc_mfds, axis=1)

    # PNS 등급 (5분위)
    df["PNS_Grade"] = pd.cut(
        df["PNS"],
        bins=[0, 20, 40, 60, 80, 100],
        labels=["E", "D", "C", "B", "A"],
        include_lowest=True
    )

    print("\n=== 점수 분포 요약 ===")
    for col in ["PNS", "PFS_raw", "NS_Score_0100"]:
        s = df[col]
        print(f"{col}: 평균={s.mean():.1f}, 중앙={s.median():.1f}, SD={s.std():.1f}, min={s.min():.1f}, max={s.max():.1f}")

    print("\n=== 뉴트리스코어 등급 분포 ===")
    print(df["NS_Grade"].value_counts().sort_index())

    print("\n=== 식약처 판정 분포 ===")
    print(df["MFDS"].value_counts())

    # ── 중분류별 평균 비교 ──
    summary = df.groupby("중분류").agg(
        n=("PNS", "count"),
        PNS_mean=("PNS", "mean"),
        PNS_sd=("PNS", "std"),
        PFS_mean=("PFS_raw", "mean"),
        PFS_sd=("PFS_raw", "std"),
        NS_mean=("NS_Score_0100", "mean"),
        NS_sd=("NS_Score_0100", "std"),
        NS_A_pct=("NS_Grade", lambda x: (x == "A").mean() * 100),
        NS_E_pct=("NS_Grade", lambda x: (x == "E").mean() * 100),
        MFDS_해당_pct=("MFDS", lambda x: (x == "해당").mean() * 100),
    ).round(2)

    summary["대분류"] = df.groupby("중분류")["대분류"].first()
    summary = summary.reset_index()

    # ── 상관관계 (3개 시스템) ──
    print("\n=== 시스템 간 Spearman 상관관계 ===")
    for a, b in [("PNS", "PFS_raw"), ("PNS", "NS_Score_0100"), ("PFS_raw", "NS_Score_0100")]:
        r, p = stats.spearmanr(df[a], df[b])
        sig = "***" if p < 0.001 else ("**" if p < 0.01 else ("*" if p < 0.05 else "ns"))
        print(f"  {a} vs {b}: r={r:.3f} {sig}")

    # ── 식약처 vs PNS 일치율 ──
    mfds_sub = df[df["MFDS"].isin(["해당", "비해당"])].copy()
    if len(mfds_sub) > 0:
        # 식약처 해당 = PNS 낮음(D,E)와 일치하는 비율
        mfds_sub["PNS_HighRisk"] = mfds_sub["PNS"] < 40  # D/E = 40점 미만
        match_rate = (
            (mfds_sub["MFDS"] == "해당") == mfds_sub["PNS_HighRisk"]
        ).mean() * 100
        print(f"\n=== 식약처 고열량·저영양 vs PNS 일치율 ===")
        print(f"  PNS < 40점 vs 식약처 해당: {match_rate:.1f}%")
        print(f"  대상 식품 수: {len(mfds_sub)}개")

    # ── MEAL_RATIO 적용 기준값 (분석용) ─────────────────────────────────────
    MEAL_RATIO = 1 / 3
    CRITERIA_MEAL = {
        nutrient: (
            ntype,
            nmin * MEAL_RATIO if nmin is not None else None,
            nmax * MEAL_RATIO if nmax is not None else None,
        )
        for nutrient, (ntype, nmin, nmax) in CRITERIA.items()
    }

    # ── 변별력 분석 ─────────────────────────────────────────────────────────

    # ── 분석 1: 중분류별 점수 분포 ──
    def discriminant_grade(sd):
        if sd >= 8: return "양호"
        elif sd >= 5: return "보통"
        else: return "낮음 (요주의)"

    disc1 = df.groupby("중분류").agg(
        대분류=("대분류", "first"),
        n=("PNS", "count"),
        PNS_mean=("PNS", "mean"),
        PNS_sd=("PNS", "std"),
        PNS_min=("PNS", "min"),
        PNS_max=("PNS", "max"),
        PFS_mean=("PFS_raw", "mean"),
        PFS_sd=("PFS_raw", "std"),
        PFS_min=("PFS_raw", "min"),
        PFS_max=("PFS_raw", "max"),
        NS_mean=("NS_Score_0100", "mean"),
        NS_sd=("NS_Score_0100", "std"),
        NS_min=("NS_Score_0100", "min"),
        NS_max=("NS_Score_0100", "max"),
    ).round(2).reset_index()
    disc1["PNS_range"] = (disc1["PNS_max"] - disc1["PNS_min"]).round(2)
    disc1["PFS_range"] = (disc1["PFS_max"] - disc1["PFS_min"]).round(2)
    disc1["NS_range"] = (disc1["NS_max"] - disc1["NS_min"]).round(2)
    disc1["변별력_등급"] = disc1["PNS_sd"].apply(discriminant_grade)

    # ── 분석 2: 영양소별 평균 개별 점수 ──
    def calc_nutrient_scores_meal(row):
        """CRITERIA_MEAL 기준으로 영양소별 0~1 점수 계산 (개별 반환)"""
        result = {}
        for nutrient, (ntype, nmin, nmax) in CRITERIA_MEAL.items():
            nx = float(row.get(nutrient, 0) or 0)
            if ntype == 1:
                s = score_type1_linear(nx, nmin, nmax)
            elif ntype == 2:
                s = score_type2_linear(nx, nmin)
            elif ntype == 3:
                s = score_type3_linear(nx, nmax)
            else:
                s = score_type4_linear(nx, nmax)
            result[nutrient] = s
        return result

    nutrient_scores_all = df.apply(calc_nutrient_scores_meal, axis=1)
    nutrient_score_means = {}
    for nutrient in CRITERIA_MEAL:
        vals = [r[nutrient] for r in nutrient_scores_all]
        nutrient_score_means[nutrient] = round(float(np.mean(vals)), 4)

    def contribution_label(avg):
        if avg >= 0.9: return "사실상 만점 (변별력 없음)"
        elif avg >= 0.7: return "정상"
        else: return "주요 감점 요인"

    disc2 = [
        {"영양소명": nutrient, "평균점수": avg, "기여도분류": contribution_label(avg)}
        for nutrient, avg in nutrient_score_means.items()
    ]

    # ── 분석 4: 카테고리별 PNS vs 뉴트리스코어 불일치율 ──
    df["PNS_Grade_str"] = df["PNS_Grade"].astype(str)
    disc4_rows = []
    for mid, grp in df.groupby("중분류"):
        ns_ab = ((grp["NS_Grade"].isin(["A", "B"])).mean() * 100)
        pfs_ab = (grp["PNS_Grade_str"].isin(["A", "B"])).mean() * 100
        diff = abs(ns_ab - pfs_ab)
        if diff >= 40: priority = "높음"
        elif diff >= 20: priority = "보통"
        else: priority = "낮음"
        disc4_rows.append({
            "중분류": mid,
            "대분류": grp["대분류"].iloc[0],
            "n": len(grp),
            "NS_AB_비율": round(ns_ab, 2),
            "PFS_상위40_비율": round(pfs_ab, 2),
            "불일치율": round(diff, 2),
            "예외처리_우선순위": priority,
        })
    disc4 = pd.DataFrame(disc4_rows).sort_values("불일치율", ascending=False).reset_index(drop=True)

    # ── 콘솔 출력 ──
    print("\n=== [분석 1] 변별력 낮음 카테고리 (PNS_sd < 5) ===")
    low_disc = disc1[disc1["변별력_등급"] == "낮음 (요주의)"][["중분류", "PNS_sd", "n"]]
    print(low_disc.to_string(index=False))

    print("\n=== [분석 2] 사실상 만점 영양소 (평균점수 >= 0.9) ===")
    for item in disc2:
        if item["기여도분류"] == "사실상 만점 (변별력 없음)":
            print(f"  {item['영양소명']}: {item['평균점수']:.4f}")

    print("\n=== [분석 4] 예외처리 우선순위 높음 (불일치율 >= 40%) ===")
    high_mismatch = disc4[disc4["예외처리_우선순위"] == "높음"][["중분류", "불일치율", "NS_AB_비율", "PFS_상위40_비율"]]
    print(high_mismatch.to_string(index=False))

    # ── JSON 저장 ──
    import json
    discriminant_output = {
        "분석1_중분류별변별력": disc1.to_dict(orient="records"),
        "분석2_영양소별기여도": disc2,
        "분석4_불일치율": disc4.to_dict(orient="records"),
    }
    json_path = "C:/Users/jho97/nutrition_simulator/pfs_discriminant.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(discriminant_output, f, ensure_ascii=False, indent=2)
    print(f"\n[OK] pfs_discriminant.json 저장 완료: {json_path}")

    # ── 저장 ──
    output_path = "C:/Users/jho97/Downloads/PFS_Simulation_Result.xlsx"
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        # 시트 1: 전체 결과
        cols_out = [
            "제품명", "대분류", "중분류",
            "칼로리(kcal)", "탄수화물(g)", "단백질(g)", "지방(g)",
            "식이섬유(g)", "당류(g)", "포화지방(g)", "트랜스지방(g)", "나트륨(mg)", "콜레스테롤(mg)",
            "PNS", "PNS_Grade",
            "PFS_raw",
            "NS_FNS", "NS_Grade", "NS_Score_0100",
            "MFDS",
        ]
        df[cols_out].to_excel(writer, sheet_name="전체결과", index=False)

        # 시트 2: 중분류별 요약
        summary.to_excel(writer, sheet_name="중분류별요약", index=False)

        # 시트 3: 기준값 메타
        meta = pd.DataFrame([
            {"항목": "EER", "값": "2,300 kcal", "출처": "KDRI 2025 L2839"},
            {"항목": "DB", "값": "1,064개 (이상값 5개 제거 후)", "출처": "PFS_Simulation_Merged.xlsx"},
            {"항목": "탄수화물 Nmin", "값": f"{EER*0.50/4:.2f}g", "출처": "KDRI 2025 AMDR 50%, L222 (2025 개정: 하한 55%→50%)"},
            {"항목": "탄수화물 Nmax", "값": f"{EER*0.65/4:.2f}g", "출처": "KDRI 2025 AMDR 65%, L222"},
            {"항목": "단백질 Nmin", "값": f"{EER*0.10/4:.2f}g", "출처": "KDRI 2025 AMDR 10%, L222"},
            {"항목": "단백질 Nmax", "값": f"{EER*0.20/4:.2f}g", "출처": "KDRI 2025 AMDR 20%, L222"},
            {"항목": "지방 Nmin", "값": f"{EER*0.15/9:.2f}g", "출처": "KDRI 2025 AMDR 15%, L222"},
            {"항목": "지방 Nmax", "값": f"{EER*0.30/9:.2f}g", "출처": "KDRI 2025 AMDR 30%, L222"},
            {"항목": "식이섬유 Nmin", "값": f"{EER*12/1000:.2f}g", "출처": "KDRI 2025 AI, PFS_5 p.5"},
            {"항목": "당류 Nmax", "값": f"{EER*0.20/4:.2f}g", "출처": "KDRI 2025 총당류 20%, L242"},
            {"항목": "포화지방 Nmax", "값": f"{EER*0.07/9:.2f}g", "출처": "KDRI 2025 7% 미만, L222"},
            {"항목": "트랜스지방 Nmax", "값": f"{EER*0.01/9:.2f}g", "출처": "KDRI 2025 1% 미만, L222"},
            {"항목": "나트륨 Nmax", "값": "2,300mg", "출처": "KDRI 2025 CDRR"},
            {"항목": "콜레스테롤 Nmax", "값": "300mg", "출처": "KDRI 2025 L239"},
            {"항목": "PNS 수식", "값": "선형 (Type1/2/3/4)", "출처": "자체 개발"},
            {"항목": "논문 PFS 수식", "값": "이차함수 (Eq.1~5)", "출처": "PFS_5_compressed.pdf"},
            {"항목": "뉴트리스코어", "값": "2022 업데이트 (일반식품)", "출처": "2022_main_algorithm_report Annex"},
            {"항목": "FVNL", "값": "0 처리 (DB 데이터 없음)", "출처": "연구설계 한계 명시"},
            {"항목": "트랜스지방 0", "값": "결측 만점 처리", "출처": "FatSecret KR DB 특성 — 에스테르화유 대체"},
            {"항목": "식약처 기준", "값": "100g 기준 적용 (1회제공량 환산 미적용)", "출처": "어린이식생활안전관리특별법"},
        ])
        meta.to_excel(writer, sheet_name="기준값메타", index=False)

    print(f"\n✅ 저장 완료: {output_path}")
    print(f"   - 전체결과: {len(df)}행")
    print(f"   - 중분류별요약: {len(summary)}행")
    print(f"   - 기준값메타: {len(meta)}행")


if __name__ == "__main__":
    main()
