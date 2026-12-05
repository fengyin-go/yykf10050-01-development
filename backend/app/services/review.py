"""人工复核领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

复核结论的签字依据来自「命中证据单」中被圈选的具体命中（见
``app.services.evidence``）。已完成的有效复核重复提交只生效一次：
重复执行「复核确认」时原样返回当前记录，不再触发状态流转或副作用。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.store import store


class ReviewService(BaseModuleService):
    MODULE = "review"
    ENTITY = "人工复核"
    OPERATION_TERM = "复核确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["复核编号", "原评估结果", "复核意见", "最终结论", "负责人", "附注"]
    REQUIRED_FIELDS = ["复核编号", "原评估结果", "复核意见"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"复核确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        # 幂等：已完成的有效复核再次提交，只返回原记录与提示，不重复生效。
        if action == "复核确认" and entry.get("status") == "已确认":
            code = entry.get("复核编号") or entry.get("id")
            sign_no = entry.get("签字编号")
            suffix = f"，签字 {sign_no} 仍可按编号查验" if sign_no else ""
            return entry, f"{self.ENTITY} {code} 已完成有效复核{suffix}；重复提交只生效一次"
        return super()._run_action(entry_id, action)
