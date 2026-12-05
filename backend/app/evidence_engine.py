"""命中证据引擎：字符区间、规则来源、适用条文、赔偿原句与分类规则。

本模块不依赖 Web/存储层，所有偏移均为「条款原文」的 Unicode 字符下标
（Python ``str`` 下标，半开区间 ``[start, end)``），保证
``原文[start:end] == 命中文字`` 可以直接切回原文核对。

重叠命中不会合并：每条命中保留各自的规则编码、规则来源与分类规则。
"""
from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime
from typing import Any

# ---------------------------------------------------------------------------
# 时间与基础工具
# ---------------------------------------------------------------------------


def now_iso() -> str:
    """秒级 ISO 时间，便于更正/签字记录排序与展示。"""
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def as_int(value: Any, default: int | None = None) -> int | None:
    """宽松地把请求里的位置/编号转成 int；无法转换时返回 default。"""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    text = str(value).strip()
    match = re.search(r"-?\d+", text)
    return int(match.group(0)) if match else default


def span_label(start: int, end: int) -> str:
    return f"[{start},{end})"


def intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def validate_span(text: str, start: int, end: int) -> tuple[bool, str, str]:
    """校验字符区间，返回 (是否合法, 错误信息, 切出的命中文字)。"""
    if not isinstance(start, int) or not isinstance(end, int):
        return False, "字符区间必须是整数", ""
    if start < 0 or end < 0:
        return False, "字符区间不能为负数", ""
    if start >= end:
        return False, f"字符区间必须满足 起始位置 < 结束位置（收到 {start}~{end}）", ""
    if end > len(text):
        return False, (
            f"结束位置 {end} 超出原文长度 {len(text)}，无法切回原文"
        ), ""
    return True, "", text[start:end]


# ---------------------------------------------------------------------------
# 适用条文（规则引用的法规原文要点，供证据视图列示）
# ---------------------------------------------------------------------------

STATUTES: dict[str, dict[str, str]] = {
    "CIVIL-577": {
        "条文编号": "《中华人民共和国民法典》第五百七十七条",
        "法规名称": "中华人民共和国民法典",
        "发布单位": "全国人民代表大会",
        "条文内容": (
            "当事人一方不履行合同义务或者履行合同义务不符合约定的，"
            "应当承担继续履行、采取补救措施或者赔偿损失等违约责任。"
        ),
    },
    "CIVIL-584": {
        "条文编号": "《中华人民共和国民法典》第五百八十四条",
        "法规名称": "中华人民共和国民法典",
        "发布单位": "全国人民代表大会",
        "条文内容": (
            "当事人一方不履行合同义务或者履行合同义务不符合约定，造成对方损失的，"
            "损失赔偿额应当相当于因违约所造成的损失，包括合同履行后可以获得的利益；"
            "但是，不得超过违约一方订立合同时预见到或者应当预见到的因违约可能造成的损失。"
        ),
    },
    "CIVIL-497": {
        "条文编号": "《中华人民共和国民法典》第四百九十七条",
        "法规名称": "中华人民共和国民法典",
        "发布单位": "全国人民代表大会",
        "条文内容": (
            "提供格式条款一方不合理地免除或者减轻其责任、加重对方责任、限制对方主要权利的，"
            "该格式条款无效。"
        ),
    },
    "CIVIL-506": {
        "条文编号": "《中华人民共和国民法典》第五百零六条",
        "法规名称": "中华人民共和国民法典",
        "发布单位": "全国人民代表大会",
        "条文内容": (
            "合同中的下列免责条款无效：（一）造成对方人身损害的；"
            "（二）因故意或者重大过失造成对方财产损失的。"
        ),
    },
}


def statute_ref(code: str) -> dict[str, str]:
    return deepcopy(STATUTES.get(code, {"条文编号": code, "法规名称": "", "发布单位": "", "条文内容": ""}))


# ---------------------------------------------------------------------------
# 分类规则：信号采用的归类口径（签字快照会冻结其中一条）
# ---------------------------------------------------------------------------

CLASSIFICATIONS: dict[str, dict[str, str]] = {
    "CLS-UNC-01": {
        "编码": "CLS-UNC-01",
        "名称": "无条件承诺分类规则",
        "分类结论": "无条件义务",
        "风险等级": "中",
        "解释": "「无条件」表示义务不附加前提条件，需结合同条赔偿信号判断责任强度。",
    },
    "CLS-COMP-01": {
        "编码": "CLS-COMP-01",
        "名称": "赔偿信号分类规则",
        "分类结论": "赔偿责任",
        "风险等级": "中",
        "解释": "命中「赔偿」关键词，对应违约损失赔偿责任，适用民法典第五百七十七条、第五百八十四条。",
    },
    "CLS-UNCOND-COMP-01": {
        "编码": "CLS-UNCOND-COMP-01",
        "名称": "「无条件赔偿」组合信号分类规则",
        "分类结论": "无条件赔偿",
        "风险等级": "高",
        "解释": (
            "同一原句内「无条件」与「赔偿」两个命中同时成立，构成无前提赔偿承诺；"
            "若免责修饰区间未覆盖该赔偿信号，按高风险「无条件赔偿」归类。"
        ),
    },
    "CLS-DISC-01": {
        "编码": "CLS-DISC-01",
        "名称": "免责修饰范围分类规则",
        "分类结论": "免责/限责修饰",
        "风险等级": "中",
        "解释": (
            "免责修饰只在其自身字符区间内限缩责任；范围被更正后以更正区间为准，"
            "且不能改写或替代其他位置已圈选的赔偿信号依据。"
        ),
    },
    "CLS-CAND-WHOLE-01": {
        "编码": "CLS-CAND-WHOLE-01",
        "名称": "整句候选归类规则",
        "分类结论": "整句候选（待人工复核）",
        "风险等级": "待定",
        "解释": "候选证据覆盖整句，与子区间命中重叠时各自保留规则来源，由复核人圈选具体信号后签字。",
    },
    "CLS-MANUAL-01": {
        "编码": "CLS-MANUAL-01",
        "名称": "人工标注信号分类规则",
        "分类结论": "人工标注信号",
        "风险等级": "待定",
        "解释": "复核/经办人员手工补充的命中，按登记的信号类型与规则来源归类。",
    },
}


def classification_ref(code: str) -> dict[str, str]:
    return deepcopy(CLASSIFICATIONS.get(code, CLASSIFICATIONS["CLS-MANUAL-01"]))


# ---------------------------------------------------------------------------
# 命中规则目录：每条命中都能回溯到独立的规则来源
# ---------------------------------------------------------------------------

RULE_CATALOG: dict[str, dict[str, Any]] = {
    "RULE-UNC-01": {
        "规则编码": "RULE-UNC-01",
        "规则名称": "「无条件」承诺关键词命中规则",
        "来源类型": "关键词规则",
        "信号类型": "无条件信号",
        "关键词": ["无条件"],
        "正则": [],
        "适用条文": ["CIVIL-577"],
        "分类规则": "CLS-UNC-01",
        "说明": "扫描条款原文中的「无条件」汉字区间，标记无前提承诺修饰。",
    },
    "RULE-COMP-01": {
        "规则编码": "RULE-COMP-01",
        "规则名称": "「赔偿」责任关键词命中规则",
        "来源类型": "关键词规则",
        "信号类型": "赔偿信号",
        "关键词": ["赔偿"],
        "正则": [],
        "适用条文": ["CIVIL-577", "CIVIL-584"],
        "分类规则": "CLS-COMP-01",
        "说明": "扫描条款原文中的「赔偿」汉字区间，定位赔偿责任信号及其赔偿原句。",
    },
    "RULE-DISC-01": {
        "规则编码": "RULE-DISC-01",
        "规则名称": "免责修饰范围识别规则",
        "来源类型": "模式规则",
        "信号类型": "免责修饰",
        "关键词": [],
        "正则": [
            r"除[^。！？；!?;\n]{0,16}?外",
            r"不可抗力",
            r"不承担[^。！？；!?;\n]{0,12}?(?:赔偿|违约)?责任",
            r"免除[^。！？；!?;\n]{0,12}?责任",
            r"免责(?:条款|约定|范围|责任)?",
        ],
        "适用条文": ["CIVIL-497", "CIVIL-506"],
        "分类规则": "CLS-DISC-01",
        "说明": "识别「除……外」「不可抗力」「不承担……责任」等免责修饰的字符范围。",
    },
    "RULE-CAND-WHOLE-01": {
        "规则编码": "RULE-CAND-WHOLE-01",
        "规则名称": "整句覆盖候选证据规则",
        "来源类型": "候选证据规则",
        "信号类型": "候选证据",
        "关键词": [],
        "正则": [],
        "适用条文": ["CIVIL-577", "CIVIL-584"],
        "分类规则": "CLS-CAND-WHOLE-01",
        "说明": "人工新增的覆盖整句候选，与模型子区间命中重叠但来源独立。",
    },
    "RULE-MANUAL-01": {
        "规则编码": "RULE-MANUAL-01",
        "规则名称": "人工补充命中规则",
        "来源类型": "人工标注",
        "信号类型": "其他信号",
        "关键词": [],
        "正则": [],
        "适用条文": ["CIVIL-577"],
        "分类规则": "CLS-MANUAL-01",
        "说明": "由经办人或复核人按指定字符区间补充的命中证据。",
    },
}

# 请求里的信号类型别名 -> 规范信号类型 / 默认规则
SIGNAL_ALIASES: dict[str, tuple[str, str]] = {
    "无条件": ("无条件信号", "RULE-UNC-01"),
    "无条件信号": ("无条件信号", "RULE-UNC-01"),
    "unconditional": ("无条件信号", "RULE-UNC-01"),
    "赔偿": ("赔偿信号", "RULE-COMP-01"),
    "赔偿信号": ("赔偿信号", "RULE-COMP-01"),
    "compensation": ("赔偿信号", "RULE-COMP-01"),
    "免责": ("免责修饰", "RULE-DISC-01"),
    "免责修饰": ("免责修饰", "RULE-DISC-01"),
    "免责修饰范围": ("免责修饰", "RULE-DISC-01"),
    "disclaimer": ("免责修饰", "RULE-DISC-01"),
    "候选": ("候选证据", "RULE-CAND-WHOLE-01"),
    "候选证据": ("候选证据", "RULE-CAND-WHOLE-01"),
    "整句候选": ("候选证据", "RULE-CAND-WHOLE-01"),
    "whole": ("候选证据", "RULE-CAND-WHOLE-01"),
    "其他": ("其他信号", "RULE-MANUAL-01"),
    "人工标注": ("其他信号", "RULE-MANUAL-01"),
    "其他信号": ("其他信号", "RULE-MANUAL-01"),
}


def resolve_signal(signal: Any) -> tuple[str, str]:
    """把请求中的信号类型归一为 (规范信号类型, 默认规则编码)。"""
    key = str(signal or "").strip()
    if key in SIGNAL_ALIASES:
        return SIGNAL_ALIASES[key]
    folded = key.casefold()
    for alias, target in SIGNAL_ALIASES.items():
        if alias.casefold() == folded:
            return target
    return key or "其他信号", "RULE-MANUAL-01"


def rule_source_text(rule: dict[str, Any]) -> str:
    return f"{rule['来源类型']}·{rule['规则编码']}·{rule['规则名称']}"


# ---------------------------------------------------------------------------
# 句子切分与赔偿原句定位
# ---------------------------------------------------------------------------

_SENTENCE_CHARS = "。！？；!?;\n"


def split_sentences(text: str) -> list[dict[str, Any]]:
    """按句末标点/换行切句，保留每句在原文中的精确起止下标。"""
    sentences: list[dict[str, Any]] = []
    start = 0
    for i, ch in enumerate(text):
        if ch in _SENTENCE_CHARS:
            end = i + 1
            sentences.append(
                {"index": len(sentences), "start": start, "end": end, "text": text[start:end]}
            )
            start = end
    if start < len(text):
        sentences.append(
            {"index": len(sentences), "start": start, "end": len(text), "text": text[start:]}
        )
    if not sentences and text:
        sentences.append({"index": 0, "start": 0, "end": len(text), "text": text})
    return sentences


def sentence_containing(sentences: list[dict[str, Any]], start: int, end: int) -> dict[str, Any] | None:
    """找到完整包含区间的句子；否则返回起点所在句。"""
    for seg in sentences:
        if seg["start"] <= start and end <= seg["end"]:
            return seg
    for seg in sentences:
        if seg["start"] <= start < seg["end"]:
            return seg
    return min(sentences, key=lambda s: min(abs(s["start"] - start), abs(s["end"] - end)), default=None)


def compensation_sentence(text: str, start: int, end: int, sentences: list[dict[str, Any]] | None = None) -> str:
    """呈现与命中相关的赔偿原句：优先命中所在且含「赔偿」的句子，否则取最近的赔偿句。"""
    sentences = sentences if sentences is not None else split_sentences(text)
    containing = sentence_containing(sentences, start, end)
    if containing and "赔偿" in containing["text"]:
        return containing["text"].strip()
    compensation_segments = [s for s in sentences if "赔偿" in s["text"]]
    if compensation_segments:
        if containing:
            nearest = min(
                compensation_segments,
                key=lambda s: min(abs(s["start"] - containing["start"]), abs(s["end"] - containing["end"])),
            )
        else:
            nearest = compensation_segments[0]
        return nearest["text"].strip()
    return containing["text"].strip() if containing else text.strip()


# ---------------------------------------------------------------------------
# 分类规则解析（无条件 + 赔偿 同句组合 -> 无条件赔偿分类）
# ---------------------------------------------------------------------------


def classification_for_span(
    text: str,
    signal_type: str,
    rule_code: str,
    start: int,
    end: int,
    sentences: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """根据命中信号及其同句伙伴，返回该信号采用的分类规则快照。"""
    sentences = sentences if sentences is not None else split_sentences(text)
    here = sentence_containing(sentences, start, end)

    def same_sentence_has(keyword: str) -> bool:
        if here is None:
            return keyword in text
        return keyword in text[here["start"]:here["end"]]

    if signal_type in ("无条件信号", "赔偿信号"):
        has_unconditional = same_sentence_has("无条件")
        has_compensation = same_sentence_has("赔偿")
        if has_unconditional and has_compensation:
            return classification_ref("CLS-UNCOND-COMP-01")
        if signal_type == "无条件信号":
            return classification_ref("CLS-UNC-01")
        return classification_ref("CLS-COMP-01")
    rule = RULE_CATALOG.get(rule_code)
    code = rule["分类规则"] if rule else "CLS-MANUAL-01"
    return classification_ref(code)


# ---------------------------------------------------------------------------
# 模型自动抽取：生成不带 id/编号的命中草稿
# ---------------------------------------------------------------------------


def _draft(
    text: str,
    rule: dict[str, Any],
    start: int,
    end: int,
    matched: str,
    *,
    candidate: bool = False,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sentences = split_sentences(text)
    segment = sentence_containing(sentences, start, end)
    draft: dict[str, Any] = {
        "信号类型": rule["信号类型"],
        "命中文字": matched,
        "起始位置": start,
        "结束位置": end,
        "字符区间": span_label(start, end),
        "规则编码": rule["规则编码"],
        "规则名称": rule["规则名称"],
        "规则来源": rule_source_text(rule),
        "来源类型": rule["来源类型"],
        "规则说明": rule["说明"],
        "是否候选": candidate,
        "适用条文": [statute_ref(code) for code in rule["适用条文"]],
        "分类规则": classification_for_span(
            text, rule["信号类型"], rule["规则编码"], start, end, sentences
        ),
        "所在句子": segment["text"] if segment else "",
        "句子起始": segment["start"] if segment else start,
        "句子结束": segment["end"] if segment else end,
        "赔偿原句": compensation_sentence(text, start, end, sentences),
        "抽取时间": now_iso(),
    }
    if extra:
        draft.update(extra)
    return draft


def extract_hit_drafts(text: str) -> list[dict[str, Any]]:
    """对条款原文跑本地规则，返回全部命中草稿（按字符起点排序、去重）。"""
    if not text:
        return []
    drafts: list[dict[str, Any]] = []
    seen: set[tuple[str, int, int]] = set()

    def add(rule_code: str, start: int, end: int, matched: str, *, candidate: bool = False) -> None:
        rule = RULE_CATALOG[rule_code]
        key = (rule_code, start, end)
        if key in seen:
            return
        seen.add(key)
        drafts.append(_draft(text, rule, start, end, matched, candidate=candidate))

    # 关键词类：无条件、赔偿（每个出现位置各成一条命中）
    for rule_code in ("RULE-UNC-01", "RULE-COMP-01"):
        rule = RULE_CATALOG[rule_code]
        for keyword in rule["关键词"]:
            cursor = 0
            while True:
                pos = text.find(keyword, cursor)
                if pos < 0:
                    break
                add(rule_code, pos, pos + len(keyword), keyword)
                cursor = pos + len(keyword)

    # 模式类：免责修饰范围
    disc = RULE_CATALOG["RULE-DISC-01"]
    for pattern in disc["正则"]:
        for match in re.finditer(pattern, text):
            start, end = match.span()
            matched = match.group(0)
            if len(matched.strip()) < 2:
                continue
            add("RULE-DISC-01", start, end, matched)

    drafts.sort(key=lambda d: (d["起始位置"], d["结束位置"], d["规则编码"]))
    return drafts


def make_manual_draft(
    text: str,
    *,
    signal_type: str,
    start: int,
    end: int,
    matched: str | None = None,
    rule_code: str | None = None,
    source_note: str | None = None,
    whole_sentence: bool = False,
) -> dict[str, Any]:
    """构造人工新增/候选命中草稿；区间必须能切回原文。"""
    ok, message, sliced = validate_span(text, start, end)
    if not ok:
        raise ValueError(message)
    if matched is None or not str(matched):
        matched = sliced
    elif matched != sliced:
        # 以原文切出的真实片段为准，避免请求里的文字与区间不一致
        matched = sliced
    normalized_signal, default_rule = resolve_signal(signal_type)
    code = rule_code or default_rule
    rule = RULE_CATALOG.get(code)
    if rule is None:
        rule = {
            "规则编码": code,
            "规则名称": source_note or "人工补充命中规则",
            "来源类型": "人工标注",
            "信号类型": normalized_signal,
            "关键词": [],
            "正则": [],
            "适用条文": ["CIVIL-577"],
            "分类规则": "CLS-MANUAL-01",
            "说明": source_note or "按指定字符区间人工补充的命中。",
        }
    draft = _draft(
        text,
        rule,
        start,
        end,
        matched,
        candidate=(normalized_signal == "候选证据" or whole_sentence),
        extra={"人工规则说明": source_note or ""},
    )
    draft["信号类型"] = normalized_signal
    if source_note and code == "RULE-MANUAL-01":
        draft["规则名称"] = source_note
        draft["规则来源"] = rule_source_text({**rule, "规则名称": source_note})
    return draft


# ---------------------------------------------------------------------------
# 序列化：存储行 -> 接口视图（同时给中文字段与英文别名，方便定位）
# ---------------------------------------------------------------------------


def serialize_hit(row: dict[str, Any], current_text: str | None = None) -> dict[str, Any]:
    """把 evidence 存储行转成证据视图对象，并附加区间有效性/重叠信息。"""
    start = as_int(row.get("起始位置"), 0) or 0
    end = as_int(row.get("结束位置"), 0) or 0
    text = current_text if current_text is not None else str(row.get("原文快照") or "")
    matched = str(row.get("命中文字") or "")
    range_valid = bool(text) and 0 <= start < end <= len(text) and text[start:end] == matched
    serialized: dict[str, Any] = dict(row)
    serialized.update(
        {
            "id": row.get("id"),
            "evidence_id": row.get("id"),
            "evidence_no": row.get("证据编号"),
            "clause_id": row.get("关联条款id"),
            "clause_no": row.get("条款编号"),
            "risk_id": row.get("关联评估id"),
            "risk_no": row.get("评估编号"),
            "review_id": row.get("关联复核id"),
            "review_no": row.get("复核编号"),
            "signal_type": row.get("信号类型"),
            "matched_text": matched,
            "start": start,
            "end": end,
            "range": [start, end],
            "char_range": row.get("字符区间") or span_label(start, end),
            "rule_code": row.get("规则编码"),
            "rule_name": row.get("规则名称"),
            "rule_source": row.get("规则来源"),
            "source_kind": row.get("来源类型"),
            "statutes": row.get("适用条文") or [],
            "classification": row.get("分类规则") or {},
            "sentence": row.get("所在句子") or "",
            "compensation_sentence": row.get("赔偿原句") or "",
            "range_valid": range_valid,
            "corrected": bool(row.get("更正记录")),
        }
    )
    return serialized


def annotate_overlaps(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """为每条命中补上与其他命中的重叠编号；重叠不影响各自来源。"""
    for hit in hits:
        overlaps = []
        for other in hits:
            if other is hit or other.get("证据编号") == hit.get("证据编号"):
                continue
            if intervals_overlap(hit["start"], hit["end"], other["start"], other["end"]):
                overlaps.append(
                    {
                        "证据编号": other.get("证据编号"),
                        "信号类型": other.get("信号类型"),
                        "规则来源": other.get("规则来源"),
                        "区间": other.get("字符区间"),
                    }
                )
        hit["overlaps"] = overlaps
    return hits


# ---------------------------------------------------------------------------
# 签字快照与可采用性核验
# ---------------------------------------------------------------------------


def build_signature_snapshot(hit: dict[str, Any], clause: dict[str, Any]) -> dict[str, Any]:
    """从「被选中的那一条命中」复制冻结快照——绝不按文字重新匹配别的出处。"""
    text = str(clause.get("条款内容") or "")
    start = int(hit["start"])
    end = int(hit["end"])
    return {
        "依据命中id": hit.get("id"),
        "依据命中编号": hit.get("证据编号"),
        "依据信号类型": hit.get("信号类型"),
        "依据命中文字": hit.get("命中文字"),
        "依据起始位置": start,
        "依据结束位置": end,
        "依据字符区间": hit.get("字符区间") or span_label(start, end),
        "原文快照": text,
        "原句快照": hit.get("赔偿原句") or hit.get("所在句子") or text[start:end],
        "所在句子快照": hit.get("所在句子") or "",
        "规则编码": hit.get("规则编码"),
        "规则来源": hit.get("规则来源"),
        "来源类型": hit.get("来源类型"),
        "适用条文": deepcopy(hit.get("适用条文") or []),
        "分类规则": deepcopy(hit.get("分类规则") or {}),
        "条款id": clause.get("id"),
        "条款编号": clause.get("条款编号"),
    }


def assess_signature(
    signature: dict[str, Any],
    current_clause: dict[str, Any] | None,
    current_hits: list[dict[str, Any]],
) -> dict[str, Any]:
    """风险评估接收结论时：用证据单定位原文与来源，判断所签解释是否仍可采用。

    核验只围绕签字时选中的那一条命中（按依据编号）；其他位置（例如另一处
    免责修饰）被更正不会改变本签字的依据与结论。
    """
    reasons: list[str] = []
    applicable = True

    basis_no = signature.get("依据命中编号") or signature.get("证据编号")
    basis_id = signature.get("依据命中id") or signature.get("证据id")
    current = next(
        (
            h
            for h in current_hits
            if str(h.get("证据编号")) == str(basis_no)
            or (basis_id is not None and h.get("id") == basis_id)
        ),
        None,
    )
    if current is None:
        applicable = False
        reasons.append(f"签字依据的命中证据 {basis_no} 已不在当前命中证据单中，无法定位其来源。")
        return {"applicable": False, "reasons": reasons, "current_hit": None}

    signed_start = int(signature.get("依据起始位置") or signature.get("起始位置") or -1)
    signed_end = int(signature.get("依据结束位置") or signature.get("结束位置") or -1)
    signed_matched = str(signature.get("依据命中文字") or signature.get("命中文字") or "")
    cur_start = int(current.get("start", -1))
    cur_end = int(current.get("end", -1))

    if (cur_start, cur_end) != (signed_start, signed_end):
        applicable = False
        reasons.append(
            f"所选信号区间已由 [{signed_start},{signed_end}) 变为 [{cur_start},{cur_end})，"
            "签字时的字符范围与当前证据单不一致，需就同一处重新核验。"
        )
    else:
        reasons.append(f"所选信号字符区间 [{cur_start},{cur_end}) 与签字时一致。")

    current_text = str((current_clause or {}).get("条款内容") or "")
    if current_text and current_text[cur_start:cur_end] != signed_matched:
        applicable = False
        reasons.append(
            f"当前原文在该区间切出的文字为「{current_text[cur_start:cur_end]}」，"
            f"与签字依据「{signed_matched}」不一致，原文已发生变化。"
        )
    elif current_text:
        reasons.append(f"切回当前原文核对，区间文字仍为「{signed_matched}」。")

    if current.get("规则编码") != signature.get("规则编码"):
        applicable = False
        reasons.append(
            f"命中规则来源已由 {signature.get('规则编码')} 变为 {current.get('规则编码')}，"
            "所签解释的规则基础发生变化。"
        )
    else:
        reasons.append(f"规则来源仍为 {current.get('规则来源')}。")

    signed_sentence = str(signature.get("原句快照") or signature.get("赔偿原句") or "")
    if signed_sentence and current_text and signed_sentence not in current_text:
        # 整句快照已不在当前草稿中：条款草稿在签字后被改写
        applicable = False
        reasons.append("签字时的赔偿原句已不能在当前条款草稿中完整找到，草稿在签字后被修改，需重新核验。")
    elif signed_sentence:
        reasons.append("签字时的赔偿原句仍可在当前条款原文中定位。")

    # 其他命中（如未选中的免责修饰）的更正不影响本结论——这里显式说明
    corrected_others = [
        h
        for h in current_hits
        if h.get("corrected") and str(h.get("证据编号")) != str(basis_no)
    ]
    if corrected_others:
        labels = [
            f"{h.get('证据编号')}（{h.get('信号类型') or h.get('signal_type') or '其他信号'}）"
            for h in corrected_others
        ]
        reasons.append(
            f"另有未选位置的命中 {'、'.join(labels)} 发生过范围更正，"
            "与本签字依据相互独立，不改变所选信号的结论。"
        )

    return {
        "applicable": applicable,
        "reasons": reasons,
        "current_hit": serialize_hit(current, current_text) if "start" not in current else current,
    }
