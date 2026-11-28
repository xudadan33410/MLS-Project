"""Local, rule-based savings scenarios and day trips. Currency is HKD cents."""
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlencode

BANK = "https://www.hsbc.com.hk/help/faq/accounts/"
INDEX = "https://www.invesco.com/qqq-etf/en/about.html"


def money(cents):
    return f"HK$ {cents / 100:,.2f}"


def limits(db_path, today, savings):
    with closing(sqlite3.connect(db_path)) as db:
        budget, debt, reserve, goal = db.execute(
            "SELECT budget, debt, reserve, goal FROM plan WHERE id=1").fetchone()
        spent, = db.execute("""SELECT COALESCE(SUM(cents),0) FROM transactions
                              WHERE kind='支出' AND day >= ? AND day <= ?""",
                            (today.replace(day=1).isoformat(), today.isoformat())).fetchone()
    after_reserves = max(0, savings - reserve - goal)
    debt_cash = min(debt, after_reserves)
    free = after_reserves - debt_cash
    monthly = max(0, budget-spent)
    return dict(debt=debt, reserve=reserve, goal=goal, free=free, debt_cash=debt_cash,
                monthly=monthly, outing=min(free, monthly))


def save_limits(db_path, debt, reserve, goal):
    if any(value < 0 for value in (debt,reserve,goal)):
        raise ValueError("预留金额必须大于或等于零。")
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("UPDATE plan SET debt=?, reserve=?, goal=? WHERE id=1", (debt, reserve, goal))


def finance(principal, months, annual_percent):
    if principal <= 0 or not 1 <= months <= 36 or not 0 <= annual_percent <= 30:
        raise ValueError("请填写正数本金、1–36 个月及有效的示例年利率。")
    interest = (Decimal(principal)*Decimal(str(annual_percent))*months/1200).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP)
    monthly, remainder = divmod(principal, months)
    return dict(principal=principal, months=months, rate=annual_percent, interest=int(interest),
                maturity=principal+int(interest), monthly=monthly, last=monthly+remainder)


def funding_plan(*, purpose, principal, available, months=12, liquid_need=0, target=0,
                 monthly_saving=0, accept_loss=False, equity_request=0):
    """Allocate existing principal in HKD cents; monthly savings are future contributions.

    available already excludes debt and earmarked reserves. liquid_need is the
    additional spending money the user wants to retain from this particular plan.
    """
    if purpose not in ("cash", "goal", "growth"):
        raise ValueError("请选择周转、限期储蓄或长期积累。")
    amounts = (principal, available, liquid_need, target, monthly_saving, equity_request)
    if any(type(n) is not int or n < 0 for n in amounts):
        raise ValueError("金额必须是非负的整数港分。")
    if type(months) is not int or not 1 <= months <= 120:
        raise ValueError("用钱期限须为 1–120 个整月。")
    if type(accept_loss) is not bool:
        raise ValueError("请确认是否能接受本金亏损。")

    usable = min(principal, available)
    unavailable = principal - usable
    remaining = max(0, usable - liquid_need)
    equity_eligible = purpose == "growth" and months > 60 and accept_loss and remaining > 0
    equity = min(equity_request, remaining) if equity_eligible else 0
    deposit = 0
    target_gap = 0
    if purpose == "goal":
        deposit = min(remaining, target)
        target_gap = target - deposit
    elif purpose == "growth":
        deposit = remaining - equity

    return dict(
        usable=usable, unavailable=unavailable,
        liquid=usable - deposit - equity, deposit=deposit, equity=equity,
        liquidity_gap=unavailable if purpose == "cash" else max(0, liquid_need - usable),
        target_gap=target_gap, monthly_required=(target_gap + months - 1) // months,
        projected_gap=max(0, target_gap - monthly_saving * months),
        equity_eligible=equity_eligible,
        equity_excess=equity_request - equity if equity_eligible else 0,
    )


def repayment_plan(*, principal, available, balance, annual_percent):
    """Estimate one month of simple interest avoided by reducing today's balance."""
    if any(type(n) is not int or n < 0 for n in (principal, available, balance)):
        raise ValueError("还款金额、可用资金和欠款必须是非负的整数港分。")
    if type(annual_percent) not in (int, float, Decimal):
        raise ValueError("请填写 0–100% 之间的年利率。")
    rate = Decimal(str(annual_percent))
    if not rate.is_finite() or not 0 <= rate <= 100:
        raise ValueError("请填写 0–100% 之间的年利率。")

    requested = min(principal, balance)
    paid = min(requested, available)
    numerator, denominator = rate.as_integer_ratio()
    # Annual percentage to monthly interest, rounded half up to one cent.
    denominator *= 1200
    saved = (paid * numerator + denominator // 2) // denominator
    return dict(paid=paid, remaining=balance - paid, interest_saved=saved,
                cash_gap=requested - paid, unneeded=principal - requested)


@dataclass(frozen=True)
class Route:
    name: str
    aliases: tuple
    stops: tuple
    food: str
    transport: str
    rain: str
    source: str
    url: str


ROUTES = (
    Route("香港 · 深水埗", ("深水埗","深水埗站","sham shui po"),
          ("鸭寮街","福荣街玩具街","基隆街","福华街"), "猪扒面",
          "港铁深水埗站集合，先逛鸭寮街，再步行到福荣街。返程沿桂林街回到地铁站。",
          "把露天市集换成福华街的黄金电脑商场，吃饭和返程留在深水埗站附近。",
          "香港旅发局 · 深水埗","https://www.discoverhongkong.com/eng/neighbourhoods/sham-shui-po.html"),
    Route("香港 · 中环", ("中环","中環","central","上环","上環"),
          ("中环街市","荷李活道","大馆","元创方 PMQ"), "港式点心",
          "在港铁中环站会合，步行到中环街市。利用中环至半山自动扶手电梯一带连接荷李活道。",
          "缩短室外步行，在中环街市内休息，再看大馆当天开放的室内展览。",
          "香港旅发局 · 旧城中环","https://www.discoverhongkong.com/eng/neighbourhoods/old-town-central.html"),
    Route("香港 · 尖沙咀", ("尖沙咀","维港","維港","九龙","九龍","tsim sha tsui","香港","hong kong"),
          ("尖沙咀天星码头","星光大道","尖沙咀海滨长廊","文化中心外广场"), "云吞面",
          "港铁尖沙咀站出发沿弥敦道往海旁步行；港岛出发可查中环至尖沙咀的天星小轮班次。",
          "把露天长廊换成尖沙咀站附近的室内商场，等雨势减弱再去海边。",
          "香港旅发局 · 星光大道","https://www.discoverhongkong.com/eng/place-to-go/attractions/avenue-of-stars.html"),
    Route("深圳 · 南头古城", ("深圳","南头","南頭","shenzhen"),
          ("南头古城南门","中山南街","南头古城博物馆","中山东街"), "粤式点心",
          "搭深圳地铁 12 号线到南头古城站或中山公园站，在古城南门集合，以步行为主。",
          "可以改逛古城博物馆，并在南门一带找室内茶座，行前核对开馆安排。",
          "深圳市政府 · 南头古城","https://www.sz.gov.cn/en_szgov/travel/cultural/content/post_1352096.html"),
    Route("澳门 · 历史城区", ("澳门","澳門","macau","macao"),
          ("议事亭前地","玫瑰圣母堂","大三巴牌坊","大炮台"), "葡式蛋挞",
          "先到议事亭前地集合，经玫瑰圣母堂步行往大三巴；跨境船票或车费另列。",
          "雨天缩短大炮台露天步行，到议事亭前地周边拱廊休息，浏览当天开放的室内展馆。",
          "澳门旅游局 · 历史城区步行图","https://content.macaotourism.gov.mo/uploads/mgto_brochures/afa34bd4c75438dedf06952dc0140e5730e6fce0.pdf"),
    Route("东京 · 浅草", ("东京","東京","浅草","淺草","tokyo","asakusa"),
          ("雷门","仲见世商店街","浅草寺","隅田公园"), "天妇罗",
          "抵达浅草站后步行到雷门，沿仲见世通往浅草寺。返程由浅草站乘车。",
          "缩短河边一段，优先在浅草站周边室内餐厅或商场休整。",
          "日本国家旅游局 · 浅草","https://www.japan.travel/en/spot/ma_36/"),
    Route("大阪 · 道顿堀", ("大阪","道顿堀","道頓堀","osaka","dotonbori"),
          ("难波站","道顿堀运河","戎桥","心斋桥筋商店街"), "大阪烧",
          "乘地铁至难波站，步行至道顿堀。沿商店街向心斋桥方向游览，再从就近车站返程。",
          "下雨时沿心斋桥筋有盖商店街逛，从商店街附近安排餐饮。",
          "日本国家旅游局 · 道顿堀与心斋桥","https://www.japan.travel/en/destinations/kansai/osaka/dotonbori-and-shinsaibashi/"),
    Route("台北 · 大稻埕", ("台北","臺北","大稻埕","taipei"),
          ("永乐广场","迪化街","永乐市场","大稻埕码头"), "台式小吃",
          "先在永乐广场集合，沿迪化街慢行。码头段结束后在地图确认最近的公交返程站。",
          "将码头散步换成永乐市场室内行程，出发前确认当天营业情况。",
          "台北旅游网 · 大稻埕","https://www.travel.taipei/immersive/en/a-0-2/"),
    Route("首尔 · 仁寺洞", ("首尔","首爾","仁寺洞","seoul","insadong"),
          ("仁寺洞文化街","Ssamzigil 手作商场","仁寺洞传统茶馆街区","仁寺洞画廊街区"), "韩式定食",
          "从安国站步行到仁寺洞文化街，沿主街走到 Ssamzigil，再原路返程。",
          "优先逛画廊与茶馆，Ssamzigil 内的手工体验先查开放与预约要求。",
          "韩国旅游发展局 · 仁寺洞","https://english.visitkorea.or.kr/svc/whereToGo/locIntrdn/rgnContentsView.do?menuSn=351&vcontsId=186687"),
)


def select_route(place):
    text = place.strip().casefold()
    # Only infer a default neighbourhood for a city-only request. An explicit
    # request for Mong Kok should not quietly become a Tsim Sha Tsui trip.
    city_names = {"香港","九龙","九龍","hong kong","东京","東京","tokyo","大阪","osaka",
                  "台北","臺北","taipei","首尔","首爾","seoul","深圳","shenzhen",
                  "澳门","澳門","macao","macau"}
    for route in ROUTES:
        if any(text == alias or (alias not in city_names and not alias.isascii() and alias in text)
               for alias in route.aliases):
            return route
    return None


def map_url(query):
    return "https://www.google.com/maps/search/?" + urlencode({"api":1,"query":query})


def recent_dining(db_path, today):
    """Summarise confirmed expenses from this book, including installations with old receipts."""
    first_day = today - timedelta(days=29)
    with closing(sqlite3.connect(db_path)) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(transactions)")}
        federated = "suggestion_source='federated'" if "suggestion_source" in columns else "0"
        rows = db.execute(
            f"""SELECT cents, {federated} FROM transactions
                WHERE kind='支出' AND category='餐饮' AND day BETWEEN ? AND ?
                ORDER BY cents""", (first_day.isoformat(), today.isoformat())
        ).fetchall()
    count = len(rows)
    median_cents = (rows[(count - 1) // 2][0] + rows[count // 2][0] + 1) // 2 if count else None
    return dict(count=count, federated=sum(bool(r[1]) for r in rows), median_cents=median_cents,
                through=today.isoformat())


def dining_note(history):
    if not history["count"]:
        return "这个账本近 30 天还没有已确认的餐饮小票，本次按游玩重点分配餐费。"
    return (f"截至 {history['through']}，本账本近 30 天有 {history['count']} 张已确认的餐饮小票，"
            f"其中 {history['federated']} 张由联邦模型提出分类建议。"
            f"每笔中位数为 {money(history['median_cents'])}。全组餐费按每人一笔估算，"
            "最高为预留交通费和应急金后的余额。目的地实价请以菜单为准。")


def make_guide(place, craving, budget, people, hours, start, pace, landmark="", *, dining_history=None):
    place = place.strip()
    craving = craving.strip()
    if not place or budget <= 0 or not 1 <= people <= 20 or hours not in (3, 6, 9):
        raise ValueError("请填写目的地、正数预算、1–20 位同行人数和行程时长。")
    route = select_route(place)
    landmark = landmark.strip()
    if route:
        area = route.name
        stops = route.stops
        transport, rain = route.transport, route.rain
        source = [route.source,route.url]
    else:
        area = place
        stops = (landmark or f"{place}集合点", f"{place}步行街区", f"{place}室内展馆", f"{place}休息区")
        transport = f"以{stops[0]}为起点，先打开各站地图，选择同一街区内的地点，核对步行距离和返程公共交通末班时间。"
        rain = f"在{stops[0]}周边选择室内展馆或有盖商场，将户外散步改为室内逛展与咖啡休息。"
        source = None
    meal = craving or (route.food if route else "当地特色菜")
    venue = None
    if route and route.name in ("香港 · 中环","香港 · 深水埗") and any(word in meal for word in ("点心","點心","虾饺","早茶","肠粉","烧卖")):
        venue = ["添好运 · 官方菜单","https://www.timhowan.com.hk/zh/我們的菜單/"]
    if route and route.name=="香港 · 中环" and any(word in meal for word in ("蛋挞","蛋撻","甜品","糕点")):
        venue = ["泰昌饼家 · 中环摆花街分店","https://www.taicheongbakery.com.hk/tc/brands/tai_cheong/index_p_2.html"]
    food_share = {"美食优先":55,"街区漫游":42,"文化体验":35}[pace]
    travel_share, reserve_share = 20,10
    budgets = {"往返与市内交通":budget*travel_share//100,"餐食与饮品":budget*food_share//100,
               "应急预留":budget*reserve_share//100}
    if dining_history and dining_history["count"]:
        remaining = budget - budgets["往返与市内交通"] - budgets["应急预留"]
        budgets["餐食与饮品"] = min(dining_history["median_cents"] * people, remaining)
    budgets["游览与体验"] = budget-sum(budgets.values())
    main_meal = budgets["餐食与饮品"] * (65 if hours>3 else 85)//100
    start_min = start.hour*60 + start.minute
    midday = "先看菜单和分量，按同行人数点餐；饮品或甜点留在下一站。"
    stop_data = [
        (25,"集合与交通",stops[0],transport,stops[0]),
        (55,"街区散步" if pace!="文化体验" else "建筑与历史",stops[1],
         f"从{stops[0]}步行到{stops[1]}。"+{"美食优先":"途中留意餐牌与排队情况。","街区漫游":"沿途挑两处喜欢的街景拍照。","文化体验":"留意街区导览牌，记录一处建筑或工艺细节。"}[pace],stops[1]),
        (60,"今日主餐",meal,f"在{stops[1]}周边找「{meal}」，全桌主餐额度 {money(main_meal)}。{midday}",f"{stops[1]} {meal}"),
    ]
    if hours>=6:
        stop_data.extend([
            (65,"午后探索",stops[2],f"从用餐点步行前往{stops[2]}，先确认开放情况。若门票超出体验额度，可改为周边街区散步。",stops[2]),
            (45,"补给时间","茶歇与小食",f"在{stops[2]}周边坐下休息。把余下餐饮额度 {money(budgets['餐食与饮品']-main_meal)} 留给全桌的茶歇或晚餐。",f"{stops[2]} 咖啡 茶"),
        ])
    if hours==9:
        stop_data.extend([
            (85,"慢逛一站",stops[3],f"把{stops[3]}作为最后一个游览点，逛到喜欢的地方可以多停一会儿。",stops[3]),
            (65,"晚餐与休息",meal,f"就近选择简餐或分享{meal}，按餐饮余款点菜，提前查回程时间。",f"{stops[3]} {meal}"),
        ])
    stop_data.append((40,"返回","留足返程时间","查看返程路线，结算交通与餐食，未用的应急预留继续留在存款中。",stops[0]))
    # Scale every stop to the requested duration, assigning rounding remainder to the return leg.
    base = sum(s[0] for s in stop_data)
    now = start_min
    stages = []
    def clock(minute):
        return ("次日 " if minute>=1440 else "") + f"{minute%1440//60:02d}:{minute%60:02d}"
    for i,(duration,kind,title,body,query) in enumerate(stop_data):
        end = start_min+hours*60 if i==len(stop_data)-1 else now+duration*hours*60//base
        stages.append(dict(time=f"{clock(now)}–{clock(end)}",kind=kind,title=title,body=body,
                           url=map_url(f"{area} {query}")))
        now=end
    return dict(area=area, request=place, food=meal, venue=venue, curated=bool(route), people=people, hours=hours,
                budget=budget, budgets=budgets, stages=stages, transport=transport, rain=rain, source=source,
                pace=pace, start=start.strftime("%H:%M"), landmark=landmark, dining_history=dining_history)


def export_guide(g):
    lines=[f"# {g['area']} · {g['food']}手帐", "",
           f"{g['people']} 人 · {g['hours']} 小时 · {g['pace']} · 总额 {money(g['budget'])}",
           "预算为全组目的地内消费上限（港币），跨城往返与住宿另计。","", "## 行程"]
    for s in g["stages"]:
        lines.extend([f"- {s['time']}　{s['title']} · {s['body']}",f"  地图 {s['url']}"])
    lines.extend(["","## 全组预算"]+[f"- {k}　{money(v)}" for k,v in g["budgets"].items()])
    if g.get("dining_history"):
        lines.append(dining_note(g["dining_history"]))
    lines.extend(["",f"交通　{g['transport']}", f"雨天备选　{g['rain']}",
                  "行前核对餐厅菜单、场馆开放和天气，海外消费以当天汇率折算。"])
    if g["source"]:
        lines.append("街区资料　"+"　".join(g["source"]))
    else:
        lines.append("自定义路线中的场所类型需在地图中落实具体地址。")
    if g.get("venue"):
        lines.append("餐饮候选　"+"　".join(g["venue"]))
    return "\n".join(lines)


def _init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS wishbook (
        id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
        payload TEXT NOT NULL, saved_on TEXT NOT NULL,
        UNIQUE(kind, name))""")


def store(db_path, kind, name, payload, today):
    with closing(sqlite3.connect(db_path)) as db, db:
        _init(db)
        db.execute("""INSERT INTO wishbook(kind,name,payload,saved_on) VALUES (?,?,?,?)
                     ON CONFLICT(kind,name) DO UPDATE SET payload=excluded.payload, saved_on=excluded.saved_on""",
                   (kind,name,json.dumps(payload,ensure_ascii=False),today.isoformat()))


def saved(db_path,kind):
    with closing(sqlite3.connect(db_path)) as db, db:
        _init(db)
        return [(name,json.loads(s),d) for name,s,d in db.execute(
            "SELECT name,payload,saved_on FROM wishbook WHERE kind=? ORDER BY saved_on DESC,id DESC",(kind,))]


def discard(db_path,kind,name):
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("DELETE FROM wishbook WHERE kind=? AND name=?",(kind,name))
