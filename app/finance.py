"""Local planning choices driven by cash needs, deadlines and user-selected risk."""
import sqlite3

import streamlit as st

from app import debt_plan, design
from mls import plans
from mls.ledger import cents

PURPOSES = {"随时周转": "cash", "限期攒钱": "goal", "优先还债": "debt", "长期积累": "growth"}
RISK_GUIDE = "https://www.investor.gov/introduction-investing/investing-basics/save-and-invest/gauge-your-risk-tolerance"
PORTFOLIO_GUIDE = "https://www.ifec.org.hk/web/tc/moneyessentials/financial-planning/building-an-investment-portfolio.page"
BANK_GUIDE = "https://www.ifec.org.hk/web/tc/financial-products/personal-banking/bank-accounts.page"


def amount_input(where, label, key, initial, help=None):
    if key not in st.session_state:
        st.session_state[key] = initial / 100
    amount = where.number_input(label, min_value=0., step=100., format="%.2f", key=key, help=help)
    return cents(amount or 0)


def _allocation(items, total):
    if not total:
        return
    bars, labels = [], []
    for label, value, color in items:
        if value:
            bars.append(f'<span style="flex:{value};background:{color}"></span>')
            labels.append(f'<li><i style="background:{color}"></i>{label} <b>{plans.money(value)}</b></li>')
    st.html('<div class="finance-allocation"><div class="allocation-stripe" aria-hidden="true">'
            + "".join(bars) + '</div><ul>' + "".join(labels) + '</ul></div>')


def _goal_answer(plan, inputs, name):
    months, monthly = inputs["months"], inputs["monthly_saving"]
    design.card_title(f"{name or '这笔目标'}的攒钱进度", "flag")
    a, b, c = st.columns(3)
    a.metric("今天能先留出", plans.money(plan["deposit"]))
    b.metric("每月至少需要存", plans.money(plan["monthly_required"]))
    c.metric("按当前月存的期末缺口", plans.money(plan["projected_gap"]))
    if not plan["target_gap"]:
        st.write("这笔目标今天就能备齐。可以单设一个储蓄子账户，留到用款当天；超出目标的本金继续灵活备用。")
    elif not plan["projected_gap"]:
        st.html(f"<p>按每月新增 <strong>{plans.money(monthly)}</strong> 的节奏，"
                f"约 <strong>{(plan['target_gap'] + monthly - 1) // monthly} 个月</strong>就能攒够。"
                "可以把转存日设在发薪之后，达到目标时停止转入。</p>")
    elif monthly:
        required_months = (plan["target_gap"] + monthly - 1) // monthly
        st.html(f"<p>要赶上 {months} 个月后的期限，每月还需多存 <strong>"
                f"{plans.money(plan['monthly_required'] - monthly)}</strong>。"
                f"如果维持现在的月存额，约需 <strong>{required_months} 个月</strong>攒够。</p>")
    else:
        st.html(f"<p>今天备款后还差 <strong>{plans.money(plan['target_gap'])}</strong>。"
                f"把这笔缺口分到剩下的 {months} 个月，填入每月能新增的金额，就能看看期限是否合适。</p>")
    st.caption("按每月末存入一次计算，只计本金；最后一个月存够余下差额即可。")


def _growth_answer(plan, inputs):
    design.card_title("这笔长期资金怎么安排", "trail")
    if not plan["usable"]:
        st.write("当前可安排的本金为零。先在存钱页记录结余，或核对下方账本预留，再回来试算。")
    elif plan["liquid"] == plan["usable"]:
        st.write("当前本金需要全部留作机动。等这笔支出确定后，再用余下的钱评估长期安排。")
    elif inputs["months"] <= 60:
        st.write(f"你预计在 {inputs['months']} 个月后用钱。可以把余款放进独立储蓄账户；"
                 "若用款日已确定，也可比较在此前到期的港元定存。")
        st.caption("本试算将五年及以内的明确用款视作较短期限。")
    elif not inputs["accept_loss"]:
        st.write("你希望本金稳定。可以按预计用款时间把余款分批留在储蓄账户或分批到期的定存里，减少临时提前支取的机会。")
    elif not plan["equity"]:
        st.write("你填写的期限和风险偏好允许比较长期投资。可在上方输入自愿承担波动的金额，观察这部分对整体资金的影响。")
    else:
        equity = plan["equity"]
        periods = min(12, equity)  # Each illustrated instalment is at least one HK cent.
        base, remainder = divmod(equity, periods)
        st.html(f"<p>你选择拿 <strong>{plans.money(equity)}</strong> 做长期投资比较。"
                f"一种做法是先比较覆盖多个市场和行业的低成本宽基基金，再决定是否分批投入。</p>")
        if periods == 1:
            st.caption("这笔示例本金可作一次投入。实际交易受产品最低金额及费用限制。")
        else:
            st.html(f"<p>用现有本金演示分 {periods} 期投入：前 {periods-1} 期各 "
                    f"{plans.money(base)}，最后一期 {plans.money(base+remainder)}。"
                    "尚未投入的本金暂留现金。</p>")
        st.caption("分散投资仍可能亏损。比较基金时也要看持仓集中度、费用、币种和最低交易额。")
        fall = inputs["fall"]
        loss = (equity * fall + 50) // 100
        st.html(f"<p>假设这部分已经全部投入并下跌 {fall}%，账面会减少 "
                f"<strong>{plans.money(loss)}</strong>。若这个金额会影响生活，可调低上方愿意承担波动的本金再确认。</p>")
        st.caption("这是自选跌幅的压力测试，不代表回报预测或最大损失。")
        st.link_button("了解分散投资与风险", PORTFOLIO_GUIDE)
    if plan["equity_excess"]:
        st.html(f"<p>你填写的风险金额超出扣除活钱后的余款 <strong>{plans.money(plan['equity_excess'])}</strong>，"
                "上面的试算已缩小到当前资金可覆盖的范围。</p>")


def _deposit_inputs(draft, book, months):
    max_term = min(36, months)
    with st.expander("调整定存试算条件（选填）", icon=":material/calculate:"):
        left, right = st.columns(2)
        term_key = f"finance-term-{book}-{max_term}"
        if term_key not in st.session_state:
            st.session_state[term_key] = min(draft.get("term", 12), max_term)
        term = left.number_input("这一期锁定多久（月）", min_value=1, max_value=max_term, key=term_key)
        rate_key = f"rate-{book}"
        if rate_key not in st.session_state:
            st.session_state[rate_key] = float(draft.get("rate", 2.0))
        rate = right.number_input("自设定存年利率（%）", min_value=0., max_value=30., step=.1, key=rate_key)
    return dict(term=term, rate=rate)


def _deposit_example(plan, inputs):
    term, rate = inputs["term"], inputs["rate"]
    with st.expander("如果这笔专款可以锁定，查看本期港元定存试算", icon=":material/calculate:"):
        result = plans.finance(plan["deposit"], term, rate)
        st.html(f"<p>若将 {plans.money(result['principal'])} 按年利率 {rate:g}% 存满 {term} 个月，"
                f"利息为 <strong>{plans.money(result['interest'])}</strong>，到期本息 "
                f"<strong>{plans.money(result['maturity'])}</strong>。</p>")
        st.caption("只试算这一期。实际起存额、提前支取费用与可选期限以银行条款为准。")
        st.link_button("了解储蓄户口和定期存款", BANK_GUIDE)


def _confirm(book, request, funds):
    """Compare active inputs and the ledger amounts used by this calculation."""
    key = f"finance-confirmed-{book}"
    ledger_amounts = (funds["free"], funds["debt_cash"] if request["purpose"] == "debt" else None)
    snapshot = (request, ledger_amounts)
    if key in st.session_state and st.session_state[key] != snapshot:
        st.session_state[key] = None
    if st.button("确认并生成理财方案", type="primary", icon=":material/pets:",
                 use_container_width=True, key=f"confirm-fin-{book}"):
        if request["purpose"] == "goal" and not request["target"]:
            st.warning("请填入到期想攒够的目标金额。")
            return
        if request["purpose"] != "goal" and not request["principal"]:
            st.warning("请填入本次想安排的金额。")
            return
        if request["purpose"] == "debt" and not request["debt_balance"]:
            st.warning("请填入这笔欠款的未还本金。")
            return
        st.session_state[key] = snapshot
    confirmed = st.session_state.get(key)
    if confirmed is not None:
        st.caption("已按确认的条件生成方案，结果在下方。")
        return confirmed[0]
    if key in st.session_state:
        st.caption("输入或账本额度已更改，请重新确认后查看方案。")
    else:
        st.caption("填好后点上方按钮，即可查看对应的资金安排。")


def _funding_inputs(purpose, principal, draft, book, funds):
    inputs = dict(purpose=purpose, principal=principal)
    if purpose == "cash":
        with st.expander("把周转金拆成账单和每日生活费", icon=":material/calendar_month:"):
            a, b = st.columns(2)
            inputs["bills"] = amount_input(a, "其中要整笔支付的账单（HKD）", f"finance-bills-{book}",
                                                draft.get("bills", 0), "例如这段时间到期的房租。此金额包含在本次周转需求内。")
            days = b.number_input("距离下次收入还有几天", min_value=1, max_value=365, value=draft.get("days"),
                                  placeholder="例如 14", key=f"finance-days-{book}")
            inputs["days"] = days
    if purpose in ("growth", "goal"):
        a, b = st.columns(2)
        horizon_key = f"months-{book}"
        if horizon_key not in st.session_state:
            st.session_state[horizon_key] = draft.get("months", 72 if purpose == "growth" else 12)
        inputs["months"] = a.number_input("多久以后要用这笔钱（月）", min_value=1, max_value=120, key=horizon_key)
        inputs["liquid_need"] = amount_input(b, "额外要留在手边的钱（HKD）", f"finance-liquid-{book}",
                                            draft.get("liquid_need", 0), "只填此次新增的周转需要，账本里已经预留的金额不用重复填写。")
    if purpose == "goal":
        a, b = st.columns(2)
        inputs["target"] = amount_input(a, "到期需要攒够多少（HKD）", f"finance-target-{book}",
                                        draft.get("target", 0),
                                        "填目标总额，例如六个月后要付的整笔学费。")
        inputs["monthly_saving"] = amount_input(b, "每月还能新增存款（HKD）", f"finance-monthly-{book}",
                                                draft.get("monthly_saving", 0), "填未来每月能另外存下的钱。")
        inputs["goal_name"] = st.text_input("给目标起个名字（选填）", value=draft.get("goal_name", ""),
                             max_chars=60, placeholder="例如 下学期的学费", key=f"finance-name-{book}")
    if purpose == "growth":
        risk_key = f"finance-risk-{book}"
        if risk_key not in st.session_state:
            st.session_state[risk_key] = draft.get("accept_loss", False)
        inputs["accept_loss"] = st.checkbox("这部分长期余钱可以承受本金亏损", key=risk_key)
        if (inputs["months"] > 60 and inputs["accept_loss"]
                and min(inputs["principal"], funds["free"]) > inputs["liquid_need"]):
            inputs["equity_request"] = amount_input(st, "愿意承担波动的金额（HKD）", f"finance-equity-{book}",
                                                    draft.get("equity_request", 0), "只从扣除机动用款后的已有本金中选择。")
            if inputs["equity_request"]:
                with st.expander("调整投资压力测试条件（选填）", icon=":material/show_chart:"):
                    key = f"finance-fall-{book}"
                    if key not in st.session_state:
                        st.session_state[key] = draft.get("fall", 20)
                    inputs["fall"] = st.slider("假设已投入部分下跌（%）", 0, 100, step=5, key=key)
    if purpose in ("goal", "growth"):
        inputs.update(_deposit_inputs(draft, book, inputs["months"]))
    return inputs


def _funding_answer(inputs, funds):
    purpose = inputs["purpose"]
    principal = inputs["principal"]
    allocation_fields = ("purpose", "principal", "months", "liquid_need", "target",
                         "monthly_saving", "accept_loss", "equity_request")
    allocation_inputs = {field: inputs[field] for field in allocation_fields if field in inputs}
    plan = plans.funding_plan(**allocation_inputs, available=funds["free"])
    with st.container(border=True, key="financeanswer"):
        if purpose == "cash":
            design.card_title("先把周转的钱留在手边", "wallet")
            a, b = st.columns(2)
            a.metric("今天可留作周转", plans.money(plan["liquid"]))
            b.metric("周转需求尚缺", plans.money(plan["liquidity_gap"]))
            if plan["unavailable"]:
                st.html(f"<p>这次需要 <strong>{plans.money(principal)}</strong>。先用能随时提取的钱覆盖必要开支，"
                        "可推迟的消费留到下一笔收入到账后，再核对缺口。</p>")
            else:
                st.write("这笔周转需求已经能覆盖。可把它放在日常可随取的储蓄账户，按缴租日和账单日分开留好。")
            if inputs["bills"] > plan["liquid"]:
                st.html(f"<p>仅这批到期账单就比可留作周转的现款多 "
                        f"<strong>{plans.money(inputs['bills'] - plan['liquid'])}</strong>，"
                        "先核对付款日和可延后的项目。</p>")
            elif inputs["days"]:
                daily = (plan["liquid"] - inputs["bills"]) // inputs["days"]
                st.html(f"<p>留出账单后，到下次收入前的 {inputs['days']} 天里，"
                        f"每天可安排约 <strong>{plans.money(daily)}</strong> 生活费。</p>")
        elif purpose == "goal":
            _goal_answer(plan, inputs, inputs["goal_name"])
        else:
            _growth_answer(plan, inputs)
        if purpose != "cash":
            _allocation([("随时可取", plan["liquid"], "#4d8273"),
                         ("目标专款" if purpose == "goal" else "稳健留存", plan["deposit"], "#d29d47"),
                         ("长期风险资金", plan["equity"], "#779bb7")], plan["usable"])
            if plan["unavailable"]:
                st.html(f"<p>拟安排金额中有 <strong>{plans.money(plan['unavailable'])}</strong> 超过本账本可用额，"
                        "只把现有资金计入分配。</p>")
            if plan["liquidity_gap"]:
                st.html(f"<p>这次额外的机动用款还缺 <strong>{plans.money(plan['liquidity_gap'])}</strong>。"
                        "先补到手边，再考虑锁定或投入资金。</p>")

    if plan["deposit"]:
        _deposit_example(plan, inputs)
    if purpose == "growth":
        st.caption(f"风险分支采用五年用款期限作为本地试算规则。[期限与风险承受能力]({RISK_GUIDE})")


def render(db, today, book, funds, entry_area):
    draft_key = f"finance-draft-{book}"
    if draft_key not in st.session_state:
        records = plans.saved(db, "finance")
        initial = dict(records[0][1]) if records else {}
        if "principal" in initial and "purpose" not in initial:
            initial.update(purpose="goal", target=initial["principal"])
        st.session_state[draft_key] = initial
    draft = st.session_state[draft_key]
    default_purpose = draft.get("purpose", "goal" if draft else "cash")
    labels = list(PURPOSES)
    mode_key = f"finance-purpose-{book}"
    if mode_key not in st.session_state:
        st.session_state[mode_key] = next((label for label in labels if PURPOSES[label] == default_purpose), "随时周转")
    with entry_area:
        design.card_title("这笔钱最要紧的用途是什么？", "wallet")
        label = st.radio("这次的资金需求", labels, horizontal=True, key=mode_key, label_visibility="collapsed")
        purpose = PURPOSES[label]
        principal = amount_input(st, "这次想安排多少钱（HKD）", f"capital-{book}",
                                 draft.get("principal", min(1000000, funds["free"])))
        if purpose == "debt":
            request = dict(purpose=purpose, principal=principal, **debt_plan.read_inputs(book, funds, draft))
        else:
            st.caption(f"当前可规划 {plans.money(funds['free'])}，已扣除账本里的待偿负债、应急金和专项预留。")
            request = _funding_inputs(purpose, principal, draft, book, funds)
        draft.update(request)
        confirmed = _confirm(book, request, funds)
    if confirmed is None:
        return
    if confirmed["purpose"] == "debt":
        debt_plan.answer(confirmed, funds)
    else:
        _funding_answer(confirmed, funds)
    if st.button("保存这组试算", icon=":material/bookmark:", key=f"save-fin-{book}"):
        try:
            plans.store(db, "finance", "我的理财试算", confirmed, today)
        except sqlite3.Error:
            st.error("暂时无法写入此账本。你的试算仍在本页，可以重试。")
        else:
            st.success("已保存确认的条件。下次打开后，点击确认即可按当时的资金重新试算。", icon=":material/pets:")
