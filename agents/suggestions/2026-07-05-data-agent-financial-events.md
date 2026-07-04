# Suggestion: 财务事件日历 — 补齐事件驱动策略的基础数据层

```yaml
suggestion_id: SUG-20260705-financial-events
status: submitted
agent: data-agent
created_at: 2026-07-05
area: data
priority_hint: medium
```

## Problem

项目当前 32 个搜索因子全是**截面/时序量化因子**（momentum、reversal、value_pe、asset_turnover 等），没有事件驱动类策略（earnings drift、dividend capture、定增解禁）。

不是不想做，而是**数据层不支持**：

- 没有财报披露日（`financial_pub_date`）的时间序列
- 没有分红除权日的事件表
- 没有定增/解禁的事件日历
- 即使补了财务数据（已在 `b01f78a` commit 合并 `financial_pub_date`），也只到"哪个报告期能用"，没到"什么时候事件发生"

事件驱动策略在 A 股实证有效（PEAD、SUE、dividend capture），但需要 point-in-time 事件日历做支撑。

## Suggestion

分两层补数据：

### Layer 1：财报事件日历（最高优先级）
对 universe 内每只股票，构建一份"财报披露事件"序列：
- 字段：`{symbol, fiscal_period, report_date, publish_date, fields_available}`
- 来源：Tushare `pro.fina_audit` / `pro.disclosure_date` / `pro.income` 的 `ann_date` 字段
- point-in-time 要求：`publish_date <= 调仓日` 才能用对应财务数据
- 存储：`data/features/financial_events/{symbol}.csv` 或合并入 `data/enriched/daily_qfq_ext/{symbol}.csv` 的某一列

### Layer 2：分红事件（中等优先级）
- 字段：`{symbol, ex_date, record_date, pay_date, dividend_per_share, dividend_yield}`
- 来源：Tushare `pro.dividend`
- point-in-time 要求：除权除息日已知时才能预判分红收益

### Layer 3：解禁/定增（低优先级，可选）
- 字段：`{symbol, lift_date, lift_shares, lift_ratio}`
- 来源：Tushare `pro.share_float`
- point-in-time 要求：解禁公告日已知

### 接口设计
新增 `quant_agent/events.py`：
```python
def get_events_in_window(symbol, start_date, end_date, event_type) -> List[Event]
```
供策略层和回测层调用。

### 策略建议（仅供参考，不在本建议实施范围）
事件驱动策略模板可后续加：
- `earnings_drift`：财报超预期后 N 日动量
- `dividend_capture`：除权日前买入 / 除权日后卖出
- `post_lift_drift`：解禁后短期反转

## Rationale

- **扩展策略 family 的必要前置**：事件驱动是量化研究的第三大类（与截面因子、时序因子并列），缺失会让策略搜索空间天然受限
- **A 股实证有效**：PEAD、dividend capture 在 A 股都有显著 alpha；学术和实盘都有验证
- **复用现有数据合并流水线**：和 `b01f78a` commit 的合并方式一致——把事件数据合并进 `daily_qfq_ext/{symbol}.csv` 的某一列（如 `event_flags`），复用 `quant_agent/data.py` 的读取逻辑
- **零破坏性**：纯加字段，不修改现有回测逻辑

## Impact

- **Code**：
  - 新建 `quant_agent/events.py`：`get_events_in_window` 接口
  - 修改 `quant_agent/data.py`：在 CSV 读取时解析 `event_flags` 列
  - 新建 `scripts/fetch_financial_events.py`：从 Tushare 拉事件数据并合并
  - 修改 `quant_agent/models.py`：`DailyBar` 增加可选 `event_flags` 字段（保持向后兼容）
- **Data**：
  - 新增 `data/features/financial_events/` 或合并入 `data/enriched/daily_qfq_ext/`
  - 依赖 Tushare API；如果 Tushare 权限不足，回退到 AkShare
- **Experiments**：暂无直接影响；后续可新建 `experiments/event_driven_v1/`
- **Reports**：暂无直接影响；事件数据合并完成后产出 `data_audit` 报告
- **Trading**：暂无直接影响；事件驱动策略未来可对接 trading gateway

## Verification

1. **数据完整性**：
   - universe 内每只股票至少有 4 个季度财报事件（2021-2026 共 20 期）
   - 覆盖率 ≥ 95%（允许部分新上市/退市股缺失）
2. **point-in-time 正确性**：
   - 单元测试：模拟一个"已知 financial_pub_date 在 X 日"的股票，确认 X 日之前回测不可见，X 日之后可见
3. **字段一致性**：用 `tests/test_smoke.py` 验证 `DailyBar` 字段读取不报错
4. **样本数据**：写一段脚本，输出 `000001` 2024 年所有财报事件的日期，确认与公开披露日期一致
5. **回归测试**：现有回测在缺失事件数据时行为不变（`event_flags` 可选字段缺失应不报错）

## Risks

- **Tushare 权限与限频**：财报披露日 API 可能限频；需要 `sleep_seconds` 放慢或分批
- **字段定义差异**：不同数据源对"披露日"的定义可能不同（首次披露 vs 修订披露）；需要在文档里说明以哪个为准
- **数据量大**：300+ 只股票 × 20 期 × 多字段，合并后 enriched CSV 可能增长 10-30%；确认存储成本可接受
- **退市股事件数据**：退市股可能没有最近几期财报；要在数据合并脚本里处理缺失
- **字段膨胀**：`DailyBar` 加新字段可能让内存占用增加；要确认 pandas 操作不会显著拖慢回测

## Related Evidence

- 现状缺口：`docs/data_enrichment_agent_prompt.md` §背景提到"point-in-time 财报可得日期"未实现完整事件日历
- 已合并字段：`b01f78a` commit 合并了 `financial_pub_date`（但只到"报告期"层级，未到"事件"层级）
- 当前数据合并方式：`scripts/merge_industry_data.py`、`scripts/build_daily_basic_from_local.py` 等的合并模式可复用
- 现有事件相关代码：`quant_agent/data_audit.py`（已审计但未生成事件序列）
- Tushare 文档：`pro.fina_audit`、`pro.dividend`、`pro.share_float` API

## Notes for Reviewer

- 这是 P5 / 中期扩展，单独做价值中等；如果用户想做事件驱动策略则必须做
- 建议分批：先做 Layer 1（财报事件），看效果再做 Layer 2-3
- 实施 Agent 应注意：point-in-time 校验必须有单测覆盖，否则会出现未来函数风险（这是量化研究最致命的错误）
- 不要直接修改 `DailyBar` 必选字段；事件数据用可选字段 + `getattr` 兼容读取