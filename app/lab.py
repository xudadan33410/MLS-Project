"""Training dashboard and the expense classifier used by the personal ledger."""
import json
import math
import os
import pickle
import re
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import torch

from app import design
from mls import spending as store
from mls.data.transactions import LABELS
from mls.federated.simulation import Config, simulate
from mls.models.classifier import configure_quantized_cpu, FEATURE_VERSION, features, model, quantize


BUNDLED_EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
FEATURED_RUN = BUNDLED_EVIDENCE / "runs/random-42/summary.json"
DEPLOYMENT_KEY = "expense-model-run"
CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
ENGLISH = re.compile(r"[a-zA-Z]{2,}")


def output_directory():
    return Path(os.environ.get("MLS_OUTPUT_DIR", Path(__file__).resolve().parents[1] / "outputs"))


def _archives():
    archives = []
    candidates = list(output_directory().glob("*/summary.json"))
    if "MLS_OUTPUT_DIR" not in os.environ and FEATURED_RUN.is_file():
        candidates.append(FEATURED_RUN)
    for path in candidates:
        try:
            summary = json.loads(path.read_text(encoding="utf-8"))
            if (isinstance(summary.get("feature_version", 1), int)
                    and isinstance(summary.get("successful_rounds", 1), int)
                    and math.isfinite(summary["last"]["macro_f1"])):
                archives.append((path.stat().st_mtime_ns, path, summary))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return {path: summary for _, path, summary in sorted(archives, reverse=True)}


@st.cache_resource(show_spinner=False)
def load_classifier(path, precision, checkpoint_stamp):
    # The modification timestamp is part of the cache key for repaired archives.
    torch.set_num_threads(1)
    if Path(path).name in {"INT8.pt", "FP32.pt"}:
        if precision == "INT8":
            configure_quantized_cpu()
        return torch.jit.load(path, map_location="cpu").eval()
    net = model()
    net.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    return quantize(net) if precision == "INT8" else net.eval()


def _checkpoint(path, summary, precision):
    if summary.get("feature_version", 1) not in (1, FEATURE_VERSION) or summary.get("successful_rounds", 1) < 1:
        return None
    folder = BUNDLED_EVIDENCE if path == FEATURED_RUN else path.parent
    weights = folder / "models" / f"{precision}.pt"
    if not weights.is_file():
        weights = path.parent / "classifier.pt"
    try:
        return load_classifier(str(weights), precision, weights.stat().st_mtime_ns)
    except (OSError, RuntimeError, ValueError, EOFError, pickle.UnpicklingError, KeyError, IndexError, StopIteration):
        return None


def _deployment(archives, pinned, precision):
    if pinned:
        candidates = [path for path in archives if path.parent.name == pinned]
    else:
        # Validation corpora changed with the feature version. Compare F1 only within a version.
        candidates = sorted(archives, key=lambda p: (archives[p].get("feature_version", 1),
                                                     archives[p]["last"]["macro_f1"]), reverse=True)
    for path in candidates:
        net = _checkpoint(path, archives[path], precision)
        if net is not None:
            return path, net
    return None


def classify(description, precision):
    unknown = store.Suggestion(None, "unrecognized")
    chinese = CJK.search(description)
    if not (chinese or ENGLISH.search(description)):
        return unknown
    archives = _archives()
    deployment = _deployment(archives, st.session_state.get(DEPLOYMENT_KEY), precision)
    if deployment is None:
        return unknown
    path, net = deployment
    version = archives[path].get("feature_version", 1)
    if version == 1 and chinese:
        return unknown
    with torch.inference_mode():
        logits = net(features([description], version=version))
    return store.Suggestion(LABELS[int(logits.argmax())], "federated", path.parent.name)


def _training_chart(rows):
    frame = pd.DataFrame(rows)[["round", "accuracy", "macro_f1"]].rename(columns={
        "round": "轮次", "accuracy": "准确率", "macro_f1": "Macro-F1",
    })
    scores = frame.melt("轮次", var_name="指标", value_name="分数")
    chart = alt.Chart(scores).mark_line(point=True).encode(
        x=alt.X("轮次:Q", axis=alt.Axis(tickMinStep=1, format="d")),
        y=alt.Y("分数:Q", title="验证集分数", scale=alt.Scale(domain=[0, 1])),
        color=alt.Color("指标:N", scale=alt.Scale(domain=["准确率", "Macro-F1"], range=["#286d69", "#8e5485"]),
                        legend=alt.Legend(title=None, orient="top")),
        strokeDash=alt.StrokeDash("指标:N", legend=None),
        tooltip=["轮次:Q", "指标:N", alt.Tooltip("分数:Q", format=".3f")],
    ).properties(height=215)
    st.altair_chart(chart, use_container_width=True)


def _open_expenses():
    st.session_state["lab_open"] = False
    st.session_state["section"] = "消费"


def _deployment_controls(history, selection):
    active_key = st.session_state.get(DEPLOYMENT_KEY)
    run_id = selection.parent.name
    st.markdown("**账本使用的分类器**")
    enable, reset, visit = st.columns(3)
    if enable.button("用于消费识别", icon=":material/pets:", disabled=active_key == run_id,
                     use_container_width=True):
        if _checkpoint(selection, history[selection], "INT8") is None:
            st.warning("这次实验没有可用的聚合模型，请选择另一次实验或重新训练。")
        else:
            st.session_state[DEPLOYMENT_KEY] = run_id
            st.rerun()
    if reset.button("恢复自动选择", disabled=not active_key, use_container_width=True):
        st.session_state.pop(DEPLOYMENT_KEY, None)
        st.rerun()
    visit.button("去消费页试识别", icon=":material/receipt_long:", on_click=_open_expenses,
                 use_container_width=True)
    active = _deployment(history, active_key, "INT8")
    if active:
        path, _ = active
        language = "中文及英文" if history[path].get("feature_version", 1) == FEATURE_VERSION else "仅英文"
        mode = "本次会话手动指定" if active_key else "自动选择"
        st.caption(f"记账正在用 {path.parent.name} · {language} · 本机 INT8 推理 · {mode}")
    elif active_key:
        st.caption(f"指定的模型 {active_key} 暂不可用，记账将尝试关键词规则。")
    else:
        st.caption("尚无可用的联邦模型，记账将尝试关键词规则。")
    st.caption("自动选择优先使用中英双语版本，同一版本按最后一轮的验证集 Macro-F1 选取。仅有旧英文模型时，中文消费会尝试关键词规则。")


def _feedback(db, run_id):
    design.card_title("本账本的人工复核", "receipt")
    st.caption(f"这本账里由 {run_id} 提出分类、并由你确认保存的消费。")
    counts = store.feedback_summary(db, run_id)
    columns = st.columns(3)
    for column, label, key in zip(columns, ("已复核", "采纳建议", "改为其他类别"),
                                  ("reviewed", "accepted", "corrected")):
        column.metric(label, f"{counts[key]} 笔")
    st.caption("复核数反映实际记账时的选择。商户、用途和这些复核记录都保存在当前账本，实验训练使用合成交易。")


def _baseline(result):
    st.markdown("**联邦训练带来了什么变化？**")
    if not result.get("local_only"):
        st.caption("这次实验未保存单设备独立训练的对照分数。运行一次新实验即可在同一测试集上比较。")
        return
    comparisons = []
    for label, local, global_ in [("常规测试集", "local_only", "test"), ("未见商户", "unseen_local", "unseen")]:
        if local not in result:
            continue
        for metric, display in [("accuracy", "准确率"), ("macro_f1", "Macro-F1")]:
            before, after = result[local][metric], result[global_][metric]
            fmt = ".1%" if metric == "accuracy" else ".3f"
            difference = f"{(after-before)*100:+.1f} 个百分点" if metric == "accuracy" else f"{after-before:+.3f}"
            comparisons.append({"测试范围": label, "指标": display, "单设备独立训练": format(before, fmt),
                                "联邦聚合": format(after, fmt), "差值": difference})
    st.dataframe(pd.DataFrame(comparisons), hide_index=True, use_container_width=True)
    st.caption("两种方法使用相同的初始权重、设备数据和已完成的本地训练量。每个独立模型都在同一组留出交易上测试，这一列取所有设备的平均分。")


def render(db=None):
    with st.container(border=True):
        design.card_title("联邦训练实验", "flask")
        st.caption("在这台电脑上模拟 24 个客户端，用合成交易训练消费分类器。")
        with st.form("experiment", enter_to_submit=False):
            a, b, c = st.columns(3)
            method = a.selectbox("训练算法", ["FedAvg", "FedProx"])
            policy = b.selectbox("设备选择", ["随机选择", "自适应调度"])
            rounds_count = c.slider("训练轮数", 1, 30, 10)
            a, b, c = st.columns(3)
            prob = a.selectbox("基准掉线概率", [0, .1, .3], index=1, format_func=lambda n: f"{n:.0%}")
            partition = b.selectbox("数据划分", ["Non-IID", "IID"])
            dp = c.checkbox("开启差分隐私", help="开启本地 DP-SGD 后会记录每台设备的隐私预算，也会延长训练时间。")
            secure = st.checkbox("安全聚合（双收集器）", value=True)
            minimum = st.number_input("聚合最少参与设备", min_value=2, max_value=10, value=2)
            partial = st.selectbox("安全聚合中途上传失败率", [0, .1, .4], format_func=lambda n: f"{n:.0%}")
            launch = st.form_submit_button("确认并开始训练", type="primary", icon=":material/pets:")
        if launch:
            progress = st.progress(0, text="正在准备合成数据…")
            live = st.empty()

            def update(row, _detail):
                progress.progress(row["round"] / rounds_count, text=f'第 {row["round"]} / {rounds_count} 轮')
                if row["alerts"]:
                    live.warning(f'第 {row["round"]} 轮告警 · {", ".join(row["alerts"])} · {row["completed"]}/{row["selected"]} 台完成')
                    return
                live.caption(f'验证集 Macro-F1 {row["macro_f1"]:.3f} · {row["completed"]}/{row["selected"]} 台选中设备完成训练')

            path, _ = simulate(Config(method=method.lower(), scheduler="adaptive" if policy == "自适应调度" else "random",
                                      rounds=rounds_count, dropout=prob, iid=partition == "IID", dp=dp, secure=secure, minimum=int(minimum),
                                      partial_dropout=partial if secure else 0.),
                               output_directory(), update)
            st.session_state["lab-history"] = path / "summary.json"
            st.success("本轮实验已归档。下方可以查看对照结果，并选择用于记账的模型。", icon=":material/pets:")

    history = _archives()
    receipt_run = st.session_state.pop("lab-receipt-run", None)
    if receipt_run:
        matching = next((p for p in history if p.parent.name == receipt_run), None)
        if matching:
            st.session_state["lab-history"] = matching
        else:
            st.warning(f"小票对应的实验 {receipt_run} 已找不到可读的归档。")
    if not history:
        st.info("还没有可读的实验记录。完成本地训练后，这里会显示分数曲线和每台设备的参与情况。", icon=":material/pets:")
        return

    with st.container(border=True):
        design.card_title("实验记录", "notebook")
        if st.session_state.get("lab-history") not in history:
            pinned = st.session_state.get(DEPLOYMENT_KEY)
            st.session_state["lab-history"] = next((p for p in history if p.parent.name == pinned), next(iter(history)))
        selection = st.selectbox("选择实验", list(history), format_func=lambda p: p.parent.name, key="lab-history")
        result = history[selection]
        _deployment_controls(history, selection)
    if db is not None:
        with st.container(border=True):
            _feedback(db, selection.parent.name)
    with st.container(border=True):
        design.card_title("合成交易评估", "chart")
        if not all(key in result for key in ("config", "test", "unseen")):
            st.info("这次归档缺少完整的评估结果。")
            return
        config = result["config"]
        dp_label = "差分隐私已开启" if config["dp"] else "差分隐私已关闭"
        st.caption(f"{config['rounds']} 轮 · {'均匀划分 IID' if config['iid'] else '异质划分 Non-IID'} · {dp_label}")
        a, b, c = st.columns(3)
        a.metric("测试准确率", f'{result["test"]["accuracy"]:.1%}')
        b.metric("测试 Macro-F1", f'{result["test"]["macro_f1"]:.3f}',
                 help="各消费类别 F1 分数的平均值，范围 0 至 1。")
        c.metric("未见商户 Macro-F1", f'{result["unseen"]["macro_f1"]:.3f}',
                 help="评估模型在训练中未出现过的商户上的分类效果。")
        _baseline(result)
        try:
            rows = [json.loads(line) for line in (selection.parent / "rounds.jsonl").read_text().splitlines()]
        except (OSError, ValueError):
            rows = []
        if not rows:
            st.info("这次归档缺少逐轮训练日志。")
            return
        graph, log = st.tabs(["验证集曲线", "逐轮数据"])
        with graph:
            _training_chart(rows)
        with log:
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    with st.expander("设备参与记录", icon=":material/devices:"):
        selected_round = st.slider("查看轮次", 1, len(rows), len(rows), key=f"lab-round-{selection.parent.name}") if len(rows) > 1 else 1
        round_info = rows[selected_round - 1]
        st.caption(f"第 {selected_round} 轮 · 已选 {round_info['selected']} 台 · 完成 {round_info['completed']} 台 · "
                   f"通信量 {round_info['payload_bytes'] / 1024:.1f} KiB")
        try:
            devices = json.loads((selection.parent / "clients.json").read_text())[selected_round - 1]
        except (OSError, ValueError, IndexError, TypeError, KeyError):
            st.caption("这次归档缺少该轮的设备明细。")
        else:
            st.dataframe(devices, hide_index=True, use_container_width=True)
    if not result.get("quantization"):
        return
    with st.expander("FP32 与 INT8 推理对比", icon=":material/memory:"):
        perf = pd.DataFrame(result["quantization"]).T
        perf["模型大小（KiB）"] = perf.pop("bytes") / 1024
        perf = perf.rename(columns={"single_cpu_ms": "单次推理（毫秒）", "accuracy": "准确率", "macro_f1": "Macro-F1"})
        st.dataframe(perf, use_container_width=True)
        st.caption("模型大小按序列化文件计算。推理耗时为本机 CPU 处理单个样本的中位数。")
