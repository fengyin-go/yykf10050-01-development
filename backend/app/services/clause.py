"""条款抽取领域服务：字段、状态和动作来自业务配置。

登记条款时在同一个写事务内完成三件事：
1. 持久化条款草稿；
2. 调用本地分类模型生成风险评估（供风险评估模块接收结论）；
3. 按条款原文抽取命中证据，生成「命中证据单」（字符区间 + 规则来源 + 适用条文 + 赔偿原句）。
"""
from __future__ import annotations

from typing import Any

from app.model import classify
from app.services.base import BaseModuleService
from app.store import store


class ClauseService(BaseModuleService):
    MODULE = "clause"
    ENTITY = "条款"
    OPERATION_TERM = "条款确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["条款编号", "条款内容", "条款分类", "关联合同", "负责人", "附注"]
    REQUIRED_FIELDS = ["条款编号", "条款内容", "条款分类"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"条款确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field
            for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        # 延迟导入：evidence 服务依赖基类，避免服务注册表初始化期的循环导入。
        from app.services.evidence import provision_evidence_for_clause

        with store.edit_many("clause", "risk_result", "evidence") as tables:
            clauses = tables["clause"]
            risks = tables["risk_result"]
            evidences = tables["evidence"]

            clause_id = max((int(row.get("id", 0)) for row in clauses), default=0) + 1
            clause: dict[str, Any] = {"id": clause_id}
            clause.update({field: values.get(field) for field in self.LIST_FIELDS})
            clause["status"] = self.STATUS_ORDER[0]
            clause["pending"] = True
            clause["abnormal"] = False
            clauses.append(clause)

            text = str(clause.get("条款内容") or "")
            result = classify(text) if text.strip() else {"category": "未知", "confidence": 0.0}
            risk_id = max((int(row.get("id", 0)) for row in risks), default=0) + 1
            confidence = float(result.get("confidence", 0.0) or 0.0)
            risk: dict[str, Any] = {
                "id": risk_id,
                "评估编号": f"RISK-{risk_id:04d}",
                "条款编号": clause.get("条款编号", ""),
                "风险等级": result.get("category", "未知"),
                "置信度值": str(result.get("confidence", 0.0)),
                "负责人": clause.get("负责人", ""),
                "附注": "条款登记时由本地模型自动评估",
                "关联条款id": clause_id,
                "status": "草稿",
                "pending": True,
                "abnormal": bool(text.strip() and confidence < 0.5),
            }
            risks.append(risk)

            created_hits = provision_evidence_for_clause(clause, risk, evidences)
            clause["关联评估编号"] = risk["评估编号"]
            clause["命中证据数"] = len(created_hits)
            return clause, []

    def after_create(self, entry: dict[str, Any]) -> None:  # 兼容旧调用路径
        """旧骨架钩子保留；新登记流程已在 create_entry 中事务化完成联动。"""
        return None
