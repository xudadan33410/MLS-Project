"""Deposit entry, balance history and goals for the local savings journal."""
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from app import design
from mls import savings
from mls.ledger import cents


def hkd(amount):
    return f"HK$ {amount / 100:,.2f}"


def markdown_currency(text):
    return text.replace("HK$", r"HK\$")


def _entry(db, today, data, prefix, done):
    design.card_title("存入多少钱？", "paw")
    if message := st.session_state.pop(prefix + "-message", ""):
        st.success(markdown_currency(message), icon="🐾")

    deposit_tab, balance_tab = st.tabs(["＋ 存一笔", "＝ 设置总存款"])
    with deposit_tab, st.form(prefix + "-deposit", border=False, enter_to_submit=False):
        nonce = st.session_state.get(prefix + "-sequence", 0)
        cash, calendar = st.columns([1.4, 1])
        amount = cash.number_input(
            "本次存入金额（HKD）", min_value=0., value=None, placeholder="例如 200.00",
            step=10., format="%.2f", key=f"{prefix}-amount-{nonce}",
        )
        day = calendar.date_input(
            "存入日期", today, min_value=date(1900, 1, 1), max_value=today, key=f"{prefix}-day-{nonce}",
        )
        note = st.text_input(
            "存款备注（选填）", max_chars=140, placeholder="例如 把这周的咖啡钱存起来",
            key=f"{prefix}-note-{nonce}",
        )
        if st.form_submit_button("确认存入", type="primary", icon=":material/check:", use_container_width=True):
            try:
                if amount is None:
                    raise ValueError("请输入本次存入金额。")
                value = cents(amount)
                savings.deposit(db, today, day, value, note)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state[prefix + "-sequence"] = nonce + 1
                total = savings.snapshot(db, today).total_cents
                done(f"已存入 {hkd(value)}，当前总存款 {hkd(total)}。")

    with balance_tab, st.form(prefix + "-balance", border=False, enter_to_submit=False):
        actual = st.number_input(
            "实际总存款（HKD）", value=data.total_cents / 100, min_value=0., step=10.,
            format="%.2f", key=f"{prefix}-actual-{data.total_cents}",
        )
        st.caption(markdown_currency(f"账本当前为 {hkd(data.total_cents)}。填入核对后的总额，差额会记入今天的余额校准。"))
        if st.form_submit_button("确认更新总存款", type="primary", icon=":material/check:", use_container_width=True):
            try:
                changed = savings.reconcile(db, today, cents(actual), data.total_cents)
            except ValueError as exc:
                st.error(str(exc))
            else:
                done(f"当前总存款已校准至 {hkd(cents(actual))}。" if changed else "实际总存款与账本一致。")


def _balance_chart(data, today, prefix):
    design.card_title("储蓄余额走势", "trail")
    if not data.entries and not data.opening_cents:
        st.info("存下第一笔后，这里会出现你的余额曲线。", icon="🐾")
        return

    days = {"近 30 天": 30, "近 90 天": 90, "全部": None}
    selected = st.radio(
        "走势时间范围", list(days), index=2, horizontal=True, key=prefix + "-range", label_visibility="collapsed",
    )
    history = data.history
    if days[selected]:
        start = (today - timedelta(days=days[selected] - 1)).isoformat()
        if start > history[0][0]:
            # Carry the last known balance into the window even when no deposit fell on its first day.
            opening = next(balance for day, balance in reversed(history) if day <= start)
            history = [(start, opening)] + [(day, balance) for day, balance in history if day > start]

    chart_data = pd.DataFrame(history, columns=["日期", "余额"])
    chart_data["余额"] = chart_data["余额"] / 100
    chart_data["日期"] = pd.to_datetime(chart_data["日期"])
    chart_data["最新"] = chart_data.index == chart_data.index[-1]
    ticks = chart_data["日期"].tolist() if len(history) <= 5 else alt.Undefined
    date_format = "%y/%m/%d" if chart_data["日期"].iloc[0].year != chart_data["日期"].iloc[-1].year else "%m/%d"
    base = alt.Chart(chart_data).encode(
        x=alt.X("日期:T", title=None, axis=alt.Axis(format=date_format, values=ticks, tickCount=5, grid=False)),
        y=alt.Y("余额:Q", title="HKD", scale=alt.Scale(zero=False), axis=alt.Axis(tickCount=4, format="~s")),
        tooltip=[
            alt.Tooltip("日期:T", format="%Y-%m-%d"),
            alt.Tooltip("余额:Q", format=",.2f", title="当日余额（HKD）"),
        ],
    )
    line = base.mark_line(color="#245D54", strokeWidth=3, interpolate="step-after")
    stops = base.mark_point(filled=True, color="#D8F2DD", stroke="#245D54", strokeWidth=2, size=64, opacity=1)
    latest = base.transform_filter(alt.datum["最新"]).mark_point(
        filled=True, color="#F3B66D", stroke="#654727", size=110, opacity=1,
    )
    chart = (line + stops + latest).properties(height=196).configure_view(stroke=None).configure_axis(
        gridColor="#DBE4DF", domain=False, tickSize=0, labelPadding=7,
    )
    st.altair_chart(chart, use_container_width=True)
    st.caption(markdown_currency(f"区间起始余额 {hkd(history[0][1])} · 同一天的记录合并成一个点，可点按查看当日余额。"))


def _goal(db, data, prefix, done):
    design.card_title("储蓄目标", "flag")
    if data.goal_cents:
        progress = min(1., data.total_cents / data.goal_cents)
        st.text(data.goal_name)
        label = f"{progress:.0%} · {hkd(data.total_cents)} / {hkd(data.goal_cents)}"
        st.progress(progress, text=markdown_currency(label))
        if data.total_cents >= data.goal_cents:
            st.success("抵达目标！你可以在下方设置下一站。", icon="🐾")
    else:
        st.caption("给下一件想做的事定个金额，每笔存入都会更新进度。")
    with st.expander("修改储蓄目标" if data.goal_cents else "设置储蓄目标", icon=":material/flag:"):
        with st.form(prefix + "-goal", border=False, enter_to_submit=False):
            name_col, amount_col = st.columns(2)
            name = name_col.text_input(
                "目标名称", value=data.goal_name, max_chars=80, key=prefix + "-goal-name",
            )
            target = amount_col.number_input(
                "目标金额（HKD）", value=data.goal_cents / 100, min_value=0., step=100., format="%.2f",
                help="填 0 可暂停此目标。", key=prefix + "-goal-amount",
            )
            if st.form_submit_button("确认保存目标", icon=":material/check:"):
                try:
                    savings.set_goal(db, name, cents(target))
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    done("储蓄目标已更新。")


def _records(db, today, data, prefix, done):
    design.card_title("存款记录", "notebook")
    if not data.entries:
        st.caption("存入金额或校准总额后，日期、变动和备注都会记在这里。")
        return
    st.caption(f"共 {len(data.entries)} 笔 · 最近的记录在最上方")
    st.dataframe(
        [{"日期": row["day"], "记录类型": row["kind"], "变动（HKD）": row["amount"] / 100, "备注": row["note"] or "—"}
         for row in data.entries],
        column_config={"变动（HKD）": st.column_config.NumberColumn(format="%+.2f")},
        hide_index=True, use_container_width=True,
    )
    with st.expander("修改或删除一条记录", icon=":material/edit_note:"):
        lookup = {row["id"]: row for row in data.entries}
        selected = st.selectbox(
            "选择存款记录", list(lookup),
            format_func=lambda i: f'#{i} · {lookup[i]["day"]} · {lookup[i]["kind"]} {hkd(lookup[i]["amount"])}',
            key=prefix + "-selected",
        )
        row = lookup[selected]
        key = f"{prefix}-{selected}"
        if row["kind"] == "存入":
            with st.form(key + "-edit", border=False, enter_to_submit=False):
                cash, calendar = st.columns(2)
                updated = cash.number_input(
                    "修改存入金额（HKD）", value=row["amount"] / 100, min_value=0., step=10.,
                    format="%.2f", key=key + "-amount",
                )
                new_day = calendar.date_input(
                    "修改日期", date.fromisoformat(row["day"]), min_value=date(1900, 1, 1),
                    max_value=today, key=key + "-day",
                )
                new_note = st.text_input("修改备注", row["note"], max_chars=140, key=key + "-note")
                if st.form_submit_button("确认修改存款", icon=":material/check:"):
                    try:
                        savings.deposit(db, today, new_day, cents(updated), new_note, entry_id=selected)
                    except ValueError as exc:
                        st.error(str(exc))
                    else:
                        done("这笔存款已更新，历史曲线已重新计算。")
        sure = st.checkbox("确认删除所选记录", key=key + "-confirm-delete")
        if st.button("删除记录", disabled=not sure, key=key + "-delete", icon=":material/delete_outline:"):
            try:
                savings.remove(db, selected)
            except ValueError as exc:
                st.error(str(exc))
            else:
                done("已删除所选记录，并重新计算余额。")


def render(db, today, book, *, entry_area=None):
    data = savings.snapshot(db, today)
    prefix = f"saving-{book}"

    def done(message):
        st.session_state[prefix + "-message"] = message
        st.rerun()

    with entry_area if entry_area is not None else st.container():
        _entry(db, today, data, prefix, done)
    total, month, target = st.columns(3)
    total.metric("当前总存款", hkd(data.total_cents), help="账本期初余额，加上所有存入和余额校准。")
    month.metric("本月新存入", hkd(data.month_cents), help="本月存入记录合计，余额校准单独计算。")
    target.metric("距离储蓄目标", hkd(max(data.goal_cents - data.total_cents, 0)) if data.goal_cents else "待设置")

    with st.container(border=True):
        _balance_chart(data, today, prefix)
    with st.container(border=True):
        _goal(db, data, prefix, done)
    with st.container(border=True):
        _records(db, today, data, prefix, done)
