"""
2025 한국인 영양소 섭취기준 (KDRI 2025)
Korean Dietary Reference Intakes 2025

⚠️  현재 수치는 2020 KDRI 기반. 2025 KDRI 공식 발표 후 반드시 업데이트.
    업데이트 출처: https://www.kns.or.kr

[모듈 구성]
  1. EER 계산 계수 및 compute_eer()
  2. 영양소 기준값 상수
  3. compute_reference_values()
"""

# ──────────────────────────────────────────
# 1. EER 계산 계수 (성인 기준, KDRI 2020 → 2025 예정)
# ──────────────────────────────────────────

# EER = α + β×나이 + PA×(γ×체중 + δ×신장)
EER_COEFF = {
    "male":   {"alpha": 662.0, "beta": -9.53, "gamma": 15.91, "delta": 539.6},
    "female": {"alpha": 354.0, "beta": -6.91, "gamma":  9.36, "delta": 726.0},
}

# 신체활동계수 (PA)
PA_COEFF = {
    "male": {
        "sedentary":  1.00,
        "low_active": 1.11,
        "active":     1.25,
        "very_active":1.48,
    },
    "female": {
        "sedentary":  1.00,
        "low_active": 1.12,
        "active":     1.27,
        "very_active":1.45,
    },
}


def compute_eer(
    age: float,
    weight_kg: float,
    height_m: float,
    sex: str = "male",
    activity: str = "active",
) -> float:
    """
    한국 성인 EER 계산 (KDRI 2020/2025 공식).

    Args:
        age        : 나이 (세)
        weight_kg  : 체중 (kg)
        height_m   : 신장 (m)
        sex        : "male" | "female"
        activity   : "sedentary" | "low_active" | "active" | "very_active"

    Returns:
        EER (kcal/day)
    """
    c = EER_COEFF[sex]
    pa = PA_COEFF[sex][activity]
    return c["alpha"] + c["beta"] * age + pa * (c["gamma"] * weight_kg + c["delta"] * height_m)


# ──────────────────────────────────────────
# 2. 기본 시뮬레이션 파라미터
# ──────────────────────────────────────────

DEFAULT_EER: float = 2300.0        # kcal/day (KDRI 2025, 30대 남성 기준)
DEFAULT_MEAL_FACTOR: float = 1 / 3  # 3끼 기준 meal_ratio = 0.333

# 식사 유형별 배분 계수
MEAL_FACTORS = {
    "식사":  0.3,   # 1일 3끼 중 1끼
    "간식":  0.1,   # 1일 간식 2회 기준
}

# ──────────────────────────────────────────
# 3. 다량 영양소 AMDR (에너지 비율)
# ──────────────────────────────────────────

CARB_RATIO_MIN: float = 0.55    # 55%
CARB_RATIO_MAX: float = 0.65    # 65%

PROTEIN_RATIO_MIN: float = 0.07  # 7%
PROTEIN_RATIO_MAX: float = 0.20  # 20%

FAT_RATIO_MIN: float = 0.15    # 15%
FAT_RATIO_MAX: float = 0.30    # 30%

# ──────────────────────────────────────────
# 4. 절대량 상한/충분 기준 (1일, KDRI 2020/2025)
# ──────────────────────────────────────────

FIBER_DAILY_MIN: float = 30.0          # g/day  (AI 기반)
SUGAR_DAILY_MAX: float = 100.0         # g/day  (CDRR: EER×10%÷4)
SAT_FAT_DAILY_MAX: float = 15.56       # g/day  (CDRR: EER×7%÷9)
TRANS_FAT_DAILY_MAX: float = 2.2       # g/day  (CDRR: EER×1%÷9)
SODIUM_DAILY_MAX: float = 2300.0       # mg/day (CDRR)
CHOLESTEROL_DAILY_MAX: float = 300.0   # mg/day (CDRR)

# ──────────────────────────────────────────
# 5. 칼로리 환산 상수 (kcal/g)
# ──────────────────────────────────────────

KCAL_PER_G_CARB: float = 4.0
KCAL_PER_G_PROTEIN: float = 4.0
KCAL_PER_G_FAT: float = 9.0

# ──────────────────────────────────────────
# 6. 점수 산출 상수
# ──────────────────────────────────────────

TOTAL_NUTRIENTS: int = 9  # PFS 최대값 (영양소 9개)


# ──────────────────────────────────────────
# 7. 기준값 계산 함수
# ──────────────────────────────────────────

def compute_reference_values(
    eer: float = DEFAULT_EER,
    meal_factor: float = DEFAULT_MEAL_FACTOR,
) -> dict:
    """
    EER과 meal_factor를 받아 1식사 기준 영양소별 Nmin/Nmax를 계산하여 반환.

    Returns:
        dict: 영양소명 → {'type': str, 'nmin': float|None, 'nmax': float|None}
    """
    meal_energy = eer * meal_factor  # kcal/meal

    return {
        # Type 1 - 범위형 (AMDR 기반)
        "carb": {
            "type": "type1",
            "nmin": CARB_RATIO_MIN * meal_energy / KCAL_PER_G_CARB,
            "nmax": CARB_RATIO_MAX * meal_energy / KCAL_PER_G_CARB,
        },
        "protein": {
            "type": "type1",
            "nmin": PROTEIN_RATIO_MIN * meal_energy / KCAL_PER_G_PROTEIN,
            "nmax": PROTEIN_RATIO_MAX * meal_energy / KCAL_PER_G_PROTEIN,
        },
        "fat": {
            "type": "type1",
            "nmin": FAT_RATIO_MIN * meal_energy / KCAL_PER_G_FAT,
            "nmax": FAT_RATIO_MAX * meal_energy / KCAL_PER_G_FAT,
        },
        # Type 2 - 충분섭취형 (AI 기반)
        "dietary_fiber": {
            "type": "type2",
            "nmin": FIBER_DAILY_MIN * meal_factor,
            "nmax": None,
        },
        # Type 4 - 제한형 (CDRR 기반)
        "sugar": {
            "type": "type4",
            "nmin": None,
            "nmax": SUGAR_DAILY_MAX * meal_factor,
        },
        "saturated_fat": {
            "type": "type4",
            "nmin": None,
            "nmax": SAT_FAT_DAILY_MAX * meal_factor,
        },
        "trans_fat": {
            "type": "type4",
            "nmin": None,
            "nmax": TRANS_FAT_DAILY_MAX * meal_factor,
        },
        "sodium": {
            "type": "type4",
            "nmin": None,
            "nmax": SODIUM_DAILY_MAX * meal_factor,
        },
        "cholesterol": {
            "type": "type4",
            "nmin": None,
            "nmax": CHOLESTEROL_DAILY_MAX * meal_factor,
        },
    }
