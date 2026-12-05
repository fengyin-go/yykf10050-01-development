"""业务路由汇总：专用证据路由先注册，通用资源路由兜底分派。

``app.main`` 会对 ROUTERS 中的每个模块执行 ``include_router(module.router)``。
顺序很重要：``/api/evidence/sheet`` 等专用两段路径所在的 evidence 模块必须
先于通用的 resource（``/api/{module}/{entry_id}``）挂载。
"""
from __future__ import annotations

from app.routers import evidence, resource

ROUTERS = [evidence, resource]
