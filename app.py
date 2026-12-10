"""
app.py - QueueWise web interface (Streamlit)
============================================

Run locally:   streamlit run app.py

File map
--------
data_loader.py     reads + validates the CSV files
recommendation.py  the calculation engine (no web code inside)
app.py             this file: only the screen (inputs, result cards, charts)

How a Streamlit app works (for beginners)
-----------------------------------------
Streamlit runs this whole file from top to bottom every time the user clicks
or changes something. We use `st.session_state` to remember the last result
so it does not disappear when the page re-runs.
"""

import html
from datetime import time as dtime
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import recommendation as qw
from data_loader import load_and_validate

DATA_DIR = Path(__file__).parent / "data"

# ----------------------------------------------------------------------
# Vietnamese labels (the CSV keeps its original English values)
# ----------------------------------------------------------------------
WEEKDAY_VI = {"Monday": "Thứ Hai", "Tuesday": "Thứ Ba", "Wednesday": "Thứ Tư",
              "Thursday": "Thứ Năm", "Friday": "Thứ Sáu", "Saturday": "Thứ Bảy",
              "Sunday": "Chủ Nhật"}
CATEGORY_VI = {"Rice meals": "Cơm", "Vietnamese food": "Món Việt (bún, phở, mì...)",
               "Drinks and snacks": "Đồ uống và ăn vặt", "Fast food": "Đồ ăn nhanh",
               "Other": "Món khác"}
CROWD_VI = {"Low": "Vắng", "Medium": "Vừa", "High": "Đông"}
SOURCE_BADGE = {"SIMULATED": ("sim", "Dữ liệu mô phỏng"),
                "REAL": ("real", "Dữ liệu thực tế"),
                "MIXED": ("mixed", "Thực tế + mô phỏng")}

# Chart colours (same palette as the CSS)
BLUE, AMBER, TEAL, CORAL, INK = "#1F5FBF", "#F2A33A", "#2BA58B", "#D6453D", "#12263F"

# ----------------------------------------------------------------------
# Page setup and style
# ----------------------------------------------------------------------
st.set_page_config(page_title="QueueWise – Tối ưu thời gian nghỉ", page_icon="🍜",
                   layout="wide")

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap');
:root{--ink:#12263F;--muted:#5B6B7F;--line:#DCE5F0;--blue:#1F5FBF;
      --walk:#5B8DEF;--back:#A9C1F2;--queue:#F2A33A;--eat:#2BA58B;}
.stApp, .stApp p, .stApp label, .stApp button, .stApp input, .stApp textarea,
.stApp li, .stApp h1, .stApp h2, .stApp h3, .stApp [data-baseweb]{
  font-family:'Be Vietnam Pro','Segoe UI',system-ui,sans-serif;}
div.block-container{max-width:1080px;padding-top:2.2rem;padding-bottom:4rem;}
.stApp h1{font-size:1.85rem;font-weight:700;color:var(--ink);line-height:1.25;letter-spacing:-0.01em;}
.stApp h2{font-size:1.4rem;font-weight:600;color:var(--ink);}
.stApp h3{font-size:1.2rem;font-weight:600;color:var(--ink);}
.qw-intro{color:var(--muted);font-size:1.02rem;line-height:1.6;max-width:62ch;margin:-0.3rem 0 1.1rem 0;}

/* notices */
.qw-note{border-radius:12px;padding:11px 15px;font-size:.9rem;line-height:1.5;margin:6px 0 14px 0;}
.qw-note.sim{background:#FFF6E5;border:1px solid #F2D49B;color:#5E410A;}
.qw-note.info{background:#EAF1FB;border:1px solid #C9DAF2;color:#1B3B66;}

/* chips and badges */
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:4px 0 6px 0;}
.chip{background:#fff;border:1px solid var(--line);border-radius:999px;padding:4px 12px;font-size:.85rem;color:var(--ink);}
.badge{display:inline-block;border-radius:999px;padding:3px 10px;font-size:.78rem;font-weight:600;margin:0 6px 6px 0;}
.badge.sim{background:#EFEAFB;color:#4B3A92;}
.badge.real{background:#E3F5EE;color:#17664F;}
.badge.mixed{background:#E6F0FB;color:#1B4F94;}
.badge.warn{background:#FFF0D6;color:#7A4B00;}
.badge.neutral{background:#EEF2F7;color:#42536A;}

/* recommendation card */
.qw-card{background:#fff;border:1px solid var(--line);border-radius:16px;padding:20px 22px 16px 22px;margin:14px 0;}
.qw-card.best{border:2px solid var(--blue);}
.card-top{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;}
.card-title{display:flex;gap:12px;align-items:center;}
.rank{width:34px;height:34px;border-radius:50%;background:var(--ink);color:#fff;font-weight:700;
      display:flex;align-items:center;justify-content:center;flex:none;}
.best .rank{background:var(--blue);}
.name{font-size:1.12rem;font-weight:700;color:var(--ink);line-height:1.3;}
.cat{font-size:.85rem;color:var(--muted);}
.best-tag{font-size:.78rem;font-weight:600;color:var(--blue);}
.total{text-align:right;}
.total .num{font-size:2rem;font-weight:700;color:var(--ink);line-height:1;}
.total .unit{font-size:.95rem;color:var(--muted);margin-left:4px;}
.total .buf{font-size:.88rem;color:#17664F;font-weight:600;margin-top:2px;}
.total .buf.tight{color:#9A5B00;}

/* the time-budget bar: the signature element */
.bar{display:flex;height:34px;border-radius:9px;overflow:hidden;margin:16px 0 8px 0;background:#E3EBF6;}
.seg{display:flex;align-items:center;justify-content:center;font-size:.8rem;font-weight:600;min-width:0;}
.seg-walk{background:var(--walk);color:#fff;}
.seg-back{background:var(--back);color:var(--ink);}
.seg-queue{background:var(--queue);color:var(--ink);}
.seg-eat{background:var(--eat);color:#fff;}
.seg-buffer{background:repeating-linear-gradient(135deg,#E3EBF6 0 6px,#D3DFF0 6px 12px);color:var(--ink);}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:.84rem;color:var(--ink);margin-bottom:12px;}
.legend .dot{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px;}

.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px 18px;
       border-top:1px solid var(--line);padding-top:12px;margin-top:4px;}
.fact .k{font-size:.8rem;color:var(--muted);}
.fact .v{font-size:1rem;font-weight:600;color:var(--ink);}
.why{margin:12px 0 8px 0;color:var(--ink);font-size:.95rem;line-height:1.55;}
.qw-card .notes, .qw-card .notes li{margin:6px 0 0 0;color:#7A4B00;font-size:.86rem !important;line-height:1.5;}
.qw-card .notes{padding-left:18px;}

/* analytics stat tiles */
.tile{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 16px;height:100%;}
.tile .k{font-size:.82rem;color:var(--muted);}
.tile .v{font-size:1.35rem;font-weight:700;color:var(--ink);margin-top:2px;}
.tile .s{font-size:.82rem;color:var(--muted);margin-top:2px;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------
def esc(value):
    """Escape text before putting it inside HTML (protects against odd characters)."""
    return html.escape(str(value))


def fmt(number):
    """21.0 -> '21', 27.33 -> '27.3'"""
    return f"{round(float(number), 1):g}"


@st.cache_data(show_spinner="Đang đọc và kiểm tra dữ liệu...")
def get_data():
    """Read + validate the CSV files once, then reuse the result."""
    return load_and_validate(str(DATA_DIR))


def category_label(value):
    return CATEGORY_VI.get(value, value)


# ----------------------------------------------------------------------
# Result rendering (cards)
# ----------------------------------------------------------------------
def timeline_html(o, break_minutes):
    """Coloured bar: walk -> queue -> eat -> walk back -> spare time.
    The full width equals the student's break."""
    parts = [("Đi đến quán", o["travel_to_food"], "walk"),
             ("Xếp hàng", o["estimated_wait"], "queue"),
             ("Mua/ăn", o["purchase_eating_time"], "eat"),
             ("Về lớp", o["travel_to_next_class"], "back"),
             ("Thời gian dư", max(o["remaining_buffer"], 0), "buffer")]
    segments, legend = "", ""
    for label, minutes, css in parts:
        width = minutes / break_minutes * 100
        text = fmt(minutes) if width >= 7 else ""
        segments += (f'<div class="seg seg-{css}" style="width:{width:.2f}%" '
                     f'title="{label}: {fmt(minutes)} phút">{text}</div>')
        legend += (f'<span><i class="dot seg-{css}"></i>{label} {fmt(minutes)} phút</span>')
    return f'<div class="bar">{segments}</div><div class="legend">{legend}</div>'


def card_html(o, break_minutes):
    """Build the HTML of one recommendation card."""
    best = o["rank"] == 1
    css_class, source_text = SOURCE_BADGE[o["data_source_type"]]

    badges = f'<span class="badge {css_class}">{source_text}</span>'
    if o["wait_status"] == "fallback":
        badges += '<span class="badge warn">Ước tính dự phòng</span>'
    badges += (f'<span class="badge neutral">{o["n_observations"]} lượt quan sát, '
               f'hàng chờ dao động {fmt(o["wait_min"])}–{fmt(o["wait_max"])} phút</span>')

    tight = " tight" if o["remaining_buffer"] <= 3 else ""
    # The "simulated" warning is already shown as a badge and a page banner,
    # so we do not repeat it as a bullet on every card.
    notes = [w for w in o["warnings"] if "mô phỏng" not in w]
    notes_html = ""
    if notes:
        notes_html = "<ul class='notes'>" + "".join(f"<li>{esc(w)}</li>" for w in notes) + "</ul>"

    facts = [("Đi đến quán", o["travel_to_food"]), ("Hàng chờ ước tính", o["estimated_wait"]),
             ("Mua/ăn", o["purchase_eating_time"]), ("Đi đến lớp tiếp theo", o["travel_to_next_class"])]
    facts_html = "".join(f'<div class="fact"><div class="k">{k}</div><div class="v">{fmt(v)} phút</div></div>'
                         for k, v in facts)

    return (
        f'<div class="qw-card{" best" if best else ""}">'
        f'<div class="card-top"><div class="card-title"><div class="rank">{o["rank"]}</div>'
        f'<div><div class="name">{esc(o["name"])}</div>'
        f'<div class="cat">{esc(category_label(o["category"]))}'
        f'{"  –  <span class=best-tag>Lựa chọn nhanh nhất</span>" if best else ""}</div></div></div>'
        f'<div class="total"><span class="num">{fmt(o["total_time"])}</span><span class="unit">phút tổng cộng</span>'
        f'<div class="buf{tight}">Còn dư {fmt(o["remaining_buffer"])} phút</div></div></div>'
        f'{timeline_html(o, break_minutes)}'
        f'<div class="facts">{facts_html}</div>'
        f'<div class="why">{esc(o["explanation"])}</div>'
        f'<div>{badges}</div>{notes_html}</div>')


def render_results(result):
    """Show everything after the user clicks the button."""
    status = result["status"]
    query = result.get("query")

    if status == "invalid_input":
        st.error(result["message"])
        return
    if status == "outside_coverage":
        st.warning(result["message"])
        return
    if status == "insufficient_data":
        st.warning(result["message"])
        return

    # What was searched (so the result is never mistaken for another search)
    chips = (f'<span class="chip">{esc(WEEKDAY_VI[query["weekday"]])}</span>'
             f'<span class="chip">Khung giờ {query["time_band_label"]}</span>'
             f'<span class="chip">Thời gian nghỉ {fmt(query["break_minutes"])} phút</span>')
    if query.get("category"):
        chips += f'<span class="chip">{esc(category_label(query["category"]))}</span>'
    st.markdown(f'<div class="chips">{chips}</div>', unsafe_allow_html=True)

    if status == "ok":
        st.success(result["message"])
        for outlet in result["recommendations"]:
            st.markdown(card_html(outlet, query["break_minutes"]), unsafe_allow_html=True)
    else:  # no_feasible
        st.error(result["message"])
        st.caption("Những địa điểm bên dưới KHÔNG phù hợp với thời gian nghỉ hiện tại. "
                   "Bảng này chỉ cho bạn biết cần thêm bao nhiêu phút.")

    # Outlets calculated but too slow
    if result["infeasible"]:
        with st.expander(f"Địa điểm không đủ thời gian ({len(result['infeasible'])})",
                         expanded=(status == "no_feasible")):
            table = pd.DataFrame([{
                "Địa điểm": o["name"], "Tổng thời gian cần (phút)": round(o["total_time"], 1),
                "Thiếu (phút)": round(o["shortfall"], 1)} for o in result["infeasible"]])
            st.dataframe(table, hide_index=True, width="stretch")

    # Outlets we could not evaluate (missing data)
    if result["excluded"]:
        with st.expander(f"Địa điểm chưa đánh giá được do thiếu dữ liệu ({len(result['excluded'])})"):
            st.dataframe(pd.DataFrame([{"Địa điểm": e["name"], "Lý do": e["reason"]}
                                       for e in result["excluded"]]),
                         hide_index=True, width="stretch")


# ----------------------------------------------------------------------
# Tab 1: Recommendation form
# ----------------------------------------------------------------------
def render_recommender(data, notes):
    locations, observations = data["locations"], data["observations"]

    # Banner: be upfront about simulated data
    sim_share = observations["is_simulated"].mean()
    if sim_share == 1:
        st.markdown('<div class="qw-note sim"><b>Lưu ý:</b> toàn bộ dữ liệu hàng chờ hiện là '
                    '<b>dữ liệu mô phỏng</b>, dùng để thử nghiệm. Kết quả bên dưới '
                    'không phải dự đoán thực tế.</div>', unsafe_allow_html=True)
    elif sim_share > 0:
        st.markdown(f'<div class="qw-note sim"><b>Lưu ý:</b> {sim_share:.0%} dữ liệu hàng chờ là '
                    f'dữ liệu mô phỏng. Mỗi gợi ý đều ghi rõ nguồn dữ liệu.</div>',
                    unsafe_allow_html=True)

    campuses = (locations[["campus_id", "campus_name"]].drop_duplicates()
                .set_index("campus_id")["campus_name"].to_dict())

    with st.container(border=True):
        st.subheader("Bạn đang ở đâu và có bao lâu?")
        campus_id = st.selectbox("Cơ sở", list(campuses), format_func=lambda c: campuses[c])

        classrooms = locations[(locations["campus_id"] == campus_id)
                               & (locations["location_type"] == "classroom")]
        class_ids = classrooms["location_id"].tolist()
        class_name = classrooms.set_index("location_id")["location_name"].to_dict()

        col1, col2 = st.columns(2)
        current_id = col1.selectbox("Lớp học hiện tại", class_ids,
                                    format_func=lambda i: class_name[i], key=f"cur_{campus_id}")
        next_id = col2.selectbox("Lớp học tiếp theo", class_ids,
                                 format_func=lambda i: class_name[i], key=f"next_{campus_id}")
        if len(class_ids) == 1:
            st.caption("Dữ liệu hiện chỉ có 1 lớp học tại cơ sở này, nên lớp hiện tại "
                       "và lớp tiếp theo giống nhau.")

        col3, col4, col5 = st.columns(3)
        break_minutes = col3.number_input("Thời gian nghỉ (phút)", min_value=5, max_value=180,
                                          value=30, step=5)
        weekday = col4.selectbox("Thứ trong tuần", qw.WEEKDAYS[:7], index=0,
                                 format_func=lambda d: WEEKDAY_VI[d])
        now_time = col5.time_input("Giờ hiện tại (có thể chỉnh để thử)", value=dtime(11, 30),
                                   step=300)

        # Live hint about which time band will be used and whether data exists
        campus_obs = observations[observations["campus_id"] == campus_id]
        bands = sorted(set(campus_obs["time_band"]))
        days = [d for d in qw.WEEKDAYS if d in set(campus_obs["day_of_week"])]
        band = qw.get_time_band(now_time)
        if weekday in days and band in bands:
            st.caption(f"Khung giờ áp dụng: {qw.band_label(band)}.")
        else:
            st.caption(f"Dữ liệu hiện có cho {WEEKDAY_VI[days[0]]} đến {WEEKDAY_VI[days[-1]]}, "
                       f"từ {qw.band_label(bands[0])} đến {qw.band_label(bands[-1])}. "
                       f"Lựa chọn hiện tại nằm ngoài khoảng này.")

        food = locations[(locations["campus_id"] == campus_id)
                         & (locations["location_type"] == "food") & locations["is_active"]]
        categories = sorted(food["category"].dropna().unique())
        category = st.selectbox("Loại món (không bắt buộc)", [None] + categories,
                                format_func=lambda c: "Tất cả loại món" if c is None
                                else category_label(c), key=f"cat_{campus_id}")

        clicked = st.button("Tìm địa điểm phù hợp", type="primary", width="stretch")

    if clicked:
        st.session_state["result"] = qw.recommend(
            data, campus_id, current_id, next_id, int(break_minutes), weekday, now_time, category)

    if "result" in st.session_state:
        st.subheader("Kết quả")
        render_results(st.session_state["result"])

    with st.expander("Cách QueueWise tính và những giới hạn cần biết"):
        st.markdown(
            "**Công thức:** tổng thời gian = đi đến quán + chờ xếp hàng + mua/ăn + đi đến lớp tiếp theo.\n\n"
            "- Thời gian chờ là **trung bình** các lượt quan sát cùng quán, cùng thứ, cùng khung giờ 30 phút.\n"
            "- Cần tối thiểu **3 lượt quan sát**. Nếu thiếu, ứng dụng dùng trung bình cùng khung giờ ở các "
            "ngày khác và gắn nhãn *ước tính dự phòng*. Nếu vẫn thiếu, quán bị loại và ghi rõ lý do.\n"
            "- Đường đi **có hướng**: A→B có thể khác B→A. Không bao giờ ghép hai cơ sở khác nhau.\n"
            "- Chỉ gợi ý quán có tổng thời gian **không vượt quá** thời gian nghỉ. Xếp hạng theo tổng thời gian "
            "thấp nhất, thời gian dư nhiều nhất, rồi thời gian chờ ngắn hơn.\n"
            "- Cảnh báo 'có thể bị muộn' xuất hiện khi hàng chờ dài bằng mức cao nhất từng ghi nhận "
            "khiến bạn vượt thời gian nghỉ.\n\n"
            "**Giới hạn:** trung bình chỉ dựa trên rất ít lượt quan sát nên có thể dao động; dữ liệu chỉ có từ "
            f"{qw.band_label(bands[0])} đến {qw.band_label(bands[-1])}, các ngày trong tuần.")
        if notes:
            st.markdown("**Ghi chú về dữ liệu:**")
            for note in notes:
                st.markdown(f"- {note}")


# ----------------------------------------------------------------------
# Tab 2: Queue Analytics
# ----------------------------------------------------------------------
def style_figure(fig, height=380):
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=10, r=10, t=50, b=10),
                      font=dict(family="Be Vietnam Pro, Segoe UI, sans-serif", color=INK),
                      title=dict(font=dict(size=16)), legend_title_text="")
    return fig


def show_chart(fig):
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def tile(label, value, sub=""):
    return (f'<div class="tile"><div class="k">{esc(label)}</div>'
            f'<div class="v">{esc(value)}</div><div class="s">{esc(sub)}</div></div>')


def render_analytics(data):
    locations, observations = data["locations"], data["observations"]
    campuses = (locations[["campus_id", "campus_name"]].drop_duplicates()
                .set_index("campus_id")["campus_name"].to_dict())
    names = locations.set_index("location_id")["location_name"].to_dict()

    choice = st.radio("Phạm vi", ["all"] + list(campuses), horizontal=True,
                      format_func=lambda c: "Tất cả cơ sở" if c == "all" else campuses[c])
    df = observations if choice == "all" else observations[observations["campus_id"] == choice]
    df = df.assign(outlet=df["location_id"].map(names),
                   weekday=df["day_of_week"].map(WEEKDAY_VI),
                   crowd=df["crowd_level"].map(CROWD_VI))
    day_order = [WEEKDAY_VI[d] for d in qw.WEEKDAYS if d in set(df["day_of_week"])]

    # -- overview tiles ---------------------------------------------------
    cell_counts = df.groupby(["location_id", "day_of_week", "time_band"]).size()
    band_mean = df.groupby("time_band")["wait_time_min"].mean()
    day_mean = df.groupby("weekday")["wait_time_min"].mean()
    outlet_mean = df.groupby("outlet")["wait_time_min"].mean()

    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(tile("Lượt quan sát", f"{len(df):,}",
                     f"{df['observation_date'].nunique()} ngày, {df['location_id'].nunique()} quán"),
                unsafe_allow_html=True)
    c2.markdown(tile("Khung giờ đông nhất", qw.band_label(band_mean.idxmax()),
                     f"trung bình {fmt(band_mean.max())} phút"), unsafe_allow_html=True)
    c3.markdown(tile("Khung giờ vắng nhất", qw.band_label(band_mean.idxmin()),
                     f"trung bình {fmt(band_mean.min())} phút"), unsafe_allow_html=True)
    c4.markdown(tile("Nguồn dữ liệu", "Mô phỏng" if df["is_simulated"].all() else
                     ("Thực tế" if not df["is_simulated"].any() else "Hỗn hợp"),
                     f"{df['is_simulated'].mean():.0%} là mô phỏng"), unsafe_allow_html=True)

    st.markdown(
        f'<div class="qw-note info" style="margin-top:14px"><b>Đọc biểu đồ thế nào?</b> '
        f'Mỗi tổ hợp quán, thứ và khung giờ chỉ có từ {cell_counts.min()} đến {cell_counts.max()} lượt quan sát. '
        f'Các biểu đồ dưới đây mang tính <b>khám phá</b> để thấy xu hướng, '
        f'<b>không phải kết luận thống kê</b>'
        f'{" và đều dựa trên dữ liệu mô phỏng" if df["is_simulated"].all() else ""}.</div>',
        unsafe_allow_html=True)

    # -- chart 1 + 2 ------------------------------------------------------
    left, right = st.columns(2)
    by_outlet = outlet_mean.sort_values().reset_index()
    fig = px.bar(by_outlet, x="wait_time_min", y="outlet", orientation="h", text_auto=".1f",
                 title="Thời gian chờ trung bình theo quán (phút)",
                 labels={"wait_time_min": "Phút", "outlet": ""})
    fig.update_traces(marker_color=BLUE)
    with left:
        show_chart(style_figure(fig, 440))

    by_day = day_mean.reindex(day_order).reset_index()
    fig = px.bar(by_day, x="weekday", y="wait_time_min", text_auto=".1f",
                 title="Thời gian chờ trung bình theo thứ (phút)",
                 labels={"wait_time_min": "Phút", "weekday": ""})
    fig.update_traces(marker_color=BLUE)
    with right:
        show_chart(style_figure(fig, 440))

    # -- chart 3: time bands ---------------------------------------------
    per_day = df.groupby(["weekday", "time_band"])["wait_time_min"].mean().reset_index()
    fig = px.line(per_day, x="time_band", y="wait_time_min", color="weekday",
                  category_orders={"weekday": day_order}, markers=False,
                  color_discrete_sequence=["#5B8DEF", TEAL, AMBER, "#8F7FE0", CORAL],
                  title="Thời gian chờ theo khung giờ (phút)",
                  labels={"wait_time_min": "Phút", "time_band": "Giờ bắt đầu khung 30 phút"})
    fig.update_traces(opacity=0.75, line=dict(width=1.6))
    fig.add_trace(go.Scatter(x=band_mean.index, y=band_mean.values, mode="lines+markers",
                             name="Trung bình các ngày", line=dict(color=INK, width=4)))
    show_chart(style_figure(fig, 380))

    # -- chart 4: heatmap -------------------------------------------------
    pivot = df.pivot_table(index="outlet", columns="time_band", values="wait_time_min", aggfunc="mean")
    pivot = pivot.loc[outlet_mean.sort_values(ascending=False).index]
    fig = px.imshow(pivot, text_auto=".1f", aspect="auto",
                    color_continuous_scale=["#EAF1FB", AMBER, CORAL],
                    title="So sánh mức độ đông giữa các quán theo khung giờ (phút chờ trung bình)",
                    labels=dict(x="Giờ bắt đầu khung 30 phút", y="", color="Phút"))
    show_chart(style_figure(fig, 120 + 34 * len(pivot)))

    # -- chart 5 + 6 ------------------------------------------------------
    left, right = st.columns(2)
    crowd = df.groupby(["outlet", "crowd"]).size().reset_index(name="n")
    crowd["share"] = crowd["n"] / crowd.groupby("outlet")["n"].transform("sum")
    order = (crowd[crowd["crowd"] == "Đông"].set_index("outlet")["share"]
             .reindex(outlet_mean.index).fillna(0).sort_values().index)
    fig = px.bar(crowd, x="share", y="outlet", color="crowd", orientation="h",
                 category_orders={"crowd": ["Vắng", "Vừa", "Đông"], "outlet": list(order)},
                 color_discrete_map={"Vắng": TEAL, "Vừa": AMBER, "Đông": CORAL},
                 title="Tỷ lệ mức độ đông theo quán",
                 labels={"share": "Tỷ lệ lượt quan sát", "outlet": ""})
    fig.update_xaxes(tickformat=".0%")
    with left:
        show_chart(style_figure(fig, 440))

    counts = df.groupby("outlet").size().sort_values().reset_index(name="n")
    fig = px.bar(counts, x="n", y="outlet", orientation="h", text_auto=True,
                 title="Số lượt quan sát của mỗi quán",
                 labels={"n": "Lượt quan sát", "outlet": ""})
    fig.update_traces(marker_color="#8FA9CC")
    with right:
        show_chart(style_figure(fig, 440))


# ----------------------------------------------------------------------
# Main page
# ----------------------------------------------------------------------
st.title("QueueWise – Tối ưu thời gian nghỉ giữa các tiết học")
st.markdown('<div class="qw-intro">Chọn lớp học hiện tại, lớp học tiếp theo và thời gian nghỉ của bạn. '
            'QueueWise sẽ tìm những địa điểm ăn uống phù hợp nhất để bạn không bị muộn tiết.</div>',
            unsafe_allow_html=True)

data, errors, notes = get_data()

if errors:
    # Never give recommendations from data that failed validation.
    st.error("Dữ liệu không vượt qua bước kiểm tra nên QueueWise tạm dừng để tránh gợi ý sai:")
    for message in errors:
        st.markdown(f"- {message}")
    st.stop()

tab_recommend, tab_analytics = st.tabs(["Gợi ý địa điểm", "Queue Analytics"])
with tab_recommend:
    render_recommender(data, notes)
with tab_analytics:
    render_analytics(data)
