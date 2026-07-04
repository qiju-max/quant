# Suggestion: launchd trading_rebalance 去留决策 — 决定走模拟盘还是停在这

```yaml
suggestion_id: SUG-20260705-launchd-decision
status: submitted
agent: trading-agent
created_at: 2026-07-05
area: trading
priority_hint: medium
```

## Problem

`~/Library/LaunchAgents/com.codex.quant.daily-rebalance.plist` 配置了一个 macOS launchd 服务：

- **触发时间**：周一到周五 9:31
- **执行命令**：`scripts/trading_daily_rebalance.py`
- **当前状态**：每次跑都报 `[Errno 1] Operation not permitted`
- **根因**：macOS 自动化权限未授权——Terminal / osascript 没有"自动化"权限去访问 launchd 服务

具体证据：
- `reports/project_status_2026-07-05.md` §TL;DR 提到这个问题
- §我已经做的动作 明确"决定**不**修 launchd trading_rebalance — 错在 macOS 自动化权限，需要用户 GUI 授权"

现在这个故障每天都会刷一行错误日志，但项目其他部分都不依赖它运行——所以是"噪音型故障"，不影响核心研究流程。

## Suggestion

明确决策：要么修，要么删，二选一。

### 选项 A：修（如果用户想跑模拟盘 / 准备实盘）
1. **用户操作**：去「系统设置 → 隐私与安全 → 自动化」给 Terminal / osascript 授权
2. **脚本确认**：`scripts/trading_daily_rebalance.py` 本身正确（错误是 launchd 触发权限问题，不是脚本 bug）
3. **重新加载**：`launchctl unload ~/Library/LaunchAgents/com.codex.quant.daily-rebalance.plist && launchctl load ~/Library/LaunchAgents/com.codex.quant.daily-rebalance.plist`
4. **验证**：检查 `logs/trading_rebalance/launchd.out.log` 和 `launchd.err.log` 下一次 9:31 的输出

### 选项 B：删（如果用户决定停在这，纯研究项目）
1. **停止服务**：`launchctl unload ~/Library/LaunchAgents/com.codex.quant.daily-rebalance.plist`
2. **删除 plist**：`mavis-trash ~/Library/LaunchAgents/com.codex.quant.daily-rebalance.plist`
3. **清理日志**：归档或删除 `logs/trading_rebalance/` 历史日志
4. **更新文档**：在 README 里删除 launchd 相关说明（如果有）

### 选项 C：暂缓（如果用户还没决定）
- 把 `launchd err.log` 静音（rename 或 redirect 到 `/dev/null`）
- 在 README 加一段"TODO：决定 trading_rebalance 是否保留"
- 不删 plist，等用户决策后再处理

## Rationale

- **当前是噪音**：故障每天刷一行，但不影响核心研究；放 1 个月也无所谓
- **决策本质是产品方向**：修 = 准备跑模拟盘 / 实盘；删 = 纯研究项目；这是用户决策，Agent 不能替他选
- **零技术风险**：无论选 A/B/C，都不需要改 `quant_agent/` 或 `scripts/` 核心代码
- **消除噪音**：用户每天看到 `[Errno 1]` 不舒服；早处理早干净

## Impact

- **Code**：无
- **Data**：无
- **Experiments**：无
- **Reports**：无
- **Trading**：
  - 选 A：trading_daily_rebalance 重新开始工作（前提是模拟盘账号已对接富途）
  - 选 B：彻底停用模拟盘定时重平衡；如未来要做需手动重启
  - 选 C：保留现状等决策

## Verification

### 选项 A
1. 权限授权后跑一次 `launchctl list | grep quant` 确认服务已加载
2. 下一次 9:31 后检查 `logs/trading_rebalance/launchd.out.log` 是否产生新行
3. 用 `python3 scripts/trading_daily_rebalance.py --dry-run` 单独跑脚本确认逻辑无 bug

### 选项 B
1. `launchctl list | grep quant` 确认服务已卸载
2. plist 文件已移到 Trash
3. README 同步更新

### 选项 C
1. err.log 不再增长（确认静音）
2. README 加 TODO 标记
3. plist 和脚本都保留原状

## Risks

- **选项 A 的隐藏坑**：
  - macOS 自动化权限可能在系统更新后被重置，需要重新授权
  - `scripts/trading_daily_rebalance.py` 是否依赖 `trading_gateway` 配置？需要先确认配置正确
  - 9:31 触发 + A 股 9:30 开盘后第一分钟，可能数据延迟导致信号不准
- **选项 B 的回退成本**：如果删了之后想恢复，要重新写 plist（但 plist 不长，重写成本低）
- **选项 C 的拖延风险**：放久了 plist 可能跟代码脱节，建议加 deadline（如 2 周内必须决定）

## Related Evidence

- 故障现象：`logs/trading_rebalance/launchd.err.log`
- plist 配置：`~/Library/LaunchAgents/com.codex.quant.daily-rebalance.plist`
- 决策背景：`reports/project_status_2026-07-05.md` §TL;DR + §我已经做的动作
- 脚本本体：`scripts/trading_daily_rebalance.py`（逻辑正确，问题在外部权限）
- 网关配置：`config/trading_gateway.json`（默认 dry-run）

## Notes for Reviewer

- 这是 P3 / 低复杂度决策，但需要用户拍板
- Review Agent 不应该替用户选；建议把 A/B/C 三个选项直接呈给用户
- 如果用户不在场，**默认建议选项 C（暂缓）**：保留现状 + 加 TODO，不主动删任何东西
- 实施 Agent 不应该自动跑 `launchctl load` 或 `mavis-trash`——这两个动作要么等用户授权要么用户自己执行