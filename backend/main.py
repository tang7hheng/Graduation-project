#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《面向创作者的视频数据分析与智能辅助系统》FastAPI 后端主入口

包含八大核心能力接口：
1. 基础与视频管理（/api/health, /api/categories, /api/videos, /api/crawl）
2. 多维数据可视化大屏（/api/dashboard）
3. 热度预测双模型（/api/model/metrics, /api/model/predict）
4. 相似爆款参考推荐（/api/recommend）
5. 单视频/竞品五维雷达图深度拆解（/api/competitor/analyze）
6. AI 多轮对话与一键诊断（/api/ai/chat, /api/ai/advise）
7. 创作者选题草稿本 CRUD（/api/drafts）
8. APScheduler 定时采集与热度趋势追踪（/api/scheduler/*, /api/trends/*）
"""

import csv
import io
import math
import re
import sqlite3
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import pandas as pd
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ai_service import build_ai_context_packet, generate_advice, generate_chat_reply
from crawler import (
    DB_PATH,
    DEFAULT_DATASET_ID,
    DEFAULT_SEARCH_KEYWORDS,
    FIELDS,
    analyze_comments_sentiment,
    backfill_keywords,
    crawl_custom_range,
    create_dataset,
    ensure_all_tables,
    fetch_single_video_detailed,
    fetch_video_comments,
    get_dataset_by_id,
    list_datasets_with_stats,
    run_incremental_crawl,
)
from ml_service import MLServiceManager

backfill_keywords(DB_PATH)
ml_manager = MLServiceManager(DB_PATH)
ml_manager.get(DEFAULT_DATASET_ID)

scheduler = BackgroundScheduler()
scheduler_state: Dict[str, Any] = {
    "enabled": False,
    "interval_minutes": 60,
    "last_run_at": None,
    "last_result": None,
}
JOB_ID = "bilibili_scheduled_crawl"

# 自定义时间段异步采集任务状态（线程安全）
crawl_lock = threading.Lock()
crawl_stop_event = threading.Event()
crawl_meta: Dict[str, float] = {
    "started_ts": 0.0,
    "last_updated_ts": 0.0,
}
crawl_state: Dict[str, Any] = {
    "running": False,
    "status": "idle",
    "task_id": None,
    "mode": "custom",
    "speed_mode": "standard",
    "fetched_count": 0,
    "inserted_count": 0,
    "target_count": 0,
    "percent": 0.0,
    "current_keyword": "",
    "current_page": 0,
    "current_window": "",
    "started_at": None,
    "finished_at": None,
    "last_updated_at": None,
    "elapsed_seconds": 0.0,
    "rate_limit_hits": 0,
    "filtered_out_count": 0,
    "status_detail": "空闲",
    "message": "空闲",
    "stopped": False,
    "total_videos": 0,
    "target_dataset_id": 1,
    "target_dataset_name": "默认总样本库",
}


def _recover_stale_crawl_if_needed():
    """防止后台任务意外卡死：若 running=True 且超过 60 秒无心跳更新，自动释放状态。"""
    if crawl_state.get("running") and crawl_meta["last_updated_ts"] > 0:
        if (time.time() - crawl_meta["last_updated_ts"]) > 60:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            crawl_state.update({
                "running": False,
                "status": "error",
                "finished_at": now_str,
                "last_updated_at": now_str,
                "elapsed_seconds": round(max(0.0, time.time() - crawl_meta["started_ts"]), 1),
                "status_detail": "任务超过 60 秒无响应，已自动释放状态",
                "message": "检测到上一次采集任务长时间无响应，已自动复位，可重新发起采集。",
            })



def scheduled_crawl_job():
    try:
        res = run_incremental_crawl(DB_PATH, max_rows=100, dataset_id=1)
        ml_manager.invalidate(1)
        scheduler_state["last_run_at"] = res.get("updated_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        scheduler_state["last_result"] = res
    except Exception as exc:
        scheduler_state["last_run_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        scheduler_state["last_result"] = {"error": str(exc)}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="面向创作者的视频数据分析与智能辅助系统 API",
    description="前后端分离毕业设计后端：数据看板、热度预测、相似推荐、竞品雷达拆解、AI 多轮对话、选题草稿本与趋势追踪。",
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class PredictRequest(BaseModel):
    tname: str = Field(default="日常")
    duration: int = Field(default=300, ge=1, le=36000)
    pub_hour: int = Field(default=19, ge=0, le=23)
    title: str = Field(..., min_length=1)
    desc: str = Field(default="")
    dataset_id: int = Field(default=1, ge=0)


class CrawlRequest(BaseModel):
    save_mode: str = Field(default="existing_dataset")
    dataset_id: int = Field(default=1, ge=1)
    new_dataset_name: Optional[str] = Field(default=None)


class CustomCrawlRequest(BaseModel):
    start_date: str = Field(..., description="开始日期 YYYY-MM-DD")
    end_date: str = Field(..., description="结束日期 YYYY-MM-DD")
    target_count: int = Field(default=1000, ge=50, le=10000)
    keywords: Optional[List[str]] = Field(default=None)
    order: str = Field(default="totalrank", description="totalrank 综合相关 / click 最多播放 / pubdate 最新发布 / dm 最多弹幕 / stow 最多收藏")
    speed_mode: str = Field(default="standard", description="速率模式：standard 或 safe")
    strict_relevance: bool = Field(default=True, description="严格相关性过滤：剔除标题与官方标签均不匹配关键词的跑题视频")
    save_mode: str = Field(default="new_dataset", description="new_dataset 或 existing_dataset")
    dataset_id: int = Field(default=1, ge=1)
    new_dataset_name: Optional[str] = Field(default=None)


class DatasetCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)


class DatasetUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    description: Optional[str] = Field(default=None, max_length=200)


class DatasetMergeRequest(BaseModel):
    target_dataset_id: int = Field(default=1, ge=1)
    delete_source: bool = Field(default=False)


class AiAdviseRequest(BaseModel):
    mode: str = Field(default="category_diagnosis")
    tname: Optional[str] = Field(default="全部")
    title: str = Field(default="")
    duration: int = Field(default=300, ge=1, le=36000)
    pub_hour: int = Field(default=19, ge=0, le=23)
    question: str = Field(default="")
    dataset_id: int = Field(default=1, ge=0)
    bvid: Optional[str] = Field(default=None)
    api_key: Optional[str] = Field(default=None)
    base_url: Optional[str] = Field(default=None)
    model: Optional[str] = Field(default=None)


class ChatMessage(BaseModel):
    role: str
    content: str


class AiChatRequest(BaseModel):
    messages: List[ChatMessage]
    tname: Optional[str] = Field(default="全部")
    bvid: Optional[str] = Field(default=None)
    dataset_id: int = Field(default=1, ge=0)
    api_key: Optional[str] = Field(default=None)
    base_url: Optional[str] = Field(default=None)
    model: Optional[str] = Field(default=None)


class DraftCreateRequest(BaseModel):
    title: str = Field(..., min_length=1)
    tname: str = Field(default="日常")
    planned_duration: int = Field(default=300, ge=1, le=36000)
    planned_pub_hour: int = Field(default=19, ge=0, le=23)
    predicted_prob: float = Field(default=0.0, ge=0.0, le=1.0)
    reference_bvid: str = Field(default="")
    reference_title: str = Field(default="")
    ai_notes: str = Field(default="")
    status: str = Field(default="待拍")


class DraftUpdateRequest(BaseModel):
    title: Optional[str] = None
    tname: Optional[str] = None
    planned_duration: Optional[int] = None
    planned_pub_hour: Optional[int] = None
    predicted_prob: Optional[float] = None
    reference_bvid: Optional[str] = None
    reference_title: Optional[str] = None
    ai_notes: Optional[str] = None
    status: Optional[str] = None


class SchedulerConfigRequest(BaseModel):
    enabled: bool = Field(default=False)
    interval_minutes: int = Field(default=60, ge=5, le=1440)


BV_REGEX = re.compile(r"(?i:bv)([0-9A-Za-z]{10})")


def _extract_bvid(raw: str) -> str:
    m = BV_REGEX.search((raw or "").strip())
    return ("BV" + m.group(1)) if m else ""


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# AI 结构化数据包：样本库名称解析 + 目标视频（竞品 BV）与热评情感
# ---------------------------------------------------------------------------
_AI_SENTIMENT_CACHE: Dict[str, Dict[str, Any]] = {}


def _ai_dataset_name(dataset_id: int) -> str:
    if int(dataset_id) == 0:
        return "全部样本库合并视图"
    ds = get_dataset_by_id(DB_PATH, int(dataset_id))
    return (ds or {}).get("name") or f"样本库#{dataset_id}"


def _ai_comment_sentiment(bvid: str, aid: int) -> Optional[Dict[str, Any]]:
    """尽力获取目标视频热评情感（带内存缓存，失败时静默返回 None，不影响数据包生成）。"""
    if bvid in _AI_SENTIMENT_CACHE:
        return _AI_SENTIMENT_CACHE[bvid]
    if not aid:
        return None
    try:
        raw = fetch_video_comments(int(aid), max_count=50)
        if not raw.get("ok") or not raw.get("comments"):
            return None
        res = analyze_comments_sentiment(raw["comments"])
        if res.get("available", True):
            _AI_SENTIMENT_CACHE[bvid] = res
            return res
    except Exception:
        return None
    return None


def _ai_target_for_bvid(bvid: Optional[str], dataset_id: int, with_comments: bool = True):
    if not bvid or not _extract_bvid(bvid):
        return None, None
    try:
        comp = _analyze_competitor_core(bvid, refresh=False, dataset_id=dataset_id)
    except HTTPException:
        return None, None
    sentiment = None
    if with_comments:
        sentiment = _ai_comment_sentiment(comp["video"].get("bvid", ""), int(comp["video"].get("aid") or 0))
    return comp, sentiment


def _build_ai_packet(
    dataset_id: int,
    tname: Optional[str],
    bvid: Optional[str] = None,
    draft: Optional[Dict[str, Any]] = None,
    with_comments: bool = True,
) -> Dict[str, Any]:
    svc = ml_manager.get(dataset_id)
    scope_tname = None if (not tname or tname == "全部") else tname
    target, sentiment = _ai_target_for_bvid(bvid, dataset_id, with_comments=with_comments)
    if target is None and draft and (draft.get("title") or "").strip():
        target = {
            "bvid": "（用户拟定选题）",
            "is_draft": True,
            "title": draft["title"].strip(),
            "tname": scope_tname or "未指定",
            "duration": int(draft.get("duration") or 0),
            "pub_hour": int(draft.get("pub_hour") or 19),
            "view": 0,
            "keywords": [],
            "vs_category_strengths": [],
            "vs_category_weaknesses": [],
        }
        pred = draft.get("prediction")
        if pred:
            target["vs_category_strengths"] = [
                f"模型预判综合爆款潜力 {round(float(pred.get('combined_prob', 0)) * 100, 1)}%（{pred.get('predicted_level', '')}）"
            ]
    return build_ai_context_packet(
        svc,
        _ai_dataset_name(dataset_id),
        tname=scope_tname,
        target_video=target,
        comment_sentiment=sentiment,
    )



def _analyze_competitor_core(
    bvid_input: str,
    refresh: bool = False,
    dataset_id: int = 1,
) -> Dict[str, Any]:
    """
    核心五维竞品雷达拆解（与热评情感分析彻底解耦，确保 <1s 极速返回，永不被评论限流拖垮）。
    """
    bvid = _extract_bvid(bvid_input)
    if not bvid:
        raise HTTPException(
            status_code=400,
            detail="请输入有效的 B站 BV 号（如 BV1MN4y177PB）或完整视频链接（https://www.bilibili.com/video/BV...）。",
        )

    ds_id = int(dataset_id if dataset_id is not None else 1)
    write_ds = ds_id if ds_id > 0 else DEFAULT_DATASET_ID

    video_row = None
    if not refresh:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        try:
            if ds_id > 0:
                r = conn.execute(
                    "SELECT * FROM videos WHERE dataset_id = ? AND bvid = ? LIMIT 1",
                    (ds_id, bvid),
                ).fetchone()
                if r:
                    video_row = dict(r)
            if video_row is None:
                r = conn.execute(
                    "SELECT * FROM videos WHERE bvid = ? ORDER BY dataset_id ASC, view DESC LIMIT 1",
                    (bvid,),
                ).fetchone()
                if r:
                    video_row = dict(r)
        finally:
            conn.close()

    fetched_live = False
    if video_row is None:
        live_res = fetch_single_video_detailed(bvid, DB_PATH, dataset_id=write_ds)
        if not live_res.get("ok"):
            raise HTTPException(
                status_code=int(live_res.get("status_code") or 404),
                detail=live_res.get("message") or f"未能从 B站获取到视频 {bvid}。",
            )
        video_row = live_res["video"]
        fetched_live = True
        ml_manager.invalidate(write_ds)

    svc = ml_manager.get(ds_id)
    df = svc.df
    if df.empty and ds_id != DEFAULT_DATASET_ID:
        # 当前独立样本库为空时，自动回退用默认总样本库做对标基准
        svc = ml_manager.get(DEFAULT_DATASET_ID)
        df = svc.df

    tname = video_row.get("tname") or "其他"
    vid_view = int(_safe_float(video_row.get("view"), 0))
    vid_like = int(_safe_float(video_row.get("like"), 0))
    vid_coin = int(_safe_float(video_row.get("coin"), 0))
    vid_fav = int(_safe_float(video_row.get("favorite"), 0))
    vid_dm = int(_safe_float(video_row.get("danmaku"), 0))
    vid_reply = int(_safe_float(video_row.get("reply"), 0))

    vid_like_r = _safe_float(video_row.get("like_rate"), (vid_like / vid_view) if vid_view > 0 else 0.0)
    vid_coin_r = _safe_float(video_row.get("coin_rate"), (vid_coin / vid_view) if vid_view > 0 else 0.0)
    vid_fav_r = _safe_float(video_row.get("favorite_rate"), (vid_fav / vid_view) if vid_view > 0 else 0.0)
    vid_inter_r = ((vid_dm + vid_reply) / vid_view) if vid_view > 0 else 0.0

    if not df.empty:
        cat_df = df[df["tname"] == tname]
        if len(cat_df) >= 3:
            bench_df = cat_df
            bench_scope = f"「{tname}」同分区均值（{len(cat_df)}条样本）"
        else:
            bench_df = df
            bench_scope = f"当前样本库均值（{len(df)}条样本）"

        avg_view = _safe_float(bench_df["view"].mean(), max(1.0, float(vid_view)))
        avg_like_r = _safe_float(bench_df["like_rate"].mean(), 0.05)
        avg_coin_r = _safe_float(bench_df["coin_rate"].mean(), 0.02)
        avg_fav_r = _safe_float(bench_df["favorite_rate"].mean(), 0.02)
        avg_inter_r = _safe_float(
            ((bench_df["danmaku"] + bench_df["reply"]) / bench_df["view"].replace(0, 1)).mean(),
            0.005,
        )

        max_log_v = max(_safe_float(df["view"].apply(lambda x: math.log10(max(1, x))).quantile(0.98), 6.0), 6.0)
        min_log_v = min(_safe_float(df["view"].apply(lambda x: math.log10(max(1, x))).quantile(0.02), 4.5), 4.5)
        p95_like = max(_safe_float(df["like_rate"].quantile(0.95), 0.08), 0.05)
        p95_coin = max(_safe_float(df["coin_rate"].quantile(0.95), 0.05), 0.03)
        p95_fav = max(_safe_float(df["favorite_rate"].quantile(0.95), 0.05), 0.03)
        p95_inter = max(
            _safe_float(((df["danmaku"] + df["reply"]) / df["view"].replace(0, 1)).quantile(0.95), 0.015),
            0.01,
        )
    else:
        bench_scope = "单视频参考基准"
        avg_view, avg_like_r, avg_coin_r, avg_fav_r, avg_inter_r = (
            max(1.0, float(vid_view)), max(0.05, vid_like_r), max(0.02, vid_coin_r), max(0.02, vid_fav_r), max(0.005, vid_inter_r)
        )
        max_log_v, min_log_v = 7.0, 4.0
        p95_like, p95_coin, p95_fav, p95_inter = 0.12, 0.08, 0.06, 0.02

    def norm_log_view(v: float) -> float:
        lv = math.log10(max(1.0, _safe_float(v, 1.0)))
        score = (lv - min_log_v) / max(0.5, (max_log_v - min_log_v)) * 100.0
        return round(max(5.0, min(100.0, score)), 1)

    def norm_rate(val: float, cap: float) -> float:
        return round(max(0.0, min(100.0, (_safe_float(val, 0.0) / max(cap, 1e-6)) * 100.0)), 1)

    video_radar = [
        norm_log_view(vid_view),
        norm_rate(vid_like_r, p95_like),
        norm_rate(vid_coin_r, p95_coin),
        norm_rate(vid_fav_r, p95_fav),
        norm_rate(vid_inter_r, p95_inter),
    ]
    avg_radar = [
        norm_log_view(avg_view),
        norm_rate(avg_like_r, p95_like),
        norm_rate(avg_coin_r, p95_coin),
        norm_rate(avg_fav_r, p95_fav),
        norm_rate(avg_inter_r, p95_inter),
    ]

    dim_names = ["播放规模", "点赞率", "投币率", "收藏率", "弹幕评论互动"]
    strengths: List[str] = []
    weaknesses: List[str] = []
    comparisons = [
        ("播放规模", float(vid_view), avg_view, f"播放量 {vid_view/10000:.1f}万 vs 基准 {avg_view/10000:.1f}万"),
        ("点赞率", vid_like_r, avg_like_r, f"点赞率 {vid_like_r*100:.2f}% vs 基准 {avg_like_r*100:.2f}%"),
        ("投币率", vid_coin_r, avg_coin_r, f"投币率 {vid_coin_r*100:.2f}% vs 基准 {avg_coin_r*100:.2f}%"),
        ("收藏率", vid_fav_r, avg_fav_r, f"收藏率 {vid_fav_r*100:.2f}% vs 基准 {avg_fav_r*100:.2f}%"),
        ("弹幕评论互动", vid_inter_r, avg_inter_r, f"互动率 {vid_inter_r*100:.2f}% vs 基准 {avg_inter_r*100:.2f}%"),
    ]
    for name, val, base, desc in comparisons:
        if base > 0 and val >= base * 1.1:
            strengths.append(f"{name}表现突出：{desc}（领先均值 {((val/max(base,1e-9))-1)*100:.0f}%）")
        elif base > 0 and val < base * 0.85:
            weaknesses.append(f"{name}相对偏弱：{desc}（低于均值 {(1-(val/max(base,1e-9)))*100:.0f}%）")

    if not strengths:
        strengths.append("各项核心指标与同赛道热门均值基本持平，属于稳健发挥型内容。")
    if not weaknesses:
        weaknesses.append("五维核心指标均达到或超过同赛道均值，无明显短板，属于标杆级爆款。")

    keywords = [k for k in str(video_row.get("keywords") or "").split(",") if k.strip()]
    sim_res = svc.recommend_similar(
        query=video_row.get("title", ""),
        top_k=5,
        fallback_tname=tname,
        exclude_bvid=bvid,
    )
    similar_videos = sim_res.get("items", [])[:5]
    aid_val = int(_safe_float(video_row.get("aid"), 0))

    return {
        "fetched_live": fetched_live,
        "dataset_id": ds_id,
        "benchmark_scope": bench_scope,
        "baseline_label": bench_scope,
        "video": {
            "bvid": bvid,
            "aid": aid_val,
            "title": video_row.get("title", ""),
            "tname": tname,
            "author": video_row.get("author", ""),
            "duration": int(_safe_float(video_row.get("duration"), 0)),
            "pub_datetime": video_row.get("pub_datetime", ""),
            "pub_hour": int(_safe_float(video_row.get("pub_hour"), 12)),
            "view": vid_view,
            "like": vid_like,
            "coin": vid_coin,
            "favorite": vid_fav,
            "danmaku": vid_dm,
            "reply": vid_reply,
            "like_rate": round(vid_like_r, 4),
            "coin_rate": round(vid_coin_r, 4),
            "favorite_rate": round(vid_fav_r, 4),
            "interact_rate": round(vid_inter_r, 4),
            "keywords_list": keywords,
            "url": f"https://www.bilibili.com/video/{bvid}",
        },
        "raw_metrics": {
            "view": vid_view,
            "like_rate": round(vid_like_r * 100, 2),
            "coin_rate": round(vid_coin_r * 100, 2),
            "favorite_rate": round(vid_fav_r * 100, 2),
            "interact_rate": round(vid_inter_r * 100, 2),
        },
        "avg_metrics": {
            "view": int(round(avg_view)),
            "like_rate": round(avg_like_r * 100, 2),
            "coin_rate": round(avg_coin_r * 100, 2),
            "favorite_rate": round(avg_fav_r * 100, 2),
            "interact_rate": round(avg_inter_r * 100, 2),
        },
        "radar_indicators": [{"name": n, "max": 100} for n in dim_names],
        "video_radar": video_radar,
        "avg_radar": avg_radar,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "keywords": keywords,
        "similar_videos": similar_videos,
    }


@app.get("/api/health")
def health_check(dataset_id: int = Query(1, ge=0)):
    svc = ml_manager.get(dataset_id)
    ds_meta = list_datasets_with_stats(DB_PATH)
    return {
        "status": "ok",
        "dataset_id": dataset_id,
        "total_videos": int(len(svc.df)),
        "categories_count": int(svc.df["tname"].nunique()) if not svc.df.empty else 0,
        "datasets_count": ds_meta["total"],
        "total_unique_videos": ds_meta["total_unique_videos"],
    }


# ------------------------------------------------------------------
# 独立样本库管理（多样本库隔离、重命名、合并、导出、删除）
# ------------------------------------------------------------------

@app.get("/api/datasets")
def get_datasets():
    return list_datasets_with_stats(DB_PATH)


@app.post("/api/datasets")
def create_dataset_endpoint(req: DatasetCreateRequest):
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="样本库名称不能为空。")
    try:
        ds = create_dataset(DB_PATH, name=name, description=req.description, source_type="manual", auto_suffix=False)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail=f"样本库「{name}」已存在，请换一个名称。")
    return {"message": "样本库创建成功", "dataset": ds}


@app.put("/api/datasets/{dataset_id}")
def update_dataset_endpoint(dataset_id: int, req: DatasetUpdateRequest):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        existing = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="样本库不存在。")
        new_name = req.name.strip() if req.name is not None else existing["name"]
        if not new_name:
            raise HTTPException(status_code=400, detail="样本库名称不能为空。")
        new_desc = req.description.strip() if req.description is not None else existing["description"]
        try:
            conn.execute(
                "UPDATE datasets SET name = ?, description = ? WHERE id = ?",
                (new_name, new_desc, dataset_id),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail=f"样本库「{new_name}」已存在，请换一个名称。")
        updated = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        return {"message": "样本库已更新", "dataset": dict(updated)}
    finally:
        conn.close()


@app.delete("/api/datasets/{dataset_id}")
def delete_dataset_endpoint(dataset_id: int):
    if dataset_id == DEFAULT_DATASET_ID:
        raise HTTPException(status_code=400, detail="默认总样本库受保护，不可删除。")
    conn = sqlite3.connect(DB_PATH)
    try:
        ensure_all_tables(conn)
        existing = conn.execute("SELECT id, name, is_default FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="样本库不存在。")
        if existing[2]:
            raise HTTPException(status_code=400, detail="默认总样本库受保护，不可删除。")
        deleted_videos = conn.execute("DELETE FROM videos WHERE dataset_id = ?", (dataset_id,)).rowcount
        conn.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))
        conn.commit()
    finally:
        conn.close()
    ml_manager.invalidate(dataset_id)
    return {"message": f"已删除样本库「{existing[1]}」及其 {deleted_videos} 条视频", "deleted_videos": deleted_videos}


@app.post("/api/datasets/{dataset_id}/merge")
def merge_dataset_endpoint(dataset_id: int, req: DatasetMergeRequest):
    target_id = int(req.target_dataset_id or DEFAULT_DATASET_ID)
    if dataset_id == target_id:
        raise HTTPException(status_code=400, detail="源样本库与目标样本库不能相同。")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        src_ds = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        dst_ds = conn.execute("SELECT * FROM datasets WHERE id = ?", (target_id,)).fetchone()
        if not src_ds:
            raise HTTPException(status_code=404, detail="源样本库不存在。")
        if not dst_ds:
            raise HTTPException(status_code=404, detail="目标样本库不存在。")

        before = conn.execute("SELECT COUNT(*) FROM videos WHERE dataset_id = ?", (target_id,)).fetchone()[0]
        src_count = conn.execute("SELECT COUNT(*) FROM videos WHERE dataset_id = ?", (dataset_id,)).fetchone()[0]

        field_cols = ", ".join(FIELDS)
        update_cols = ", ".join(f"{f}=excluded.{f}" for f in FIELDS if f != "bvid")
        conn.execute(
            f"""
            INSERT INTO videos (dataset_id, {field_cols})
            SELECT ?, {field_cols} FROM videos WHERE dataset_id = ?
            ON CONFLICT(dataset_id, bvid) DO UPDATE SET {update_cols}
            """,
            (target_id, dataset_id),
        )
        deleted_source = False
        if req.delete_source and dataset_id != DEFAULT_DATASET_ID and not src_ds["is_default"]:
            conn.execute("DELETE FROM videos WHERE dataset_id = ?", (dataset_id,))
            conn.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))
            deleted_source = True
        conn.commit()
        after = conn.execute("SELECT COUNT(*) FROM videos WHERE dataset_id = ?", (target_id,)).fetchone()[0]
    finally:
        conn.close()

    ml_manager.invalidate(target_id)
    if deleted_source:
        ml_manager.invalidate(dataset_id)

    return {
        "message": f"已将「{src_ds['name']}」的 {src_count} 条视频合并至「{dst_ds['name']}」（去重新增 {max(0, after - before)} 条）",
        "merged_count": src_count,
        "newly_added": max(0, after - before),
        "target_total": after,
        "deleted_source": deleted_source,
    }


@app.get("/api/datasets/{dataset_id}/export")
def export_dataset_csv(dataset_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        if dataset_id == 0:
            ds_name = "全部样本库合并视图"
            rows = conn.execute(
                f"SELECT {', '.join(FIELDS)} FROM videos GROUP BY bvid ORDER BY MAX(view) DESC"
            ).fetchall()
        else:
            ds = conn.execute("SELECT name FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
            if not ds:
                raise HTTPException(status_code=404, detail="样本库不存在。")
            ds_name = ds["name"]
            rows = conn.execute(
                f"SELECT {', '.join(FIELDS)} FROM videos WHERE dataset_id = ? ORDER BY view DESC",
                (dataset_id,),
            ).fetchall()
    finally:
        conn.close()

    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8-SIG BOM for Excel
    writer = csv.DictWriter(buf, fieldnames=FIELDS)
    writer.writeheader()
    for r in rows:
        writer.writerow({k: r[k] for k in FIELDS})
    csv_bytes = buf.getvalue().encode("utf-8")

    safe_name = re.sub(r'[\\/:*?"<>|]+', "_", ds_name).strip() or f"dataset_{dataset_id}"
    filename = f"{safe_name}.csv"
    headers = {
        "Content-Disposition": f"attachment; filename=dataset_{dataset_id}.csv; filename*=UTF-8''{quote(filename)}"
    }
    return StreamingResponse(io.BytesIO(csv_bytes), media_type="text/csv; charset=utf-8", headers=headers)


@app.get("/api/categories")
def get_categories(dataset_id: int = Query(1, ge=0)):
    svc = ml_manager.get(dataset_id)
    if svc.df.empty:
        return {"total": 0, "items": [], "categories": []}
    counts = svc.df["tname"].value_counts()
    items = [{"tname": str(k), "count": int(v)} for k, v in counts.items()]
    return {"total": len(items), "items": items, "categories": items}


@app.get("/api/videos")
def list_videos(
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
    tname: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    sort_by: str = Query("view"),
    order: str = Query("desc"),
    dataset_id: int = Query(1, ge=0),
):
    allowed_sort = {"view", "like", "coin", "favorite", "like_rate", "coin_rate", "favorite_rate", "pubdate", "duration"}
    sort_col = sort_by if sort_by in allowed_sort else "view"
    sort_dir = "ASC" if order.lower() == "asc" else "DESC"

    where_clauses, params = [], []
    if dataset_id > 0:
        where_clauses.append("dataset_id = ?")
        params.append(dataset_id)
    if tname and tname != "全部":
        where_clauses.append("tname = ?")
        params.append(tname)
    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        where_clauses.append("(title LIKE ? OR author LIKE ? OR keywords LIKE ? OR tname LIKE ? OR bvid LIKE ?)")
        params.extend([kw, kw, kw, kw, kw])

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        if dataset_id == 0:
            # 合并视图按 bvid 去重
            total = conn.execute(f"SELECT COUNT(DISTINCT bvid) FROM videos {where_sql}", params).fetchone()[0]
            offset = (page - 1) * page_size
            rows = conn.execute(
                f"""
                SELECT * FROM videos
                WHERE id IN (
                    SELECT id FROM (
                        SELECT id, ROW_NUMBER() OVER (PARTITION BY bvid ORDER BY view DESC, id DESC) AS rn
                        FROM videos {where_sql}
                    ) WHERE rn = 1
                )
                ORDER BY {sort_col} {sort_dir} LIMIT ? OFFSET ?
                """,
                params + [page_size, offset],
            ).fetchall()
        else:
            total = conn.execute(f"SELECT COUNT(*) FROM videos {where_sql}", params).fetchone()[0]
            offset = (page - 1) * page_size
            rows = conn.execute(
                f"SELECT * FROM videos {where_sql} ORDER BY {sort_col} {sort_dir} LIMIT ? OFFSET ?",
                params + [page_size, offset],
            ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["keywords_list"] = [k for k in str(d.get("keywords") or "").split(",") if k.strip()]
            d["url"] = f"https://www.bilibili.com/video/{d['bvid']}"
            items.append(d)
    finally:
        conn.close()

    return {"total": total, "page": page, "page_size": page_size, "dataset_id": dataset_id, "items": items}


@app.post("/api/crawl")
def trigger_crawl(req: Optional[CrawlRequest] = Body(default=None)):
    req = req or CrawlRequest()
    if req.save_mode == "new_dataset":
        auto_name = (req.new_dataset_name or "").strip() or f"热门榜单_{datetime.now().strftime('%m%d_%H%M')}"
        ds = create_dataset(DB_PATH, name=auto_name, description="热门榜单增量采集样本库", source_type="ranking", auto_suffix=True)
        target_ds_id, target_ds_name = ds["id"], ds["name"]
    else:
        ds = get_dataset_by_id(DB_PATH, req.dataset_id) or get_dataset_by_id(DB_PATH, DEFAULT_DATASET_ID)
        target_ds_id, target_ds_name = ds["id"], ds["name"]

    result = run_incremental_crawl(DB_PATH, dataset_id=target_ds_id)
    ml_manager.invalidate(target_ds_id)
    scheduler_state["last_run_at"] = result.get("updated_at")
    scheduler_state["last_result"] = result
    return {
        "message": f"已采集并保存至样本库「{target_ds_name}」",
        "target_dataset_id": target_ds_id,
        "target_dataset_name": target_ds_name,
        **result,
    }


def _run_custom_crawl_worker(
    task_id: str,
    req: CustomCrawlRequest,
    target_dataset_id: int,
    target_dataset_name: str,
):
    def on_progress(info: Dict[str, Any]):
        now_ts = time.time()
        with crawl_lock:
            if crawl_state.get("task_id") != task_id:
                return
            crawl_meta["last_updated_ts"] = now_ts
            crawl_state.update({
                "fetched_count": info["fetched_count"],
                "inserted_count": info["inserted_count"],
                "target_count": info["target_count"],
                "percent": info["percent"],
                "current_keyword": info["current_keyword"],
                "current_page": info["current_page"],
                "current_window": info["current_window"],
                "status_detail": info.get("status_detail", info.get("message", "")),
                "message": info.get("message", ""),
                "rate_limit_hits": info.get("rate_limit_hits", 0),
                "filtered_out_count": info.get("filtered_out_count", 0),
                "elapsed_seconds": info.get("elapsed_seconds", round(max(0.0, now_ts - crawl_meta["started_ts"]), 1)),
                "last_updated_at": info.get("last_updated_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            })

    final_update: Dict[str, Any] = {}
    try:
        result = crawl_custom_range(
            start_date=req.start_date,
            end_date=req.end_date,
            target_count=req.target_count,
            keywords=req.keywords,
            order=req.order,
            speed_mode=req.speed_mode,
            strict_relevance=req.strict_relevance,
            dataset_id=target_dataset_id,
            db_path=DB_PATH,
            stop_event=crawl_stop_event,
            progress_callback=on_progress,
        )
        if result.get("fetched_count", 0) > 0:
            ml_manager.invalidate(target_dataset_id)
        finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        stopped = bool(result.get("stopped"))
        rate_limited = bool(result.get("rate_limited"))
        status = result.get("status", "completed")
        inserted = result.get("inserted_count", 0)
        fetched = result.get("fetched_count", 0)
        total_videos = result.get("total_videos", 0)

        if rate_limited:
            msg = f"检测到 B站频率限制，已自动安全保存 {inserted} 条视频至「{target_dataset_name}」，建议等待 1–2 分钟后再继续采集。"
            detail = f"触发限流并已安全保存至「{target_dataset_name}」（本次抓取 {fetched} 条，新增 {inserted} 条）"
            pct = min(100.0, round(fetched / max(1, req.target_count) * 100, 1))
        elif stopped:
            msg = f"已手动停止，已保存 {inserted} 条视频至「{target_dataset_name}」（该库当前共 {total_videos} 条）。"
            detail = f"已手动停止（保存至「{target_dataset_name}」，新增 {inserted} 条）"
            pct = min(100.0, round(fetched / max(1, req.target_count) * 100, 1))
        else:
            msg = f"采集完成！已保存 {inserted} 条视频至样本库「{target_dataset_name}」（该库当前共 {total_videos} 条）。"
            detail = f"采集完成（目标样本库：{target_dataset_name}，新增 {inserted} 条）"
            pct = 100.0

        final_update = {
            "running": False,
            "status": status,
            "fetched_count": fetched,
            "inserted_count": inserted,
            "percent": pct,
            "finished_at": finished_at,
            "last_updated_at": finished_at,
            "elapsed_seconds": result.get("elapsed_seconds", round(max(0.0, time.time() - crawl_meta["started_ts"]), 1)),
            "rate_limit_hits": result.get("rate_limit_hits", 0),
            "filtered_out_count": result.get("filtered_out_count", 0),
            "stopped": stopped,
            "total_videos": total_videos,
            "target_dataset_id": target_dataset_id,
            "target_dataset_name": target_dataset_name,
            "status_detail": detail,
            "message": msg,
        }
    except Exception as exc:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        final_update = {
            "running": False,
            "status": "error",
            "finished_at": now_str,
            "last_updated_at": now_str,
            "elapsed_seconds": round(max(0.0, time.time() - crawl_meta["started_ts"]), 1),
            "status_detail": f"采集异常中止：{exc}",
            "message": f"采集异常中止：{exc}",
        }
    finally:
        now_ts = time.time()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with crawl_lock:
            if crawl_state.get("task_id") == task_id:
                crawl_meta["last_updated_ts"] = now_ts
                if final_update:
                    crawl_state.update(final_update)
                crawl_state["running"] = False
                if not crawl_state.get("finished_at"):
                    crawl_state["finished_at"] = now_str
                crawl_state["last_updated_at"] = now_str


@app.post("/api/crawl/custom")
def start_custom_crawl(req: CustomCrawlRequest):
    try:
        datetime.strptime(req.start_date, "%Y-%m-%d")
        datetime.strptime(req.end_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式须为 YYYY-MM-DD")

    speed_mode = "safe" if str(req.speed_mode).lower() == "safe" else "standard"
    save_mode = "existing_dataset" if req.save_mode == "existing_dataset" else "new_dataset"
    now_ts = time.time()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with crawl_lock:
        _recover_stale_crawl_if_needed()
        if crawl_state["running"]:
            raise HTTPException(status_code=409, detail="当前已有自定义采集任务正在运行，请等待完成或先点击停止。")

        # 决定目标样本库（默认单独保存为新样本库，避免污染默认总样本库）
        if save_mode == "new_dataset":
            custom_name = (req.new_dataset_name or "").strip()
            if not custom_name:
                kws = [k.strip() for k in (req.keywords or []) if k and k.strip()]
                prefix = "".join(kws[:2])[:12] if kws else "全赛道"
                custom_name = f"{prefix}_{datetime.now().strftime('%m%d_%H%M')}"
            desc = f"自定义采集：{req.start_date} ~ {req.end_date}（目标 {req.target_count} 条）"
            ds = create_dataset(DB_PATH, name=custom_name, description=desc, source_type="custom", auto_suffix=True)
            target_ds_id, target_ds_name = ds["id"], ds["name"]
        else:
            ds = get_dataset_by_id(DB_PATH, req.dataset_id)
            if not ds:
                raise HTTPException(status_code=404, detail=f"目标样本库（ID={req.dataset_id}）不存在。")
            target_ds_id, target_ds_name = ds["id"], ds["name"]

        task_id = uuid.uuid4().hex[:10]
        crawl_stop_event.clear()
        crawl_meta["started_ts"] = now_ts
        crawl_meta["last_updated_ts"] = now_ts
        crawl_state.update({
            "running": True,
            "status": "running",
            "task_id": task_id,
            "mode": "custom",
            "speed_mode": speed_mode,
            "fetched_count": 0,
            "inserted_count": 0,
            "target_count": req.target_count,
            "percent": 0.0,
            "current_keyword": (req.keywords[0] if req.keywords else DEFAULT_SEARCH_KEYWORDS[0]),
            "current_page": 0,
            "current_window": f"{req.start_date} ~ {req.end_date}",
            "started_at": now_str,
            "finished_at": None,
            "last_updated_at": now_str,
            "elapsed_seconds": 0.0,
            "rate_limit_hits": 0,
            "filtered_out_count": 0,
            "strict_relevance": bool(req.strict_relevance),
            "order": req.order,
            "target_dataset_id": target_ds_id,
            "target_dataset_name": target_ds_name,
            "status_detail": f"任务已启动，目标样本库「{target_ds_name}」，正在初始化会话...",
            "message": f"任务已启动，采集结果将保存至「{target_ds_name}」...",
            "stopped": False,
        })

    t = threading.Thread(
        target=_run_custom_crawl_worker,
        args=(task_id, req, target_ds_id, target_ds_name),
        daemon=True,
    )
    t.start()
    return {
        "task_id": task_id,
        "status": "started",
        "target_dataset_id": target_ds_id,
        "target_dataset_name": target_ds_name,
        "state": dict(crawl_state),
    }


@app.get("/api/crawl/status")
def get_crawl_status():
    with crawl_lock:
        _recover_stale_crawl_if_needed()
        snapshot = dict(crawl_state)
        if snapshot.get("running") and crawl_meta["started_ts"] > 0:
            snapshot["elapsed_seconds"] = round(max(0.0, time.time() - crawl_meta["started_ts"]), 1)
        return snapshot


@app.post("/api/crawl/stop")
def stop_custom_crawl():
    with crawl_lock:
        _recover_stale_crawl_if_needed()
        if not crawl_state["running"]:
            return {"status": "idle", "message": "当前没有正在运行的采集任务。", "state": dict(crawl_state)}
        crawl_stop_event.set()
        crawl_meta["last_updated_ts"] = time.time()
        crawl_state["status_detail"] = "正在停止采集并刷盘保存已采集数据..."
        crawl_state["message"] = "正在停止采集并保存已采集数据..."
        return {"status": "stopping", "message": "已发送停止信号，正在安全保存已采集数据。", "state": dict(crawl_state)}


@app.get("/api/dashboard")
def get_dashboard(
    tname: Optional[str] = Query(None),
    dataset_id: int = Query(1, ge=0),
):
    svc = ml_manager.get(dataset_id)
    df = svc.df
    if df.empty:
        return {
            "dataset_id": dataset_id,
            "kpis": {
                "total_videos": 0,
                "all_videos": 0,
                "categories_count": 0,
                "avg_view": 0,
                "avg_like_rate": 0.0,
                "avg_tri_rate": 0.0,
                "avg_duration": 0,
                "top_category": "暂无",
            },
            "category_stats": [],
            "hourly_stats": [{"hour": h, "label": f"{h:02d}:00", "count": 0, "avg_view": 0} for h in range(24)],
            "duration_stats": [],
            "hot_keywords": [],
        }

    sub = df[df["tname"] == tname] if (tname and tname != "全部") else df
    if sub.empty:
        sub = df

    kpis = {
        "total_videos": int(len(sub)),
        "all_videos": int(len(df)),
        "categories_count": int(df["tname"].nunique()),
        "avg_view": int(_safe_float(sub["view"].mean(), 0)),
        "avg_like_rate": round(_safe_float(sub["like_rate"].mean(), 0) * 100, 2),
        "avg_tri_rate": round(_safe_float((sub["like_rate"] + sub["coin_rate"] + sub["favorite_rate"]).mean(), 0) * 100, 2),
        "avg_duration": int(_safe_float(sub["duration"].mean(), 0)),
        "top_category": str(df["tname"].value_counts().index[0]),
    }

    cat_agg = (
        df.groupby("tname")
        .agg(count=("bvid", "count"), avg_view=("view", "mean"), avg_like_rate=("like_rate", "mean"),
             avg_coin_rate=("coin_rate", "mean"), avg_fav_rate=("favorite_rate", "mean"))
        .reset_index().sort_values("count", ascending=False).head(12)
    )
    category_stats = [
        {"tname": r.tname, "count": int(r.count), "avg_view": int(_safe_float(r.avg_view, 0)),
         "like_rate": round(_safe_float(r.avg_like_rate, 0) * 100, 2),
         "tri_rate": round((_safe_float(r.avg_like_rate, 0) + _safe_float(r.avg_coin_rate, 0) + _safe_float(r.avg_fav_rate, 0)) * 100, 2)}
        for r in cat_agg.itertuples()
    ]

    hour_map = sub.groupby("pub_hour").agg(count=("bvid", "count"), avg_view=("view", "mean")).to_dict("index")
    hourly_stats = [
        {"hour": h, "label": f"{h:02d}:00", "count": int(hour_map.get(h, {}).get("count", 0)),
         "avg_view": int(_safe_float(hour_map.get(h, {}).get("avg_view", 0), 0))}
        for h in range(24)
    ]

    bins = [0, 60, 180, 300, 600, 1200, 999999]
    labels = ["1分钟内", "1-3分钟", "3-5分钟", "5-10分钟", "10-20分钟", "20分钟以上"]
    sub_dur = sub.copy()
    sub_dur["dur_bucket"] = pd.cut(sub_dur["duration"], bins=bins, labels=labels, right=True)
    dur_agg = sub_dur.groupby("dur_bucket", observed=False).agg(count=("bvid", "count"), avg_view=("view", "mean"))
    duration_stats = [
        {"bucket": str(bucket), "count": int(row["count"]),
         "avg_view": int(row["avg_view"]) if pd.notna(row["avg_view"]) else 0}
        for bucket, row in dur_agg.iterrows()
    ]

    return {
        "dataset_id": dataset_id,
        "kpis": kpis,
        "category_stats": category_stats,
        "hourly_stats": hourly_stats,
        "duration_stats": duration_stats,
        "hot_keywords": svc.get_hot_keywords(tname=tname, top_k=25),
    }


@app.get("/api/model/metrics")
def model_metrics(dataset_id: int = Query(1, ge=0)):
    return ml_manager.get(dataset_id).get_model_metrics()


@app.post("/api/model/predict")
def model_predict(req: PredictRequest):
    return ml_manager.get(req.dataset_id).predict_video(
        tname=req.tname, duration=req.duration, pub_hour=req.pub_hour, title=req.title, desc=req.desc
    )


@app.get("/api/recommend")
def recommend_videos(
    query: str = Query(..., min_length=1),
    tname: Optional[str] = Query(None),
    top_k: int = Query(8, ge=1, le=20),
    dataset_id: int = Query(1, ge=0),
):
    return ml_manager.get(dataset_id).recommend_similar(query=query, tname=tname, top_k=top_k)


@app.get("/api/competitor/analyze")
def analyze_competitor(
    bvid: str = Query(..., min_length=4),
    refresh: bool = Query(False),
    dataset_id: int = Query(1, ge=0),
):
    return _analyze_competitor_core(bvid, refresh=refresh, dataset_id=dataset_id)


@app.get("/api/competitor/comments")
def get_competitor_comments(
    bvid: Optional[str] = Query(None),
    aid: Optional[int] = Query(None, gt=0),
    max_count: int = Query(50, ge=10, le=100),
):
    resolved_aid = int(aid or 0)
    if not resolved_aid and bvid:
        clean_bv = _extract_bvid(bvid)
        if clean_bv:
            conn = sqlite3.connect(DB_PATH)
            try:
                row = conn.execute("SELECT aid FROM videos WHERE bvid = ? AND aid > 0 LIMIT 1", (clean_bv,)).fetchone()
                if row and row[0]:
                    resolved_aid = int(row[0])
            finally:
                conn.close()
            if not resolved_aid:
                live = fetch_single_video_detailed(clean_bv, DB_PATH, dataset_id=DEFAULT_DATASET_ID)
                if live.get("ok"):
                    resolved_aid = int((live["video"] or {}).get("aid") or 0)

    if not resolved_aid:
        return {
            "available": False,
            "message": "未找到该视频的评论区标识（aid），暂无法加载热评。",
            "total_analyzed": 0,
            "total_reply_count": 0,
            "avg_score": 0.0,
            "positive_count": 0,
            "neutral_count": 0,
            "negative_count": 0,
            "positive_pct": 0.0,
            "neutral_pct": 0.0,
            "negative_pct": 0.0,
            "distribution": [],
            "keywords": [],
            "sample_comments": [],
        }

    raw = fetch_video_comments(resolved_aid, max_count=max_count)
    if not raw.get("ok"):
        return {
            "available": False,
            "message": raw.get("message", "暂无公开评论数据"),
            "total_analyzed": 0,
            "total_reply_count": raw.get("total_reply_count", 0),
            "avg_score": 0.0,
            "positive_count": 0,
            "neutral_count": 0,
            "negative_count": 0,
            "positive_pct": 0.0,
            "neutral_pct": 0.0,
            "negative_pct": 0.0,
            "distribution": [],
            "keywords": [],
            "sample_comments": [],
        }
    res = analyze_comments_sentiment(raw["comments"])
    res["total_reply_count"] = raw.get("total_reply_count", 0)
    return res


@app.post("/api/ai/advise")
def ai_advise(req: AiAdviseRequest):
    svc = ml_manager.get(req.dataset_id)
    tname = None if (not req.tname or req.tname == "全部") else req.tname
    prediction, similar_items = None, None
    if req.mode == "content_optimize" and req.title.strip():
        prediction = svc.predict_video(
            tname=tname or "日常", duration=req.duration, pub_hour=req.pub_hour, title=req.title
        )
        similar_items = svc.recommend_similar(query=req.title, tname=tname, top_k=5).get("items", [])

    draft = None
    if req.title.strip():
        draft = {"title": req.title, "duration": req.duration, "pub_hour": req.pub_hour, "prediction": prediction}
    packet = _build_ai_packet(req.dataset_id, req.tname, bvid=req.bvid, draft=draft)

    return generate_advice(
        mode=req.mode, tname=req.tname,
        title=req.title, duration=req.duration, pub_hour=req.pub_hour, prediction=prediction,
        similar_items=similar_items, question=req.question, api_key=req.api_key,
        base_url=req.base_url, model=req.model, context_packet=packet,
    )


@app.post("/api/ai/chat")
def ai_chat(req: AiChatRequest):
    packet = _build_ai_packet(req.dataset_id, req.tname, bvid=req.bvid)
    return generate_chat_reply(
        messages=[m.model_dump() for m in req.messages],
        tname=req.tname,
        api_key=req.api_key,
        base_url=req.base_url,
        model=req.model,
        context_packet=packet,
    )


@app.get("/api/ai/context-preview")
def ai_context_preview(
    dataset_id: int = Query(1, ge=0),
    tname: Optional[str] = Query(None),
    bvid: Optional[str] = Query(None),
    with_comments: bool = Query(True),
):
    """返回当前样本库 / 分区 / 目标视频将要发给 AI 的结构化 JSON 数据包。"""
    packet = _build_ai_packet(dataset_id, tname, bvid=bvid, with_comments=with_comments)
    return {
        "dataset_id": dataset_id,
        "tname": tname or "全部",
        "bvid": bvid or "",
        "context_packet": packet,
    }


@app.get("/api/drafts")
def list_drafts(status: Optional[str] = Query(None)):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        if status and status != "全部":
            rows = conn.execute(
                "SELECT * FROM topic_drafts WHERE status = ? ORDER BY updated_at DESC, id DESC", (status,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM topic_drafts ORDER BY updated_at DESC, id DESC").fetchall()
        return {"total": len(rows), "items": [dict(r) for r in rows]}
    finally:
        conn.close()


@app.post("/api/drafts")
def create_draft(req: DraftCreateRequest):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        cur = conn.execute(
            """
            INSERT INTO topic_drafts (
                title, tname, planned_duration, planned_pub_hour, predicted_prob,
                reference_bvid, reference_title, ai_notes, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                req.title.strip(), req.tname, req.planned_duration, req.planned_pub_hour,
                req.predicted_prob, req.reference_bvid.strip(), req.reference_title.strip(),
                req.ai_notes.strip(), req.status, now, now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM topic_drafts WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)
    finally:
        conn.close()


@app.put("/api/drafts/{draft_id}")
def update_draft(draft_id: int, req: DraftUpdateRequest):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        existing = conn.execute("SELECT * FROM topic_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="选题草稿不存在")

        updates = req.model_dump(exclude_none=True)
        updates["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE topic_drafts SET {set_sql} WHERE id = ?", list(updates.values()) + [draft_id])
        conn.commit()
        row = conn.execute("SELECT * FROM topic_drafts WHERE id = ?", (draft_id,)).fetchone()
        return dict(row)
    finally:
        conn.close()


@app.delete("/api/drafts/{draft_id}")
def delete_draft(draft_id: int):
    conn = sqlite3.connect(DB_PATH)
    try:
        ensure_all_tables(conn)
        cur = conn.execute("DELETE FROM topic_drafts WHERE id = ?", (draft_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="选题草稿不存在")
        return {"deleted": True, "id": draft_id}
    finally:
        conn.close()


@app.get("/api/scheduler/status")
def get_scheduler_status():
    job = scheduler.get_job(JOB_ID)
    next_run = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S") if (job and job.next_run_time) else None

    conn = sqlite3.connect(DB_PATH)
    try:
        ensure_all_tables(conn)
        total_snapshots = conn.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0]
        tracked_videos = conn.execute("SELECT COUNT(DISTINCT bvid) FROM video_snapshots").fetchone()[0]
        latest_snap = conn.execute("SELECT MAX(snapshot_at) FROM video_snapshots").fetchone()[0]
    finally:
        conn.close()

    return {
        "enabled": scheduler_state["enabled"],
        "interval_minutes": scheduler_state["interval_minutes"],
        "next_run_time": next_run,
        "last_run_at": scheduler_state["last_run_at"] or latest_snap,
        "total_snapshots": total_snapshots,
        "tracked_videos": tracked_videos,
    }


@app.post("/api/scheduler/config")
def configure_scheduler(req: SchedulerConfigRequest):
    scheduler_state["enabled"] = req.enabled
    scheduler_state["interval_minutes"] = req.interval_minutes

    if scheduler.get_job(JOB_ID):
        scheduler.remove_job(JOB_ID)

    if req.enabled:
        scheduler.add_job(
            scheduled_crawl_job,
            "interval",
            minutes=req.interval_minutes,
            id=JOB_ID,
            replace_existing=True,
        )

    return get_scheduler_status()


@app.post("/api/scheduler/run-now")
def run_scheduler_now():
    res = run_incremental_crawl(DB_PATH, max_rows=100)
    ml_manager.invalidate(1)
    scheduler_state["last_run_at"] = res.get("updated_at")
    scheduler_state["last_result"] = res
    return {"message": "快照采集完成", **res}


@app.get("/api/trends")
def get_trends(top_k: int = Query(15, ge=1, le=50)):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        rows = conn.execute(
            "SELECT bvid, title, tname, view, like, coin, favorite, snapshot_at FROM video_snapshots ORDER BY snapshot_at ASC, id ASC"
        ).fetchall()
    finally:
        conn.close()

    by_bvid: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by_bvid.setdefault(r["bvid"], []).append(dict(r))

    rising = []
    multi_point_count = 0
    latest_at = rows[-1]["snapshot_at"] if rows else None

    for bvid, pts in by_bvid.items():
        if len(pts) >= 2:
            multi_point_count += 1
        first, last = pts[0], pts[-1]
        view_delta = int(last["view"]) - int(first["view"])
        like_delta = int(last["like"]) - int(first["like"])
        growth_rate = round((view_delta / max(1, int(first["view"]))) * 100, 2) if len(pts) >= 2 else 0.0
        rising.append({
            "bvid": bvid,
            "title": last["title"],
            "tname": last["tname"],
            "first_view": int(first["view"]),
            "latest_view": int(last["view"]),
            "view_delta": view_delta,
            "like_delta": like_delta,
            "growth_rate": growth_rate,
            "points_count": len(pts),
            "first_at": first["snapshot_at"],
            "latest_at": last["snapshot_at"],
            "url": f"https://www.bilibili.com/video/{bvid}",
        })

    rising.sort(key=lambda x: (x["points_count"] >= 2, x["view_delta"], x["latest_view"]), reverse=True)

    return {
        "total_snapshots": len(rows),
        "tracked_videos": len(by_bvid),
        "multi_point_videos": multi_point_count,
        "latest_snapshot_at": latest_at,
        "rising_videos": rising[:top_k],
    }


@app.get("/api/trends/video/{bvid}")
def get_video_trend_series(bvid: str):
    clean_bv = _extract_bvid(bvid) or bvid.strip()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        rows = conn.execute(
            """
            SELECT bvid, title, tname, view, like, coin, favorite, danmaku, reply, snapshot_at
            FROM video_snapshots WHERE bvid = ? ORDER BY snapshot_at ASC, id ASC
            """,
            (clean_bv,),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        raise HTTPException(status_code=404, detail="未找到该视频的快照追踪记录")

    pts = [dict(r) for r in rows]
    return {
        "bvid": clean_bv,
        "title": pts[-1]["title"],
        "tname": pts[-1]["tname"],
        "points": pts,
    }
