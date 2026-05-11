# Academic PFS (Personalized Food Score) 알고리즘
## 출처: Hwang et al. (2025), Journal of Food Composition and Analysis 137, 106907

---

## 개요
PFS는 개인의 EER(추정에너지필요량)과 국가별 영양 기준을 반영한 동적 영양 프로파일링 시스템.
기존 NPS(2000kcal 고정)와 달리 개인 특성(나이, 성별, 체중, 키, 활동량)을 반영.

---

## Step 1: 식품 분류
- Main dishes (식사): 1회 제공량 기준
- Snacks (간식): 1회 제공량 기준
- Beverages (음료): 1회 제공량 기준
- 영양기준 배분: 식사 × 0.3, 간식/음료 × 0.1

---

## Step 2: EER 계산 (한국 기준)

### 수식
```
EER (kcal/day) = α + β×age + PA×[γ×weight(kg) + δ×height(m)] + ε
```

### 계수 (2020 한국인 영양소 섭취기준 기반)
| 변수 | 남성 | 여성 |
|------|------|------|
| α (상수) | 662.0 | 354.0 |
| β (나이 계수) | -9.53 | -6.91 |
| γ (체중 계수) | 15.91 | 9.36 |
| δ (신장 계수) | 539.6 | 726.0 |
| ε (추가 필요량) | 0 | 0 |

### PA (신체활동 수준)
| 활동 수준 | 남성 | 여성 |
|-----------|------|------|
| Sedentary (비활동적) | 1.00 | 1.00 |
| Low active (저활동) | 1.11 | 1.12 |
| Active (활동적) | 1.25 | 1.27 |
| Very active (매우 활동적) | 1.48 | 1.45 |

---

## Step 3: 영양소 기준값 (Nmin, Nmax) - 한국 기준

### 다량 영양소 (AMDR 기반)
| 영양소 | Nmin | Nmax |
|--------|------|------|
| 탄수화물 | EER × 55% / 4 (g) | EER × 65% / 4 (g) |
| 단백질 | EER × 7% / 4 (g) | EER × 20% / 4 (g) |
| 지방 | EER × 15% / 9 (g) | EER × 30% / 9 (g) |

### 기타 영양소 (CDRR/AI 기반)
| 영양소 | Nmin | Nmax |
|--------|------|------|
| 식이섬유 | EER × 12 / 1000 (g) | - |
| 콜레스테롤 | - | 300 mg |
| 포화지방 | - | EER × 7% / 9 (g) |
| 트랜스지방 | - | EER × 1% / 9 (g) |
| 당류 | - | EER × 10% / 4 (g) |
| 나트륨 | - | 2300 mg |

> 식사(meal): 위 값 × 0.3 적용
> 간식/음료(snack/beverage): 위 값 × 0.1 적용

---

## Step 4: 영양소 점수 계산 수식 (핵심)

### Eq.1 - Type 1: Range (범위형) → 탄수화물, 단백질, 지방
권장 범위가 있는 영양소 (AMDR)
```
        1 - ((Nx - Nmin) / Nmin)²    if Nx < Nmin
Score = 1                             if Nmin ≤ Nx ≤ Nmax
        1 - ((Nx - Nmax) / Nmin)²    if Nx > Nmax
```
- 범위 내: 최고점 1
- 범위 밖: 거리에 비례하여 감소 (이차함수)

### Eq.2 - Type 2: Adequacy (충분성형) → 식이섬유
충분할수록 좋지만 과잉도 문제 있는 영양소
```
        1 - ((Nx - Nmin) / Nmin)²    if Nx < Nmin
Score = 1                             if Nmin ≤ Nx
```
- Nmin 이상이면 최고점 1
- Nmin 미만이면 이차함수로 감소

### Eq.3 - Type 3: Negative Quadratic → 콜레스테롤
추가 섭취 불필요하나 논쟁 여지 있는 영양소
```
        -1 + ((Nx - Nmax) / Nmax)²   if Nx < Nmax
Score = -1                            if Nmax ≤ Nx
```
- 최솟값 -1 (최악)
- Nmax 미만이면 점수 상승 (이차함수)

### Eq.4 - Type 4: Linear Restriction (선형 제한형) → 포화지방, 트랜스지방, 당류, 나트륨
추가 섭취가 명백히 해로운 영양소
```
Score = -(1 / Nmax) × Nx
```
- 0에 가까울수록 좋음
- Nmax에서 -1
- 선형 감소

---

## Step 5: 최종 PFS 계산
```
PFS = Σ(모든 영양소 점수)   # 논문 원본 방식
```
> ⚠️ 주의: 논문의 Academic PFS는 합산(sum) 방식
> 사용자의 Custom PFS는 평균 후 100점 환산 방식 → 비교 시 정규화 필요

---

## 한국 식품 평가 대상 영양소 9가지
1. 탄수화물 → Eq.1 (Range)
2. 단백질 → Eq.1 (Range)
3. 지방 → Eq.1 (Range)
4. 식이섬유 → Eq.2 (Adequacy)
5. 콜레스테롤 → Eq.3 (Negative Quadratic)
6. 포화지방 → Eq.4 (Linear Restriction)
7. 트랜스지방 → Eq.4 (Linear Restriction)
8. 당류 → Eq.4 (Linear Restriction)
9. 나트륨 → Eq.4 (Linear Restriction)

---

## 3모델 비교를 위한 100점 정규화 방법

### Academic PFS 정규화
- 이론적 최솟값: 9개 영양소 × (-1) = -9
- 이론적 최댓값: 9개 영양소 × 1 = 9
- 정규화: PFS_100 = ((PFS - (-9)) / (9 - (-9))) × 100

### Custom PFS (사용자 버전)
- 이미 100점 스케일: (평균 영양소 점수 / 9) × 100
- 단, 영양소 점수 범위가 다를 경우 별도 정규화 필요
