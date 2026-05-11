"""
영양 점수 시뮬레이터 - 테스트 실행

실행 방법:
    cd C:/Users/jho97/nutrition_simulator
    python main.py
"""

from kdri_2025 import DEFAULT_EER, DEFAULT_MEAL_FACTOR, compute_reference_values
from database import get_all_foods, get_foods_by_category, list_categories
from simulator import calculate_score, calculate_scores_batch


# ── 유틸 ─────────────────────────────────────────────────────────────────────

def section(title: str) -> None:
    print(f"\n{'#'*62}")
    print(f"#  {title}")
    print(f"{'#'*62}")


# ── 테스트 0: 기준값 확인 ─────────────────────────────────────────────────────

def test_reference_values() -> None:
    section("기준값 확인  (EER=2000 kcal/day, meal_factor=0.2)")
    refs = compute_reference_values()
    meal_energy = DEFAULT_EER * DEFAULT_MEAL_FACTOR
    print(f"  1식사 에너지 : {meal_energy:.0f} kcal\n")

    labels = {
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
    print(f"  {'영양소':<16} {'유형':<8} {'Nmin':>10} {'Nmax':>10}")
    print(f"  {'─'*48}")
    for key, ref in refs.items():
        nmin = f"{ref['nmin']:.2f}" if ref["nmin"] is not None else "-"
        nmax = f"{ref['nmax']:.2f}" if ref["nmax"] is not None else "-"
        print(f"  {labels[key]:<16} {ref['type']:<8} {nmin:>10} {nmax:>10}")


# ── 테스트 1: 개별 식품 상세 ─────────────────────────────────────────────────

def test_individual_scores() -> None:
    section("테스트 1 : 개별 식품 영양점수 상세 (100g 기준 채점)")
    targets = [
        "닭가슴살(구운)",
        "흰쌀밥",
        "라면(조리후)",
        "브로콜리(생)",
        "감자칩",
    ]
    food_dict = {f.name: f for f in get_all_foods()}
    for name in targets:
        food = food_dict.get(name)
        if food is None:
            print(f"  [WARNING] {name} 데이터 없음")
            continue
        result = calculate_score(food)
        print(result.summary())


# ── 테스트 2: 전체 식품 랭킹 ─────────────────────────────────────────────────

def test_full_ranking() -> None:
    section("테스트 2 : 전체 식품 영양점수 랭킹 (PFS_100 내림차순)")
    results = calculate_scores_batch(get_all_foods())

    print(f"  {'순위':>3}  {'식품명':<20} {'카테고리':<12} {'PFS':>7} {'PFS_100':>9}  bar")
    print(f"  {'─'*64}")
    for rank, r in enumerate(results, 1):
        bar = "#" * int(r.pfs_100 / 5)
        print(f"  {rank:>3}  {r.food_name:<20} {r.category:<12} {r.pfs:>7.4f} {r.pfs_100:>8.1f}  {bar}")


# ── 테스트 3: 카테고리별 평균 ─────────────────────────────────────────────────

def test_category_avg() -> None:
    section("테스트 3 : 카테고리별 평균 영양점수")
    for cat in list_categories():
        foods = get_foods_by_category(cat)
        results = calculate_scores_batch(foods)
        avg = sum(r.pfs_100 for r in results) / len(results)
        best = results[0]
        worst = results[-1]
        print(
            f"  {cat:<12}  평균 {avg:5.1f}점  |"
            f"  최고: {best.food_name}({best.pfs_100:.1f})"
            f"  최저: {worst.food_name}({worst.pfs_100:.1f})"
        )


# ── 엔트리포인트 ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "="*62)
    print("   영양 점수 시뮬레이터 (Nutrition Score Simulator) v0.1")
    print("   EER 고정값 테스트 버전  |  KDRI 2025 기준")
    print("="*62)

    test_reference_values()
    test_individual_scores()
    test_full_ranking()
    test_category_avg()

    print("\n[완료] 모든 테스트 출력 완료\n")
