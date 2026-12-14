import html, sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # Streamlit only puts this file's dir on the path
from app import auth, pipeline  # noqa: E402  (loads .env, connects to DB)
from app.routers.ai import PRICE_LIMIT  # noqa: E402
from app.schema.db import con  # noqa: E402

COLS = ["id", "created", "customer_id", "product_id", "defect", "severity", "complaints", "price",
        "days_since_purchase", "customer_returns", "duplicate", "anomaly", "route", "reason", "status", "image_path"]
INK, SOFT, LINE, ACCENT, SAGE, BRICK, MUTED = "#ECE5D5", "#A3AA9C", "#2A352E", "#E8A33D", "#7FA88B", "#D0604A", "#4A574E"
STATUS_COLORS = {"new": ACCENT, "auto_approved": SAGE, "approved": "#8FA7C4", "rejected": BRICK}
STATUS_NAMES = {"new": "Waiting for review", "auto_approved": "Auto-approved", "approved": "Approved by reviewer",
                "rejected": "Rejected by reviewer"}

st.set_page_config(page_title="Returns desk", page_icon=":material/checkroom:", layout="wide")
st.markdown(f"""<style>
.block-container {{ padding-top: 2.4rem; max-width: 1280px; }}
h1, h2, h3 {{ letter-spacing: -0.02em; text-wrap: balance; }}
::selection {{ background: {ACCENT}; color: #1A1306; }}
.num, [data-testid="stDataFrame"] {{ font-variant-numeric: tabular-nums; }}
.lede {{ color: {SOFT}; max-width: 62ch; margin: -0.4rem 0 1.6rem; }}
.flow {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin-bottom: 2rem; }}
.stage {{ background: #18211C; border: 1px solid {LINE}; border-radius: .6rem; padding: 14px 16px 12px;
          box-shadow: inset 0 1px 0 rgba(236,229,213,.06), 0 10px 24px -16px rgba(3,7,5,.9); }}
.stage .n {{ font: 700 2.1rem/1 Archivo, sans-serif; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }}
.stage .l {{ color: {INK}; font-size: .86rem; margin-top: 8px; }}
.stage .s {{ color: {SOFT}; font-size: .76rem; margin-top: 2px; }}
.stage.hot {{ border-color: {ACCENT}88; background: linear-gradient(180deg, #2A2414, #18211C 70%); }}
.stage.hot .n {{ color: {ACCENT}; }}
.chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 2px 0 12px; }}
.chip {{ font-size: .76rem; padding: 3px 9px; border-radius: .4rem; border: 1px solid {LINE}; color: {SOFT}; }}
.chip.warn {{ border-color: {ACCENT}99; color: {ACCENT}; background: #2A241455; }}
.chip.bad {{ border-color: {BRICK}99; color: #E88E7B; background: #3A1D1755; }}
.quote {{ border-left: 1px solid {ACCENT}; padding: 2px 0 2px 12px; margin: 4px 0 12px; font-size: 1.02rem; }}
.ai {{ color: {SOFT}; font-size: .88rem; margin-bottom: 14px; }}
.ai b {{ color: {INK}; font-weight: 500; }}
.facts {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 4px 16px; margin-bottom: 14px; }}
.facts dt {{ color: {SOFT}; font-size: .72rem; }}
.facts dd {{ margin: 0; font-variant-numeric: tabular-nums; }}
.stButton button {{ transition: transform 120ms cubic-bezier(0.23, 1, 0.32, 1); }}
.stButton button:active {{ transform: translateY(1px) scale(.99); }}
[data-testid="stImage"] img {{ max-height: 440px; object-fit: contain; }}
@media (max-width: 860px) {{ .flow {{ grid-template-columns: repeat(2, 1fr); }} .stage:last-child {{ grid-column: span 2; }}
  .facts {{ grid-template-columns: repeat(2, 1fr); }} [data-testid="stImage"] img {{ max-height: 300px; }} }}
</style>""", unsafe_allow_html=True)


def esc(v):
    # customer complaints and VLM output are untrusted: escape HTML and flatten newlines so they can't break out
    return html.escape(" ".join(str(v).split()))


def login():
    if st.session_state.get("user"):
        return
    _, mid, _ = st.columns([1, 1.1, 1])
    with mid:
        st.title("Returns desk")
        st.markdown('<p class="lede">Reviewer sign-in. Every return here was inspected by a vision model and '
                    'routed by an LLM before it reached you.</p>', unsafe_allow_html=True)
        sign_in, sign_up = st.tabs(["Sign in", "Create account"])
        with sign_in, st.form("sign_in"):
            email = st.text_input("Email", key="in_email").strip().lower()
            pw = st.text_input("Password", type="password", key="in_pw")
            st.caption("New here? Open **Create account** and sign up with any email and a password.")
            if st.form_submit_button("Sign in", type="primary", width="stretch"):
                row = con.execute("SELECT pw_hash FROM users WHERE email=%s", (email,)).fetchone()
                if row and auth.verify_pw(pw, row[0]):
                    st.session_state.user = email
                    st.rerun()
                st.error("Wrong email or password.")
        with sign_up, st.form("sign_up"):
            email = st.text_input("Email", key="up_email").strip().lower()
            pw = st.text_input("Password", type="password", key="up_pw", help="At least 8 characters")
            st.caption("No email verification. You are signed in as soon as the account is created.")
            if st.form_submit_button("Create account", type="primary", width="stretch"):
                err = auth.check_signup(email, pw)
                if not err and con.execute("INSERT INTO users(email, pw_hash) VALUES(%s, %s) ON CONFLICT DO NOTHING",
                                           (email, auth.hash_pw(pw))).rowcount == 0:
                    err = "That email already has an account. Use Sign in."
                if err:
                    st.error(err)
                else:
                    st.session_state.user = email
                    st.rerun()
    st.stop()


def load_returns():
    df = pd.DataFrame(con.execute(f"SELECT {','.join(COLS)} FROM returns ORDER BY id DESC").fetchall(), columns=COLS)
    df["created"] = pd.to_datetime(df["created"], utc=True)
    df["signals"] = (df["duplicate"].fillna(0) * 3 + df["anomaly"].fillna(0) * 2 + (df["price"] > PRICE_LIMIT)
                     + (df["severity"] == "high") + (df["defect"] == "unknown"))
    return df


def show_image(row):
    img = con.execute("SELECT image FROM returns WHERE id=%s", (row["id"],)).fetchone()[0]
    if img:
        st.image(bytes(img), width="stretch")
    elif row["image_path"] and Path(row["image_path"]).is_file():  # rows created before images moved to the DB
        st.image(row["image_path"], width="stretch")
    else:
        st.caption("Photo unavailable")


def pct(a, b):
    return f"{round(100 * a / b)}%" if b else "0%"


def flow(df):
    n = len(df)
    c = df["status"].value_counts()
    human = int((df["route"] == "human").sum())
    stages = [
        ("", n, "Returns received", "photo checked by the vision model"),
        ("", c.get("auto_approved", 0), "Auto-approved", f"{pct(c.get('auto_approved', 0), n)} of received"),
        ("", human, "Sent to a human", f"{pct(human, n)} flagged by rules or the LLM"),
        ("hot", c.get("new", 0), "Waiting for you", "riskiest first in the queue"),
        ("", c.get("rejected", 0), "Rejected by reviewers", f"{pct(c.get('rejected', 0), human)} of flagged returns"),
    ]
    st.markdown('<div class="flow">' + "".join(
        f'<div class="stage {k}"><div class="n">{int(v):,}</div><div class="l">{l}</div><div class="s">{s}</div></div>'
        for k, v, l, s in stages) + "</div>", unsafe_allow_html=True)


def chips(row):
    out = []
    if row["duplicate"]:
        out.append(("bad", "Photo used in an earlier return"))
    if row["anomaly"]:
        out.append(("bad", "Unusual for this customer"))
    if row["price"] > PRICE_LIMIT:
        out.append(("warn", f"Over ₹{PRICE_LIMIT:,} refund"))
    if row["severity"] == "high":
        out.append(("warn", "High severity"))
    if row["defect"] == "unknown":
        out.append(("warn", "Vision model could not read photo"))
    if row["customer_returns"] >= 3:
        out.append(("warn", f"{row['customer_returns']} earlier returns"))
    out = out or [("", "No hard-rule signals, LLM asked for review")]
    return '<div class="chips">' + "".join(f'<span class="chip {k}">{t}</span>' for k, t in out) + "</div>"


def review_card(row):
    with st.container(border=True):
        left, right = st.columns([1, 2.3], gap="large")
        with left:
            show_image(row)
        with right:
            seen = "photo unreadable" if row["defect"] == "unknown" else f"{row['defect']} ({row['severity']})"
            st.subheader(f"{row['product_id']} · {seen}", anchor=False)
            st.markdown(chips(row) +
                        f'<div class="quote">“{esc(row["complaints"])}”</div>'
                        f'<div class="ai"><b>Why it is here:</b> {esc(row["reason"])}</div>'
                        '<dl class="facts">'
                        f'<div><dt>Customer</dt><dd>{esc(row["customer_id"])}</dd></div>'
                        f'<div><dt>Refund value</dt><dd>₹{row["price"]:,.0f}</dd></div>'
                        f'<div><dt>Days since purchase</dt><dd>{row["days_since_purchase"]}</dd></div>'
                        f'<div><dt>Submitted</dt><dd>{row["created"]:%d %b, %H:%M}</dd></div>'
                        '</dl>', unsafe_allow_html=True)
            a, r, _ = st.columns([1, 1, 1.2])
            for col, status, label, kind, icon in [(a, "approved", "Approve refund", "primary", ":material/check:"),
                                                   (r, "rejected", "Reject", "secondary", ":material/block:")]:
                if col.button(label, key=f"{status}-{row['id']}", type=kind, icon=icon, width="stretch"):
                    if not pipeline.resolve(row["id"], status):
                        st.toast(f"Return #{row['id']} was already resolved by someone else")
                    st.rerun()


def themed(c, title, subtitle="", height=260):
    return (c.properties(title=alt.TitleParams(title, subtitle=subtitle, anchor="start", color=INK, subtitleColor=SOFT,
                                               font="Archivo", fontSize=16, subtitleFont="Geist", subtitlePadding=6),
                         height=height)
            .configure(background="transparent", font="Geist")
            .configure_view(stroke=None)
            .configure_axis(labelColor=SOFT, titleColor=SOFT, gridColor=LINE, domainColor=LINE, tickColor=LINE,
                            labelFontSize=12, titleFontWeight="normal", labelLimit=260)
            .configure_legend(labelColor=SOFT, titleColor=SOFT, orient="top"))


def ranked_bar(counts, title, subtitle, label):
    # horizontal, sorted, leader in the accent and the rest muted so the eye lands on the finding
    d = counts.rename_axis("k").reset_index(name="n").head(10)
    d["lead"] = d.index == 0
    return themed(alt.Chart(d).mark_bar(cornerRadiusEnd=3, height=16).encode(
        x=alt.X("n:Q", title="Returns", axis=alt.Axis(tickMinStep=1, format="d")),
        y=alt.Y("k:N", sort="-x", title=None),
        color=alt.condition("datum.lead", alt.value(ACCENT), alt.value(MUTED)),
        tooltip=[alt.Tooltip("k:N", title=label), alt.Tooltip("n:Q", title="Returns")]), title, subtitle,
        height=30 * len(d) + 120)  # streamlit fits title + axis inside this height


def review_reasons(df):
    h = df.loc[df["route"] == "human", "reason"].fillna("")
    hard = h[h.str.startswith("hard rule:")].str.removeprefix("hard rule:").str.split(";").explode().str.strip()
    other = h[~h.str.startswith("hard rule:")].map(lambda r: "LLM call failed" if r == "llm failed" else "LLM judgement")
    return pd.concat([hard, other]).value_counts()


def insights(df):
    if df.empty:
        st.info("No returns yet. Submit one from the New return tab.")
        return
    human = (df["route"] == "human").sum()
    daily = (df.assign(day=df["created"].dt.tz_convert(None).dt.floor("D"),
                       route=df["route"].map({"human": "Sent to a human", "auto": "Auto-approved"}))
             .groupby(["day", "route"]).size().reset_index(name="n"))
    st.altair_chart(themed(alt.Chart(daily).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
        x=alt.X("yearmonthdate(day):O", title=None, axis=alt.Axis(format="%d %b", labelAngle=0)),
        y=alt.Y("n:Q", stack=True, title="Returns per day", axis=alt.Axis(tickMinStep=1, format="d")),
        color=alt.Color("route:N", title=None,
                        scale=alt.Scale(domain=["Sent to a human", "Auto-approved"], range=[ACCENT, SAGE])),
        tooltip=[alt.Tooltip("day:T", format="%d %b %Y", title="Day"), alt.Tooltip("route:N", title="Route"),
                 alt.Tooltip("n:Q", title="Returns")]),
        f"{pct(human, len(df))} of {len(df):,} returns needed a human",
        "Daily returns, split by how the pipeline routed them"), width="stretch")

    c1, c2 = st.columns(2, gap="large")
    prods = df["product_id"].fillna("unknown").value_counts()
    c1.altair_chart(ranked_bar(prods, f"{prods.index[0]} is returned most often",
                               f"{prods.iloc[0]} returns, top 10 products shown", "Product"), width="stretch")
    reasons = review_reasons(df)
    if reasons.empty:
        c2.info("Nothing has been sent to a human yet.")
    else:
        c2.altair_chart(ranked_bar(reasons, "Why returns reach a reviewer",
                                   f"Top trigger: {reasons.index[0].lower()}", "Trigger"), width="stretch")

    c3, c4 = st.columns(2, gap="large")
    unread = int((df["defect"].fillna("unknown") == "unknown").sum())
    defects = df.loc[df["defect"].fillna("unknown") != "unknown", "defect"].value_counts()
    if defects.empty:
        c3.info("The vision model has not read a defect from any photo yet.")
    else:
        c3.altair_chart(ranked_bar(defects, f"Most common defect: {defects.index[0]}",
                                   f"Seen by the vision model. {unread} photos could not be read.", "Defect"),
                        width="stretch")
    resolved = df[df["status"].isin(["approved", "rejected"])]
    if resolved.empty:
        c4.info("No reviewer decisions yet.")
    else:
        out = resolved["status"].map(STATUS_NAMES).value_counts().rename_axis("k").reset_index(name="n")
        rej = (resolved["status"] == "rejected").sum()
        c4.altair_chart(themed(alt.Chart(out).mark_arc(innerRadius=70, cornerRadius=3, padAngle=.02).encode(
            theta="n:Q",
            color=alt.Color("k:N", title=None, scale=alt.Scale(
                domain=[STATUS_NAMES["approved"], STATUS_NAMES["rejected"]], range=["#8FA7C4", BRICK])),
            tooltip=[alt.Tooltip("k:N", title="Outcome"), alt.Tooltip("n:Q", title="Returns")]),
            f"Reviewers rejected {pct(rej, len(resolved))} of what they checked",
            f"{len(resolved):,} decisions, each a label for the risk model"), width="stretch")


def all_returns(df):
    f1, f2 = st.columns([2, 1])
    q = f1.text_input("Search", placeholder="Customer, product or complaint", label_visibility="collapsed")
    status = f2.multiselect("Status", list(STATUS_NAMES), format_func=STATUS_NAMES.get,
                            placeholder="All statuses", label_visibility="collapsed")
    view = df[df["status"].isin(status)] if status else df
    if q:
        hay = view[["customer_id", "product_id", "complaints"]].astype(str).agg(" ".join, axis=1)
        view = view[hay.str.contains(q, case=False, regex=False)]
    st.dataframe(
        view.assign(status=view["status"].map(STATUS_NAMES)),
        hide_index=True, width="stretch", height=520,
        column_order=["id", "created", "status", "customer_id", "product_id", "defect", "severity", "complaints",
                      "price", "days_since_purchase", "customer_returns", "duplicate", "anomaly", "reason"],
        column_config={
            "id": st.column_config.NumberColumn("#", format="%d", width="small"),
            "created": st.column_config.DatetimeColumn("Submitted", format="D MMM, HH:mm"),
            "status": "Status", "customer_id": "Customer", "product_id": "Product", "defect": "Defect",
            "severity": "Severity", "complaints": st.column_config.TextColumn("Complaint", width="large"),
            "price": st.column_config.NumberColumn("Refund", format="₹%d"),
            "days_since_purchase": st.column_config.NumberColumn("Days", format="%d"),
            "customer_returns": st.column_config.NumberColumn("Earlier returns", format="%d"),
            "duplicate": st.column_config.CheckboxColumn("Dup. photo"),
            "anomaly": st.column_config.CheckboxColumn("Anomaly"),
            "reason": st.column_config.TextColumn("Routing reason", width="large"),
        })
    st.caption(f"{len(view):,} of {len(df):,} returns")


def new_return():
    st.caption("Simulates a customer return. This runs the real vision model and LLM calls.")
    with st.form("submit", clear_on_submit=True):
        left, right = st.columns([1, 1.3], gap="large")
        image = left.file_uploader("Photo of the item", type=["jpg", "jpeg", "png", "webp"])
        customer_id = right.text_input("Customer id", "c1")
        complaint = right.text_area("Complaint", placeholder="What is wrong with the item?")
        d, p = right.columns(2)
        days = d.number_input("Days since purchase", 0, 365, 5)
        price = p.number_input("Price (₹)", 0.0, 100000.0, 999.0, step=100.0)
        go = right.form_submit_button("Submit return", type="primary", icon=":material/send:")
    if go:
        if not (image and customer_id.strip() and complaint.strip()):
            st.error("Photo, customer id and complaint are all required.")
            return
        with st.spinner("Inspecting the photo and routing the return"):
            try:
                rec = pipeline.submit(customer_id.strip(), complaint.strip(), int(days), price, image.getvalue())
            except ValueError as e:
                st.error(str(e))
                return
        if rec["route"] == "auto":
            st.success(f"Auto-approved. {rec['reason']}", icon=":material/check_circle:")
        else:
            st.warning(f"Sent to the review queue. {rec['reason']}", icon=":material/flag:")
        st.json(rec, expanded=False)


login()
df = load_returns()
head, out = st.columns([5, 1], vertical_alignment="bottom")
head.title("Returns desk")
if out.button("Sign out", icon=":material/logout:", width="stretch", help=f"Signed in as {st.session_state.user}"):
    del st.session_state.user
    st.rerun()
st.markdown('<p class="lede">A vision model inspects every return photo, hard rules and an LLM decide '
            'whether it needs a person, and the risky ones land here.</p>', unsafe_allow_html=True)
flow(df)

pending = df[df["status"] == "new"]
q_tab, i_tab, a_tab, n_tab = st.tabs([f":material/inbox: Review queue ({len(pending)})", ":material/insights: Insights",
                                      ":material/table_rows: All returns", ":material/add_a_photo: New return"])
with q_tab:
    if pending.empty:
        st.success("Queue is clear. Nothing is waiting for review.", icon=":material/done_all:")
    else:
        order = st.segmented_control("Order", ["Riskiest first", "Highest refund", "Oldest first"],
                                     default="Riskiest first", label_visibility="collapsed")
        keys = {"Highest refund": (["price"], [False]), "Oldest first": (["id"], [True])}
        by, asc = keys.get(order, (["signals", "price"], [False, False]))
        for row in pending.sort_values(by, ascending=asc).to_dict("records"):
            review_card(row)
with i_tab:
    insights(df)
with a_tab:
    all_returns(df)
with n_tab:
    new_return()
