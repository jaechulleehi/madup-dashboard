import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from pathlib import Path

st.set_page_config(page_title="마케팅 대시보드", page_icon="⚡", layout="wide")

st.markdown("""
<style>
/* KPI 카드 */
[data-testid="metric-container"] {
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 16px 20px;
}
[data-testid="metric-container"] label {
    color: #64748b !important;
    font-size: 12px !important;
    text-transform: uppercase;
    letter-spacing: 0.05em;
}
[data-testid="metric-container"] [data-testid="stMetricValue"] {
    font-size: 24px !important;
    font-weight: 700 !important;
    color: #f1f5f9 !important;
}
[data-testid="metric-container"] [data-testid="stMetricDelta"] {
    font-size: 12px !important;
}
/* 탭 */
[data-testid="stTabs"] button {
    font-size: 13px !important;
    font-weight: 600;
}
/* 구분선 간격 */
hr { margin: 12px 0 !important; border-color: #334155 !important; }
/* 데이터프레임 */
[data-testid="stDataFrame"] { border: 1px solid #334155; border-radius: 6px; }
/* 사이드바 */
[data-testid="stSidebar"] { background: #0d1829 !important; }
/* 전체 배경 */
.stApp { background: #0f172a; }
/* 섹션 헤더 */
h4 { font-size: 14px !important; margin-bottom: 8px !important; }
</style>
""", unsafe_allow_html=True)

DATA_DIR = Path(__file__).parent
JOIN_KEYS = ["일", "캠페인", "그룹", "소재"]


@st.cache_data(ttl=60)
def load_all_data():
    channel_files = sorted((DATA_DIR / "data" / "channel").glob("*.parquet"))
    af_files = sorted((DATA_DIR / "data" / "appsflyer").glob("*.parquet"))
    if not channel_files or not af_files:
        return None, None, None

    channel_df = pd.concat(
        [pd.read_parquet(f).assign(일=lambda d: pd.to_datetime(d["일"])) for f in channel_files],
        ignore_index=True,
    )
    af_df = pd.concat(
        [pd.read_parquet(f).assign(일=lambda d: pd.to_datetime(d["일"])) for f in af_files],
        ignore_index=True,
    )
    merged = pd.merge(
        channel_df,
        af_df[["일", "캠페인", "그룹", "소재", "미디어소스", "클릭", "회원가입", "구매", "구매매출"]],
        on=JOIN_KEYS,
        how="left",
        suffixes=("_ch", "_af"),
    )
    return channel_df, af_df, merged


channel_df, af_df, merged = load_all_data()

if merged is None:
    st.error("데이터 파일이 없습니다. data/channel/, data/appsflyer/ 폴더를 확인하세요.")
    st.stop()

# ── 사이드바 ──────────────────────────────────────────────
with st.sidebar:
    st.title("🔧 판단 기준 설정")

    date_min = merged["일"].min().date()
    date_max = merged["일"].max().date()
    date_range = st.date_input("날짜 범위", value=(date_min, date_max), min_value=date_min, max_value=date_max)

    channels = ["전체"] + sorted(merged["채널"].dropna().unique().tolist())
    sel_channel = st.selectbox("채널", channels)

    st.markdown("---")
    st.markdown("**액션 보드 기준**")
    roas_min = st.slider("확대 추천 최소 ROAS (%)", 100, 2000, 500, step=50)
    click_min = st.slider("최소 클릭 수 (샘플 기준)", 10, 500, 100, step=10)
    drop_threshold = st.slider("이상 감지 하락 기준 (%)", -80, -5, -20, step=5)

    st.markdown("---")
    if st.button("🔄 데이터 새로고침"):
        st.cache_data.clear()
        st.rerun()
    st.caption(f"최신 데이터: {date_max}")

# ── 필터 적용 ─────────────────────────────────────────────
df = merged.copy()
if len(date_range) == 2:
    df = df[(df["일"].dt.date >= date_range[0]) & (df["일"].dt.date <= date_range[1])]
if sel_channel != "전체":
    df = df[df["채널"] == sel_channel]

# ── 전일 데이터 ───────────────────────────────────────────
latest_date = df["일"].max()
prev_date = df["일"].sort_values().unique()
prev_date = prev_date[-2] if len(prev_date) >= 2 else None

df_today = df[df["일"] == latest_date]
df_prev = df[df["일"] == prev_date] if prev_date is not None else None


def delta_pct(curr, prev):
    if prev and prev != 0:
        return (curr - prev) / prev * 100
    return None


def fmt_delta(pct):
    if pct is None:
        return ""
    sign = "▲" if pct > 0 else "▼"
    return f"{sign} 전일比 {abs(pct):.1f}%"


# ── KPI 계산 ──────────────────────────────────────────────
def kpis(d):
    imp = d["노출"].sum()
    click = d["클릭_ch"].sum()
    cost = d["비용"].sum()
    signup = d["회원가입_af"].sum() if "회원가입_af" in d else d["회원가입_ch"].sum()
    purchase = d["구매_af"].sum() if "구매_af" in d else d["구매_ch"].sum()
    revenue = d["구매매출_af"].sum() if "구매매출_af" in d else d["구매매출_ch"].sum()
    roas = revenue / cost * 100 if cost > 0 else 0
    cpa = cost / purchase if purchase > 0 else 0
    ctr = click / imp * 100 if imp > 0 else 0
    cvr = purchase / click * 100 if click > 0 else 0
    return dict(imp=imp, click=click, cost=cost, signup=signup,
                purchase=purchase, revenue=revenue, roas=roas, cpa=cpa, ctr=ctr, cvr=cvr)


k = kpis(df_today)
kp = kpis(df_prev) if df_prev is not None else None

# ── 소재별 성과 집계 (액션 보드용) ───────────────────────
def creative_table(d):
    g = d.groupby(["채널", "캠페인", "그룹", "소재"]).agg(
        노출=("노출", "sum"),
        클릭=("클릭_ch", "sum"),
        비용=("비용", "sum"),
        구매=("구매_af", "sum") if "구매_af" in d else ("구매_ch", "sum"),
        구매매출=("구매매출_af", "sum") if "구매매출_af" in d else ("구매매출_ch", "sum"),
    ).reset_index()
    g["ROAS"] = (g["구매매출"] / g["비용"] * 100).round(1).fillna(0)
    g["CPA"] = (g["비용"] / g["구매"]).round(0).fillna(0)
    return g


ct_today = creative_table(df_today)
ct_prev = creative_table(df_prev) if df_prev is not None else None

# 전일比 ROAS 변화율
if ct_prev is not None:
    ct_prev_slim = ct_prev[["채널", "소재", "ROAS"]].rename(columns={"ROAS": "ROAS_prev"})
    ct_today = ct_today.merge(ct_prev_slim, on=["채널", "소재"], how="left")
    ct_today["ROAS_변화"] = ((ct_today["ROAS"] - ct_today["ROAS_prev"]) / ct_today["ROAS_prev"] * 100).round(1)
else:
    ct_today["ROAS_prev"] = None
    ct_today["ROAS_변화"] = None

충분_샘플 = ct_today["클릭"] >= click_min
추천_mask = 충분_샘플 & (ct_today["ROAS"] >= roas_min)
중단_mask = 충분_샘플 & (ct_today["ROAS"] < roas_min)
이상_mask = 충분_샘플 & (ct_today["ROAS_변화"].notna()) & (ct_today["ROAS_변화"] <= drop_threshold)

df_추천 = ct_today[추천_mask].sort_values("ROAS", ascending=False)
df_중단 = ct_today[중단_mask].sort_values("ROAS")
df_이상 = ct_today[이상_mask].sort_values("ROAS_변화")

# ══════════════════════════════════════════════════════════
# 탭 구성
# ══════════════════════════════════════════════════════════
st.title("⚡ 마케팅 성과 대시보드")

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "⚡ 액션 보드",
    "📅 트렌드",
    "📡 채널 분석",
    "🎯 소재 분석",
    "🔍 원본 데이터",
])

# ── TAB 1: 액션 보드 ──────────────────────────────────────
with tab1:
    # KPI 카드
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("ROAS", f"{k['roas']:.0f}%",
              fmt_delta(delta_pct(k['roas'], kp['roas'] if kp else None)))
    c2.metric("비용", f"₩{k['cost']:,.0f}",
              fmt_delta(delta_pct(k['cost'], kp['cost'] if kp else None)))
    c3.metric("구매 (AF)", f"{k['purchase']:,.0f}",
              fmt_delta(delta_pct(k['purchase'], kp['purchase'] if kp else None)))
    c4.metric("CPA", f"₩{k['cpa']:,.0f}",
              fmt_delta(delta_pct(k['cpa'], kp['cpa'] if kp else None)))

    c5, c6, c7, c8 = st.columns(4)
    c5.metric("노출", f"{k['imp']:,.0f}")
    c6.metric("클릭", f"{k['click']:,.0f}", f"CTR {k['ctr']:.2f}%")
    c7.metric("회원가입", f"{k['signup']:,.0f}")
    c8.metric("구매매출", f"₩{k['revenue']:,.0f}")

    st.markdown("---")

    # 이상 감지
    if not df_이상.empty:
        with st.container():
            st.error(f"🚨 이상 감지 — 전일比 {abs(drop_threshold)}% 이상 하락 소재 {len(df_이상)}개")
            cols = ["채널", "소재", "ROAS", "ROAS_prev", "ROAS_변화", "클릭", "비용"]
            st.dataframe(
                df_이상[cols].rename(columns={"ROAS_prev": "전일ROAS", "ROAS_변화": "변화율(%)"}),
                use_container_width=True, hide_index=True,
            )
    else:
        st.success("✅ 이상 감지 없음 — 전일比 급락 소재 없습니다.")

    st.markdown("---")

    col_l, col_r = st.columns(2)

    with col_l:
        st.markdown(f"#### ✅ 확대 추천 — ROAS ≥ {roas_min}% · 클릭 ≥ {click_min}")
        if df_추천.empty:
            st.info("기준에 맞는 소재가 없습니다.")
        else:
            display_cols = ["채널", "소재", "ROAS", "클릭", "비용", "구매매출"]
            if "ROAS_변화" in df_추천.columns:
                display_cols.insert(3, "ROAS_변화")
            st.dataframe(
                df_추천[display_cols].rename(columns={"ROAS_변화": "변화율(%)"}),
                use_container_width=True, hide_index=True,
            )

    with col_r:
        st.markdown(f"#### ⚠️ 중단 검토 — ROAS < {roas_min}% · 클릭 ≥ {click_min}")
        if df_중단.empty:
            st.info("기준에 맞는 소재가 없습니다.")
        else:
            display_cols = ["채널", "소재", "ROAS", "클릭", "비용", "구매매출"]
            if "ROAS_변화" in df_중단.columns:
                display_cols.insert(3, "ROAS_변화")
            st.dataframe(
                df_중단[display_cols].rename(columns={"ROAS_변화": "변화율(%)"}),
                use_container_width=True, hide_index=True,
            )

    st.caption(f"기준일: {latest_date.date()} | 샘플 부족(클릭 < {click_min})은 목록에서 제외됨")

# ── TAB 2: 트렌드 ─────────────────────────────────────────
with tab2:
    daily = df.groupby("일").agg(
        노출=("노출", "sum"),
        클릭=("클릭_ch", "sum"),
        비용=("비용", "sum"),
        회원가입=("회원가입_af", "sum") if "회원가입_af" in df else ("회원가입_ch", "sum"),
        구매=("구매_af", "sum") if "구매_af" in df else ("구매_ch", "sum"),
        구매매출=("구매매출_af", "sum") if "구매매출_af" in df else ("구매매출_ch", "sum"),
    ).reset_index()
    daily["ROAS"] = (daily["구매매출"] / daily["비용"] * 100).round(1)
    daily["CPA"] = (daily["비용"] / daily["구매"]).round(0)

    metric_opt = st.selectbox("지표 선택", ["ROAS", "구매매출", "비용", "구매", "클릭", "노출"])
    fig = px.line(daily, x="일", y=metric_opt, markers=True, title=f"일별 {metric_opt} 추이")
    st.plotly_chart(fig, use_container_width=True)

    col1, col2 = st.columns(2)
    with col1:
        fig2 = px.bar(daily, x="일", y="비용", title="일별 비용")
        st.plotly_chart(fig2, use_container_width=True)
    with col2:
        fig3 = px.line(daily, x="일", y="ROAS", markers=True, title="일별 ROAS (%)")
        st.plotly_chart(fig3, use_container_width=True)

# ── TAB 3: 채널 분석 ──────────────────────────────────────
with tab3:
    ch_agg = df.groupby("채널").agg(
        노출=("노출", "sum"),
        클릭=("클릭_ch", "sum"),
        비용=("비용", "sum"),
        구매=("구매_af", "sum") if "구매_af" in df else ("구매_ch", "sum"),
        구매매출=("구매매출_af", "sum") if "구매매출_af" in df else ("구매매출_ch", "sum"),
    ).reset_index()
    ch_agg["ROAS"] = (ch_agg["구매매출"] / ch_agg["비용"] * 100).round(1)
    ch_agg["CPA"] = (ch_agg["비용"] / ch_agg["구매"]).round(0)
    ch_agg["CTR"] = (ch_agg["클릭"] / ch_agg["노출"] * 100).round(2)

    col1, col2 = st.columns(2)
    with col1:
        fig = px.pie(ch_agg, names="채널", values="비용", title="채널별 비용 비중")
        st.plotly_chart(fig, use_container_width=True)
    with col2:
        fig = px.bar(ch_agg, x="채널", y="ROAS", color="채널", title="채널별 ROAS (%)")
        st.plotly_chart(fig, use_container_width=True)

    col3, col4 = st.columns(2)
    with col3:
        fig = px.bar(ch_agg, x="채널", y="구매매출", color="채널", title="채널별 구매매출")
        st.plotly_chart(fig, use_container_width=True)
    with col4:
        fig = px.scatter(ch_agg, x="비용", y="구매매출", color="채널",
                         size="구매", text="채널", title="비용 vs 구매매출")
        st.plotly_chart(fig, use_container_width=True)

    st.dataframe(ch_agg.style.format({
        "비용": "{:,.0f}", "구매매출": "{:,.0f}",
        "ROAS": "{:.1f}%", "CPA": "{:,.0f}", "CTR": "{:.2f}%",
    }), use_container_width=True)

# ── TAB 4: 소재 분석 ──────────────────────────────────────
with tab4:
    # 소재명에서 포맷/카테고리/AB 파싱
    def parse_creative(name):
        parts = str(name).split("_")
        fmt = parts[0] if len(parts) > 0 else ""
        category = parts[1] if len(parts) > 1 else ""
        ab = next((p for p in parts if p in ("A", "B", "C")), "단일")
        return fmt, category, ab

    ca = creative_table(df).copy()
    ca[["포맷", "카테고리", "AB"]] = ca["소재"].apply(
        lambda x: pd.Series(parse_creative(x))
    )

    col1, col2 = st.columns(2)
    with col1:
        fmt_agg = ca.groupby("포맷").agg(구매매출=("구매매출", "sum"), 비용=("비용", "sum")).reset_index()
        fmt_agg["ROAS"] = (fmt_agg["구매매출"] / fmt_agg["비용"] * 100).round(1)
        fig = px.bar(fmt_agg, x="포맷", y="ROAS", color="포맷", title="포맷별 ROAS (%)")
        st.plotly_chart(fig, use_container_width=True)
    with col2:
        cat_agg = ca.groupby("카테고리").agg(구매매출=("구매매출", "sum"), 비용=("비용", "sum")).reset_index()
        cat_agg["ROAS"] = (cat_agg["구매매출"] / cat_agg["비용"] * 100).round(1)
        fig = px.bar(cat_agg, x="카테고리", y="ROAS", color="카테고리", title="카테고리별 ROAS (%)")
        st.plotly_chart(fig, use_container_width=True)

    ab_agg = ca.groupby("AB").agg(구매매출=("구매매출", "sum"), 비용=("비용", "sum"), 클릭=("클릭", "sum")).reset_index()
    ab_agg["ROAS"] = (ab_agg["구매매출"] / ab_agg["비용"] * 100).round(1)
    col3, col4 = st.columns(2)
    with col3:
        fig = px.bar(ab_agg, x="AB", y="ROAS", color="AB", title="A/B 시안별 ROAS (%)")
        st.plotly_chart(fig, use_container_width=True)
    with col4:
        sort_col = st.selectbox("정렬 기준", ["ROAS", "구매매출", "비용", "클릭"], key="creative_sort")
        top_n = st.slider("상위 N개", 5, 20, 10)
        top_df = ca.nlargest(top_n, sort_col)
        fig = px.bar(top_df, x="소재", y=sort_col, color="채널",
                     title=f"소재별 {sort_col} TOP {top_n}",
                     hover_data=["캠페인", "그룹", "ROAS", "비용"])
        fig.update_xaxes(tickangle=45)
        st.plotly_chart(fig, use_container_width=True)

# ── TAB 5: 원본 데이터 ────────────────────────────────────
with tab5:
    src = st.radio("데이터 소스", ["조인 데이터", "채널 원본", "앱스플라이어 원본"], horizontal=True)
    view = {"조인 데이터": df, "채널 원본": channel_df, "앱스플라이어 원본": af_df}[src]
    st.dataframe(view, use_container_width=True)
    st.download_button(
        "📥 CSV 다운로드",
        data=view.to_csv(index=False, encoding="utf-8-sig"),
        file_name=f"export_{src.replace(' ', '_')}.csv",
        mime="text/csv",
    )
