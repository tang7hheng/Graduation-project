#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B站视频数据采集、关键词提取、草稿本表与快照追踪管理模块
项目：《面向创作者的视频数据分析与智能辅助系统》
"""

import csv
import random
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import jieba
import jieba.analyse
import requests

# ---------------------------------------------------------------------------
# 一、基本配置
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "bilibili_videos.csv"
DB_PATH = BASE_DIR / "bilibili_videos.db"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36 Edg/125.0.0.0",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com/",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

DELAY = 0.5
TIMEOUT = 15
TARGET_MIN = 200
TARGET_MAX = 500

POPULAR_URL = "https://api.bilibili.com/x/web-interface/popular"
PRECIOUS_URL = "https://api.bilibili.com/x/web-interface/popular/precious"
RANKING_URL = "https://api.bilibili.com/x/web-interface/ranking/v2"
VIDEO_VIEW_URL = "https://api.bilibili.com/x/web-interface/view"

RANKING_REGIONS = [
    (1, "动画"), (3, "音乐"), (4, "游戏"), (36, "知识"), (160, "生活"),
    (188, "科技"), (119, "鬼畜"), (155, "时尚"), (5, "娱乐"), (181, "影视"),
    (177, "纪录片"), (23, "电影"), (129, "舞蹈"), (217, "动物圈"),
    (211, "美食"), (223, "汽车"),
]

FIELDS = [
    "bvid", "aid", "title", "tname", "tid", "author", "mid",
    "pubdate", "pub_datetime", "pub_hour", "duration",
    "view", "danmaku", "reply", "favorite", "coin", "share", "like",
    "like_rate", "coin_rate", "favorite_rate",
    "desc", "pic", "source", "crawled_at", "keywords", "tags",
]

STOPWORDS = {
    "的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一", "一个",
    "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有", "看", "好",
    "自己", "这", "那", "啊", "吧", "呢", "吗", "哦", "呀", "啦", "嘛", "哈哈",
    "哈哈哈", "什么", "怎么", "为什么", "如何", "可以", "这个", "那个", "还是",
    "或者", "因为", "所以", "但是", "如果", "虽然", "就是", "真的", "非常", "特别",
    "一下", "一起", "已经", "开始", "时候", "今天", "现在", "大家", "我们", "他们",
    "你们", "视频", "本期", "欢迎", "关注", "点赞", "投币", "收藏", "转发", "一键",
    "三连", "感谢", "支持", "订阅", "评论", "弹幕", "更多", "内容", "分享", "相关",
    "官方", "完整版", "合集", "系列", "第", "期", "集", "话", "版", "中", "大", "小",
    "最", "太", "真", "超", "全", "新", "来", "给", "被", "把", "让", "从", "向",
    "对", "于", "与", "及", "等", "之", "以", "为", "而", "且", "但", "只", "才",
    "又", "再", "更", "最", "还", "却", "并", "将", "已", "正", "正在", "通过",
    "关于", "使用", "进行", "成为", "不会", "不能", "不是", "可能", "应该", "需要",
    "喜欢", "觉得", "知道", "看到", "希望", "感觉", "其实", "居然", "竟然", "原来",
    "直接", "终于", "完全", "彻底", "简直", "实在", "不过", "只是",
    "http", "https", "www", "com", "cn", "bilibili", "bv", "av", "bgm", "up",
    # B站与中文口语填充词
    "全网", "东西", "地方", "问题", "方法", "过程", "结果", "效果", "体验", "记录",
    "日常", "生活", "回复", "粉丝", "作者", "最新版", "ip地址", "ip", "地址", "网友",
    "老师", "同学", "朋友", "世界", "中国", "人类", "时间", "小时", "分钟", "秒",
    "事情", "原因", "情况", "方式", "作品", "频道", "账号", "平台", "网站", "链接",
    "图片", "画面", "声音", "音乐", "背景", "字幕", "简介", "标题", "封面", "原创",
    "自制", "新人", "打卡", "哔哩哔哩", "b站", "更新", "第二集", "第一集", "上集",
    "下集", "下期", "上期", "本期视频", "各位", "兄弟", "兄弟们", "朋友们", "小伙伴",
    "伙伴", "玩意", "玩意儿", "样子", "之类", "部分", "一些", "一点", "有点", "很多",
    "所有", "一切", "各种", "每个", "这次", "上次", "下次", "那天", "那天", "那天",
    "今年", "去年", "明年", "昨天", "明天", "最近", "目前", "当时", "以后", "之前",
    "之后", "然后", "于是", "接着", "到底", "究竟", "难道", "必须", "一定", "肯定",
    "真是", "确实", "当然", "好像", "似乎", "大概", "也许", "几乎", "简直", "只要",
    "只有", "除了", "以及", "并且", "而且", "同时", "另外", "此外", "其中", "其他",
    "其它", "这样", "那样", "这么", "那么", "怎样", "如何", "多少", "几个", "这里",
    "那里", "哪里", "哪儿", "这些", "那些", "哪些", "它们", "她们", "她们", "咱们",
    "人家", "别人", "有人", "没人", "本人", "来说", "而言", "的话", "起来", "出来",
    "下来", "上去", "下去", "过来", "过去", "回来", "回去", "进去", "出去", "一下",
    "一会儿", "一直", "一边", "一旦", "一样", "一般", "一起", "一共", "总共", "所有",
    "真的", "真的是", "居然", "竟然", "突然", "忽然", "马上", "立刻", "赶紧", "赶快",
    "终于", "最后", "最终", "首先", "其次", "然后", "接着", "随后", "开始", "结束",
    "继续", "进行", "发生", "出现", "存在", "拥有", "获得", "得到", "做到", "做到",
    "看看", "试试", "想想", "说说", "聊聊", "谈谈", "玩玩", "求求", "求求你",
    "哈哈哈哈", "hhh", "hhh", "2333", "233", "666", "emm", "啊啊", "呜呜",
    "合作", "商务", "商务合作", "邮箱", "微信", "公众号", "群", "qq", "qq群",
    "转载", "禁止", "允许", "未经", "版权", "声明", "来源", "出处", "侵删",
    "出品", "联合", "制作", "剪辑", "后期", "策划", "导演", "摄影", "文案",
    "片尾", "片头", "片尾曲", "主题曲", "插曲", "配乐", "字幕组",
    "求三连", "三连", "一键三连", "点个", "关注一下", "记得", "别忘",
    "高能", "前方", "预警", "慎入", "万恶之源", "名场面", "整活",
    "tv", "TV", "up主", "UP主", "up", "UP", "本站", "cm", "mm", "kg",
    "啥意思", "什么意思", "但凡", "看点", "这是", "一只", "就要", "还有", "独家", "一道", "最高", "肯定", "听到", "除非", "这么", "它响", "明明", "永远", "不算", "根本", "时隔", "价值", "版本", "发给你", "这波", "从不", "只为", "一刻", "哪儿", "到底", "平时", "极了", "当时", "所有人", "一副", "一瞬间", "这么",
}

# 平台活动 / 泛化填充类官方标签（保留显卡、装机、Python、露营、咖啡等具体主题标签）
GENERIC_OFFICIAL_TAGS = {
    "日常", "生活记录", "原创", "必剪创作", "全能打卡挑战", "记录", "分享", "打卡",
    "vlog", "视频", "合集", "新人", "up主", "高能", "推荐", "热门", "自制", "搞笑",
    "娱乐", "生活", "知识", "数码", "美食", "万粉激励计划", "哔哩哔哩", "b站",
    "完整版", "官方", "万恶之源", "bilibili", "必剪", "创作", "挑战", "活动",
    "新星计划", "每周必看", "入站必刷", "综合热门", "影视", "游戏", "音乐", "动画",
    "科技", "汽车", "旅游", "健身", "纪录片", "鬼畜", "舞蹈", "时尚", "动物圈",
    "科技猎手", "干货分享", "学习资料", "经验分享", "搞笑视频", "生活vlog", "日常vlog", "记录生活", "我的日常", "原创视频",
    "单机游戏", "网络游戏", "手机游戏", "电子竞技", "mugen", "人力vocaloid",
    "搞笑挑战", "沙雕", "整活", "名场面", "高能预警", "前方高能",
}

DESC_BOILERPLATE = [
    "一键三连", "点赞投币", "关注", "商务合作", "粉丝群", "微信", "公众号", "QQ群", "qq群",
    "BGM", "bgm", "片尾曲", "求三连", "感谢观看", "未经允许", "禁止转载", "本期视频",
    "欢迎评论", "记得订阅", "点赞关注", "多多点赞", "求关注", "求点赞", "求收藏",
    "合作邮箱", "合作油箱", "商务合作请联系", "转载请注明", "侵删",
]


def clean_text_for_keywords(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9+#]+", " ", text)
    return text.strip()


def clean_desc_for_keywords(desc: str) -> str:
    """清洗简介：去掉链接、BV/AV 号、@提及、时间戳、邮箱与 B站套话。"""
    if not desc:
        return ""
    text = str(desc)
    if text.strip() in {"-", "--", "—"}:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"www\.\S+", " ", text)
    text = re.sub(r"(?i)\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|cn|net|org|tv|cc)(?:\.cn)?(?:/\S*)?", " ", text)
    text = re.sub(r"(?i)bgm[:：][^\n]*", " ", text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", " ", text)
    text = re.sub(r"(?i)\b(?:bv[0-9a-z]{10}|av\d+)\b", " ", text)
    text = re.sub(r"@\S+", " ", text)
    text = re.sub(r"\d{1,2}:\d{2}(?::\d{2})?", " ", text)
    for phrase in DESC_BOILERPLATE:
        text = text.replace(phrase, " ")
    return clean_text_for_keywords(text)


_SHORT_TERM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+#.\-]*$")


def _keyword_ok(word: str) -> bool:
    w = (word or "").strip()
    if not w:
        return False
    low = w.lower()
    if low in STOPWORDS or w in STOPWORDS:
        return False
    if re.fullmatch(r"[\d.]+", w):
        return False
    if len(w) < 2:
        # 单字符仅保留含数字的型号类短词（如 3D 之外的场景极少），过滤 b、R 等噪声
        return bool(_SHORT_TERM_RE.fullmatch(w) and re.search(r"[A-Za-z]", w) and re.search(r"\d", w))
    if not re.search(r"[\u4e00-\u9fa5A-Za-z]", w):
        return False
    return True


def _parse_official_tags(tags: str) -> List[str]:
    if not tags:
        return []
    parts = re.split(r"[,，、;；|]+", str(tags))
    out: List[str] = []
    seen = set()
    for p in parts:
        t = re.sub(r"<[^>]+>", "", p).strip()
        if not t:
            continue
        if t.lower() in GENERIC_OFFICIAL_TAGS or t in GENERIC_OFFICIAL_TAGS:
            continue
        if not _keyword_ok(t):
            continue
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def _extract_hashtags(*texts: str) -> List[str]:
    """提取标题/简介中的 #话题# 标签（B站创作者常用来标注主题）。"""
    out: List[str] = []
    for text in texts:
        if not text:
            continue
        for m in re.finditer(r"#([^#\s，,。！!？?、；;：:]{1,15})", str(text)):
            t = m.group(1).strip("，,。.！!？?")
            if t and t not in out and not re.search(r"[吗呢吧啊呀？?！!，,。]", t) and len(t) <= 12:
                out.append(t)
    return out


TOPIC_POS = ("n", "nz", "vn", "eng", "ns", "nt", "nr", "nrt")


def _jieba_topic_terms(text: str, limit: int, title_ref: str = "") -> List[str]:
    """jieba TF-IDF 关键词，保留名词/专名/人名/动名词/英文/地名/机构；
    若某个候选词原样出现在标题中（如被误标词性的「相机」「漂流」），也予以保留。"""
    if not text or limit <= 0:
        return []
    try:
        pos_cands = [w.strip() for w in jieba.analyse.extract_tags(text, topK=limit * 4, allowPOS=TOPIC_POS)]
    except Exception:
        pos_cands = []
    out = [w for w in pos_cands if _keyword_ok(w)]
    if title_ref:
        ref = title_ref.lower()
        for w in jieba.analyse.extract_tags(text, topK=limit * 6):
            w = w.strip()
            if w in out or not _keyword_ok(w) or len(w) < 2:
                continue
            if w.lower() in ref:
                out.append(w)
    return out


def _bracket_phrases(title: str) -> List[str]:
    """提取《》、【】、「」中的作品名/系列名，作为高置信主题词。"""
    out = []
    for m in re.finditer(r"《([^《》]{2,14})》|【([^【】]{2,12})】|「([^「」]{2,14})」|<([^<>]{2,14})>|＜([^＜＞]{2,14})＞", title or ""):
        t = next((g for g in m.groups() if g), "").strip()
        if not t or re.search(r"[，,。！!？?\s]", t):
            continue
        if t.lower() in GENERIC_OFFICIAL_TAGS or t in STOPWORDS:
            continue
        if re.search(r"挑战赛|激励计划|创作营|征稿|打卡|合集|第\d+期|完整版", t):
            continue
        if t not in out:
            out.append(t)
    return out


def extract_keywords(title: str, desc: str = "", tname: str = "", top_k: int = 5, tags: str = "") -> str:
    """
    提取 Top K 核心关键词：
    1. UP主官方标签 + 标题/简介中的 #话题 标签优先（最多 3 个），剔除平台活动/泛化标签
    2. 标题 3 倍加权的 jieba TF-IDF（词性过滤：名词/专名/动名词/英文/地名/机构）
    3. 标题信息不足时，才用清洗后的简介补充（避免简介套话污染）
    4. 仍不足时用标题名词补齐；最后兜底为分区名
    """
    raw_title = re.sub(r"<[^>]+>", " ", title or "")
    # 「甲 亢 彩 虹」这类逐字加空格的标题先合并，避免分词碎片
    if len(re.findall(r"(?:^|\s)[\u4e00-\u9fa5](?=\s|$)", raw_title)) >= 3:
        raw_title = re.sub(r"(?<=[\u4e00-\u9fa5])\s+(?=[\u4e00-\u9fa5])", "", raw_title)
    hashtags = _extract_hashtags(raw_title, desc or "")
    clean_title = clean_text_for_keywords(raw_title.replace("#", " "))
    clean_desc = clean_desc_for_keywords(re.sub(r"#([^#\s]{1,20}?)(?=#|\s|$)", " ", desc or ""))[:240]

    result: List[str] = []
    seen = set()

    def add(word: str) -> None:
        w = (word or "").strip()
        if not _keyword_ok(w):
            return
        key = w.lower()
        if key in seen:
            return
        seen.add(key)
        result.append(w)

    official = _parse_official_tags(tags)
    # 官方标签中，原样出现在标题里的优先，更能代表视频主题
    title_low = raw_title.lower()
    official = sorted(official, key=lambda t: 0 if t.lower() in title_low else 1)
    tag_pool = official + [
        h for h in hashtags
        if h.lower() not in GENERIC_OFFICIAL_TAGS and _keyword_ok(h)
    ] + _bracket_phrases(raw_title)
    for t in tag_pool:
        if len([x for x in result]) >= 3:
            break
        add(t)

    weighted_title = f"{clean_title} {clean_title} {clean_title}".strip()
    for w in _jieba_topic_terms(weighted_title, top_k, title_ref=clean_title):
        if len(result) >= top_k:
            break
        add(w)

    # 标题关键词不足 3 个时，再用简介补充
    if len(result) < min(2, top_k) and clean_desc:
        for w in _jieba_topic_terms(f"{clean_title} {clean_desc}", top_k, title_ref=clean_title):
            if len(result) >= top_k:
                break
            add(w)

    if len(result) < min(3, top_k) and clean_title:
        try:
            import jieba.posseg as pseg
            for pair in pseg.cut(clean_title):
                if pair.flag in TOPIC_POS or pair.flag == "nx":
                    add(pair.word)
                if len(result) >= top_k:
                    break
        except Exception:
            pass

    if not result and tname and tname.strip():
        result.append(tname.strip())
    if not result:
        result.append("热门视频")

    return ",".join(result[:top_k])


def create_bilibili_session(warm_cookies: bool = False, rotate_ua: bool = False) -> requests.Session:
    """创建带完整浏览器请求头的会话；warm_cookies=True 时优先通过 finger/spi 获取 buvid3/buvid4，防止接口 412。"""
    session = requests.Session()
    headers = dict(HEADERS)
    if rotate_ua and USER_AGENTS:
        headers["User-Agent"] = random.choice(USER_AGENTS)
    session.headers.update(headers)
    if warm_cookies:
        session.cookies.clear()
        got_spi = False
        try:
            r_spi = session.get("https://api.bilibili.com/x/frontend/finger/spi", timeout=6)
            if r_spi.status_code == 200:
                spi_data = (r_spi.json() or {}).get("data") or {}
                if spi_data.get("b_3"):
                    session.cookies.set("buvid3", spi_data["b_3"], domain=".bilibili.com")
                    got_spi = True
                if spi_data.get("b_4"):
                    session.cookies.set("buvid4", spi_data["b_4"], domain=".bilibili.com")
        except (requests.RequestException, ValueError):
            pass
        if not got_spi:
            try:
                session.get("https://www.bilibili.com/", timeout=8)
            except requests.RequestException:
                pass
    return session


def fetch_json(session, url, params=None, retries=2):
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, params=params, timeout=TIMEOUT)
            if resp.status_code != 200:
                print(f"  [警告] HTTP {resp.status_code}: {resp.url}")
            else:
                data = resp.json()
                if data.get("code") == 0:
                    return data.get("data")
                print(f"  [警告] 接口返回 code={data.get('code')} message={data.get('message')}: {resp.url}")
        except (requests.RequestException, ValueError) as exc:
            print(f"  [警告] 请求异常: {exc}")
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    return None


def safe_rate(numerator, denominator):
    if not denominator:
        return 0.0
    return round(numerator / denominator, 4)


def parse_video(item, source, crawled_at):
    stat = item.get("stat") or {}
    owner = item.get("owner") or {}

    pubdate = int(item.get("pubdate") or 0)
    if pubdate > 0:
        pub_dt = datetime.fromtimestamp(pubdate)
        pub_datetime = pub_dt.strftime("%Y-%m-%d %H:%M:%S")
        pub_hour = pub_dt.hour
    else:
        pub_datetime, pub_hour = "", 12

    view = int(stat.get("view") or 0)
    like = int(stat.get("like") or 0)
    coin = int(stat.get("coin") or 0)
    favorite = int(stat.get("favorite") or 0)

    title = (item.get("title") or "").strip()
    tname = item.get("tname") or item.get("tnamev2") or "其他"
    desc = (item.get("desc") or "").replace("\r", " ").replace("\n", " ").strip()
    tags = str(item.get("tag") or "").strip()
    keywords = extract_keywords(title, desc, tname, top_k=5, tags=tags)

    return {
        "bvid": item.get("bvid", ""),
        "aid": item.get("aid"),
        "title": title,
        "tname": tname,
        "tid": item.get("tid"),
        "author": owner.get("name", ""),
        "mid": owner.get("mid"),
        "pubdate": pubdate,
        "pub_datetime": pub_datetime,
        "pub_hour": pub_hour,
        "duration": int(item.get("duration") or 0),
        "view": view,
        "danmaku": int(stat.get("danmaku") or 0),
        "reply": int(stat.get("reply") or 0),
        "favorite": favorite,
        "coin": coin,
        "share": int(stat.get("share") or 0),
        "like": like,
        "like_rate": safe_rate(like, view),
        "coin_rate": safe_rate(coin, view),
        "favorite_rate": safe_rate(favorite, view),
        "desc": desc,
        "pic": item.get("pic", ""),
        "source": source,
        "crawled_at": crawled_at,
        "keywords": keywords,
        "tags": tags,
    }


def fetch_single_video_detailed(
    bvid: str,
    db_path: Path = DB_PATH,
    csv_path: Path = CSV_PATH,
    dataset_id: int = 1,
) -> Dict[str, Any]:
    """实时请求 B站单视频详情接口（/x/web-interface/view），返回明确状态与错误信息，防止 412 误判。"""
    target_ds = max(1, int(dataset_id or 1))
    last_err = {"ok": False, "reason": "unknown", "status_code": 404, "message": f"未能从 B站获取到视频 {bvid}。"}

    for attempt in range(2):
        session = create_bilibili_session(warm_cookies=True, rotate_ua=(attempt > 0))
        try:
            resp = session.get(VIDEO_VIEW_URL, params={"bvid": bvid}, timeout=8)
            if resp.status_code in (412, 429, 503):
                last_err = {
                    "ok": False,
                    "reason": "rate_limited",
                    "status_code": 503,
                    "message": f"B站接口临时限流（HTTP {resp.status_code}），请稍候几秒后重试或选择本地样本库视频。",
                }
                if attempt == 0:
                    time.sleep(1.0)
                    continue
                return last_err
            if resp.status_code != 200:
                last_err = {
                    "ok": False,
                    "reason": "http_error",
                    "status_code": 502,
                    "message": f"请求 B站视频详情失败（HTTP {resp.status_code}），请稍后重试。",
                }
                continue
            payload = resp.json()
            code = payload.get("code")
            if code == 0 and (payload.get("data") or {}).get("bvid"):
                data = payload["data"]
                crawled_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                row = parse_video(data, source="单视频拆解", crawled_at=crawled_at)
                upsert_sqlite([row], db_path, dataset_id=target_ds)
                record_snapshots_from_rows([row], db_path, snapshot_at=crawled_at)
                if target_ds == 1:
                    export_db_to_csv(db_path, csv_path, dataset_id=1)
                return {"ok": True, "video": row}
            if code in (-404, 62002, 62004, 62012):
                return {
                    "ok": False,
                    "reason": "not_found",
                    "status_code": 404,
                    "message": f"视频 {bvid} 不存在、已删除或 UP 主已设为私密（B站返回 code={code}）。",
                }
            if code in (-352, -412, -509, -799):
                last_err = {
                    "ok": False,
                    "reason": "rate_limited",
                    "status_code": 503,
                    "message": f"B站接口触发风控校验（code={code}），请稍候片刻重试。",
                }
                if attempt == 0:
                    time.sleep(1.0)
                    continue
                return last_err
            last_err = {
                "ok": False,
                "reason": "api_error",
                "status_code": 404,
                "message": f"无法获取视频 {bvid}：{payload.get('message') or f'code={code}'}",
            }
            return last_err
        except requests.Timeout:
            last_err = {
                "ok": False,
                "reason": "timeout",
                "status_code": 504,
                "message": f"请求 B站详情接口超时（{bvid}），请稍后重试。",
            }
        except (requests.RequestException, ValueError) as exc:
            last_err = {
                "ok": False,
                "reason": "network_error",
                "status_code": 502,
                "message": f"网络请求异常：{exc}",
            }
    return last_err


def fetch_single_video(
    bvid: str,
    db_path: Path = DB_PATH,
    csv_path: Path = CSV_PATH,
    dataset_id: int = 1,
) -> Optional[Dict[str, Any]]:
    """兼容旧调用：返回解析后的视频字典或 None。"""
    res = fetch_single_video_detailed(bvid, db_path=db_path, csv_path=csv_path, dataset_id=dataset_id)
    return res["video"] if res.get("ok") else None


class Collector:
    def __init__(self):
        self.videos = {}
        self.source_stats = []

    def add_list(self, items, source, crawled_at):
        new_count = 0
        for item in items or []:
            bvid = item.get("bvid")
            if not bvid or bvid in self.videos:
                continue
            self.videos[bvid] = parse_video(item, source, crawled_at)
            new_count += 1
        self.source_stats.append((source, len(items or []), new_count))


def crawl_popular(session, collector, crawled_at, max_pages=10):
    for pn in range(1, max_pages + 1):
        data = fetch_json(session, POPULAR_URL, params={"pn": pn, "ps": 50})
        time.sleep(DELAY)
        if data is None:
            break
        items = data.get("list") or []
        if not items:
            break
        collector.add_list(items, "综合热门", crawled_at)
        if data.get("no_more"):
            break


def crawl_precious(session, collector, crawled_at):
    data = fetch_json(session, PRECIOUS_URL)
    time.sleep(DELAY)
    if data is not None:
        collector.add_list(data.get("list") or [], "入站必刷", crawled_at)


def crawl_ranking(session, collector, crawled_at):
    data = fetch_json(session, RANKING_URL, params={"rid": 0, "type": "all"})
    time.sleep(DELAY)
    if data is not None:
        collector.add_list(data.get("list") or [], "全站排行榜", crawled_at)
    for rid, name in RANKING_REGIONS:
        data = fetch_json(session, RANKING_URL, params={"rid": rid, "type": "all"})
        time.sleep(DELAY)
        if data is not None:
            collector.add_list(data.get("list") or [], f"分区排行榜-{name}", crawled_at)


def select_rows(videos, max_rows=TARGET_MAX):
    rows = list(videos.values())
    if len(rows) <= max_rows:
        return rows
    groups = {}
    for row in rows:
        groups.setdefault(row["source"], []).append(row)
    selected = []
    index = 0
    while len(selected) < max_rows:
        for source_rows in groups.values():
            if index < len(source_rows):
                selected.append(source_rows[index])
                if len(selected) >= max_rows:
                    break
        index += 1
    return selected


DEFAULT_DATASET_ID = 1
DEFAULT_DATASET_NAME = "默认总样本库"


def ensure_all_tables(conn: sqlite3.Connection):
    """确保 datasets、videos（支持多样本库隔离）、topic_drafts 和 video_snapshots 四张表均已创建并完成无损迁移。"""
    cur = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. 样本库元数据表
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS datasets (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL UNIQUE,
            description TEXT DEFAULT '',
            source_type TEXT DEFAULT 'custom',
            is_default  INTEGER DEFAULT 0,
            created_at  TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        INSERT OR IGNORE INTO datasets (id, name, description, source_type, is_default, created_at)
        VALUES (1, ?, '系统内置与默认汇总样本库（受保护，不可删除）', 'default', 1, ?)
        """,
        (DEFAULT_DATASET_NAME, now_str),
    )

    # 2. 检查 videos 表是否已升级为多样本库结构（id PK + dataset_id + UNIQUE(dataset_id, bvid)）
    has_videos = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='videos'"
    ).fetchone() is not None

    create_new_videos_sql = """
        CREATE TABLE IF NOT EXISTS videos (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            dataset_id    INTEGER NOT NULL DEFAULT 1,
            bvid          TEXT NOT NULL,
            aid           INTEGER,
            title         TEXT,
            tname         TEXT,
            tid           INTEGER,
            author        TEXT,
            mid           INTEGER,
            pubdate       INTEGER,
            pub_datetime  TEXT,
            pub_hour      INTEGER,
            duration      INTEGER,
            view          INTEGER,
            danmaku       INTEGER,
            reply         INTEGER,
            favorite      INTEGER,
            coin          INTEGER,
            share         INTEGER,
            like          INTEGER,
            like_rate     REAL,
            coin_rate     REAL,
            favorite_rate REAL,
            desc          TEXT,
            pic           TEXT,
            source        TEXT,
            crawled_at    TEXT,
            keywords      TEXT,
            tags          TEXT,
            UNIQUE(dataset_id, bvid)
        )
    """

    if not has_videos:
        cur.execute(create_new_videos_sql)
    else:
        cols = [row[1] for row in cur.execute("PRAGMA table_info(videos)").fetchall()]
        if "keywords" not in cols:
            cur.execute("ALTER TABLE videos ADD COLUMN keywords TEXT")
            cols.append("keywords")
        if "tags" not in cols:
            cur.execute("ALTER TABLE videos ADD COLUMN tags TEXT")
            cols.append("tags")
        if "dataset_id" not in cols:
            # 无损迁移旧表到多样本库表：全部历史视频迁移至 dataset_id=1
            legacy_count = cur.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
            cur.execute("ALTER TABLE videos RENAME TO videos_legacy")
            cur.execute(create_new_videos_sql)
            field_list = ", ".join(FIELDS)
            cur.execute(
                f"INSERT OR IGNORE INTO videos (dataset_id, {field_list}) SELECT 1, {field_list} FROM videos_legacy"
            )
            new_count = cur.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
            if new_count < legacy_count:
                raise RuntimeError(f"videos 表迁移校验失败：旧表 {legacy_count} 条，新表 {new_count} 条")
            cur.execute("DROP TABLE videos_legacy")

    cur.execute("CREATE INDEX IF NOT EXISTS idx_videos_dataset_id ON videos (dataset_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_videos_dataset_view ON videos (dataset_id, view DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_videos_dataset_tname ON videos (dataset_id, tname)")

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS topic_drafts (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            title            TEXT NOT NULL,
            tname            TEXT DEFAULT '日常',
            planned_duration INTEGER DEFAULT 300,
            planned_pub_hour INTEGER DEFAULT 19,
            predicted_prob   REAL DEFAULT 0.0,
            reference_bvid   TEXT DEFAULT '',
            reference_title  TEXT DEFAULT '',
            ai_notes         TEXT DEFAULT '',
            status           TEXT DEFAULT '待拍',
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS video_snapshots (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            bvid        TEXT NOT NULL,
            title       TEXT,
            tname       TEXT,
            view        INTEGER DEFAULT 0,
            like        INTEGER DEFAULT 0,
            coin        INTEGER DEFAULT 0,
            favorite    INTEGER DEFAULT 0,
            danmaku     INTEGER DEFAULT 0,
            reply       INTEGER DEFAULT 0,
            snapshot_at TEXT NOT NULL
        )
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_bvid ON video_snapshots (bvid)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_time ON video_snapshots (snapshot_at)")

    draft_cnt = cur.execute("SELECT COUNT(*) FROM topic_drafts").fetchone()[0]
    if draft_cnt == 0:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        seed_drafts = [
            (
                "【实测】大学生 4000 元价位轻薄本避坑指南：3 款热门机型深度对比",
                "数码",
                480,
                19,
                0.56,
                "BV1sK4y1Z7z1",
                "2025全球最全电脑故障解决指南",
                "AI 建议：标题中加入具体预算数字和“避坑指南”关键词，前 15 秒直接放续航与跑分对比表，预计晚 19:00 发布效果最佳。",
                "拍摄中",
                now,
                now,
            ),
            (
                "一个人去老城区拍人文纪录片：为什么大家越来越爱看真实生活？",
                "日常",
                600,
                20,
                0.64,
                "BV1MN4y177PB",
                "回村三天，二舅治好了我的精神内耗",
                "AI 建议：日常赛道高播放视频偏好真实叙事与情绪共鸣，控制节奏在 8-12 分钟，结尾引导评论区分享家乡故事提升互动率。",
                "待拍",
                now,
                now,
            ),
        ]
        cur.executemany(
            """
            INSERT INTO topic_drafts (
                title, tname, planned_duration, planned_pub_hour, predicted_prob,
                reference_bvid, reference_title, ai_notes, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            seed_drafts,
        )

    conn.commit()


def ensure_table(conn: sqlite3.Connection):
    ensure_all_tables(conn)


def record_snapshots_from_rows(
    rows: List[Dict[str, Any]], db_path: Path = DB_PATH, snapshot_at: Optional[str] = None
) -> int:
    if not rows:
        return 0
    ts = snapshot_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(db_path)
    try:
        ensure_all_tables(conn)
        conn.executemany(
            """
            INSERT INTO video_snapshots (
                bvid, title, tname, view, like, coin, favorite, danmaku, reply, snapshot_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["bvid"],
                    r.get("title", ""),
                    r.get("tname", ""),
                    int(r.get("view") or 0),
                    int(r.get("like") or 0),
                    int(r.get("coin") or 0),
                    int(r.get("favorite") or 0),
                    int(r.get("danmaku") or 0),
                    int(r.get("reply") or 0),
                    ts,
                )
                for r in rows
            ],
        )
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def seed_initial_snapshots(db_path: Path = DB_PATH) -> int:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        cnt = conn.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0]
        if cnt > 0:
            return 0
        rows = conn.execute(
            "SELECT bvid, title, tname, view, like, coin, favorite, danmaku, reply, crawled_at FROM videos"
        ).fetchall()
        if not rows:
            return 0
        fallback_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.executemany(
            """
            INSERT INTO video_snapshots (
                bvid, title, tname, view, like, coin, favorite, danmaku, reply, snapshot_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["bvid"], r["title"], r["tname"],
                    int(r["view"] or 0), int(r["like"] or 0), int(r["coin"] or 0),
                    int(r["favorite"] or 0), int(r["danmaku"] or 0), int(r["reply"] or 0),
                    r["crawled_at"] or fallback_ts,
                )
                for r in rows
            ],
        )
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def export_db_to_csv(db_path: Path = DB_PATH, csv_path: Path = CSV_PATH, dataset_id: Optional[int] = 1):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        if dataset_id and dataset_id > 0:
            rows = conn.execute(
                f"SELECT {', '.join(FIELDS)} FROM videos WHERE dataset_id = ? ORDER BY view DESC",
                (dataset_id,),
            ).fetchall()
        else:
            rows = conn.execute(f"SELECT {', '.join(FIELDS)} FROM videos ORDER BY view DESC").fetchall()
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            for r in rows:
                writer.writerow({k: r[k] for k in FIELDS})
        return len(rows)
    finally:
        conn.close()


def backfill_keywords(db_path: Path = DB_PATH, csv_path: Path = CSV_PATH, force: bool = False):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        rows = conn.execute("SELECT id, bvid, title, desc, tname, keywords, tags FROM videos").fetchall()
        updates = []
        for r in rows:
            if force or not (r["keywords"] or "").strip():
                kw = extract_keywords(r["title"] or "", r["desc"] or "", r["tname"] or "", top_k=5, tags=r["tags"] or "")
                updates.append((kw, r["id"]))
        if updates:
            conn.executemany("UPDATE videos SET keywords = ? WHERE id = ?", updates)
            conn.commit()
        total = len(rows)
    finally:
        conn.close()

    seed_initial_snapshots(db_path)
    export_db_to_csv(db_path, csv_path, dataset_id=1)
    return {"total": total, "updated": len(updates)}


def upsert_sqlite(rows, db_path: Path = DB_PATH, dataset_id: int = 1):
    ds_id = max(1, int(dataset_id or 1))
    conn = sqlite3.connect(db_path)
    try:
        ensure_all_tables(conn)
        cur = conn.cursor()
        before = cur.execute("SELECT COUNT(*) FROM videos WHERE dataset_id = ?", (ds_id,)).fetchone()[0]
        columns = "dataset_id, " + ", ".join(FIELDS)
        placeholders = ", ".join(["?"] * (len(FIELDS) + 1))
        update_cols = ", ".join(f"{f}=excluded.{f}" for f in FIELDS if f != "bvid")
        cur.executemany(
            f"""
            INSERT INTO videos ({columns}) VALUES ({placeholders})
            ON CONFLICT(dataset_id, bvid) DO UPDATE SET {update_cols}
            """,
            [(ds_id, *[row[field] for field in FIELDS]) for row in rows],
        )
        conn.commit()
        after = cur.execute("SELECT COUNT(*) FROM videos WHERE dataset_id = ?", (ds_id,)).fetchone()[0]
        return {"before": before, "after": after, "newly_added": max(0, after - before), "dataset_id": ds_id}
    finally:
        conn.close()


def create_dataset(
    db_path: Path = DB_PATH,
    name: str = "",
    description: str = "",
    source_type: str = "custom",
    auto_suffix: bool = False,
) -> Dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        clean_name = f"样本库_{datetime.now().strftime('%m%d_%H%M')}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        final_name = clean_name
        if auto_suffix:
            idx = 1
            while conn.execute("SELECT 1 FROM datasets WHERE name = ?", (final_name,)).fetchone():
                idx += 1
                final_name = f"{clean_name}_{idx}"
        cur = conn.execute(
            """
            INSERT INTO datasets (name, description, source_type, is_default, created_at)
            VALUES (?, ?, ?, 0, ?)
            """,
            (final_name, (description or "").strip(), source_type or "custom", now_str),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM datasets WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def get_dataset_by_id(db_path: Path = DB_PATH, dataset_id: int = 1) -> Optional[Dict[str, Any]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        row = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_datasets_with_stats(db_path: Path = DB_PATH) -> Dict[str, Any]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        ensure_all_tables(conn)
        rows = conn.execute(
            """
            SELECT
                d.id,
                d.name,
                d.description,
                d.source_type,
                d.is_default,
                d.created_at,
                COUNT(v.id) AS video_count,
                COUNT(DISTINCT CASE WHEN v.tname IS NOT NULL AND v.tname != '' THEN v.tname END) AS categories_count,
                COALESCE(CAST(ROUND(AVG(v.view)) AS INTEGER), 0) AS avg_view
            FROM datasets d
            LEFT JOIN videos v ON v.dataset_id = d.id
            GROUP BY d.id
            ORDER BY d.is_default DESC, d.id DESC
            """
        ).fetchall()
        total_unique = conn.execute("SELECT COUNT(DISTINCT bvid) FROM videos").fetchone()[0]
        items = [dict(r) for r in rows]
        for it in items:
            it["is_default"] = bool(it["is_default"])
        return {"items": items, "total": len(items), "total_unique_videos": int(total_unique)}
    finally:
        conn.close()


def run_incremental_crawl(
    db_path: Path = DB_PATH,
    csv_path: Path = CSV_PATH,
    max_rows: int = 150,
    dataset_id: int = 1,
):
    ds_id = max(1, int(dataset_id or 1))
    crawled_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    session = create_bilibili_session(warm_cookies=True)
    collector = Collector()

    crawl_popular(session, collector, crawled_at, max_pages=3)
    data = fetch_json(session, RANKING_URL, params={"rid": 0, "type": "all"})
    if data is not None:
        collector.add_list(data.get("list") or [], "全站排行榜", crawled_at)

    rows = select_rows(collector.videos, max_rows=max_rows)
    if not rows:
        return {
            "fetched": 0,
            "newly_added": 0,
            "snapshots_recorded": 0,
            "total_videos": 0,
            "dataset_id": ds_id,
            "updated_at": crawled_at,
        }

    stats = upsert_sqlite(rows, db_path, dataset_id=ds_id)
    snap_cnt = record_snapshots_from_rows(rows, db_path, snapshot_at=crawled_at)
    if ds_id == 1:
        export_db_to_csv(db_path, csv_path, dataset_id=1)
    return {
        "fetched": len(rows),
        "newly_added": stats["newly_added"],
        "snapshots_recorded": snap_cnt,
        "total_videos": stats["after"],
        "dataset_id": ds_id,
        "updated_at": crawled_at,
    }


def main():
    crawled_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    session = create_bilibili_session(warm_cookies=False)
    collector = Collector()

    start = time.time()
    crawl_precious(session, collector, crawled_at)
    crawl_ranking(session, collector, crawled_at)
    crawl_popular(session, collector, crawled_at)

    rows = select_rows(collector.videos, max_rows=TARGET_MAX)
    if not rows:
        print("没有采集到任何数据，请检查网络或接口是否可用。")
        return

    stats = upsert_sqlite(rows, DB_PATH)
    record_snapshots_from_rows(rows, DB_PATH, snapshot_at=crawled_at)
    export_db_to_csv(DB_PATH, CSV_PATH)
    print(f"采集完成：本次入库 {len(rows)} 条 | 新增 {stats['newly_added']} 条 | 总量 {stats['after']} 条 | 耗时 {time.time() - start:.1f}s")




# ---------------------------------------------------------------------------
# 六、自定义时间段批量采集（最高 10,000 条）与热评情感分析（v3.0）
# ---------------------------------------------------------------------------

import html as _html
import math as _math
import threading as _threading
from datetime import timedelta as _timedelta

SEARCH_URL = "https://api.bilibili.com/x/web-interface/search/type"
REPLY_MAIN_URL = "https://api.bilibili.com/x/v2/reply/main"
REPLY_SUB_URL = "https://api.bilibili.com/x/v2/reply/reply"

DEFAULT_SEARCH_KEYWORDS = [
    "数码", "美食", "日常", "游戏", "知识", "影视", "科技", "汽车",
    "音乐", "动画", "健身", "旅游", "编程", "评测", "纪录片", "搞笑",
]


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return int(val)
    s = str(val).strip()
    if not s or s == "--":
        return default
    try:
        return int(float(s))
    except ValueError:
        return default


def _strip_html_tags(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"<[^>]+>", "", str(text))
    return _html.unescape(cleaned).strip()


def _parse_duration_str(val: Any) -> int:
    """将 '12:34' 或 '1:02:34' 转为秒数。"""
    if isinstance(val, (int, float)):
        return int(val)
    s = str(val or "").strip()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    parts = [p for p in s.split(":") if p.isdigit()]
    if len(parts) == 2:
        return int(parts[0]) * 60 + int(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    return 0


def parse_search_video(item: Dict[str, Any], source: str, crawled_at: str) -> Optional[Dict[str, Any]]:
    """解析 /x/web-interface/search/type 返回的单条视频记录。"""
    bvid = (item.get("bvid") or "").strip()
    if not bvid:
        m = re.search(r"(BV[0-9A-Za-z]{10})", str(item.get("arcurl") or ""))
        bvid = m.group(1) if m else ""
    if not bvid:
        return None

    pubdate = _safe_int(item.get("pubdate"), 0)
    if pubdate > 0:
        pub_dt = datetime.fromtimestamp(pubdate)
        pub_datetime = pub_dt.strftime("%Y-%m-%d %H:%M:%S")
        pub_hour = pub_dt.hour
    else:
        pub_datetime, pub_hour = "", 12

    view = _safe_int(item.get("play"), 0)
    like = _safe_int(item.get("like"), 0)
    coin = _safe_int(item.get("coins") or item.get("coin"), 0)
    favorite = _safe_int(item.get("favorites"), 0)
    danmaku = _safe_int(item.get("video_review"), 0)
    reply = _safe_int(item.get("review"), 0)
    share = _safe_int(item.get("share"), 0)

    title = _strip_html_tags(item.get("title") or "")
    tname = (item.get("typename") or "其他").strip() or "其他"
    tid = _safe_int(item.get("typeid"), 0)
    desc = _strip_html_tags(item.get("description") or "").replace("\r", " ").replace("\n", " ").strip()
    pic = str(item.get("pic") or "").strip()
    if pic.startswith("//"):
        pic = "https:" + pic
    tags = _strip_html_tags(item.get("tag") or "")
    keywords = extract_keywords(title, desc, tname, top_k=5, tags=tags)

    return {
        "bvid": bvid,
        "aid": _safe_int(item.get("aid") or item.get("id"), 0),
        "title": title,
        "tname": tname,
        "tid": tid,
        "author": (item.get("author") or "").strip(),
        "mid": _safe_int(item.get("mid"), 0),
        "pubdate": pubdate,
        "pub_datetime": pub_datetime,
        "pub_hour": pub_hour,
        "duration": _parse_duration_str(item.get("duration")),
        "view": view,
        "danmaku": danmaku,
        "reply": reply,
        "favorite": favorite,
        "coin": coin,
        "share": share,
        "like": like,
        "like_rate": safe_rate(like, view),
        "coin_rate": safe_rate(coin, view),
        "favorite_rate": safe_rate(favorite, view),
        "desc": desc,
        "pic": pic,
        "source": source,
        "crawled_at": crawled_at,
        "keywords": keywords,
        "tags": tags,
    }


def _split_date_windows(start_ts: int, end_ts: int, num_slices: int) -> List[tuple]:
    """将 [start_ts, end_ts] 切分为若干连续时间子窗口，用于突破单关键词 1,000 条翻页上限。"""
    if num_slices <= 1 or end_ts <= start_ts:
        return [(start_ts, end_ts)]
    total_span = end_ts - start_ts + 1
    min_window = 86400  # 至少 1 天一个窗口
    actual_slices = min(num_slices, max(1, total_span // min_window))
    if actual_slices <= 1:
        return [(start_ts, end_ts)]
    step = total_span // actual_slices
    windows = []
    cur = start_ts
    for i in range(actual_slices):
        w_end = end_ts if i == actual_slices - 1 else min(end_ts, cur + step - 1)
        windows.append((cur, w_end))
        cur = w_end + 1
        if cur > end_ts:
            break
    return windows


def _sleep_interruptible(seconds: float, stop_event: Optional[_threading.Event] = None) -> bool:
    """可中断等待：若等待期间收到停止信号则立刻返回 True。"""
    end_at = time.monotonic() + max(0.0, seconds)
    while time.monotonic() < end_at:
        if stop_event and stop_event.is_set():
            return True
        time.sleep(min(0.4, max(0.0, end_at - time.monotonic())))
    return bool(stop_event and stop_event.is_set())



def is_relevant_to_keyword(keyword: str, title: str, tag: str = "", desc: str = "") -> bool:
    """严格相关性判断：关键词整体出现在标题或官方标签中即相关；
    对长度 > 3 的多词/长中文关键词，若其有意义的 jieba 分词至少 50% 出现在 标题+标签 中也视为相关；
    简介仅作为补充校验。"""
    kw = (keyword or "").strip().lower()
    if not kw:
        return True
    title_c = _strip_html_tags(title or "").lower()
    tag_c = _strip_html_tags(tag or "").lower()
    desc_c = _strip_html_tags(desc or "").lower()
    primary = f"{title_c} {tag_c}"
    # 去掉空白后再比对一次，兼容「P y t h o n」之类写法
    kw_nospace = re.sub(r"\s+", "", kw)
    if kw in primary or (kw_nospace and kw_nospace in re.sub(r"\s+", "", primary)):
        return True
    if len(kw) > 3:
        tokens = []
        for t in jieba.lcut(kw):
            t = t.strip().lower()
            if len(t) >= 2 and not t.isdigit() and t not in STOPWORDS and re.search(r"[\u4e00-\u9fa5a-z]", t):
                tokens.append(t)
        tokens = list(dict.fromkeys(tokens))
        if len(tokens) >= 2 or (len(tokens) == 1 and tokens[0] != kw):
            hit = sum(1 for t in tokens if t in primary)
            if hit / len(tokens) >= 0.5:
                return True
    # 简介补充校验：关键词整体出现在简介中
    if kw in desc_c:
        return True
    return False


def crawl_custom_range(
    start_date: str,
    end_date: str,
    target_count: int = 1000,
    keywords: Optional[List[str]] = None,
    order: str = "totalrank",
    speed_mode: str = "standard",
    strict_relevance: bool = True,
    dataset_id: int = 1,
    db_path: Path = DB_PATH,
    csv_path: Path = CSV_PATH,
    stop_event: Optional[_threading.Event] = None,
    progress_callback=None,
) -> Dict[str, Any]:
    """
    按自定义发布时间段与目标条数（最高 10,000 条）批量采集 B站视频。
    - 支持 standard（0.9~1.3s 随机抖动）与 safe（1.6~2.4s 稳健防限流）两种速率模式
    - 遇到 HTTP 412/429/503 或 B站 code in (-352, -412, -509, -799) 自动指数退避并刷新 buvid3 Cookie 重试
    - 连续 3 次请求仍触发限流时自动安全落盘并体面结束，绝不卡死进度条
    - 每页（或每 50 条）即时写入 SQLite，保证中途停止或限流零数据丢失
    """
    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
    start_ts = int(start_dt.timestamp())
    end_ts = int(end_dt.timestamp())
    if end_ts < start_ts:
        start_ts, end_ts = end_ts, start_ts

    target_count = max(50, min(10000, int(target_count)))
    valid_orders = {"totalrank", "click", "pubdate", "dm", "stow"}
    order = order if order in valid_orders else "totalrank"
    strict_relevance = bool(strict_relevance)
    speed_mode = "safe" if str(speed_mode).lower() == "safe" else "standard"
    delay_range = (1.6, 2.4) if speed_mode == "safe" else (0.9, 1.3)

    kw_list = [k.strip() for k in (keywords or []) if k and k.strip()]
    if not kw_list:
        kw_list = list(DEFAULT_SEARCH_KEYWORDS)

    # 若目标条数超出单轮关键词上限，自动切分时间窗口
    slices_needed = 1
    if target_count > len(kw_list) * 900:
        slices_needed = _math.ceil(target_count / max(1, len(kw_list) * 750))
    windows = _split_date_windows(start_ts, end_ts, slices_needed)

    started_mono = time.monotonic()
    crawled_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    session = create_bilibili_session(warm_cookies=True, rotate_ua=True)

    seen_bvids: set = set()
    pending_batch: List[Dict[str, Any]] = []
    fetched_count = 0
    inserted_count = 0
    rate_limit_hits = 0
    consecutive_rate_limits = 0
    stopped = False
    rate_limited = False
    filtered_out_count = 0

    def emit(kw: str, page: int, win_label: str, detail: str, msg: Optional[str] = None):
        if progress_callback:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            pct = min(100.0, round(fetched_count / max(1, target_count) * 100, 1))
            progress_callback({
                "fetched_count": fetched_count,
                "inserted_count": inserted_count,
                "target_count": target_count,
                "percent": pct,
                "current_keyword": kw,
                "current_page": page,
                "current_window": win_label,
                "status_detail": detail,
                "message": msg or detail,
                "rate_limit_hits": rate_limit_hits,
                "filtered_out_count": filtered_out_count,
                "elapsed_seconds": round(time.monotonic() - started_mono, 1),
                "last_updated_at": now_str,
            })

    ds_id = max(1, int(dataset_id or 1))

    def flush_batch():
        nonlocal inserted_count
        if not pending_batch:
            return
        stats = upsert_sqlite(pending_batch, db_path, dataset_id=ds_id)
        record_snapshots_from_rows(pending_batch, db_path, snapshot_at=crawled_at)
        inserted_count += stats["newly_added"]
        pending_batch.clear()

    mode_label = "稳健模式" if speed_mode == "safe" else "标准模式"
    emit(
        kw_list[0],
        0,
        f"{start_date} ~ {end_date}",
        f"已初始化会话（{mode_label}），开始按时间段采集...",
    )

    backoff_schedule = [4, 8, 14]
    rate_limit_codes = {-352, -412, -509, -799}

    try:
        for w_start, w_end in windows:
            if fetched_count >= target_count or stopped or rate_limited:
                break
            if stop_event and stop_event.is_set():
                stopped = True
                break

            w_label = (
                f"{datetime.fromtimestamp(w_start).strftime('%Y-%m-%d')} ~ "
                f"{datetime.fromtimestamp(w_end).strftime('%Y-%m-%d')}"
            )

            for kw in kw_list:
                if fetched_count >= target_count or stopped or rate_limited:
                    break
                if stop_event and stop_event.is_set():
                    stopped = True
                    break

                empty_pages_in_row = 0

                for page in range(1, 21):
                    if fetched_count >= target_count or stopped or rate_limited:
                        break
                    if stop_event and stop_event.is_set():
                        stopped = True
                        break

                    emit(kw, page, w_label, f"正在采集「{kw}」第 {page} 页...")

                    params = {
                        "search_type": "video",
                        "keyword": kw,
                        "order": order,
                        "page": page,
                        "page_size": 50,
                        "pubtime_begin_s": w_start,
                        "pubtime_end_s": w_end,
                    }

                    data = None
                    req_rate_limited = False

                    for attempt in range(3):
                        if stop_event and stop_event.is_set():
                            stopped = True
                            break
                        try:
                            resp = session.get(SEARCH_URL, params=params, timeout=TIMEOUT)
                            if resp.status_code == 200:
                                j = resp.json()
                                code = j.get("code")
                                if code == 0:
                                    data = j.get("data")
                                    req_rate_limited = False
                                    consecutive_rate_limits = 0
                                    break
                                if code in rate_limit_codes:
                                    req_rate_limited = True
                                    rate_limit_hits += 1
                                    if attempt < 2:
                                        wait_s = backoff_schedule[attempt]
                                        emit(
                                            kw,
                                            page,
                                            w_label,
                                            f"触发限流（code={code}），等待 {wait_s} 秒并刷新 Cookie 后重试（第 {attempt + 1}/2 次）...",
                                        )
                                        if _sleep_interruptible(wait_s, stop_event):
                                            stopped = True
                                            break
                                        session = create_bilibili_session(warm_cookies=True, rotate_ua=True)
                                        continue
                                    break
                                # 其他非 0 状态码（如无结果）直接结束当前页
                                break
                            elif resp.status_code in (412, 429, 503):
                                req_rate_limited = True
                                rate_limit_hits += 1
                                if attempt < 2:
                                    wait_s = backoff_schedule[attempt]
                                    emit(
                                        kw,
                                        page,
                                        w_label,
                                        f"触发限流（HTTP {resp.status_code}），等待 {wait_s} 秒并刷新 Cookie 后重试（第 {attempt + 1}/2 次）...",
                                    )
                                    if _sleep_interruptible(wait_s, stop_event):
                                        stopped = True
                                        break
                                    session = create_bilibili_session(warm_cookies=True, rotate_ua=True)
                                    continue
                                break
                            else:
                                # 其他异常 HTTP 状态码，短暂等待后重试
                                if attempt < 2:
                                    if _sleep_interruptible(2.0, stop_event):
                                        stopped = True
                                        break
                                    continue
                                break
                        except (requests.RequestException, ValueError) as exc:
                            if attempt < 2:
                                wait_s = 2.0 * (attempt + 1)
                                emit(kw, page, w_label, f"网络波动（{type(exc).__name__}），{int(wait_s)} 秒后重试...")
                                if _sleep_interruptible(wait_s, stop_event):
                                    stopped = True
                                    break
                                session = create_bilibili_session(warm_cookies=True, rotate_ua=True)
                                continue
                            break

                    if stopped:
                        break

                    if req_rate_limited and data is None:
                        consecutive_rate_limits += 1
                        if consecutive_rate_limits >= 3:
                            rate_limited = True
                            flush_batch()
                            emit(
                                kw,
                                page,
                                w_label,
                                f"连续 3 次触发 B站限流，已安全保存本次新增 {inserted_count} 条视频并自动结束。",
                            )
                            break
                        # 换下一个关键词前稍作冷却
                        if _sleep_interruptible(backoff_schedule[-1], stop_event):
                            stopped = True
                            break
                        break

                    items = (data or {}).get("result") or []
                    if not items:
                        empty_pages_in_row += 1
                        if empty_pages_in_row >= 2:
                            break
                        continue

                    page_added = 0
                    page_filtered = 0
                    for raw in items:
                        if fetched_count >= target_count:
                            break
                        row = parse_search_video(raw, source=f"时间段采集:{kw}", crawled_at=crawled_at)
                        if not row or row["bvid"] in seen_bvids:
                            continue
                        # 严格校验发布时间在选定区间内
                        if row["pubdate"] > 0 and not (start_ts <= row["pubdate"] <= end_ts):
                            continue
                        # 严格相关性过滤：剔除与搜索关键词无关的跑题视频
                        if strict_relevance and not is_relevant_to_keyword(
                            kw, row.get("title", ""), row.get("tags", ""), row.get("desc", "")
                        ):
                            seen_bvids.add(row["bvid"])
                            filtered_out_count += 1
                            page_filtered += 1
                            continue
                        seen_bvids.add(row["bvid"])
                        pending_batch.append(row)
                        fetched_count += 1
                        page_added += 1

                    # 本页有结果但全部被相关性过滤掉时继续翻页，不视为空页
                    if page_added == 0 and page_filtered == 0:
                        empty_pages_in_row += 1
                    elif page_added > 0:
                        empty_pages_in_row = 0

                    # 每满 50 条或每页结束即时刷盘，确保中途停止/限流零丢失
                    if len(pending_batch) >= 50 or pending_batch:
                        flush_batch()

                    emit(
                        kw,
                        page,
                        w_label,
                        f"正在采集「{kw}」第 {page} 页（本页 +{page_added}，累计 {fetched_count}/{target_count}，已新增 {inserted_count}"
                        + (f"，已过滤无关 {filtered_out_count} 条" if strict_relevance else "")
                        + "）",
                    )

                    if empty_pages_in_row >= 2:
                        break

                    num_pages = _safe_int((data or {}).get("numPages"), 20)
                    if page >= num_pages or len(items) < 20:
                        break

                    if fetched_count < target_count:
                        jitter = random.uniform(delay_range[0], delay_range[1])
                        if _sleep_interruptible(jitter, stop_event):
                            stopped = True
                            break
    finally:
        # 无论正常完成、手动停止、触发限流还是异常，均强制刷盘；仅默认库同步导出主 CSV
        try:
            flush_batch()
        except Exception:
            pass
        if ds_id == 1:
            try:
                export_db_to_csv(db_path, csv_path, dataset_id=1)
            except Exception:
                pass

    conn = sqlite3.connect(db_path)
    try:
        total_videos = conn.execute("SELECT COUNT(*) FROM videos WHERE dataset_id = ?", (ds_id,)).fetchone()[0]
    finally:
        conn.close()

    status = "rate_limited" if rate_limited else ("stopped" if stopped else "completed")
    return {
        "fetched_count": fetched_count,
        "inserted_count": inserted_count,
        "total_videos": total_videos,
        "dataset_id": ds_id,
        "stopped": stopped,
        "rate_limited": rate_limited,
        "rate_limit_hits": rate_limit_hits,
        "filtered_out_count": filtered_out_count,
        "strict_relevance": strict_relevance,
        "order": order,
        "status": status,
        "elapsed_seconds": round(time.monotonic() - started_mono, 1),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

def fetch_video_comments(aid: int, max_count: int = 50) -> Dict[str, Any]:
    """
    免登录采集单条视频的热评与子评论（最多 max_count 条）：
    1. /x/v2/reply/main?mode=3（热门）与 mode=2（最新）获取主评论与置顶/嵌套回复
    2. /x/v2/reply/reply 拉取热评楼中楼，轻松凑满 30~50 条真实观众评论
    """
    if not aid:
        return {"ok": False, "message": "缺少视频 aid，无法拉取评论。", "comments": [], "total_reply_count": 0}

    session = create_bilibili_session(warm_cookies=True)
    collected: Dict[int, Dict[str, Any]] = {}
    root_ids: List[int] = []
    total_reply_count = 0

    def add_reply_obj(rep: Dict[str, Any]):
        if not isinstance(rep, dict):
            return
        rpid = _safe_int(rep.get("rpid"), 0)
        msg = ((rep.get("content") or {}).get("message") or "").strip()
        msg_clean = re.sub(r"\s+", " ", msg)
        if not rpid or not msg_clean or rpid in collected:
            return
        member = rep.get("member") or {}
        collected[rpid] = {
            "rpid": rpid,
            "uname": member.get("uname") or "B站用户",
            "message": msg_clean,
            "like": _safe_int(rep.get("like"), 0),
            "ctime": _safe_int(rep.get("ctime"), 0),
        }

    try:
        for mode in (3, 2):
            resp = session.get(
                REPLY_MAIN_URL,
                params={"type": 1, "oid": aid, "mode": mode, "ps": 20},
                timeout=10,
            )
            if resp.status_code != 200:
                continue
            j = resp.json()
            code = j.get("code")
            if code == 12002:
                return {"ok": False, "message": "该视频已关闭评论区。", "comments": [], "total_reply_count": 0}
            if code != 0:
                continue
            data = j.get("data") or {}
            cursor_cnt = _safe_int((data.get("cursor") or {}).get("all_count"), 0)
            if cursor_cnt > total_reply_count:
                total_reply_count = cursor_cnt

            top_upper = (data.get("top") or {}).get("upper")
            if top_upper:
                add_reply_obj(top_upper)
            for rep in data.get("replies") or []:
                add_reply_obj(rep)
                rpid = _safe_int(rep.get("rpid"), 0)
                if rpid and rpid not in root_ids:
                    root_ids.append(rpid)
                for sub in rep.get("replies") or []:
                    add_reply_obj(sub)

        # 通过楼中楼接口补足更多真实评论
        for root_id in root_ids[:3]:
            if len(collected) >= max_count:
                break
            resp = session.get(
                REPLY_SUB_URL,
                params={"type": 1, "oid": aid, "root": root_id, "pn": 1, "ps": 20},
                timeout=10,
            )
            if resp.status_code != 200:
                continue
            j = resp.json()
            if j.get("code") != 0:
                continue
            for sub in (j.get("data") or {}).get("replies") or []:
                add_reply_obj(sub)
                if len(collected) >= max_count:
                    break
    except (requests.RequestException, ValueError) as exc:
        if not collected:
            return {"ok": False, "message": f"拉取评论失败：{exc}", "comments": [], "total_reply_count": 0}

    comments = sorted(collected.values(), key=lambda x: x["like"], reverse=True)[:max_count]
    if not comments:
        return {"ok": False, "message": "暂未获取到公开评论数据（可能评论为空或暂受限）。", "comments": [], "total_reply_count": total_reply_count}
    return {"ok": True, "message": "ok", "comments": comments, "total_reply_count": total_reply_count}


def analyze_comments_sentiment(comments: List[Dict[str, Any]]) -> Dict[str, Any]:
    """使用 SnowNLP 对视频评论做情感极性分类，并用 jieba 提取观众高频讨论词。"""
    if not comments:
        return {
            "available": False,
            "message": "暂无可分析的评论数据。",
            "total_analyzed": 0,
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

    from snownlp import SnowNLP

    pos_cnt = neu_cnt = neg_cnt = 0
    scores: List[float] = []
    enriched: List[Dict[str, Any]] = []
    corpus_parts: List[str] = []

    for c in comments:
        msg = c["message"]
        # 去除纯表情占位符如 [笑哭] 后再打分，避免失真
        plain = re.sub(r"\[[^\]]+\]", "", msg).strip()
        target_text = plain if plain else msg
        try:
            sc = float(SnowNLP(target_text).sentiments)
        except Exception:
            sc = 0.5
        scores.append(sc)
        if sc >= 0.6:
            pos_cnt += 1
            s_label, s_type = "正面好评", "positive"
        elif sc > 0.4:
            neu_cnt += 1
            s_label, s_type = "中性客观", "neutral"
        else:
            neg_cnt += 1
            s_label, s_type = "负面吐槽", "negative"

        corpus_parts.append(plain)
        enriched.append({
            "uname": c["uname"],
            "message": msg[:180],
            "like": c["like"],
            "score": round(sc, 3),
            "sentiment_label": s_label,
            "sentiment_type": s_type,
        })

    total = len(enriched)
    pos_pct = round(pos_cnt / total * 100, 1)
    neu_pct = round(neu_cnt / total * 100, 1)
    neg_pct = round(neg_cnt / total * 100, 1)
    avg_score = round((sum(scores) / total) * 100, 1)

    # jieba 提取热评高频词
    corpus = clean_text_for_keywords(" ".join(corpus_parts))
    hot_words: List[str] = []
    if corpus:
        raw_tags = jieba.analyse.extract_tags(corpus, topK=20, withWeight=False)
        for tag in raw_tags:
            t = tag.strip().lower()
            if len(t) >= 2 and not t.isdigit() and t not in STOPWORDS:
                hot_words.append(tag.strip())
            if len(hot_words) >= 10:
                break

    return {
        "available": True,
        "message": f"已采集并分析 {total} 条真实观众热评",
        "total_analyzed": total,
        "avg_score": avg_score,
        "positive_count": pos_cnt,
        "neutral_count": neu_cnt,
        "negative_count": neg_cnt,
        "positive_pct": pos_pct,
        "neutral_pct": neu_pct,
        "negative_pct": neg_pct,
        "distribution": [
            {"name": "正面好评", "value": pos_cnt, "pct": pos_pct},
            {"name": "中性客观", "value": neu_cnt, "pct": neu_pct},
            {"name": "负面吐槽", "value": neg_cnt, "pct": neg_pct},
        ],
        "keywords": hot_words,
        "sample_comments": enriched[:8],
    }


if __name__ == "__main__":
    main()
