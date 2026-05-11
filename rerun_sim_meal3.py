"""
Re-run simulation with EER=2300, MEAL_FACTOR=1/3
Generates PFS_Simulation_Result_meal3.xlsx and pfs_dashboard.html
"""
import sys
import os
sys.path.insert(0, r'C:\Users\jho97\nutrition_simulator')

import pandas as pd
import numpy as np
from scipy import stats

from simulator import calculate_score, calculate_academic_pfs
from kdri_2025 import DEFAULT_EER, DEFAULT_MEAL_FACTOR
from models import FoodItem
from nutriscore import calculate_nutriscore

EER = 2300.0
MEAL_FACTOR = 1 / 3

print(f"Parameters: EER={EER}, MEAL_FACTOR={MEAL_FACTOR:.4f}")

# ── Step 1: Load data ──────────────────────────────────────────────────────────
src = r'C:\Users\jho97\Downloads\PFS_Simulation_Result.xlsx'
df = pd.read_excel(src, sheet_name='전체결과')
meta_df = pd.read_excel(src, sheet_name='기준값메타')
print(f"Loaded {len(df)} rows")
print(f"Columns: {df.columns.tolist()}")

# ── Step 2: Calculate scores ──────────────────────────────────────────────────
pfs_kr_list = []
pfs_paper_list = []

for i, row in df.iterrows():
    if i % 100 == 0:
        print(f"  Processing {i}/{len(df)}...")

    trans_fat = row.get('트랜스지방(g)', 0)
    if pd.isna(trans_fat):
        trans_fat = 0.0
    else:
        trans_fat = float(trans_fat)

    food = FoodItem(
        name=str(row['제품명']),
        category=str(row.get('중분류', '')),
        serving_size_g=100.0,
        calories_kcal=float(row['칼로리(kcal)'] or 0),
        carb_g=float(row['탄수화물(g)'] or 0),
        protein_g=float(row['단백질(g)'] or 0),
        fat_g=float(row['지방(g)'] or 0),
        dietary_fiber_g=float(row.get('식이섬유(g)', 0) or 0),
        sugar_g=float(row.get('당류(g)', 0) or 0),
        saturated_fat_g=float(row.get('포화지방(g)', 0) or 0),
        trans_fat_g=trans_fat,
        sodium_mg=float(row['나트륨(mg)'] or 0),
        cholesterol_mg=float(row.get('콜레스테롤(mg)', 0) or 0),
    )

    # PNS
    kr_result = calculate_score(food, eer=EER, meal_factor=MEAL_FACTOR)
    pfs_kr_list.append(kr_result.pfs_100)

    # PFS (raw from function, then normalize)
    paper_result = calculate_academic_pfs(food, eer=EER, meal_factor=MEAL_FACTOR)
    raw = paper_result.pfs  # [-9, 9]
    pfs_paper_normalized = (raw + 9) / 18 * 100
    pfs_paper_list.append(round(pfs_paper_normalized, 2))

df['PNS'] = pfs_kr_list
df['PFS_raw'] = pfs_paper_list

# Grade assignment
def assign_grade(score):
    if score >= 80: return 'A'
    elif score >= 60: return 'B'
    elif score >= 40: return 'C'
    elif score >= 20: return 'D'
    else: return 'E'

df['PNS_Grade'] = df['PNS'].apply(assign_grade)

print(f"\nPNS: mean={df['PNS'].mean():.2f}, sd={df['PNS'].std():.2f}")
print(f"PFS: mean={df['PFS_raw'].mean():.2f}, sd={df['PFS_raw'].std():.2f}")
print(f"NS: mean={df['NS_Score_0100'].mean():.2f}, sd={df['NS_Score_0100'].std():.2f}")

# Spearman correlations
r_kr_paper, _ = stats.spearmanr(df['PNS'], df['PFS_raw'])
r_kr_ns, _ = stats.spearmanr(df['PNS'], df['NS_Score_0100'])
r_paper_ns, _ = stats.spearmanr(df['PFS_raw'], df['NS_Score_0100'])
print(f"\nSpearman r(PNS, PFS) = {r_kr_paper:.4f}")
print(f"Spearman r(PNS, NS) = {r_kr_ns:.4f}")
print(f"Spearman r(PFS, NS) = {r_paper_ns:.4f}")

# ── Step 3: 중분류별요약 ─────────────────────────────────────────────────────
def compute_summary(df):
    rows = []
    for cat, grp in df.groupby('중분류'):
        daebun = grp['대분류'].iloc[0] if '대분류' in grp.columns else ''
        ns_a_pct = (grp['NS_Grade'] == 'A').sum() / len(grp) * 100
        ns_e_pct = (grp['NS_Grade'] == 'E').sum() / len(grp) * 100
        mfds_pct = (grp['MFDS'] == '해당').sum() / len(grp) * 100
        rows.append({
            '중분류': cat,
            'n': len(grp),
            'PNS_mean': round(grp['PNS'].mean(), 2),
            'PNS_sd': round(grp['PNS'].std(), 2),
            'PFS_mean': round(grp['PFS_raw'].mean(), 2),
            'PFS_sd': round(grp['PFS_raw'].std(), 2),
            'NS_mean': round(grp['NS_Score_0100'].mean(), 2),
            'NS_sd': round(grp['NS_Score_0100'].std(), 2),
            'NS_A_pct': round(ns_a_pct, 1),
            'NS_E_pct': round(ns_e_pct, 1),
            'MFDS_해당_pct': round(mfds_pct, 1),
            '대분류': daebun,
        })
    return pd.DataFrame(rows)

summary_df = compute_summary(df)
print(f"\n중분류별요약: {len(summary_df)} categories")

# ── Step 4: 기준값메타 ─────────────────────────────────────────────────────────
new_meta_rows = pd.DataFrame([
    {'항목': 'meal_ratio', '값': '0.333 (3끼 기준)', '출처': '앱 개인화 설계'},
    {'항목': '시뮬레이션 단위', '값': '1식 기준 (일일 ÷ 3)', '출처': 'meal_ratio 적용'},
])
meta_updated = pd.concat([meta_df, new_meta_rows], ignore_index=True)

# ── Step 5: Save Excel ─────────────────────────────────────────────────────────
out_path = r'C:\Users\jho97\Downloads\PFS_Simulation_Result_meal3.xlsx'
with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
    df.to_excel(writer, sheet_name='전체결과', index=False)
    summary_df.to_excel(writer, sheet_name='중분류별요약', index=False)
    meta_updated.to_excel(writer, sheet_name='기준값메타', index=False)

print(f"\nSaved: {out_path}")

# ── Step 6: Generate Dashboard HTML ──────────────────────────────────────────
print("\nGenerating dashboard HTML...")

# Prepare scatter data (sample for performance - use all 1064)
scatter_data_kr_paper = []
scatter_data_kr_ns = []
for _, row in df.iterrows():
    scatter_data_kr_paper.append({
        'x': round(float(row['PNS']), 2),
        'y': round(float(row['PFS_raw']), 2),
        'label': str(row['제품명'])[:30],
        'cat': str(row['중분류'])
    })
    scatter_data_kr_ns.append({
        'x': round(float(row['PNS']), 2),
        'y': round(float(row['NS_Score_0100']), 2),
        'label': str(row['제품명'])[:30],
        'cat': str(row['중분류'])
    })

# Bar chart data - sorted by PNS_mean desc
summary_sorted = summary_df.sort_values('PNS_mean', ascending=False)
bar_labels = summary_sorted['중분류'].tolist()
bar_pfs_kr = summary_sorted['PNS_mean'].tolist()
bar_pfs_paper = summary_sorted['PFS_mean'].tolist()
bar_ns = summary_sorted['NS_mean'].tolist()

# Nutri-Score distribution
ns_grade_counts = df['NS_Grade'].value_counts()
ns_grades_order = ['A', 'B', 'C', 'D', 'E']
ns_donut_data = [int(ns_grade_counts.get(g, 0)) for g in ns_grades_order]

# Top-10 by PNS
top10 = df.nlargest(10, 'PNS')[['제품명', '중분류', 'PNS', 'PFS_raw', 'NS_Score_0100', 'NS_Grade']].copy()
top10_rows = []
for _, r in top10.iterrows():
    top10_rows.append({
        'name': str(r['제품명'])[:40],
        'cat': str(r['중분류']),
        'pfs_kr': round(float(r['PNS']), 1),
        'pfs_paper': round(float(r['PFS_raw']), 1),
        'ns': round(float(r['NS_Score_0100']), 1),
        'ns_grade': str(r['NS_Grade'])
    })

# MFDS stacked bar by PNS bins
bins = [0, 20, 40, 60, 80, 100]
bin_labels_list = ['E(0-20)', 'D(20-40)', 'C(40-60)', 'B(60-80)', 'A(80-100)']
df['PNS_bin'] = pd.cut(df['PNS'], bins=bins, labels=bin_labels_list, include_lowest=True)
mfds_stacked = {}
for b in bin_labels_list:
    grp = df[df['PNS_bin'] == b]
    total = len(grp)
    해당 = int((grp['MFDS'] == '해당').sum())
    해당아님 = total - 해당
    mfds_stacked[b] = {'해당': 해당, '해당아님': 해당아님, 'total': total}

# MFDS concordance: PNS grade E/D = MFDS 해당 concordance
# Concordance: MFDS해당 in low grades (E,D) + MFDS해당아님 in high grades (A,B,C)
mfds_high = df[df['PNS_Grade'].isin(['A', 'B', 'C'])]
mfds_low = df[df['PNS_Grade'].isin(['D', 'E'])]
concordant = (mfds_low['MFDS'] == '해당').sum() + (mfds_high['MFDS'] != '해당').sum()
concordance_rate = round(concordant / len(df) * 100, 1)
print(f"MFDS concordance rate: {concordance_rate}%")

# Grade distribution
grade_dist = df['PNS_Grade'].value_counts()
grade_dist_dict = {g: int(grade_dist.get(g, 0)) for g in ['A', 'B', 'C', 'D', 'E']}

import json

html_content = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PNS 시뮬레이션 대시보드 (EER=2300, 3끼 기준)</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.2/dist/chart.umd.min.js"></script>
<style>
  body {{ background-color: #1a1a2e; color: #e0e0e0; font-family: 'Segoe UI', sans-serif; }}
  .card {{ background-color: #16213e; border: 1px solid #0f3460; border-radius: 12px; }}
  .card-header {{ background-color: #0f3460; border-radius: 12px 12px 0 0 !important; color: #e0e0e0; font-weight: 600; }}
  .stat-card {{ background: linear-gradient(135deg, #0f3460, #16213e); border: 1px solid #e94560; border-radius: 12px; padding: 20px; text-align: center; }}
  .stat-value {{ font-size: 2rem; font-weight: 700; color: #e94560; }}
  .stat-label {{ font-size: 0.85rem; color: #a0a0c0; margin-top: 4px; }}
  .disclaimer {{ background: #1a0a00; border-left: 4px solid #e94560; padding: 12px 16px; border-radius: 4px; font-size: 0.82rem; color: #ffa07a; margin-bottom: 20px; }}
  .nav-tabs .nav-link {{ color: #a0a0c0; border-color: #0f3460; }}
  .nav-tabs .nav-link.active {{ background-color: #0f3460; color: #fff; border-color: #0f3460; }}
  table {{ color: #e0e0e0; }}
  .table-dark {{ --bs-table-bg: #16213e; --bs-table-striped-bg: #1a2a4e; }}
  .grade-a {{ color: #4ade80; font-weight: 700; }}
  .grade-b {{ color: #86efac; }}
  .grade-c {{ color: #fde047; }}
  .grade-d {{ color: #fb923c; }}
  .grade-e {{ color: #f87171; font-weight: 700; }}
  canvas {{ max-height: 500px; }}
  .section-title {{ color: #e94560; font-size: 1.1rem; font-weight: 600; margin-bottom: 16px; padding-bottom: 8px; border-bottom: 1px solid #0f3460; }}
  h1 {{ color: #e0e0e0; }}
  h2, h5 {{ color: #c0c0e0; }}
</style>
</head>
<body>
<div class="container-fluid py-4 px-4">

  <h1 class="mb-2">PNS 시뮬레이션 대시보드</h1>
  <p class="text-muted mb-3">Personal Nutrition Score (PNS) — 3모델 비교 분석</p>

  <div class="disclaimer">
    ※ 시뮬레이션 조건: EER 2,300 kcal (KDRI 2025, 30대 남성) / 3끼 기준 meal_ratio=0.333 적용 / DB 1,064개 한국 가공식품 / 트랜스지방 결측=만점 처리 / FVNL=0 처리로 뉴트리스코어 C points 과소 산출
  </div>

  <!-- Section 1: Overview Cards -->
  <div class="row g-3 mb-4">
    <div class="col-md col-6">
      <div class="stat-card">
        <div class="stat-value">1,064</div>
        <div class="stat-label">총 식품 수</div>
      </div>
    </div>
    <div class="col-md col-6">
      <div class="stat-card">
        <div class="stat-value">{df['PNS'].mean():.1f}</div>
        <div class="stat-label">PNS 평균 (±{df['PNS'].std():.1f})</div>
      </div>
    </div>
    <div class="col-md col-6">
      <div class="stat-card">
        <div class="stat-value">{df['PFS_raw'].mean():.1f}</div>
        <div class="stat-label">PFS 평균 (±{df['PFS_raw'].std():.1f})</div>
      </div>
    </div>
    <div class="col-md col-6">
      <div class="stat-card">
        <div class="stat-value">{df['NS_Score_0100'].mean():.1f}</div>
        <div class="stat-label">Nutri-Score 평균 (±{df['NS_Score_0100'].std():.1f})</div>
      </div>
    </div>
    <div class="col-md col-12 col-md-auto">
      <div class="stat-card">
        <div class="stat-value" style="font-size:1.3rem;">1식(3끼 기준)</div>
        <div class="stat-label">시뮬레이션 단위</div>
      </div>
    </div>
  </div>

  <!-- Section 2: Scatter Plots -->
  <div class="card mb-4">
    <div class="card-header">
      Section 2. 산점도 — 모델 간 상관관계
    </div>
    <div class="card-body">
      <ul class="nav nav-tabs mb-3" id="scatterTabs">
        <li class="nav-item">
          <button class="nav-link active" data-bs-toggle="tab" data-bs-target="#tab-kr-paper">PNS vs PFS</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" data-bs-toggle="tab" data-bs-target="#tab-kr-ns">PNS vs Nutri-Score</button>
        </li>
      </ul>
      <div class="tab-content">
        <div class="tab-pane fade show active" id="tab-kr-paper">
          <p class="text-center text-muted">Spearman r = <strong style="color:#e94560">{r_kr_paper:.4f}</strong></p>
          <canvas id="scatterKrPaper" height="380"></canvas>
        </div>
        <div class="tab-pane fade" id="tab-kr-ns">
          <p class="text-center text-muted">Spearman r = <strong style="color:#e94560">{r_kr_ns:.4f}</strong></p>
          <canvas id="scatterKrNs" height="380"></canvas>
        </div>
      </div>
    </div>
  </div>

  <!-- Section 3: Bar Chart 38 중분류 -->
  <div class="card mb-4">
    <div class="card-header">
      Section 3. 중분류별 평균 점수 (38개 카테고리, PNS 내림차순)
    </div>
    <div class="card-body">
      <canvas id="barChart" height="600"></canvas>
    </div>
  </div>

  <!-- Section 4: Nutri-Score -->
  <div class="card mb-4">
    <div class="card-header">
      Section 4. Nutri-Score 분포 및 Top-10
    </div>
    <div class="card-body">
      <div class="row">
        <div class="col-md-4">
          <canvas id="nsDonut" height="300"></canvas>
        </div>
        <div class="col-md-8">
          <h6 class="section-title">PNS 상위 10개 식품</h6>
          <table class="table table-dark table-sm table-striped">
            <thead><tr><th>#</th><th>식품명</th><th>카테고리</th><th>PNS</th><th>PFS</th><th>NS</th><th>NS등급</th></tr></thead>
            <tbody>
              {"".join(f'<tr><td>{i+1}</td><td>{r["name"]}</td><td>{r["cat"]}</td><td>{r["pfs_kr"]}</td><td>{r["pfs_paper"]}</td><td>{r["ns"]}</td><td class="grade-{r["ns_grade"].lower()}">{r["ns_grade"]}</td></tr>' for i, r in enumerate(top10_rows))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <!-- Section 5: MFDS -->
  <div class="card mb-4">
    <div class="card-header">
      Section 5. MFDS 경고 표시 vs PNS 등급 — 일치율 {concordance_rate}%
    </div>
    <div class="card-body">
      <canvas id="mfdsBar" height="300"></canvas>
    </div>
  </div>

</div>

<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js"></script>
<script>
// ── Data ──────────────────────────────────────────────────────────────────────
const scatterKrPaperData = {json.dumps(scatter_data_kr_paper)};
const scatterKrNsData = {json.dumps(scatter_data_kr_ns)};
const barLabels = {json.dumps(bar_labels)};
const barPfsKr = {json.dumps([round(v, 2) for v in bar_pfs_kr])};
const barPfsPaper = {json.dumps([round(v, 2) for v in bar_pfs_paper])};
const barNs = {json.dumps([round(v, 2) for v in bar_ns])};
const nsDonutData = {json.dumps(ns_donut_data)};
const mfdsStacked = {json.dumps(mfds_stacked)};
const binLabelsList = {json.dumps(bin_labels_list)};
const gradeDist = {json.dumps(grade_dist_dict)};

// ── Color helpers ─────────────────────────────────────────────────────────────
const GRADE_COLORS = {{ A: '#4ade80', B: '#86efac', C: '#fde047', D: '#fb923c', E: '#f87171' }};

// ── Section 2: Scatter plots ──────────────────────────────────────────────────
function makeScatter(canvasId, data, xLabel, yLabel) {{
  const ctx = document.getElementById(canvasId).getContext('2d');
  new Chart(ctx, {{
    type: 'scatter',
    data: {{
      datasets: [{{
        label: `${{xLabel}} vs ${{yLabel}}`,
        data: data.map(d => ({{ x: d.x, y: d.y }})),
        backgroundColor: 'rgba(233,69,96,0.4)',
        pointRadius: 3,
        pointHoverRadius: 6,
      }}]
    }},
    options: {{
      responsive: true,
      plugins: {{
        legend: {{ display: false }},
        tooltip: {{
          callbacks: {{
            label: (ctx) => {{
              const d = data[ctx.dataIndex];
              return `${{d.label}} | x:${{d.x}} y:${{d.y}}`;
            }}
          }}
        }}
      }},
      scales: {{
        x: {{ title: {{ display: true, text: xLabel, color: '#a0a0c0' }}, ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#2a2a4e' }}, min: 0, max: 100 }},
        y: {{ title: {{ display: true, text: yLabel, color: '#a0a0c0' }}, ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#2a2a4e' }}, min: 0, max: 100 }}
      }}
    }}
  }});
}}

makeScatter('scatterKrPaper', scatterKrPaperData, 'PNS', 'PFS');
makeScatter('scatterKrNs', scatterKrNsData, 'PNS', 'Nutri-Score (0-100)');

// ── Section 3: Horizontal bar chart ──────────────────────────────────────────
(function() {{
  const ctx = document.getElementById('barChart').getContext('2d');
  new Chart(ctx, {{
    type: 'bar',
    data: {{
      labels: barLabels,
      datasets: [
        {{ label: 'PNS', data: barPfsKr, backgroundColor: 'rgba(233,69,96,0.7)', borderColor: '#e94560', borderWidth: 1 }},
        {{ label: 'PFS', data: barPfsPaper, backgroundColor: 'rgba(54,162,235,0.7)', borderColor: '#36a2eb', borderWidth: 1 }},
        {{ label: 'Nutri-Score', data: barNs, backgroundColor: 'rgba(255,206,86,0.7)', borderColor: '#ffce56', borderWidth: 1 }},
      ]
    }},
    options: {{
      indexAxis: 'y',
      responsive: true,
      plugins: {{
        legend: {{ labels: {{ color: '#e0e0e0' }} }},
      }},
      scales: {{
        x: {{ ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#2a2a4e' }}, min: 0, max: 100 }},
        y: {{ ticks: {{ color: '#a0a0c0', font: {{ size: 11 }} }}, grid: {{ color: '#2a2a4e' }} }}
      }}
    }}
  }});
}})();

// ── Section 4: Donut ──────────────────────────────────────────────────────────
(function() {{
  const ctx = document.getElementById('nsDonut').getContext('2d');
  new Chart(ctx, {{
    type: 'doughnut',
    data: {{
      labels: ['A', 'B', 'C', 'D', 'E'],
      datasets: [{{ data: nsDonutData, backgroundColor: ['#4ade80','#86efac','#fde047','#fb923c','#f87171'], borderColor: '#1a1a2e', borderWidth: 2 }}]
    }},
    options: {{
      responsive: true,
      plugins: {{
        legend: {{ labels: {{ color: '#e0e0e0' }}, position: 'bottom' }},
        title: {{ display: true, text: 'Nutri-Score 등급 분포', color: '#e0e0e0' }}
      }}
    }}
  }});
}})();

// ── Section 5: MFDS Stacked Bar ───────────────────────────────────────────────
(function() {{
  const ctx = document.getElementById('mfdsBar').getContext('2d');
  const haedag = binLabelsList.map(b => mfdsStacked[b]?.해당 || 0);
  const notHaedag = binLabelsList.map(b => mfdsStacked[b]?.해당아님 || 0);
  new Chart(ctx, {{
    type: 'bar',
    data: {{
      labels: binLabelsList,
      datasets: [
        {{ label: 'MFDS 해당', data: haedag, backgroundColor: 'rgba(248,113,113,0.8)', borderColor: '#f87171', borderWidth: 1 }},
        {{ label: 'MFDS 해당아님', data: notHaedag, backgroundColor: 'rgba(74,222,128,0.8)', borderColor: '#4ade80', borderWidth: 1 }},
      ]
    }},
    options: {{
      responsive: true,
      plugins: {{
        legend: {{ labels: {{ color: '#e0e0e0' }} }},
        title: {{ display: true, text: `PNS 등급 구간별 MFDS 경고 분포 (일치율: {concordance_rate}%)`, color: '#e0e0e0' }}
      }},
      scales: {{
        x: {{ stacked: true, ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#2a2a4e' }} }},
        y: {{ stacked: true, ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#2a2a4e' }} }}
      }}
    }}
  }});
}})();
</script>
</body>
</html>"""

out_html = r'C:\Users\jho97\nutrition_simulator\pfs_dashboard.html'
with open(out_html, 'w', encoding='utf-8') as f:
    f.write(html_content)

size_kb = os.path.getsize(out_html) / 1024
print(f"\nDONE")
print(f"HTML saved: {out_html} ({size_kb:.1f} KB)")
