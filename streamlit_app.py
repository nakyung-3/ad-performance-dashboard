"""
광고 성과 대시보드 v3 — 옵션 A (홈 뷰 중심형)
- 홈: 이상 감지 + 채널 목표 대비 + 오늘의 소재
- 소재: 리더보드 + 타입/AB 파싱 + 유지·확대·검토 라벨
- 추이: 일별 트렌드 + 채널별 스택
- 보고: 주간 요약 + CSV
"""

import glob
import os
import re

import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="광고 성과 대시보드",
    page_icon=":material/monitoring:",
    layout="wide",
)

# 전역 밀도 압축 CSS
st.markdown("""
<style>
section[data-testid="stMain"] > div { padding-top: 0.6rem !important; }
[data-testid="stSidebar"] > div:first-child { padding-top: 0.8rem !important; }
[data-testid="metric-container"] { padding: 0.5rem 0.65rem !important; }
[data-testid="stMetricValue"] { font-size: 1.15rem !important; }
[data-testid="stMetricLabel"] { font-size: 0.7rem !important; }
[data-testid="stTabs"] [data-baseweb="tab"] { padding: 6px 12px !important; font-size: 0.8rem !important; }
[data-testid="stVerticalBlock"] { gap: 0.4rem !important; }
[data-testid="stHorizontalBlock"] { gap: 0.4rem !important; }
h2 { font-size: 1.1rem !important; margin-bottom: 0.3rem !important; }
p, .stMarkdown p { font-size: 0.82rem !important; margin-bottom: 0.2rem !important; }
</style>
""", unsafe_allow_html=True)

# ─── 팔레트 ───────────────────────────────────────────────────────────────────
BLUE   = "#2563EB"
GREEN  = "#16A34A"
VIOLET = "#7C3AED"
RED    = "#DC2626"
YELLOW = "#D97706"
CYAN   = "#0891B2"
ORANGE = "#EA580C"

CHANNEL_COLORS = {"구글": BLUE, "메타": VIOLET, "네이버": GREEN}

# ─── KPI 목표값 (CLAUDE.md 기준) ──────────────────────────────────────────────
ROAS_TARGET = {"구글": 800, "메타": 600, "네이버_일반KW": 1000, "네이버_브랜드KW": 2000}
CPP_LIMIT   = {"구글": 10000, "메타": 12000, "네이버": 8000}
CTR_WARN    = 10.0
AB_MIN_CLICK = 100

# ─── 소재명 파서 ──────────────────────────────────────────────────────────────
_CREATIVE_RE = re.compile(
    r'^(VID|IMG|CRS|TXT)_(.+?)_(봄|여름|가을|겨울|설날|추석|BF|NY|기획전)(?:_(A|B))?_(v\d+)$'
)

def parse_creative(name: str) -> dict:
    m = _CREATIVE_RE.match(name)
    if not m:
        return {"type": "기타", "message": name, "season": "-", "ab": None, "version": "-"}
    return {
        "type": m.group(1),
        "message": m.group(2),
        "season": m.group(3),
        "ab": m.group(4),
        "version": m.group(5),
    }

# ─── 데이터 로딩 ─────────────────────────────────────────────────────────────

@st.cache_data(ttl=300)
def load_channel(data_dir: str) -> pd.DataFrame:
    files = glob.glob(os.path.join(data_dir, "*_channel.*"))
    if not files:
        return pd.DataFrame()
    dfs = []
    for f in files:
        dfs.append(pd.read_parquet(f) if f.endswith(".parquet") else pd.read_csv(f))
    df = pd.concat(dfs, ignore_index=True)
    df = df.rename(columns={
        "일": "date", "채널": "channel", "채널분류": "channel_type",
        "캠페인": "campaign", "캠페인목적": "campaign_goal",
        "그룹": "group", "소재": "creative",
        "노출": "impression", "클릭": "click", "비용": "cost",
        "회원가입": "signup", "구매": "purchase", "구매매출": "revenue",
    })
    df["date"] = pd.to_datetime(df["date"])
    return df.drop_duplicates()


@st.cache_data(ttl=300)
def load_appsflyer(data_dir: str) -> pd.DataFrame:
    files = glob.glob(os.path.join(data_dir, "*_appsflyer*.*"))
    if not files:
        return pd.DataFrame()
    dfs = []
    for f in files:
        dfs.append(pd.read_parquet(f) if f.endswith(".parquet") else pd.read_csv(f))
    df = pd.concat(dfs, ignore_index=True)
    df = df.rename(columns={
        "일": "date", "미디어소스": "media_source",
        "캠페인": "campaign", "그룹": "group", "소재": "creative",
        "클릭": "af_click", "회원가입": "af_signup",
        "구매": "af_purchase", "구매매출": "af_revenue",
    })
    df["date"] = pd.to_datetime(df["date"])
    return df.drop_duplicates()


@st.cache_data(ttl=300)
def join_data(ch: pd.DataFrame, af: pd.DataFrame) -> pd.DataFrame:
    if ch.empty:
        return ch
    if af.empty:
        return ch
    return ch.merge(
        af[["date", "campaign", "group", "creative",
            "af_click", "af_signup", "af_purchase", "af_revenue"]],
        on=["date", "campaign", "group", "creative"],
        how="left",
    )

# ─── 사이드바 ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("#### :material/folder_open: 데이터 경로")
    DATA_DIR = st.text_input("CSV 폴더", value=r"C:\Users\MADUP\Downloads",
                             label_visibility="collapsed")
    st.caption("파일명: `YYYY-MM-DD_channel.parquet`")
    st.markdown("---")

    ch_raw = load_channel(DATA_DIR)
    af_raw = load_appsflyer(DATA_DIR)
    df_all = join_data(ch_raw, af_raw)

    if df_all.empty:
        st.error("CSV/Parquet 파일을 찾을 수 없습니다.")
        st.stop()

    st.markdown("#### :material/filter_list: 필터")
    min_d = df_all["date"].min().date()
    max_d = df_all["date"].max().date()
    date_range = st.date_input("기간", value=(min_d, max_d),
                               min_value=min_d, max_value=max_d)

    channels  = sorted(df_all["channel"].dropna().unique())
    sel_ch    = st.multiselect("채널", channels, default=channels)
    campaigns = sorted(df_all["campaign"].dropna().unique())
    sel_cmp   = st.multiselect("캠페인", campaigns, default=campaigns)

    st.markdown("---")
    if st.button(":material/restart_alt: 초기화", type="tertiary"):
        st.cache_data.clear()
        st.rerun()
    st.caption(f"총 {len(df_all):,}행 | {len(channels)}개 채널")

# ─── 필터 적용 ────────────────────────────────────────────────────────────────
fdf = df_all.copy()
if len(date_range) == 2:
    fdf = fdf[(fdf["date"] >= pd.Timestamp(date_range[0])) &
              (fdf["date"] <= pd.Timestamp(date_range[1]))]
if sel_ch:
    fdf = fdf[fdf["channel"].isin(sel_ch)]
if sel_cmp:
    fdf = fdf[fdf["campaign"].isin(sel_cmp)]

# ─── 집계 ────────────────────────────────────────────────────────────────────
total_cost       = fdf["cost"].sum()
total_impression = fdf["impression"].sum()
total_click      = fdf["click"].sum()
total_purchase   = fdf["purchase"].sum()
total_revenue    = fdf["revenue"].sum()
total_signup     = fdf["signup"].sum()

ctr  = total_click / total_impression * 100 if total_impression else 0
roas = total_revenue / total_cost * 100 if total_cost else 0
cpp  = total_cost / total_purchase if total_purchase else 0
cvr  = total_purchase / total_click * 100 if total_click else 0
cpc  = total_cost / total_click if total_click else 0

daily = (fdf.groupby("date")
         .agg(cost=("cost","sum"), click=("click","sum"),
              purchase=("purchase","sum"), revenue=("revenue","sum"),
              impression=("impression","sum"))
         .reset_index().sort_values("date"))
daily["ROAS"] = (daily["revenue"] / daily["cost"] * 100).fillna(0)
daily["CTR"]  = (daily["click"] / daily["impression"] * 100).fillna(0)

ch_sum = (fdf.groupby("channel")
          .agg(cost=("cost","sum"), click=("click","sum"),
               impression=("impression","sum"), purchase=("purchase","sum"),
               revenue=("revenue","sum"), signup=("signup","sum"))
          .reset_index())
ch_sum["ROAS"] = (ch_sum["revenue"] / ch_sum["cost"] * 100).round(1)
ch_sum["CTR"]  = (ch_sum["click"] / ch_sum["impression"] * 100).round(2)
ch_sum["CPC"]  = (ch_sum["cost"] / ch_sum["click"]).round(0)
ch_sum["CVR"]  = (ch_sum["purchase"] / ch_sum["click"] * 100).round(2)
ch_sum["CPP"]  = (ch_sum["cost"] / ch_sum["purchase"]).round(0)
ch_sum["color"]= ch_sum["channel"].map(CHANNEL_COLORS).fillna(ORANGE)

creative_sum = (fdf.groupby(["channel", "campaign", "campaign_goal", "group", "creative"])
                .agg(cost=("cost","sum"), click=("click","sum"),
                     impression=("impression","sum"), purchase=("purchase","sum"),
                     revenue=("revenue","sum"), signup=("signup","sum"))
                .reset_index())
creative_sum["ROAS"] = (creative_sum["revenue"] / creative_sum["cost"] * 100).round(1)
creative_sum["CTR"]  = (creative_sum["click"] / creative_sum["impression"] * 100).round(2)
creative_sum["CVR"]  = (creative_sum["purchase"] / creative_sum["click"] * 100).round(2)
creative_sum["CPC"]  = (creative_sum["cost"] / creative_sum["click"]).round(0)
creative_sum["CPP"]  = (creative_sum["cost"] / creative_sum["purchase"]).round(0)
creative_sum["color"]= creative_sum["channel"].map(CHANNEL_COLORS).fillna(ORANGE)

parsed = creative_sum["creative"].apply(parse_creative)
creative_sum["소재타입"] = parsed.apply(lambda x: x["type"])
creative_sum["메시지"]   = parsed.apply(lambda x: x["message"])
creative_sum["시즌"]     = parsed.apply(lambda x: x["season"])
creative_sum["AB"]       = parsed.apply(lambda x: x["ab"] if x["ab"] else "-")
creative_sum["버전"]     = parsed.apply(lambda x: x["version"])

def get_action(row):
    ch = row["channel"]
    target = ROAS_TARGET.get(ch, 800)
    if row["click"] < AB_MIN_CLICK and row["AB"] != "-":
        return "⚖️ 판단보류"
    if row["ROAS"] >= target * 1.5:
        return "📈 확대"
    elif row["ROAS"] >= target:
        return "✅ 유지"
    else:
        return "⚠️ 검토"

creative_sum["액션"] = creative_sum.apply(get_action, axis=1)

# ─── 이상 감지 ────────────────────────────────────────────────────────────────
alerts = []
for _, r in ch_sum.iterrows():
    ch = r["channel"]
    target = ROAS_TARGET.get(ch, 800)
    cpp_lim = CPP_LIMIT.get(ch, 10000)
    if r["ROAS"] < target:
        alerts.append(("red", f'{ch} ROAS {r["ROAS"]:.0f}% — 목표({target}%) 미달'))
    elif r["ROAS"] >= target * 1.5:
        alerts.append(("green", f'{ch} ROAS {r["ROAS"]:.0f}% — 목표 대비 +{r["ROAS"]-target:.0f}%p 초과'))
    else:
        alerts.append(("green", f'{ch} ROAS {r["ROAS"]:.0f}% — 목표 달성'))
    if r["CPP"] > cpp_lim:
        alerts.append(("amber", f'{ch} CPP ₩{r["CPP"]:,.0f} — 상한(₩{cpp_lim:,}) 초과'))
    if r["CTR"] > CTR_WARN:
        alerts.append(("amber", f'{ch} CTR {r["CTR"]:.2f}% — 이상치 체크 필요'))

ab_pending = creative_sum[(creative_sum["AB"] != "-") & (creative_sum["click"] < AB_MIN_CLICK)]
if not ab_pending.empty:
    alerts.append(("gray", f'AB테스트 {len(ab_pending)}건 — 데이터 부족(클릭 {AB_MIN_CLICK}건 미만), 판단 보류'))

icon_map = {"red": ":material/error:", "green": ":material/check_circle:",
            "amber": ":material/warning:", "gray": ":material/info:"}

# ─── 헤더 ─────────────────────────────────────────────────────────────────────
with st.container(horizontal=True, horizontal_alignment="distribute",
                  vertical_alignment="center"):
    st.markdown("#### :material/monitoring: 광고 성과 대시보드")
    st.caption(f"기간 {fdf['date'].min().date()} ~ {fdf['date'].max().date()} | 채널 기준")

# ─── KPI 카드 ─────────────────────────────────────────────────────────────────
with st.container(horizontal=True):
    st.metric("총 비용", f"₩{total_cost:,.0f}", border=True)
    st.metric("ROAS", f"{roas:.1f}%", border=True)
    st.metric("구매", f"{total_purchase:,.0f}", border=True)
    st.metric("매출", f"₩{total_revenue:,.0f}", border=True)
    st.metric("CTR", f"{ctr:.2f}%", border=True)
    st.metric("CVR", f"{cvr:.2f}%", border=True)
    st.metric("CPC", f"₩{cpc:,.0f}", border=True)
    st.metric("CPP", f"₩{cpp:,.0f}", border=True)

# ─── 탭 ──────────────────────────────────────────────────────────────────────
tab_home, tab_creative, tab_trend, tab_report = st.tabs([
    ":material/home: 홈",
    ":material/palette: 소재 분석",
    ":material/trending_up: 추이",
    ":material/summarize: 보고",
])

# ══════════════════════════════════════════════════════════════════════════════
# 탭 1 — 홈
# ══════════════════════════════════════════════════════════════════════════════
with tab_home:
    col_left, col_right = st.columns([3, 2])

    with col_left:
        with st.container(border=True):
            st.markdown("**:material/bar_chart: 채널별 ROAS — 목표 대비**")

            # 목표선 데이터
            target_df = pd.DataFrame([
                {"channel": ch, "target": ROAS_TARGET.get(ch, 800)}
                for ch in ch_sum["channel"]
            ])
            merged = ch_sum.merge(target_df, on="channel")

            bars = (alt.Chart(merged)
                    .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                    .encode(
                        x=alt.X("channel:N", title=None, axis=alt.Axis(labelAngle=0)),
                        y=alt.Y("ROAS:Q", title="ROAS (%)", axis=alt.Axis(format=".0f")),
                        color=alt.Color("color:N", scale=None, legend=None),
                        tooltip=[
                            alt.Tooltip("channel:N", title="채널"),
                            alt.Tooltip("ROAS:Q", title="실제 ROAS", format=".1f"),
                            alt.Tooltip("target:Q", title="목표 ROAS"),
                            alt.Tooltip("cost:Q", title="비용", format=","),
                        ]
                    ))

            targets = (alt.Chart(merged)
                       .mark_rule(color=RED, strokeDash=[4, 3], strokeWidth=1.5)
                       .encode(
                           x="channel:N",
                           y="target:Q",
                           tooltip=[alt.Tooltip("target:Q", title="목표 ROAS")]
                       ))

            st.altair_chart((bars + targets).properties(height=210))

            st.caption(":material/remove: 빨간 점선 = 채널 목표 ROAS")

    with col_right:
        with st.container(border=True, height="stretch"):
            st.markdown("**:material/notifications: 이상 감지**")
            for level, msg in alerts:
                icon = icon_map.get(level, ":material/info:")
                if level == "red":
                    st.error(msg, icon=icon)
                elif level == "green":
                    st.success(msg, icon=icon)
                elif level == "amber":
                    st.warning(msg, icon=icon)
                else:
                    st.info(msg, icon=icon)


    with st.container(border=True):
        st.markdown("**:material/star: 오늘의 주목 소재 — ROAS Top 5**")

        top5 = creative_sum.nlargest(5, "ROAS")
        bottom3 = creative_sum[creative_sum["ROAS"] > 0].nsmallest(3, "ROAS")

        col_t, col_b = st.columns(2)

        with col_t:
            st.caption("상위 소재 (확대 검토)")
            st.dataframe(
                top5[["creative", "소재타입", "AB", "channel", "ROAS", "cost", "purchase", "액션"]],
                column_config={
                    "creative":  st.column_config.TextColumn("소재"),
                    "소재타입": st.column_config.TextColumn("타입", width="small"),
                    "AB":        st.column_config.TextColumn("AB", width="small"),
                    "channel":   st.column_config.TextColumn("채널", width="small"),
                    "ROAS":      st.column_config.ProgressColumn(
                                     "ROAS", format="%.1f%%",
                                     min_value=0,
                                     max_value=float(creative_sum["ROAS"].max() * 1.1)),
                    "cost":      st.column_config.NumberColumn("비용", format="₩%,.0f"),
                    "purchase":  st.column_config.NumberColumn("구매", format="%,"),
                    "액션":      st.column_config.TextColumn("액션"),
                },
                hide_index=True,
            )

        with col_b:
            st.caption("하위 소재 (검토 필요)")
            st.dataframe(
                bottom3[["creative", "소재타입", "AB", "channel", "ROAS", "cost", "purchase", "액션"]],
                column_config={
                    "creative":  st.column_config.TextColumn("소재"),
                    "소재타입": st.column_config.TextColumn("타입", width="small"),
                    "AB":        st.column_config.TextColumn("AB", width="small"),
                    "channel":   st.column_config.TextColumn("채널", width="small"),
                    "ROAS":      st.column_config.NumberColumn("ROAS", format="%.1f%%"),
                    "cost":      st.column_config.NumberColumn("비용", format="₩%,.0f"),
                    "purchase":  st.column_config.NumberColumn("구매", format="%,"),
                    "액션":      st.column_config.TextColumn("액션"),
                },
                hide_index=True,
            )

# ══════════════════════════════════════════════════════════════════════════════
# 탭 2 — 소재 분석
# ══════════════════════════════════════════════════════════════════════════════
with tab_creative:
    ctrl1, ctrl2, ctrl3 = st.columns([2, 2, 1])
    with ctrl1:
        sort_by = st.segmented_control("정렬 기준", ["ROAS", "revenue", "cost", "CTR", "purchase"], default="ROAS")
    with ctrl2:
        type_filter = st.multiselect("소재 타입", ["VID", "IMG", "CRS", "TXT"],
                                     default=["VID", "IMG", "CRS", "TXT"])
    with ctrl3:
        top_n = st.slider("상위 N", 5, 30, 15)

    cs = creative_sum[creative_sum["소재타입"].isin(type_filter)] if type_filter else creative_sum
    top = cs.nlargest(top_n, sort_by)

    col1, col2 = st.columns([3, 2])

    with col1:
        with st.container(border=True):
            st.markdown(f"**:material/bar_chart: 소재별 {sort_by} Top {top_n}**")
            bar = (alt.Chart(top)
                   .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                   .encode(
                       y=alt.Y("creative:N", sort="-x", title=None,
                               axis=alt.Axis(labelLimit=220)),
                       x=alt.X(f"{sort_by}:Q", title=sort_by,
                               axis=alt.Axis(format=",.0f")),
                       color=alt.Color("color:N", scale=None, legend=None),
                       tooltip=[
                           alt.Tooltip("creative:N", title="소재"),
                           alt.Tooltip("소재타입:N", title="타입"),
                           alt.Tooltip("AB:N", title="AB"),
                           alt.Tooltip("channel:N", title="채널"),
                           alt.Tooltip("ROAS:Q", title="ROAS (%)", format=".1f"),
                           alt.Tooltip("cost:Q", title="비용", format=","),
                           alt.Tooltip("revenue:Q", title="매출", format=","),
                           alt.Tooltip("액션:N", title="액션"),
                       ]
                   ).properties(height=max(220, top_n * 22)))
            st.altair_chart(bar)

    with col2:
        with st.container(border=True):
            st.markdown("**:material/bubble_chart: 비용 vs ROAS**")
            scatter = (alt.Chart(cs)
                       .mark_circle(opacity=0.75)
                       .encode(
                           x=alt.X("cost:Q", title="비용", axis=alt.Axis(format=",.0f")),
                           y=alt.Y("ROAS:Q", title="ROAS (%)"),
                           size=alt.Size("purchase:Q", title="구매",
                                         scale=alt.Scale(range=[40, 500])),
                           color=alt.Color("channel:N",
                                           scale=alt.Scale(
                                               domain=list(CHANNEL_COLORS.keys()),
                                               range=list(CHANNEL_COLORS.values())),
                                           legend=alt.Legend(title="채널")),
                           tooltip=[
                               alt.Tooltip("creative:N", title="소재"),
                               alt.Tooltip("소재타입:N", title="타입"),
                               alt.Tooltip("channel:N", title="채널"),
                               alt.Tooltip("cost:Q", title="비용", format=","),
                               alt.Tooltip("ROAS:Q", title="ROAS (%)", format=".1f"),
                               alt.Tooltip("purchase:Q", title="구매"),
                               alt.Tooltip("액션:N", title="액션"),
                           ]
                       ).properties(height=max(220, top_n * 22)))
            st.altair_chart(scatter)


    with st.container(border=True):
        st.markdown("**:material/table: 소재 리더보드 전체**")
        st.dataframe(
            cs.sort_values(sort_by, ascending=False)[
                ["액션", "creative", "소재타입", "메시지", "시즌", "AB", "버전",
                 "channel", "campaign_goal", "group",
                 "cost", "impression", "click", "CTR", "CPC",
                 "signup", "purchase", "CVR", "CPP", "revenue", "ROAS"]
            ],
            column_config={
                "액션":          st.column_config.TextColumn("액션", width="small"),
                "creative":      st.column_config.TextColumn("소재"),
                "소재타입":      st.column_config.TextColumn("타입", width="small"),
                "메시지":        st.column_config.TextColumn("메시지"),
                "시즌":          st.column_config.TextColumn("시즌", width="small"),
                "AB":            st.column_config.TextColumn("AB", width="small"),
                "버전":          st.column_config.TextColumn("버전", width="small"),
                "channel":       st.column_config.TextColumn("채널", width="small"),
                "campaign_goal": st.column_config.TextColumn("캠페인 목적"),
                "group":         st.column_config.TextColumn("그룹", width="small"),
                "cost":          st.column_config.NumberColumn("비용", format="₩%,.0f"),
                "impression":    st.column_config.NumberColumn("노출", format="%,"),
                "click":         st.column_config.NumberColumn("클릭", format="%,"),
                "CTR":           st.column_config.NumberColumn("CTR", format="%.2f%%"),
                "CPC":           st.column_config.NumberColumn("CPC", format="₩%,.0f"),
                "signup":        st.column_config.NumberColumn("회원가입", format="%,"),
                "purchase":      st.column_config.NumberColumn("구매", format="%,"),
                "CVR":           st.column_config.NumberColumn("CVR", format="%.2f%%"),
                "CPP":           st.column_config.NumberColumn("CPP", format="₩%,.0f"),
                "revenue":       st.column_config.NumberColumn("매출", format="₩%,.0f"),
                "ROAS":          st.column_config.ProgressColumn(
                                     "ROAS", format="%.1f%%",
                                     min_value=0,
                                     max_value=float(creative_sum["ROAS"].max() * 1.1)),
            },
            hide_index=True,
        )

# ══════════════════════════════════════════════════════════════════════════════
# 탭 3 — 추이
# ══════════════════════════════════════════════════════════════════════════════
with tab_trend:
    metric_opt = st.segmented_control(
        "지표", ["비용", "ROAS", "구매", "클릭", "노출", "CTR"],
        default="ROAS",
    )
    metric_map = {
        "비용": ("cost", ",.0f"), "ROAS": ("ROAS", ".1f"),
        "구매": ("purchase", ",.0f"), "클릭": ("click", ",.0f"),
        "노출": ("impression", ",.0f"), "CTR": ("CTR", ".2f"),
    }
    col_key, fmt = metric_map[metric_opt]

    with st.container(border=True):
        st.markdown(f"**:material/show_chart: 일별 {metric_opt} 추이**")
        area = (alt.Chart(daily).mark_area(color=BLUE, opacity=0.1)
                .encode(x="date:T", y=f"{col_key}:Q"))
        line = (alt.Chart(daily)
                .mark_line(color=BLUE, strokeWidth=2.5)
                .encode(
                    x=alt.X("date:T", title="날짜"),
                    y=alt.Y(f"{col_key}:Q", title=metric_opt,
                            axis=alt.Axis(format=fmt)),
                    tooltip=[
                        alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"),
                        alt.Tooltip(f"{col_key}:Q", title=metric_opt, format=fmt),
                    ]
                ))
        point = alt.Chart(daily).mark_point(color=BLUE, filled=True, size=60).encode(
            x="date:T", y=f"{col_key}:Q")
        st.altair_chart((area + line + point).properties(height=200))


    daily_ch = (fdf.groupby(["date", "channel"])
                .agg(cost=("cost","sum"), revenue=("revenue","sum"),
                     purchase=("purchase","sum"), click=("click","sum"),
                     impression=("impression","sum"))
                .reset_index())
    daily_ch["ROAS"] = (daily_ch["revenue"] / daily_ch["cost"] * 100).round(1)

    col1, col2 = st.columns(2)
    with col1:
        with st.container(border=True):
            st.markdown("**:material/stacked_bar_chart: 채널별 일별 비용**")
            bar_ch = (alt.Chart(daily_ch).mark_bar()
                      .encode(
                          x=alt.X("date:T", title="날짜"),
                          y=alt.Y("cost:Q", title="비용", axis=alt.Axis(format=",.0f")),
                          color=alt.Color("channel:N",
                                          scale=alt.Scale(
                                              domain=list(CHANNEL_COLORS.keys()),
                                              range=list(CHANNEL_COLORS.values())),
                                          legend=alt.Legend(title="채널")),
                          tooltip=[
                              alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"),
                              alt.Tooltip("channel:N", title="채널"),
                              alt.Tooltip("cost:Q", title="비용", format=","),
                          ]
                      ).properties(height=200))
            st.altair_chart(bar_ch)

    with col2:
        with st.container(border=True):
            st.markdown("**:material/percent: 채널별 일별 ROAS**")
            line_ch = (alt.Chart(daily_ch).mark_line(strokeWidth=2)
                       .encode(
                           x=alt.X("date:T", title="날짜"),
                           y=alt.Y("ROAS:Q", title="ROAS (%)",
                                   axis=alt.Axis(format=".1f")),
                           color=alt.Color("channel:N",
                                           scale=alt.Scale(
                                               domain=list(CHANNEL_COLORS.keys()),
                                               range=list(CHANNEL_COLORS.values())),
                                           legend=alt.Legend(title="채널")),
                           tooltip=[
                               alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"),
                               alt.Tooltip("channel:N", title="채널"),
                               alt.Tooltip("ROAS:Q", title="ROAS (%)", format=".1f"),
                           ]
                       ).properties(height=200))
            st.altair_chart(line_ch)

# ══════════════════════════════════════════════════════════════════════════════
# 탭 4 — 보고
# ══════════════════════════════════════════════════════════════════════════════
with tab_report:
    st.markdown("**:material/summarize: 채널별 성과 요약**")

    with st.container(border=True):
        report_df = ch_sum[["channel", "cost", "impression", "click", "CTR",
                             "CPC", "signup", "purchase", "CVR", "CPP", "revenue", "ROAS"]].copy()
        st.dataframe(
            report_df,
            column_config={
                "channel":    st.column_config.TextColumn("채널"),
                "cost":       st.column_config.NumberColumn("비용", format="₩%,.0f"),
                "impression": st.column_config.NumberColumn("노출", format="%,"),
                "click":      st.column_config.NumberColumn("클릭", format="%,"),
                "CTR":        st.column_config.NumberColumn("CTR", format="%.2f%%"),
                "CPC":        st.column_config.NumberColumn("CPC", format="₩%,.0f"),
                "signup":     st.column_config.NumberColumn("회원가입", format="%,"),
                "purchase":   st.column_config.NumberColumn("구매", format="%,"),
                "CVR":        st.column_config.NumberColumn("CVR", format="%.2f%%"),
                "CPP":        st.column_config.NumberColumn("CPP", format="₩%,.0f"),
                "revenue":    st.column_config.NumberColumn("매출", format="₩%,.0f"),
                "ROAS":       st.column_config.ProgressColumn(
                                  "ROAS", format="%.1f%%",
                                  min_value=0,
                                  max_value=float(ch_sum["ROAS"].max() * 1.1)),
            },
            hide_index=True,
        )


    col_dl1, col_dl2 = st.columns(2)
    with col_dl1:
        with st.container(border=True):
            st.markdown("**:material/download: 채널 요약 다운로드**")
            st.download_button(
                ":material/download: 채널 요약 CSV",
                report_df.to_csv(index=False).encode("utf-8-sig"),
                "channel_summary.csv", "text/csv", type="tertiary",
            )
    with col_dl2:
        with st.container(border=True):
            st.markdown("**:material/download: 소재 전체 다운로드**")
            export_cols = ["액션", "creative", "소재타입", "메시지", "시즌", "AB", "버전",
                           "channel", "campaign_goal", "group",
                           "cost", "impression", "click", "CTR", "CPC",
                           "purchase", "CVR", "CPP", "revenue", "ROAS"]
            st.download_button(
                ":material/download: 소재 분석 CSV",
                creative_sum[export_cols].sort_values("ROAS", ascending=False)
                    .to_csv(index=False).encode("utf-8-sig"),
                "creative_report.csv", "text/csv", type="tertiary",
            )


    with st.container(border=True):
        st.markdown("**:material/info: 이상 감지 요약**")
        for level, msg in alerts:
            icon = icon_map.get(level, ":material/info:")
            if level == "red":
                st.error(msg, icon=icon)
            elif level == "green":
                st.success(msg, icon=icon)
            elif level == "amber":
                st.warning(msg, icon=icon)
            else:
                st.info(msg, icon=icon)
