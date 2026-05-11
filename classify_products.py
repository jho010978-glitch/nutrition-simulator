"""
가공식품 DB 분류 스크립트
=========================
- 입력: total_products (1).xlsx (9,261개 제품)
- 출력: total_products_classified.xlsx (대분류, 중분류 열 추가)
- 모델: claude-haiku-4-5-20251001 (비용 절감)
- 배치: 50개씩
"""

import os
import sys
import json
import time
import pandas as pd
import anthropic

# Windows 콘솔 UTF-8 출력 설정
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# ─────────────────────────────────────────────
# 설정
# ─────────────────────────────────────────────

API_KEY    = os.environ.get("ANTHROPIC_API_KEY", "")
MODEL      = "claude-haiku-4-5-20251001"
BATCH_SIZE = 50

INPUT_PATH  = r"C:\Users\jho97\OneDrive\바탕 화면\사업\플랫폼\가공식품 DB 분류\total_products_fixed.xlsx"
OUTPUT_PATH = r"C:\Users\jho97\OneDrive\바탕 화면\사업\플랫폼\가공식품 DB 분류\total_products_fixed.xlsx"
RESUME_MODE = True  # 미분류 항목만 재처리

# ─────────────────────────────────────────────
# 분류 체계
# ─────────────────────────────────────────────

TAXONOMY = """
대분류 / 중분류:
스낵, 빵, 디저트 / 단백질바 / 영양바
스낵, 빵, 디저트 / 빵류
스낵, 빵, 디저트 / 일반 스낵 / 디저트
스낵, 빵, 디저트 / 푸드 업사이클링 / 대체 원료 스낵
곡류, 시리얼 / 시리얼 / 그래놀라 / 오트밀
곡류, 시리얼 / 가공밥 / 즉석밥 (백미/잡곡/현미)
면류 / 저칼로리 / 단백질 면 (곤약/두부면 등)
면류 / 일반 건면
면류 / 유탕면 (일반 라면)
음료류 / RTD 단백질 음료
음료류 / 제로 / 저칼로리 음료
음료류 / 과채주스 / 스무디
음료류 / 두유
음료류 / 일반 가당 음료
쉐이크, 프로틴 / 체중조절용 조제식품 (분말 쉐이크 등)
닭고기 / 닭가슴살 원물 (스팀/훈제 등)
닭고기 / 소스 닭가슴살
닭고기 / 닭가슴살 가공품 (소시지/스테이크 등)
돼지, 소, 오리고기 / 원물
돼지, 소, 오리고기 / 양념육
돼지, 소, 오리고기 / 일반 육가공품 (베이컨/비엔나 등)
수산물 / 생선 원물 / 훈제 (연어, 참치 등)
수산물 / 어패류 가공품 (어묵, 맛살 등)
유제품 / 그릭 / 무가당 요거트
유제품 / 치즈류
유제품 / 우유
밥 / 식사류 / 볶음밥 / 주먹밥 / 컵밥
밥 / 식사류 / 김밥 / 삼각김밥류
밥 / 식사류 / 다이어트 / 건강 도시락 (HMR)
밥 / 식사류 / 신선 샐러드 / 포케
밥 / 식사류 / 일반 밀키트 / 레토르트
대체식품 및 식물성 단백질 / 식물성 대체육 (콩고기 등)
대체식품 및 식물성 단백질 / 대체 면류 (두부면 등)
견과류 / 견과류 원물 (아몬드, 호두 등)
견과류 / 스프레드 / 버터류 (100% 피넛버터 등)
유지류·소스 / 식물성 유지류 (올리브오일 등)
유지류·소스 / 저당 / 저칼로리 소스
유지류·소스 / 일반 드레싱 / 양념류
""".strip()

SYSTEM_PROMPT = f"""당신은 한국 가공식품 분류 전문가입니다.
아래 분류 체계만 사용하여 제품명과 브랜드를 보고 대분류/중분류를 결정하세요.

[분류 체계]
{TAXONOMY}

[규칙]
1. 반드시 위 분류 체계에 있는 값만 사용하세요.
2. 분류가 불가능한 경우 대분류="미분류", 중분류="미분류"로 표시하세요.
3. 결과는 반드시 JSON 배열로만 응답하고 다른 텍스트는 포함하지 마세요.
4. 입력된 순서와 동일한 순서로 결과를 반환하세요."""

USER_TEMPLATE = """아래 {n}개 제품을 분류해주세요.
각 항목의 index는 고유 번호입니다. 동일한 순서로 JSON 배열을 반환하세요.

형식:
[
  {{"index": 0, "대분류": "...", "중분류": "..."}},
  ...
]

제품 목록:
{items}"""


# ─────────────────────────────────────────────
# 배치 분류 함수
# ─────────────────────────────────────────────

def classify_batch(client: anthropic.Anthropic, batch: list[dict]) -> list[dict]:
    """
    50개 이하의 제품 목록을 분류하여 [{index, 대분류, 중분류}, ...] 반환.
    실패 시 모두 미분류로 채워 반환.
    """
    items_text = "\n".join(
        f'{i}. 제품명: {item["제품명"]} / 브랜드: {item["브랜드"]}'
        for i, item in enumerate(batch)
    )
    prompt = USER_TEMPLATE.format(n=len(batch), items=items_text)

    for attempt in range(5):
        try:
            response = client.messages.create(
                model=MODEL,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()

            # JSON 배열 추출 (```json 블록 대응)
            if "```" in text:
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
                text = text.strip()

            results = json.loads(text)
            if len(results) == len(batch):
                return results
            else:
                print(f"  [경고] 응답 수({len(results)}) ≠ 배치 수({len(batch)}), 재시도 {attempt+1}/3")

        except json.JSONDecodeError as e:
            print(f"  [오류] JSON 파싱 실패: {e}, 재시도 {attempt+1}/3")
        except anthropic.RateLimitError:
            wait = 90 * (attempt + 1)
            print(f"  [Rate Limit] {wait}초 대기 후 재시도...")
            time.sleep(wait)
        except Exception as e:
            print(f"  [오류] {e}, 재시도 {attempt+1}/3")

        time.sleep(2)

    # 3회 모두 실패 → 미분류
    print(f"  [실패] 배치 {len(batch)}개 모두 미분류 처리")
    return [{"index": i, "대분류": "미분류", "중분류": "미분류"} for i in range(len(batch))]


# ─────────────────────────────────────────────
# 메인
# ─────────────────────────────────────────────

def main():
    print(f"[로드] {INPUT_PATH}")
    df = pd.read_excel(INPUT_PATH)
    total = len(df)
    print(f"   총 {total:,}개 제품 로드 완료\n")

    # RESUME_MODE: 미분류 항목만 재처리
    if RESUME_MODE:
        unclf_indices = df.index[df["대분류"] == "미분류"].tolist()
        print(f"   재처리 대상: {len(unclf_indices):,}개 (미분류 항목만)\n")
        target_indices = unclf_indices
    else:
        df["대분류"] = "미분류"
        df["중분류"] = "미분류"
        target_indices = list(df.index)

    client = anthropic.Anthropic(api_key=API_KEY)

    # 배치 단위로 분류
    total_batches = (len(target_indices) + BATCH_SIZE - 1) // BATCH_SIZE
    for batch_idx in range(total_batches):
        batch_pos   = batch_idx * BATCH_SIZE
        batch_idxs  = target_indices[batch_pos: batch_pos + BATCH_SIZE]
        batch_rows  = df.loc[batch_idxs]

        batch_items = [
            {
                "제품명": str(row["제품명"]) if pd.notna(row["제품명"]) else "",
                "브랜드": str(row["브랜드"]) if pd.notna(row["브랜드"]) else "",
            }
            for _, row in batch_rows.iterrows()
        ]

        first_row = batch_idxs[0] + 1
        last_row  = batch_idxs[-1] + 1
        print(f"배치 {batch_idx+1:>4}/{total_batches}  (원본 {first_row}~{last_row}행)  ", end="", flush=True)
        results = classify_batch(client, batch_items)

        for i, r in enumerate(results):
            orig_idx = batch_idxs[i]
            df.at[orig_idx, "대분류"] = r.get("대분류", "미분류")
            df.at[orig_idx, "중분류"] = r.get("중분류", "미분류")

        classified_so_far = (df["대분류"] != "미분류").sum()
        print(f"OK  전체 분류: {classified_so_far:,}/{total}")

        # 100배치마다 중간 저장
        if (batch_idx + 1) % 100 == 0:
            df.to_excel(OUTPUT_PATH, index=False)
            print(f"  [중간 저장] {batch_idx+1}배치 완료")

        # Rate limit 예방 — 배치 간 딜레이 (재처리 시 여유 확보)
        time.sleep(3)

    # ── 결과 통계 ──
    print("\n" + "="*50)
    unclassified = (df["대분류"] == "미분류").sum()
    ratio = unclassified / total * 100
    print("[완료] 분류 완료")
    print(f"   총 제품 수     : {total:,}개")
    print(f"   분류 성공      : {total - unclassified:,}개 ({100 - ratio:.1f}%)")
    print(f"   미분류         : {unclassified:,}개 ({ratio:.1f}%)")

    # 대분류별 분포
    print("\n[대분류 분포]")
    for cat, cnt in df["대분류"].value_counts().items():
        print(f"  {cat:<30} {cnt:>6,}개  ({cnt/total*100:.1f}%)")

    # ── 저장 ──
    # 열 순서: 제품명, 브랜드, 대분류, 중분류, 나머지 영양소 컬럼
    nutrient_cols = [c for c in df.columns if c not in ["제품명", "브랜드", "대분류", "중분류"]]
    col_order = ["제품명", "브랜드", "대분류", "중분류"] + nutrient_cols
    df = df[col_order]

    df.to_excel(OUTPUT_PATH, index=False)
    print(f"\n[저장] {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
