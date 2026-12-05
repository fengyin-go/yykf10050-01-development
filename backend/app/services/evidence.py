"""命中证据单与签字领域服务。

职责：
- 汇总条款原文、模型命中的汉字字符区间、各自规则来源、适用条文与赔偿原句；
- 接收人工新增的整句候选证据、对未选位置的范围更正；
- 对复核人圈选的具体命中签字，冻结「当时的句子 + 分类规则」快照；
- 签字编号反查、退回后就同一处重新核验；
- 风险评估接收结论时按证据单定位原文/来源并核验所签解释是否仍可采用。

所有跨模块写入都在 ``store.edit_many`` 的单个事务内完成，避免嵌套写事务。
"""
from __future__ import annotations

from typing import Any

from app.evidence_engine import (
    STATUTES,
    annotate_overlaps,
    assess_signature,
    as_int,
    build_signature_snapshot,
    make_manual_draft,
    now_iso,
    serialize_hit,
    split_sentences,
    validate_span,
)
from app.services.base import BaseModuleService
from app.store import store


# ---------------------------------------------------------------------------
# 通用查找
# ---------------------------------------------------------------------------


def find_by_key(rows: list[dict[str, Any]], key: Any, code_fields: tuple[str, ...]) -> dict[str, Any] | None:
    """按数字 id 或任一编号字段（精确、忽略大小写）查找记录。"""
    if key is None or key == "":
        return None
    text = str(key).strip()
    if text.isdigit():
        row = next((r for r in rows if int(r.get("id", -1)) == int(text)), None)
        if row is not None:
            return row
    for field in code_fields:
        row = next((r for r in rows if str(r.get(field, "") or "") == text), None)
        if row is not None:
            return row
    folded = text.casefold()
    for field in code_fields:
        row = next(
            (r for r in rows if str(r.get(field, "") or "").casefold() == folded),
            None,
        )
        if row is not None:
            return row
    return None


def parse_span(payload: dict[str, Any]) -> tuple[int | None, int | None]:
    """从请求体解析半开字符区间；0 是合法起点。"""
    rng = payload.get("range") or payload.get("字符区间")
    if isinstance(rng, (list, tuple)) and len(rng) == 2:
        return as_int(rng[0]), as_int(rng[1])
    start = None
    for key in ("start", "起始位置", "start_offset", "begin"):
        if payload.get(key) not in (None, ""):
            start = as_int(payload[key])
            break
    end = None
    for key in ("end", "结束位置", "end_offset", "finish"):
        if payload.get(key) not in (None, ""):
            end = as_int(payload[key])
            break
    return start, end


def risk_for_clause(risks: list[dict[str, Any]], clause: dict[str, Any]) -> dict[str, Any] | None:
    candidates = [
        r
        for r in risks
        if r.get("关联条款id") == clause.get("id")
        or str(r.get("条款编号", "")) == str(clause.get("条款编号", ""))
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda r: int(r.get("id", 0)))


def clause_for_risk(clauses: list[dict[str, Any]], risk: dict[str, Any]) -> dict[str, Any] | None:
    if risk.get("关联条款id") is not None:
        row = next((c for c in clauses if c.get("id") == risk.get("关联条款id")), None)
        if row is not None:
            return row
    code = str(risk.get("条款编号", "") or "")
    if code:
        row = next((c for c in clauses if str(c.get("条款编号", "")) == code), None)
        if row is not None:
            return row
    return None


def _summary(row: dict[str, Any] | None, fields: tuple[str, ...]) -> dict[str, Any] | None:
    if row is None:
        return None
    data = {"id": row.get("id")}
    for field in fields:
        data[field] = row.get(field)
    data["status"] = row.get("status")
    return data


# ---------------------------------------------------------------------------
# 证据行构造与条款登记时的自动抽取
# ---------------------------------------------------------------------------


def build_evidence_row(
    eid: int,
    draft: dict[str, Any],
    clause: dict[str, Any],
    risk: dict[str, Any] | None = None,
    review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": eid,
        "证据编号": f"EVID-{eid:04d}",
        "status": "有效",
        "pending": False,
        "abnormal": False,
        "关联条款id": clause.get("id"),
        "条款编号": clause.get("条款编号", ""),
        "关联评估id": (risk or {}).get("id"),
        "评估编号": (risk or {}).get("评估编号", ""),
        "关联复核id": (review or {}).get("id"),
        "复核编号": (review or {}).get("复核编号", ""),
        "经办人": clause.get("负责人", "") or (risk or {}).get("负责人", ""),
        "信号类型": draft.get("信号类型", ""),
        "命中文字": draft.get("命中文字", ""),
        "起始位置": draft.get("起始位置", 0),
        "结束位置": draft.get("结束位置", 0),
        "字符区间": draft.get("字符区间", ""),
        "规则编码": draft.get("规则编码", ""),
        "规则名称": draft.get("规则名称", ""),
        "规则来源": draft.get("规则来源", ""),
        "来源类型": draft.get("来源类型", ""),
        "规则说明": draft.get("规则说明", ""),
        "是否候选": bool(draft.get("是否候选")),
        "适用条文": draft.get("适用条文", []),
        "分类规则": draft.get("分类规则", {}),
        "所在句子": draft.get("所在句子", ""),
        "句子起始": draft.get("句子起始", 0),
        "句子结束": draft.get("句子结束", 0),
        "赔偿原句": draft.get("赔偿原句", ""),
        "更正记录": [],
        "签字编号": "",
        "签字状态": "未签字",
        "创建时间": draft.get("抽取时间", now_iso()),
    }


def provision_evidence_for_clause(
    clause: dict[str, Any],
    risk: dict[str, Any] | None,
    evidence_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """条款登记事务内调用：按原文自动抽取命中并追加证据行。"""
    from app.evidence_engine import extract_hit_drafts

    text = str(clause.get("条款内容") or "")
    drafts = extract_hit_drafts(text)
    next_id = max((int(e.get("id", 0)) for e in evidence_rows), default=0)
    created: list[dict[str, Any]] = []
    for offset, draft in enumerate(drafts, start=1):
        eid = next_id + offset
        row = build_evidence_row(eid, draft, clause, risk)
        evidence_rows.append(row)
        created.append(row)
    return created


# ---------------------------------------------------------------------------
# 模块服务（通用资源路由仍可列出/读取 evidence、signature）
# ---------------------------------------------------------------------------


class EvidenceService(BaseModuleService):
    MODULE = "evidence"
    ENTITY = "命中证据单"
    LIST_FIELDS = ["证据编号", "条款编号", "评估编号", "复核编号", "信号类型", "命中文字", "规则来源", "经办人"]
    REQUIRED_FIELDS = ["证据编号", "条款编号", "信号类型"]
    STATUS_ORDER = ["有效", "候选", "已更正"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS: list[str] = []


class SignatureService(BaseModuleService):
    MODULE = "signature"
    ENTITY = "签字记录"
    LIST_FIELDS = ["签字编号", "证据编号", "信号类型", "签字人", "状态"]
    REQUIRED_FIELDS = ["签字编号", "证据编号"]
    STATUS_ORDER = ["有效", "已退回"]
    ACTION_RULES = {"退回签字": "已退回", "退回": "已退回"}
    NEGATIVE_ACTIONS: list[str] = []


evidence_service = EvidenceService()
signature_service = SignatureService()


# ---------------------------------------------------------------------------
# 定位：条款 / 风险评估 / 人工复核 任意入口都能找到同一张证据单
# ---------------------------------------------------------------------------


class EvidenceDomain:
    def resolve_targets(
        self,
        *,
        clause_id: Any = None,
        clause_no: str | None = None,
        risk_id: Any = None,
        risk_no: str | None = None,
        review_id: Any = None,
        review_no: str | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
        clauses = store.rows("clause")
        risks = store.rows("risk_result")
        reviews = store.rows("review")

        clause = risk = review = None

        if review_id not in (None, "") or review_no:
            review = find_by_key(reviews, review_id if review_id not in (None, "") else review_no, ("复核编号",))
            if review is not None:
                ref = str(review.get("原评估结果", "") or "")
                if ref:
                    risk = find_by_key(risks, ref, ("评估编号",))
                if risk is not None:
                    clause = clause_for_risk(clauses, risk)

        if risk is None and (risk_id not in (None, "") or risk_no):
            risk = find_by_key(risks, risk_id if risk_id not in (None, "") else risk_no, ("评估编号",))
            if risk is not None:
                clause = clause_for_risk(clauses, risk)

        if clause is None and (clause_id not in (None, "") or clause_no):
            clause = find_by_key(clauses, clause_id if clause_id not in (None, "") else clause_no, ("条款编号",))

        if clause is None and risk is not None:
            clause = clause_for_risk(clauses, risk)

        if clause is None and not any(
            v not in (None, "") for v in (clause_id, clause_no, risk_id, risk_no, review_id, review_no)
        ):
            # 视图无定位参数时，默认展示最新登记的条款证据单
            clause = max(clauses, key=lambda r: int(r.get("id", 0)), default=None)
            if clause is not None and risk is None:
                risk = risk_for_clause(risks, clause)

        if clause is not None and risk is None:
            risk = risk_for_clause(risks, clause)

        return clause, risk, review

    def get_sheet(
        self,
        *,
        clause_id: Any = None,
        clause_no: str | None = None,
        risk_id: Any = None,
        risk_no: str | None = None,
        review_id: Any = None,
        review_no: str | None = None,
    ) -> dict[str, Any] | None:
        clause, risk, review = self.resolve_targets(
            clause_id=clause_id,
            clause_no=clause_no,
            risk_id=risk_id,
            risk_no=risk_no,
            review_id=review_id,
            review_no=review_no,
        )
        if clause is None:
            return None

        text = str(clause.get("条款内容") or "")
        evidence_rows = [
            row
            for row in store.rows("evidence")
            if row.get("关联条款id") == clause.get("id")
            or str(row.get("条款编号", "")) == str(clause.get("条款编号", ""))
        ]
        evidence_rows.sort(key=lambda r: int(r.get("id", 0)))
        hits = annotate_overlaps([serialize_hit(row, text) for row in evidence_rows])

        signature_rows = [
            s
            for s in store.rows("signature")
            if s.get("条款id") == clause.get("id")
            or str(s.get("条款编号", "")) == str(clause.get("条款编号", ""))
        ]
        signatures = [serialize_signature(s) for s in sorted(signature_rows, key=lambda s: int(s.get("id", 0)), reverse=True)]

        sources: list[dict[str, str]] = []
        seen_codes: set[str] = set()
        for hit in hits:
            code = str(hit.get("rule_code") or "")
            if code and code not in seen_codes:
                seen_codes.add(code)
                sources.append(
                    {
                        "规则编码": code,
                        "规则来源": hit.get("rule_source", ""),
                        "来源类型": hit.get("source_kind", ""),
                        "信号类型": hit.get("signal_type", ""),
                    }
                )

        return {
            "ok": True,
            "generated_at": now_iso(),
            "clause": {
                "id": clause.get("id"),
                "clause_id": clause.get("id"),
                "条款编号": clause.get("条款编号"),
                "clause_no": clause.get("条款编号"),
                "条款内容": text,
                "original_text": text,
                "条款分类": clause.get("条款分类"),
                "负责人": clause.get("负责人"),
                "经办人": clause.get("负责人"),
                "status": clause.get("status"),
            },
            "original_text": text,
            "text_length": len(text),
            "sentences": split_sentences(text),
            "hits": hits,
            "total": len(hits),
            "sources": sources,
            "statutes": list(STATUTES.values()),
            "risk": _summary(risk, ("评估编号", "条款编号", "风险等级", "置信度值", "负责人")),
            "review": _summary(review, ("复核编号", "原评估结果", "复核意见", "最终结论", "负责人")),
            "signatures": signatures,
        }

    # ------------------------------------------------------------------
    # 新增候选/人工命中
    # ------------------------------------------------------------------

    def add_hit(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        locator = self._locator_from_payload(payload)
        clause, risk, review = self.resolve_targets(**locator)
        if clause is None:
            return None, "未找到关联条款：请提供条款编号（或先登记含「无条件赔偿」的条款）"

        text = str(clause.get("条款内容") or "")
        whole = bool(payload.get("whole_sentence") or payload.get("覆盖整句") or payload.get("whole"))
        if whole or str(payload.get("scope") or "") == "whole":
            start, end = 0, len(text)
        else:
            start, end = parse_span(payload)
        if start is None or end is None:
            return None, "缺少字符区间：请提供 start/end（或 起始位置/结束位置），整句候选可传 whole_sentence=true"

        signal = payload.get("signal_type") or payload.get("信号类型") or "候选证据"
        matched = payload.get("matched_text") or payload.get("命中文字")
        rule_code = payload.get("rule_code") or payload.get("规则编码")
        note = payload.get("source_note") or payload.get("规则说明") or payload.get("note")
        try:
            draft = make_manual_draft(
                text,
                signal_type=str(signal),
                start=int(start),
                end=int(end),
                matched=str(matched) if matched is not None else None,
                rule_code=str(rule_code) if rule_code else None,
                source_note=str(note) if note else None,
                whole_sentence=whole,
            )
        except ValueError as exc:
            return None, str(exc)

        with store.edit("evidence"):
            rows = store.rows("evidence")
            eid = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            row = build_evidence_row(eid, draft, clause, risk, review)
            rows.append(row)
            hit = serialize_hit(row, text)
        return hit, f"候选证据 {row['证据编号']} 已加入命中证据单（{row['字符区间']}，来源：{row['规则来源']}）"

    @staticmethod
    def _locator_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
        def pick(*keys: str) -> Any:
            for key in keys:
                if key in payload and payload[key] not in (None, ""):
                    return payload[key]
            return None

        return {
            "clause_id": pick("clause_id", "条款id", "关联条款id"),
            "clause_no": pick("clause_no", "条款编号"),
            "risk_id": pick("risk_id", "评估id", "关联评估id"),
            "risk_no": pick("risk_no", "评估编号"),
            "review_id": pick("review_id", "复核id", "关联复核id"),
            "review_no": pick("review_no", "复核编号"),
        }

    # ------------------------------------------------------------------
    # 更正命中范围（只影响被指定的那一条）
    # ------------------------------------------------------------------

    def correct_hit(self, hit_key: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        with store.edit("evidence"):
            rows = store.rows("evidence")
            row = find_by_key(rows, hit_key, ("证据编号",))
            if row is None:
                return None, f"命中证据 {hit_key} 不存在，无法更正范围"

            clause = self._clause_for_row(row)
            text = str((clause or {}).get("条款内容") or row.get("原文快照") or "")
            start, end = parse_span(payload)
            if start is None or end is None:
                return None, "请提供更正后的起始位置与结束位置（start/end）"
            ok, message, matched = validate_span(text, int(start), int(end))
            if not ok:
                return None, message

            old_start = int(row.get("起始位置", 0))
            old_end = int(row.get("结束位置", 0))
            old_matched = str(row.get("命中文字", ""))
            record = {
                "时间": now_iso(),
                "操作人": payload.get("actor") or payload.get("操作人") or "经办人",
                "原因": payload.get("reason") or payload.get("更正原因") or "",
                "更正前": {"起始位置": old_start, "结束位置": old_end, "命中文字": old_matched},
                "更正后": {"起始位置": int(start), "结束位置": int(end), "命中文字": matched},
            }
            history = list(row.get("更正记录") or [])
            history.append(record)
            row["更正记录"] = history
            row["起始位置"] = int(start)
            row["结束位置"] = int(end)
            row["命中文字"] = matched
            row["字符区间"] = f"[{int(start)},{int(end)})"
            row["状态"] = "已更正"
            row["corrected_at"] = record["时间"]

            # 同步句子定位与分类口径（规则来源保持不变）
            from app.evidence_engine import classification_for_span, sentence_containing, split_sentences

            sentences = split_sentences(text)
            segment = sentence_containing(sentences, int(start), int(end))
            if segment:
                row["所在句子"] = segment["text"]
                row["句子起始"] = segment["start"]
                row["句子结束"] = segment["end"]
                row["赔偿原句"] = (
                    segment["text"].strip()
                    if "赔偿" in segment["text"]
                    else row.get("赔偿原句", "")
                )
            row["分类规则"] = classification_for_span(
                text,
                str(row.get("信号类型", "")),
                str(row.get("规则编码", "")),
                int(start),
                int(end),
                sentences,
            )
            hit = serialize_hit(row, text)
        return hit, f"命中 {row['证据编号']} 的范围已更正为 {row['字符区间']}（{old_matched} → {matched}）"

    def _clause_for_row(self, row: dict[str, Any]) -> dict[str, Any] | None:
        clauses = store.rows("clause")
        if row.get("关联条款id") is not None:
            clause = next((c for c in clauses if c.get("id") == row.get("关联条款id")), None)
            if clause is not None:
                return clause
        code = str(row.get("条款编号", "") or "")
        if code:
            return next((c for c in clauses if str(c.get("条款编号", "")) == code), None)
        return None

    # ------------------------------------------------------------------
    # 签字：仅以被选中的那一条命中为依据，冻结快照；重复有效签字幂等
    # ------------------------------------------------------------------

    def sign(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str, bool]:
        hit_key = (
            payload.get("evidence_id")
            or payload.get("证据id")
            or payload.get("命中id")
            or payload.get("evidence_no")
            or payload.get("证据编号")
            or payload.get("hit_id")
        )
        if hit_key in (None, ""):
            return None, "签字必须指定被圈选的命中证据（evidence_id 或 证据编号）", False

        review_key = payload.get("review_id") or payload.get("复核id") or payload.get("review_no") or payload.get("复核编号")
        risk_key = payload.get("risk_id") or payload.get("评估id") or payload.get("risk_no") or payload.get("评估编号")
        signer = str(payload.get("signer") or payload.get("签字人") or "复核人")
        opinion = str(payload.get("opinion") or payload.get("签字意见") or payload.get("意见") or "同意按所选命中信号的分类规则出具复核结论")

        with store.edit_many("signature", "evidence", "review", "risk_result") as tables:
            sig_rows = tables["signature"]
            ev_rows = tables["evidence"]
            review_rows = tables["review"]
            risk_rows = tables["risk_result"]

            hit = find_by_key(ev_rows, hit_key, ("证据编号",))
            if hit is None:
                return None, f"选中的命中证据 {hit_key} 不存在，不能作为签字依据", False

            review = find_by_key(review_rows, review_key, ("复核编号",)) if review_key not in (None, "") else None
            risk = find_by_key(risk_rows, risk_key, ("评估编号",)) if risk_key not in (None, "") else None
            if risk is None:
                risk = next((r for r in risk_rows if r.get("id") == hit.get("关联评估id")), None)

            review_scope = review.get("id") if review else 0
            # 幂等口径：同一条被圈选的命中只允许存在一条「有效」签字。
            # 重复提交（无论第二次是否携带复核上下文、是否来自刷新后的视图）
            # 都回放原签字，只生效一次；签字被退回（状态=已退回）后可就同一处再签。
            existing = next(
                (
                    s
                    for s in sig_rows
                    if s.get("证据id") == hit.get("id") and s.get("状态") == "有效"
                ),
                None,
            )
            if existing is not None:
                return (
                    serialize_signature(existing),
                    f"该证据已有有效签字 {existing.get('签字编号')}，重复提交只生效一次",
                    True,
                )

            clause = self._clause_for_row(hit)
            if clause is None:
                clause = {"id": hit.get("关联条款id"), "条款编号": hit.get("条款编号"), "条款内容": hit.get("原文快照", "")}
            text = str(clause.get("条款内容") or "")
            view_hit = serialize_hit(hit, text)
            snapshot = build_signature_snapshot(view_hit, clause)

            sid = max((int(s.get("id", 0)) for s in sig_rows), default=0) + 1
            sign_no = f"SIGN-{sid:04d}"
            ts = now_iso()
            signature = {
                "id": sid,
                "签字编号": sign_no,
                "状态": "有效",
                "证据id": hit.get("id"),
                "证据编号": hit.get("证据编号"),
                "信号类型": hit.get("信号类型"),
                "命中文字": hit.get("命中文字"),
                "起始位置": hit.get("起始位置"),
                "结束位置": hit.get("结束位置"),
                "字符区间": hit.get("字符区间"),
                "规则编码": hit.get("规则编码"),
                "规则来源": hit.get("规则来源"),
                "来源类型": hit.get("来源类型"),
                "适用条文": snapshot["适用条文"],
                "分类规则": snapshot["分类规则"],
                "原文快照": snapshot["原文快照"],
                "原句快照": snapshot["原句快照"],
                "所在句子快照": snapshot["所在句子快照"],
                "条款id": clause.get("id"),
                "条款编号": clause.get("条款编号"),
                "评估id": (risk or {}).get("id") or hit.get("关联评估id"),
                "评估编号": (risk or {}).get("评估编号") or hit.get("评估编号", ""),
                "复核id": (review or {}).get("id"),
                "复核编号": (review or {}).get("复核编号") or hit.get("复核编号", ""),
                "签字人": signer,
                "签字意见": opinion,
                "签字时间": ts,
                "退回记录": [],
                "核验记录": [],
                "接收记录": [],
                "幂等范围": f"evidence:{hit.get('id')}:review:{review_scope}",
                "依据快照": snapshot,
            }
            sig_rows.append(signature)

            # 证据单上回写最新签字编号（仅标记被选中的这一条）
            hit["签字编号"] = sign_no
            hit["签字状态"] = "已签字"

            # 复核结论绑定到原来所选信号采用的分类规则；不改写复核意见原文
            if review is not None:
                classification = signature["分类规则"] or {}
                conclusion = (
                    f"{classification.get('分类结论', hit.get('信号类型', ''))}"
                    f"（依据 {hit.get('证据编号')} {hit.get('信号类型')}「{hit.get('命中文字')}」"
                    f"{hit.get('字符区间')}，签字 {sign_no}）"
                )
                review["签字编号"] = sign_no
                review["选中证据编号"] = hit.get("证据编号")
                review["签字状态"] = "已签字"
                if not str(review.get("最终结论", "") or "").strip():
                    review["最终结论"] = conclusion
                else:
                    review["最近签字结论"] = conclusion

            return serialize_signature(signature), f"签字完成，签字编号 {sign_no}（依据 {hit.get('证据编号')}）", False

    # ------------------------------------------------------------------
    # 签字查询与退回/重新核验
    # ------------------------------------------------------------------

    def list_signatures(self, filters: dict[str, str] | None = None) -> list[dict[str, Any]]:
        rows = list(store.rows("signature"))
        filters = filters or {}
        for field, key in (
            ("签字编号", "签字编号"),
            ("证据编号", "证据编号"),
            ("复核编号", "复核编号"),
            ("状态", "status"),
        ):
            expected = filters.get(key) or filters.get(field)
            if expected:
                rows = [r for r in rows if str(r.get(field, "")).casefold() == str(expected).strip().casefold()]
        rows.sort(key=lambda r: int(r.get("id", 0)), reverse=True)
        return [serialize_signature(r) for r in rows]

    def get_signature(self, key: str) -> dict[str, Any] | None:
        row = find_by_key(store.rows("signature"), key, ("签字编号",))
        return serialize_signature(row) if row else None

    def signature_action(self, key: str, action: str, reason: str | None = None, actor: str | None = None) -> tuple[dict[str, Any] | None, str]:
        action = (action or "").strip()
        return_actions = {"退回", "退回签字", "return", "reject", "rejected"}
        verify_actions = {"重新核验", "重新提交", "核验", "复核通过", "reverify", "verify", "approve"}
        with store.edit("signature"):
            row = find_by_key(store.rows("signature"), key, ("签字编号",))
            if row is None:
                return None, f"签字记录 {key} 不存在"
            ts = now_iso()
            operator = actor or "复核人"
            if action in return_actions:
                row["状态"] = "已退回"
                row.setdefault("退回记录", []).append(
                    {"时间": ts, "操作人": operator, "原因": reason or "", "动作": action}
                )
                message = f"签字 {row.get('签字编号')} 已退回，可就同一处命中继续核验"
            elif action in verify_actions:
                row["状态"] = "有效"
                row.setdefault("核验记录", []).append(
                    {"时间": ts, "操作人": operator, "原因": reason or "", "动作": action}
                )
                message = f"签字 {row.get('签字编号')} 已重新核验通过"
            else:
                return None, f"不支持的签字动作「{action}」（支持：退回 / 重新核验）"
            return serialize_signature(row), message

    # ------------------------------------------------------------------
    # 风险评估接收结论
    # ------------------------------------------------------------------

    def receive_conclusion(self, risk_key: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        sign_key = (
            payload.get("sign_no")
            or payload.get("签字编号")
            or payload.get("signature_no")
            or payload.get("signature_id")
            or payload.get("签字id")
        )
        with store.edit_many("risk_result", "signature") as tables:
            risk_rows = tables["risk_result"]
            sig_rows = tables["signature"]
            risk = find_by_key(risk_rows, risk_key, ("评估编号",))
            if risk is None:
                return None, f"风险评估 {risk_key} 不存在"

            signature = None
            if sign_key not in (None, ""):
                signature = find_by_key(sig_rows, sign_key, ("签字编号",))
            if signature is None:
                # 未显式给签字编号时，取该评估关联条款下最新的有效签字
                linked = [
                    s
                    for s in sig_rows
                    if s.get("评估id") == risk.get("id")
                    or str(s.get("评估编号", "")) == str(risk.get("评估编号", ""))
                    or (
                        risk.get("关联条款id") is not None
                        and s.get("条款id") == risk.get("关联条款id")
                    )
                ]
                signature = max(linked, key=lambda s: int(s.get("id", 0)), default=None)
            if signature is None:
                return None, "没有可接收的签字结论：请先对命中证据签字并提供签字编号"

            clause = self._clause_for_row(signature)
            text = str((clause or {}).get("条款内容") or "")
            evidence_rows = [
                row
                for row in store.rows("evidence")
                if row.get("关联条款id") == (clause or {}).get("id")
                or str(row.get("条款编号", "")) == str((clause or {}).get("条款编号", ""))
            ]
            current_hits = [serialize_hit(row, text) for row in evidence_rows]
            assessment = assess_signature(signature, clause, current_hits)

            receipts = list(risk.get("接收记录") or [])
            replayed = any(r.get("签字编号") == signature.get("签字编号") for r in receipts)
            receipt = {
                "接收时间": now_iso(),
                "签字编号": signature.get("签字编号"),
                "签字id": signature.get("id"),
                "是否仍可采用": assessment["applicable"],
                "核验原因": assessment["reasons"],
                "定位": {
                    "经办人原文": text,
                    "条款编号": (clause or {}).get("条款编号"),
                    "字符区间": signature.get("字符区间"),
                    "命中文字": signature.get("命中文字"),
                    "命中来源": signature.get("规则来源"),
                    "分类规则": signature.get("分类规则"),
                },
                "重放": replayed,
            }
            if not replayed:
                receipts.append(receipt)
                risk["接收记录"] = receipts
                risk["已接收签字编号"] = signature.get("签字编号")
            risk["最近接收核验"] = {"是否仍可采用": assessment["applicable"], "时间": receipt["接收时间"]}

            signature.setdefault("接收记录", []).append(
                {
                    "时间": receipt["接收时间"],
                    "风险评估编号": risk.get("评估编号"),
                    "风险评估id": risk.get("id"),
                    "是否仍可采用": assessment["applicable"],
                    "重放": replayed,
                }
            )

            result = {
                "ok": True,
                "replayed": replayed,
                "message": (
                    f"风险评估 {risk.get('评估编号')} 已接收签字 {signature.get('签字编号')}："
                    + ("所签解释仍可采用" if assessment["applicable"] else "所签解释需重新核验")
                ),
                "risk": _summary(risk, ("评估编号", "条款编号", "风险等级", "负责人")),
                "receipt": receipt,
                "assessment": assessment,
                "signature": serialize_signature(signature),
            }
            return result, result["message"]

    def risk_conclusion(self, risk_key: str) -> dict[str, Any] | None:
        risk = find_by_key(store.rows("risk_result"), risk_key, ("评估编号",))
        if risk is None:
            return None
        receipts = risk.get("接收记录") or []
        latest = receipts[-1] if receipts else None
        result: dict[str, Any] = {
            "ok": True,
            "risk": _summary(risk, ("评估编号", "条款编号", "风险等级", "负责人")),
            "received": latest is not None,
            "receipt": latest,
        }
        if latest and latest.get("签字编号"):
            signature = self.get_signature(str(latest["签字编号"]))
            if signature:
                clause = self._clause_for_row(signature)
                text = str((clause or {}).get("条款内容") or "")
                evidence_rows = [
                    row
                    for row in store.rows("evidence")
                    if row.get("关联条款id") == (clause or {}).get("id")
                    or str(row.get("条款编号", "")) == str((clause or {}).get("条款编号", ""))
                ]
                assessment = assess_signature(signature, clause, [serialize_hit(r, text) for r in evidence_rows])
                result["assessment"] = assessment
                result["signature"] = signature
        return result


# ---------------------------------------------------------------------------
# 签字序列化（中文存储字段 + 英文别名）
# ---------------------------------------------------------------------------


def serialize_signature(row: dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    classification = row.get("分类规则") or {}
    data.update(
        {
            "id": row.get("id"),
            "sign_id": row.get("id"),
            "sign_no": row.get("签字编号"),
            "signature_no": row.get("签字编号"),
            "status": row.get("状态"),
            "evidence_id": row.get("证据id"),
            "evidence_no": row.get("证据编号"),
            "signal_type": row.get("信号类型"),
            "matched_text": row.get("命中文字"),
            "start": as_int(row.get("起始位置"), 0),
            "end": as_int(row.get("结束位置"), 0),
            "char_range": row.get("字符区间"),
            "rule_code": row.get("规则编码"),
            "rule_source": row.get("规则来源"),
            "source_kind": row.get("来源类型"),
            "classification": classification,
            "statutes": row.get("适用条文") or [],
            "original_text": row.get("原文快照", ""),
            "sentence": row.get("原句快照", ""),
            "compensation_sentence": row.get("原句快照", ""),
            "clause_id": row.get("条款id"),
            "clause_no": row.get("条款编号"),
            "risk_id": row.get("评估id"),
            "risk_no": row.get("评估编号"),
            "review_id": row.get("复核id"),
            "review_no": row.get("复核编号"),
            "signer": row.get("签字人"),
            "opinion": row.get("签字意见"),
            "signed_at": row.get("签字时间"),
            "basis": row.get("依据快照") or {
                "依据命中编号": row.get("证据编号"),
                "依据命中id": row.get("证据id"),
                "规则来源": row.get("规则来源"),
                "分类规则": classification,
            },
        }
    )
    return data


evidence_domain = EvidenceDomain()
