#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
机器学习与推荐服务模块
包含三个轻量、易解释、适合本科毕设答辩讲解的经典算法功能：
1. 热度预测模型对比：逻辑回归（LogisticRegression） vs 随机森林（RandomForestClassifier）
2. 相似爆款参考推荐：jieba 分词 + TF-IDF 向量化 + 余弦相似度 + 播放量轻度加权
3. 热门关键词统计：全站与分分区高频关键词及平均播放量聚合
"""

import re
import sqlite3
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

import jieba
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from crawler import DB_PATH, STOPWORDS, extract_keywords

# 特征中文名称映射（用于前端图表和论文展示）
BASE_FEATURE_NAMES = {
    "duration": "视频时长（秒）",
    "pub_hour": "发布时段（小时）",
    "title_len": "标题字数长度",
    "desc_len": "简介字数长度",
    "has_number": "标题包含数字",
    "has_punct": "标题含吸睛标点",
    "keyword_count": "核心关键词数量",
    "is_prime_hour": "黄金时段发布(17-22点)",
    "category_freq": "所属分区热门活跃度",
}

PUNCT_PATTERN = re.compile(r'[！!？?【】\[\]（）()《》“”"：:]')
NUM_PATTERN = re.compile(r"\d")


def _tokenize(text: str) -> str:
    """使用 jieba 对中文文本分词，过滤停用词与单字噪声，返回空格分隔的字符串。"""
    tokens = []
    for w in jieba.lcut(text or ""):
        w = w.strip().lower()
        if len(w) >= 2 and w not in STOPWORDS and not w.isdigit():
            tokens.append(w)
    return " ".join(tokens)


class MLService:
    """封装数据加载、模型训练、实时预测、TF-IDF 推荐和热词统计。"""

    def __init__(self, db_path: Path = DB_PATH, dataset_id: int = 1):
        self.db_path = Path(db_path)
        self.dataset_id: int = int(dataset_id if dataset_id is not None else 1)
        self.df: pd.DataFrame = pd.DataFrame()
        self.hot_threshold: int = 0
        self.top_categories: List[str] = []
        self.category_freq_map: Dict[str, int] = {}
        self.feature_cols: List[str] = []
        self.hot_stats: Dict[str, Any] = {"avg_title_len": 20, "top_hours": [18, 19, 20]}

        self.scaler: Optional[StandardScaler] = None
        self.lr_model: Optional[LogisticRegression] = None
        self.rf_model: Optional[RandomForestClassifier] = None
        self.metrics_cache: Dict[str, Any] = {}

        self.tfidf_vectorizer: Optional[TfidfVectorizer] = None
        self.tfidf_matrix = None
        self.norm_log_views: np.ndarray = np.array([])

        self.reload()

    def reload(self):
        """从 SQLite 按 dataset_id 加载视频数据（0=全部样本库去重合并），并重新训练模型与 TF-IDF 索引。"""
        conn = sqlite3.connect(self.db_path)
        try:
            if self.dataset_id == 0:
                self.df = pd.read_sql_query("SELECT * FROM videos ORDER BY view DESC", conn)
                if not self.df.empty and "bvid" in self.df.columns:
                    self.df = self.df.drop_duplicates(subset=["bvid"], keep="first").reset_index(drop=True)
            else:
                self.df = pd.read_sql_query(
                    "SELECT * FROM videos WHERE dataset_id = ? ORDER BY view DESC",
                    conn,
                    params=(self.dataset_id,),
                )
        finally:
            conn.close()

        self.scaler = None
        self.lr_model = None
        self.rf_model = None
        self.tfidf_vectorizer = None
        self.tfidf_matrix = None
        self.norm_log_views = np.array([])

        if self.df.empty:
            self.hot_threshold = 0
            self.metrics_cache = {
                "trained": False,
                "dataset_id": self.dataset_id,
                "message": "当前样本库暂无视频数据，请先采集或切换样本库。",
                "total_samples": 0,
                "hot_samples": 0,
                "hot_threshold_views": 0,
                "models": {
                    "logistic_regression": {"name": "逻辑回归", "accuracy": 0, "precision": 0, "recall": 0, "f1": 0, "roc_auc": 0},
                    "random_forest": {"name": "随机森林", "accuracy": 0, "precision": 0, "recall": 0, "f1": 0, "roc_auc": 0},
                },
                "feature_importances": [],
            }
            return

        # 缺失值兜底
        self.df["title"] = self.df["title"].fillna("")
        self.df["desc"] = self.df["desc"].fillna("")
        self.df["tname"] = self.df["tname"].fillna("其他").replace("", "其他")
        self.df["keywords"] = self.df["keywords"].fillna("")
        self.df["duration"] = pd.to_numeric(self.df["duration"], errors="coerce").fillna(0).astype(int)
        self.df["pub_hour"] = pd.to_numeric(self.df["pub_hour"], errors="coerce").fillna(12).astype(int)
        self.df["view"] = pd.to_numeric(self.df["view"], errors="coerce").fillna(0).astype(int)
        for col in ("like", "coin", "favorite", "danmaku", "reply", "share"):
            if col in self.df.columns:
                self.df[col] = pd.to_numeric(self.df[col], errors="coerce").fillna(0).astype(int)
        for col in ("like_rate", "coin_rate", "favorite_rate"):
            if col in self.df.columns:
                self.df[col] = pd.to_numeric(self.df[col], errors="coerce").fillna(0.0).astype(float)

        self._train_popularity_models()
        self._build_tfidf_index()

    # ------------------------------------------------------------------
    # 一、特征工程与热度预测模型（逻辑回归 + 随机森林）
    # ------------------------------------------------------------------

    def _build_feature_row(
        self,
        tname: str,
        duration: int,
        pub_hour: int,
        title: str,
        desc: str = "",
        keywords: str = "",
    ) -> Dict[str, float]:
        """提取发布前/发布时即可获得的易解释特征。"""
        title_str = (title or "").strip()
        desc_str = (desc or "").strip()
        if not keywords:
            keywords = extract_keywords(title_str, desc_str, tname, top_k=5)
        kw_list = [k for k in keywords.split(",") if k.strip()]

        row: Dict[str, float] = {
            "duration": float(max(0, int(duration))),
            "pub_hour": float(max(0, min(23, int(pub_hour)))),
            "title_len": float(len(title_str)),
            "desc_len": float(len(desc_str)),
            "has_number": 1.0 if NUM_PATTERN.search(title_str) else 0.0,
            "has_punct": 1.0 if PUNCT_PATTERN.search(title_str) else 0.0,
            "keyword_count": float(len(kw_list)),
            "is_prime_hour": 1.0 if 17 <= int(pub_hour) <= 22 else 0.0,
            "category_freq": float(self.category_freq_map.get(tname, 1)),
        }

        # Top 分区 One-Hot 编码，其余归入“其他”
        matched = False
        for cat in self.top_categories:
            is_cat = 1.0 if tname == cat else 0.0
            row[f"cat_{cat}"] = is_cat
            if is_cat == 1.0:
                matched = True
        row["cat_其他"] = 0.0 if matched else 1.0
        return row

    def _train_popularity_models(self):
        """将播放量前 25% 定义为高热度爆款（is_hot=1），对比逻辑回归与随机森林。"""
        self.hot_threshold = int(self.df["view"].quantile(0.75))
        y = (self.df["view"] >= self.hot_threshold).astype(int).values

        cat_counts = self.df["tname"].value_counts()
        self.category_freq_map = cat_counts.to_dict()
        self.top_categories = cat_counts.head(10).index.tolist()

        hot_df_tmp = self.df[self.df["view"] >= self.hot_threshold]
        avg_tlen = int(round(hot_df_tmp["title"].str.len().mean())) if not hot_df_tmp.empty else 20
        top_hrs = hot_df_tmp["pub_hour"].value_counts().head(3).index.tolist() if not hot_df_tmp.empty else [18, 19, 20]
        self.hot_stats = {"avg_title_len": avg_tlen, "top_hours": top_hrs}

        unique_classes, class_counts = np.unique(y, return_counts=True)
        if len(self.df) < 20 or len(unique_classes) < 2 or int(class_counts.min()) < 4:
            self.lr_model = None
            self.rf_model = None
            self.scaler = None
            self.metrics_cache = {
                "trained": False,
                "dataset_id": self.dataset_id,
                "message": f"当前样本库仅 {len(self.df)} 条视频（至少需要 20 条样本），暂无法训练分类模型，请先采集更多数据或切换到默认总样本库。",
                "total_samples": int(len(self.df)),
                "hot_samples": int(y.sum()),
                "hot_threshold_views": self.hot_threshold,
                "models": {
                    "logistic_regression": {"name": "逻辑回归", "accuracy": 0, "precision": 0, "recall": 0, "f1": 0, "roc_auc": 0},
                    "random_forest": {"name": "随机森林", "accuracy": 0, "precision": 0, "recall": 0, "f1": 0, "roc_auc": 0},
                },
                "feature_importances": [],
            }
            return

        feat_rows = [
            self._build_feature_row(
                tname=r.tname,
                duration=r.duration,
                pub_hour=r.pub_hour,
                title=r.title,
                desc=r.desc,
                keywords=r.keywords,
            )
            for r in self.df.itertuples()
        ]
        X_df = pd.DataFrame(feat_rows)
        self.feature_cols = list(X_df.columns)
        X = X_df.values

        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )

        # 模型 1：逻辑回归（需要标准化）
        self.scaler = StandardScaler()
        X_train_scaled = self.scaler.fit_transform(X_train)
        X_test_scaled = self.scaler.transform(X_test)

        self.lr_model = LogisticRegression(
            max_iter=1000, class_weight="balanced", random_state=42
        )
        self.lr_model.fit(X_train_scaled, y_train)
        lr_pred = self.lr_model.predict(X_test_scaled)
        lr_prob = self.lr_model.predict_proba(X_test_scaled)[:, 1]

        # 模型 2：随机森林
        self.rf_model = RandomForestClassifier(
            n_estimators=150, max_depth=8, min_samples_leaf=3,
            class_weight="balanced", random_state=42
        )
        self.rf_model.fit(X_train, y_train)
        rf_pred = self.rf_model.predict(X_test)
        rf_prob = self.rf_model.predict_proba(X_test)[:, 1]

        def calc_metrics(y_true, y_hat, y_score):
            return {
                "accuracy": round(float(accuracy_score(y_true, y_hat)), 4),
                "precision": round(float(precision_score(y_true, y_hat, zero_division=0)), 4),
                "recall": round(float(recall_score(y_true, y_hat, zero_division=0)), 4),
                "f1": round(float(f1_score(y_true, y_hat, zero_division=0)), 4),
                "roc_auc": round(float(roc_auc_score(y_true, y_score)), 4),
            }

        # 汇总特征重要性：把各个 cat_* 合并为“视频所属分区（综合）”，让图表更直观
        raw_importances = dict(zip(self.feature_cols, self.rf_model.feature_importances_))
        readable_importances = []
        cat_sum = 0.0
        for col, imp in raw_importances.items():
            if col.startswith("cat_"):
                cat_sum += float(imp)
            else:
                readable_importances.append({
                    "feature": col,
                    "name": BASE_FEATURE_NAMES.get(col, col),
                    "importance": round(float(imp), 4),
                })
        readable_importances.append({
            "feature": "category_onehot",
            "name": "视频所属细分分区",
            "importance": round(cat_sum, 4),
        })
        readable_importances.sort(key=lambda x: x["importance"], reverse=True)

        # 统计高热度样本与普通样本的均值差异，供预测解释使用
        hot_df = self.df[self.df["view"] >= self.hot_threshold]
        self.hot_stats = {
            "avg_duration": int(hot_df["duration"].mean()) if not hot_df.empty else 300,
            "avg_title_len": round(float(hot_df["title"].str.len().mean()), 1) if not hot_df.empty else 22.0,
            "top_hours": hot_df["pub_hour"].value_counts().head(3).index.tolist() if not hot_df.empty else [18, 19, 20],
        }

        self.metrics_cache = {
            "trained": True,
            "dataset_id": self.dataset_id,
            "total_samples": int(len(self.df)),
            "train_samples": int(len(X_train)),
            "test_samples": int(len(X_test)),
            "hot_samples": int(y.sum()),
            "hot_ratio": round(float(y.mean()), 4),
            "hot_threshold_views": self.hot_threshold,
            "models": {
                "logistic_regression": {
                    "name": "逻辑回归 (Logistic Regression)",
                    **calc_metrics(y_test, lr_pred, lr_prob),
                },
                "random_forest": {
                    "name": "随机森林 (Random Forest)",
                    **calc_metrics(y_test, rf_pred, rf_prob),
                },
            },
            "feature_importances": readable_importances,
        }

    def get_model_metrics(self) -> Dict[str, Any]:
        return self.metrics_cache

    def predict_video(
        self,
        tname: str,
        duration: int,
        pub_hour: int,
        title: str,
        desc: str = "",
    ) -> Dict[str, Any]:
        """对创作者拟发布的视频进行爆款潜力预测，并给出可解释的特征说明。"""
        row = self._build_feature_row(tname, duration, pub_hour, title, desc)
        if self.lr_model is None or self.rf_model is None or self.scaler is None or not self.feature_cols:
            lr_prob = 0.5
            rf_prob = 0.5
            avg_prob = 0.5
        else:
            X_input = np.array([[row[c] for c in self.feature_cols]])
            lr_prob = float(self.lr_model.predict_proba(self.scaler.transform(X_input))[0, 1])
            rf_prob = float(self.rf_model.predict_proba(X_input)[0, 1])
            avg_prob = 0.4 * lr_prob + 0.6 * rf_prob

        if avg_prob >= 0.60:
            level = "高热度潜力"
        elif avg_prob >= 0.35:
            level = "中等热度潜力"
        else:
            level = "常规热度潜力"

        # 生成基于真实数据对比的中文因素说明
        factors = []
        title_len = len((title or "").strip())
        if 12 <= title_len <= 32:
            factors.append(f"标题长度（{title_len}字）处于爆款视频常见区间（均值约 {self.hot_stats['avg_title_len']} 字），信息密度适中。")
        elif title_len < 12:
            factors.append(f"标题偏短（{title_len}字），建议补充核心看点或冲突关键词以提升点击率。")
        else:
            factors.append(f"标题偏长（{title_len}字），移动端可能截断，建议精简至 15–30 字以内。")

        if 17 <= pub_hour <= 22:
            factors.append(f"发布时段（{pub_hour}:00）位于晚间流量黄金期（17:00–22:00），利于初期冷启动。")
        else:
            top_h = "、".join(f"{h}:00" for h in self.hot_stats["top_hours"])
            factors.append(f"发布时段（{pub_hour}:00）非晚间高峰，高热度视频更常在 {top_h} 附近发布。")

        if duration < 60:
            factors.append("视频时长短于 1 分钟，适合快节奏热点，但投币/收藏转化通常弱于中长视频。")
        elif duration <= 900:
            factors.append(f"视频时长（{duration} 秒，约 {round(duration/60, 1)} 分钟）契合 B站主流中长视频观看习惯。")
        else:
            factors.append(f"视频时长较长（{round(duration/60, 1)} 分钟），需要更强的前 30 秒钩子留住观众。")

        if row["has_punct"] > 0 or row["has_number"] > 0:
            factors.append("标题包含数字或吸睛标点，有助于在信息流中提升视觉辨识度。")
        else:
            factors.append("标题暂无数字或强情绪标点，可尝试加入具体数字、悬念问句或【标签】增强吸引力。")

        extracted_kw = extract_keywords(title, desc, tname, top_k=5)

        return {
            "logistic_prob": round(lr_prob, 4),
            "random_forest_prob": round(rf_prob, 4),
            "combined_prob": round(avg_prob, 4),
            "predicted_level": level,
            "hot_threshold_views": self.hot_threshold,
            "extracted_keywords": [k for k in extracted_kw.split(",") if k],
            "factors": factors,
        }

    # ------------------------------------------------------------------
    # 二、相似爆款参考推荐（jieba + TF-IDF + 余弦相似度）
    # ------------------------------------------------------------------

    def _build_tfidf_index(self):
        corpus = [
            _tokenize(f"{r.title} {r.keywords.replace(',', ' ')} {r.tname}")
            for r in self.df.itertuples()
        ]
        self.tfidf_vectorizer = TfidfVectorizer(max_features=3000)
        self.tfidf_matrix = self.tfidf_vectorizer.fit_transform(corpus)

        log_views = np.log1p(self.df["view"].values.astype(float))
        vmin, vmax = log_views.min(), log_views.max()
        if vmax > vmin:
            self.norm_log_views = (log_views - vmin) / (vmax - vmin)
        else:
            self.norm_log_views = np.ones_like(log_views)

    def recommend_similar(
        self,
        query: str,
        tname: Optional[str] = None,
        top_k: int = 8,
        fallback_tname: Optional[str] = None,
        exclude_bvid: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        根据创作者输入的选题或标题，推荐最相似的高热度参考视频。
        严格过滤 0.0% 虚假相似度：
        - 优先返回真正 TF-IDF 相似度 > 0 的视频（match_type = "内容相似"）
        - 仅当真相似数量不足 top_k 时，用同分区高播放视频补位并明确标记为 "同分区高热参考"
        """
        if self.df.empty:
            return {"query_tokens": [], "matched_by_similarity": False, "items": []}

        tokenized_query = _tokenize(query)
        query_tokens = tokenized_query.split() if tokenized_query else []

        base_mask = np.ones(len(self.df), dtype=bool)
        if exclude_bvid:
            base_mask &= (self.df["bvid"] != exclude_bvid).values

        if tname and tname != "全部":
            scope_mask = base_mask & (self.df["tname"] == tname).values
        else:
            scope_mask = base_mask

        indices = np.where(scope_mask)[0]
        if len(indices) == 0:
            return {"query_tokens": query_tokens, "matched_by_similarity": False, "items": []}

        if tokenized_query:
            q_vec = self.tfidf_vectorizer.transform([tokenized_query])
            sims = cosine_similarity(q_vec, self.tfidf_matrix[indices]).flatten()
        else:
            sims = np.zeros(len(indices))

        def build_item(df_idx: int, sim_val: float, score_val: float, match_type: str) -> Dict[str, Any]:
            row = self.df.iloc[df_idx]
            return {
                "bvid": row["bvid"],
                "title": row["title"],
                "tname": row["tname"],
                "author": row["author"],
                "view": int(row["view"]),
                "like": int(row["like"]),
                "coin": int(row["coin"]),
                "favorite": int(row["favorite"]),
                "like_rate": float(row["like_rate"]),
                "coin_rate": float(row["coin_rate"]),
                "favorite_rate": float(row["favorite_rate"]),
                "duration": int(row["duration"]),
                "pub_datetime": row["pub_datetime"],
                "keywords": [k for k in str(row["keywords"]).split(",") if k.strip()],
                "similarity": round(float(sim_val), 4),
                "score": round(float(score_val), 4),
                "match_type": match_type,
                "url": f"https://www.bilibili.com/video/{row['bvid']}",
            }

        items: List[Dict[str, Any]] = []
        chosen_df_indices: set = set()

        # 第一步：仅选取真正相似（similarity > 0）的视频
        pos_positions = np.where(sims > 0.0)[0]
        has_sim = len(pos_positions) > 0
        if has_sim:
            pos_scores = 0.80 * sims[pos_positions] + 0.20 * self.norm_log_views[indices[pos_positions]]
            ranked_pos = pos_positions[np.argsort(pos_scores)[::-1][:top_k]]
            for pos in ranked_pos:
                df_idx = int(indices[pos])
                chosen_df_indices.add(df_idx)
                sc = 0.80 * float(sims[pos]) + 0.20 * float(self.norm_log_views[df_idx])
                items.append(build_item(df_idx, float(sims[pos]), sc, "内容相似"))

        # 第二步：若真相似结果不足 top_k，用同分区高热视频补位并明确标注 match_type
        if len(items) < top_k:
            pad_cat = (tname if (tname and tname != "全部") else None) or fallback_tname
            if pad_cat:
                pad_mask = base_mask & (self.df["tname"] == pad_cat).values
                pad_indices = [int(i) for i in np.where(pad_mask)[0] if int(i) not in chosen_df_indices]
                pad_label = "同分区高热参考"
            else:
                pad_indices = [int(i) for i in indices if int(i) not in chosen_df_indices]
                pad_label = "高热参考"

            # 若同分区样本仍不足，再退回到当前范围高热视频
            if len(pad_indices) < (top_k - len(items)) and pad_cat:
                extra = [
                    int(i) for i in indices
                    if int(i) not in chosen_df_indices and int(i) not in pad_indices
                ]
                pad_indices.sort(key=lambda i: int(self.df.iloc[i]["view"]), reverse=True)
                extra.sort(key=lambda i: int(self.df.iloc[i]["view"]), reverse=True)
                for df_idx in pad_indices:
                    if len(items) >= top_k:
                        break
                    chosen_df_indices.add(df_idx)
                    items.append(build_item(df_idx, 0.0, float(self.norm_log_views[df_idx]), "同分区高热参考"))
                for df_idx in extra:
                    if len(items) >= top_k:
                        break
                    chosen_df_indices.add(df_idx)
                    items.append(build_item(df_idx, 0.0, float(self.norm_log_views[df_idx]), "全站高热参考"))
            else:
                pad_indices.sort(key=lambda i: int(self.df.iloc[i]["view"]), reverse=True)
                for df_idx in pad_indices[: (top_k - len(items))]:
                    chosen_df_indices.add(df_idx)
                    items.append(build_item(df_idx, 0.0, float(self.norm_log_views[df_idx]), pad_label))

        return {
            "query_tokens": query_tokens,
            "matched_by_similarity": has_sim,
            "genuine_count": sum(1 for it in items if it["match_type"] == "内容相似"),
            "items": items,
        }

    # ------------------------------------------------------------------
    # 三、热门关键词聚合统计
    # ------------------------------------------------------------------

    def get_hot_keywords(self, tname: Optional[str] = None, top_k: int = 25) -> List[Dict[str, Any]]:
        """统计全站或指定分区的高频关键词及其平均播放量。"""
        if self.df.empty:
            return []
        sub = self.df if not tname or tname == "全部" else self.df[self.df["tname"] == tname]
        counts = defaultdict(int)
        views_sum = defaultdict(int)

        for r in sub.itertuples():
            for kw in str(r.keywords or "").split(","):
                kw = kw.strip()
                if kw:
                    counts[kw] += 1
                    views_sum[kw] += int(r.view)

        ranked = sorted(counts.items(), key=lambda x: (x[1], views_sum[x[0]]), reverse=True)[:top_k]
        return [
            {
                "keyword": kw,
                "count": cnt,
                "avg_view": int(views_sum[kw] / cnt),
            }
            for kw, cnt in ranked
        ]


class MLServiceManager:
    """按 dataset_id 缓存每个样本库独立的 MLService（0=全部样本库去重合并视图）。"""

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._cache: Dict[int, MLService] = {}

    def get(self, dataset_id: int = 1) -> MLService:
        ds_id = int(dataset_id if dataset_id is not None else 1)
        if ds_id < 0:
            ds_id = 1
        with self._lock:
            svc = self._cache.get(ds_id)
            if svc is None:
                svc = MLService(self.db_path, dataset_id=ds_id)
                self._cache[ds_id] = svc
            return svc

    def invalidate(self, dataset_id: Optional[int] = None):
        with self._lock:
            if dataset_id is None:
                self._cache.clear()
            else:
                self._cache.pop(int(dataset_id), None)
                self._cache.pop(0, None)  # 合并视图始终同步失效
