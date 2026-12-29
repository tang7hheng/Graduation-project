#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 智能诊断与多轮对话运营建议模块
支持：
1. 单次一键诊断（/api/ai/advise）与带上下文的多轮对话（/api/ai/chat）。
2. 任意 OpenAI 兼容格式大模型 API（DeepSeek、通义千问、智谱、OpenAI 等）。
3. 「四块结构化 JSON 数据包」上下文引擎：后端先用 pandas 算好确定性统计，
   再把 overview / hit_vs_normal / keywords_top10 / samples_and_ml（+ 可选 target_video）
   组装成精简 JSON 喂给大模型或本地兜底引擎，保证建议引用真实数字。
4. 无 API Key 时的「本地数据驱动智能对话引擎」兜底：直接读取同一份 context_packet 生成回答。
"""

import json
import os
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional

import pandas as pd
from openai import OpenAI

GROUNDING_RULE = (
    "每条建议必须引用 JSON 中的真实数字或样例标题，禁止编造未出现的数据；"
    "如果 JSON 中未提供投币/转发字段，不要评价投币与转发。"
)

COIN_MISSING_NOTE = "当前样本来自搜索采集，不含投币与转发字段，请勿评价投币率"


def _fmt_views(v: float) -> str:
    v = float(v or 0)
    if v >= 10000:
        return f"{v / 10000:.1f}万"
    return str(int(v))


def _pct(x: float, digits: int = 1) -> str:
    return f"{float(x) * 100:.{digits}f}%"


def _num(v: Any, default: float = 0.0) -> float:
    try:
        f = float(v)
        return default if pd.isna(f) else f
    except (TypeError, ValueError):
        return default


def _scope_df(df: pd.DataFrame, tname: Optional[str]) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    if tname and tname != "全部":
        sub = df[df["tname"] == tname]
        if not sub.empty:
            return sub.copy()
    return df.copy()


def _keywords_top10(sub: pd.DataFrame) -> List[Dict[str, Any]]:
    views: Dict[str, List[int]] = defaultdict(list)
    favs: Dict[str, List[float]] = defaultdict(list)
    for r in sub.itertuples():
        seen = set()
        for kw in str(getattr(r, "keywords", "") or "").split(","):
            kw = kw.strip()
            if not kw or kw in seen:
                continue
            seen.add(kw)
            views[kw].append(int(_num(r.view)))
            favs[kw].append(_num(getattr(r, "favorite_rate", 0.0)))
    ranked = sorted(views.items(), key=lambda kv: (len(kv[1]), float(pd.Series(kv[1]).median())), reverse=True)[:10]
    return [
        {
            "word": kw,
            "count": len(vs),
            "median_view": int(round(float(pd.Series(vs).median()))),
            "fav_rate": _pct(float(pd.Series(favs[kw]).mean())),
        }
        for kw, vs in ranked
    ]


def _ml_top4(ml_svc: Any) -> List[str]:
    try:
        metrics = ml_svc.get_model_metrics() or {}
    except Exception:
        return []
    feats = metrics.get("feature_importances") or []
    out = []
    for f in feats[:4]:
        name = str(f.get("name") or f.get("feature") or "")
        name = name.replace("（秒）", "").replace("长度", "").replace("（小时）", "")
        out.append(f"{name}({float(f.get('importance', 0)) * 100:.1f}%)")
    return out


def _sample_row(r: Any, with_like: bool = True) -> Dict[str, Any]:
    item = {
        "title": str(r.title or ""),
        "min": round(_num(r.duration) / 60.0, 1),
        "view": int(_num(r.view)),
    }
    if with_like:
        item["like_rate"] = _pct(_num(getattr(r, "like_rate", 0.0)))
    item["fav_rate"] = _pct(_num(getattr(r, "favorite_rate", 0.0)))
    return item


def _low_refs(sub: pd.DataFrame) -> List[Dict[str, Any]]:
    pos = sub[sub["view"] > 0]
    if pos.empty:
        pos = sub
    if pos.empty:
        return []
    lo = float(pos["view"].quantile(0.20))
    hi = float(pos["view"].quantile(0.35))
    band = pos[(pos["view"] >= lo) & (pos["view"] <= hi)]
    if len(band) < 2:
        band = pos.sort_values("view").iloc[int(len(pos) * 0.2): int(len(pos) * 0.35) + 2]
    if band.empty:
        band = pos.sort_values("view").head(2)
    band = band.sort_values("view")
    if len(band) <= 2:
        picked = band
    else:
        # 取区间内靠前与靠后的两条，避免两条几乎一样
        picked = band.iloc[[len(band) // 3, (2 * len(band)) // 3]]
    return [_sample_row(r, with_like=False) for r in picked.itertuples()]


def _build_target_video(
    target_video: Dict[str, Any],
    comment_sentiment: Optional[Dict[str, Any]],
    coin_available: bool,
) -> Dict[str, Any]:
    """把竞品拆解结果（或草稿视频字段）整理成 target_video 块。"""
    if "video" in target_video and isinstance(target_video.get("video"), dict):
        v = target_video["video"]
        strengths = list(target_video.get("strengths") or [])
        weaknesses = list(target_video.get("weaknesses") or [])
        keywords = list(target_video.get("keywords") or v.get("keywords_list") or [])
        benchmark = target_video.get("benchmark_scope")
    else:
        v = target_video
        strengths = list(v.get("vs_category_strengths") or [])
        weaknesses = list(v.get("vs_category_weaknesses") or [])
        kw = v.get("keywords") or ""
        keywords = kw if isinstance(kw, list) else [k for k in str(kw).split(",") if k.strip()]
        benchmark = v.get("benchmark_scope")

    def rate(key: str) -> float:
        val = _num(v.get(key), 0.0)
        # 竞品接口返回 0~1 小数；若已是百分数（>1）则换算
        return val / 100.0 if val > 1 else val

    is_draft = bool(v.get("is_draft"))
    duration_sec = _num(v.get("duration"), 0.0)
    if not duration_sec and v.get("duration_min") is not None:
        duration_sec = _num(v.get("duration_min")) * 60.0

    out: Dict[str, Any] = {
        "bvid": v.get("bvid", ""),
        "title": v.get("title", ""),
        "tname": v.get("tname", ""),
        "duration_min": round(duration_sec / 60.0, 1),
        "pub_hour": int(_num(v.get("pub_hour"), 12)),
    }
    if is_draft:
        out["status"] = "尚未发布，暂无播放与互动数据"
    else:
        out["view"] = int(_num(v.get("view"), 0))
        out["like_rate"] = _pct(rate("like_rate"))
        out["fav_rate"] = _pct(rate("favorite_rate") if "favorite_rate" in v else rate("fav_rate"))
    coin_rate = rate("coin_rate")
    if coin_rate > 0:
        out["coin_rate"] = _pct(coin_rate)
    out["keywords"] = keywords[:6]
    if benchmark:
        out["benchmark"] = benchmark
    out["vs_category_strengths"] = strengths
    out["vs_category_weaknesses"] = weaknesses

    cs = comment_sentiment or {}
    if cs and cs.get("available", True) and int(_num(cs.get("total_analyzed"), 0)) > 0:
        words = cs.get("keywords") or cs.get("top_words") or []
        top_words = []
        for w in words[:6]:
            if isinstance(w, dict):
                top_words.append(str(w.get("word") or w.get("keyword") or w.get("name") or ""))
            else:
                top_words.append(str(w))
        out["comment_sentiment"] = {
            "score": round(_num(cs.get("avg_score", cs.get("score", 0))), 1),
            "total_analyzed": int(_num(cs.get("total_analyzed"), 0)),
            "positive_pct": f"{_num(cs.get('positive_pct')):.1f}%",
            "neutral_pct": f"{_num(cs.get('neutral_pct')):.1f}%",
            "negative_pct": f"{_num(cs.get('negative_pct')):.1f}%",
            "top_words": [w for w in top_words if w],
        }
    return out


def build_ai_context_packet(
    ml_svc: Any,
    dataset_name: str,
    tname: Optional[str] = None,
    target_video: Optional[Dict[str, Any]] = None,
    comment_sentiment: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    构建发给 AI 的「四块平衡版」结构化 JSON 数据包：
    overview / hit_vs_normal / keywords_top10 / samples_and_ml（+ 可选 target_video）。
    """
    df = getattr(ml_svc, "df", pd.DataFrame())
    sub = _scope_df(df, tname)
    filtered = bool(tname and tname != "全部" and not df.empty and (df["tname"] == tname).any())

    dataset_label = dataset_name or "当前样本库"
    if filtered:
        dataset_label = f"{dataset_label} · 「{tname}」分区"

    if sub.empty:
        packet: Dict[str, Any] = {
            "overview": {"dataset": dataset_label, "count": 0, "note": "当前样本库暂无数据，请先采集。"},
            "hit_vs_normal": {},
            "keywords_top10": [],
            "samples_and_ml": {"ml_top4_features": [], "top5_hits": [], "low2_refs": []},
        }
        if target_video:
            packet["target_video"] = _build_target_video(target_video, comment_sentiment, True)
        return packet

    for col in ("view", "duration", "pub_hour", "coin", "like_rate", "favorite_rate", "coin_rate"):
        if col not in sub.columns:
            sub[col] = 0
        sub[col] = pd.to_numeric(sub[col], errors="coerce").fillna(0)
    sub["title"] = sub["title"].fillna("").astype(str)

    # ---------- overview ----------
    dates = pd.to_datetime(sub.get("pub_datetime"), errors="coerce").dropna() if "pub_datetime" in sub.columns else pd.Series([], dtype="datetime64[ns]")
    date_range = f"{dates.min():%Y-%m-%d} ~ {dates.max():%Y-%m-%d}" if not dates.empty else ""
    coin_available = float((sub["coin"] > 0).mean()) > 0.10

    overview: Dict[str, Any] = {
        "dataset": dataset_label,
        "count": int(len(sub)),
        "date_range": date_range,
        "median_view": int(round(float(sub["view"].median()))),
        "p90_view": int(round(float(sub["view"].quantile(0.90)))),
        "avg_like_rate": _pct(float(sub["like_rate"].mean())),
        "avg_fav_rate": _pct(float(sub["favorite_rate"].mean())),
    }
    if coin_available:
        overview["avg_coin_rate"] = _pct(float(sub["coin_rate"].mean()))
    else:
        overview["note"] = COIN_MISSING_NOTE

    # ---------- hit_vs_normal ----------
    p80 = float(sub["view"].quantile(0.80))
    p50 = float(sub["view"].quantile(0.50))
    hits = sub[sub["view"] >= p80]
    normals = sub[sub["view"] <= p50]
    if hits.empty:
        hits = sub.sort_values("view", ascending=False).head(max(1, len(sub) // 5))
    if normals.empty:
        normals = sub.sort_values("view").head(max(1, len(sub) // 2))

    hour_stats = hits.groupby("pub_hour")["view"].agg(["count", "median"]).reset_index()
    best_hours = [int(h) for h in hour_stats.sort_values(["count", "median"], ascending=False).head(3)["pub_hour"].tolist()]

    hit_titles = hits["title"]
    n_hits = max(1, len(hit_titles))
    hit_vs_normal = {
        "hit_median_min": round(float(hits["duration"].median()) / 60.0, 1),
        "normal_median_min": round(float(normals["duration"].median()) / 60.0, 1),
        "best_hours": best_hours,
        "hit_title_avg_len": int(round(float(hit_titles.str.len().mean()))),
        "hit_title_with_number": f"{round(float(hit_titles.str.contains(r'\d', regex=True).sum()) / n_hits * 100)}%",
        "hit_title_with_brackets": f"{round(float(hit_titles.str.contains(r'[【《]', regex=True).sum()) / n_hits * 100)}%",
    }

    # ---------- samples_and_ml ----------
    top5 = sub.sort_values("view", ascending=False).head(5)
    samples_and_ml = {
        "ml_top4_features": _ml_top4(ml_svc),
        "top5_hits": [_sample_row(r) for r in top5.itertuples()],
        "low2_refs": _low_refs(sub),
    }

    packet = {
        "overview": overview,
        "hit_vs_normal": hit_vs_normal,
        "keywords_top10": _keywords_top10(sub),
        "samples_and_ml": samples_and_ml,
    }
    if target_video:
        packet["target_video"] = _build_target_video(target_video, comment_sentiment, coin_available)
    return packet


def packet_to_json(packet: Dict[str, Any]) -> str:
    return json.dumps(packet, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 本地数据驱动兜底引擎：直接读取 context_packet
# ---------------------------------------------------------------------------

def _packet_facts(packet: Dict[str, Any]) -> Dict[str, Any]:
    ov = packet.get("overview", {}) or {}
    hv = packet.get("hit_vs_normal", {}) or {}
    kws = packet.get("keywords_top10", []) or []
    sm = packet.get("samples_and_ml", {}) or {}
    hours = hv.get("best_hours") or []
    return {
        "scope": ov.get("dataset", "当前样本库"),
        "count": ov.get("count", 0),
        "date_range": ov.get("date_range", ""),
        "median_view": int(ov.get("median_view", 0) or 0),
        "p90_view": int(ov.get("p90_view", 0) or 0),
        "like": ov.get("avg_like_rate", "-"),
        "fav": ov.get("avg_fav_rate", "-"),
        "coin": ov.get("avg_coin_rate"),
        "hit_min": hv.get("hit_median_min", "-"),
        "normal_min": hv.get("normal_median_min", "-"),
        "hours": hours,
        "hours_str": "、".join(f"{h}:00" for h in hours) or "暂无",
        "title_len": hv.get("hit_title_avg_len", "-"),
        "title_num": hv.get("hit_title_with_number", "-"),
        "title_br": hv.get("hit_title_with_brackets", "-"),
        "kws": kws,
        "kw_str": "、".join(f"{k['word']}({k['count']}次)" for k in kws[:6]) or "暂无",
        "ml": sm.get("ml_top4_features") or [],
        "top5": sm.get("top5_hits") or [],
        "low2": sm.get("low2_refs") or [],
        "target": packet.get("target_video"),
    }


def _overview_md(f: Dict[str, Any]) -> str:
    coin_part = f"，平均投币率 **{f['coin']}**" if f["coin"] else ""
    return (
        f"- **样本范围**：{f['scope']}，共 **{f['count']}** 条（发布日期 {f['date_range'] or '未知'}）\n"
        f"- **流量基准**：中位播放 **{_fmt_views(f['median_view'])}**（{f['median_view']:,}），"
        f"P90 爆款线 **{_fmt_views(f['p90_view'])}**（{f['p90_view']:,}）\n"
        f"- **互动水平**：平均点赞率 **{f['like']}**，平均收藏率 **{f['fav']}**{coin_part}"
    )


def _hits_md(items: List[Dict[str, Any]]) -> str:
    return "\n".join(
        f"- 《{v['title']}》：{v['min']} 分钟，播放 {_fmt_views(v['view'])}，点赞率 {v.get('like_rate', '-')}，收藏率 {v.get('fav_rate', '-')}"
        for v in items
    ) or "- 暂无样例"


def _low_md(items: List[Dict[str, Any]]) -> str:
    return "\n".join(
        f"- 《{v['title']}》：{v['min']} 分钟，播放 {_fmt_views(v['view'])}，收藏率 {v.get('fav_rate', '-')}"
        for v in items
    ) or "- 暂无对照样例"


def _kw_table_md(kws: List[Dict[str, Any]]) -> str:
    if not kws:
        return "- 暂无关键词统计"
    rows = ["| 关键词 | 出现次数 | 中位播放 | 平均收藏率 |", "|---|---|---|---|"]
    for k in kws:
        rows.append(f"| {k['word']} | {k['count']} | {_fmt_views(k['median_view'])} | {k['fav_rate']} |")
    return "\n".join(rows)


def _target_md(t: Dict[str, Any], f: Dict[str, Any]) -> str:
    strengths = "\n".join(f"- {s}" for s in t.get("vs_category_strengths") or []) or "- 暂无明显优势项"
    weaknesses = "\n".join(f"- {w}" for w in t.get("vs_category_weaknesses") or []) or "- 暂无明显短板"
    coin_part = f" ｜ 投币率 **{t['coin_rate']}**" if t.get("coin_rate") else ""
    if t.get("status"):
        perf_line = f"- **状态**：{t['status']}"
    else:
        perf_line = f"- **流量与互动**：播放 **{_fmt_views(t.get('view', 0))}** ｜ 点赞率 **{t.get('like_rate', '-')}** ｜ 收藏率 **{t.get('fav_rate', '-')}**{coin_part}"
    lines = [
        f"### 目标视频拆解：《{t.get('title', '')}》",
        "",
        f"- **基本信息**：{t.get('bvid', '')} · 分区「{t.get('tname', '')}」 · 时长 {t.get('duration_min', '-')} 分钟 · 发布时段 {t.get('pub_hour', '-')}:00",
        perf_line,
        f"- **核心关键词**：{'、'.join(t.get('keywords') or []) or '暂无'}",
        f"- **对照基准**：{t.get('benchmark', f['scope'])}；样本中位播放 {_fmt_views(f['median_view'])}，P90 爆款线 {_fmt_views(f['p90_view'])}",
        "",
        "#### 相对同分区的优势",
        strengths,
        "",
        "#### 相对同分区的短板",
        weaknesses,
    ]
    cs = t.get("comment_sentiment")
    if cs:
        lines += [
            "",
            "#### 热评口碑",
            f"- 综合口碑分 **{cs.get('score')}**（分析 {cs.get('total_analyzed')} 条热评）：正面 {cs.get('positive_pct')} / 中性 {cs.get('neutral_pct')} / 负面 {cs.get('negative_pct')}",
            f"- 观众高频讨论词：{'、'.join(cs.get('top_words') or []) or '暂无'}",
        ]
    hit_min = f["hit_min"]
    lines += [
        "",
        "#### 改进建议",
        f"1. **时长对标**：该视频 {t.get('duration_min', '-')} 分钟，样本爆款（前20%）中位时长 {hit_min} 分钟，普通视频 {f['normal_min']} 分钟，可据此判断是否需要调整节奏。",
        f"2. **发布时段**：爆款高频发布时段为 **{f['hours_str']}**，该视频发布于 {t.get('pub_hour', '-')}:00。",
        f"3. **标题参考**：爆款标题平均 {f['title_len']} 字，{f['title_num']} 含数字，{f['title_br']} 含【】/《》。",
    ]
    return "\n".join(lines)


def _local_report(packet: Dict[str, Any], question: str = "", mode: str = "", title: str = "", prediction: Optional[Dict[str, Any]] = None) -> str:
    f = _packet_facts(packet)
    q = (question or "").strip()
    t = f["target"]

    if t and (not q or any(k in q for k in ["竞品", "复盘", "拆解", "这个视频", "BV", "对比", "雷达", "这条"])):
        return _target_md(t, f) + f"\n\n> 以上结论均来自发给 AI 的数据包（{f['scope']}，{f['count']} 条样本）。"

    if any(k in q for k in ["标题", "改写", "起名", "吸引", "点击"]) or mode == "content_optimize":
        kw1 = f["kws"][0]["word"] if f["kws"] else "实测"
        kw2 = f["kws"][1]["word"] if len(f["kws"]) > 1 else "干货"
        base = (title or "").strip()
        if not base:
            base = re.sub(r"(帮我|请|改写|标题|一下|3个|三个)", "", q).strip()[:20]
        base = base or (f["top5"][0]["title"][:16] if f["top5"] else "本期选题")
        pred_line = ""
        if prediction:
            pred_line = f"\n- **模型预判**：综合爆款潜力 **{round(float(prediction.get('combined_prob', 0)) * 100, 1)}%**（{prediction.get('predicted_level', '')}）\n"
        refs = "\n".join(f"- 《{v['title']}》（播放 {_fmt_views(v['view'])}）" for v in f["top5"][:3]) or "- 暂无"
        return f"""### 爆款标题改写建议（{f['scope']}）
{pred_line}
#### 1. 数据包中的爆款标题规律
- 爆款（前20%）标题平均 **{f['title_len']}** 字，其中 **{f['title_num']}** 含数字，**{f['title_br']}** 含【】/《》。
- 高频关键词：**{f['kw_str']}**

#### 2. 三个改写方向
1. **【数字 + 干货型】**：《【{kw1}】3个关键细节讲透「{base}」，建议收藏》
2. **【悬念 + 对比型】**：《为什么同样做「{base}」，差距这么大？实测告诉你》
3. **【人群定位型】**：《新手必看！关于「{kw2}」的「{base}」避坑指南》

#### 3. 可对标的头部样例
{refs}
"""

    if any(k in q for k in ["时间", "时段", "几点", "时长", "多长", "几分钟"]):
        return f"""### {f['scope']} 发布时段与视频时长策略

{_overview_md(f)}

#### 爆款 vs 普通视频对比
- **时长**：爆款（前20%）中位时长 **{f['hit_min']} 分钟**，普通视频（后50%）中位时长 **{f['normal_min']} 分钟**。
- **发布时段**：爆款高频发布时段为 **{f['hours_str']}**。

#### 建议
1. 优先在 **{f['hours_str']}** 前后发布。
2. 成片时长向爆款中位时长 **{f['hit_min']} 分钟** 靠拢，并与普通视频的 {f['normal_min']} 分钟形成差异。
"""

    if any(k in q for k in ["热词", "关键词", "选题", "方向", "拍什么"]):
        return f"""### {f['scope']} 关键词与选题方向

{_overview_md(f)}

#### Top 关键词表现
{_kw_table_md(f['kws'])}

#### 头部爆款样例
{_hits_md(f['top5'])}

#### 建议
- 优先选择「出现次数适中但中位播放、收藏率较高」的关键词做选题，例如上表中中位播放靠前的词。
- 标题可结合爆款规律：平均 {f['title_len']} 字，{f['title_num']} 含数字。
"""

    ml_line = "、".join(f["ml"]) or "模型样本不足，暂无特征重要性"
    target_part = f"\n\n{_target_md(t, f)}" if t else ""
    return f"""### {f['scope']} 数据诊断报告

#### 1. 整体概览
{_overview_md(f)}

#### 2. 爆款 vs 普通视频
- **时长**：爆款（前20%）中位 **{f['hit_min']} 分钟** vs 普通（后50%）中位 **{f['normal_min']} 分钟**
- **爆款高频发布时段**：**{f['hours_str']}**
- **爆款标题**：平均 **{f['title_len']}** 字，含数字 **{f['title_num']}**，含【】/《》 **{f['title_br']}**

#### 3. Top 关键词
{_kw_table_md(f['kws'][:8])}

#### 4. 头部爆款样例
{_hits_md(f['top5'])}

#### 5. 普通对照样例
{_low_md(f['low2'])}

#### 6. 模型认为最重要的特征
{ml_line}

#### 7. 可执行建议
1. 发布时段优先 **{f['hours_str']}**。
2. 时长参考爆款中位 **{f['hit_min']} 分钟**（普通视频为 {f['normal_min']} 分钟）。
3. 目标是突破 P90 爆款线 **{_fmt_views(f['p90_view'])}** 播放，至少超过中位播放 **{_fmt_views(f['median_view'])}**。{target_part}
"""


def _system_prompt(packet: Dict[str, Any], extra: str = "") -> str:
    return (
        "你是面向内容创作者的 B站视频数据分析与智能运营顾问。下面是后端基于真实样本库预先统计好的结构化 JSON 数据包，"
        "请只基于它回答用户问题，输出简洁、结构化的中文 Markdown，建议要具体可落地。\n"
        f"【硬性规则】{GROUNDING_RULE}\n"
        f"{extra}"
        "【发给 AI 的数据包 JSON】\n"
        f"{packet_to_json(packet)}"
    )


def generate_advice(
    df: Optional[pd.DataFrame] = None,
    hot_keywords: Optional[List[Dict[str, Any]]] = None,
    mode: str = "category_diagnosis",
    tname: Optional[str] = None,
    title: str = "",
    duration: int = 300,
    pub_hour: int = 19,
    prediction: Optional[Dict[str, Any]] = None,
    similar_items: Optional[List[Dict[str, Any]]] = None,
    question: str = "",
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    context_packet: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    packet = context_packet or {}
    effective_key = (api_key or os.getenv("LLM_API_KEY") or "").strip()
    effective_base = (base_url or os.getenv("LLM_BASE_URL") or "https://api.deepseek.com/v1").strip()
    effective_model = (model or os.getenv("LLM_MODEL") or "deepseek-chat").strip()

    def local(note: str) -> Dict[str, Any]:
        return {
            "advice": _local_report(packet, question=question, mode=mode, title=title, prediction=prediction),
            "used_llm": False,
            "model": "local-data-engine",
            "note": note,
            "context_packet": packet,
        }

    if not effective_key:
        return local("未配置大模型 API Key，已使用本地数据驱动引擎（基于结构化数据包）生成。")

    extra_lines = [f"【诊断模式】{mode}"]
    if title:
        extra_lines.append(f"【用户拟定视频】标题：{title}；时长：{round(duration / 60.0, 1)} 分钟；计划发布：{pub_hour}:00")
    if prediction:
        extra_lines.append(
            f"【模型预判】逻辑回归 {round(float(prediction.get('logistic_prob', 0)) * 100, 1)}%，"
            f"随机森林 {round(float(prediction.get('random_forest_prob', 0)) * 100, 1)}%，评级：{prediction.get('predicted_level', '')}"
        )
    if similar_items:
        extra_lines.append("【相似参考】" + "；".join(f"《{it.get('title', '')}》(播放 {_fmt_views(it.get('view', 0))})" for it in similar_items[:5]))
    extra = "\n".join(extra_lines) + "\n"

    try:
        client = OpenAI(api_key=effective_key, base_url=effective_base, timeout=30.0)
        resp = client.chat.completions.create(
            model=effective_model,
            messages=[
                {"role": "system", "content": _system_prompt(packet, extra)},
                {"role": "user", "content": question or "请基于数据包给出该范围的数据诊断与创作建议。"},
            ],
            temperature=0.7,
        )
        return {
            "advice": (resp.choices[0].message.content or "").strip(),
            "used_llm": True,
            "model": effective_model,
            "note": f"已通过大模型（{effective_model}）基于结构化数据包实时生成。",
            "context_packet": packet,
        }
    except Exception as exc:
        return local(f"大模型调用失败（{exc}），已自动回退至本地引擎。")


def generate_chat_reply(
    df: Optional[pd.DataFrame] = None,
    hot_keywords: Optional[List[Dict[str, Any]]] = None,
    messages: Optional[List[Dict[str, str]]] = None,
    tname: Optional[str] = None,
    competitor_context: Optional[Dict[str, Any]] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    context_packet: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """多轮对话接口：把结构化 JSON 数据包注入系统提示词。"""
    packet = context_packet or {}
    messages = messages or []
    effective_key = (api_key or os.getenv("LLM_API_KEY") or "").strip()
    effective_base = (base_url or os.getenv("LLM_BASE_URL") or "https://api.deepseek.com/v1").strip()
    effective_model = (model or os.getenv("LLM_MODEL") or "deepseek-chat").strip()

    last_q = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            last_q = m.get("content") or ""
            break

    if not effective_key:
        return {
            "reply": _local_report(packet, question=last_q),
            "used_llm": False,
            "model": "local-data-engine",
            "note": "本地数据驱动对话引擎回复（基于结构化数据包；填入 API Key 可切换在线大模型）",
            "context_packet": packet,
        }

    clean_history = [
        {"role": m["role"], "content": m["content"]}
        for m in messages[-12:]
        if m.get("role") in ("user", "assistant") and (m.get("content") or "").strip()
    ]

    try:
        client = OpenAI(api_key=effective_key, base_url=effective_base, timeout=30.0)
        resp = client.chat.completions.create(
            model=effective_model,
            messages=[{"role": "system", "content": _system_prompt(packet)}] + clean_history,
            temperature=0.7,
        )
        return {
            "reply": (resp.choices[0].message.content or "").strip(),
            "used_llm": True,
            "model": effective_model,
            "note": f"由大模型（{effective_model}）结合结构化数据包生成",
            "context_packet": packet,
        }
    except Exception as exc:
        return {
            "reply": _local_report(packet, question=last_q),
            "used_llm": False,
            "model": "local-data-engine",
            "note": f"大模型调用失败（{exc}），已自动回退至本地数据引擎",
            "context_packet": packet,
        }
