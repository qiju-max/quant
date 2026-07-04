# Suggestion: 把 LLM 真正嵌入搜索循环 — 从"自动搜索"升级到"自动研究"

```yaml
suggestion_id: SUG-20260705-llm-search-loop
status: submitted
agent: research-agent
created_at: 2026-07-05
area: strategy
priority_hint: medium
```

## Problem

当前 `quant_agent/strategy.py::propose_strategy` 的策略生成机制是规则驱动的：

```python
if history and rng.random() < 0.35:
    spec = _mutate_from_history(rng, history)  # 35% 概率从历史微调
else:
    spec = _weighted_random_strategy(rng, history)  # 65% 概率加权随机
```

LLM（Codex / Claude Code）在 supervisor 循环里**只负责跑命令**，不参与策略假设生成。这意味着：

- 策略假设空间受限于 `_weighted_random_strategy` 的固定模板
- 失败案例的归因（"为什么 breakout family 平均 -9%"）没有被 LLM 消化
- `experiments/.../research_notes.md` 里的反思结论只是落到 md 文件，没有反馈进下一轮搜索
- 整个系统更像"高级网格搜索 + 规则筛选"，不是"AI 驱动的量化研究"

## Suggestion

把 `propose_strategy` 改成 LLM-driven：让 LLM 真正读 research_notes、neutralization report、失败 best 候选样本，然后提出新的策略 JSON（kind + params）。

### 改造方向（执行时细化）

1. **输入上下文**：
   - `research_notes.md`：上几轮的 family 表现 + Next Search Bias
   - `reports/neutralization/`：暴露归因
   - 最近 N 个失败 best 候选（参数 + 表现）
   - 当前 `_weighted_random_strategy` 已知的 family + 因子

2. **输出格式**：JSON，`{kind, params, thesis, hypothesis}`，与现有 `StrategySpec` 兼容

3. **LLM 调用方式**：
   - 通过当前 supervisor 已经在用的客户端（Codex / Claude Code）
   - 提示词可参考 `docs/data_enrichment_agent_prompt.md` 的结构
   - 建议加 fallback：如果 LLM 输出 JSON 解析失败，回退到原 `_weighted_random_strategy`（不能让 LLM 故障破坏整个 agent loop）

4. **保留去重**：现有 `tried: set` 防重复机制不变；LLM 生成的策略也要过 fingerprint 去重

5. **不替换、只叠加**：第一版 LLM 占比如 20-30%，其余保留原规则机制；观察 LLM 提案 vs 规则提案的命中率，再决定比例

## Rationale

- **这是"自动搜索 → 自动研究"的关键跨越**：LLM 能消化非结构化的归因报告，规则系统做不到
- **现有 Harness 已经具备基础设施**：checkpoint、heartbeat、supervisor restart、fingerprint 去重都在；LLM 嵌入只需要改 `propose_strategy` 一个入口
- **有现成对照**：当前 `research_notes.md` 的"Next Search Bias"段落就是模拟 LLM 反思——只是写在 md 里没人读；这次让它真正被消费
- **匹配项目核心定位**：multi_agent_architecture.md §执行约束明确说"建议先沉淀再执行"——LLM 嵌入后，这个沉淀层就有真正会读它的"读者"

## Impact

- **Code**：修改 `quant_agent/strategy.py::propose_strategy`；新增 LLM 客户端封装（建议放 `quant_agent/llm_client.py`，避免污染 strategy）；CLI 可能需要加 LLM 配置（model、temperature）
- **Data**：不需新数据
- **Experiments**：新建 `experiments/llm_driven_search_v1/`，与原搜索做对照（同一 seed、同一 iteration 数，比 LLM 提案 vs 规则提案的 best 数）
- **Reports**：每轮 supervisor 跑完产出 `reports/llm_search_v1_summary.md`，对比 LLM vs 规则的提案分布
- **Trading**：暂无直接影响

## Verification

1. **可重跑**：开关可切换 LLM 模式 / 规则模式
2. **对照实验**：同一 seed、同一 iteration 数（建议 200-500 次），LLM 模式 vs 规则模式各跑一次，比较：
   - 进入 best 列表的策略数
   - best 平均年化 / Sharpe
   - 提案多样性（unique fingerprint 数）
3. **JSON 解析鲁棒性**：连续跑 100 次 LLM 提案，解析失败率应 < 5%；失败时回退到规则提案
4. **回退机制**：故意喂 LLM 一个会触发解析失败的 prompt，确认 fallback 工作正常
5. **回归测试**：原规则提案行为不变（关闭 LLM 模式后行为与现状一致）

## Risks

- **LLM 提案可能不稳定**：相同上下文两次调用可能给不同结果；这是 feature 不是 bug，但要在报告里标注提案的标准差
- **API 成本**：每次 LLM 调用成本不为零；200 次迭代 × 每轮 1 次调用 = 200 次；按当前 token 量预估单次成本几分到几毛，要看模型选型
- **提案质量不可控**：LLM 可能提"看起来合理但实际无效"的策略（比如参数全是边界值）；需要 quality_score 兜底，但当前 quality_score 可能拦不住所有"看起来好"的提案
- **污染 fingerprint 空间**：LLM 生成的 fingerprint 可能与历史高度相关但不重复；建议加"提案相似度"检查——如果新提案参数与最近失败的某个候选太相似（欧氏距离小），直接拒绝
- **重写核心逻辑的风险**：`propose_strategy` 是 agent 入口，修改必须严格保留 fallback；建议加 `llm_enabled: bool` 配置开关

## Related Evidence

- 当前架构：`docs/multi_agent_architecture.md`（项目已经按多 Agent 框架设计，LLM 嵌入是该框架的自然延伸）
- 现有反思沉淀：`experiments/enriched_factor_rebuild_trainval_v1/research_notes.md`
- 暴露归因可消费：`reports/neutralization/report.md`
- 当前规则提案实现：`quant_agent/strategy.py:45-54`
- LLM 提示词参考：`docs/data_enrichment_agent_prompt.md`

## Notes for Reviewer

- 这是 P6 / 长期探索，价值高但实施成本也高
- 建议分阶段：先做"LLM 提案 + 规则 fallback"最小闭环，再考虑混合比例、再考虑 prompt 优化
- 不要在第一版就替换规则提案——这是高风险改动，必须有 fallback 验证后才考虑全量切换