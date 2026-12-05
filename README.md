# 合同审查台

本地NLP模型根据合同条款段落判断风险级别与缺失条款，展示判断依据并将模糊条款交给人工复核。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 合同登记 | `contract` | 合同 | 合同编号、合同名称、签约主体 |
| 条款抽取 | `clause` | 条款 | 条款编号、条款内容、条款分类 |
| 风险模型 | `risk_model` | 风险模型 | 模型版本、训练样本、准确率值 |
| 风险评估 | `risk_result` | 风险评估 | 评估编号、条款编号、风险等级 |
| 人工复核 | `review` | 人工复核 | 复核编号、原评估结果、复核意见 |
| 条款模板 | `template` | 条款模板 | 模板名称、条款分类、标准表述 |
| 缺失条款 | `gap` | 缺失条款 | 合同编号、缺失类型、影响程度 |
| 签约主体 | `party` | 签约主体 | 主体名称、信用等级、历史纠纷 |
| 期限管理 | `deadline` | 期限 | 期限编号、起算日期、截止日期 |
| 修订记录 | `amendment` | 修订记录 | 修订编号、修订内容、修订原因 |
| 关键词库 | `keyword` | 关键词 | 关键词、风险权重、匹配模式 |
| 训练样本 | `train_data` | 训练样本 | 样本编号、条款原文、标注结果 |
| 版本比对 | `compare` | 版本比对 | 比对编号、源版本号、目标版本 |
| 法规库 | `statute` | 法规 | 法规编号、法规名称、发布单位 |
| 纠错反馈 | `feedback` | 纠错 | 纠错编号、原预测项、正确结果 |
| 义务矩阵 | `obligation` | 义务矩阵 | 义务编号、责任主体、义务内容 |
| 违约金条款 | `penalty` | 违约金 | 条款编号、触发条件、计算方式 |
| 历史合同 | `history` | 历史合同 | 合同编号、合同摘要、履行状态 |
| 批量审核 | `batch` | 批量审核 | 批次编号、合同数量、审核进度 |
| 审核报告 | `report` | 审核报告 | 报告编号、合同编号、风险汇总 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 命中证据单与签字闭环

人工复核以「命中证据单」为结论依据。登记含关键词（如「无条件赔偿」）的条款时，
`ClauseService` 在同一事务内生成风险评估，并由 `app/evidence_engine.py` 按字符区间
抽取命中证据（无条件 / 赔偿 / 免责修饰等），每条命中独立携带：

- `start` / `end`（或 `起始位置` / `结束位置`）：条款原文的 Unicode 字符半开区间，
  满足 `原文[start:end] == 命中文字`，可直接切回原文核对；
- `rule_code` / `rule_source`：该命中自己的规则来源（关键词规则、模式规则、候选规则），
  重叠命中不合并，各自可查；
- `适用条文`：规则引用的法规条文（民法典相关条款）；
- `赔偿原句`：命中所在的赔偿相关原句；
- `分类规则`：该信号采用的归类口径（如「无条件赔偿」组合信号分类 `CLS-UNCOND-COMP-01`）。

前端新增独立视图 `/evidence`（导航「命中证据」），支持原文区间高亮、展开证据、
圈选信号、新增覆盖整句的候选证据、更正任意命中范围、对选中证据签字、按签字编号
反查冻结片段、退回/重新核验，以及风险评估接收结论并核验可采用性。
条款 / 风险评估 / 人工复核列表行内的「命中证据单」按钮可带上下文深链进入。

专用接口（均在 `app/routers/evidence.py`，先于通用资源路由注册）：

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/evidence/sheet?clause_id=&clause_no=&risk_id=&risk_no=&review_id=&review_no=` | 原文证据视图：原文、句子、命中（区间/来源/条文/原句/分类/重叠）、签字记录 |
| `POST /api/evidence/hits` | 新增候选/人工命中；`whole_sentence=true` 或 `start/end` 指定区间 |
| `POST /api/evidence/hits/{证据编号或id}/correct` | 更正某条命中的字符范围并留痕，不影响其他命中 |
| `POST /api/evidence/sign` | 对指定 `evidence_id`/`证据编号` 签字；冻结原句、区间、规则与分类快照；同一命中已有有效签字时重复提交只回放一次 |
| `GET /api/evidence/signatures/{签字编号或id}` | 按签字编号查到原来的句子与该信号采用的分类规则（`/api/signatures/...` 为别名） |
| `POST /api/evidence/signatures/{编号}/actions` | `退回` / `重新核验`；退回后可就同一处再次签字 |
| `POST /api/risk_result/{评估编号或id}/receive` | 风险评估接收签字结论：按证据单定位原文与命中来源，核验所签解释是否仍可采用（他处更正不影响所选依据；草稿在签字后修改则提示重新核验） |
| `GET /api/risk_result/{评估编号或id}/conclusion` | 回查最近一次接收核验结果 |
| `PATCH /api/{module}/{id}` 或 `POST /api/{module}/{id}/update` | 更新记录字段（如签字后修改条款草稿）；签字快照不受影响 |

关键不变量：签字依据只来自请求指定的那一条命中，服务端不会按文字重新匹配其他出处；
签字记录保存签字时点的原文与原句快照，之后条款草稿或其他命中范围的更正都不会改写它。
验收场景测试见 `backend/tests/test_evidence_flow.py`。

