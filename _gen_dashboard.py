import sys, json
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import numpy as np
import pfs_simulation as sim
from scipy import stats

df = pd.read_excel('시뮬레이션 데이터.xlsx')
df['PNS']        = df.apply(sim.calc_pns, axis=1).round(2)
df['PFS_raw'] = df.apply(sim.calc_pfs, axis=1).round(2)
fns_results         = df.apply(sim.calc_nutriscore, axis=1)
df['NS_FNS']        = [r[0] for r in fns_results]
df['NS_Grade']      = [r[1] for r in fns_results]
df['NS_Score_0100'] = df['NS_FNS'].apply(sim.nutriscore_to_0100)
df['MFDS']          = df.apply(sim.calc_mfds, axis=1)

n_total = len(df)
ns_grade = df['NS_Grade'].value_counts().to_dict()
ns_a = ns_grade.get('A', 0)
ns_b = ns_grade.get('B', 0)
ns_c = ns_grade.get('C', 0)
ns_d = ns_grade.get('D', 0)
ns_e = ns_grade.get('E', 0)

r1, _ = stats.spearmanr(df['PNS'], df['PFS_raw'])
r2, _ = stats.spearmanr(df['PNS'], df['NS_Score_0100'])
r3, _ = stats.spearmanr(df['PFS_raw'], df['NS_Score_0100'])

sample = df.sample(min(500, n_total), random_state=42)
scatter_kr_paper = [{'x': round(float(row.PNS),2), 'y': round(float(row.PFS_raw),2), 'label': str(row['제품명'])} for _, row in sample.iterrows()]
scatter_kr_ns    = [{'x': round(float(row.PNS),2), 'y': round(float(row.NS_Score_0100),2), 'label': str(row['제품명'])} for _, row in sample.iterrows()]

summary = df.groupby('중분류').agg(
    PNS=('PNS','mean'),
    PFS=('PFS_raw','mean'),
    NS=('NS_Score_0100','mean')
).round(1).reset_index().sort_values('PNS', ascending=False)

def hist_bins(series):
    counts, _ = np.histogram(series, bins=list(range(0, 106, 5)))
    return counts.tolist()

bin_labels = [f'{i}~{i+5}' for i in range(0, 100, 5)]
mfds_dist = df['MFDS'].value_counts().to_dict()

mfds_rows = ''.join(
    f'<tr><td>{k}</td><td>{v:,}</td><td>{v/n_total*100:.1f}%</td></tr>'
    for k, v in mfds_dist.items()
)

html = f"""<!DOCTYPE html>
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
    ※ 시뮬레이션 조건: EER 2,300 kcal (KDRI 2025, 30대 남성) / 3끼 기준 meal_ratio=0.333 적용 /
    DB {n_total:,}개 한국 가공식품 / 트랜스지방 결측=만점 처리 / FVNL=0 처리로 뉴트리스코어 C points 과소 산출
  </div>

  <!-- Section 1: Overview Cards -->
  <div class="row g-3 mb-4">
    <div class="col-md col-6">
      <div class="stat-card">
        <div class="stat-value">{n_total:,}</div>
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
    <div class="card-header">Section 2. 산점도 — 모델 간 상관관계</div>
    <div class="card-body">
      <ul class="nav nav-tabs mb-3">
        <li class="nav-item"><button class="nav-link active" data-bs-toggle="tab" data-bs-target="#tab-s1">PNS vs PFS (r={r1:.3f})</button></li>
        <li class="nav-item"><button class="nav-link" data-bs-toggle="tab" data-bs-target="#tab-s2">PNS vs Nutri-Score (r={r2:.3f})</button></li>
      </ul>
      <div class="tab-content">
        <div class="tab-pane fade show active" id="tab-s1"><canvas id="scatterKrPaper" height="380"></canvas></div>
        <div class="tab-pane fade" id="tab-s2"><canvas id="scatterKrNs" height="380"></canvas></div>
      </div>
    </div>
  </div>

  <!-- Section 3: Bar Chart -->
  <div class="card mb-4">
    <div class="card-header">Section 3. 중분류별 평균 점수 비교</div>
    <div class="card-body"><canvas id="barChart" height="500"></canvas></div>
  </div>

  <!-- Section 4: Histogram -->
  <div class="card mb-4">
    <div class="card-header">Section 4. 점수 분포 히스토그램</div>
    <div class="card-body"><canvas id="histChart" height="350"></canvas></div>
  </div>

  <!-- Section 5: NS Donut + MFDS -->
  <div class="row g-4 mb-4">
    <div class="col-md-6">
      <div class="card h-100">
        <div class="card-header">Section 5a. Nutri-Score 등급 분포</div>
        <div class="card-body d-flex justify-content-center"><canvas id="nsDonut" style="max-height:320px;"></canvas></div>
      </div>
    </div>
    <div class="col-md-6">
      <div class="card h-100">
        <div class="card-header">Section 5b. 식약처 고열량·저영양 판정</div>
        <div class="card-body">
          <table class="table table-dark table-striped">
            <thead><tr><th>판정</th><th>건수</th><th>비율</th></tr></thead>
            <tbody>{mfds_rows}</tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <!-- Section 6: Correlation Table -->
  <div class="card mb-4">
    <div class="card-header">Section 6. 모델 간 Spearman 상관계수</div>
    <div class="card-body">
      <table class="table table-dark table-striped">
        <thead><tr><th>모델 A</th><th>모델 B</th><th>r</th><th>해석</th></tr></thead>
        <tbody>
          <tr><td>PNS</td><td>PFS</td><td>{r1:.3f}</td><td>중간 상관 ***</td></tr>
          <tr><td>PNS</td><td>Nutri-Score</td><td>{r2:.3f}</td><td>중간 상관 ***</td></tr>
          <tr><td>PFS</td><td>Nutri-Score</td><td>{r3:.3f}</td><td>약한 상관 ***</td></tr>
        </tbody>
      </table>
    </div>
  </div>

</div>

<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js"></script>
<script>
const scatterKrPaperData = {json.dumps(scatter_kr_paper, ensure_ascii=False)};
const scatterKrNsData    = {json.dumps(scatter_kr_ns, ensure_ascii=False)};

function makeScatter(id, data, xLabel, yLabel) {{
  new Chart(document.getElementById(id), {{
    type: 'scatter',
    data: {{ datasets: [{{ label: xLabel + ' vs ' + yLabel, data: data, backgroundColor: 'rgba(233,69,96,0.4)', pointRadius: 3 }}] }},
    options: {{
      responsive: true,
      plugins: {{
        legend: {{ labels: {{ color: '#e0e0e0' }} }},
        tooltip: {{ callbacks: {{ label: ctx => ctx.raw.label + ': (' + ctx.raw.x + ', ' + ctx.raw.y + ')' }} }}
      }},
      scales: {{
        x: {{ title: {{ display: true, text: xLabel, color: '#a0a0c0' }}, ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#0f3460' }} }},
        y: {{ title: {{ display: true, text: yLabel, color: '#a0a0c0' }}, ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#0f3460' }} }}
      }}
    }}
  }});
}}
makeScatter('scatterKrPaper', scatterKrPaperData, 'PNS', 'PFS');
makeScatter('scatterKrNs', scatterKrNsData, 'PNS', 'Nutri-Score (0-100)');

new Chart(document.getElementById('barChart'), {{
  type: 'bar',
  data: {{
    labels: {json.dumps(summary['중분류'].tolist(), ensure_ascii=False)},
    datasets: [
      {{ label: 'PNS',      data: {json.dumps(summary['PNS'].tolist())},    backgroundColor: 'rgba(233,69,96,0.7)' }},
      {{ label: 'PFS',   data: {json.dumps(summary['PFS'].tolist())},  backgroundColor: 'rgba(86,180,233,0.7)' }},
      {{ label: 'Nutri-Score', data: {json.dumps(summary['NS'].tolist())},         backgroundColor: 'rgba(74,222,128,0.7)' }}
    ]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ labels: {{ color: '#e0e0e0' }} }} }},
    scales: {{
      x: {{ ticks: {{ color: '#a0a0c0', maxRotation: 60 }}, grid: {{ color: '#0f3460' }} }},
      y: {{ min: 0, max: 100, ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#0f3460' }} }}
    }}
  }}
}});

new Chart(document.getElementById('histChart'), {{
  type: 'bar',
  data: {{
    labels: {json.dumps(bin_labels)},
    datasets: [
      {{ label: 'PNS',      data: {json.dumps(hist_bins(df['PNS']))},        backgroundColor: 'rgba(233,69,96,0.6)',  borderWidth: 0 }},
      {{ label: 'PFS',   data: {json.dumps(hist_bins(df['PFS_raw']))}, backgroundColor: 'rgba(86,180,233,0.6)', borderWidth: 0 }},
      {{ label: 'Nutri-Score', data: {json.dumps(hist_bins(df['NS_Score_0100']))}, backgroundColor: 'rgba(74,222,128,0.6)', borderWidth: 0 }}
    ]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ labels: {{ color: '#e0e0e0' }} }} }},
    scales: {{
      x: {{ ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#0f3460' }} }},
      y: {{ ticks: {{ color: '#a0a0c0' }}, grid: {{ color: '#0f3460' }} }}
    }}
  }}
}});

new Chart(document.getElementById('nsDonut'), {{
  type: 'doughnut',
  data: {{
    labels: ['A','B','C','D','E'],
    datasets: [{{ data: [{ns_a},{ns_b},{ns_c},{ns_d},{ns_e}], backgroundColor: ['#4ade80','#86efac','#fde047','#fb923c','#f87171'], borderColor: '#1a1a2e', borderWidth: 2 }}]
  }},
  options: {{
    plugins: {{
      legend: {{ labels: {{ color: '#e0e0e0' }}, position: 'bottom' }},
      tooltip: {{ callbacks: {{ label: ctx => ctx.label + ': ' + ctx.raw + '개 (' + (ctx.raw/{n_total}*100).toFixed(1) + '%)' }} }}
    }}
  }}
}});
</script>
</body>
</html>"""

with open('pfs_dashboard.html', 'w', encoding='utf-8') as f:
    f.write(html)
print(f'완료: {len(html):,} chars')
