"""Trial repayment of one selected debt using the current local ledger."""
import streamlit as st

from app import design
from mls import plans
from mls.ledger import cents


DEBT_GUIDE = (
    "https://www.ifec.org.hk/web/tc/moneyessentials/debts-and-borrowing/"
    "manage-exist-debt/Get-out-of-debt.page"
)


def read_inputs(book, funds, prior):
    left, right = st.columns(2)
    balance_key, rate_key = f"debt-balance-{book}", f"debt-rate-{book}"
    if balance_key not in st.session_state and prior.get("debt_balance") is not None:
        st.session_state[balance_key] = prior["debt_balance"] / 100
    if rate_key not in st.session_state and prior.get("debt_rate") is not None:
        st.session_state[rate_key] = float(prior["debt_rate"])
    balance = left.number_input(
        "这笔欠款还剩多少（HKD）", min_value=0., value=None, step=100., format="%.2f",
        placeholder="填写当前未还本金", key=balance_key,
    )
    rate = right.number_input(
        "这笔欠款的年利率（%）", min_value=0., max_value=100., value=None, step=.1,
        format="%.2f", placeholder="可稍后填写", key=rate_key,
        help="按借款合约或月结单填写年利率，用于估算少付的利息。",
    )

    balance_cents = cents(balance or 0)
    cap = min(balance_cents, funds["debt_cash"])
    reserve_key = f"debt-earmarked-{book}"
    current = st.session_state.get(reserve_key, prior.get("debt_earmarked", 0) / 100)
    if reserve_key not in st.session_state or current > cap / 100:
        st.session_state[reserve_key] = min(current, cap / 100)
    reserved = st.number_input(
        "已为这笔欠款预留的现款（HKD）", min_value=0., max_value=cap / 100,
        step=100., format="%.2f", disabled=cap == 0, key=reserve_key,
        help="只填写账本「待偿负债」预留中专门给这一笔的金额。其余欠款的预留继续保留。",
    )
    earmarked = min(cents(reserved or 0), cap)
    st.html(f"<small>账本自由资金 {plans.money(funds['free'])}，本笔可填的专用预留上限 "
            f"{plans.money(cap)}。</small>")
    return dict(debt_balance=balance_cents if balance is not None else None,
                debt_rate=rate, debt_earmarked=earmarked)


def answer(inputs, funds):
    rate = inputs["debt_rate"]
    result = plans.repayment_plan(principal=inputs["principal"], balance=inputs["debt_balance"],
                                  available=funds["free"] + inputs["debt_earmarked"],
                                  annual_percent=rate or 0.)
    with st.container(border=True):
        design.card_title("这笔欠款能先还多少？", "wallet")
        paid, remaining, interest = st.columns(3)
        paid.metric("本次可还本金", plans.money(result["paid"]))
        remaining.metric("试算后剩余欠款", plans.money(result["remaining"]))
        interest.metric("一个月估计少付利息",
                        "待填利率" if rate is None else plans.money(result["interest_saved"]))
        if result["cash_gap"]:
            st.info(f"照计划偿还这笔欠款，还需要 {plans.money(result['cash_gap'])} 现款。")
        if result["unneeded"]:
            st.caption(f"计划金额中有 {plans.money(result['unneeded'])} 超出本笔欠款，无须用于偿还这笔。")
        if result["paid"] and not result["remaining"]:
            st.write("现有资金能够覆盖这笔欠款。可先向贷款方核对结清金额、日期及提前还款费用。")
        elif result["paid"] and rate:
            st.write("若还有其他欠款，先保留各笔到期应付款，再比较实际年利率和提前还款费用，决定额外本金优先还哪一笔。")
        elif result["remaining"] and rate == 0:
            st.write("按填入的零利率，提前偿还可降低欠款余额。若另有计息欠款，可比较哪一笔先还更能省息。")
        if rate is None:
            st.caption("填入年利率后，这里会估算还款带来的利息变化。")
        else:
            st.caption("以本次可还本金 × 年利率 ÷ 12 粗估下一个月的利息差。"
                       "结果未计提前清偿费用，实际利息按贷款合约计算。")
        st.link_button("投委会 · 怎样安排还债次序", DEBT_GUIDE)
