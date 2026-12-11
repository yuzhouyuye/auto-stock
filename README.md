# auto-stock

美股宽基 ETF 自动化交易。当前阶段：**只做回测**，之后接 IBKR 模拟盘（paper），验证后再考虑实盘。

- 起始资金 $1,000（之后 $10,000），最大回撤目标 15%
- 代码中不存任何账号或密钥；券商连接参数走 `.env`（见 `.env.example`，已被 git 忽略）
- 本项目目前不下任何实盘单

## 快速开始

```bash
uv sync
uv run pytest -q
uv run python scripts/run_backtest.py                      # SPY 2005 至今
uv run python scripts/run_backtest.py --cash-symbol BIL --start 2008-01-01
```

结果表打印在终端，图和 CSV 存到 `reports/`；价格数据缓存在 `data/`（用 `--refresh` 重新下载）。

## 结构

| 路径 | 作用 |
|---|---|
| `src/auto_stock/data.py` | yfinance 日线（复权）+ 本地缓存 |
| `src/auto_stock/strategy.py` | 信号：200 日均线趋势、买入持有 |
| `src/auto_stock/backtest.py` | 日频回测：信号滞后一天成交、交易成本、15% 回撤熔断 |
| `src/auto_stock/config.py` | 策略与风控参数 |
| `scripts/run_backtest.py` | 跑回测、对比基准、出图 |

## 第一个策略：SPY 200 日均线趋势

收盘价高于 200 日均线时持有 SPY，否则空仓（可选持有 BIL 吃短债利息）。信号在 t 日收盘计算，t+1 日收盘成交，避免未来函数。熔断：权益较峰值回撤超过 15% 时清仓，等到新的入场信号再恢复。
