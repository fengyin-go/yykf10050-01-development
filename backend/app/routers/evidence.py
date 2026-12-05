"""命中证据单 / 原文证据视图 / 签字 / 风险接收结论接口。

路由全部以显式完整路径注册，并在 ``app.routers`` 中先于通用资源路由挂载，
因此 ``/api/evidence/sheet`` 这类两段路径不会被 ``/{module}/{entry_id}`` 抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from app.services.evidence import evidence_domain

router = APIRouter(tags=["命中证据单"])


def _error(message: str, status_code: int = 200) -> JSONResponse:
    """业务校验失败沿用工作台约定：HTTP 200 + ok=false，便于前端统一提示。"""
    return JSONResponse(status_code=status_code, content={"ok": False, "message": message})


# ---------------------------------------------------------------------------
# 原文证据视图
# ---------------------------------------------------------------------------


@router.get("/api/evidence/sheet")
def evidence_sheet(
    clause_id: str | None = Query(default=None),
    clause_no: str | None = Query(default=None),
    risk_id: str | None = Query(default=None),
    risk_no: str | None = Query(default=None),
    review_id: str | None = Query(default=None),
    review_no: str | None = Query(default=None),
) -> dict[str, Any]:
    sheet = evidence_domain.get_sheet(
        clause_id=clause_id,
        clause_no=clause_no,
        risk_id=risk_id,
        risk_no=risk_no,
        review_id=review_id,
        review_no=review_no,
    )
    if sheet is None:
        raise HTTPException(status_code=404, detail="未找到证据单对应的条款，请先登记条款")
    return sheet


@router.get("/api/evidence/hits")
def list_hits(
    clause_id: str | None = Query(default=None),
    clause_no: str | None = Query(default=None),
    risk_id: str | None = Query(default=None),
    review_id: str | None = Query(default=None),
) -> dict[str, Any]:
    sheet = evidence_domain.get_sheet(
        clause_id=clause_id, clause_no=clause_no, risk_id=risk_id, review_id=review_id
    )
    if sheet is None:
        raise HTTPException(status_code=404, detail="未找到对应的条款证据")
    return {"ok": True, "items": sheet["hits"], "total": sheet["total"]}


@router.post("/api/evidence/hits")
def add_hit(payload: dict[str, Any]) -> dict[str, Any]:
    hit, message = evidence_domain.add_hit(payload or {})
    if hit is None:
        return _error(message)
    return {"ok": True, "message": message, "hit": hit, "entry": hit}


@router.post("/api/evidence/hits/{hit_key}/correct")
def correct_hit(hit_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    hit, message = evidence_domain.correct_hit(hit_key, payload or {})
    if hit is None:
        return _error(message)
    return {"ok": True, "message": message, "hit": hit, "entry": hit}


# ---------------------------------------------------------------------------
# 签字
# ---------------------------------------------------------------------------


@router.post("/api/evidence/sign")
def sign_evidence(payload: dict[str, Any]) -> dict[str, Any]:
    signature, message, replayed = evidence_domain.sign(payload or {})
    if signature is None:
        return _error(message)
    return {
        "ok": True,
        "message": message,
        "replayed": replayed,
        "signature": signature,
        "entry": signature,
        "签字编号": signature.get("sign_no"),
    }


@router.get("/api/evidence/signatures")
def list_signatures(
    签字编号: str | None = Query(default=None),
    证据编号: str | None = Query(default=None),
    复核编号: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    items = evidence_domain.list_signatures(
        {"签字编号": 签字编号 or "", "证据编号": 证据编号 or "", "复核编号": 复核编号 or "", "status": status or ""}
    )
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/api/evidence/signatures/{sign_key}")
def get_signature(sign_key: str) -> dict[str, Any]:
    signature = evidence_domain.get_signature(sign_key)
    if signature is None:
        raise HTTPException(status_code=404, detail=f"签字记录 {sign_key} 不存在")
    return {"ok": True, "signature": signature, "entry": signature}


@router.post("/api/evidence/signatures/{sign_key}/actions")
def signature_action(sign_key: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    action = str(body.get("action") or body.get("动作") or "")
    signature, message = evidence_domain.signature_action(
        sign_key,
        action,
        reason=body.get("reason") or body.get("原因") or body.get("remark"),
        actor=body.get("actor") or body.get("操作人"),
    )
    if signature is None:
        return _error(message)
    return {"ok": True, "message": message, "signature": signature, "entry": signature}


# ---------------------------------------------------------------------------
# 兼容别名：/api/signatures...
# ---------------------------------------------------------------------------


@router.post("/api/signatures")
def sign_evidence_alias(payload: dict[str, Any]) -> dict[str, Any]:
    return sign_evidence(payload)


@router.get("/api/signatures")
def list_signatures_alias(
    签字编号: str | None = Query(default=None),
    证据编号: str | None = Query(default=None),
    复核编号: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return list_signatures(签字编号, 证据编号, 复核编号, status)


@router.get("/api/signatures/{sign_key}")
def get_signature_alias(sign_key: str) -> dict[str, Any]:
    return get_signature(sign_key)


@router.post("/api/signatures/{sign_key}/actions")
def signature_action_alias(sign_key: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return signature_action(sign_key, payload)


# ---------------------------------------------------------------------------
# 风险评估接收结论
# ---------------------------------------------------------------------------


@router.post("/api/risk_result/{risk_key}/receive")
def receive_risk_conclusion(risk_key: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    result, message = evidence_domain.receive_conclusion(risk_key, payload or {})
    if result is None:
        return _error(message)
    return result


@router.get("/api/risk_result/{risk_key}/conclusion")
def risk_conclusion(risk_key: str) -> dict[str, Any]:
    result = evidence_domain.risk_conclusion(risk_key)
    if result is None:
        raise HTTPException(status_code=404, detail=f"风险评估 {risk_key} 不存在")
    return result
