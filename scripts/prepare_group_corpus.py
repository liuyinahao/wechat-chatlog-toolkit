#!/usr/bin/env python3
"""
WeChat group chat cleaning, statistics, interaction analysis, and per-member corpus slicing.

Zero third-party dependencies (Python 3.9+ standard library only).

Outputs (written to --outdir):
  - group_overview.json
  - group_interactions.md
  - members/<rank>_<safe_name>_full.txt
  - members/<rank>_<safe_name>_digest.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import re
import statistics
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

DEFAULT_TARGET: Optional[str] = None
DEFAULT_OUTDIR = "./output/corpus"
DEFAULT_TZ_OFFSET_HOURS = 8
SELF_FALLBACK_NAME = "我(导出账号)"

NUMERIC_TYPE_MAP: Dict[int, str] = {
    1: "text",
    3: "image",
    34: "voice",
    42: "card",
    43: "video",
    47: "sticker",
    48: "location",
    49: "appmsg",
    50: "voip",
    10000: "system",
    10002: "revoke",
}

STRING_TYPE_ALIASES: Dict[str, str] = {
    "text": "text",
    "txt": "text",
    "plain": "text",
    "chat": "text",
    "image": "image",
    "img": "image",
    "photo": "image",
    "picture": "image",
    "pic": "image",
    "voice": "voice",
    "audio": "voice",
    "card": "card",
    "contact": "card",
    "namecard": "card",
    "video": "video",
    "shortvideo": "video",
    "sticker": "sticker",
    "emoji": "sticker",
    "emotion": "sticker",
    "meme": "sticker",
    "location": "location",
    "loc": "location",
    "appmsg": "appmsg",
    "app": "appmsg",
    "share": "appmsg",
    "link": "appmsg",
    "xml": "appmsg",
    "file": "appmsg",
    "quote": "appmsg",
    "reply": "appmsg",
    "refer": "appmsg",
    "voip": "voip",
    "call": "voip",
    "system": "system",
    "sys": "system",
    "notice": "system",
    "pat": "system",
    "revoke": "revoke",
    "recall": "revoke",
}

APPMSG_SUBTYPE_LABELS: Dict[int, str] = {
    3: "音乐",
    4: "视频链接",
    5: "链接",
    6: "文件",
    8: "表情",
    19: "聊天记录",
    24: "笔记",
    33: "小程序",
    36: "小程序",
    51: "视频号",
    57: "引用回复",
    62: "拍一拍",
    63: "直播",
    74: "文件",
    2000: "转账",
    2001: "红包",
}

# Field alias tuples
CONV_ID_KEYS = (
    "conv_id",
    "session_id",
    "talker",
    "chat_id",
    "conversation_id",
    "room_id",
    "chatroom_id",
    "group_id",
)
CONV_NAME_KEYS = (
    "conv_name",
    "chat_room",
    "session_name",
    "talker_name",
    "talker_nickname",
    "display_name",
    "room_name",
    "room_nickname",
    "chat_name",
    "group_name",
    "chatroom_name",
)
SENDER_NAME_KEYS = (
    "sender_name",
    "sender_nickname",
    "sender_remark",
    "from_name",
    "from_nickname",
    "nick_name",
    "nickname",
    "author_name",
    "sender_display_name",
)
SENDER_ID_KEYS = (
    "sender_id",
    "sender_wxid",
    "from_id",
    "from_wxid",
    "wxid",
    "sender",
    "from",
    "from_user",
    "author",
)
TS_KEYS = (
    "ts",
    "timestamp",
    "create_time",
    "createTime",
    "CreateTime",
    "dt",
    "time",
    "str_time",
    "StrTime",
    "sent_at",
    "datetime",
    "created_at",
    "date",
    "msg_time",
)
TYPE_KEYS = ("type", "msg_type", "message_type", "Type", "kind", "content_type")
SUBTYPE_KEYS = ("sub_type", "SubType", "appmsg_type", "subtype")
CONTENT_KEYS = (
    "content",
    "text",
    "body",
    "message",
    "msg",
    "str_content",
    "StrContent",
    "raw_content",
)
MSG_ID_KEYS = (
    "msg_id",
    "server_id",
    "MsgSvrID",
    "id",
    "local_id",
    "localId",
    "message_id",
)
IS_SELF_KEYS = (
    "is_self",
    "is_sender",
    "isSender",
    "IsSender",
    "is_from_me",
    "from_me",
    "self",
)

# Regexes
CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
HTML_TAG_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
MENTION_RE = re.compile(r"@([^\s\u2005\u00a0@]{1,30})")
WECHAT_EMOJI_RE = re.compile(r"\[[\u4e00-\u9fffA-Za-z0-9_]{1,8}\]")
SENDER_PREFIX_RE = re.compile(
    r"^(wxid_[A-Za-z0-9_-]{3,64}|[A-Za-z0-9][A-Za-z0-9_.-]{3,40}):\r?\n",
    re.DOTALL,
)
SAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\r\n\t\x00-\x1f]+')
CHATLOG_QUOTE_RE = re.compile(
    r"^\[引用\s+([^:\]]+?):\s*(.*?)\]\s*(?:↳svrid:(\d+)\s*)?(?:@\d{4}-\d{2}-\d{2}\s*)?(.*)$",
    re.DOTALL,
)
CHATLOG_PAT_CARD_RE = re.compile(r"^\[卡片\s+type=62:\s*(.+?)\]$", re.DOTALL)
CHATLOG_LINK_RE = re.compile(r"^\[链接(?:\|[^\]]*)?\]\s*(.*)$", re.DOTALL)
CHATLOG_VIDEO_SHARE_RE = re.compile(r"^\[视频:\s*(.+?)\]$", re.DOTALL)
CHATLOG_FILE_SHARE_RE = re.compile(r"^\[文件:\s*(.+?)\]$", re.DOTALL)
CHATLOG_MERGE_RE = re.compile(r"^\[合并转发:\s*(.+?)\](.*)$", re.DOTALL)
CHATLOG_CARD_RE = re.compile(r"^\[卡片\s+type=(\d+):\s*(.+?)\]$", re.DOTALL)

QUESTION_RE = re.compile(
    r"[?？]|"
    r"(?:请问|有没有|有谁|谁知道|求问|求助|怎么|咋|为啥|为什么|干嘛|啥意思|什么意思|"
    r"能不能|可以吗|行吗|对吗|是不是|好不好|值得吗|推荐一下|求推荐|哪位|大佬们|"
    r"懂不懂|有人用过|如何|何意味|吗[！!。.~～]*$|呢[！!。.~～]*$)"
)

# Domain/dimension regexes for digest curation
TECH_WORK_BASE_PATTERN = (
    r"(?:python|Python|Java|TypeScript|JavaScript|Rust|Go|C\+\+|SQL|R语言|ggplot|"
    r"linux|Linux|macOS|bash|shell|docker|Docker|k8s|conda|git|GitHub|API|SDK|"
    r"服务器|集群|GPU|显卡|内存|算力|代码|脚本|报错|bug|Bug|debug|架构|数据库|"
    r"算法|模型|框架|部署|上线|测试|性能|优化|并发|缓存|接口|文档|重构|"
    r"大模型|LLM|AI|GPT|Claude|Gemini|DeepSeek|Cursor|Agent|agent|Prompt|"
    r"机器学习|深度学习|微调|训练|推理|数据集|统计学|方差|回归|聚类|降维|可视化|"
    r"论文|文章|投稿|审稿|拒稿|顶刊|文献|实验|课题|课题组|开题|答辩|组会|"
    r"项目|需求|方案|排期|复盘|周报|评审|预算|KPI|OKR|产品|运营|设计|"
    r"导师|老板|同事|客户|博士|硕士|读博|博后|毕业|实习|面试|offer|工资|待遇|"
    r"跳槽|转行|考研|保研|申博|基金|奖学金)"
)
TECH_ACADEMIC_RE = re.compile(TECH_WORK_BASE_PATTERN)


def build_domain_regex(extra_keywords: Optional[Sequence[str]] = None) -> re.Pattern:
    """Build tech/work/academic regex, optionally extended with user --domain-keywords."""
    if not extra_keywords:
        return TECH_ACADEMIC_RE
    tokens: List[str] = []
    for raw in extra_keywords:
        for part in re.split(r"[,，;；|\n]+", raw):
            kw = part.strip()
            if kw:
                tokens.append(re.escape(kw))
    if not tokens:
        return TECH_ACADEMIC_RE
    combined = f"(?:{TECH_WORK_BASE_PATTERN}|{'|'.join(tokens)})"
    return re.compile(combined, re.IGNORECASE)


PERSONALITY_TASTE_RE = re.compile(
    r"(?:喜欢|讨厌|最爱|沉迷|上头|心动|好看|颜值|身材|声音|声控|"
    r"帅哥|美女|女神|男神|小哥哥|小姐姐|恋爱|谈恋爱|对象|女朋友|男朋友|前任|相亲|结婚|暗恋|暧昧|表白|分手|"
    r"二次元|动漫|番|漫画|小说|电影|剧|音乐|歌|演唱会|展览|摄影|穿搭|审美|"
    r"游戏|原神|崩铁|王者|LOL|英雄联盟|CS|steam|Steam|switch|Switch|桌游|手办|谷子|"
    r"猫|狗|宠物|健身|跑步|球|旅游|美食|探店|咖啡|奶茶|喝酒|微醺|熬夜|通宵|失眠|"
    r"抽象|发电|乐子|绷不住|破防|笑死|离谱|逆天|无语|绝了|卧槽|我靠|哭死|"
    r"emo|抑郁|焦虑|摆烂|摸鱼|内卷|吃瓜|八卦|羡慕|酸了|哈哈哈哈|!!|！！|\?\?|？？)"
)

CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
EN_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_+#.-]{1,22}\b")

CJK_STOP_CHARS = set(
    "的了是在我有你他她它这那就都也还要会能可以不吗呢啊吧哦嗯呀嘛哈呵嘿哇啦呗着过给把被让跟和与或但而因为所以如果虽然然后而且就是不是没有一个什么怎么为什么觉得知道出来起来进去下去回来过去"
)
CJK_STOP_WORDS = {
    "不是", "就是", "没有", "一个", "这个", "那个", "什么", "怎么", "可以", "应该",
    "感觉", "觉得", "知道", "时候", "现在", "今天", "明天", "昨天", "一下", "一点",
    "真的", "还是", "或者", "因为", "所以", "如果", "但是", "然后", "不过", "而且",
    "自己", "大家", "他们", "我们", "你们", "东西", "问题", "这样", "那样", "这么",
    "那么", "的话", "不会", "不能", "不要", "不用", "不行", "不好", "不错", "已经",
    "好像", "可能", "大概", "其实", "本来", "一直", "一样", "一起", "开始", "出来",
    "起来", "看看", "看到", "看见", "以为", "发现", "需要", "直接", "比较", "非常",
    "特别", "完全", "基本", "应该", "确实", "肯定", "应该", "估计", "还有", "只有",
    "只要", "只是", "有点", "有些", "很多", "好多", "多少", "几个", "哪儿", "哪里",
    "怎么", "为啥", "干啥", "干嘛", "东西", "事情", "地方", "时间", "人了", "不了",
    "得了", "好了", "到了", "去了", "来了", "说了", "看了", "做了", "给了", "用了",
}
EN_STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "you", "are", "not", "but", "have",
    "from", "http", "https", "www", "com", "cn", "org", "net", "html", "xml", "img",
    "msg", "appmsg", "sha", "type", "svrid", "true", "false", "null", "none", "ok",
}


def clean_str(val: Any) -> str:
    if val is None:
        return ""
    if not isinstance(val, str):
        val = str(val)
    return CTRL_CHAR_RE.sub("", val).strip()


def first_non_empty(d: Dict[str, Any], keys: Sequence[str]) -> Any:
    for k in keys:
        if k in d:
            v = d[k]
            if v is not None and v != "":
                return v
    return None


def parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "yes", "y", "self", "out", "outgoing")
    return False


def make_tz(offset_hours: int) -> dt.timezone:
    return dt.timezone(dt.timedelta(hours=offset_hours))


def parse_datetime_string(s: str, default_tz: dt.timezone) -> Optional[dt.datetime]:
    text = s.strip()
    if not text:
        return None
    iso = text
    if iso.endswith(("Z", "z")):
        iso = iso[:-1] + "+00:00"
    iso = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", iso)
    if re.match(r"^\d{4}/\d{1,2}/\d{1,2}", iso):
        iso = iso.replace("/", "-", 2)
    m_frac = re.search(r"\.(\d+)", iso)
    if m_frac:
        frac = m_frac.group(1)
        if len(frac) not in (3, 6):
            padded = (frac + "000000")[:6]
            iso = iso[: m_frac.start(1)] + padded + iso[m_frac.end(1) :]
    try:
        parsed = dt.datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=default_tz)
        return parsed.astimezone(default_tz)
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y-%m-%dT%H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y.%m.%d %H:%M:%S",
        "%Y年%m月%d日 %H:%M:%S",
        "%Y年%m月%d日 %H:%M",
    ):
        try:
            parsed = dt.datetime.strptime(text, fmt)
            return parsed.replace(tzinfo=default_tz)
        except ValueError:
            continue
    return None


def parse_timestamp(raw: Any, tz: dt.timezone) -> Tuple[Optional[float], Optional[dt.datetime]]:
    if raw is None or raw == "":
        return None, None
    num: Optional[float] = None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        num = float(raw)
    elif isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None, None
        if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", s):
            try:
                num = float(s)
            except ValueError:
                num = None
        if num is None:
            parsed = parse_datetime_string(s, tz)
            if parsed is not None:
                return parsed.timestamp(), parsed
            return None, None
    if num is None or math.isnan(num) or math.isinf(num):
        return None, None
    abs_num = abs(num)
    if abs_num > 1e17:
        num /= 1e9
    elif abs_num > 1e14:
        num /= 1e6
    elif abs_num > 1e11:
        num /= 1e3
    if num <= 0 or num > 4102444800:
        return None, None
    try:
        local_dt = dt.datetime.fromtimestamp(num, tz=tz)
        return num, local_dt
    except (OverflowError, OSError, ValueError):
        return None, None


def safe_xml_parse(xml_str: str) -> Optional[ET.Element]:
    if not xml_str or "<" not in xml_str:
        return None
    s = CTRL_CHAR_RE.sub("", xml_str).strip()
    m = re.search(r"(<\?xml\b|<msg\b|<appmsg\b|<sysmsg\b)", s, re.IGNORECASE)
    if m and m.start() > 0:
        s = s[m.start() :]
    try:
        return ET.fromstring(s)
    except ET.ParseError:
        s_fixed = re.sub(
            r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", s
        )
        try:
            return ET.fromstring(s_fixed)
        except ET.ParseError:
            return None


def xml_tag_regex(xml_str: str, tag: str) -> str:
    pattern = re.compile(
        rf"<{tag}(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</{tag}>",
        re.DOTALL | re.IGNORECASE,
    )
    m = pattern.search(xml_str)
    if not m:
        return ""
    val = m.group(1) if m.group(1) is not None else (m.group(2) or "")
    return clean_str(html.unescape(val))


def summarize_quoted_content(raw_content: str, depth: int = 0) -> Tuple[str, str]:
    """
    Summarize quoted content (from XML <refermsg> or chatlog-keeper '[引用 ...]').
    Returns (summary_text, embedded_sender_wxid_if_found).
    """
    text = clean_str(html.unescape(raw_content))
    embedded_wxid = ""
    if not text:
        return "", ""
    m_pref = SENDER_PREFIX_RE.match(text)
    if m_pref:
        embedded_wxid = m_pref.group(1)
        text = text[m_pref.end() :].strip()

    if depth < 2 and (
        "<appmsg" in text
        or "<msg" in text
        or text.startswith("<?xml")
        or "<img " in text
        or "<emoji " in text
    ):
        if "<appmsg" in text:
            parsed = parse_appmsg_xml(text, depth=depth + 1)
            if parsed["title"]:
                return parsed["title"], embedded_wxid
        if "<img" in text:
            return "[图片]", embedded_wxid
        if "<emoji" in text:
            return "[表情包]", embedded_wxid
        if "<videomsg" in text:
            return "[视频]", embedded_wxid
        if "<voicemsg" in text:
            return "[语音]", embedded_wxid
        stripped = clean_str(HTML_TAG_RE.sub(" ", text))
        return (stripped[:80] if stripped else "[富媒体消息]"), embedded_wxid

    text = re.sub(r"\s+", " ", text)
    if len(text) > 80:
        return text[:77] + "...", embedded_wxid
    return text, embedded_wxid


def parse_appmsg_xml(xml_str: str, depth: int = 0) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "title": "",
        "des": "",
        "url": "",
        "appmsg_type": None,
        "refer_sender": "",
        "refer_content": "",
        "refer_type": "",
        "refer_wxid": "",
        "is_quote_reply": False,
        "is_link": False,
    }
    if not xml_str:
        return result

    root = safe_xml_parse(xml_str)
    if root is not None:
        appmsg = root if root.tag.lower() == "appmsg" else root.find(".//appmsg")
        target = appmsg if appmsg is not None else root
        for field in ("title", "des", "url"):
            el = target.find(field)
            if el is not None and el.text:
                result[field] = clean_str(html.unescape(el.text))
        type_el = target.find("type")
        if type_el is not None and type_el.text:
            try:
                result["appmsg_type"] = int(type_el.text.strip())
            except ValueError:
                pass
        refer_el = target.find(".//refermsg")
        if refer_el is not None:
            r_name = refer_el.find("displayname")
            r_content = refer_el.find("content")
            r_type = refer_el.find("type")
            if r_name is not None and r_name.text:
                result["refer_sender"] = clean_str(html.unescape(r_name.text))
            if r_type is not None and r_type.text:
                result["refer_type"] = clean_str(r_type.text)
            if r_content is not None and r_content.text:
                summ, emb_wxid = summarize_quoted_content(r_content.text, depth=depth)
                result["refer_content"] = summ
                result["refer_wxid"] = emb_wxid
            elif result["refer_type"] in ("3", "47", "43", "34"):
                tlabel = NUMERIC_TYPE_MAP.get(int(result["refer_type"]), "富媒体")
                result["refer_content"] = f"[{tlabel}]"
    else:
        result["title"] = xml_tag_regex(xml_str, "title")
        result["des"] = xml_tag_regex(xml_str, "des")
        result["url"] = xml_tag_regex(xml_str, "url")
        raw_t = xml_tag_regex(xml_str, "type")
        if raw_t.isdigit():
            result["appmsg_type"] = int(raw_t)
        m_ref = re.search(
            r"<refermsg\b[^>]*>(.*?)</refermsg>", xml_str, re.DOTALL | re.IGNORECASE
        )
        if m_ref:
            rb = m_ref.group(1)
            result["refer_sender"] = xml_tag_regex(rb, "displayname")
            result["refer_type"] = xml_tag_regex(rb, "type")
            raw_rc = xml_tag_regex(rb, "content")
            if raw_rc:
                summ, emb_wxid = summarize_quoted_content(raw_rc, depth=depth)
                result["refer_content"] = summ
                result["refer_wxid"] = emb_wxid

    if result["appmsg_type"] == 57 or result["refer_sender"] or result["refer_content"]:
        result["is_quote_reply"] = True
    if not result["is_quote_reply"] and (
        result["url"] or result["appmsg_type"] in (3, 4, 5, 33, 36, 51, 63)
    ):
        result["is_link"] = True
    return result


def parse_revoke_xml(content: str) -> str:
    if "<" not in content:
        return content
    root = safe_xml_parse(content)
    if root is not None:
        el = root.find(".//replacemsg")
        if el is not None and el.text:
            return clean_str(html.unescape(el.text))
    rep = xml_tag_regex(content, "replacemsg")
    if rep:
        return rep
    return clean_str(HTML_TAG_RE.sub("", html.unescape(content)))


def parse_system_text(content: str) -> str:
    if not content:
        return ""
    if "<" in content:
        # Handle <sysmsg> templates cleanly
        rep = xml_tag_regex(content, "replacemsg")
        if rep:
            return rep
        text = HTML_TAG_RE.sub(" ", html.unescape(content))
        text = re.sub(r"\s+", " ", clean_str(text))
        return text[:160]
    return re.sub(r"\s+", " ", clean_str(content))


def normalize_msg_type(raw_type: Any, raw_content: str) -> str:
    if isinstance(raw_type, bool):
        raw_type = None
    if isinstance(raw_type, (int, float)):
        t_int = int(raw_type)
        return NUMERIC_TYPE_MAP.get(t_int, f"type_{t_int}")
    if isinstance(raw_type, str):
        s = raw_type.strip()
        if s.lstrip("-").isdigit():
            t_int = int(s)
            return NUMERIC_TYPE_MAP.get(t_int, f"type_{t_int}")
        low = s.lower()
        if low in STRING_TYPE_ALIASES:
            return STRING_TYPE_ALIASES[low]
        if low:
            return low
    c = raw_content.strip()
    if "<appmsg" in c or "<refermsg" in c or c.startswith("[引用 "):
        return "appmsg"
    if "<revokemsg" in c:
        return "revoke"
    if "<sysmsg" in c:
        return "system"
    if "<emoji" in c and c.startswith("<"):
        return "sticker"
    if "<img" in c and c.startswith("<"):
        return "image"
    return "text"


def extract_contacts_map(obj: Any) -> Dict[str, str]:
    cmap: Dict[str, str] = {}
    if not isinstance(obj, dict):
        return cmap
    for key in ("contacts", "members", "users", "contact_map", "user_map"):
        val = obj.get(key)
        if isinstance(val, dict):
            for k, v in val.items():
                if isinstance(v, str) and v.strip():
                    cmap[str(k).strip()] = v.strip()
                elif isinstance(v, dict):
                    name = clean_str(
                        first_non_empty(
                            v, ("remark", "display_name", "nickname", "nick_name", "name")
                        )
                    )
                    if name:
                        cmap[str(k).strip()] = name
        elif isinstance(val, list):
            for item in val:
                if not isinstance(item, dict):
                    continue
                cid = clean_str(
                    first_non_empty(item, ("id", "wxid", "user_id", "username", "sender_id"))
                )
                name = clean_str(
                    first_non_empty(
                        item, ("remark", "display_name", "nickname", "nick_name", "name")
                    )
                )
                if cid and name:
                    cmap[cid] = name
    return cmap


def load_json_or_jsonl(path: Path) -> Any:
    raw = path.read_text(encoding="utf-8-sig")
    stripped = raw.strip()
    if not stripped:
        return []
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        records = []
        for idx, line in enumerate(stripped.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Failed to parse {path} as JSON/JSONL (line {idx}): {exc}"
                ) from exc
        return records


def merge_sessions(sessions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}
    for s in sessions:
        cid = clean_str(s.get("conv_id"))
        cname = clean_str(s.get("conv_name"))
        key = cid or cname or "__single_session__"
        if key not in merged:
            merged[key] = {
                "conv_id": cid,
                "conv_name": cname,
                "messages": list(s.get("messages") or []),
            }
        else:
            if cid and not merged[key]["conv_id"]:
                merged[key]["conv_id"] = cid
            if cname and not merged[key]["conv_name"]:
                merged[key]["conv_name"] = cname
            merged[key]["messages"].extend(s.get("messages") or [])
    result = list(merged.values())
    result.sort(key=lambda x: (-len(x["messages"]), x["conv_name"], x["conv_id"]))
    return result


def load_sessions(input_path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    contacts: Dict[str, str] = {}
    if input_path.is_dir():
        json_files = sorted(
            p
            for p in input_path.iterdir()
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl")
        )
        all_sessions: List[Dict[str, Any]] = []
        for jf in json_files:
            sub_sessions, sub_contacts = load_sessions(jf)
            contacts.update(sub_contacts)
            for s in sub_sessions:
                if not s["conv_name"] and not s["conv_id"]:
                    s["conv_name"] = jf.stem
                    s["conv_id"] = jf.stem
            all_sessions.extend(sub_sessions)
        return merge_sessions(all_sessions), contacts

    data = load_json_or_jsonl(input_path)
    if isinstance(data, dict):
        contacts.update(extract_contacts_map(data))

    raw_sessions: List[Dict[str, Any]] = []

    def add_flat_messages(
        msgs: Sequence[Any], default_conv_id: str = "", default_conv_name: str = ""
    ) -> None:
        buckets: Dict[str, Dict[str, Any]] = {}
        for m in msgs:
            if not isinstance(m, dict):
                continue
            cid = clean_str(first_non_empty(m, CONV_ID_KEYS)) or default_conv_id
            cname = clean_str(first_non_empty(m, CONV_NAME_KEYS)) or default_conv_name
            key = cid or cname or "__single_session__"
            if key not in buckets:
                buckets[key] = {"conv_id": cid, "conv_name": cname, "messages": []}
            else:
                if cid and not buckets[key]["conv_id"]:
                    buckets[key]["conv_id"] = cid
                if cname and not buckets[key]["conv_name"]:
                    buckets[key]["conv_name"] = cname
            buckets[key]["messages"].append(m)
        raw_sessions.extend(buckets.values())

    def parse_session_obj(obj: Dict[str, Any], fallback_key: str = "") -> None:
        contacts.update(extract_contacts_map(obj))
        cid = clean_str(first_non_empty(obj, (*CONV_ID_KEYS, "id", "username"))) or fallback_key
        cname = clean_str(first_non_empty(obj, (*CONV_NAME_KEYS, "name", "nickname", "title")))
        msgs = first_non_empty(obj, ("messages", "records", "items", "list", "data"))
        if isinstance(msgs, list):
            if msgs:
                add_flat_messages(msgs, default_conv_id=cid, default_conv_name=cname)
            else:
                raw_sessions.append({"conv_id": cid, "conv_name": cname, "messages": []})

    if isinstance(data, list):
        if data and isinstance(data[0], dict) and any(
            k in data[0] and isinstance(data[0][k], list)
            for k in ("messages", "records", "items")
        ):
            for item in data:
                if isinstance(item, dict):
                    parse_session_obj(item)
        else:
            add_flat_messages(data, default_conv_name=input_path.stem)
    elif isinstance(data, dict):
        group_container_key = None
        for k in ("sessions", "conversations", "chats", "groups", "rooms"):
            if k in data and isinstance(data[k], (list, dict)):
                group_container_key = k
                break
        if group_container_key is not None:
            container = data[group_container_key]
            if isinstance(container, list):
                for item in container:
                    if isinstance(item, dict):
                        parse_session_obj(item)
            elif isinstance(container, dict):
                for key, val in container.items():
                    if isinstance(val, list):
                        add_flat_messages(val, default_conv_id=str(key))
                    elif isinstance(val, dict):
                        parse_session_obj(val, fallback_key=str(key))
        elif any(
            k in data and isinstance(data[k], list)
            for k in ("messages", "records", "items", "data")
        ):
            cid = clean_str(first_non_empty(data, (*CONV_ID_KEYS, "id")))
            cname = clean_str(first_non_empty(data, (*CONV_NAME_KEYS, "name", "title")))
            for meta_key in ("group", "session", "conversation", "chat", "meta"):
                meta = data.get(meta_key)
                if isinstance(meta, dict):
                    cid = cid or clean_str(first_non_empty(meta, (*CONV_ID_KEYS, "id")))
                    cname = cname or clean_str(
                        first_non_empty(meta, (*CONV_NAME_KEYS, "name", "title"))
                    )
            msgs = first_non_empty(data, ("messages", "records", "items", "data"))
            add_flat_messages(
                msgs, default_conv_id=cid, default_conv_name=cname or input_path.stem
            )
        else:
            matched_any = False
            for k, v in data.items():
                if isinstance(v, list) and (not v or isinstance(v[0], dict)):
                    add_flat_messages(v, default_conv_id=str(k))
                    matched_any = True
                elif isinstance(v, dict) and any(
                    mk in v and isinstance(v[mk], list)
                    for mk in ("messages", "records", "items")
                ):
                    parse_session_obj(v, fallback_key=str(k))
                    matched_any = True
            if not matched_any:
                raise ValueError(f"Unrecognized JSON structure in {input_path}")
    else:
        raise ValueError(f"Unsupported top-level JSON type: {type(data).__name__}")

    return merge_sessions(raw_sessions), contacts


def is_chatroom(session: Dict[str, Any]) -> bool:
    return "@chatroom" in session.get("conv_id", "").lower()


def select_target_session(
    sessions: List[Dict[str, Any]], target: Optional[str], strict: bool = False
) -> Tuple[Dict[str, Any], str]:
    if not sessions:
        raise ValueError("No sessions or messages found in input.")

    t_clean = (target or "").strip()
    t_low = t_clean.lower()

    if not t_low:
        if len(sessions) == 1:
            return sessions[0], "single_session_auto"
        chatrooms = [s for s in sessions if is_chatroom(s)]
        display_list = chatrooms if chatrooms else sessions
        preview = "\n".join(
            f"  - {s['conv_name'] or '(未命名)'} | id={s['conv_id'] or '(空)'} | msgs={len(s['messages'])}"
            for s in display_list[:20]
        )
        raise ValueError(
            f"Input contains {len(sessions)} sessions and --target was not specified.\n"
            f"Please run with --list-groups to inspect available sessions, or pass --target <name_or_conv_id>.\n"
            f"Available groups/sessions (top 20):\n{preview}"
        )

    if len(sessions) == 1 and not strict:
        only = sessions[0]
        if t_low in only["conv_id"].lower() or t_low in only["conv_name"].lower():
            return only, "single_session_match"
        return only, "single_session_fallback"

    for s in sessions:
        if s["conv_id"] and s["conv_id"].lower() == t_low:
            return s, "exact_id"
    for s in sessions:
        if s["conv_name"] and s["conv_name"].lower() == t_low:
            return s, "exact_name"

    candidates = [
        s
        for s in sessions
        if t_low in s["conv_id"].lower() or t_low in s["conv_name"].lower()
    ]
    if candidates:
        candidates.sort(key=lambda s: (0 if is_chatroom(s) else 1, -len(s["messages"])))
        if len(candidates) > 1:
            names = ", ".join(
                f"{c['conv_name'] or '(未命名)'}[{c['conv_id']}]({len(c['messages'])})"
                for c in candidates[:5]
            )
            print(
                f"[WARN] Multiple sessions matched '{t_clean}': {names}. Using top match.",
                file=sys.stderr,
            )
        return candidates[0], "fuzzy_match"

    chatrooms = [s for s in sessions if is_chatroom(s)]
    display_list = chatrooms if chatrooms else sessions
    preview = "\n".join(
        f"  - {s['conv_name'] or '(未命名)'} | id={s['conv_id'] or '(空)'} | msgs={len(s['messages'])}"
        for s in display_list[:20]
    )
    raise ValueError(
        f"Target session '{t_clean}' not found among {len(sessions)} sessions.\n"
        f"Available groups/sessions (top 20):\n{preview}"
    )


def parse_pat_text(text: str) -> Tuple[str, str]:
    """Extract (actor, target) from Chinese or English WeChat pat/tickle notice."""
    s = clean_str(text)
    # Chinese: "A" 拍了拍 "B"... or 我拍了拍 "B"...
    m_zh = re.search(r'(?:"([^"]+)"|(我))\s*拍了拍\s*(?:"([^"]+)"|(自己|我))', s)
    if m_zh:
        actor = m_zh.group(1) or "(self)"
        target = m_zh.group(3) or ("(self)" if m_zh.group(4) == "我" else actor)
        return actor.strip(), target.strip()
    # English: A tickled B('s ...) or A tickled themselves
    m_en = re.search(r"^(.+?)\s+tickled\s+(.+?)(?:'s\b.*)?$", s, re.IGNORECASE)
    if m_en:
        actor = m_en.group(1).strip().strip('"')
        target = m_en.group(2).strip().strip('"')
        if actor.lower() == "you":
            actor = "(self)"
        if target.lower() in ("themselves", "yourself", "myself", "himself", "herself"):
            target = actor
        return actor, target
    return "", ""


def parse_revoke_actor(text: str) -> str:
    s = clean_str(text)
    if "撤回" not in s and "recalled" not in s.lower():
        return ""
    m = re.search(r'"([^"]+)"\s*(?:撤回了一条消息|recalled\s+a\s+message)', s, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    if "你撤回了一条消息" in s or "you recalled a message" in s.lower():
        return "(self)"
    return ""


def normalize_messages(
    raw_msgs: Sequence[Dict[str, Any]],
    contacts: Dict[str, str],
    tz: dt.timezone,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, str]]:
    """
    Normalize raw messages, auto-filter pseudo-senders (system/pat-only IDs like '26'/'28'),
    discover in-group nickname aliases via svrid quote links, and extract revoke/pat metadata.

    Returns (normalized_messages, filtered_pseudo_senders, discovered_alias_to_name).
    """
    normalized: List[Dict[str, Any]] = []
    seen_ids: set = set()
    seen_fingerprints: set = set()
    id_to_names: Dict[str, Counter] = defaultdict(Counter)

    for idx, m in enumerate(raw_msgs):
        if not isinstance(m, dict):
            continue

        msg_id = clean_str(first_non_empty(m, MSG_ID_KEYS))
        server_id = clean_str(m.get("server_id") or m.get("MsgSvrID") or "")
        raw_ts = first_non_empty(m, TS_KEYS)
        ts, local_dt = parse_timestamp(raw_ts, tz)

        is_self = False
        for k in IS_SELF_KEYS:
            if k in m and parse_bool(m[k]):
                is_self = True
                break
        if not is_self and str(m.get("direction", "")).lower() in ("out", "outgoing", "sent"):
            is_self = True

        sender_name = ""
        sender_id = ""

        # Structured dict in sender/from
        for sk in ("sender", "from", "author"):
            sv = m.get(sk)
            if isinstance(sv, dict):
                sender_id = sender_id or clean_str(
                    first_non_empty(sv, ("id", "wxid", "user_id", "username"))
                )
                sender_name = sender_name or clean_str(
                    first_non_empty(
                        sv, ("remark", "display_name", "nickname", "nick_name", "name")
                    )
                )

        # In chatlog-keeper exports, `sender` is often the display name while `sender_wxid` is wxid!
        if not sender_name:
            v = first_non_empty(m, SENDER_NAME_KEYS)
            if isinstance(v, str):
                sender_name = clean_str(v)
        # Check `sender` / `from` as name if `sender_wxid` / `sender_id` also exists
        explicit_id = clean_str(
            first_non_empty(m, ("sender_wxid", "sender_id", "from_wxid", "from_id", "wxid"))
        )
        if explicit_id:
            sender_id = sender_id or explicit_id
            if not sender_name:
                raw_s = first_non_empty(m, ("sender", "from", "author"))
                if isinstance(raw_s, (str, int)):
                    sender_name = clean_str(raw_s)
        else:
            for k in SENDER_ID_KEYS:
                v = m.get(k)
                if isinstance(v, (str, int)) and clean_str(v):
                    sender_id = clean_str(v)
                    break

        raw_content_val = first_non_empty(m, CONTENT_KEYS)
        raw_content = ""
        if isinstance(raw_content_val, str):
            raw_content = CTRL_CHAR_RE.sub("", raw_content_val)
        elif raw_content_val is not None:
            raw_content = clean_str(raw_content_val)

        # Strip leading "<wxid>:\n" or "<id>:\n" prefix
        m_pref = SENDER_PREFIX_RE.match(raw_content)
        if m_pref:
            pref_id = m_pref.group(1)
            should_strip = False
            if not sender_id and not sender_name:
                sender_id = pref_id
                should_strip = True
            elif pref_id == sender_id or pref_id.startswith("wxid_"):
                if not sender_id:
                    sender_id = pref_id
                should_strip = True
            if should_strip:
                raw_content = raw_content[m_pref.end() :]

        if not sender_name and sender_id and sender_id in contacts:
            sender_name = contacts[sender_id]
        if not sender_name and sender_id:
            sender_name = sender_id

        if is_self and not sender_name:
            sender_name = SELF_FALLBACK_NAME
            if not sender_id:
                sender_id = "__self__"
        elif is_self and sender_name.startswith("wxid_") and sender_name == sender_id:
            sender_name = SELF_FALLBACK_NAME

        raw_type = first_non_empty(m, TYPE_KEYS)
        msg_type = normalize_msg_type(raw_type, raw_content)

        # Parse content
        text_body = ""
        display_text = ""
        quote_sender = ""
        quote_summary = ""
        quote_svrid_suffix = ""
        quote_wxid = ""
        url = clean_str(m.get("url"))
        is_quote_reply = False
        is_link = False
        is_text_like = False
        is_pat_card = False
        is_revoke_notice = False
        pat_actor = ""
        pat_target = ""
        revoke_actor = ""
        appmsg_subtype: Optional[int] = None

        raw_sub = first_non_empty(m, SUBTYPE_KEYS)
        if isinstance(raw_sub, int) or (isinstance(raw_sub, str) and raw_sub.isdigit()):
            appmsg_subtype = int(raw_sub)

        if msg_type == "text":
            text_body = raw_content.strip()
            display_text = text_body
            is_text_like = bool(text_body)
            if URL_RE.search(text_body):
                is_link = True
                if not url:
                    url = URL_RE.search(text_body).group(0)
        elif msg_type == "appmsg":
            c_strip = raw_content.strip()
            m_cl_quote = CHATLOG_QUOTE_RE.match(c_strip)
            m_cl_pat = CHATLOG_PAT_CARD_RE.match(c_strip)
            m_cl_link = CHATLOG_LINK_RE.match(c_strip)
            m_cl_vid = CHATLOG_VIDEO_SHARE_RE.match(c_strip)
            m_cl_file = CHATLOG_FILE_SHARE_RE.match(c_strip)
            m_cl_merge = CHATLOG_MERGE_RE.match(c_strip)
            m_cl_card = CHATLOG_CARD_RE.match(c_strip)

            if m_cl_quote:
                # chatlog-keeper pre-formatted quote reply
                is_quote_reply = True
                appmsg_subtype = 57
                quote_sender = clean_str(m_cl_quote.group(1))
                q_summ, q_wxid = summarize_quoted_content(m_cl_quote.group(2))
                quote_summary = q_summ
                quote_wxid = q_wxid
                quote_svrid_suffix = clean_str(m_cl_quote.group(3) or "")
                text_body = clean_str(m_cl_quote.group(4))
                is_text_like = bool(text_body)
                if URL_RE.search(text_body):
                    is_link = True
                q_tag = (
                    f"[引用 {quote_sender}: {quote_summary}]"
                    if quote_summary
                    else f"[引用 {quote_sender}]"
                )
                display_text = f"{text_body} {q_tag}".strip()
            elif m_cl_pat:
                is_pat_card = True
                appmsg_subtype = 62
                pat_text = clean_str(m_cl_pat.group(1))
                pat_actor, pat_target = parse_pat_text(pat_text)
                display_text = f"[拍一拍] {pat_text}"
            elif m_cl_link:
                is_link = True
                appmsg_subtype = 5
                link_title = clean_str(m_cl_link.group(1))
                display_text = f"[链接] {link_title}" if link_title else "[链接]"
            elif m_cl_vid:
                is_link = True
                appmsg_subtype = 51
                display_text = f"[视频分享] {clean_str(m_cl_vid.group(1))}"
            elif m_cl_file:
                appmsg_subtype = 6
                display_text = f"[文件] {clean_str(m_cl_file.group(1))}"
            elif m_cl_merge:
                appmsg_subtype = 19
                hdr = clean_str(m_cl_merge.group(1))
                tail = clean_str(m_cl_merge.group(2))
                display_text = f"[合并转发: {hdr}] {tail[:120]}".strip()
            elif m_cl_card:
                appmsg_subtype = int(m_cl_card.group(1))
                lbl = APPMSG_SUBTYPE_LABELS.get(appmsg_subtype, f"卡片type={appmsg_subtype}")
                body_txt = clean_str(m_cl_card.group(2))
                if appmsg_subtype in (33, 36):
                    is_link = True
                display_text = f"[{lbl}] {body_txt}"
            elif "<" in c_strip:
                parsed = parse_appmsg_xml(c_strip)
                appmsg_subtype = parsed["appmsg_type"] or appmsg_subtype
                title = parsed["title"]
                des = parsed["des"]
                url = parsed["url"] or url
                quote_sender = parsed["refer_sender"]
                quote_summary = parsed["refer_content"]
                quote_wxid = parsed["refer_wxid"]
                is_quote_reply = bool(parsed["is_quote_reply"])
                is_link = bool(parsed["is_link"]) or (bool(url) and not is_quote_reply)
                if appmsg_subtype == 62 or "拍了拍" in title or "tickled" in title.lower():
                    is_pat_card = True
                    pat_actor, pat_target = parse_pat_text(title)
                    display_text = f"[拍一拍] {title}"
                elif is_quote_reply:
                    text_body = title
                    is_text_like = bool(text_body)
                    if URL_RE.search(text_body):
                        is_link = True
                    q_tag = (
                        f"[引用 {quote_sender}: {quote_summary}]"
                        if (quote_sender and quote_summary)
                        else (f"[引用: {quote_summary}]" if quote_summary else "")
                    )
                    display_text = f"{text_body} {q_tag}".strip()
                else:
                    lbl = APPMSG_SUBTYPE_LABELS.get(appmsg_subtype or -1, "分享")
                    extra = f" - {des[:60]}" if des and des != title else ""
                    display_text = f"[{lbl}] {title}{extra}" if title else f"[{lbl}]"
            else:
                # Pre-formatted short tags like [转账], [红包]
                display_text = c_strip or "[富媒体]"
                if c_strip.startswith(("[链接", "http")):
                    is_link = True
        elif msg_type == "image":
            display_text = "[图片]"
        elif msg_type == "sticker":
            display_text = raw_content.strip() if raw_content.strip().startswith("[表情") else "[表情包]"
        elif msg_type == "voice":
            c_clean = raw_content.strip()
            if c_clean and "<" not in c_clean and not c_clean.startswith("["):
                text_body = c_clean
                display_text = f"[语音转文字] {c_clean}"
                is_text_like = True
            else:
                display_text = c_clean if c_clean.startswith("[语音") else "[语音]"
        elif msg_type == "video":
            c_clean = raw_content.strip()
            display_text = c_clean if c_clean.startswith("[视频") else "[视频]"
        elif msg_type == "location":
            label = xml_tag_regex(raw_content, "label") or (
                "" if "<" in raw_content else raw_content.strip()
            )
            display_text = f"[位置] {label}" if label else "[位置]"
        elif msg_type == "card":
            display_text = "[名片]"
        elif msg_type == "voip":
            display_text = "[语音/视频通话]"
        elif msg_type == "revoke":
            rep = parse_revoke_xml(raw_content)
            is_revoke_notice = True
            revoke_actor = parse_revoke_actor(rep) or sender_name
            display_text = f"[撤回] {rep}" if rep else "[撤回了一条消息]"
        elif msg_type == "system":
            sys_txt = parse_system_text(raw_content)
            rev_act = parse_revoke_actor(sys_txt)
            if rev_act:
                is_revoke_notice = True
                revoke_actor = rev_act
                display_text = f"[撤回] {sys_txt}"
            else:
                display_text = f"[系统] {sys_txt}" if sys_txt else "[系统消息]"
        else:
            c_clean = raw_content.strip()
            if c_clean and "<" not in c_clean:
                text_body = c_clean
                display_text = c_clean
                is_text_like = True
            else:
                display_text = f"[{msg_type}]"

        # Deduplication
        if msg_id:
            if msg_id in seen_ids:
                continue
            seen_ids.add(msg_id)
        else:
            fp = (
                int(ts) if ts is not None else -1,
                sender_id or sender_name,
                msg_type,
                raw_content[:200],
            )
            if fp in seen_fingerprints:
                continue
            seen_fingerprints.add(fp)

        is_system_msg = (
            msg_type == "system"
            or is_pat_card
            or (msg_type == "revoke" and (not sender_id or sender_id.isdigit()))
        )

        if not is_system_msg and not sender_id and not sender_name:
            sender_id = "__unknown__"
            sender_name = "未知成员"

        if not is_system_msg and sender_id and sender_name and sender_name != sender_id:
            if sender_name != SELF_FALLBACK_NAME or sender_id == "__self__":
                id_to_names[sender_id][sender_name] += 1

        normalized.append(
            {
                "orig_idx": idx,
                "msg_id": msg_id,
                "server_id": server_id,
                "ts": ts,
                "dt": local_dt,
                "dt_str": local_dt.strftime("%Y-%m-%d %H:%M:%S") if local_dt else "",
                "date": local_dt.strftime("%Y-%m-%d") if local_dt else "",
                "hour": local_dt.hour if local_dt else None,
                "sender_id": sender_id,
                "sender_name": sender_name,
                "is_self": is_self,
                "is_system": is_system_msg,
                "is_pat_card": is_pat_card,
                "is_revoke_notice": is_revoke_notice,
                "pat_actor": pat_actor,
                "pat_target": pat_target,
                "revoke_actor": revoke_actor,
                "msg_type": msg_type,
                "appmsg_subtype": appmsg_subtype,
                "is_quote_reply": is_quote_reply,
                "is_link": is_link,
                "is_text_like": is_text_like,
                "text": text_body,
                "display_text": display_text,
                "quote_sender": quote_sender,
                "quote_summary": quote_summary,
                "quote_svrid_suffix": quote_svrid_suffix,
                "quote_wxid": quote_wxid,
                "url": url,
                "mentions": MENTION_RE.findall(text_body) if text_body else [],
            }
        )

    # Sort chronologically
    normalized.sort(
        key=lambda x: (
            0 if x["ts"] is not None else 1,
            x["ts"] if x["ts"] is not None else 0.0,
            x["orig_idx"],
        )
    )

    # Detect pseudo-senders (senders whose ALL records are system/revoke/pat-card with 0 real human messages)
    sender_type_breakdown: Dict[str, Counter] = defaultdict(Counter)
    sender_human_count: Counter = Counter()
    sender_raw_name: Dict[str, str] = {}
    for m in normalized:
        sk = m["sender_id"] or m["sender_name"]
        if not sk:
            continue
        sender_raw_name.setdefault(sk, m["sender_name"] or sk)
        key_label = (
            "pat_card"
            if m["is_pat_card"]
            else ("revoke_notice" if m["is_revoke_notice"] else m["msg_type"])
        )
        sender_type_breakdown[sk][key_label] += 1
        if not m["is_system"]:
            sender_human_count[sk] += 1

    pseudo_sender_keys: set = set()
    filtered_pseudo_senders: List[Dict[str, Any]] = []
    for sk, tb in sorted(sender_type_breakdown.items(), key=lambda kv: -sum(kv[1].values())):
        if sender_human_count[sk] == 0:
            pseudo_sender_keys.add(sk)
            filtered_pseudo_senders.append(
                {
                    "sender_id": sk,
                    "sender_name": sender_raw_name.get(sk, sk),
                    "total_records": sum(tb.values()),
                    "type_breakdown": dict(tb.most_common()),
                    "reason": "仅包含系统消息/撤回通知/拍一拍卡片，无真人发言",
                }
            )

    # Canonicalize human member keys & display names
    best_name_by_id: Dict[str, str] = {}
    for sid, counter in id_to_names.items():
        if sid in pseudo_sender_keys:
            continue
        non_wxid = [(n, c) for n, c in counter.items() if not n.startswith("wxid_")]
        if non_wxid:
            non_wxid.sort(key=lambda x: (-x[1], -len(x[0]), x[0]))
            best_name_by_id[sid] = non_wxid[0][0]
        else:
            best_name_by_id[sid] = counter.most_common(1)[0][0]

    name_to_ids: Dict[str, set] = defaultdict(set)
    for sid, bname in best_name_by_id.items():
        name_to_ids[bname].add(sid)

    wxid_to_member_key: Dict[str, str] = {}
    member_key_to_name: Dict[str, str] = {}
    svrid_suffix_to_member_key: Dict[str, str] = {}

    for idx, m in enumerate(normalized):
        m["seq"] = idx
        sk = m["sender_id"] or m["sender_name"]
        if m["is_system"] or sk in pseudo_sender_keys:
            m["is_system"] = True
            m["member_key"] = "__system__"
            m["canonical_name"] = "系统"
            continue

        sid = m["sender_id"]
        sname = m["sender_name"]
        if not sid and sname in name_to_ids and len(name_to_ids[sname]) == 1:
            sid = next(iter(name_to_ids[sname]))
            m["sender_id"] = sid

        if sid and sid in best_name_by_id:
            canonical_name = best_name_by_id[sid]
            member_key = sid
        elif sid:
            canonical_name = sname or sid
            member_key = sid
        else:
            canonical_name = sname or "未知成员"
            member_key = f"name:{canonical_name}"

        m["member_key"] = member_key
        m["canonical_name"] = canonical_name
        member_key_to_name[member_key] = canonical_name
        if sid:
            wxid_to_member_key[sid] = member_key
        if m["server_id"] and len(m["server_id"]) >= 6:
            svrid_suffix_to_member_key[m["server_id"][-6:]] = member_key

    # Auto-discover in-group aliases from quote svrid links & embedded wxid
    alias_votes: Dict[str, Counter] = defaultdict(Counter)
    for m in normalized:
        if m["is_quote_reply"] and m["quote_sender"]:
            qs = m["quote_sender"]
            target_mk = None
            if m["quote_wxid"] and m["quote_wxid"] in wxid_to_member_key:
                target_mk = wxid_to_member_key[m["quote_wxid"]]
            elif m["quote_svrid_suffix"] and m["quote_svrid_suffix"] in svrid_suffix_to_member_key:
                target_mk = svrid_suffix_to_member_key[m["quote_svrid_suffix"]]

            if target_mk:
                m["quote_target_key"] = target_mk
                if "@chatroom" not in qs:
                    alias_votes[qs][target_mk] += 1
                else:
                    # Replace ugly chatroom ID with resolved real member name!
                    resolved = member_key_to_name.get(target_mk, qs)
                    m["quote_sender"] = resolved
                    q_tag = (
                        f"[引用 {resolved}: {m['quote_summary']}]"
                        if m["quote_summary"]
                        else f"[引用 {resolved}]"
                    )
                    m["display_text"] = f"{m['text']} {q_tag}".strip()

    discovered_alias_to_key: Dict[str, str] = {}
    discovered_alias_to_name: Dict[str, str] = {}
    for alias, votes in alias_votes.items():
        top_mk, top_cnt = votes.most_common(1)[0]
        total = sum(votes.values())
        if top_cnt / total >= 0.7:
            discovered_alias_to_key[alias] = top_mk
            if alias != member_key_to_name.get(top_mk):
                discovered_alias_to_name[alias] = member_key_to_name[top_mk]

    # Attach resolved quote_target_key for any remaining quotes via alias map
    for m in normalized:
        if m["is_quote_reply"] and "quote_target_key" not in m:
            qs = m["quote_sender"]
            if qs in discovered_alias_to_key:
                m["quote_target_key"] = discovered_alias_to_key[qs]

    return normalized, filtered_pseudo_senders, discovered_alias_to_name


def sanitize_filename(name: str, max_len: int = 36) -> str:
    cleaned = SAFE_FILENAME_RE.sub("_", name).strip(" ._")
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    if not cleaned:
        cleaned = "member"
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" ._")
    return cleaned or "member"


def is_question(text: str) -> bool:
    return bool(text and QUESTION_RE.search(text))


def is_night_hour(hour: Optional[int]) -> bool:
    return hour is not None and (hour >= 23 or hour < 6)


def format_time_delta(seconds: Optional[float], signed: bool = False) -> str:
    if seconds is None:
        return ""
    sign = "-" if seconds < 0 else ("+" if signed else "+")
    s = int(round(abs(seconds)))
    if s < 60:
        return f"{sign}{s}s"
    if s < 3600:
        return f"{sign}{s // 60}m{s % 60:02d}s"
    if s < 86400:
        return f"{sign}{s // 3600}h{(s % 3600) // 60:02d}m"
    return f"{sign}{s // 86400}d"


def resolve_actor_name(
    raw_name: str,
    name_to_key: Dict[str, str],
    self_key: Optional[str],
    member_names: Dict[str, str],
) -> Optional[str]:
    if not raw_name:
        return None
    if raw_name == "(self)":
        return self_key
    if raw_name in name_to_key:
        return name_to_key[raw_name]
    low = raw_name.lower()
    for n, mk in name_to_key.items():
        if n.lower() == low:
            return mk
    # Unambiguous substring match (e.g., "DeptA-Alice" -> "Alice")
    matches = [mk for mk, cname in member_names.items() if len(cname) >= 2 and cname in raw_name]
    if len(matches) == 1:
        return matches[0]
    return None


def find_preceding_context(
    messages: Sequence[Dict[str, Any]],
    index: int,
    max_gap_seconds: int = 1800,
    lookback_limit: int = 12,
) -> Tuple[Optional[Dict[str, Any]], Optional[float]]:
    cur = messages[index]
    cur_key = cur["member_key"]
    cur_ts = cur["ts"]
    for j in range(index - 1, max(-1, index - lookback_limit - 1), -1):
        prev = messages[j]
        if prev["is_system"] or prev["member_key"] == cur_key:
            continue
        delta = (cur_ts - prev["ts"]) if (cur_ts is not None and prev["ts"] is not None) else None
        if delta is not None and delta > max_gap_seconds:
            return None, delta
        return prev, delta
    return None, None


def find_surrounding_context(
    messages: Sequence[Dict[str, Any]],
    index: int,
    before_n: int = 2,
    after_n: int = 2,
    max_gap_seconds: int = 900,
) -> Tuple[List[Tuple[Dict[str, Any], Optional[float]]], List[Tuple[Dict[str, Any], Optional[float]]]]:
    """Return up to `before_n` preceding and `after_n` following human messages within time window."""
    cur = messages[index]
    cur_ts = cur["ts"]

    before: List[Tuple[Dict[str, Any], Optional[float]]] = []
    j = index - 1
    while j >= 0 and len(before) < before_n:
        cand = messages[j]
        j -= 1
        if cand["is_system"]:
            continue
        delta = (cand["ts"] - cur_ts) if (cur_ts is not None and cand["ts"] is not None) else None
        if delta is not None and abs(delta) > max_gap_seconds:
            break
        before.append((cand, delta))
    before.reverse()

    after: List[Tuple[Dict[str, Any], Optional[float]]] = []
    k = index + 1
    n = len(messages)
    while k < n and len(after) < after_n:
        cand = messages[k]
        k += 1
        if cand["is_system"]:
            continue
        delta = (cand["ts"] - cur_ts) if (cur_ts is not None and cand["ts"] is not None) else None
        if delta is not None and abs(delta) > max_gap_seconds:
            break
        after.append((cand, delta))

    return before, after


def extract_member_vocab_features(
    messages: Sequence[Dict[str, Any]],
    member_indices: Dict[str, List[int]],
) -> Dict[str, Dict[str, Any]]:
    """
    Pure-stdlib extraction of catchphrases, WeChat inline emojis, top English/tech tokens,
    and distinctive CJK n-grams (using lift over rest-of-group) per member.
    """
    member_short_phrases: Dict[str, Counter] = defaultdict(Counter)
    member_cjk_grams: Dict[str, Counter] = defaultdict(Counter)
    member_en_tokens: Dict[str, Counter] = defaultdict(Counter)
    member_emojis: Dict[str, Counter] = defaultdict(Counter)

    global_short: Counter = Counter()
    global_cjk: Counter = Counter()
    global_en: Counter = Counter()

    for mk, idxs in member_indices.items():
        for idx in idxs:
            m = messages[idx]
            if not m["is_text_like"] or not m["text"]:
                continue
            txt = m["text"].strip()

            # WeChat inline emojis like [捂脸]
            for em in WECHAT_EMOJI_RE.findall(txt):
                member_emojis[mk][em] += 1

            # Strip @mentions and URLs before lexical stats
            clean_txt = URL_RE.sub(" ", MENTION_RE.sub(" ", txt)).strip()
            if not clean_txt:
                continue

            # Exact short catchphrase (1..10 chars, not pure numbers)
            norm_short = re.sub(r"\s+", "", clean_txt)
            if 1 <= len(norm_short) <= 10 and not norm_short.isdigit():
                member_short_phrases[mk][norm_short] += 1
                global_short[norm_short] += 1

            # English / tech tokens
            for tok in EN_TOKEN_RE.findall(clean_txt):
                low = tok.lower()
                if low in EN_STOP_WORDS or low.isdigit():
                    continue
                # Preserve canonical case for uppercase acronyms/CamelCase if short
                norm_tok = tok if (tok.isupper() and len(tok) <= 6) else low
                member_en_tokens[mk][norm_tok] += 1
                global_en[norm_tok] += 1

            # CJK 2-grams and 3-grams
            no_emoji = WECHAT_EMOJI_RE.sub(" ", clean_txt)
            for run in CJK_RUN_RE.findall(no_emoji):
                rlen = len(run)
                seen_in_msg: set = set()
                for n_sz in (2, 3):
                    if rlen < n_sz:
                        continue
                    for i in range(rlen - n_sz + 1):
                        g = run[i : i + n_sz]
                        if g in CJK_STOP_WORDS:
                            continue
                        if g[0] in CJK_STOP_CHARS or g[-1] in CJK_STOP_CHARS:
                            continue
                        if all(ch in CJK_STOP_CHARS for ch in g):
                            continue
                        if g not in seen_in_msg:
                            seen_in_msg.add(g)
                            member_cjk_grams[mk][g] += 1
                            global_cjk[g] += 1

    total_cjk_all = sum(global_cjk.values()) or 1
    total_short_all = sum(global_short.values()) or 1

    features: Dict[str, Dict[str, Any]] = {}
    for mk in member_indices:
        # 1. Top raw short catchphrases (count >= 3)
        top_short = [
            {"phrase": p, "count": c}
            for p, c in member_short_phrases[mk].most_common(25)
            if c >= 3
        ][:15]

        # 2. Distinctive short catchphrases (over-indexed vs group)
        mk_short_tot = sum(member_short_phrases[mk].values()) or 1
        dist_short_scored: List[Tuple[float, str, int]] = []
        for p, c in member_short_phrases[mk].items():
            if c < 3:
                continue
            other_c = global_short[p] - c
            other_tot = max(1, total_short_all - mk_short_tot)
            p_m = (c + 0.5) / (mk_short_tot + 50.0)
            p_o = (other_c + 0.5) / (other_tot + 50.0)
            score = (p_m / p_o) * math.log(c + 1.0)
            if p_m > p_o * 1.35:
                dist_short_scored.append((score, p, c))
        dist_short_scored.sort(key=lambda x: (-x[0], -x[2]))
        distinctive_short = [
            {"phrase": p, "count": c, "score": round(sc, 2)}
            for sc, p, c in dist_short_scored[:12]
        ]

        # 3. Distinctive CJK n-grams (deduplicating redundant sub-grams)
        mk_cjk_tot = sum(member_cjk_grams[mk].values()) or 1
        cjk_scored: List[Tuple[float, str, int]] = []
        for g, c in member_cjk_grams[mk].items():
            if c < 4:
                continue
            other_c = global_cjk[g] - c
            other_tot = max(1, total_cjk_all - mk_cjk_tot)
            p_m = (c + 1.0) / (mk_cjk_tot + 200.0)
            p_o = (other_c + 1.0) / (other_tot + 200.0)
            lift = p_m / p_o
            if lift >= 1.25:
                score = lift * math.log(c + 1.0) * (1.2 if len(g) == 3 else 1.0)
                cjk_scored.append((score, g, c))
        cjk_scored.sort(key=lambda x: (-x[0], -x[2]))
        distinctive_words: List[Dict[str, Any]] = []
        chosen_grams: List[str] = []
        for sc, g, c in cjk_scored:
            if any(g in prev or prev in g for prev in chosen_grams):
                continue
            chosen_grams.append(g)
            distinctive_words.append({"word": g, "count": c, "score": round(sc, 2)})
            if len(distinctive_words) >= 18:
                break

        # 4. Top general CJK words for this member (even if shared with group)
        top_cjk_raw: List[Dict[str, Any]] = []
        seen_raw: List[str] = []
        for g, c in member_cjk_grams[mk].most_common(100):
            if c < 4:
                break
            if any(g in prev or prev in g for prev in seen_raw):
                continue
            seen_raw.append(g)
            top_cjk_raw.append({"word": g, "count": c})
            if len(top_cjk_raw) >= 15:
                break

        # 5. Top English / tech terms
        top_en = [
            {"token": t, "count": c}
            for t, c in member_en_tokens[mk].most_common(15)
            if c >= 2
        ]

        # 6. Top WeChat inline emojis
        top_emojis = [
            {"emoji": e, "count": c}
            for e, c in member_emojis[mk].most_common(12)
            if c >= 2
        ]

        features[mk] = {
            "top_catchphrases": top_short,
            "distinctive_catchphrases": distinctive_short,
            "top_words": top_cjk_raw,
            "distinctive_words": distinctive_words,
            "top_en_tokens": top_en,
            "top_inline_emojis": top_emojis,
        }

    return features


def compute_stats_and_members(
    session: Dict[str, Any],
    messages: List[Dict[str, Any]],
    filtered_pseudo_senders: List[Dict[str, Any]],
    discovered_aliases: Dict[str, str],
    tz_offset: int,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, List[int]], Dict[str, Any]]:
    type_counts: Counter = Counter()
    hourly_counts: Counter = Counter()
    monthly_counts: Counter = Counter()
    weekly_counts: Counter = Counter()
    daily_counts: Counter = Counter()
    daily_senders: Dict[str, set] = defaultdict(set)
    monthly_member_counts: Dict[str, Counter] = defaultdict(Counter)

    valid_dts: List[dt.datetime] = []
    member_indices: Dict[str, List[int]] = defaultdict(list)
    member_aliases: Dict[str, set] = defaultdict(set)
    member_self: Dict[str, bool] = defaultdict(bool)
    member_names: Dict[str, str] = {}
    member_ids: Dict[str, str] = {}
    self_key: Optional[str] = None

    # First pass: collect member names & ids
    for m in messages:
        if m["is_system"]:
            continue
        mk = m["member_key"]
        member_names[mk] = m["canonical_name"]
        member_ids[mk] = m["sender_id"] or mk
        if m["is_self"]:
            member_self[mk] = True
            self_key = mk

    name_to_key: Dict[str, str] = {}
    for mk, cname in member_names.items():
        name_to_key[cname] = mk
    for alias, cname in discovered_aliases.items():
        if cname in name_to_key:
            mk = name_to_key[cname]
            name_to_key[alias] = mk
            member_aliases[mk].add(alias)

    # Directed interaction breakdowns
    interactions_total: Dict[str, Counter] = defaultdict(Counter)
    interactions_quote: Dict[str, Counter] = defaultdict(Counter)
    interactions_mention: Dict[str, Counter] = defaultdict(Counter)
    interactions_reply: Dict[str, Counter] = defaultdict(Counter)
    pat_matrix: Dict[str, Counter] = defaultdict(Counter)
    pat_sent: Counter = Counter()
    pat_received: Counter = Counter()
    revoke_by_member: Counter = Counter()

    for i, m in enumerate(messages):
        if m["is_quote_reply"]:
            type_counts["quote_reply"] += 1
        elif m["is_pat_card"]:
            type_counts["pat_card"] += 1
        elif m["is_revoke_notice"]:
            type_counts["revoke_notice"] += 1
        elif m["msg_type"] == "appmsg" and m["is_link"]:
            type_counts["link"] += 1
        else:
            type_counts[m["msg_type"]] += 1

        if m["dt"] is not None:
            valid_dts.append(m["dt"])
            hourly_counts[f"{m['hour']:02d}"] += 1
            monthly_counts[m["dt"].strftime("%Y-%m")] += 1
            iso_yr, iso_wk, _ = m["dt"].isocalendar()
            weekly_counts[f"{iso_yr}-W{iso_wk:02d}"] += 1
            daily_counts[m["date"]] += 1

        # Attribute revokes and pats even from system / pseudo-sender notices
        if m["is_revoke_notice"] and m["revoke_actor"]:
            r_mk = resolve_actor_name(m["revoke_actor"], name_to_key, self_key, member_names)
            if r_mk:
                revoke_by_member[r_mk] += 1
        if m["is_pat_card"] and m["pat_actor"]:
            a_mk = resolve_actor_name(m["pat_actor"], name_to_key, self_key, member_names)
            t_mk = resolve_actor_name(m["pat_target"], name_to_key, self_key, member_names)
            if a_mk:
                pat_sent[a_mk] += 1
            if t_mk:
                pat_received[t_mk] += 1
            if a_mk and t_mk:
                pat_matrix[a_mk][t_mk] += 1

        if m["is_system"]:
            continue

        mk = m["member_key"]
        member_indices[mk].append(i)
        if m["sender_name"] and m["sender_name"] != member_names[mk]:
            member_aliases[mk].add(m["sender_name"])
        if m["date"]:
            daily_senders[m["date"]].add(mk)
        if m["dt"] is not None:
            monthly_member_counts[m["dt"].strftime("%Y-%m")][mk] += 1

        # Track social interactions
        explicit_hit = False
        q_tk = m.get("quote_target_key")
        if not q_tk and m["quote_sender"]:
            q_tk = resolve_actor_name(m["quote_sender"], name_to_key, self_key, member_names)
        if q_tk and q_tk != mk:
            interactions_quote[mk][q_tk] += 1
            interactions_total[mk][q_tk] += 3
            explicit_hit = True

        for mention in m["mentions"]:
            t_key = resolve_actor_name(mention, name_to_key, self_key, member_names)
            if t_key and t_key != mk:
                interactions_mention[mk][t_key] += 1
                interactions_total[mk][t_key] += 2
                explicit_hit = True

        if not explicit_hit:
            prev, _ = find_preceding_context(messages, i, max_gap_seconds=180, lookback_limit=5)
            if prev is not None and prev["member_key"] != mk:
                interactions_reply[mk][prev["member_key"]] += 1
                interactions_total[mk][prev["member_key"]] += 1

    vocab_features = extract_member_vocab_features(messages, member_indices)

    # Build per-member stats
    member_stats: List[Dict[str, Any]] = []
    for mk, idxs in member_indices.items():
        text_lens: List[int] = []
        night_count = 0
        sticker_count = 0
        image_count = 0
        link_count = 0
        quote_reply_count = 0
        voice_count = 0
        video_count = 0
        question_count = 0
        exclaim_count = 0
        long_msg_count = 0
        active_dates: set = set()
        hour_counter: Counter = Counter()
        first_seen = ""
        last_seen = ""

        for idx in idxs:
            m = messages[idx]
            if m["dt_str"]:
                if not first_seen:
                    first_seen = m["dt_str"]
                last_seen = m["dt_str"]
            if m["date"]:
                active_dates.add(m["date"])
            if m["hour"] is not None:
                hour_counter[m["hour"]] += 1
                if is_night_hour(m["hour"]):
                    night_count += 1

            mt = m["msg_type"]
            if mt == "sticker":
                sticker_count += 1
            elif mt == "image":
                image_count += 1
            elif mt == "voice":
                voice_count += 1
            elif mt == "video":
                video_count += 1

            if m["is_link"]:
                link_count += 1
            if m["is_quote_reply"]:
                quote_reply_count += 1

            if m["is_text_like"] and m["text"]:
                tlen = len(m["text"])
                text_lens.append(tlen)
                if tlen >= 50:
                    long_msg_count += 1
                if is_question(m["text"]):
                    question_count += 1
                if "!" in m["text"] or "！" in m["text"]:
                    exclaim_count += 1

        msg_cnt = len(idxs)
        txt_cnt = len(text_lens)
        total_chars = sum(text_lens)
        avg_len = round(total_chars / txt_cnt, 2) if txt_cnt else 0.0
        med_len = round(float(statistics.median(text_lens)), 1) if txt_cnt else 0.0
        max_len = max(text_lens) if text_lens else 0
        night_ratio = round(night_count / msg_cnt, 4) if msg_cnt else 0.0
        q_ratio = round(question_count / txt_cnt, 4) if txt_cnt else 0.0
        peak_hour = hour_counter.most_common(1)[0][0] if hour_counter else None

        # Day-period breakdown
        period_counts = {
            "late_night_00_05": sum(hour_counter[h] for h in range(0, 6)),
            "morning_06_11": sum(hour_counter[h] for h in range(6, 12)),
            "afternoon_12_17": sum(hour_counter[h] for h in range(12, 18)),
            "evening_18_22": sum(hour_counter[h] for h in range(18, 23)),
            "night_23": hour_counter[23],
        }

        top_partners = [
            {
                "name": member_names.get(tk, tk),
                "member_id": member_ids.get(tk, tk),
                "score": sc,
                "quote_replies": interactions_quote[mk][tk],
                "mentions": interactions_mention[mk][tk],
                "fast_replies": interactions_reply[mk][tk],
            }
            for tk, sc in interactions_total[mk].most_common(6)
        ]

        vf = vocab_features.get(mk, {})
        member_stats.append(
            {
                "member_key": mk,
                "member_id": member_ids[mk],
                "display_name": member_names[mk],
                "aliases": sorted(a for a in member_aliases[mk] if a != member_names[mk]),
                "is_self": member_self[mk],
                "message_count": msg_cnt,
                "text_count": txt_cnt,
                "total_chars": total_chars,
                "avg_char_len": avg_len,
                "median_char_len": med_len,
                "max_char_len": max_len,
                "long_msg_count": long_msg_count,
                "night_msg_count": night_count,
                "night_active_ratio": night_ratio,
                "period_distribution": period_counts,
                "hourly_distribution": {f"{h:02d}": hour_counter.get(h, 0) for h in range(24)},
                "sticker_count": sticker_count,
                "image_count": image_count,
                "link_count": link_count,
                "quote_reply_count": quote_reply_count,
                "voice_count": voice_count,
                "video_count": video_count,
                "revoke_count": revoke_by_member.get(mk, 0),
                "pat_sent_count": pat_sent.get(mk, 0),
                "pat_received_count": pat_received.get(mk, 0),
                "question_count": question_count,
                "question_ratio": q_ratio,
                "exclaim_count": exclaim_count,
                "active_days": len(active_dates),
                "first_seen": first_seen,
                "last_seen": last_seen,
                "peak_hour": peak_hour,
                "top_interacted_with": top_partners,
                "top_catchphrases": vf.get("top_catchphrases", [])[:10],
                "distinctive_words": vf.get("distinctive_words", [])[:12],
                "top_inline_emojis": vf.get("top_inline_emojis", [])[:8],
                "_vocab": vf,
            }
        )

    member_stats.sort(
        key=lambda x: (-x["message_count"], -x["text_count"], -x["total_chars"], x["display_name"])
    )

    pad = max(2, len(str(len(member_stats))))
    used_stems: set = set()
    for rank, ms in enumerate(member_stats, 1):
        ms["rank"] = rank
        safe = sanitize_filename(ms["display_name"])
        stem = f"{rank:0{pad}d}_{safe}"
        if stem in used_stems:
            suffix = 2
            while f"{stem}_{suffix}" in used_stems:
                suffix += 1
            stem = f"{stem}_{suffix}"
        used_stems.add(stem)
        ms["digest_file"] = f"members/{stem}_digest.md"
        ms["full_text_file"] = f"members/{stem}_full.txt"
        ms["_stem"] = stem

    start_dt = min(valid_dts) if valid_dts else None
    end_dt = max(valid_dts) if valid_dts else None
    span_days = ((end_dt.date() - start_dt.date()).days + 1) if (start_dt and end_dt) else 0

    top_days = [
        {
            "date": d,
            "message_count": cnt,
            "unique_senders": len(daily_senders.get(d, set())),
        }
        for d, cnt in daily_counts.most_common(15)
    ]

    # Pairwise matrix (serializable)
    pairwise_directed: Dict[str, Dict[str, Dict[str, int]]] = {}
    for ms_a in member_stats:
        mk_a = ms_a["member_key"]
        name_a = ms_a["display_name"]
        pairwise_directed[name_a] = {}
        for ms_b in member_stats:
            mk_b = ms_b["member_key"]
            if mk_a == mk_b:
                continue
            name_b = ms_b["display_name"]
            pairwise_directed[name_a][name_b] = {
                "score": interactions_total[mk_a][mk_b],
                "quote_replies": interactions_quote[mk_a][mk_b],
                "mentions": interactions_mention[mk_a][mk_b],
                "fast_replies": interactions_reply[mk_a][mk_b],
                "pats": pat_matrix[mk_a][mk_b],
            }

    # Detect export-account accounting caveats (image / sticker / quote_reply)
    self_members = [ms for ms in member_stats if ms["is_self"]]
    non_self_members = [ms for ms in member_stats if not ms["is_self"]]
    self_img_total = sum(ms["image_count"] for ms in self_members)
    self_stk_total = sum(ms["sticker_count"] for ms in self_members)
    self_quote_total = sum(ms["quote_reply_count"] for ms in self_members)
    non_self_img_total = sum(ms["image_count"] for ms in non_self_members)
    non_self_stk_total = sum(ms["sticker_count"] for ms in non_self_members)
    non_self_quote_total = sum(ms["quote_reply_count"] for ms in non_self_members)

    zero_media_asymmetry = bool(
        (self_members and non_self_members)
        and (
            ((self_img_total > 0 or self_stk_total > 0) and non_self_img_total == 0 and non_self_stk_total == 0)
            or ((non_self_img_total > 0 or non_self_stk_total > 0) and self_img_total == 0 and self_stk_total == 0)
        )
    )
    zero_quote_asymmetry = bool(
        (self_members and non_self_members)
        and (
            (non_self_quote_total > 0 and self_quote_total == 0)
            or (self_quote_total > 0 and non_self_quote_total == 0)
        )
    )
    caveat_notes: List[str] = [
        "在 Mac 微信 4.x / chatlog-keeper 群聊导出中，导出账号（is_self=true）与非本人群成员的 image（图片）、sticker（表情包）及 quote_reply（引用回复）字段可能存在数据库解析口径差异（例如非本人成员的 image/sticker 显示为 0，或仅导出账号/仅非本人账号归属到特定富媒体类型）。统计为 0 不代表该成员实际未发送图片、表情包或引用回复，分析时请勿据此下结论。"
    ]
    if zero_media_asymmetry:
        caveat_notes.append(
            f"本次语料已检测到显著的媒体口径不对称：导出账号 image={self_img_total}/sticker={self_stk_total}，非导出账号合计 image={non_self_img_total}/sticker={non_self_stk_total}。"
        )
    if zero_quote_asymmetry:
        caveat_notes.append(
            f"本次语料已检测到引用回复口径不对称：导出账号 quote_reply={self_quote_total}，非导出账号合计 quote_reply={non_self_quote_total}。"
        )

    data_caveats = {
        "export_account_media_caveat": " ".join(caveat_notes),
        "self_member_names": [ms["display_name"] for ms in self_members],
        "observed_media_asymmetry": zero_media_asymmetry,
        "observed_quote_asymmetry": zero_quote_asymmetry,
        "counts_by_role": {
            "self": {
                "image": self_img_total,
                "sticker": self_stk_total,
                "quote_reply": self_quote_total,
            },
            "non_self": {
                "image": non_self_img_total,
                "sticker": non_self_stk_total,
                "quote_reply": non_self_quote_total,
            },
        },
    }

    overview = {
        "group_name": session.get("conv_name") or session.get("conv_id") or "Unnamed Group",
        "conv_id": session.get("conv_id") or "",
        "generated_at": dt.datetime.now(tz=make_tz(tz_offset)).isoformat(timespec="seconds"),
        "timezone": f"UTC{tz_offset:+d}",
        "night_window": "23:00-05:59",
        "time_range": {
            "start": start_dt.strftime("%Y-%m-%d %H:%M:%S") if start_dt else "",
            "end": end_dt.strftime("%Y-%m-%d %H:%M:%S") if end_dt else "",
            "start_ts": start_dt.timestamp() if start_dt else None,
            "end_ts": end_dt.timestamp() if end_dt else None,
            "span_days": span_days,
        },
        "total_messages": len(messages),
        "human_messages": sum(ms["message_count"] for ms in member_stats),
        "system_or_pseudo_messages": len(messages) - sum(ms["message_count"] for ms in member_stats),
        "active_days": len(daily_counts),
        "total_members": len(member_stats),
        "filtered_pseudo_senders": filtered_pseudo_senders,
        "discovered_aliases": discovered_aliases,
        "data_caveats": data_caveats,
        "message_type_counts": dict(type_counts.most_common()),
        "hourly_distribution": {f"{h:02d}": hourly_counts.get(f"{h:02d}", 0) for h in range(24)},
        "monthly_distribution": dict(sorted(monthly_counts.items())),
        "weekly_distribution": dict(sorted(weekly_counts.items())),
        "top_active_days": top_days,
        "pairwise_interactions": pairwise_directed,
        "members": [
            {k: v for k, v in ms.items() if not k.startswith("_") and k != "member_key"}
            for ms in member_stats
        ],
    }

    extra_interaction_data = {
        "interactions_total": interactions_total,
        "interactions_quote": interactions_quote,
        "interactions_mention": interactions_mention,
        "interactions_reply": interactions_reply,
        "pat_matrix": pat_matrix,
        "monthly_member_counts": monthly_member_counts,
        "member_names": member_names,
    }
    return overview, member_stats, member_indices, extra_interaction_data


def pick_time_spread(
    candidates: List[Tuple[float, int]],
    budget: int,
    n_buckets: int = 10,
) -> List[int]:
    """Select up to `budget` indices from scored (score, msg_idx) spread across timeline buckets."""
    if not candidates or budget <= 0:
        return []
    if len(candidates) <= budget:
        return sorted(idx for _, idx in candidates)

    all_idxs = [idx for _, idx in candidates]
    lo, hi = min(all_idxs), max(all_idxs)
    span = max(1, hi - lo + 1)
    buckets: List[List[Tuple[float, int]]] = [[] for _ in range(n_buckets)]
    for sc, idx in candidates:
        b = min(n_buckets - 1, int((idx - lo) * n_buckets / span))
        buckets[b].append((sc, idx))
    for b_list in buckets:
        b_list.sort(key=lambda x: (-x[0], x[1]))

    picked: List[int] = []
    picked_set: set = set()
    # Round-robin across buckets so every period of the chat is represented
    round_i = 0
    while len(picked) < budget:
        added_this_round = False
        for b_list in buckets:
            if round_i < len(b_list):
                idx = b_list[round_i][1]
                if idx not in picked_set:
                    picked.append(idx)
                    picked_set.add(idx)
                    added_this_round = True
                    if len(picked) >= budget:
                        break
        if not added_this_round:
            break
        round_i += 1
    return sorted(picked)


def curate_member_sections(
    messages: Sequence[Dict[str, Any]],
    text_indices: List[int],
    domain_re: re.Pattern = TECH_ACADEMIC_RE,
) -> Dict[str, List[int]]:
    """
    Build 4 deduplicated, high-signal excerpt lists covering the member's full timeline:
      - long_expr: Long / high-information / logic expressions
      - tech_qa: Tech / work / academic / custom-domain Q&A
      - personality_taste: Taste / hobbies / aesthetics / memes / strong emotion
      - timeline_baseline: Balanced early / middle / late everyday slices
    """
    used: set = set()

    # 1. Long / high-information expressions (skip pure URL-only messages)
    long_cands: List[Tuple[float, int]] = []
    for idx in text_indices:
        m = messages[idx]
        t = m["text"]
        t_no_url = URL_RE.sub("", t).strip()
        tlen = len(t_no_url)
        if tlen >= 38:
            # Prefer authentic medium-to-long human prose (40..600 chars) over giant pasted docs (>1200 chars)
            eff_len = min(tlen, 450) if tlen <= 1000 else 280
            sc = eff_len + (25 if m["is_quote_reply"] else 0) + (15 if is_question(t) else 0)
            long_cands.append((sc, idx))
    long_picked = pick_time_spread(long_cands, budget=60, n_buckets=10)
    used.update(long_picked)

    # 2. Tech / work / academic / custom-domain Q&A
    tech_cands: List[Tuple[float, int]] = []
    for idx in text_indices:
        if idx in used:
            continue
        m = messages[idx]
        t = m["text"]
        hits = len(domain_re.findall(t))
        q = is_question(t)
        if hits >= 1 or (q and len(t) >= 12):
            sc = hits * 18 + (10 if q else 0) + (8 if m["is_quote_reply"] else 0) + min(len(t), 120) * 0.4
            if hits >= 1 or len(t) >= 14:
                tech_cands.append((sc, idx))
    tech_picked = pick_time_spread(tech_cands, budget=60, n_buckets=10)
    used.update(tech_picked)

    # 3. Personality / taste / romance / banter / hobbies / emotion / memes
    taste_cands: List[Tuple[float, int]] = []
    for idx in text_indices:
        if idx in used:
            continue
        m = messages[idx]
        t = m["text"]
        hits = len(PERSONALITY_TASTE_RE.findall(t))
        if hits >= 1:
            sc = (
                hits * 20
                + (8 if is_night_hour(m["hour"]) else 0)
                + (8 if m["is_quote_reply"] else 0)
                + min(len(t), 100) * 0.35
            )
            taste_cands.append((sc, idx))
    taste_picked = pick_time_spread(taste_cands, budget=75, n_buckets=12)
    used.update(taste_picked)

    # 4. Full-timeline balanced baseline (early / mid / late)
    rem = [idx for idx in text_indices if idx not in used and len(messages[idx]["text"]) >= 5]
    if not rem:
        rem = [idx for idx in text_indices if idx not in used]
    timeline_picked: List[int] = []
    if rem:
        n = len(rem)
        era_sz = max(1, n // 3)
        eras = [rem[:era_sz], rem[era_sz : era_sz * 2], rem[era_sz * 2 :]]
        per_era = 25
        for era in eras:
            if not era:
                continue
            if len(era) <= per_era:
                timeline_picked.extend(era)
            else:
                step = len(era) / float(per_era)
                for i in range(per_era):
                    timeline_picked.append(era[min(len(era) - 1, int(i * step))])
    timeline_picked = sorted(set(timeline_picked))

    return {
        "long_expr": long_picked,
        "tech_qa": tech_picked,
        "personality_taste": taste_picked,
        "timeline_baseline": timeline_picked,
    }


def render_excerpt_block(
    messages: Sequence[Dict[str, Any]], idx: int, member_name: str
) -> List[str]:
    """Render one curated utterance with preceding 1-2 and following 1-2 group messages."""
    m = messages[idx]
    before, after = find_surrounding_context(messages, idx, before_n=2, after_n=2, max_gap_seconds=900)
    lines: List[str] = []
    ts_str = m["dt_str"] or "未知时间"
    lines.append(f"#### `[{ts_str}]`")
    for bm, delta in before:
        btxt = re.sub(r"\s*\n\s*", " / ", bm["display_text"]).strip()
        if len(btxt) > 130:
            btxt = btxt[:127] + "..."
        d_str = format_time_delta(delta, signed=True)
        lines.append(f"> 上文 ({d_str}) **{bm['canonical_name']}**：{btxt}")

    quote_note = ""
    if m["is_quote_reply"] and (m["quote_sender"] or m["quote_summary"]):
        qs = m["quote_sender"] or "某人"
        qc = m["quote_summary"] or ""
        quote_note = f" *(引用 {qs}: {qc})*"
    raw_body = m["text"].strip()
    if len(raw_body) > 550:
        raw_body = raw_body[:520].rstrip() + f" ...（节选，原消息共 {len(m['text'].strip())} 字，完整见 `_full.txt`）"
    # Escape leading markdown heading hashes inside pasted multi-line blocks so digest outline stays clean
    safe_lines = [
        re.sub(r"^(#{1,6})\s", r"\\\1 ", ln.rstrip()) for ln in raw_body.splitlines()
    ]
    body = "\n  ".join(safe_lines)
    lines.append(f"- **【{member_name}】**{quote_note} {body}")

    for am, delta in after:
        atxt = re.sub(r"\s*\n\s*", " / ", am["display_text"]).strip()
        if len(atxt) > 130:
            atxt = atxt[:127] + "..."
        d_str = format_time_delta(delta, signed=True)
        lines.append(f"> 下文 ({d_str}) **{am['canonical_name']}**：{atxt}")
    lines.append("")
    return lines


def make_ascii_bar(val: int, max_val: int, width: int = 16) -> str:
    if max_val <= 0 or val <= 0:
        return ""
    n = max(1, int(round(val / max_val * width)))
    return "█" * n


def write_member_corpora(
    outdir: Path,
    group_name: str,
    messages: Sequence[Dict[str, Any]],
    member_stats: Sequence[Dict[str, Any]],
    member_indices: Dict[str, List[int]],
    domain_re: re.Pattern = TECH_ACADEMIC_RE,
    data_caveats: Optional[Dict[str, Any]] = None,
) -> None:
    members_dir = outdir / "members"
    members_dir.mkdir(parents=True, exist_ok=True)

    for ms in member_stats:
        mk = ms["member_key"]
        idxs = member_indices[mk]
        stem = ms["_stem"]
        full_path = members_dir / f"{stem}_full.txt"
        digest_path = members_dir / f"{stem}_digest.md"

        # 1. Always write <rank>_<safe_name>_full.txt (complete chronological record)
        full_lines: List[str] = [
            f"# 完整发言全量记录：{ms['display_name']}（群聊：{group_name}）",
            f"# 排名：#{ms['rank']} | ID：{ms['member_id']} | 别名：{', '.join(ms['aliases']) or '无'}",
            f"# 总消息：{ms['message_count']} | 文本条数：{ms['text_count']} | 总字数：{ms['total_chars']} | 撤回：{ms['revoke_count']}",
            "=" * 78,
            "",
        ]
        last_date = None
        for idx in idxs:
            m = messages[idx]
            if m["date"] and m["date"] != last_date:
                last_date = m["date"]
                full_lines.append(f"--- {last_date} ---")
            # Show concise preceding context from another speaker if within 10 min
            prev, delta = find_preceding_context(messages, idx, max_gap_seconds=600, lookback_limit=6)
            if prev is not None and (idx == 0 or messages[idx - 1]["member_key"] != mk):
                p_prev = re.sub(r"\s+", " ", prev["display_text"]).strip()[:90]
                full_lines.append(f"  [上文 {prev['canonical_name']} {format_time_delta(delta)}]: {p_prev}")
            ts_label = m["dt_str"] or "未知时间"
            disp = re.sub(r"\s*\n\s*", " / ", m["display_text"]).strip()
            full_lines.append(f"[{ts_label}] ({m['msg_type']}) {disp}")
        full_path.write_text("\n".join(full_lines) + "\n", encoding="utf-8")

        # 2. Write <rank>_<safe_name>_digest.md (high-density curated corpus package)
        text_indices = [
            idx for idx in idxs if messages[idx]["is_text_like"] and messages[idx]["text"]
        ]
        link_indices = [
            idx for idx in idxs if messages[idx]["is_link"] and not messages[idx]["is_text_like"]
        ]
        sections = curate_member_sections(messages, text_indices, domain_re=domain_re)
        total_curated = sum(len(v) for v in sections.values())

        vf = ms.get("_vocab", {})
        md: List[str] = []
        md.append(f"# #{ms['rank']} {ms['display_name']} — 人物语料精选包")
        md.append("")
        md.append(f"- **所属群聊**：{group_name}")
        md.append(
            f"- **成员 ID**：`{ms['member_id']}`" + ("（导出账号/本人）" if ms["is_self"] else "")
        )
        if ms["aliases"]:
            md.append(f"- **群内曾用名/昵称（自动识别）**：{', '.join(ms['aliases'])}")
        md.append(
            f"- **活跃周期**：{ms['first_seen'] or '未知'} ~ {ms['last_seen'] or '未知'}（共活跃 {ms['active_days']} 天）"
        )
        md.append(
            f"- **全量语料索引**：共 {ms['text_count']} 条文本发言，本文精选 **{total_curated}** 条高信息密度片段（均附紧邻前后 1-2 条群聊上下文）；完整全量记录见 `{stem}_full.txt`。"
        )
        md.append("")

        # Section 1: Detailed stats
        md.append("## 一、基础行为与风格统计")
        md.append("")
        peak_str = (
            f"{ms['peak_hour']:02d}:00-{ms['peak_hour']:02d}:59"
            if ms["peak_hour"] is not None
            else "未知"
        )
        md.append("| 指标 | 数值 | 指标 | 数值 |")
        md.append("| --- | --- | --- | --- |")
        md.append(f"| 总消息数 | {ms['message_count']} | 文本条数 | {ms['text_count']} |")
        md.append(
            f"| 总字数 | {ms['total_chars']} | 平均字长 / 中位数 | {ms['avg_char_len']} / {ms['median_char_len']} |"
        )
        md.append(
            f"| 最长单条字数 | {ms['max_char_len']} | 长文数 (≥50字) | {ms['long_msg_count']} |"
        )
        md.append(
            f"| 夜间活跃占比 (23-06点) | {ms['night_active_ratio'] * 100:.1f}% ({ms['night_msg_count']}条) | 最活跃时段 | {peak_str} |"
        )
        md.append(
            f"| 提问句占比 | {ms['question_ratio'] * 100:.1f}% ({ms['question_count']}条) | 感叹句数 | {ms['exclaim_count']} |"
        )
        md.append(
            f"| 引用回复数 | {ms['quote_reply_count']} | 撤回次数 | {ms['revoke_count']} |"
        )
        md.append(
            f"| 表情包 / 图片 | {ms['sticker_count']} / {ms['image_count']} | 链接分享 / 语音 / 视频 | {ms['link_count']} / {ms['voice_count']} / {ms['video_count']} |"
        )
        md.append(
            f"| 拍一拍（发起 / 被拍） | {ms['pat_sent_count']} / {ms['pat_received_count']} | 日均消息（活跃日） | {ms['message_count'] / max(1, ms['active_days']):.1f} |"
        )
        md.append("")
        if data_caveats and data_caveats.get("export_account_media_caveat"):
            md.append(f"> **口径说明**：{data_caveats['export_account_media_caveat']}")
            md.append("")

        # Day/night period breakdown
        pd = ms["period_distribution"]
        tot_m = max(1, ms["message_count"])
        md.append("### 昼夜作息分布")
        md.append("")
        md.append(
            f"- 凌晨 (00-05点)：{pd['late_night_00_05']} ({pd['late_night_00_05'] / tot_m * 100:.1f}%) | "
            f"上午 (06-11点)：{pd['morning_06_11']} ({pd['morning_06_11'] / tot_m * 100:.1f}%) | "
            f"下午 (12-17点)：{pd['afternoon_12_17']} ({pd['afternoon_12_17'] / tot_m * 100:.1f}%) | "
            f"晚间 (18-22点)：{pd['evening_18_22']} ({pd['evening_18_22'] / tot_m * 100:.1f}%) | "
            f"深夜 (23点)：{pd['night_23']} ({pd['night_23'] / tot_m * 100:.1f}%)"
        )
        md.append("")

        # Interaction targets
        md.append("### 高频回复与互动对象")
        md.append("")
        if ms["top_interacted_with"]:
            md.append("| 对象 | 综合互动分 | 引用回复 | @提及 | 紧邻快回(≤3min) |")
            md.append("| --- | --- | --- | --- | --- |")
            for p in ms["top_interacted_with"]:
                md.append(
                    f"| {p['name']} | {p['score']} | {p['quote_replies']} | {p['mentions']} | {p['fast_replies']} |"
                )
        else:
            md.append("*暂无显著定向互动记录。*")
        md.append("")

        # Section 2: Catchphrases & vocab
        md.append("## 二、口头禅、高频词与用语习惯")
        md.append("")
        if vf.get("top_catchphrases"):
            md.append(
                "- **高频短句/口头禅**："
                + "、".join(f"`{x['phrase']}`({x['count']})" for x in vf["top_catchphrases"])
            )
        if vf.get("distinctive_catchphrases"):
            md.append(
                "- **个人专属显著口头禅（相对全群高溢价）**："
                + "、".join(
                    f"`{x['phrase']}`({x['count']})" for x in vf["distinctive_catchphrases"]
                )
            )
        if vf.get("distinctive_words"):
            md.append(
                "- **个人高频特色词（相对全群显著）**："
                + "、".join(f"{x['word']}({x['count']})" for x in vf["distinctive_words"])
            )
        if vf.get("top_words"):
            md.append(
                "- **常见中文词频 Top**："
                + "、".join(f"{x['word']}({x['count']})" for x in vf["top_words"])
            )
        if vf.get("top_en_tokens"):
            md.append(
                "- **高频英文/技术词**："
                + "、".join(f"`{x['token']}`({x['count']})" for x in vf["top_en_tokens"])
            )
        if vf.get("top_inline_emojis"):
            md.append(
                "- **最常用微信小黄脸表情**："
                + "、".join(f"{x['emoji']}({x['count']})" for x in vf["top_inline_emojis"])
            )
        md.append("")

        # Shared links/media
        if link_indices:
            md.append("### 分享链接 / 视频 / 富媒体摘要")
            md.append("")
            for idx in link_indices[:25]:
                m = messages[idx]
                md.append(f"- `[{m['dt_str']}]` {m['display_text']}")
            if len(link_indices) > 25:
                md.append(f"- *（其余 {len(link_indices) - 25} 条分享见 `_full.txt`）*")
            md.append("")

        # Section 3: Curated high-signal slices
        cat_specs = [
            (
                "long_expr",
                "## 三、高信息量长文与逻辑表达精选",
                "（优先覆盖全周期长文本与深度观点，用于评估思维密度、逻辑结构与表达能力）",
            ),
            (
                "tech_qa",
                "## 四、专业 / 技术 / 科研 / 工作与提问解答精选",
                "（技术、编程、AI、科研、工作讨论与答疑片段，支持通过 `--domain-keywords` 扩展领域词，用于评估专业深度、思考方式与解决问题能力）",
            ),
            (
                "personality_taste",
                "## 五、性格、审美、爱好、玩梗与情绪表达精选",
                "（偏好、审美趣味、兴趣爱好、影视/游戏/二次元、玩梗互动与情绪爆发片段，用于评估性格底色与表达风格）",
            ),
            (
                "timeline_baseline",
                "## 六、全周期日常对话时间线抽样（前 / 中 / 后期）",
                "（从剩余发言中按时间均匀抽样，保留日常真实语感与随时间的变化）",
            ),
        ]

        for cat_key, heading, subtitle in cat_specs:
            picked = sections[cat_key]
            md.append(f"{heading}（{len(picked)} 条）")
            md.append("")
            md.append(subtitle)
            md.append("")
            if not picked:
                md.append("*本维度无额外精选片段。*")
                md.append("")
                continue
            for idx in picked:
                md.extend(render_excerpt_block(messages, idx, ms["display_name"]))

        digest_path.write_text("\n".join(md).rstrip() + "\n", encoding="utf-8")


def extract_discussion_bursts(
    messages: Sequence[Dict[str, Any]],
    gap_seconds: int = 900,
    max_bursts: int = 16,
    max_msgs_per_burst: int = 40,
) -> List[Dict[str, Any]]:
    human_msgs = [m for m in messages if not m["is_system"]]
    if not human_msgs:
        return []

    raw_bursts: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    last_ts: Optional[float] = None
    for m in human_msgs:
        ts = m["ts"]
        if cur and ts is not None and last_ts is not None and (ts - last_ts) > gap_seconds:
            raw_bursts.append(cur)
            cur = []
        cur.append(m)
        if ts is not None:
            last_ts = ts
    if cur:
        raw_bursts.append(cur)

    scored: List[Dict[str, Any]] = []
    for burst in raw_bursts:
        speakers = Counter(m["canonical_name"] for m in burst)
        uniq_sp = len(speakers)
        if len(burst) < 6 or (uniq_sp < 3 and len(raw_bursts) > 3):
            continue
        start_ts = burst[0]["ts"]
        end_ts = burst[-1]["ts"]
        duration_min = max(1.0, ((end_ts - start_ts) / 60.0) if (start_ts and end_ts) else 1.0)
        density = len(burst) / duration_min
        quote_cnt = sum(1 for m in burst if m["is_quote_reply"] or m["mentions"])
        total_chars = sum(len(m["text"]) for m in burst if m["is_text_like"])
        score = (
            uniq_sp * 15.0
            + min(len(burst), 120) * 1.4
            + min(density, 12.0) * 3.5
            + quote_cnt * 2.5
            + min(total_chars / 250.0, 25.0)
        )

        excerpt = burst
        if len(burst) > max_msgs_per_burst:
            best_start = 0
            best_win_sc = -1.0
            for si in range(0, len(burst) - max_msgs_per_burst + 1, 5):
                win = burst[si : si + max_msgs_per_burst]
                w_sp = len({m["canonical_name"] for m in win})
                w_txt = sum(len(m["text"]) for m in win if m["is_text_like"])
                w_sc = w_sp * 12 + min(w_txt / 100.0, 35)
                if w_sc > best_win_sc:
                    best_win_sc = w_sc
                    best_start = si
            excerpt = burst[best_start : best_start + max_msgs_per_burst]

        scored.append(
            {
                "score": round(score, 2),
                "date": burst[0]["date"] or "未知日期",
                "start_str": burst[0]["dt_str"],
                "end_str": burst[-1]["dt_str"],
                "duration_min": round(duration_min, 1),
                "total_msgs": len(burst),
                "unique_speakers": uniq_sp,
                "top_speakers": speakers.most_common(6),
                "excerpt": excerpt,
                "truncated": len(burst) > len(excerpt),
            }
        )

    scored.sort(key=lambda b: (-b["score"], b["start_str"]))
    picked: List[Dict[str, Any]] = []
    date_counts: Counter = Counter()
    deferred: List[Dict[str, Any]] = []
    for b in scored:
        if len(picked) >= max_bursts:
            break
        if date_counts[b["date"]] < 2:
            picked.append(b)
            date_counts[b["date"]] += 1
        else:
            deferred.append(b)
    for b in deferred:
        if len(picked) >= max_bursts:
            break
        picked.append(b)
    picked.sort(key=lambda b: b["start_str"])
    return picked


def write_group_interactions(
    outdir: Path,
    overview: Dict[str, Any],
    member_stats: Sequence[Dict[str, Any]],
    messages: Sequence[Dict[str, Any]],
    extra: Dict[str, Any],
) -> None:
    out_path = outdir / "group_interactions.md"
    lines: List[str] = []

    tr = overview["time_range"]
    lines.append(f"# 群聊社交动态与名场面：{overview['group_name']}")
    lines.append("")
    lines.append(
        f"- **时间跨度**：{tr['start']} ~ {tr['end']}（跨 {tr['span_days']} 天，活跃 {overview['active_days']} 天）"
    )
    lines.append(
        f"- **消息规模**：总计 {overview['total_messages']} 条（真人消息 {overview['human_messages']} 条，系统/伪发送者记录 {overview['system_or_pseudo_messages']} 条，真人成员 {overview['total_members']} 人）"
    )
    if overview["discovered_aliases"]:
        alias_str = "、".join(f"`{a}`→{n}" for a, n in sorted(overview["discovered_aliases"].items()))
        lines.append(f"- **自动识别的群内昵称映射**：{alias_str}")
    caveat_txt = (overview.get("data_caveats") or {}).get("export_account_media_caveat")
    if caveat_txt:
        lines.append("")
        lines.append(f"> **数据口径说明（image / sticker / quote_reply）**：{caveat_txt}")
    lines.append("")

    # 1. Pairwise interaction matrix
    lines.append("## 一、成员两两互动频次矩阵（综合分：引用×3 + @提及×2 + 3分钟内快回×1）")
    lines.append("")
    names = [ms["display_name"] for ms in member_stats]
    mks = [ms["member_key"] for ms in member_stats]
    itot = extra["interactions_total"]
    iq = extra["interactions_quote"]
    im = extra["interactions_mention"]
    ir = extra["interactions_reply"]
    ip = extra["pat_matrix"]

    lines.append("| 发起方 \\ 对象 | " + " | ".join(names) + " |")
    lines.append("| --- | " + " | ".join("---" for _ in names) + " |")
    for mk_a, name_a in zip(mks, names):
        row = []
        for mk_b in mks:
            if mk_a == mk_b:
                row.append("-")
            else:
                row.append(str(itot[mk_a][mk_b]))
        lines.append(f"| **{name_a}** | " + " | ".join(row) + " |")
    lines.append("")

    # Undirected pair ranking (CP / 最佳损友 / 高频搭档)
    undirected: List[Tuple[int, str, str, int, int, int, int]] = []
    for i in range(len(mks)):
        for j in range(i + 1, len(mks)):
            a, b = mks[i], mks[j]
            tot = itot[a][b] + itot[b][a]
            q_cnt = iq[a][b] + iq[b][a]
            m_cnt = im[a][b] + im[b][a]
            r_cnt = ir[a][b] + ir[b][a]
            p_cnt = ip[a][b] + ip[b][a]
            undirected.append((tot, names[i], names[j], q_cnt, m_cnt, r_cnt, p_cnt))
    undirected.sort(key=lambda x: -x[0])

    lines.append("### 双向互动组合排行（CP / 铁搭档热度）")
    lines.append("")
    lines.append("| 排名 | 成员组合 | 双向综合分 | 互相引用 | 互相@ | 紧邻快回 | 互相拍一拍 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for rk, (tot, na, nb, qc, mc, rc, pc) in enumerate(undirected, 1):
        lines.append(f"| {rk} | {na} ↔ {nb} | {tot} | {qc} | {mc} | {rc} | {pc} |")
    lines.append("")

    # 2. Activity curves (Monthly, Weekly, Hourly)
    lines.append("## 二、活跃周期曲线")
    lines.append("")
    lines.append("### 按月活跃趋势（含成员占比）")
    lines.append("")
    mm_counts = extra["monthly_member_counts"]
    lines.append("| 月份 | 总消息 | 趋势条 | " + " | ".join(names) + " |")
    lines.append("| --- | --- | --- | " + " | ".join("---" for _ in names) + " |")
    max_mo = max(overview["monthly_distribution"].values()) if overview["monthly_distribution"] else 1
    for mo, cnt in overview["monthly_distribution"].items():
        bar = make_ascii_bar(cnt, max_mo, 14)
        per_m = [str(mm_counts[mo][mk]) for mk in mks]
        lines.append(f"| {mo} | {cnt} | `{bar}` | " + " | ".join(per_m) + " |")
    lines.append("")

    lines.append("### 按周活跃曲线")
    lines.append("")
    wk_dist = overview["weekly_distribution"]
    max_wk = max(wk_dist.values()) if wk_dist else 1
    lines.append("| 周次 | 消息数 | 活跃曲线 |")
    lines.append("| --- | --- | --- |")
    for wk, cnt in wk_dist.items():
        lines.append(f"| {wk} | {cnt} | `{make_ascii_bar(cnt, max_wk, 24)}` |")
    lines.append("")

    lines.append(f"### 24 小时昼夜活跃曲线（全群，{overview['timezone']}）")
    lines.append("")
    hr_dist = overview["hourly_distribution"]
    max_hr = max(hr_dist.values()) if hr_dist else 1
    lines.append("| 时段 | 消息数 | 活跃曲线 |")
    lines.append("| --- | --- | --- |")
    for h in range(24):
        hk = f"{h:02d}"
        cnt = hr_dist.get(hk, 0)
        lines.append(f"| {hk}:00-{hk}:59 | {cnt} | `{make_ascii_bar(cnt, max_hr, 24)}` |")
    lines.append("")

    # 3. Top active dates
    lines.append("## 三、热度日期排行（Top 15）")
    lines.append("")
    hot_dates = {d["date"] for d in overview["top_active_days"]}
    day_speakers: Dict[str, Counter] = defaultdict(Counter)
    day_hours: Dict[str, Counter] = defaultdict(Counter)
    for m in messages:
        if not m["is_system"] and m["date"] in hot_dates:
            day_speakers[m["date"]][m["canonical_name"]] += 1
            if m["hour"] is not None:
                day_hours[m["date"]][m["hour"]] += 1

    lines.append("| 排名 | 日期 | 消息数 | 发言人数 | 峰值时段 | 核心参与者 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for rk, d in enumerate(overview["top_active_days"], 1):
        dk = d["date"]
        top_sp = "、".join(f"{n}({c})" for n, c in day_speakers[dk].most_common(5))
        pk = day_hours[dk].most_common(1)
        pk_str = f"{pk[0][0]:02d}:00" if pk else "-"
        lines.append(
            f"| {rk} | {dk} | {d['message_count']} | {d['unique_senders']} | {pk_str} | {top_sp} |"
        )
    lines.append("")

    # 4. High-density multi-party discussion highlights
    bursts = extract_discussion_bursts(messages)
    lines.append(f"## 四、群内高频讨论名场面（共 {len(bursts)} 段）")
    lines.append("")
    for idx, b in enumerate(bursts, 1):
        sp_summary = "、".join(f"{n}({c})" for n, c in b["top_speakers"])
        lines.append(
            f"### 名场面 {idx}：{b['start_str']} ~ {b['end_str']}（共 {b['total_msgs']} 条 / {b['unique_speakers']} 人参与 / 约 {b['duration_min']} 分钟）"
        )
        lines.append("")
        lines.append(f"- **参与热度**：{sp_summary}")
        if b["truncated"]:
            lines.append(
                f"- *（该高潮时段共 {b['total_msgs']} 条消息，以下节选互动最密集的 {len(b['excerpt'])} 条）*"
            )
        lines.append("")
        for m in b["excerpt"]:
            t_str = m["dt"].strftime("%H:%M:%S") if m["dt"] else "??:??:??"
            content = re.sub(r"\s*\n\s*", " / ", m["display_text"]).strip()
            lines.append(f"- `[{t_str}]` **{m['canonical_name']}**：{content}")
        lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def print_group_list(sessions: Sequence[Dict[str, Any]], show_all: bool = False) -> None:
    chatrooms = [s for s in sessions if is_chatroom(s)]
    other_count = len(sessions) - len(chatrooms)
    to_show = list(sessions) if (show_all or not chatrooms) else chatrooms
    if chatrooms and not show_all:
        print(
            f"Found {len(chatrooms)} group chats (@chatroom)"
            + (
                f" ({other_count} non-chatroom sessions hidden; use --all-sessions to show)"
                if other_count
                else ""
            )
            + ":"
        )
    else:
        print(f"Found {len(to_show)} sessions:")
    print("-" * 88)
    print(f"{'#':<4} {'Messages':>9}  {'Type':<10}  {'Conv ID':<32}  {'Name'}")
    print("-" * 88)
    for i, s in enumerate(to_show, 1):
        kind = "chatroom" if is_chatroom(s) else "session"
        print(
            f"{i:<4} {len(s['messages']):>9}  {kind:<10}  {(s['conv_id'] or '(none)'):<32}  {s['conv_name'] or '(unnamed)'}"
        )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clean, analyze, and slice WeChat group chat logs into per-member corpora."
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Input JSON/JSONL file or directory (chatlog-keeper export or pre-filtered group JSON).",
    )
    parser.add_argument(
        "--list-groups",
        action="store_true",
        help="Only list group chats (@chatroom or all sessions) with name, ID, and message count.",
    )
    parser.add_argument(
        "--all-sessions",
        action="store_true",
        help="With --list-groups, include non-@chatroom sessions as well.",
    )
    parser.add_argument(
        "--target",
        default=DEFAULT_TARGET,
        help="Target group name or conv_id (fuzzy match). Optional when input contains only a single session.",
    )
    parser.add_argument(
        "--strict-target",
        action="store_true",
        help="Fail if --target does not match even when input contains only a single session.",
    )
    parser.add_argument(
        "--outdir",
        default=DEFAULT_OUTDIR,
        help=f"Output directory. Default: '{DEFAULT_OUTDIR}'.",
    )
    parser.add_argument(
        "--domain-keywords",
        action="append",
        default=[],
        help="Optional extra domain keywords (comma-separated, repeatable) to boost Section 4 curation (e.g. --domain-keywords 'LLM,Rust,K8s').",
    )
    parser.add_argument(
        "--tz-offset",
        type=int,
        default=DEFAULT_TZ_OFFSET_HOURS,
        help=f"Local timezone offset in hours from UTC. Default: {DEFAULT_TZ_OFFSET_HOURS} (Asia/Shanghai).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        print(f"[ERROR] Input path does not exist: {input_path}", file=sys.stderr)
        return 1

    try:
        sessions, contacts = load_sessions(input_path)
    except Exception as exc:
        print(f"[ERROR] Failed to load input: {exc}", file=sys.stderr)
        return 1

    if args.list_groups:
        print_group_list(sessions, show_all=args.all_sessions)
        return 0

    try:
        target_session, match_mode = select_target_session(
            sessions, args.target, strict=args.strict_target
        )
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if match_mode == "single_session_fallback":
        print(
            f"[INFO] Input contains a single session "
            f"(name='{target_session['conv_name']}', id='{target_session['conv_id']}'); "
            f"processing smoothly despite --target='{args.target}'.",
            file=sys.stderr,
        )

    tz = make_tz(args.tz_offset)
    domain_re = build_domain_regex(args.domain_keywords)
    messages, filtered_pseudo, discovered_aliases = normalize_messages(
        target_session["messages"], contacts, tz
    )
    overview, member_stats, member_indices, extra = compute_stats_and_members(
        target_session, messages, filtered_pseudo, discovered_aliases, args.tz_offset
    )

    outdir = Path(args.outdir).expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    overview_path = outdir / "group_overview.json"
    overview_path.write_text(
        json.dumps(overview, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    write_member_corpora(
        outdir=outdir,
        group_name=overview["group_name"],
        messages=messages,
        member_stats=member_stats,
        member_indices=member_indices,
        domain_re=domain_re,
        data_caveats=overview.get("data_caveats"),
    )

    write_group_interactions(
        outdir=outdir,
        overview=overview,
        member_stats=member_stats,
        messages=messages,
        extra=extra,
    )

    print(
        f"[OK] Processed '{overview['group_name']}' ({overview['conv_id'] or 'single-group'}) "
        f"-> {overview['total_messages']} total msgs ({overview['human_messages']} human, "
        f"{len(filtered_pseudo)} pseudo-senders filtered), {overview['total_members']} members, "
        f"{overview['active_days']} active days.\n"
        f"     Overview:     {overview_path}\n"
        f"     Interactions: {outdir / 'group_interactions.md'}\n"
        f"     Members:      {outdir / 'members'} ({overview['total_members']} x [_full.txt + _digest.md])"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
