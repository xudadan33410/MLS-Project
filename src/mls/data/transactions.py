"""Reproducible public synthetic records; no ledger input in the training path."""
import random
from dataclasses import dataclass

import numpy as np

# The final merchant of each category appears only in the unseen-merchant test.
CATALOG = {
    "餐饮": ("cafe noodle lunch dinner takeaway", "JadeBowl MintCafe RiceRoom PepperHouse"),
    "交通": ("train bus fare taxi ride", "HarborRail SwiftCab CityBus LoopTransit"),
    "购物": ("apparel shoes clothing retail order", "ThreadLane LoomShop OakWear SilkStreet"),
    "食品杂货": ("grocery produce market fruit basket", "FreshGate GreenCart PineMarket FieldFoods"),
    "娱乐": ("movie cinema ticket concert show", "MoonCinema StageDoor BlueHall StarScreen"),
    "住房": ("rent lease apartment housing room", "HillHomes BrickHouse BayLease PalmHomes"),
    "水电": ("utility electric water gas meter", "SparkGrid RiverWater GasLine TerraPower"),
    "健康": ("clinic pharmacy dental medical visit", "WellCare RoseClinic ClearDent MapleHealth"),
    "教育": ("tuition class course textbook lessons", "LearnHub AtlasSchool BrightClass NorthBooks"),
    "旅行": ("hotel flight resort airfare booking", "SkyWing SeaHotel PalmResort CloudStay"),
}
LABELS = tuple(CATALOG)
# Aliases occupy matching positions in each language. Reserve both aliases
# of the last merchant in each category for unseen-merchant evaluation.
CHINESE_CATALOG = {
    "餐饮": ("午餐 午饭 早餐 晚餐 晚饭 咖啡 奶茶 火锅 点心 點心 虾饺 外卖", "翠碗茶餐厅 薄荷咖啡馆 米香小厨 椒园食堂"),
    "交通": ("地铁 港铁 港鐵 地鐵 打车 的士 巴士 公交 车费 車費 渡轮 乘车", "港湾铁路 飞驰车行 城市巴士 环线客运"),
    "购物": ("衣服 鞋子 服装 购物 購物 衣物 外套 网购 衬衫 运动鞋", "锦巷服饰 丝织商店 橡木衣舍 绸街百货"),
    "食品杂货": ("买菜 买水果 生鲜 蔬菜 水果 牛奶 鸡蛋 杂货 雜貨 超市 買菜 大米", "鲜门超市 绿篮菜场 松果市场 田园杂货"),
    "娱乐": ("电影 電影 电影票 演唱会 演出 音乐会 桌游 游戏 游戏币 话剧", "月光影城 星幕剧场 蓝厅舞台 星河影院"),
    "住房": ("房租 租金 租房 物业费 物業費 住房 公寓 管理费 房屋 月租", "山居公寓 红砖物业 海湾租务 棕榈住宅"),
    "水电": ("水费 水費 电费 電費 燃气 煤气 瓦斯 电表 水电 水電", "星火电力 河畔水务 蓝焰燃气 沃土能源"),
    "健康": ("看病 门诊 門診 买药 药费 藥費 牙科 体检 配药 医药", "安康诊所 玫瑰药房 清齿牙科 枫叶医疗"),
    "教育": ("学费 學費 课程 課程 教材 补习 報班 培训 书本 上课", "求知学堂 图册书院 晨光课堂 北岸书社"),
    "旅行": ("酒店 住宿 机票 機票 度假 旅行 旅游 民宿 航班 订房", "天翼航空 海风酒店 棕岛度假村 云居旅宿"),
}
TEMPLATES = ["{m} {w}", "{w} at {m}", "card {m} for {w}", "{m} payment {w}", "{w} / {m}", "{m} {w} online",
             "pos {m} {w}", "{w} from {m}", "{m} invoice {w}", "{w} via {m}"]
CHINESE_TEMPLATES = ["{m} {w}", "在{m}付了{w}的钱", "{m}：{w}", "{w} · {m}", "{m}的{w}",
                     "刷卡 {m} {w}", "{w}（{m}）", "去{m}买{w}", "{m}收据 {w}", "{m}支付{w}"]
PURPOSE_TEMPLATES = ["{w}", "paid for {w}", "contactless {w}", "wallet debit {w}",
                     "{w} store receipt", "my {w} purchase", "{w} today", "weekend {w}"]
CHINESE_PURPOSE_TEMPLATES = ["{w}", "买了{w}", "手机钱包 {w}", "刷卡付{w}", "{w}的账单",
                            "本次消费 {w}", "今天的{w}", "{w}收据"]


@dataclass
class Dataset:
    clients: list
    validation: list
    test: list
    unseen: list


def generate(seed=42, clients=24, iid=False):
    rng = random.Random(seed)
    nr = np.random.default_rng(seed)
    parts = [[] for _ in range(clients)]
    validation, test, unseen = [], [], []
    for label, name in enumerate(LABELS):
        train = []
        for catalog, patterns, purposes in ((CATALOG, TEMPLATES, PURPOSE_TEMPLATES),
                                            (CHINESE_CATALOG, CHINESE_TEMPLATES, CHINESE_PURPOSE_TEMPLATES)):
            words, merchants = (value.split() for value in catalog[name])
            templates = rng.sample(patterns, len(patterns))
            for i, merchant in enumerate(merchants):
                for j, pattern in enumerate(templates):
                    if i == len(merchants) - 1:
                        split = unseen
                    elif j == len(templates) - 1:
                        split = test
                    elif j == len(templates) - 2:
                        split = validation
                    else:
                        split = train
                    split.extend((pattern.format(m=merchant, w=word), label) for word in words)
            # A receipt can omit its merchant or display only generic payment
            # information. These train-only examples make the purpose useful
            # even for a new shop and never mention a held-out merchant.
            train.extend((pattern.format(w=word), label) for word in words for pattern in purposes)
        rng.shuffle(train)
        weights = np.full(clients, 1 / clients) if iid else nr.dirichlet(np.full(clients, 0.45))
        for row, client in zip(train, nr.choice(clients, len(train), p=weights)):
            parts[client].append(row)
    # Require usable nonempty local datasets, preserving all examples.
    for part in parts:
        while len(part) < 4:
            part.append(max(parts, key=len).pop())
    return Dataset(parts, validation, test, unseen)
