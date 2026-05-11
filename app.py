"""
PNS 영양 점수 인터랙티브 대시보드
──────────────────────────────────────────────────────────────
실행 방법:
    streamlit run app.py

필수 패키지:
    pip install streamlit pandas plotly openpyxl

파일 규격 (CSV / XLSX 13개 컬럼):
    제품명, 대분류, 중분류, 칼로리(kcal),
    탄수화물(g), 단백질(g), 지방(g), 식이섬유(g),
    당류(g), 포화지방(g), 트랜스지방(g), 나트륨(mg), 콜레스테롤(mg)
    ※ 1회섭취량 컬럼 없음 → 데이터가 100g 기준임을 가정
"""

import io
import sys
import os

import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from models import FoodItem
from simulator import calculate_scores_batch, run_three_model_comparison, build_category_rank_comparison
from kdri_2025 import DEFAULT_EER, DEFAULT_MEAL_FACTOR


# ══════════════════════════════════════════════════════════════
# 상수 정의
# ══════════════════════════════════════════════════════════════

GRADE_THRESHOLDS = [(80, "A"), (60, "B"), (40, "C"), (20, "D"), (0, "E")]

GRADE_COLOR = {
    "A": "#27ae60", "B": "#2ecc71",
    "C": "#f39c12", "D": "#e67e22", "E": "#e74c3c",
}

REQUIRED_COLS = [
    "제품명", "대분류", "중분류", "칼로리(kcal)",
    "탄수화물(g)", "단백질(g)", "지방(g)", "식이섬유(g)",
    "당류(g)", "포화지방(g)", "트랜스지방(g)", "나트륨(mg)", "콜레스테롤(mg)",
]

NUTRIENT_SCORE_COLS = [
    "탄수화물(g)", "단백질(g)", "지방(g)", "식이섬유(g)",
    "당류(g)", "포화지방(g)", "트랜스지방(g)", "나트륨(mg)", "콜레스테롤(mg)",
]

MODEL_COLS   = ["custom_pfs", "academic_pfs", "nutriscore"]
MODEL_LABELS = {"custom_pfs": "Custom PFS", "academic_pfs": "Academic PFS", "nutriscore": "Nutri-Score"}
MODEL_COLORS = {"custom_pfs": "#3498db",    "academic_pfs": "#9b59b6",      "nutriscore": "#e67e22"}


# ══════════════════════════════════════════════════════════════
# 유틸 함수
# ══════════════════════════════════════════════════════════════

def assign_grade(score: float) -> str:
    for threshold, grade in GRADE_THRESHOLDS:
        if score >= threshold:
            return grade
    return "E"


def load_file(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    if name.endswith(".csv"):
        return pd.read_csv(uploaded_file)
    elif name.endswith((".xlsx", ".xls")):
        return pd.read_excel(uploaded_file)
    raise ValueError(f"지원하지 않는 파일 형식: {uploaded_file.name}")


def validate_columns(df: pd.DataFrame) -> list:
    return [c for c in REQUIRED_COLS if c not in df.columns]


def compute_pfs(df: pd.DataFrame, eer: float, meal_factor: float) -> pd.DataFrame:
    foods, skipped = [], []
    major_cat_map: dict = {}
    for _, row in df.iterrows():
        try:
            food = FoodItem(
                name=str(row["제품명"]),
                category=str(row["중분류"]),
                serving_size_g=100.0,
                calories_kcal=float(row["칼로리(kcal)"]),
                carb_g=float(row["탄수화물(g)"]),
                protein_g=float(row["단백질(g)"]),
                fat_g=float(row["지방(g)"]),
                dietary_fiber_g=float(row["식이섬유(g)"]),
                sugar_g=float(row["당류(g)"]),
                saturated_fat_g=float(row["포화지방(g)"]),
                trans_fat_g=float(row["트랜스지방(g)"]),
                sodium_mg=float(row["나트륨(mg)"]),
                cholesterol_mg=float(row["콜레스테롤(mg)"]),
            )
            foods.append(food)
            major_cat_map[str(row["제품명"])] = str(row["대분류"])
        except Exception as e:
            skipped.append(f"[{row.get('제품명', '?')}] {e}")

    if skipped:
        st.warning(f"⚠️ {len(skipped)}개 행 스킵됨:\n" + "\n".join(skipped[:10]))

    results = calculate_scores_batch(foods, eer=eer, meal_factor=meal_factor)
    rows = []
    for r in results:
        ns_map = {ns.nutrient: round(ns.score, 4) for ns in r.nutrient_scores}
        row_dict = {
            "제품명": r.food_name, "대분류": major_cat_map.get(r.food_name, ""),
            "중분류": r.category, "PFS": r.pfs, "PFS_100": r.pfs_100,
            "등급": assign_grade(r.pfs_100),
        }
        row_dict.update(ns_map)
        rows.append(row_dict)
    return pd.DataFrame(rows)


def make_sample_csv() -> bytes:
    buf = io.BytesIO()
    pd.DataFrame(columns=REQUIRED_COLS).to_csv(buf, index=False, encoding="utf-8-sig")
    return buf.getvalue()


# ── matplotlib 없는 스타일러 ─────────────────────────────────
def _style_rg(col):
    """낮음=빨강, 높음=초록 (RdYlGn 대체)"""
    mn, mx = col.min(), col.max()
    rng = mx - mn if mx != mn else 1
    return [
        f"background-color: rgb({int(255*(1-t))},{int(200*t)},80); color:black"
        for t in ((v - mn) / rng for v in col)
    ]

def _style_red(col):
    """낮음=흰색, 높음=빨강"""
    mn, mx = col.min(), col.max()
    rng = mx - mn if mx != mn else 1
    return [
        f"background-color: rgb(255,{int(220*(1-t))},{int(220*(1-t))}); color:black"
        for t in ((v - mn) / rng for v in col)
    ]

def _style_green(col):
    """낮음=흰색, 높음=초록"""
    mn, mx = col.min(), col.max()
    rng = mx - mn if mx != mn else 1
    return [
        f"background-color: rgb({int(220*(1-t))},200,{int(220*(1-t))}); color:black"
        for t in ((v - mn) / rng for v in col)
    ]


# ══════════════════════════════════════════════════════════════
# 페이지 설정
# ══════════════════════════════════════════════════════════════

st.set_page_config(
    page_title="PNS 영양 점수 대시보드",
    page_icon="🥗", layout="wide",
    initial_sidebar_state="expanded",
)

st.title("🥗 PNS 영양 점수 대시보드")
st.caption("Personal Nutrition Score | KDRI 2025 기준 · EER 고정값 버전 v0.2")


# ══════════════════════════════════════════════════════════════
# 사이드바
# ══════════════════════════════════════════════════════════════

with st.sidebar:
    st.header("⚙️ 분석 설정")
    eer_input = st.number_input(
        "EER (kcal/day)", min_value=1000, max_value=4000,
        value=int(DEFAULT_EER), step=100,
        help="추정 에너지 요구량. 기본값 2000 kcal/day.",
    )
    meal_factor_input = st.slider(
        "meal_factor (1식사 비율)", min_value=0.10, max_value=0.50,
        value=float(DEFAULT_MEAL_FACTOR), step=0.05,
        help="1회 식사가 1일 에너지의 몇 %인지 결정.",
    )
    st.divider()
    uploaded_file = st.file_uploader(
        "📂 CSV / XLSX 파일 업로드", type=["csv", "xlsx", "xls"],
    )
    st.download_button(
        label="📥 빈 양식 다운로드 (CSV)",
        data=make_sample_csv(),
        file_name="pfs_template.csv", mime="text/csv",
    )
    st.divider()
    st.markdown("**필수 컬럼 규격 (13개)**")
    st.code("\n".join(REQUIRED_COLS), language=None)


# ══════════════════════════════════════════════════════════════
# 파일 미업로드 안내
# ══════════════════════════════════════════════════════════════

if uploaded_file is None:
    st.info(
        "👈 **사이드바에서 CSV 또는 XLSX 파일을 업로드**하면 "
        "PFS 점수 분석이 자동으로 시작됩니다.\n\n"
        "- 13개 필수 컬럼은 사이드바 하단 규격을 참고하세요.\n"
        "- 빈 양식이 필요하면 **'빈 양식 다운로드'** 버튼을 이용하세요."
    )
    st.stop()


# ══════════════════════════════════════════════════════════════
# 데이터 로드 & 유효성 검사
# ══════════════════════════════════════════════════════════════

try:
    raw_df = load_file(uploaded_file)
except Exception as e:
    st.error(f"❌ 파일 로드 실패: {e}")
    st.stop()

missing = validate_columns(raw_df)
if missing:
    st.error(f"❌ 필수 컬럼 누락: `{missing}`\n\n업로드된 컬럼: `{list(raw_df.columns)}`")
    st.stop()


# ══════════════════════════════════════════════════════════════
# 점수 계산 (Custom PFS + 3모델 비교)
# ══════════════════════════════════════════════════════════════

eer        = float(eer_input)
meal_factor = float(meal_factor_input)

with st.spinner("🔄 PFS 점수 계산 중..."):
    result_df = compute_pfs(raw_df, eer=eer, meal_factor=meal_factor)

with st.spinner("🔄 3모델 비교 계산 중..."):
    comp_df = run_three_model_comparison(raw_df, eer=eer, meal_factor=meal_factor)

st.success(
    f"✅ **{len(result_df):,}개** 식품 분석 완료 "
    f"(EER={eer_input} kcal · meal_factor={meal_factor_input})"
)


# ══════════════════════════════════════════════════════════════
# 탭 구성
# ══════════════════════════════════════════════════════════════

tab1, tab2, tab3, tab4 = st.tabs([
    "📊 Custom PFS 대시보드",
    "📐 3모델 비교",
    "🔍 카테고리별 형평성 분석",
    "📊 카테고리 순위 비교",
])


# ╔════════════════════════════════════════════════════════════╗
# ║  TAB 1 : Custom PFS 대시보드 (기존 유지)                   ║
# ╚════════════════════════════════════════════════════════════╝

with tab1:

    # ── SECTION 1: 전체 분포 분석 ─────────────────────────────
    st.header("1️⃣ 전체 분포 분석")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("📊 평균 점수",    f"{result_df['PFS_100'].mean():.1f}점")
    m2.metric("📍 중앙값",       f"{result_df['PFS_100'].median():.1f}점")
    m3.metric("📐 표준편차",     f"{result_df['PFS_100'].std():.1f}점")
    m4.metric("🏷️ 분석 식품 수", f"{len(result_df):,}개")

    grade_counts = (
        result_df["등급"].value_counts()
        .reindex(["A", "B", "C", "D", "E"]).fillna(0).reset_index()
    )
    grade_counts.columns = ["등급", "개수"]
    grade_counts["비율(%)"] = (grade_counts["개수"] / len(result_df) * 100).round(1)
    grade_counts["레이블"]  = grade_counts.apply(
        lambda r: f"{int(r['개수'])}개\n({r['비율(%)']:.1f}%)", axis=1
    )
    fig_grade = px.bar(
        grade_counts, x="등급", y="개수", color="등급",
        color_discrete_map=GRADE_COLOR, text="레이블",
        title="등급(A~E)별 식품 수 및 비율",
        labels={"개수": "식품 수", "등급": "PFS 등급"},
    )
    fig_grade.update_traces(textposition="outside")
    fig_grade.update_layout(showlegend=False, height=420)
    st.plotly_chart(fig_grade, use_container_width=True)

    # ── SECTION 2: 카테고리별 페널티 요인 분석 ────────────────
    st.divider()
    st.header("2️⃣ 카테고리별 페널티(감점) 요인 분석")

    cat_col = "중분류" if "중분류" in result_df.columns else "대분류"
    cat_penalty = (
        result_df.groupby(cat_col)["PFS_100"]
        .agg(평균점수="mean", 식품수="count").reset_index()
    )
    cat_penalty["감점량"] = (100.0 - cat_penalty["평균점수"]).round(2)
    cat_penalty["평균점수"] = cat_penalty["평균점수"].round(2)
    cat_penalty = cat_penalty.sort_values("감점량", ascending=False).reset_index(drop=True)

    fig_penalty = px.bar(
        cat_penalty.sort_values("평균점수"),
        x="평균점수", y=cat_col, orientation="h",
        color="평균점수", color_continuous_scale="RdYlGn",
        range_color=[cat_penalty["평균점수"].min(), 100],
        text=cat_penalty.sort_values("평균점수")["평균점수"].apply(lambda v: f"{v:.1f}"),
        title=f"{cat_col}별 평균 PFS_100 — 낮을수록 감점 요인",
        labels={"평균점수": "평균 PFS_100", cat_col: ""},
    )
    fig_penalty.update_traces(textposition="outside")
    fig_penalty.update_layout(
        height=max(400, len(cat_penalty) * 28),
        coloraxis_showscale=False,
        yaxis={"categoryorder": "total ascending"},
    )
    st.plotly_chart(fig_penalty, use_container_width=True)

    st.markdown(f"**{cat_col}별 감점량 순위 테이블**")
    st.dataframe(
        cat_penalty.style.apply(_style_red, subset=["감점량"]),
        use_container_width=True, height=420,
    )

    # ── SECTION 3: Sanity Check ────────────────────────────────
    st.divider()
    st.header("3️⃣ 직관성 검증 (Sanity Check)")
    st.caption("전체 데이터 기준 최고점 Top 10 / 최저점 Bottom 10 식품 명단")

    DISPLAY_COLS = ["제품명", "대분류", "중분류", "PFS_100", "등급"]
    top10 = result_df.nlargest(10, "PFS_100")[DISPLAY_COLS].reset_index(drop=True)
    top10.index += 1
    bot10 = result_df.nsmallest(10, "PFS_100")[DISPLAY_COLS].reset_index(drop=True)
    bot10.index += 1

    col_l, col_r = st.columns(2)
    with col_l:
        st.subheader("🏆 Top 10 — 최고점 식품")
        st.dataframe(
            top10.style.apply(_style_green, subset=["PFS_100"]).format({"PFS_100": "{:.1f}"}),
            use_container_width=True,
        )
    with col_r:
        st.subheader("⚠️ Bottom 10 — 최저점 식품")
        st.dataframe(
            bot10.style.apply(_style_red, subset=["PFS_100"]).format({"PFS_100": "{:.1f}"}),
            use_container_width=True,
        )

    # ── 다운로드 ──────────────────────────────────────────────
    st.divider()
    st.subheader("💾 전체 결과 다운로드")
    csv_buf = io.BytesIO()
    result_df.to_csv(csv_buf, index=False, encoding="utf-8-sig")
    st.download_button(
        label="📥 Custom PFS 결과 CSV",
        data=csv_buf.getvalue(), file_name="pfs_results.csv", mime="text/csv",
    )


# ╔════════════════════════════════════════════════════════════╗
# ║  TAB 2 : 3모델 비교                                        ║
# ╚════════════════════════════════════════════════════════════╝

with tab2:

    st.header("📐 3모델 점수 비교")
    st.caption("Custom PFS [0~100] · Academic PFS [-9~+9] · Nutri-Score [원점수, 낮을수록 우수] — 각 모델 원점수 기준")

    # ── 핵심 지표 ─────────────────────────────────────────────
    c1, c2, c3 = st.columns(3)
    for col, key in zip([c1, c2, c3], MODEL_COLS):
        col.metric(
            MODEL_LABELS[key],
            f"{comp_df[key].mean():.1f}점",
            f"σ={comp_df[key].std():.1f}",
        )

    # ── 점수 분포 (Box plot) ───────────────────────────────────
    st.subheader("점수 분포 비교")
    fig_box = go.Figure()
    for key in MODEL_COLS:
        fig_box.add_trace(go.Box(
            y=comp_df[key], name=MODEL_LABELS[key],
            marker_color=MODEL_COLORS[key],
            boxmean="sd",
        ))
    fig_box.update_layout(
        title="3모델 점수 분포 (Box Plot · 평균±SD 포함)",
        yaxis_title="100점 환산 점수", height=450,
        showlegend=True,
    )
    st.plotly_chart(fig_box, use_container_width=True)

    # ── 점수 분포 (히스토그램 오버레이) ──────────────────────
    fig_hist = go.Figure()
    for key in MODEL_COLS:
        fig_hist.add_trace(go.Histogram(
            x=comp_df[key], name=MODEL_LABELS[key],
            marker_color=MODEL_COLORS[key],
            opacity=0.6, nbinsx=20,
        ))
    fig_hist.update_layout(
        barmode="overlay",
        title="3모델 점수 분포 (히스토그램)",
        xaxis_title="100점 환산 점수", yaxis_title="식품 수",
        height=420,
    )
    st.plotly_chart(fig_hist, use_container_width=True)

    # ── 모델 간 상관관계 ──────────────────────────────────────
    st.subheader("모델 간 상관관계")
    corr_pairs = [
        ("custom_pfs", "academic_pfs"),
        ("custom_pfs", "nutriscore"),
        ("academic_pfs", "nutriscore"),
    ]
    cc1, cc2, cc3 = st.columns(3)
    for col, (x, y) in zip([cc1, cc2, cc3], corr_pairs):
        r = comp_df[x].corr(comp_df[y])
        col.metric(f"{MODEL_LABELS[x][:6]} ↔ {MODEL_LABELS[y][:6]}", f"r = {r:.3f}")

    scatter_x = st.selectbox(
        "X축 모델", MODEL_COLS,
        format_func=lambda k: MODEL_LABELS[k], key="scatter_x",
    )
    scatter_y = st.selectbox(
        "Y축 모델", [k for k in MODEL_COLS if k != scatter_x],
        format_func=lambda k: MODEL_LABELS[k], key="scatter_y",
    )
    fig_sc = px.scatter(
        comp_df, x=scatter_x, y=scatter_y,
        hover_data=["제품명", "중분류"] if "중분류" in comp_df.columns else ["제품명"],
        color="grade",
        color_discrete_map=GRADE_COLOR,
        opacity=0.6,
        title=f"{MODEL_LABELS[scatter_x]} vs {MODEL_LABELS[scatter_y]}",
        labels={scatter_x: MODEL_LABELS[scatter_x], scatter_y: MODEL_LABELS[scatter_y]},
    )
    fig_sc.update_layout(height=500)
    st.plotly_chart(fig_sc, use_container_width=True)

    # ── Top 10 / Bottom 10 (3모델 통합) ──────────────────────
    st.subheader("Top 10 / Bottom 10 — 3모델 점수 비교")
    st.caption("grade 컬럼(3모델 평균 기준) 기준 정렬")

    disp_cols = ["제품명", "중분류", "custom_pfs", "academic_pfs", "nutriscore", "grade"] \
        if "중분류" in comp_df.columns else \
        ["제품명", "custom_pfs", "academic_pfs", "nutriscore", "grade"]

    avg_score = (comp_df["custom_pfs"] + comp_df["academic_pfs"] + comp_df["nutriscore"]) / 3
    top10_c = comp_df.assign(_avg=avg_score).nlargest(10, "_avg")[disp_cols].reset_index(drop=True)
    bot10_c = comp_df.assign(_avg=avg_score).nsmallest(10, "_avg")[disp_cols].reset_index(drop=True)
    top10_c.index += 1
    bot10_c.index += 1

    cl, cr = st.columns(2)
    with cl:
        st.markdown("**🏆 Top 10**")
        st.dataframe(
            top10_c.style
                .apply(_style_green, subset=["custom_pfs"])
                .format({k: "{:.1f}" for k in MODEL_COLS}),
            use_container_width=True,
        )
    with cr:
        st.markdown("**⚠️ Bottom 10**")
        st.dataframe(
            bot10_c.style
                .apply(_style_red, subset=["custom_pfs"])
                .format({k: "{:.1f}" for k in MODEL_COLS}),
            use_container_width=True,
        )

    # ── 다운로드 ──────────────────────────────────────────────
    st.divider()
    csv_comp = io.BytesIO()
    comp_df.to_csv(csv_comp, index=False, encoding="utf-8-sig")
    st.download_button(
        label="📥 3모델 비교 결과 CSV",
        data=csv_comp.getvalue(), file_name="three_model_comparison.csv", mime="text/csv",
    )


# ╔════════════════════════════════════════════════════════════╗
# ║  TAB 3 : 카테고리별 형평성 분석                             ║
# ╚════════════════════════════════════════════════════════════╝

with tab3:

    st.header("🔍 카테고리별 형평성 분석")

    model_sel = st.radio(
        "분석 기준 모델",
        options=MODEL_COLS,
        format_func=lambda k: MODEL_LABELS[k],
        horizontal=True,
        key="equity_model",
    )
    cat_col3 = "중분류" if "중분류" in comp_df.columns else "대분류"
    score_col = model_sel

    # ── 카테고리 통계 ─────────────────────────────────────────
    cat_stats3 = (
        comp_df.groupby(cat_col3)[score_col]
        .agg(평균="mean", 표준편차="std", 최고점="max", 최저점="min", 식품수="count")
        .round(2).reset_index()
        .sort_values("평균", ascending=False)
    )

    # 상위5 / 하위5
    top5  = cat_stats3.head(5).assign(구분="상위 5")
    bot5  = cat_stats3.tail(5).assign(구분="하위 5")
    combined = pd.concat([top5, bot5]).drop_duplicates(subset=[cat_col3])

    fig_eq = px.bar(
        combined, y=cat_col3, x="평균", orientation="h",
        color="구분",
        color_discrete_map={"상위 5": "#27ae60", "하위 5": "#e74c3c"},
        text=combined["평균"].apply(lambda v: f"{v:.1f}점"),
        title=f"[{MODEL_LABELS[model_sel]}] 카테고리별 평균 — 상위 5 / 하위 5",
        labels={"평균": f"평균 ({MODEL_LABELS[model_sel]})", cat_col3: ""},
    )
    fig_eq.update_traces(textposition="outside")
    fig_eq.update_layout(height=500, yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig_eq, use_container_width=True)

    # ── 전체 카테고리 통계 테이블 ─────────────────────────────
    st.markdown("**전체 카테고리 통계 테이블** (평균 기준 정렬)")
    st.dataframe(
        cat_stats3.style.apply(_style_rg, subset=["평균"]),
        use_container_width=True, height=420,
    )

    # ── 3모델 카테고리 평균 비교 (묶음 막대) ─────────────────
    st.divider()
    st.subheader("3모델 카테고리 평균 비교")

    cat_all = comp_df.groupby(cat_col3)[MODEL_COLS].mean().round(2).reset_index()
    cat_all_melted = cat_all.melt(
        id_vars=cat_col3, value_vars=MODEL_COLS,
        var_name="모델", value_name="평균점수",
    )
    cat_all_melted["모델"] = cat_all_melted["모델"].map(MODEL_LABELS)

    fig_grouped = px.bar(
        cat_all_melted.sort_values("평균점수"),
        x="평균점수", y=cat_col3, color="모델",
        orientation="h", barmode="group",
        color_discrete_map={v: MODEL_COLORS[k] for k, v in MODEL_LABELS.items()},
        title="카테고리별 3모델 평균 점수 비교",
        labels={"평균점수": "평균 점수 (100점 스케일)", cat_col3: ""},
    )
    fig_grouped.update_layout(
        height=max(500, len(cat_all) * 40),
        yaxis={"categoryorder": "total ascending"},
    )
    st.plotly_chart(fig_grouped, use_container_width=True)

    # ── 감점량 순위 (Custom PFS 전용) ────────────────────────
    if model_sel == "custom_pfs":
        st.divider()
        st.subheader("감점량 순위 — Custom PFS")
        cat_penalty3 = cat_stats3[[cat_col3, "평균", "식품수"]].copy()
        cat_penalty3.columns = [cat_col3, "평균점수", "식품수"]
        cat_penalty3["감점량"] = (100.0 - cat_penalty3["평균점수"]).round(2)
        cat_penalty3 = cat_penalty3.sort_values("감점량", ascending=False).reset_index(drop=True)
        st.dataframe(
            cat_penalty3.style.apply(_style_red, subset=["감점량"]),
            use_container_width=True, height=420,
        )


# ╔════════════════════════════════════════════════════════════╗
# ║  TAB 4 : 카테고리 순위 비교                                 ║
# ╚════════════════════════════════════════════════════════════╝

with tab4:

    st.header("📊 카테고리 순위 비교")
    st.caption(
        "Custom PFS [0~100] · Academic PFS [-9~+9, 높을수록 우수] · "
        "Nutri-Score [원점수, 낮을수록 우수] — 각 모델 원점수 기준 카테고리 순위"
    )

    cat_col4 = "중분류" if "중분류" in comp_df.columns else "대분류"

    # ── 대분류 / 중분류 필터 ──────────────────────────────────
    f1, f2 = st.columns(2)
    with f1:
        all_major = sorted(comp_df["대분류"].dropna().unique()) if "대분류" in comp_df.columns else []
        sel_major = st.multiselect(
            "대분류 필터 (미선택 = 전체)", all_major, key="rank_major"
        )
    with f2:
        all_minor = sorted(comp_df["중분류"].dropna().unique()) if "중분류" in comp_df.columns else []
        if sel_major and "대분류" in comp_df.columns:
            all_minor = sorted(
                comp_df[comp_df["대분류"].isin(sel_major)]["중분류"].dropna().unique()
            )
        sel_minor = st.multiselect(
            "중분류 필터 (미선택 = 전체)", all_minor, key="rank_minor"
        )

    # 필터 적용
    filtered_comp = comp_df.copy()
    if sel_major and "대분류" in comp_df.columns:
        filtered_comp = filtered_comp[filtered_comp["대분류"].isin(sel_major)]
    if sel_minor and "중분류" in comp_df.columns:
        filtered_comp = filtered_comp[filtered_comp["중분류"].isin(sel_minor)]

    if filtered_comp.empty:
        st.warning("선택한 필터 조건에 해당하는 식품이 없습니다.")
        st.stop()

    # ── 순위 테이블 생성 ──────────────────────────────────────
    rank_tables = build_category_rank_comparison(filtered_comp, cat_col=cat_col4)

    # ── 3모델 순위표 나란히 ───────────────────────────────────
    st.subheader("3모델 카테고리 순위표")
    r1, r2, r3 = st.columns(3)

    with r1:
        st.markdown("**🔵 Custom PFS** (높을수록 우수)")
        st.dataframe(
            rank_tables["custom"].style.apply(_style_rg, subset=["평균(Custom PFS)"]),
            use_container_width=True, height=420,
        )
    with r2:
        st.markdown("**🟣 Academic PFS** (높을수록 우수)")
        st.dataframe(
            rank_tables["academic"].style.apply(_style_rg, subset=["평균(Academic PFS)"]),
            use_container_width=True, height=420,
        )
    with r3:
        st.markdown("**🟠 Nutri-Score** (낮을수록 우수, 원점수)")
        st.dataframe(
            rank_tables["nutri"].style.apply(_style_red, subset=["평균(Nutri-Score)"]),
            use_container_width=True, height=420,
        )

    # ── 통합 비교표 + 순위 차이 강조 ─────────────────────────
    st.divider()
    st.subheader("통합 순위 비교표")
    st.caption("순위차(C-A) = Custom PFS 순위 − Academic PFS 순위 / **±5 이상이면 강조**")

    combined_tbl = rank_tables["combined"]

    def _highlight_rank_diff(row):
        diff = row.get("순위차(C-A)", 0)
        if diff is None or (hasattr(diff, "__class__") and diff.__class__.__name__ == "NAType"):
            return [""] * len(row)
        try:
            if abs(int(diff)) >= 5:
                return ["background-color: #f9ebea; color: #c0392b; font-weight: bold"] * len(row)
        except (TypeError, ValueError):
            pass
        return [""] * len(row)

    st.dataframe(
        combined_tbl.style.apply(_highlight_rank_diff, axis=1)
            .format({
                "평균(Custom PFS)":   "{:.2f}",
                "평균(Academic PFS)": "{:.2f}",
                "평균(Nutri-Score)":  "{:.2f}",
            }, na_rep="—"),
        use_container_width=True,
        height=min(600, len(combined_tbl) * 35 + 60),
    )

    # ── 카테고리 드릴다운 ─────────────────────────────────────
    st.divider()
    st.subheader("카테고리 상세 보기")

    cat_list = sorted(filtered_comp[cat_col4].dropna().unique())
    sel_cat = st.selectbox(f"{cat_col4} 선택", cat_list, key="rank_drilldown")

    if sel_cat:
        detail = filtered_comp[filtered_comp[cat_col4] == sel_cat].copy()
        detail_disp = detail[
            ["제품명"] +
            (["대분류"] if "대분류" in detail.columns else []) +
            ["custom_pfs", "academic_pfs", "nutriscore", "grade"]
        ].sort_values("custom_pfs", ascending=False).reset_index(drop=True)
        detail_disp.index += 1

        st.markdown(f"**{sel_cat}** — {len(detail_disp)}개 식품")
        st.dataframe(
            detail_disp.style
                .apply(_style_rg, subset=["custom_pfs"])
                .format({
                    "custom_pfs":   "{:.2f}",
                    "academic_pfs": "{:.4f}",
                    "nutriscore":   "{:.0f}",
                }),
            use_container_width=True,
            height=min(500, len(detail_disp) * 35 + 60),
        )
