"""
영양 점수 시뮬레이터 - 데이터 모델 모듈
"""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class FoodItem:
    """
    식품 영양성분 데이터 (1회 섭취량 기준 입력).

    serving_size_g : 실제 1회 섭취량(g) — Step 1 표준화 기준
    모든 영양소 값은 serving_size_g 기준으로 입력하고,
    to_per_100g() 호출 시 100g 단위로 자동 변환됩니다.
    """
    name: str              # 식품명
    category: str          # 카테고리 (예: "곡류", "채소류")
    serving_size_g: float  # 1회 섭취량 (g)

    # ── 에너지 ───────────────────────────────────────
    calories_kcal: float   # 열량 (kcal)

    # ── 영양소 (1회 섭취량 기준 입력) ────────────────
    carb_g: float          # 탄수화물 (g)
    protein_g: float       # 단백질 (g)
    fat_g: float           # 지방 (g)
    dietary_fiber_g: float # 식이섬유 (g)
    sugar_g: float         # 당류 (g)
    saturated_fat_g: float # 포화지방 (g)
    trans_fat_g: float     # 트랜스지방 (g)
    sodium_mg: float       # 나트륨 (mg)
    cholesterol_mg: float  # 콜레스테롤 (mg)

    def to_per_100g(self) -> "FoodItem":
        """
        Step 1: 1회 섭취량 기준 영양소를 100g 단위로 변환한 새 FoodItem 반환.
        """
        if self.serving_size_g == 0:
            raise ValueError(f"[{self.name}] serving_size_g는 0이 될 수 없습니다.")

        ratio = 100.0 / self.serving_size_g
        return FoodItem(
            name=self.name,
            category=self.category,
            serving_size_g=100.0,
            calories_kcal=round(self.calories_kcal * ratio, 2),
            carb_g=round(self.carb_g * ratio, 2),
            protein_g=round(self.protein_g * ratio, 2),
            fat_g=round(self.fat_g * ratio, 2),
            dietary_fiber_g=round(self.dietary_fiber_g * ratio, 2),
            sugar_g=round(self.sugar_g * ratio, 2),
            saturated_fat_g=round(self.saturated_fat_g * ratio, 2),
            trans_fat_g=round(self.trans_fat_g * ratio, 2),
            sodium_mg=round(self.sodium_mg * ratio, 2),
            cholesterol_mg=round(self.cholesterol_mg * ratio, 2),
        )


@dataclass
class NutrientScore:
    """개별 영양소 점수 정보"""
    nutrient: str              # 영양소명
    nutrient_type: str         # type1 / type2 / type4
    nx: float                  # 실제 섭취량 (100g 기준)
    nmin: Optional[float]      # 최소 기준값
    nmax: Optional[float]      # 최대 기준값
    score: float               # 0.0 ~ 1.0


@dataclass
class ScoreResult:
    """식품 영양점수 산출 결과"""
    food_name: str
    category: str
    eer: float
    meal_factor: float

    nutrient_scores: list = field(default_factory=list)  # List[NutrientScore]

    pfs: float = 0.0      # 원점수 (0 ~ 9)
    pfs_100: float = 0.0  # 100점 환산 점수

    def summary(self) -> str:
        """결과 요약 문자열 반환"""
        lines = [
            f"\n{'='*58}",
            f"  식품명    : {self.food_name}  [{self.category}]",
            f"  EER       : {self.eer:.0f} kcal/day  |  meal_factor : {self.meal_factor}",
            f"{'─'*58}",
            f"  {'영양소':<14} {'기준(Nmin ~ Nmax)':<24} {'100g기준':>9} {'점수':>7}",
            f"{'─'*58}",
        ]
        for ns in self.nutrient_scores:
            nmin_str = f"{ns.nmin:.2f}" if ns.nmin is not None else "    -"
            nmax_str = f"{ns.nmax:.2f}" if ns.nmax is not None else "    -"
            ref_str = f"{nmin_str} ~ {nmax_str}"
            lines.append(
                f"  {ns.nutrient:<14} {ref_str:<24} {ns.nx:>9.2f} {ns.score:>7.3f}"
            )
        lines += [
            f"{'─'*58}",
            f"  PFS  (합산) : {self.pfs:.4f} / 9",
            f"  PFS_100     : \033[1m{self.pfs_100:.1f} / 100\033[0m",
            f"{'='*58}",
        ]
        return "\n".join(lines)
