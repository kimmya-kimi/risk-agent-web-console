# 交易风控台

交易风控台是一套面向电力交易场景的风险量化智能体，支持分时点价差方向判断、风险等级识别、策略回测、边界条件解释和自然语言问答，辅助交易员提前识别风险、优化申报决策。

完整展示名称可写为：交易风控台：电力交易风险量化智能体。页面只负责产品化展示、查询入口、诊断展示、规则探索结果展示，不在前端实现风险计算、样本筛选、回测评分等核心业务逻辑。

## 技术栈

- Next.js App Router
- React
- TypeScript
- TailwindCSS
- Recharts

## 启动

```bash
npm install
npm run dev
```

默认访问：

```text
http://localhost:3000
```

## 配置真实接口

在项目根目录创建 `.env.local`：

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_USE_MOCK=false
```

当 `NEXT_PUBLIC_USE_MOCK=false` 时，页面会调用 FastAPI 后端接口。如果接口不可用，页面会自动 fallback 到 mock 数据，并在顶部提示：

```text
当前接口不可用，已切换为 mock 数据
```

## 切回 Mock

```env
NEXT_PUBLIC_USE_MOCK=true
```

切换环境变量后需要重启前端开发服务器。

## 代码结构

```text
app/
  layout.tsx
  page.tsx
  globals.css
components/
  Header.tsx
  QueryPanel.tsx
  RiskOverviewTable.tsx
  ProbabilityChart.tsx
  TimepointDetailCard.tsx
  DiagnosticsPanel.tsx
  HarnessComparison.tsx
  BacktestAcceptance.tsx
  AgentTimeline.tsx
  ConsoleShell.tsx
mock/
  riskDaily.ts
  harnessResults.ts
  backtestSummary.ts
  agentLogs.ts
services/
  riskDataService.ts
  riskApi.ts
lib/
  api.ts
types/
  index.ts
```

## 当前能力

- 默认展示宁夏当前日期全日 24 点风险概率。
- 顶部支持省份、日期、时点、规则版本、模式选择。
- `查看推荐时点` 使用 mock API 模拟刷新风险结果。
- 点击 24 点总览表格行会同步更新单时点详情和样本筛选诊断。
- `运行自动探索` 模拟 1 秒 Harness 执行过程，并更新日志与推荐规则。
- `解释风险原因` 会滚动并高亮诊断区。
- `生成风险报告` 当前只模拟状态与日志，后续可接 report 生成接口。

## Mock 到真实 API 的替换方式

真实 HTTP client 位于 `lib/api.ts`，数据服务层位于 `services/riskDataService.ts`：

- `queryRisk(params)` 对应 `POST /api/risk/query`
- `diagnoseRisk()` 对应 `POST /api/risk/diagnose`
- `runHarness()` 对应 `POST /api/harness/run` 和 `GET /api/harness/result/{task_id}`
- `getBacktestSummary()` 对应 `GET /api/backtest/summary`
- `getAgentLogs()` 对应 `GET /api/agent/logs`

前端组件不直接访问 mock 或 `fetch`。所有数据读取都走 `services/riskDataService.ts`，由它根据 `NEXT_PUBLIC_USE_MOCK` 判断使用 mock 还是 API，并在 API 失败时自动 fallback 到 mock。

## 后端接口清单

FastAPI 后端需要提供：

```text
POST /api/risk/query
POST /api/risk/diagnose
POST /api/harness/run
GET /api/backtest/summary
GET /api/agent/logs
```

请求和响应字段定义见 `types/index.ts`：

- `RiskQueryRequest`
- `RiskQueryResponse`
- `RiskDiagnoseRequest`
- `RiskDiagnoseResponse`
- `HarnessRunRequest`
- `HarnessRunResponse`
- `BacktestSummary`
- `AgentLogsResponse`

## 数据契约

核心响应结构已按后续接口预留：

- `RiskDailyResponse.items[]`：单时点概率、方向等级、样本数、可信度、交易建议、规则版本、解释文本和 diagnostics。
- `Diagnostics`：每一步筛选后样本数、最大丢样步骤、fallback 状态和样本质量说明。
- `HarnessResultResponse.results[]`：候选规则准确率、强信号准确率、覆盖率、样本不足率、校准状态、综合得分和推荐状态。
- `BacktestSummaryResponse.metrics[]`：验收指标、阈值和通过状态。

## 说明

当前版本使用 mock 数据。该仓库不包含数据库连接串、后端服务、飞书 webhook 配置或真实风险计算代码。

前端不会重新计算：

- 正负价差概率
- 样本筛选
- 方向命中率
- Harness 评分
- 回测指标

这些结果均应由后端 Risk Skill / Harness 返回。

## 归因证据存储层

当前版本尚未接入正式数据库，也没有接入 LLM。后端新增了轻量的归因证据存储层，默认写入 `runtime_store/`，用于开发和内测阶段沉淀预测、真实结果、错误案例和后续归因上下文。

当前存储采用 JSONL + case 文件夹：

```text
runtime_store/
  prediction_records.jsonl
  actual_outcomes.jsonl
  error_cases.jsonl
  attribution_contexts.jsonl
  attribution_runs.jsonl
  attribution_hypotheses.jsonl
  experiment_suggestions.jsonl
  validation_results.jsonl
  validated_hypotheses.jsonl
  harness_runs.jsonl
  market_events.jsonl
  cases/
    <record_id>/
      prediction.json
      actual_outcome.json
      error_case.json
    case_xxx/
      prediction.json
      actual_outcome.json
      error_case.json
      backtest_snapshot.json
      attribution_context.json
      attribution_hypothesis_stub.json
      suggestions.json
```

保存内容包括：

- `PredictionRecord`：每次风险查询完成后的分时点预测记录，保留 `source`，不会把 `backend_fallback` 或 `cached` 伪装成 `real`。
- `ActualOutcome`：通过已有真实日前/实时价格读取函数得到的实际价差方向；如果真实价格缺失，则返回 `actual_direction="missing"`，不会用 0 填充缺失价格。
- `ErrorCase`：预测方向与真实方向对比后的错误案例，包括 `wrong_direction`、`false_strong_signal`、`sample_insufficient`、`actual_missing` 等类型。
- `Backtest Snapshot`：对严重错误案例保存方向收益快照，当前收益公式为 `direction * (日前价格 - 实时价格)`，其中 positive=+1、negative=-1、neutral/insufficient=0。
- `Attribution Context`：未来喂给 LLM 的结构化上下文，包含错误样本、diagnostics、样本窗口和分组统计。
- `AttributionHypothesis`：LLM 或当前 stub 只能提出的归因假设，状态只能是 `proposed`、`testing`、`validated`、`rejected`。
- `ExperimentSuggestion`：由假设衍生出的候选实验建议，必须进入 Harness + Backtest 验证，不能直接改规则。
- `ValidationResult`：Harness + Backtest + Selector 对假设的验证结果，只有 `validated` 的假设才写入 `validated_hypotheses.jsonl`。
- `HarnessRun`：每次 Harness 后台任务完成后的候选规则、指标、推荐规则、selector reason 和 source。
- `MarketEvent`：市场规则、交易公告、新闻事件、极端天气、联络线检修、政策变化等外部市场上下文，不参与在线概率计算，仅用于未来事后归因。

新增接口：

```text
GET  /api/predictions/recent
POST /api/monitor/evaluate
GET  /api/error-cases/recent
GET  /api/backtest/recent-summary
POST /api/backtest/run-profit-evaluation
POST /api/attribution/context
POST /api/attribution/run
GET  /api/attribution/hypotheses/recent
POST /api/attribution/validate
POST /api/market-events
GET  /api/market-events
GET  /api/market-events/context
PATCH /api/market-events/{event_id}
DELETE /api/market-events/{event_id}
```

### 预测记录、错误监控与收益回测闭环

当前闭环为：

```text
在线预测
↓
PredictionRecord
↓
真实结果回收
↓
Error Monitor
↓
收益验证
↓
Case 沉淀
↓
未来 LLM Attribution
↓
Attribution Hypothesis
↓
Experiment Suggestion
↓
Harness + Backtest
↓
Selector
↓
Validated Conclusion
↓
Harness 调优
```

收益回测页现在是“收益回测工作台”。默认运行模式为 `current_best_replay`（历史表现回看），会按页面选择的省份、开始日期、结束日期、规则版本/规则来源重新生成可计算历史窗口内的方向收益回看结果，不再只依赖少量已落盘 `PredictionRecord`。

当规则版本选择“自动择优”时，回测对象是“自动探索动态择优策略”：系统在每个日期、每个时点使用 Harness / 自动探索器推荐的规则生成方向判断，然后用该目标时点真实日前-实时价差计算方向收益。当规则版本选择某一条具体规则时，回测对象是“指定规则回测”：所选窗口内所有目标日期和时点统一使用该规则生成方向判断。`mixed` 仅表示底层记录里包含多条规则，不作为用户可见规则名。

`/api/backtest/run-profit-evaluation` 是收益回测页“运行收益回测”按钮调用的接口。默认 `backtest_mode=current_best_replay`，会执行：

```text
回测对象识别（自动择优 / 指定规则）
↓
按日期与时点生成预测方向
↓
读取真实日前/实时价格
↓
direction × actual_spread 收益验证
↓
BacktestSummary + trade_records + 规则贡献分析返回
```

已有 `PredictionRecord` 事后验证能力仍保留：`/api/monitor/evaluate` 会读取已落盘预测记录，调用现有省份适配器读取真实日前/实时价格，生成 `ActualOutcome` 与 `ErrorCase`；`/api/backtest/recent-summary` 基于已验证记录返回最小收益回测摘要。如果需要走这条路径，可使用 `backtest_mode=existing_prediction_records` 或 `prediction_records`。当真实日前/实时价格缺失时，`actual_direction="missing"`，`strategy_pnl=null`，不会用 0 填充缺失价格。

当前收益为方向收益代理指标：`strategy_pnl = direction × actual_spread`，其中 `actual_spread = 日前价格 - 实时价格`，不代表完整真实交易结算收益。`pnl_by_rule` 是规则贡献分析，用于解释自动探索过程中哪些规则被选中次数最多、贡献收益最高或拖累收益，不代表主回测对象是单条规则。当前模式是历史表现回看，不代表严格 `walk_forward` 交易回测。当前不接入 LLM，也不生成正式调优建议。

当前文件存储仅适合开发和内测。后续如果迁移到 SQLite / PostgreSQL，应优先替换 `backend/services/runtime_store.py`，业务侧继续调用 store 层函数，避免把持久化逻辑散落在 Risk Skill、Harness 或 API handler 中。

## Market Event Store：市场事件与规则上下文层

Market Event Store 用于记录外部市场上下文，包括市场规则变化、交易公告、新闻事件、极端天气、联络线检修、机组异常、政策变化等。默认文件为 `runtime_store/market_events.jsonl`，该文件不会进入 Git。

它不直接参与 `prob_positive` / `prob_negative` 计算，也不会改变 Risk Skill、Online Sample Window 或 Harness 主逻辑。它的作用是给未来 LLM 事后归因提供证据：

```text
ErrorCase + BacktestSummary + Diagnostics + MarketEvents
↓
AttributionHypothesis
↓
ExperimentSuggestion
↓
Harness + Backtest
```

当前市场事件支持手工录入；新闻证据支持从配置新闻源抓取后进入 Evidence Store。事件结构包括：

- `event_date` / `event_time`：事件发生日期和可选时间。
- `province`：适用省份数组，或 `all` 表示全省份适用。
- `event_type`：如 `market_rule_change`、`price_limit_change`、`renewable_policy`、`tie_line_outage`、`weather_extreme`、`load_event`、`generation_event`、`trading_notice`、`settlement_rule`、`market_news`。
- `title` / `summary`：事件标题和摘要。
- `source_name` / `source_url` / `source_type`：来源名称、链接和来源类型，当前可用 `manual`。
- `importance`：`high`、`medium`、`low`。
- `affected_factors`：如 `renewable`、`load`、`bidding_space`、`tie_line`、`thermal`、`hydro`、`weather`、`price_rule`、`settlement`、`market_supply_demand`。

可用接口：

```text
POST   /api/market-events
GET    /api/market-events
GET    /api/market-events/context
PATCH  /api/market-events/{event_id}
DELETE /api/market-events/{event_id}
GET    /api/evidence/crawler/status
```

`/api/attribution/context` 会根据 ErrorCase 的省份和日期自动取目标日前后 7 天内的相关 `market_events`，并写入 Attribution Context。新闻证据会从 Evidence Store 的 `market_news.jsonl` 进入 `external_evidence.news`，只作为归因上下文，不直接参与在线概率计算。

## Evidence Store：市场规则与新闻证据层

Evidence Store 是 LLM 事后归因的外部证据层，位于 `backend/services/evidence_store.py`。它只保存和检索市场规则、交易公告、新闻事件、天气/调度事件以及数据验证证据，不参与 `prob_positive` / `prob_negative` 计算，不修改 Risk Skill，不直接影响 Harness 规则选择。

默认文件目录：

```text
runtime_store/evidence/
  market_rules.jsonl
  market_news.jsonl
  attribution_evidence.jsonl
  attribution_validation_results.jsonl
```

这些 JSONL 文件已被 `.gitignore` 忽略，不能提交真实业务证据、密钥或敏感数据。

核心数据结构：

- `RuleRecord`：市场规则或交易公告，包含 `rule_id`、`title`、`province`、`market_type`、`publish_date`、`effective_date`、`source_name`、`source_url`、`source_type`、`content_summary`、`key_clauses`、`related_factors`、`importance`、`verified_status`。
- `NewsEvent`：新闻或市场事件，包含 `news_id`、`title`、`province`、`event_date`、`source_name`、`source_url`、`event_type`、`content_summary`、`related_factors`、`importance`、`verified_status`。
- `AttributionEvidence`：归因证据，包含 `evidence_type`、`source_record_id`、`source_title`、`summary`、`related_factors`、`support_level`、`verified_status`。

新增证据接口：

```text
POST /api/evidence/rules/import
POST /api/evidence/news/import
POST /api/evidence/news/crawl
GET  /api/evidence/news
GET  /api/evidence/news/{news_id}
PATCH /api/evidence/news/{news_id}
GET  /api/evidence/search
GET  /api/evidence/context
POST /api/evidence/link-to-hypothesis
GET  /api/evidence/crawler/status
POST /api/evidence/hypothesis/precheck
POST /api/evidence/validation/evaluate
```

`/api/evidence/context` 会按省份、日期范围和相关因子返回规则、新闻和数据验证证据；`Attribution Context` 会把这些内容写入 `external_evidence`。Prompt 已要求 LLM 输出结构化 `evidence`，且新闻不能单独作为强证据，缺少 `data_validation` 时必须标记证据不足。

`backend/services/attribution_evaluator.py` 会在假设进入 Harness 前做证据预检查：

- 没有 `evidence`：`invalid`，不能进入 Harness。
- 只有新闻证据：`weak`，不能作为强支持。
- 全部未核验证据：`unverified_only`，不能直接采纳。
- 同时具备数据验证证据和规则/新闻/诊断/回测证据：`eligible_for_harness`。

## 新闻爬取与市场事件证据

新闻爬取配置位于：

```text
configs/evidence_sources.yaml
```

`news_sources` 支持配置新闻源 ID、名称、来源类型、入口 URL、省份范围、市场类型、关键词、抓取模式和最大条数。当前默认包含“北极星电力网”和“手工新闻源”。

新闻爬取流程：

1. `/api/evidence/news/crawl` 读取 `configs/evidence_sources.yaml`；
2. 逐个处理 `enabled=true` 的新闻源；
3. 使用关键词、省份和日期范围过滤；
4. 将标题、链接、发布日期、来源等标准化为 `NewsEvent`；
5. 根据 `source_url` 或 `title + publish_date` 去重；
6. 写入 `runtime_store/evidence/market_news.jsonl`；
7. 市场事件页展示新闻列表，未核验新闻会显示“未核验”标签。

第一版新闻分类使用关键词规则，不调用 LLM：

- “新能源 / 风电 / 光伏” → `renewable_event`
- “现货 / 电力交易 / 市场规则 / 结算” → `market_rule_change`
- “联络线 / 外送 / 跨省” → `tie_line_event`
- “高温 / 寒潮 / 暴雨 / 极端天气” → `weather_extreme`
- “机组 / 检修 / 火电” → `generation_event`

重要边界：

- 新闻不直接参与 `prob_positive` / `prob_negative` 计算；
- 新闻不直接修改风险计算或规则探索逻辑；
- 未核验新闻不能作为强证据；
- 新闻进入归因上下文时只传标题、摘要、来源、日期、相关因子和核验状态，不传入完整网页正文；
- 某个新闻源抓取失败不会导致整体系统失败，接口会返回 `partial` 并列出失败原因。

当前未实现复杂网页正文抽取、PDF 规则文件解析、自动核验和反爬处理；这些能力后续可在保持证据边界不变的前提下增强。

## 中文字段展示与导出

前端页面、导出 CSV、离线汇报 Markdown 和图表展示采用中文字段名，后端 API 数据契约仍保留英文 key，以保证接口稳定。中文展示通过统一字段映射层完成：

```text
configs/field_labels.json
lib/fieldLabels.ts
```

例如 API 仍返回 `prob_positive`、`total_pnl`、`win_rate`、`source`，但页面和导出结果展示为“正价差概率”“累计方向收益”“胜率”“数据来源”。`real`、`backend_fallback`、`positive`、`proposed` 等枚举值也会优先展示为“真实计算”“后端降级结果”“正价差”“待验证”。

离线一次性回测脚本会使用同一份 `configs/field_labels.json` 生成中文表头：

```text
trade_records.csv
daily_pnl.csv
pnl_by_timepoint.csv
pnl_by_rule.csv
all_provinces_summary.csv
summary.md
all_provinces_summary.md
```

规则编号仍允许保留英文或技术编号，例如 `AUTO_spread_momentum`，但字段名和默认展示说明使用中文。

## LLM Attribution Philosophy

LLM 不产生结论，也不能直接改规则、上线规则或影响 Risk Skill。LLM 在系统中的唯一职责是提出 `AttributionHypothesis`，也就是“可能原因”的结构化假设。

正确链路是：

```text
Prediction
↓
Actual Outcome
↓
Error Monitor
↓
LLM Attribution Hypothesis
↓
Experiment Suggestion
↓
Harness
↓
Backtest
↓
Selector
↓
Validated Conclusion
```

核心原则：

- LLM 置信度只是模型自评，不代表真实可信度。
- 所有归因假设必须通过 Harness 与收益回测验证。
- Harness 验证的是加入建议后是否改善 `total_pnl`、`win_rate`、`profit_factor`、`sample_coverage`，不是验证 LLM “说得是否像”。
- Selector 是最终裁决者：收益改善且覆盖率不恶化的假设可标记为 `validated`，否则标记为 `rejected`。
- `validated_hypotheses.jsonl` 是知识沉淀层，未来 Candidate Generator 可以优先参考，但仍不能跳过回测。

### LLM Attribution 配置

第一版真实 LLM Attribution 支持 OpenAI Compatible API，通过环境变量配置：

```bash
ATTRIBUTION_LLM_BASE_URL=https://your-openai-compatible-endpoint/v1
ATTRIBUTION_LLM_API_KEY=<由本地环境或密钥管理系统提供>
ATTRIBUTION_LLM_MODEL=your-model
ATTRIBUTION_LLM_TIMEOUT_SECONDS=45
```

注意：

- 不要把 Key 写入代码、README 或提交到 Git；只能通过本地环境变量或密钥管理系统注入。
- LLM 输入只来自 `Attribution Context`，不会直接读取数据库、全量文件或原始 DataFrame。
- Attribution Context 包含 `error_cases`、`prediction_records`、`actual_outcomes`、`diagnostics_summary`、`backtest_summary`、`market_events`、`harness_summary`；如果当前没有 `market_events`，Prompt 会要求模型明确说明市场事件证据不足。
- Prompt 模板位于 `prompts/attribution_prompt.md`。
- `/api/attribution/run` 会优先调用真实 LLM；成功时返回 `source="llm"`、`status="completed"`，如果环境变量缺失或 LLM 请求失败，会明确回退到 stub，返回 `source="stub"`、`status="fallback"` 和 `llm_fallback_reason`。
- LLM 输出会先经过 `validate_hypothesis_output` 校验，再被系统标准化为 `AttributionHypothesis` 和 `ExperimentSuggestion`，所有假设和建议默认 `status=proposed`。
- Harness 可读取 `experiment_suggestions` 并生成候选规则，但验证后只能写 `ValidationResult`，不能直接上线规则。
- 前端“归因实验”页只提供手动触发入口；不会在风险查询、自动探索或收益回测过程中自动调用 LLM。
- 环境变量缺失、HTTP 失败、返回非 JSON、缺少结构化证据、缺少可验证实验建议等情况都会自动降级到 stub，并在接口响应中保留 `llm_fallback_reason`。

如果要更换模型供应商，只需要保持 OpenAI Compatible `chat/completions` 协议，并调整上述环境变量。

## 风小险 LLM 接入说明

问问风小险是交易风控台的业务问答助手，不是通用聊天机器人。它的执行链路固定为：

```text
用户问题
↓
Intent Router
↓
Tool Router
↓
已有风险计算 / 规则探索 / 收益回测 / 证据存储
↓
LLM 业务化整理
↓
前端展示
```

核心边界：

- LLM 只负责把 Tool Router 返回的结构化结果整理成业务化中文回答。
- LLM 不直接读取数据库，不重新计算正负价差概率，不修改规则，不参与在线预测。
- LLM 不能绕过 Tool Router 回答；没有工具结果时必须提示数据不足。
- 策略类回答必须保留风险提示：以上为风险辅助分析，不直接替代人工交易决策。
- 未配置 LLM 或 LLM 请求失败时，系统自动使用模板回答，不影响风小险入口可用性。

风小险通过环境变量读取千问兼容接口配置，`base_url`、`api_key`、`model` 均不在代码中写死。

```bash
FENGXIAOXIAN_LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
FENGXIAOXIAN_LLM_API_KEY=<用户自己的千问 API Key>
FENGXIAOXIAN_LLM_MODEL=qwen-plus
FENGXIAOXIAN_LLM_TIMEOUT_SECONDS=30
```

模型名必须从 `FENGXIAOXIAN_LLM_MODEL` 读取，不在代码中写死。本地开发可以放在 `backend/.env` 或启动环境变量中，`.env` / `.env.local` 已被 `.gitignore` 忽略，不要提交 Key、模型私有配置或本地环境文件。后端会在启动时加载 `backend/.env`，`/api/fengxiaoxian/health` 只返回配置项是否存在和模型名，不返回 API Key。

可用性验证：

```bash
curl -s http://127.0.0.1:8010/api/fengxiaoxian/health | python -m json.tool

curl -s -X POST http://127.0.0.1:8010/api/fengxiaoxian/llm-test \
  -H "Content-Type: application/json" \
  -d '{"message":"请用一句话说明你是谁"}' | python -m json.tool
```

如果 LLM 调用成功，`success=true` 且 `token_usage.total_tokens > 0`。如果供应商返回鉴权、额度、限流或模型不可用错误，接口会返回脱敏后的安全错误摘要，不暴露 API Key。

Prompt 模板位于：

```text
prompts/fengxiaoxian_chat_prompt.md
```

`/api/fengxiaoxian/chat` 返回会包含：

- `source="llm"`：已基于当前系统结果智能整理；
- `source="template"`：未配置 LLM、LLM 调用失败或工具结果不足，已使用模板回答；
- `llm_fallback_reason`：仅用于说明为什么回退到模板回答，前端业务界面默认不暴露底层错误，只在折叠的调试信息中展示。
