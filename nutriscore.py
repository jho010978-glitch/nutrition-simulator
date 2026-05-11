"""
Nutri-Score 알고리즘 (2022 식품 + 2023 음료 업데이트)
출처: Nutri-Score 2022 Main Algorithm Report + Beverages Update (Jan 2023)

[구성]
  - 일반 식품: N점수(4항목) - P점수(3항목)  → 등급 A~E
  - 음료:     N점수(4항목) - P점수(1항목)  → 등급 A~E (별도 기준)
  - 100점 정규화: nutriscore_to_100()

[주의]
  - 과일/채소 비율 데이터 없는 경우 0% 처리 (보수적 접근)
  - 식이섬유/트랜스지방 데이터 없는 경우 0 처리
  - 나트륨 입력 단위: mg
  - 에너지 입력 단위: kcal
"""

from dataclasses import dataclass, field
from models import FoodItem


# ══════════════════════════════════════════════════════════════════════════════
# 점수 조회 테이블 (상한 이하 → 해당 점수)
# ══════════════════════════════════════════════════════════════════════════════

def _lookup(value: float, table: list[tuple[float, int]]) -> int:
    """
    순차 조회: value ≤ upper_bound 인 첫 항목의 점수 반환.
    table 마지막 항목은 float('inf')로 catch-all.
    """
    for upper, score in table:
        if value <= upper:
            return score
    return table[-1][1]


# ── 일반 식품 감점 테이블 ─────────────────────────────────────────────────

_FOOD_ENERGY = [      # kcal/100g
    (335, 0), (670, 1), (1005, 2), (1340, 3), (1675, 4),
    (2010, 5), (2345, 6), (2680, 7), (3015, 8), (3350, 9),
    (float("inf"), 10),
]

_FOOD_SAT_FAT = [     # g/100g
    (1.0, 0), (2.0, 1), (3.0, 2), (4.0, 3), (5.0, 4),
    (6.0, 5), (7.0, 6), (8.0, 7), (9.0, 8), (10.0, 9),
    (float("inf"), 10),
]

_FOOD_SUGAR = [       # g/100g
    (4.5, 0), (9.0, 1), (13.5, 2), (18.0, 3), (22.5, 4),
    (27.0, 5), (31.0, 6), (36.0, 7), (40.0, 8), (45.0, 9),
    (float("inf"), 10),
]

_FOOD_SODIUM = [      # mg/100g
    (90, 0), (180, 1), (270, 2), (360, 3), (450, 4),
    (540, 5), (630, 6), (720, 7), (810, 8), (900, 9),
    (float("inf"), 10),
]

# ── 일반 식품 가점 테이블 ─────────────────────────────────────────────────

_FOOD_FRUIT_VEG = [   # % (0~100)
    (40.0, 0), (60.0, 1), (80.0, 2),
    (float("inf"), 5),   # >80% → 5점 (3,4 없음)
]

_FOOD_FIBER = [       # g/100g
    (0.9, 0), (1.9, 1), (2.9, 2), (3.9, 3), (4.9, 4),
    (float("inf"), 5),
]

_FOOD_PROTEIN = [     # g/100g
    (1.6, 0), (3.2, 1), (4.8, 2), (6.4, 3), (8.0, 4),
    (float("inf"), 5),
]

# ── 음료 감점 테이블 (per 100ml) ──────────────────────────────────────────

_BEV_ENERGY = [       # kcal/100ml
    (30, 0), (60, 1), (90, 2), (120, 3), (150, 4),
    (180, 5), (210, 6), (240, 7), (270, 8), (300, 9),
    (float("inf"), 10),
]

_BEV_SUGAR = [        # g/100ml
    (1.5, 0), (3.0, 1), (4.5, 2), (6.0, 3), (7.5, 4),
    (9.0, 5), (10.5, 6), (12.0, 7), (13.5, 8), (15.0, 9),
    (float("inf"), 10),
]

_BEV_SAT_FAT = _FOOD_SAT_FAT  # 음료 포화지방: 일반 식품과 동일 기준 적용
_BEV_SODIUM  = _FOOD_SODIUM   # 음료 나트륨:   일반 식품과 동일 기준 적용

# ── 음료 가점 테이블: 과일/채소 비율 (0~10점) ────────────────────────────

_BEV_FRUIT_VEG = [    # %
    (40.0,  0), (60.0,  4), (80.0,  6), (90.0,  8),
    (float("inf"), 10),
]

# ── 등급 기준 ─────────────────────────────────────────────────────────────

_FOOD_GRADE = [(-1, "A"), (2, "B"), (10, "C"), (18, "D"), (float("inf"), "E")]
_BEV_GRADE  = [(2, "A"),  (6, "B"), (10, "C"), (14, "D"), (float("inf"), "E")]

# 등급별 색상 (HEX)
GRADE_COLOR = {
    "A": "#1e8449",
    "B": "#2ecc71",
    "C": "#f4d03f",
    "D": "#e67e22",
    "E": "#c0392b",
}


# ══════════════════════════════════════════════════════════════════════════════
# 결과 데이터 클래스
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class NutriScoreResult:
    food_name:    str
    category:     str
    is_beverage:  bool

    # 감점 세부
    n_energy:     int = 0
    n_sat_fat:    int = 0
    n_sugar:      int = 0
    n_sodium:     int = 0
    n_total:      int = 0

    # 가점 세부
    p_fruit_veg:  int = 0
    p_fiber:      int = 0
    p_protein:    int = 0
    p_total:      int = 0

    # 최종
    raw_score:    int   = 0   # N합 - P합
    grade:        str   = "E"
    score_100:    float = 0.0  # 정규화 점수 [0, 100]
    protein_excluded: bool = False  # 특별 규칙으로 단백질 제외 여부


# ══════════════════════════════════════════════════════════════════════════════
# 100점 정규화
# ══════════════════════════════════════════════════════════════════════════════

def nutriscore_to_100(raw_score: int, is_beverage: bool = False) -> float:
    """
    Nutri-Score 원점수를 0~100점으로 정규화.
    점수가 낮을수록(좋을수록) 100점에 가까워짐.

    일반 식품: 이론 범위 [-15, 40]  → Score_100 = (40 - raw) / 55 × 100
    음료:      이론 범위 [-10, 40]  → Score_100 = (40 - raw) / 50 × 100
    """
    if is_beverage:
        return round(max(0.0, min(100.0, (40 - raw_score) / 50 * 100)), 2)
    else:
        return round(max(0.0, min(100.0, (40 - raw_score) / 55 * 100)), 2)


# ══════════════════════════════════════════════════════════════════════════════
# 메인 함수
# ══════════════════════════════════════════════════════════════════════════════

def calculate_nutriscore(
    food: FoodItem,
    is_beverage: bool = False,
    fruit_veg_pct: float = 0.0,
    is_cheese: bool = False,
    is_water: bool = False,
) -> NutriScoreResult:
    """
    Nutri-Score 산출 (2022 식품 + 2023 음료).

    Args:
        food          : FoodItem (100g/100ml 기준 — serving_size_g=100 권장)
        is_beverage   : True이면 음료 알고리즘 적용
        fruit_veg_pct : 과일·채소·견과류·콩류 비율 (0~100%). 없으면 0 처리
        is_cheese     : True이면 N점수 ≥ 11에서도 단백질 항상 포함 (치즈 예외)
        is_water      : True이면 자동 A등급 (물 예외)
    """
    f = food.to_per_100g()

    result = NutriScoreResult(
        food_name=food.name,
        category=food.category,
        is_beverage=is_beverage,
    )

    # ── 물 예외 처리 ───────────────────────────────────────────────────────
    if is_water:
        result.grade    = "A"
        result.raw_score = 0
        result.score_100 = 0.0  # 정규화 제거 — 원점수 0 (물: 최고등급)
        return result

    if is_beverage:
        return _calc_beverage(f, fruit_veg_pct, result)
    else:
        return _calc_food(f, fruit_veg_pct, is_cheese, result)


def _calc_food(
    f: FoodItem,
    fruit_veg_pct: float,
    is_cheese: bool,
    result: NutriScoreResult,
) -> NutriScoreResult:
    """일반 식품 Nutri-Score 계산."""

    # ── 감점 ──────────────────────────────────────────────────────────────
    result.n_energy  = _lookup(f.calories_kcal,  _FOOD_ENERGY)
    result.n_sat_fat = _lookup(f.saturated_fat_g, _FOOD_SAT_FAT)
    result.n_sugar   = _lookup(f.sugar_g,         _FOOD_SUGAR)
    result.n_sodium  = _lookup(f.sodium_mg,        _FOOD_SODIUM)
    result.n_total   = result.n_energy + result.n_sat_fat + result.n_sugar + result.n_sodium

    # ── 가점 ──────────────────────────────────────────────────────────────
    result.p_fruit_veg = _lookup(fruit_veg_pct,       _FOOD_FRUIT_VEG)
    result.p_fiber     = _lookup(f.dietary_fiber_g,   _FOOD_FIBER)

    protein_pts        = _lookup(f.protein_g,         _FOOD_PROTEIN)

    # ── 단백질 특별 규칙 ──────────────────────────────────────────────────
    # N점수 ≥ 11이고 과일/채소 점수 < 5점이면 단백질 제외 (치즈 제외)
    if result.n_total >= 11 and result.p_fruit_veg < 5 and not is_cheese:
        result.p_protein = 0
        result.protein_excluded = True
    else:
        result.p_protein = protein_pts

    result.p_total = result.p_fruit_veg + result.p_fiber + result.p_protein

    # ── 최종 점수·등급 ────────────────────────────────────────────────────
    result.raw_score = result.n_total - result.p_total
    result.grade     = _grade(result.raw_score, _FOOD_GRADE)
    result.score_100 = float(result.raw_score)  # 정규화 제거 — 원점수 그대로
    return result


def _calc_beverage(
    f: FoodItem,
    fruit_veg_pct: float,
    result: NutriScoreResult,
) -> NutriScoreResult:
    """음료 Nutri-Score 계산 (2023 업데이트)."""

    # ── 감점 ──────────────────────────────────────────────────────────────
    result.n_energy  = _lookup(f.calories_kcal,  _BEV_ENERGY)
    result.n_sat_fat = _lookup(f.saturated_fat_g, _BEV_SAT_FAT)
    result.n_sugar   = _lookup(f.sugar_g,         _BEV_SUGAR)
    result.n_sodium  = _lookup(f.sodium_mg,        _BEV_SODIUM)
    result.n_total   = result.n_energy + result.n_sat_fat + result.n_sugar + result.n_sodium

    # ── 가점: 과일/채소 비율만 (음료는 식이섬유·단백질 없음) ──────────────
    result.p_fruit_veg = _lookup(fruit_veg_pct, _BEV_FRUIT_VEG)
    result.p_fiber     = 0
    result.p_protein   = 0
    result.p_total     = result.p_fruit_veg

    # ── 최종 점수·등급 ────────────────────────────────────────────────────
    result.raw_score = result.n_total - result.p_total
    result.grade     = _grade(result.raw_score, _BEV_GRADE)
    result.score_100 = float(result.raw_score)  # 정규화 제거 — 원점수 그대로
    return result


def _grade(raw_score: int, table: list[tuple[float, str]]) -> str:
    for upper, grade in table:
        if raw_score <= upper:
            return grade
    return table[-1][1]


# ══════════════════════════════════════════════════════════════════════════════
# 일괄 처리
# ══════════════════════════════════════════════════════════════════════════════

def calculate_nutriscore_batch(
    foods: list[FoodItem],
    is_beverage: bool = False,
    fruit_veg_pct: float = 0.0,
) -> list[NutriScoreResult]:
    """여러 식품 Nutri-Score 일괄 산출 후 score_100 내림차순 정렬."""
    results = [
        calculate_nutriscore(f, is_beverage=is_beverage, fruit_veg_pct=fruit_veg_pct)
        for f in foods
    ]
    return sorted(results, key=lambda r: r.score_100, reverse=True)
