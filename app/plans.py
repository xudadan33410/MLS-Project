"""Savings scenarios, day trips and saved itineraries for the pocket journal."""
from datetime import time
from html import escape

import streamlit as st

from app import design
from mls import plans
from mls.ledger import cents


def _funds(db, book, funds, *, outing=True):
    with st.container(border=True):
        design.card_title("这次可以动用多少钱？", "wallet")
        a, b, c = st.columns(3)
        a.metric("可规划储蓄", plans.money(funds["free"]), help="总存款扣除负债、应急金与专项预留后的金额。")
        if outing:
            b.metric("本月预算结余", plans.money(funds["monthly"]), help="本月消费预算扣除已记支出后的余额。")
            c.metric("出游可用额度", plans.money(funds["outing"]), help="取可规划储蓄与本月预算结余中较小的一项。")
        else:
            b.metric("账本应急金", plans.money(funds["reserve"]))
            c.metric("其他专项预留", plans.money(funds["goal"]))
        with st.expander("调整预留资金", icon=":material/tune:"):
            with st.form(f"reserves-{book}", enter_to_submit=False):
                cols = st.columns(3)
                fields = [("debt", "待偿负债（HK$）"), ("reserve", "应急金（HK$）"), ("goal", "其他用途预留（HK$）")]
                values = [
                    col.number_input(label, min_value=0., value=funds[key] / 100, step=100.,
                                     key=f"{book}-protect-{key}")
                    for col, (key, label) in zip(cols, fields)
                ]
                if st.form_submit_button("确认更新预留金额"):
                    plans.save_limits(db, *(cents(v) for v in values))
                    st.rerun()


def _present(guide, identity):
    design.card_title(f"{guide['area']} · 行程手帐", "trail")
    st.caption(f"{guide['people']} 人同行　·　{guide['hours']} 小时　·　{guide['start']} 出发　·　{guide['pace']}")
    if not guide["curated"]:
        st.info("这条路线按你填写的街区编排。可以点每一站的地图，在出发前选定餐厅和场馆。")

    route, budget = st.columns([1.35, 1])
    with route.container(border=True):
        design.card_title("沿途各站", "flag")
        stops = []
        for stage in guide["stages"]:
            # All route text may contain user-supplied places or food names.
            stops.append(
                f'<li><span class="trail-time">{escape(stage["time"])} · {escape(stage["kind"])}</span>'
                f'<strong>{escape(stage["title"])}</strong><p>{escape(stage["body"])}</p>'
                f'<a href="{escape(stage["url"], quote=True)}" target="_blank" rel="noopener noreferrer" '
                f'aria-label="查看{escape(stage["title"], quote=True)}的地图">查看地图 ↗</a></li>'
            )
        st.html('<ol class="trail-stops">' + "".join(stops) + "</ol>")
    with budget.container(border=True):
        design.card_title("全组预算单", "ticket")
        st.metric("目的地内消费上限", plans.money(guide["budget"]))
        st.caption(f"每人平均 {plans.money(round(guide['budget'] / guide['people']))}，含当地交通。")
        rows = []
        for name, value in guide["budgets"].items():
            rows.append(
                f'<div><dt>{escape(name)}</dt><dd>{plans.money(value)}</dd>'
                f'<dd class="budget-bar"><progress value="{value}" max="{guide["budget"]}" '
                f'aria-label="{escape(name)}占总预算的比例"></progress></dd></div>'
            )
        st.html('<dl class="trip-budget">' + "".join(rows) + "</dl>")
        st.caption("金额为全组消费上限，跨城往返与住宿另计。")
        if guide.get("dining_history"):
            st.caption(plans.dining_note(guide["dining_history"]))
        design.card_title("雨天备选与行前资料", "notebook")
        st.html(f'<p>{escape(guide["rain"])}</p>')
        st.caption("出发前核对天气、开放日、菜单与返程班次。海外消费按实际汇率换算。")
        for ref in (guide["source"], guide.get("venue")):
            if ref:
                st.link_button(ref[0], ref[1])
    st.download_button("导出这份攻略", plans.export_guide(guide), file_name="outing-guide.md",
                       mime="text/markdown", key="guide-export-" + identity, icon=":material/download:")


def _outing(db, today, book, funds, entry_area):
    draft_key = f"outing-draft-{book}"
    confirmed_key = f"outing-confirmed-{book}"

    def field(name):
        return f"outing-{book}-{name}"

    if draft_key not in st.session_state:
        st.session_state[draft_key] = dict(
            place="", food="", budget=min(400., funds["outing"] / 100) if funds["outing"] else 300.,
            people=2, hours=6, pace="美食优先", start=time(10), landmark="", use_dining=False,
        )
    draft = st.session_state[draft_key]
    for name, value in draft.items():
        if field(name) not in st.session_state:
            st.session_state[field(name)] = value

    def fill_draft(values):
        st.session_state[draft_key].update(values)
        for name, value in values.items():
            st.session_state[field(name)] = value
        st.session_state.pop(confirmed_key, None)

    def load_saved(item):
        fill_draft(dict(place=item["request"], food=item["food"], budget=item["budget"] / 100,
                        people=item["people"], hours=item["hours"], pace=item["pace"],
                        start=time.fromisoformat(item["start"]), landmark=item["landmark"],
                        use_dining=bool(item.get("dining_history"))))

    with entry_area:
        design.card_title("今天去哪里，想吃点什么？", "compass")
        left, right = st.columns(2)
        place = left.text_input("目的地或街区", placeholder="例如 深水埗、浅草、台北", max_chars=100, key=field("place"))
        food = right.text_input("想吃什么？", placeholder="例如 菠萝包、拉面、素食点心", max_chars=90, key=field("food"))
        a, b, c = st.columns(3)
        budget = a.number_input("全组预算（HK$）", min_value=0., step=10., key=field("budget"))
        people = b.number_input("同行人数", min_value=1, max_value=20, key=field("people"))
        hours = c.selectbox("游玩时长", [3, 6, 9], format_func=lambda x: f"{x} 小时", key=field("hours"))
        use_dining = st.checkbox("参考我的餐饮小票", key=field("use_dining"),
                                 help="按本账本近 30 天的餐饮金额调整餐费与游览费。先预留交通费和应急金。")
        dining_history = plans.recent_dining(db, today) if use_dining else None
        if dining_history:
            st.caption(plans.dining_note(dining_history))
        with st.expander("调整出发时间、游玩重点与集合点", icon=":material/tune:"):
            a, b = st.columns(2)
            pace = a.selectbox("今天的重点", ["美食优先", "街区漫游", "文化体验"], key=field("pace"))
            start = b.time_input("出发时间", value=time(10), key=field("start"))
            landmark = st.text_input("自定义目的地的集合点", placeholder="例如 当地火车站或酒店旁的广场",
                                     max_chars=100, key=field("landmark"))
            st.caption("已收录中环、尖沙咀、深水埗、深圳南头古城、澳门历史城区、东京浅草、大阪道顿堀、"
                       "台北大稻埕、首尔仁寺洞。其他地点可生成自定义路线。")

        draft = dict(place=place, food=food, budget=budget, people=people, hours=hours,
                     pace=pace, start=start, landmark=landmark, use_dining=use_dining)
        st.session_state[draft_key] = draft
        confirmed = st.session_state.get(confirmed_key)
        if confirmed and (draft != confirmed["inputs"] or funds["outing"] != confirmed["allowance"]
                          or dining_history != confirmed["guide"].get("dining_history")):
            st.session_state.pop(confirmed_key)
            confirmed = None
            st.caption("行程输入或预算依据已更新，请重新确认。")
        if not place.strip():
            st.caption("只填想吃的菜也可以，行程会从香港深水埗出发。")
        if st.button("确认并生成出游攻略", type="primary", icon=":material/pets:",
                     key=field("confirm"), use_container_width=True):
            if not place.strip() and not food.strip():
                st.warning("先填一个想去的地方，或一道想吃的菜。")
            elif start is None:
                st.warning("请选择出发时间。")
            else:
                try:
                    guide = plans.make_guide(place.strip() or "香港深水埗", food, cents(budget or 0),
                                             people, hours, start, pace, landmark, dining_history=dining_history)
                except ValueError as exc:
                    st.warning(str(exc))
                else:
                    confirmed = dict(inputs=draft.copy(), allowance=funds["outing"], guide=guide)
                    st.session_state[confirmed_key] = confirmed
                    st.success(f"已按确认的需求生成 {len(guide['stages'])} 站行程。向下查看路线和预算。", icon=":material/pets:")

    if confirmed:
        guide = confirmed["guide"]
        excess = guide["budget"] - funds["outing"]
        if excess > 0:
            st.info(f"这份行程比本次可用额度多 {plans.money(excess)}，仍可收藏为心愿。")
            if funds["outing"] > 0:
                st.button("将可用额度填入预算", on_click=fill_draft, key=f"cap-{book}",
                          args=({"budget": funds["outing"] / 100},))
        else:
            st.success(f"预算在可用额度内，按计划出行后还余 {plans.money(-excess)}。", icon=":material/pets:")
        _present(guide, book + "-active")
        name = f"{guide['area']} · {guide['food']} · {guide['people']}人{guide['hours']}小时"
        if st.button("收藏 / 更新这份攻略", icon=":material/bookmark:", key="bookmark-" + book):
            plans.store(db, "outing", name, guide, today)
            st.success("已存入这本账本的攻略收藏。", icon=":material/pets:")
    else:
        with st.container(border=True):
            design.card_title("从一条示例路线开始", "paw")
            st.caption("点一个街区填入上方，调整预算和人数后确认生成。")
            a, b = st.columns(2)
            a.button("深水埗吃点心", icon=":material/restaurant:", key=f"outing-dimsum-{book}",
                     on_click=fill_draft, args=({"place": "深水埗", "food": "点心", "pace": "美食优先", "landmark": ""},))
            b.button("沿浅草寺散步", icon=":material/directions_walk:", key=f"outing-walk-{book}",
                     on_click=fill_draft, args=({"place": "浅草", "food": "天妇罗", "pace": "街区漫游", "landmark": ""},))
    _funds(db, book, funds)
    library = plans.saved(db, "outing")
    if library:
        with st.expander(f"攻略收藏 · {len(library)} 份", icon=":material/collections_bookmark:"):
            options = {name: (payload, day) for name, payload, day in library}
            name = st.selectbox("选择攻略", list(options), key="library-" + book)
            item, day = options[name]
            st.caption("收藏于 " + day)
            st.button("载入上方表单继续修改", icon=":material/edit_note:", on_click=load_saved,
                      args=(item,), key=f"load-{book}-{name}")
            _present(item, book + "-stored")
            if st.checkbox("准备移除这份收藏", key=f"remove-{book}-{name}") and st.button("确认移除收藏", key=f"delete-{book}-{name}"):
                plans.discard(db, "outing", name)
                st.rerun()


def render(db, today, book, total_cents, *, entry_area=None):
    funds = plans.limits(db, today, total_cents)
    if entry_area is None:
        entry_area = st.container()
    choice = entry_area.radio("选择用钱计划", ["吃喝玩乐", "理财试算"], horizontal=True, key=f"plan-mode-{book}")
    if choice == "吃喝玩乐":
        _outing(db, today, book, funds, entry_area)
    else:
        from app import finance
        finance.render(db, today, book, funds, entry_area)
        _funds(db, book, funds, outing=False)
