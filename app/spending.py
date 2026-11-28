"""Expense entry, receipts and spending insights for the local personal ledger."""
from datetime import date
from html import escape

import altair as alt
import pandas as pd
import streamlit as st

from app import design
from mls import ledger
from mls import spending as store
from mls.data.transactions import LABELS

PALETTE = ["#dd785a", "#307e90", "#a56a99", "#65916f", "#c39b46",
           "#586d94", "#9e6b4c", "#548e8e", "#7d70a1", "#af6676"]


def money(cents, unit="HK$"):
    return f"{unit} {cents/100:,.2f}"


def saved(scope, message, clear=(), *, section="entry"):
    st.session_state[scope+"-flash"] = (section, message, tuple(clear))
    st.rerun()


def review_source(source, run_id=None):
    if source == "federated":
        return f"联邦模型 · 本机 INT8 推理 · 实验 {run_id}"
    return {"rule_zh": "本地中文关键词", "rule_en": "本地英文关键词"}.get(source, "")


def expense_entry(db, today, scope, base, classify):
    location, price = st.columns([3, 2])
    place = location.text_input("在哪里花的？", placeholder="例如 添好运", max_chars=180, key=base+"-place")
    amount = price.number_input("消费金额（HKD）", min_value=0., max_value=999999999.99,
                                value=None, placeholder="例如 68.50", step=1., key=base+"-amount")
    desc = st.text_input("买了什么？（选填）", placeholder="例如 虾饺和午餐", max_chars=300, key=base+"-desc")
    day_col, recognize_col = st.columns([2, 3], vertical_alignment="bottom")
    day = day_col.date_input("日期", value=today, max_value=today, key=base+"-day")

    inputs = (place.strip(), desc.strip())
    review_key, category_key = base+"-review", base+"-category"
    review = st.session_state.get(review_key)
    if review and review[0] != inputs:
        del st.session_state[review_key]
        st.session_state[category_key] = None
        review = None
    if recognize_col.button("识别类别", icon=":material/search:", use_container_width=True,
                            key=base+"-recognize", help="根据商户和用途给出建议，供你核对。"):
        if inputs[0]:
            proposal = store.review_suggestion(*inputs, classify)
            review = (inputs, proposal)
            st.session_state[review_key] = review
            st.session_state[category_key] = proposal.label
        else:
            st.warning("先填消费地点或商户，再让哈士奇帮你认小票。", icon="🐾")
    suggestion = review[1] if review else None
    if suggestion and suggestion.label:
        with st.container(key="receipt-review"):
            st.markdown(f"**哈士奇建议归入「{suggestion.label}」**")
            st.caption(review_source(suggestion.source, suggestion.run_id))
    elif suggestion:
        st.caption("这张小票还认不出来。可以补充用途再识别，也可以自己选类别。")
    category = st.selectbox("消费类别", LABELS, index=None, placeholder="点击识别类别，或自己选择",
                            key=category_key)
    if st.button("确认记录这笔消费", type="primary", icon=":material/check:", use_container_width=True,
                 key=base+"-confirm"):
        try:
            if not inputs[0]:
                raise ValueError("请填写消费地点或商户。")
            if amount is None or amount <= 0:
                raise ValueError("请输入大于零的金额。")
            if category not in LABELS:
                raise ValueError("请先识别并核对类别，或手动选择一个类别，再确认记账。")
            store.add_or_edit(db, day=day, kind="支出", place=place, description=desc,
                              category=category, amount=amount, suggestion=suggestion)
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.session_state.pop(review_key, None)
            st.session_state[scope+"-支出-sequence"] = st.session_state.get(scope+"-支出-sequence", 0) + 1
            st.session_state[scope+"-month"] = day.strftime("%Y-%m")
            saved(scope, f"已记入 {day:%m/%d} 的「{category}」消费，金额 {money(ledger.cents(amount), 'HKD')}。")


def entry(db, today, scope, classify):
    title, modes = st.columns([1,1],vertical_alignment="center")
    with title:
        design.card_title("记一笔收支", "receipt")
    mode = modes.radio("收支类型", ["消费","收入","转账"],horizontal=True,
                       key=scope+"-mode",label_visibility="collapsed")
    kind = "支出" if mode == "消费" else mode
    sequence_key = f"{scope}-{kind}-sequence"
    sequence = st.session_state.get(sequence_key, 0)
    base = f"{scope}-{kind}-{sequence}"
    if kind == "支出":
        expense_entry(db, today, scope, base, classify)
        return
    with st.form(base + "-form", border=False, enter_to_submit=False):
        location, price = st.columns([3, 2])
        placeholder = "例如 十一月工资" if kind == "收入" else "例如 从活期转到储蓄账户"
        desc = location.text_input("款项来源或用途", placeholder=placeholder, max_chars=300)
        amount = price.number_input(f"{mode}金额（HKD）", min_value=0., max_value=999999999.99,
                                    value=None, placeholder="例如 68.50", step=1.)
        day = st.date_input("日期", value=today, max_value=today)
        if st.form_submit_button(f"确认记录这笔{mode}", type="primary", icon=":material/check:",
                                 use_container_width=True):
            try:
                if amount is None or amount <= 0:
                    raise ValueError("请输入大于零的金额。")
                store.add_or_edit(db, day=day, kind=kind, place="", description=desc, category=kind, amount=amount)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state[sequence_key] = sequence + 1
                st.session_state[scope + "-month"] = day.strftime("%Y-%m")
                saved(scope, f"已记入 {day:%m/%d} 的{mode}，金额 {money(ledger.cents(amount), 'HKD')}。")


def insights(summary, scope):
    design.card_title("消费足迹", "trail")
    if not summary["expenses"]:
        st.info("还没有这个月的消费足迹。在页首记一笔，小票的地点和类别就会出现在这里。", icon="🐾")
        return
    view = st.radio("统计方式", ["按类别","按地点","按日期"],horizontal=True,
                    label_visibility="collapsed",key=scope+"-chart")
    height = 230
    if view=="按日期":
        frame = pd.DataFrame([(d,v/100) for d,v in sorted(summary["by_day"].items())],columns=["日期","金额"])
        frame["日"] = frame["日期"].str[-2:]
        chart = alt.Chart(frame).mark_bar(color="#41858d",cornerRadiusTopLeft=5,cornerRadiusTopRight=5).encode(
            x=alt.X("日:O",title="日期（日）",axis=alt.Axis(labelAngle=0,labelOverlap=True)), y=alt.Y("金额:Q",title="消费（HKD）"),
            tooltip=["日期",alt.Tooltip("金额:Q",format=",.2f",title="消费（HKD）")])
        peak_day, peak_amount = summary["by_day"].most_common(1)[0]
        note = f"{peak_day[5:].replace('-', '/')} 消费最多，合计 {money(peak_amount)}。"
    else:
        by = summary["by_category" if view=="按类别" else "by_place"]
        data = pd.DataFrame([(k,v/100,v/summary["spent"]) for k,v in by.most_common()],
                            columns=["去向","金额","比例"])
        tooltip=["去向",alt.Tooltip("金额:Q",format=",.2f",title="金额（HKD）"),
                 alt.Tooltip("比例:Q",format=".1%")]
        if view=="按类别":
            present = [label for label in LABELS if label in by]
            colors = [PALETTE[LABELS.index(label)] for label in present]
            chart = alt.Chart(data).mark_arc(innerRadius=53,outerRadius=90,padAngle=.025,cornerRadius=4).encode(
                theta=alt.Theta("金额:Q",stack=True), color=alt.Color("去向:N",
                    scale=alt.Scale(domain=present,range=colors),legend=alt.Legend(title=None,orient="bottom",columns=3)),
                tooltip=tooltip)
        else:
            # All places remain in receipts; keep the overview readable for large ledgers.
            if len(data)>8:
                st.caption(f"显示消费最多的 8 个地点，共 {len(data)} 个。")
            height = max(100, min(len(data), 8)*33)
            chart = alt.Chart(data.head(8)).mark_bar(color="#41858d",cornerRadiusEnd=5,size=17).encode(
                y=alt.Y("去向:N",sort="-x",title=None,axis=alt.Axis(labelLimit=120)), x=alt.X("金额:Q",title="消费（HKD）"),tooltip=tooltip)
        leader, value = by.most_common(1)[0]
        note = f"「{leader}」共 {money(value)}，占本月消费 {value/summary['spent']:.0%}。"
    chart = chart.properties(height=height).configure_view(strokeWidth=0).configure_axis(
        gridColor="#dee8e5",gridDash=[3,3],domainColor="#acbfbe",labelColor="#314e52",titleColor="#314e52")
    st.altair_chart(chart,use_container_width=True)
    st.html(f"<small>{escape(note)}</small>")


def open_receipt_experiment(run_id):
    st.session_state["lab-receipt-run"] = run_id
    st.session_state["lab_open"] = True


def history(db, scope, rows, today):
    if not rows:
        st.caption("小票夹还是空的。这个月保存的消费、收入和转账都会收在这里。")
        return
    criteria_key = scope + "-criteria"
    applied_query, applied_kind = st.session_state.get(criteria_key, ("", "全部"))
    st.session_state.setdefault(scope+"-search", applied_query)
    st.session_state.setdefault(scope+"-filter", applied_kind)
    with st.form(scope+"-history-filter", border=False, enter_to_submit=False):
        c1,c2 = st.columns([2,1])
        query = c1.text_input("查找记录", placeholder="输入地点、用途或类别",key=scope+"-search")
        selected_kind = c2.selectbox("显示类型",["全部","支出","收入","转账"],key=scope+"-filter")
        if st.form_submit_button("确认筛选"):
            st.session_state[criteria_key] = (query.strip(), selected_kind)
    query, kind = st.session_state.get(criteria_key, ("", "全部"))
    search = query.casefold()
    shown = [r for r in rows if (kind=="全部" or r["kind"]==kind) and search in
             " ".join([r["place"],r["description"],r["category"]]).casefold()]
    if not shown:
        st.info("没有找到匹配的小票。可以换个商户名，或把显示类型切回「全部」。",icon="🐾")
        return
    if search or kind != "全部":
        st.caption(f"找到 {len(shown)} 张小票 · 本月共 {len(rows)} 张")
    else:
        st.caption(f"本月共 {len(rows)} 张小票")
    columns = ["日期","地点 / 商户","金额（HKD）","类型","类别","用途"]
    if any(r.get("suggested_category") for r in shown):
        columns.append("识别建议")
    st.dataframe([{"日期":r["day"],"类型":r["kind"],"地点 / 商户":r["place"] or "—",
                   "用途":r["description"],"类别":r["category"],"金额（HKD）":r["cents"]/100,
                   "识别建议":r.get("suggested_category")} for r in shown], column_order=columns,
                 column_config={"金额（HKD）":st.column_config.NumberColumn(format="%.2f")},
                 hide_index=True,use_container_width=True)
    with st.expander("修改或删除一张小票"):
        lookup = {r["id"]:r for r in shown}
        rid = st.selectbox("选一笔流水",list(lookup),key=scope+"-selected",
                           format_func=lambda k:f'{lookup[k]["day"]} · {lookup[k]["place"] or lookup[k]["description"]} · {money(lookup[k]["cents"])}')
        record=lookup[rid]
        base=f"{scope}-edit-{rid}"
        if record.get("suggested_category"):
            source = review_source(record["suggestion_source"], record["suggestion_run_id"])
            st.caption(f"当时建议「{record['suggested_category']}」 · 小票类别「{record['category']}」 · {source}")
            if record["suggestion_run_id"]:
                st.button("查看这张小票的训练实验", icon=":material/science:", key=base+"-experiment",
                          on_click=open_receipt_experiment, args=(record["suggestion_run_id"],))
        with st.form(base, border=False, enter_to_submit=False):
            place = st.text_input("地点 / 商户",record["place"],max_chars=180) if record["kind"]=="支出" else record["place"]
            desc = st.text_input("用途或来源",record["description"],max_chars=300)
            a,b = st.columns(2)
            amount = a.number_input("修订金额（HKD）",value=record["cents"]/100,min_value=.01,
                                    max_value=max(999999999.99, record["cents"]/100),step=1.)
            old_day = date.fromisoformat(record["day"])
            day = b.date_input("修订日期",value=old_day,max_value=max(today,old_day))
            category = record["category"]
            if record["kind"]=="支出":
                category=st.selectbox("修订类别",LABELS,index=LABELS.index(category))
            if st.form_submit_button("确认修改小票"):
                try:
                    store.add_or_edit(db,day=day,kind=record["kind"],place=place,description=desc,
                                      category=category,amount=amount,original=record)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    saved(scope,"小票已更新，金额和图表已重新统计。",section="history")
        confirm=st.checkbox(f"确认删除第 {rid} 号流水",key=base+"-confirm")
        if st.button("删除这条流水",key=base+"-delete",disabled=not confirm):
            try:
                store.remove(db,record)
            except ValueError as exc:
                st.error(str(exc))
            else:
                saved(scope,"小票已删除，金额和图表已重新统计。",[base+"-confirm"],section="history")


def render(db, today, book, classify, *, entry_area=None):
    scope="spend-"+book
    store.initialize(db,sample=book=="示例账本")
    section,message,keys = st.session_state.pop(scope+"-flash",("", "", ()))
    for key in keys:
        st.session_state.pop(key,None)
    with entry_area if entry_area is not None else st.container(border=True):
        entry(db,today,scope,classify)
        if section=="entry":
            st.success(message,icon="🐾")
    records=ledger.rows(db)
    current=today.strftime("%Y-%m")
    months=sorted({current,*(r["day"][:7] for r in records)},reverse=True)
    with st.container(border=True,key="spendmonth"):
        title,months_column=st.columns([2,1],vertical_alignment="center")
        with title:
            design.card_title("月度收支", "calendar")
        month=months_column.selectbox("统计月份",months,index=months.index(current),key=scope+"-month")
        summary=store.totals(records,month)
        budget=ledger.cents(ledger.plan(db)[0])
        spent=summary["spent"]
        a,b,c=st.columns(3)
        a.metric("本月消费",money(spent),help=f'{len(summary["expenses"])} 笔支出')
        b.metric("预算结余",money(budget-spent),help=f"月度预算 {money(budget,'HKD')}")
        c.metric("本月收入",money(summary["income"]),help="转账独立记录，不计入收支。")
        if budget:
            fraction=spent/budget
            usage=f"已使用每月预算的 {fraction:.1%}"
            if spent>budget:
                usage+=f" · 超出 {money(spent-budget,'HKD')}"
            st.progress(min(1.,fraction),text=usage)
        else:
            st.caption("每月预算为零。设定额度后，这里会显示消费进度。")
        with st.expander("调整每月预算"):
            with st.form(scope+"-budget-form", border=False, enter_to_submit=False):
                updated=st.number_input("每月消费预算（HKD）",min_value=0.,max_value=999999999.99,
                                        value=budget/100,step=100., key=scope+"-budget")
                st.caption("额度适用于每个月，消费和存款分别记账。")
                if st.form_submit_button("确认更新预算"):
                    store.set_budget(db,updated)
                    saved(scope,"已更新每月预算。",section="budget")
        if section=="budget":
            st.success(message,icon="🐾")
    with st.container(border=True,key="spendchart"):
        insights(summary,scope)
    with st.container(border=True,key="spendhistory"):
        design.card_title("哈士奇的小票夹", "ticket")
        if section=="history":
            st.success(message,icon="🐾")
        history(db,scope,summary["rows"],today)
