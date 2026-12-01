import calendar
from datetime import date, datetime, time, timedelta
import html
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from database import (
    OCCUPANCY_STATUSES,
    add_booking,
    authenticate_user,
    cancel_own_booking,
    check_conflicts_and_stock,
    fetch_dataframe,
    get_equipment_stock,
    get_monthly_booking_counts,
    get_slot_availability,
    init_db,
    now_ist,
    register_user,
    reset_demo_data,
    simulate_incoming_request,
    update_booking_status,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
NAVY_DARK = "#0B1F3A"
NAVY_MID = "#153663"
GOLD = "#D4A73A"
CARD_BG = "#FFFFFF"
TEXT_SUB = "#64748B"

DEPARTMENTS = [
    "Dept. of Computer Science",
    "CSA (Centre for Social Action)",
    "CAPS (Centre for Academic & Professional Support)",
    "SWO (Student Welfare Office)",
    "Dept. of Commerce & Management",
    "Placement Cell",
    "Central IT & Admin Office",
]

ROLE_META = {
    "student": {
        "label": "Student",
        "icon": "🎒",
        "desc": "Browse live hall availability, book venues & AV equipment, and track your requests.",
    },
    "faculty": {
        "label": "Faculty",
        "icon": "👨‍🏫",
        "desc": "Priority booking requests, slot finder, campus analytics, and schedule exports.",
    },
    "approver": {
        "label": "Approver",
        "icon": "🛡️",
        "desc": "Approve or decline requests, manage AV store handover & returns, and full ledger.",
    },
}

STATUS_BADGES = {
    "Pending": ("pending", "Pending Approval"),
    "Approved": ("approved", "Approved"),
    "Dispatched": ("dispatched", "AV Dispatched"),
    "Returned": ("returned", "Returned"),
    "Rejected": ("rejected", "Declined / Cancelled"),
}

# ---------------------------------------------------------------------------
# Page Setup, Theme Stylesheet & Session Init
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Christ Venue Booking · CHRIST University",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

init_db()

css_path = Path(__file__).resolve().parent / ".streamlit" / "style.css"
st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

st.session_state.setdefault("user", None)
st.session_state.setdefault("selected_date", now_ist().date())
st.session_state.setdefault("cal_year", st.session_state["selected_date"].year)
st.session_state.setdefault("cal_month", st.session_state["selected_date"].month)


# ---------------------------------------------------------------------------
# Small UI Helpers
# ---------------------------------------------------------------------------
def status_badge(status: str) -> str:
    cls, text = STATUS_BADGES.get(status, ("returned", status))
    return f'<span class="vp-badge {cls}">{html.escape(text)}</span>'


def render_stat_card(
    label: str,
    value_html: str,
    hint: str,
    icon: str,
    icon_bg: str,
    icon_fg: str,
    accent: str = "",
    hint_cls: str = "",
) -> None:
    st.markdown(
        f"""
        <div class="vp-stat-card {accent}">
            <div>
                <div class="vp-stat-label">{html.escape(label)}</div>
                <div class="vp-stat-value">{value_html}</div>
                <div class="vp-stat-hint {hint_cls}">{html.escape(hint)}</div>
            </div>
            <div class="vp-stat-icon" style="background:{icon_bg}; color:{icon_fg};">{icon}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_approver_card_body(row, badges_html: str, av_label: str) -> None:
    st.markdown(
        f"""
        <div class="vp-ap-top">
            <div class="vp-ap-title">
                <span>{html.escape(row['event_title'])}</span>
                {badges_html}
            </div>
            <span class="vp-ap-id">Booking #{int(row['id'])}</span>
        </div>
        <div class="vp-ap-grid">
            <div>
                <div class="vp-ap-field-lbl">Venue</div>
                <div class="vp-ap-field-val">🏛️ {html.escape(row['venue_name'])}</div>
            </div>
            <div>
                <div class="vp-ap-field-lbl">Date &amp; Slot</div>
                <div class="vp-ap-field-val">📅 {row['booking_date']}</div>
                <div class="vp-ap-field-sub">{row['start_time']} – {row['end_time']}</div>
            </div>
            <div>
                <div class="vp-ap-field-lbl">Organizer</div>
                <div class="vp-ap-field-val">{html.escape(row['organizer'])}</div>
                <div class="vp-ap-field-sub">{html.escape(row['department'])}</div>
            </div>
            <div>
                <div class="vp-ap-field-lbl">{av_label}</div>
                <div class="vp-ap-field-val">📺 {int(row['smart_tv_qty'])} TV · 🎤 {int(row['mic_qty'])} Mic · 🔊 {int(row['pa_system_qty'])} PA</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Role Login Portal (Student · Faculty · Approver)
# ---------------------------------------------------------------------------
def render_login_screen() -> None:
    _, center_col, _ = st.columns([1.0, 2.1, 1.0])
    with center_col:
        st.write("")
        with st.container(key="login_card"):
            st.markdown(
                """
                <div class="vp-login-head">
                    <div class="vp-login-emblem">🏛️</div>
                    <div class="vp-login-title">Christ Venue Booking</div>
                    <div class="vp-login-sub">CHRIST (Deemed to be University) · Select your portal to sign in</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            role_tabs = {"🎒 Student": "student", "👨‍🏫 Faculty": "faculty", "🛡️ Approver": "approver"}
            chosen_portal = st.segmented_control(
                "Select Login Portal",
                options=list(role_tabs.keys()),
                default="🎒 Student",
                label_visibility="collapsed",
                width="stretch",
                key="login_portal_select",
            ) or "🎒 Student"

            role_key = role_tabs[chosen_portal]
            rmeta = ROLE_META[role_key]
            st.markdown(
                f'<div class="vp-role-banner"><strong>{rmeta["icon"]} {rmeta["label"]} Portal:</strong> {rmeta["desc"]}</div>',
                unsafe_allow_html=True,
            )

            with st.form(f"login_form_{role_key}", clear_on_submit=False):
                username = st.text_input("Username", placeholder=f"e.g., {role_key}")
                password = st.text_input("Password", type="password", placeholder="Enter your password")
                submit_login = st.form_submit_button(f"Sign In as {rmeta['label']}", width="stretch")

            if submit_login:
                user_obj = authenticate_user(username, password, expected_role=role_key)
                if user_obj:
                    st.session_state["user"] = user_obj
                    st.toast(f"Welcome, {user_obj['full_name']}!", icon=rmeta["icon"])
                    st.rerun()
                other = authenticate_user(username, password)
                if other:
                    correct_lbl = ROLE_META[other["role"]]["label"]
                    st.warning(f"This account belongs to the **{correct_lbl}** portal. Switch to **{correct_lbl}** above.")
                else:
                    st.error("Invalid username or password for this portal.")

            st.divider()
            st.caption("**Quick Demo Sign-In** *(for testing & evaluation)*")
            demo_cols = st.columns(3, gap="small")
            demo_accounts = [
                ("🎒 Student Demo", "student", "student123", "student"),
                ("👨‍🏫 Faculty Demo", "faculty", "faculty123", "faculty"),
                ("🛡️ Approver Demo", "approver", "approver123", "approver"),
            ]
            for col, (lbl, u, pw, r) in zip(demo_cols, demo_accounts):
                with col:
                    if st.button(lbl, width="stretch", key=f"quick_{r}"):
                        st.session_state["user"] = authenticate_user(u, pw, r)
                        st.rerun()

            with st.expander("🔑 View Demo Credentials or Create a Student / Faculty Account"):
                st.markdown(
                    """
                    | Portal | Username | Password | Profile |
                    | :--- | :--- | :--- | :--- |
                    | 🎒 **Student** | `student` | `student123` | Iwin Jose (2647126) |
                    | 👨‍🏫 **Faculty** | `faculty` | `faculty123` | Dr. Faculty Coordinator |
                    | 🛡️ **Approver** | `approver` | `approver123` | IT & Dean Office Approver |
                    """
                )
                st.markdown("**Register a New Student or Faculty Account**")
                with st.form("register_form", clear_on_submit=True):
                    r1, r2 = st.columns(2, gap="small")
                    with r1:
                        reg_role_lbl = st.selectbox("Account Type", ["Student", "Faculty"])
                        reg_name = st.text_input("Full Name*", placeholder="e.g., Rahul Menon (2647155)")
                    with r2:
                        reg_user = st.text_input("Choose Username*", placeholder="e.g., rahul26")
                        reg_pass = st.text_input("Choose Password*", type="password")
                    reg_dept = st.selectbox("Department / Club", DEPARTMENTS[:-1])
                    reg_btn = st.form_submit_button("Create Account", width="stretch")

                if reg_btn:
                    ok_reg, msg_reg = register_user(reg_user, reg_pass, reg_name, reg_role_lbl.lower(), reg_dept)
                    (st.success if ok_reg else st.error)(msg_reg)


if st.session_state["user"] is None:
    render_login_screen()
    st.stop()

current_user = st.session_state["user"]
user_role = current_user["role"]
role_info = ROLE_META[user_role]


# ---------------------------------------------------------------------------
# Guided Booking Modal
# ---------------------------------------------------------------------------
@st.dialog("Book a Campus Venue", width="large")
def open_booking_dialog(
    default_date,
    preselected_venue: str | None = None,
    default_start: time = time(10, 0),
    default_end: time = time(12, 0),
) -> None:
    venues_df = fetch_dataframe("SELECT name, block, capacity FROM venues ORDER BY id ASC")
    venue_names = venues_df["name"].tolist()
    venue_meta = {r["name"]: f"{r['name']} — {r['block']} (Seats {r['capacity']})" for _, r in venues_df.iterrows()}
    default_idx = venue_names.index(preselected_venue) if preselected_venue in venue_names else 0
    stock = get_equipment_stock()

    st.markdown("**1. Choose Venue & Time**")
    c1, c2 = st.columns([1.4, 1.0], gap="medium")
    with c1:
        chosen_venue = st.selectbox(
            "Campus Hall", venue_names, index=default_idx,
            format_func=lambda v: venue_meta[v], key="dlg_venue",
        )
    with c2:
        b_date = st.date_input("Date", value=default_date, key="dlg_date")

    t1, t2 = st.columns(2, gap="medium")
    with t1:
        start_t = st.time_input("Start Time", value=default_start, key="dlg_start")
    with t2:
        end_t = st.time_input("End Time", value=default_end, key="dlg_end")

    b_date_str, s_str, e_str = b_date.strftime("%Y-%m-%d"), start_t.strftime("%H:%M"), end_t.strftime("%H:%M")
    avail_tv, avail_mic, avail_pa = stock["tv"], stock["mic"], stock["pa"]

    if start_t >= end_t:
        st.warning("Please pick an End Time that is after the Start Time.")
    else:
        slot = get_slot_availability(b_date_str, s_str, e_str)
        avail_tv, avail_mic, avail_pa = slot["avail_tv"], slot["avail_mic"], slot["avail_pa"]
        if chosen_venue in slot["occupied_venues"]:
            clash = slot["occupied_venues"][chosen_venue]
            st.error(f"**{chosen_venue} is already booked** from {clash['start_time']} to {clash['end_time']} for *{clash['event_title']}*.")
        else:
            st.success(
                f"**{chosen_venue} is available** from {s_str} to {e_str}! "
                f"(Free AV: {avail_tv} TVs · {avail_mic} Mics · {avail_pa} PA)"
            )

    st.divider()
    st.markdown("**2. Event Details**")
    d1, d2 = st.columns(2, gap="medium")
    with d1:
        event_title = st.text_input("Event Name*", placeholder="e.g., MCA Tech Talk / Workshop", key="dlg_title")
    with d2:
        organizer = st.text_input("Coordinator / Organizer*", value=current_user["full_name"], key="dlg_organizer")

    dept_idx = DEPARTMENTS.index(current_user["department"]) if current_user["department"] in DEPARTMENTS else 0
    department = st.selectbox("Department or Club", DEPARTMENTS, index=dept_idx, key="dlg_dept")

    st.divider()
    st.markdown(
        f"**3. Extra Movable AV Equipment** *(optional — free for this slot: "
        f"{avail_tv} TVs, {avail_mic} Mics, {avail_pa} PA)*"
    )
    e1, e2, e3 = st.columns(3, gap="medium")
    with e1:
        req_tv = st.number_input('65" Smart TVs', min_value=0, max_value=stock["tv"], value=0, key="dlg_tv")
    with e2:
        req_mic = st.number_input("Wireless Mics", min_value=0, max_value=stock["mic"], value=0, key="dlg_mic")
    with e3:
        req_pa = st.number_input("PA Systems", min_value=0, max_value=stock["pa"], value=0, key="dlg_pa")

    role_submit_cfg = {
        "approver": ("🛡️ Signed in as **Approver** — this booking will be **immediately Approved**.", "Confirm & Approve Booking", "Approved"),
        "faculty": ("👨‍🏫 Signed in as **Faculty** — flagged as a **Faculty Priority** request.", "Submit Priority Faculty Request", "Pending"),
        "student": ("🎒 Signed in as **Student** — request will be sent to the Approver queue.", "Submit Booking Request", "Pending"),
    }
    cap_txt, btn_label, target_status = role_submit_cfg[user_role]
    st.caption(cap_txt)

    if st.button(btn_label, type="primary", width="stretch", key="dlg_submit_btn"):
        if not event_title.strip() or not organizer.strip():
            st.warning("Please fill in both the Event Name and Coordinator Name.")
        else:
            is_ok, msg = check_conflicts_and_stock(chosen_venue, b_date_str, s_str, e_str, int(req_tv), int(req_mic), int(req_pa))
            if is_ok:
                bid = add_booking(
                    event_title, department, organizer, chosen_venue, b_date_str, s_str, e_str,
                    int(req_tv), int(req_mic), int(req_pa),
                    status=target_status, booked_by=current_user["username"], requester_role=user_role,
                )
                st.session_state["selected_date"] = b_date
                st.session_state["cal_year"] = b_date.year
                st.session_state["cal_month"] = b_date.month
                st.session_state["booking_flash"] = (
                    f"Booking **#{bid}** saved for **{chosen_venue}** on `{b_date_str}` "
                    f"(`{s_str}–{e_str}`) — Status: **{target_status}**."
                )
                st.rerun()
            else:
                st.error(msg)


# ---------------------------------------------------------------------------
# Highlighted Monthly Calendar Popover
# ---------------------------------------------------------------------------
def render_calendar_popover(selected_date_val: date, target_date_str: str) -> None:
    sel_total = get_monthly_booking_counts(selected_date_val.year, selected_date_val.month).get(target_date_str, {}).get("total", 0)
    cal_btn_label = (
        f"📅 {selected_date_val.strftime('%d %b %Y')} · {sel_total} booked"
        if sel_total > 0
        else f"📅 {selected_date_val.strftime('%d %b %Y')} · Open"
    )
    with st.popover(cal_btn_label, width="stretch"):
        cy, cm = st.session_state["cal_year"], st.session_state["cal_month"]
        nav_prev, nav_lbl, nav_next, nav_today = st.columns([0.75, 2.4, 0.75, 1.15], gap="small")
        with nav_prev:
            if st.button("◀", key="cal_prev_m", width="stretch"):
                st.session_state["cal_year"], st.session_state["cal_month"] = (cy - 1, 12) if cm == 1 else (cy, cm - 1)
                st.rerun()
        with nav_lbl:
            st.markdown(f'<div class="vp-cal-month-title">{calendar.month_name[cm]} {cy}</div>', unsafe_allow_html=True)
        with nav_next:
            if st.button("▶", key="cal_next_m", width="stretch"):
                st.session_state["cal_year"], st.session_state["cal_month"] = (cy + 1, 1) if cm == 12 else (cy, cm + 1)
                st.rerun()
        with nav_today:
            if st.button("Today", key="cal_go_today", width="stretch"):
                today_d = now_ist().date()
                st.session_state["selected_date"] = today_d
                st.session_state["cal_year"], st.session_state["cal_month"] = today_d.year, today_d.month
                st.rerun()

        st.markdown('<div class="vp-cal-weekdays"><span>Mo</span><span>Tu</span><span>We</span><span>Th</span><span>Fr</span><span>Sa</span><span>Su</span></div>', unsafe_allow_html=True)

        month_counts = get_monthly_booking_counts(cy, cm)
        for week in calendar.monthcalendar(cy, cm):
            w_cols = st.columns(7, gap="small")
            for idx_d, day_num in enumerate(week):
                with w_cols[idx_d]:
                    if day_num == 0:
                        st.markdown("<div style='height:2.25rem;'></div>", unsafe_allow_html=True)
                        continue
                    d_obj = date(cy, cm, day_num)
                    d_iso = d_obj.strftime("%Y-%m-%d")
                    info = month_counts.get(d_iso)
                    tip = (
                        f"{d_obj.strftime('%d %b %Y')}: {info['total']} booking(s)"
                        + (f" ({info['pending']} pending)" if info["pending"] else "")
                        if info
                        else f"{d_obj.strftime('%d %b %Y')}: No bookings"
                    )
                    if d_obj == selected_date_val:
                        btn_key, btn_type = f"cal_sel_{d_iso}", "primary"
                    elif info and info["pending"] > 0:
                        btn_key, btn_type = f"cal_pending_{d_iso}", "secondary"
                    elif info:
                        btn_key, btn_type = f"cal_booked_{d_iso}", "secondary"
                    else:
                        btn_key, btn_type = f"cal_open_{d_iso}", "secondary"

                    if st.button(str(day_num), key=btn_key, type=btn_type, help=tip, width="stretch"):
                        st.session_state["selected_date"] = d_obj
                        st.rerun()

        st.markdown(
            f"""
            <div class="vp-cal-legend">
                <span class="vp-leg-item"><span class="vp-leg-swatch" style="background:#0B1F3A;"></span>Selected</span>
                <span class="vp-leg-item"><span class="vp-leg-swatch" style="background:#DCFCE7; border:1.5px solid #10B981;"></span>Booked</span>
                <span class="vp-leg-item"><span class="vp-leg-swatch" style="background:#FEF9E7; border:1.5px solid #D4A73A;"></span>Pending</span>
                <span><b>{len(month_counts)}</b> day(s) booked</span>
            </div>
            """,
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------------------
# Hero Header + Action Strip
# ---------------------------------------------------------------------------
selected_date_val = st.session_state["selected_date"]
date_str = selected_date_val.strftime("%Y-%m-%d")

st.markdown(
    f"""
    <div class="vp-hero-bar">
        <div class="vp-brand">
            <div class="vp-brand-icon">🏛️</div>
            <div>
                <div class="vp-brand-name">Christ Venue Booking</div>
                <div class="vp-brand-sub">
                    <span class="vp-user-role-pill">{role_info['icon']} {role_info['label']}</span>
                    <span>{html.escape(current_user['full_name'])} · {html.escape(current_user['department'])}</span>
                </div>
            </div>
        </div>
        <span class="vp-hero-campus-tag">CHRIST (Deemed to be University) · Central Campus</span>
    </div>
    """,
    unsafe_allow_html=True,
)

_, h_date, h_cta, h_out = st.columns([2.4, 1.75, 1.15, 0.8], vertical_alignment="center", gap="small")
with h_date:
    render_calendar_popover(selected_date_val, date_str)
with h_cta:
    if st.button("➕ Book Venue", type="primary", width="stretch"):
        open_booking_dialog(selected_date_val)
with h_out:
    if st.button("Sign Out", width="stretch"):
        st.session_state["user"] = None
        st.rerun()

if st.session_state.get("booking_flash"):
    st.success(st.session_state.pop("booking_flash"))

st.write("")


# ---------------------------------------------------------------------------
# Section 1: Live Campus Telemetry (3s Auto-Refresh) + Interactive Halls Grid
# ---------------------------------------------------------------------------
@st.fragment(run_every="3s")
def render_live_telemetry_strip(target_date: str) -> None:
    now = now_ist()
    current_hm = now.strftime("%H:%M")
    is_today = target_date == now.strftime("%Y-%m-%d")

    bookings_df = fetch_dataframe("SELECT * FROM bookings WHERE booking_date = ?", (target_date,))
    venues_count = int(fetch_dataframe("SELECT COUNT(*) AS c FROM venues").iloc[0]["c"])
    stock = get_equipment_stock()
    non_rejected = bookings_df[bookings_df["status"] != "Rejected"] if not bookings_df.empty else pd.DataFrame()

    if not non_rejected.empty and is_today:
        active_now = non_rejected[
            non_rejected["status"].isin(OCCUPANCY_STATUSES)
            & (non_rejected["start_time"] <= current_hm)
            & (non_rejected["end_time"] > current_hm)
        ]
    else:
        active_now = pd.DataFrame()

    used_tvs = int(active_now["smart_tv_qty"].sum()) if not active_now.empty else 0
    used_mics = int(active_now["mic_qty"].sum()) if not active_now.empty else 0
    pending_today = int((bookings_df["status"] == "Pending").sum()) if not bookings_df.empty else 0

    top_l, top_r = st.columns([3, 1.4], vertical_alignment="center")
    with top_l:
        nice_date = datetime.strptime(target_date, "%Y-%m-%d").strftime("%A, %d %B %Y")
        st.markdown(f'<div class="vp-section-title">Live Campus Snapshot — {nice_date}</div>', unsafe_allow_html=True)
    with top_r:
        st.markdown(
            f'<div style="text-align:right;"><span class="vp-live-pill">'
            f'<span class="vp-live-dot"></span>Live · {now.strftime("%I:%M:%S %p IST")}</span></div>',
            unsafe_allow_html=True,
        )

    s1, s2, s3, s4 = st.columns(4, gap="medium")
    with s1:
        render_stat_card(
            "Halls Available Now",
            f'{venues_count - len(active_now)} <span style="font-size:1rem; color:{TEXT_SUB}; font-weight:600;">/ {venues_count}</span>',
            f"{len(active_now)} currently in use", "🏛️", "#ECFDF5", "#059669", "accent-emerald", "good",
        )
    with s2:
        render_stat_card(
            '65" Smart TVs Ready',
            f'{max(0, stock["tv"] - used_tvs)} <span style="font-size:1rem; color:{TEXT_SUB}; font-weight:600;">/ {stock["tv"]}</span>',
            f"{used_tvs} deployed right now", "📺", "#EEF2F9", NAVY_MID,
        )
    with s3:
        render_stat_card(
            "Wireless Mics Ready",
            f'{max(0, stock["mic"] - used_mics)} <span style="font-size:1rem; color:{TEXT_SUB}; font-weight:600;">/ {stock["mic"]}</span>',
            f"{used_mics} deployed right now", "🎤", "#F0FDFA", "#0D9488", "accent-teal",
        )
    with s4:
        render_stat_card(
            "Pending Requests",
            str(pending_today),
            "Waiting for approval" if pending_today > 0 else "All requests reviewed",
            "⏳", "#FEF9E7", "#B45309", "accent-gold", "warn" if pending_today > 0 else "good",
        )


def render_live_halls_section(target_date: str) -> None:
    render_live_telemetry_strip(target_date)

    now = now_ist()
    current_hm = now.strftime("%H:%M")
    is_today = target_date == now.strftime("%Y-%m-%d")

    bookings_df = fetch_dataframe("SELECT * FROM bookings WHERE booking_date = ? ORDER BY start_time ASC", (target_date,))
    venues_df = fetch_dataframe("SELECT * FROM venues ORDER BY id ASC")
    non_rejected = bookings_df[bookings_df["status"] != "Rejected"] if not bookings_df.empty else pd.DataFrame()

    if not non_rejected.empty and is_today:
        active_now = non_rejected[
            non_rejected["status"].isin(OCCUPANCY_STATUSES)
            & (non_rejected["start_time"] <= current_hm)
            & (non_rejected["end_time"] > current_hm)
        ]
    else:
        active_now = pd.DataFrame()

    st.write("")
    st.markdown(
        '<div class="vp-section-title">Campus Venues</div>'
        '<div class="vp-section-sub">Pick any hall below to reserve it instantly with automatic conflict protection.</div>',
        unsafe_allow_html=True,
    )

    v_records = venues_df.to_dict("records")
    for row_start in range(0, len(v_records), 3):
        cols = st.columns(3, gap="medium")
        for col_i, vr in enumerate(v_records[row_start : row_start + 3]):
            v_name = vr["name"]
            match = active_now[active_now["venue_name"] == v_name] if not active_now.empty else pd.DataFrame()
            with cols[col_i]:
                with st.container(key=f"hall_card_{vr['id']}"):
                    if not match.empty:
                        ev = match.iloc[0]
                        end_dt = datetime.strptime(f"{target_date} {ev['end_time']}", "%Y-%m-%d %H:%M")
                        mins_left = max(0, int((end_dt - now).total_seconds() // 60))
                        bar_cls, pill_html = "busy", f'<span class="vp-pill-busy">In Use · {mins_left}m left</span>'
                        body_html = (
                            f'<div><strong>{html.escape(ev["event_title"])}</strong></div>'
                            f'<div style="color:{TEXT_SUB}; margin-top:2px;">{ev["start_time"]}–{ev["end_time"]} · 📺 {int(ev["smart_tv_qty"])} TV · 🎤 {int(ev["mic_qty"])} Mic</div>'
                        )
                    else:
                        next_line = "Open for bookings today"
                        if not non_rejected.empty:
                            up = non_rejected[(non_rejected["venue_name"] == v_name) & ((non_rejected["start_time"] > current_hm) if is_today else True)]
                            if not up.empty:
                                n0 = up.iloc[0]
                                next_line = f"Next: {n0['start_time']}–{n0['end_time']} ({n0['event_title']})"
                        bar_cls, pill_html = "", '<span class="vp-pill-free">Available Now</span>'
                        body_html = (
                            f'<div>{html.escape(vr["built_in_av"])}</div>'
                            f'<div style="color:{TEXT_SUB}; margin-top:2px;">🗓️ {html.escape(next_line)}</div>'
                        )

                    st.markdown(
                        f"""
                        <div class="vp-hall-top-bar {bar_cls}"></div>
                        <div class="vp-hall-header">
                            <div class="vp-hall-title">{html.escape(v_name)}</div>
                            {pill_html}
                        </div>
                        <div class="vp-hall-sub">{html.escape(vr['block'])} · Seats {vr['capacity']}</div>
                        <div class="vp-hall-info-box {bar_cls}">{body_html}</div>
                        """,
                        unsafe_allow_html=True,
                    )
                    if st.button(f"Book {v_name}", key=f"book_btn_{vr['id']}", width="stretch"):
                        open_booking_dialog(st.session_state["selected_date"], preselected_venue=v_name)

    st.write("")
    with st.container(key="timeline_card"):
        st.markdown(
            '<div class="vp-section-title" style="margin-top:0;">Schedule Timeline</div>'
            '<div class="vp-section-sub">Hover over any booking block to see department and AV equipment details.</div>',
            unsafe_allow_html=True,
        )
        if non_rejected.empty:
            st.info("No bookings scheduled for this date yet. Click **➕ Book Venue** above to add one.")
        else:
            plot_df = non_rejected.copy()
            plot_df["Start_DT"] = pd.to_datetime(plot_df["booking_date"] + " " + plot_df["start_time"])
            plot_df["End_DT"] = pd.to_datetime(plot_df["booking_date"] + " " + plot_df["end_time"])
            fig = px.timeline(
                plot_df, x_start="Start_DT", x_end="End_DT", y="venue_name", color="status",
                hover_data=["event_title", "department", "organizer", "smart_tv_qty", "mic_qty", "pa_system_qty"],
                color_discrete_map={"Dispatched": NAVY_MID, "Approved": "#059669", "Pending": GOLD, "Returned": "#94A3B8"},
            )
            fig.update_yaxes(autorange="reversed", title="")
            fig.update_xaxes(title="", showgrid=True, gridcolor="#F1F5F9")
            fig.update_layout(
                height=300, paper_bgcolor=CARD_BG, plot_bgcolor=CARD_BG,
                margin=dict(l=10, r=15, t=10, b=15),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, title=""),
            )
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


# ---------------------------------------------------------------------------
# Section 2: My Bookings (Student & Faculty)
# ---------------------------------------------------------------------------
def render_my_bookings_section() -> None:
    my_df = fetch_dataframe(
        "SELECT * FROM bookings WHERE LOWER(booked_by) = ? ORDER BY booking_date DESC, start_time ASC",
        (current_user["username"].lower(),),
    )
    st.markdown(
        f'<div class="vp-section-title">My Bookings ({len(my_df)})</div>'
        '<div class="vp-section-sub">Track approval status of your hall &amp; AV requests, or cancel upcoming bookings.</div>',
        unsafe_allow_html=True,
    )
    if my_df.empty:
        st.info("You haven't submitted any bookings yet. Click **➕ Book Venue** above to reserve a hall.")
        return

    for _, row in my_df.iterrows():
        c_info, c_act = st.columns([4.8, 1.0], vertical_alignment="center", gap="small")
        with c_info:
            st.markdown(
                f"""
                <div class="vp-req-card">
                    <div class="vp-req-title"><span>{html.escape(row['event_title'])}</span>{status_badge(row['status'])}</div>
                    <div class="vp-req-meta">
                        🏛️ <b>{html.escape(row['venue_name'])}</b> &nbsp;·&nbsp;
                        📅 {row['booking_date']} ({row['start_time']}–{row['end_time']}) &nbsp;·&nbsp;
                        📺 {int(row['smart_tv_qty'])} TV · 🎤 {int(row['mic_qty'])} Mic · 🔊 {int(row['pa_system_qty'])} PA
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with c_act:
            if row["status"] in ("Pending", "Approved"):
                if st.button("Cancel", key=f"my_cancel_{row['id']}", width="stretch"):
                    ok_c, msg_c = cancel_own_booking(int(row["id"]), current_user["username"])
                    if ok_c:
                        st.toast(msg_c, icon="🗑️")
                        st.rerun()
                    else:
                        st.error(msg_c)


# ---------------------------------------------------------------------------
# Section 3: Approver Desk (IT Support & Dean Office)
# ---------------------------------------------------------------------------
def render_approver_desk_section(target_date: str) -> None:
    all_bookings = fetch_dataframe(
        """
        SELECT * FROM bookings
        ORDER BY CASE WHEN requester_role = 'faculty' THEN 0 ELSE 1 END, booking_date ASC, start_time ASC
        """
    )

    pend_n = int((all_bookings["status"] == "Pending").sum())
    app_n = int((all_bookings["status"] == "Approved").sum())
    disp_n = int((all_bookings["status"] == "Dispatched").sum())
    ret_n = int((all_bookings["status"] == "Returned").sum())

    st.markdown(
        '<div class="vp-section-title">IT Support &amp; Dean Office Approval Desk</div>'
        '<div class="vp-section-sub">Review incoming booking requests, manage AV handovers, and audit the full campus ledger.</div>',
        unsafe_allow_html=True,
    )
    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        render_stat_card("Pending Approval", str(pend_n), "Requires your action" if pend_n else "Queue is clear", "⏳", "#FEF9E7", "#B45309", "accent-gold", "warn" if pend_n else "good")
    with k2:
        render_stat_card("Approved (Ready for AV)", str(app_n), "Confirmed reservations", "✅", "#ECFDF5", "#059669", "accent-emerald", "good")
    with k3:
        render_stat_card("AV Dispatched Now", str(disp_n), "Awaiting equipment return", "🚚", "#EEF2F9", NAVY_MID)
    with k4:
        render_stat_card("Completed / Returned", str(ret_n), "Closed events", "📦", "#F0FDFA", "#0D9488", "accent-teal")

    st.write("")
    flt1, flt2, flt3 = st.columns([1.3, 1.3, 2.0], gap="small")
    with flt1:
        date_scope = st.selectbox(
            "Date Scope", ["all", "selected"],
            format_func=lambda k: "All Dates" if k == "all" else f"Selected Date ({target_date})",
            label_visibility="collapsed", key="ap_date_scope",
        )
    with flt2:
        role_scope = st.selectbox(
            "Requester Role", ["All Requesters", "Faculty Priority Only", "Students Only"],
            label_visibility="collapsed", key="ap_role_scope",
        )
    with flt3:
        search_txt = st.text_input(
            "Search", placeholder="🔍 Search event, hall, department, or organizer...",
            label_visibility="collapsed", key="ap_search_txt",
        )

    scoped_df = all_bookings.copy()
    if date_scope == "selected":
        scoped_df = scoped_df[scoped_df["booking_date"] == target_date]
    if role_scope == "Faculty Priority Only":
        scoped_df = scoped_df[scoped_df["requester_role"] == "faculty"]
    elif role_scope == "Students Only":
        scoped_df = scoped_df[scoped_df["requester_role"] == "student"]
    if search_txt.strip():
        q = search_txt.strip().lower()
        scoped_df = scoped_df[
            scoped_df["event_title"].str.lower().str.contains(q)
            | scoped_df["venue_name"].str.lower().str.contains(q)
            | scoped_df["department"].str.lower().str.contains(q)
            | scoped_df["organizer"].str.lower().str.contains(q)
        ]

    pending_df = scoped_df[scoped_df["status"] == "Pending"]
    handover_df = scoped_df[scoped_df["status"].isin(["Approved", "Dispatched"])]

    q_labels = {
        "pending": f"⏳ Pending Review ({len(pending_df)})",
        "handover": f"🚚 AV Handover & Returns ({len(handover_df)})",
        "ledger": f"📄 Master Ledger ({len(scoped_df)})",
    }
    active_q = st.segmented_control(
        "Approval Queue View", ["pending", "handover", "ledger"], default="pending",
        format_func=lambda k: q_labels[k], label_visibility="collapsed", width="stretch", key="ap_queue_switch",
    ) or "pending"

    st.write("")
    if active_q == "pending":
        if pending_df.empty:
            st.success("All caught up — no pending requests match your current filter.")
            return
        for _, row in pending_df.iterrows():
            role_pill = (
                '<span class="vp-badge faculty">👨‍🏫 Faculty Priority</span>'
                if row["requester_role"] == "faculty"
                else '<span class="vp-badge student">🎒 Student</span>'
            )
            with st.container(key=f"ap_card_pend_{row['id']}"):
                render_approver_card_body(row, status_badge("Pending") + role_pill, "Requested AV")
                a_note, a_ok, a_no = st.columns([3.2, 1.0, 0.9], vertical_alignment="center", gap="small")
                with a_note:
                    st.caption("✅ Slot & movable AV stock pre-verified by conflict engine.")
                with a_ok:
                    if st.button("✅ Approve", key=f"ok_{row['id']}", type="primary", width="stretch"):
                        update_booking_status(int(row["id"]), "Approved")
                        st.toast(f"Approved: {row['event_title']}", icon="✅")
                        st.rerun()
                with a_no:
                    if st.button("Decline", key=f"no_{row['id']}", width="stretch"):
                        update_booking_status(int(row["id"]), "Rejected")
                        st.toast(f"Declined: {row['event_title']}", icon="❌")
                        st.rerun()

    elif active_q == "handover":
        if handover_df.empty:
            st.info("No approved or dispatched bookings awaiting AV handover.")
            return
        for _, row in handover_df.iterrows():
            is_disp = row["status"] == "Dispatched"
            with st.container(key=f"ap_card_ops_{row['id']}"):
                render_approver_card_body(row, status_badge(row["status"]), "Assigned AV")
                o_note, o_act, o_can = st.columns([3.0, 1.3, 0.85], vertical_alignment="center", gap="small")
                with o_note:
                    st.caption("🚚 Equipment deployed at hall — mark returned after event." if is_disp else "📋 Approved & ready for Central IT Store handover.")
                with o_act:
                    btn_txt, next_st, icon_t = ("📦 Mark Returned", "Returned", "📦") if is_disp else ("🚚 Hand Over AV", "Dispatched", "🚚")
                    if st.button(btn_txt, key=f"ops_{row['id']}", type="primary", width="stretch"):
                        update_booking_status(int(row["id"]), next_st)
                        st.toast(f"Marked as {next_st}!", icon=icon_t)
                        st.rerun()
                with o_can:
                    if st.button("Cancel", key=f"can_{row['id']}", width="stretch"):
                        update_booking_status(int(row["id"]), "Rejected")
                        st.rerun()

    else:
        cols = ["id", "event_title", "venue_name", "department", "organizer", "requester_role", "booking_date", "start_time", "end_time", "smart_tv_qty", "mic_qty", "pa_system_qty", "status"]
        st.dataframe(scoped_df[cols], width="stretch", hide_index=True)
        st.download_button("⬇️ Download Filtered Ledger (CSV)", data=scoped_df.to_csv(index=False).encode("utf-8"), file_name="christ_venue_bookings.csv", mime="text/csv")


# ---------------------------------------------------------------------------
# Section 4: Slot Finder, Analytics & Approver Demo Tools
# ---------------------------------------------------------------------------
def render_slot_finder_section(show_analytics: bool = True, show_demo_controls: bool = False) -> None:
    venues_df = fetch_dataframe("SELECT * FROM venues ORDER BY id ASC")
    stock = get_equipment_stock()
    day_df = fetch_dataframe("SELECT * FROM bookings WHERE booking_date = ? AND status != 'Rejected'", (date_str,))

    with st.container(key="finder_card"):
        st.markdown(
            '<div class="vp-section-title" style="margin-top:0;">Find an Available Hall</div>'
            '<div class="vp-section-sub">Choose your preferred time and equipment — we\'ll instantly show which halls are open.</div>',
            unsafe_allow_html=True,
        )
        f1, f2, f3, f4 = st.columns([2.2, 1, 1, 1], gap="medium")
        with f1:
            time_win = st.slider("Preferred Time Slot", time(8, 0), time(21, 0), (time(14, 0), time(16, 0)), step=timedelta(minutes=30), format="HH:mm")
        with f2:
            need_tv = st.number_input("Smart TVs", 0, stock["tv"], 1, key="find_tv")
        with f3:
            need_mic = st.number_input("Wireless Mics", 0, stock["mic"], 2, key="find_mic")
        with f4:
            need_pa = st.number_input("PA Systems", 0, stock["pa"], 0, key="find_pa")

        s_win, e_win = time_win[0].strftime("%H:%M"), time_win[1].strftime("%H:%M")
        if s_win >= e_win:
            st.warning("Please select an end time later than the start time.")
        else:
            slot = get_slot_availability(date_str, s_win, e_win)
            av_ok = need_tv <= slot["avail_tv"] and need_mic <= slot["avail_mic"] and need_pa <= slot["avail_pa"]
            (st.success if av_ok else st.error)(
                f"{'Equipment available' if av_ok else 'Not enough movable equipment'} for **{s_win}–{e_win}** "
                f"(Free: {slot['avail_tv']} TVs · {slot['avail_mic']} Mics · {slot['avail_pa']} PA)."
            )
            open_halls = [r["name"] for _, r in venues_df.iterrows() if r["name"] not in slot["occupied_venues"]]
            busy_halls = [r["name"] for _, r in venues_df.iterrows() if r["name"] in slot["occupied_venues"]]

            if open_halls:
                st.markdown("**Ready to Book:**")
                btn_cols = st.columns(min(3, len(open_halls)), gap="small")
                for idx_h, hname in enumerate(open_halls):
                    with btn_cols[idx_h % len(btn_cols)]:
                        if st.button(f"✅ Book {hname} ({s_win}–{e_win})", key=f"quick_find_{hname}", width="stretch"):
                            open_booking_dialog(selected_date_val, preselected_venue=hname, default_start=time_win[0], default_end=time_win[1])
            if busy_halls:
                st.caption("Already booked in this slot: " + ", ".join(busy_halls))

    if show_analytics:
        st.write("")
        ch1, ch2 = st.columns(2, gap="medium")
        with ch1:
            with st.container(key="chart_eq"):
                st.markdown('<div class="vp-section-title" style="margin-top:0;">Movable AV Usage Today</div><div class="vp-section-sub">Units reserved vs. Central IT Store stock</div>', unsafe_allow_html=True)
                eq_names = ['65" Smart TVs', "Wireless Mics", "PA Systems"]
                booked_vals = [int(day_df[c].sum()) if not day_df.empty else 0 for c in ("smart_tv_qty", "mic_qty", "pa_system_qty")]
                fig_eq = go.Figure(
                    [
                        go.Bar(name="Reserved Today", x=eq_names, y=booked_vals, marker_color=NAVY_MID),
                        go.Bar(name="Total Store Stock", x=eq_names, y=[stock["tv"], stock["mic"], stock["pa"]], marker_color=GOLD),
                    ]
                )
                fig_eq.update_layout(
                    barmode="group", height=265, paper_bgcolor=CARD_BG, plot_bgcolor=CARD_BG,
                    margin=dict(l=10, r=10, t=10, b=20),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                    yaxis=dict(showgrid=True, gridcolor="#F1F5F9", title="Units"),
                )
                st.plotly_chart(fig_eq, width="stretch", config={"displayModeBar": False})

        with ch2:
            with st.container(key="chart_hall"):
                st.markdown('<div class="vp-section-title" style="margin-top:0;">Bookings by Venue</div><div class="vp-section-sub">Active reservations per campus hall today</div>', unsafe_allow_html=True)
                counts = [int((day_df["venue_name"] == vn).sum()) if not day_df.empty else 0 for vn in venues_df["name"]]
                fig_h = go.Figure([go.Bar(y=venues_df["name"], x=counts, orientation="h", marker_color=NAVY_DARK, text=counts, textposition="outside")])
                fig_h.update_layout(
                    height=265, paper_bgcolor=CARD_BG, plot_bgcolor=CARD_BG,
                    margin=dict(l=10, r=24, t=10, b=20),
                    xaxis=dict(showgrid=True, gridcolor="#F1F5F9", dtick=1, title="Bookings"),
                    yaxis=dict(autorange="reversed"),
                )
                st.plotly_chart(fig_h, width="stretch", config={"displayModeBar": False})

        if not day_df.empty and user_role == "faculty":
            st.write("")
            st.download_button(f"⬇️ Download {date_str} Campus Schedule (CSV)", data=day_df.to_csv(index=False).encode("utf-8"), file_name=f"christ_schedule_{date_str}.csv", mime="text/csv")

    if show_demo_controls:
        st.write("")
        with st.expander("⚙️ Demo & Evaluation Controls (Approver Only)"):
            st.caption("Simulate incoming Student/Faculty requests or reset demo data during evaluation.")
            d1, d2 = st.columns(2, gap="small")
            with d1:
                if st.button("⚡ Simulate Incoming Request", width="stretch"):
                    ok, msg = simulate_incoming_request(date_str)
                    if ok:
                        st.toast(msg, icon="⚡")
                        st.rerun()
                    else:
                        st.warning(msg)
            with d2:
                if st.button("🔄 Reset Demo Data", width="stretch"):
                    reset_demo_data()
                    st.toast("Sample bookings reset for today!", icon="🔄")
                    st.rerun()


# ---------------------------------------------------------------------------
# Role-Tailored Tab Router
# ---------------------------------------------------------------------------
if user_role == "approver":
    pending_total = int(fetch_dataframe("SELECT COUNT(*) AS c FROM bookings WHERE status = 'Pending'").iloc[0]["c"])
    t1, t2, t3 = st.tabs([f"📋 Approval Desk ({pending_total})" if pending_total else "📋 Approval Desk", "🏛️ Live Campus Halls", "📊 Analytics & Demo Tools"])
    with t1:
        render_approver_desk_section(date_str)
    with t2:
        render_live_halls_section(date_str)
    with t3:
        render_slot_finder_section(show_analytics=True, show_demo_controls=True)
elif user_role == "faculty":
    t1, t2, t3 = st.tabs(["🏛️ Halls & Schedule", "📌 My Bookings", "🔍 Slot Finder & Analytics"])
    with t1:
        render_live_halls_section(date_str)
    with t2:
        render_my_bookings_section()
    with t3:
        render_slot_finder_section(show_analytics=True, show_demo_controls=False)
else:
    t1, t2, t3 = st.tabs(["🏛️ Halls & Schedule", "📌 My Bookings", "🔍 Find a Free Slot"])
    with t1:
        render_live_halls_section(date_str)
    with t2:
        render_my_bookings_section()
    with t3:
        render_slot_finder_section(show_analytics=False, show_demo_controls=False)
