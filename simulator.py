"""
영양 점수 시뮬레이터 - 점수 산출 엔진

[Custom PFS 알고리즘 단계]
  Step 1 : 100g 표준화    (FoodItem.to_per_100g)
  Step 3 : 기준값 설정    (kdri_2025.compute_reference_values)
  Step 4 : 영양소별 점수  (type1 / type2 / type4 수식, 선형)
  Step 5 : PFS 평균 후 100점 환산  → [0, 100]

[Academic PFS 알고리즘 단계]  (Hwang et al. 2025, JFCA 137, 106907)
  Step 1 : 100g 표준화
  Step 3 : 기준값 설정    (EER 직접 비율 연산, 식사 유형별 meal_factor)
  Step 4 : 영양소별 점수  (Eq.1~4, 이차/선형 혼합)
  Step 5 : PFS 합산      → [-9, 9]
  정규화  : PFS_100 = ((PFS + 9) / 18) × 100  → [0, 100]
"""

import pandas as pd

from models import FoodItem, NutrientScore, ScoreResult
from kdri_2025 import DEFAULT_EER, DEFAULT_MEAL_FACTOR, TOTAL_NUTRIENTS, compute_reference_values
from nutriscore import calculate_nutriscore


# ── Step 4: 점수 유형별 수식 ─────────────────────────────────────────────────

def _score_type1(nx: float, nmin: float, nmax: float) -> float:
    """
    Type 1 범위형: 탄수화물, 단백질, 지방

        nx < nmin       →  nx / nmin
        nmin ≤ nx ≤ nmax →  1.0
        nx > nmax       →  1 - (nx - nmax) / nmax  (최소 0)
    """
    if nx < nmin:
        return nx / nmin
    elif nx <= nmax:
        return 1.0
    else:
        return max(1.0 - (nx - nmax) / nmax, 0.0)


def _score_type2(nx: float, nmin: float) -> float:
    """
    Type 2 충분섭취형: 식이섬유

        nx < nmin  →  nx / nmin
        nx ≥ nmin  →  1.0
    """
    return min(nx / nmin, 1.0) if nmin > 0 else 1.0


def _score_type4(nx: float, nmax: float) -> float:
    """
    Type 4 제한형: 당류, 포화지방, 트랜스지방, 나트륨, 콜레스테롤

        nx < nmax  →  1 - nx / nmax
        nx ≥ nmax  →  0.0
    """
    if nmax <= 0:
        return 0.0
    return max(1.0 - nx / nmax, 0.0)


# ── 메인 산출 함수 ────────────────────────────────────────────────────────────

def calculate_score(
    food: FoodItem,
    eer: float = DEFAULT_EER,
    meal_factor: float = DEFAULT_MEAL_FACTOR,
) -> ScoreResult:
    """
    식품 1개에 대한 영양점수(PFS, PFS_100)를 산출하여 ScoreResult 반환.

    Args:
        food        : FoodItem (1회 섭취량 기준 입력값)
        eer         : 추정 에너지 요구량 (kcal/day)
        meal_factor : 1식사 비율 (기본값 0.2 = 20%)
    """
    # Step 1: 100g 표준화
    f = food.to_per_100g()

    # Step 3: 기준값 설정
    refs = compute_reference_values(eer, meal_factor)

    # 영양소명 → 실제값 매핑 (100g 기준)
    nutrient_map = {
        "carb":          f.carb_g,
        "protein":       f.protein_g,
        "fat":           f.fat_g,
        "dietary_fiber": f.dietary_fiber_g,
        "sugar":         f.sugar_g,
        "saturated_fat": f.saturated_fat_g,
        "trans_fat":     f.trans_fat_g,
        "sodium":        f.sodium_mg,
        "cholesterol":   f.cholesterol_mg,
    }
    label_map = {
        "carb":          "탄수화물(g)",
        "protein":       "단백질(g)",
        "fat":           "지방(g)",
        "dietary_fiber": "식이섬유(g)",
        "sugar":         "당류(g)",
        "saturated_fat": "포화지방(g)",
        "trans_fat":     "트랜스지방(g)",
        "sodium":        "나트륨(mg)",
        "cholesterol":   "콜레스테롤(mg)",
    }

    nutrient_scores: list[NutrientScore] = []
    pfs = 0.0

    # Step 4: 영양소별 점수 계산
    for key, nx in nutrient_map.items():
        ref = refs[key]
        ntype, nmin, nmax = ref["type"], ref["nmin"], ref["nmax"]

        if ntype == "type1":
            score = _score_type1(nx, nmin, nmax)
        elif ntype == "type2":
            score = _score_type2(nx, nmin)
        elif ntype == "type4":
            score = _score_type4(nx, nmax)
        else:
            raise ValueError(f"알 수 없는 점수 유형: {ntype}")

        nutrient_scores.append(NutrientScore(
            nutrient=label_map[key],
            nutrient_type=ntype,
            nx=nx,
            nmin=nmin,
            nmax=nmax,
            score=score,
        ))
        pfs += score

    # Step 5: 100점 환산
    pfs_100 = (pfs / TOTAL_NUTRIENTS) * 100

    return ScoreResult(
        food_name=food.name,
        category=food.category,
        eer=eer,
        meal_factor=meal_factor,
        nutrient_scores=nutrient_scores,
        pfs=round(pfs, 4),
        pfs_100=round(pfs_100, 2),
    )


def calculate_scores_batch(
    foods: list[FoodItem],
    eer: float = DEFAULT_EER,
    meal_factor: float = DEFAULT_MEAL_FACTOR,
) -> list[ScoreResult]:
    """여러 식품 일괄 채점 후 PFS_100 내림차순 정렬"""
    return sorted(
        [calculate_score(f, eer, meal_factor) for f in foods],
        key=lambda r: r.pfs_100,
        reverse=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
# Academic PFS  (Hwang et al. 2025, JFCA 137, 106907)
# ══════════════════════════════════════════════════════════════════════════════

# ── Step 4 수식 (Eq.1 ~ Eq.4) ─────────────────────────────────────────────

def _acad_eq1(nx: float, nmin: float, nmax: float) -> float:
    """
    Eq.1 Range (범위형): 탄수화물, 단백질, 지방
    범위 밖 페널티 = 이차함수, 분모는 항상 Nmin
    """
    if nx < nmin:
        return 1.0 - ((nx - nmin) / nmin) ** 2
    elif nx <= nmax:
        return 1.0
    else:
        return 1.0 - ((nx - nmax) / nmin) ** 2


def _acad_eq2(nx: float, nmin: float) -> float:
    """
    Eq.2 Adequacy (충분성형): 식이섬유
    Nmin 미만이면 이차함수로 감소, 이상이면 1.0
    """
    if nx < nmin:
        return 1.0 - ((nx - nmin) / nmin) ** 2
    return 1.0


def _acad_eq3(nx: float, nmax: float) -> float:
    """
    Eq.3 Negative Quadratic: 콜레스테롤
    범위: [-1, 0],  Nmax 이상이면 -1 (최악)
    """
    if nmax <= 0:
        return -1.0
    if nx < nmax:
        return -1.0 + ((nx - nmax) / nmax) ** 2
    return -1.0


def _acad_eq4(nx: float, nmax: float) -> float:
    """
    Eq.4 Linear Restriction (선형 제한형): 포화지방, 트랜스지방, 당류, 나트륨
    score = -(1 / Nmax) × Nx
    """
    if nmax <= 0:
        return 0.0
    return -(1.0 / nmax) * nx


# ── Step 3: Academic 기준값 계산 ──────────────────────────────────────────

def _academic_refs(eer: float, meal_factor: float) -> dict:
    """
    EER과 meal_factor 기반 Academic PFS 영양소 기준값 반환.
    논문 Step 3 수식 (에너지 비율 + 절대량 고정값 혼합).
    """
    mf = meal_factor
    return {
        # Eq.1 — Range
        "carb":          {"eq": 1, "nmin": eer * 0.55 / 4 * mf,  "nmax": eer * 0.65 / 4 * mf},
        "protein":       {"eq": 1, "nmin": eer * 0.07 / 4 * mf,  "nmax": eer * 0.20 / 4 * mf},
        "fat":           {"eq": 1, "nmin": eer * 0.15 / 9 * mf,  "nmax": eer * 0.30 / 9 * mf},
        # Eq.2 — Adequacy
        "dietary_fiber": {"eq": 2, "nmin": eer * 12 / 1000 * mf, "nmax": None},
        # Eq.3 — Negative Quadratic
        "cholesterol":   {"eq": 3, "nmin": None,                  "nmax": 300.0 * mf},
        # Eq.4 — Linear Restriction
        "saturated_fat": {"eq": 4, "nmin": None,                  "nmax": eer * 0.07 / 9 * mf},
        "trans_fat":     {"eq": 4, "nmin": None,                  "nmax": eer * 0.01 / 9 * mf},
        "sugar":         {"eq": 4, "nmin": None,                  "nmax": eer * 0.10 / 4 * mf},
        "sodium":        {"eq": 4, "nmin": None,                  "nmax": 2300.0 * mf},
    }


# ── 메인 Academic PFS 함수 ────────────────────────────────────────────────

def calculate_academic_pfs(
    food: FoodItem,
    eer: float = DEFAULT_EER,
    meal_factor: float = DEFAULT_MEAL_FACTOR,
) -> ScoreResult:
    """
    Academic PFS 산출 (Hwang et al. 2025).

    Custom PFS와 완전 독립:
      - 기준값: EER 직접 비율 연산 (절대량 고정값 혼용)
      - 수식: Eq.1(이차범위) / Eq.2(이차충분) / Eq.3(음수이차) / Eq.4(선형제한)
      - 합산: PFS = Σ scores  → [-9, 9]
      - 정규화: PFS_100 = ((PFS + 9) / 18) × 100  → [0, 100]

    Args:
        food        : FoodItem (1회 섭취량 기준)
        eer         : 추정 에너지 요구량 (kcal/day)
        meal_factor : 식사 유형 배분 계수 (식사=0.3, 간식=0.1)
    """
    f = food.to_per_100g()
    refs = _academic_refs(eer, meal_factor)

    nutrient_map = {
        "carb":          f.carb_g,
        "protein":       f.protein_g,
        "fat":           f.fat_g,
        "dietary_fiber": f.dietary_fiber_g,
        "cholesterol":   f.cholesterol_mg,
        "saturated_fat": f.saturated_fat_g,
        "trans_fat":     f.trans_fat_g,
        "sugar":         f.sugar_g,
        "sodium":        f.sodium_mg,
    }
    label_map = {
        "carb":          "탄수화물(g)",
        "protein":       "단백질(g)",
        "fat":           "지방(g)",
        "dietary_fiber": "식이섬유(g)",
        "cholesterol":   "콜레스테롤(mg)",
        "saturated_fat": "포화지방(g)",
        "trans_fat":     "트랜스지방(g)",
        "sugar":         "당류(g)",
        "sodium":        "나트륨(mg)",
    }
    eq_label = {1: "Eq.1-Range", 2: "Eq.2-Adequacy", 3: "Eq.3-NegQuad", 4: "Eq.4-Linear"}

    nutrient_scores: list[NutrientScore] = []
    pfs = 0.0

    for key, nx in nutrient_map.items():
        ref = refs[key]
        eq, nmin, nmax = ref["eq"], ref["nmin"], ref["nmax"]

        if eq == 1:
            score = _acad_eq1(nx, nmin, nmax)
        elif eq == 2:
            score = _acad_eq2(nx, nmin)
        elif eq == 3:
            score = _acad_eq3(nx, nmax)
        else:  # eq == 4
            score = _acad_eq4(nx, nmax)

        nutrient_scores.append(NutrientScore(
            nutrient=label_map[key],
            nutrient_type=eq_label[eq],
            nx=nx,
            nmin=nmin,
            nmax=nmax,
            score=score,
        ))
        pfs += score

    return ScoreResult(
        food_name=food.name,
        category=food.category,
        eer=eer,
        meal_factor=meal_factor,
        nutrient_scores=nutrient_scores,
        pfs=round(pfs, 4),
        pfs_100=round(pfs, 4),  # 정규화 제거 — 원본 합산점수 그대로 반환 [-9, 9]
    )


def calculate_academic_pfs_batch(
    foods: list[FoodItem],
    eer: float = DEFAULT_EER,
    meal_factor: float = DEFAULT_MEAL_FACTOR,
) -> list[ScoreResult]:
    """여러 식품 Academic PFS 일괄 채점 후 PFS_100 내림차순 정렬"""
    return sorted(
        [calculate_academic_pfs(f, eer, meal_factor) for f in foods],
        key=lambda r: r.pfs_100,
        reverse=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
# 3-모델 비교 통합 함수
# ══════════════════════════════════════════════════════════════════════════════

_GRADE_THRESHOLDS = [(80, "A"), (60, "B"), (40, "C"), (20, "D"), (0, "E")]

def _assign_grade(score: float) -> str:
    for threshold, grade in _GRADE_THRESHOLDS:
        if score >= threshold:
            return grade
    return "E"


def run_three_model_comparison(
    df: pd.DataFrame,
    eer: float = DEFAULT_EER,
    meal_factor: float = DEFAULT_MEAL_FACTOR,
    beverage_categories: set | None = None,
) -> pd.DataFrame:
    """
    Custom PFS / Academic PFS / Nutri-Score 3모델을 동일 데이터셋에 적용.

    각 모델의 원본(원점수) 반환 — 정규화 없음.
      - custom_pfs   : [0, 100]  — 영양소 평균점수 × 100
      - academic_pfs : [-9, 9]   — Eq.1~4 합산 원점수
      - nutriscore   : raw_score  — N합 - P합 정수값

    Args:
        df                  : REQUIRED_COLS 컬럼을 포함한 식품 DataFrame (100g 기준)
        eer                 : 추정 에너지 요구량 (kcal/day)
        meal_factor         : 식사 유형 배분 계수
        beverage_categories : 음료로 간주할 대분류 값 집합. 기본값 {"음료"}

    Returns:
        원본 DataFrame + 4개 컬럼 추가:
          custom_pfs (float), academic_pfs (float),
          nutriscore (float), grade (str A~E, Custom PFS 기준)
    """
    if beverage_categories is None:
        beverage_categories = {"음료"}

    custom_list, academic_list, ns_list = [], [], []

    for _, row in df.iterrows():
        is_bev = str(row.get("대분류", "")).strip() in beverage_categories

        food = FoodItem(
            name=str(row["제품명"]),
            category=str(row.get("중분류", "")),
            serving_size_g=100.0,
            calories_kcal=float(row["칼로리(kcal)"]),
            carb_g=float(row["탄수화물(g)"]),
            protein_g=float(row["단백질(g)"]),
            fat_g=float(row["지방(g)"]),
            dietary_fiber_g=float(row.get("식이섬유(g)", 0) or 0),
            sugar_g=float(row.get("당류(g)", 0) or 0),
            saturated_fat_g=float(row.get("포화지방(g)", 0) or 0),
            trans_fat_g=float(row.get("트랜스지방(g)", 0) or 0),
            sodium_mg=float(row["나트륨(mg)"]),
            cholesterol_mg=float(row.get("콜레스테롤(mg)", 0) or 0),
        )

        custom_list.append(calculate_score(food, eer, meal_factor).pfs_100)
        academic_list.append(calculate_academic_pfs(food, eer, meal_factor).pfs_100)
        ns_list.append(calculate_nutriscore(food, is_beverage=is_bev).score_100)

    result = df.copy()
    result["custom_pfs"]   = custom_list
    result["academic_pfs"] = academic_list
    result["nutriscore"]   = ns_list

    result["grade"] = result["custom_pfs"].apply(_assign_grade)  # Custom PFS 기준 등급

    return result


def build_category_rank_comparison(
    comp_df: pd.DataFrame,
    cat_col: str = "중분류",
) -> dict[str, pd.DataFrame]:
    """
    3모델 카테고리 순위 비교 테이블 생성.

    Args:
        comp_df : run_three_model_comparison() 결과 DataFrame
        cat_col : 카테고리 컬럼명 ("대분류" 또는 "중분류")

    Returns:
        {
          "custom"  : Custom PFS 카테고리 순위표,
          "academic": Academic PFS 카테고리 순위표,
          "nutri"   : Nutri-Score 카테고리 순위표,
          "combined": 3모델 순위 통합 비교표 (순위 차이 컬럼 포함),
        }
    """
    if cat_col not in comp_df.columns:
        cat_col = "대분류" if "대분류" in comp_df.columns else comp_df.columns[0]

    def _rank_table(score_col: str, label: str, ascending: bool = False) -> pd.DataFrame:
        """카테고리 평균 → 내림차순(혹은 오름차순) 정렬 → 순위 부여"""
        agg = (
            comp_df.groupby(cat_col)[score_col]
            .agg(평균="mean", 식품수="count")
            .round(4)
            .reset_index()
            .sort_values("평균", ascending=ascending)
            .reset_index(drop=True)
        )
        agg.insert(0, "순위", range(1, len(agg) + 1))
        agg.rename(columns={"평균": f"평균({label})"}, inplace=True)
        return agg

    # Nutri-Score: 원점수가 낮을수록 좋음 → 오름차순 = 1위가 가장 좋음
    custom_tbl   = _rank_table("custom_pfs",   "Custom PFS",   ascending=False)
    academic_tbl = _rank_table("academic_pfs", "Academic PFS", ascending=False)
    nutri_tbl    = _rank_table("nutriscore",   "Nutri-Score",  ascending=True)

    # ── 통합 비교표 ─────────────────────────────────────────────────────────
    combined = custom_tbl[[cat_col, "순위", "평균(Custom PFS)", "식품수"]].copy()
    combined.rename(columns={"순위": "순위(Custom)"}, inplace=True)

    acad_merge = academic_tbl[[cat_col, "순위", "평균(Academic PFS)"]].rename(
        columns={"순위": "순위(Academic)"}
    )
    nutri_merge = nutri_tbl[[cat_col, "순위", "평균(Nutri-Score)"]].rename(
        columns={"순위": "순위(Nutri)"}
    )

    combined = combined.merge(acad_merge, on=cat_col, how="outer")
    combined = combined.merge(nutri_merge, on=cat_col, how="outer")

    # 순위 차이: Custom - Academic (절댓값 클수록 불일치)
    combined["순위차(C-A)"] = (
        combined["순위(Custom)"] - combined["순위(Academic)"]
    ).round(0).astype("Int64")

    combined = combined.sort_values("순위(Custom)").reset_index(drop=True)

    return {
        "custom":   custom_tbl,
        "academic": academic_tbl,
        "nutri":    nutri_tbl,
        "combined": combined,
    }
