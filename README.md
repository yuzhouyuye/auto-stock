# auto-stock

美股宽基 ETF 自动化交易。当前阶段：**只做回测**，之后接 IBKR 模拟盘（paper），验证后再考虑实盘。

- 模拟盘资金 $10,000（也测 $1,000,000），目标偏收益优先
- 代码中不存任何账号或密钥；券商连接参数走 `.env`（见 `.env.example`，已被 git 忽略）
- 本项目目前不下任何实盘单

## 快速开始

```bash
uv sync
uv run pytest -q
uv run python scripts/run_backtest.py                      # SPY 2005 至今
uv run python scripts/run_backtest.py --cash-symbol BIL --start 2008-01-01
uv run python scripts/run_portfolio.py                     # 多策略组合
uv run python scripts/run_portfolio.py --sizing risk       # 按风险预算分配
```

结果表打印在终端，图和 CSV 存到 `reports/`；价格数据缓存在 `data/`（用 `--refresh` 重新下载）。

## 结构

| 路径 | 作用 |
|---|---|
| `src/auto_stock/data.py` | yfinance 日线（复权）+ 本地缓存 |
| `src/auto_stock/strategy.py` | 信号：200 日均线趋势、买入持有 |
| `src/auto_stock/backtest.py` | 日频回测：信号滞后一天成交、交易成本、15% 回撤熔断 |
| `src/auto_stock/config.py` | 策略与风控参数 |
| `src/auto_stock/sleeves.py` | 四个子策略：杠杆趋势、短线均值回归、防御轮动、日内动量 |
| `src/auto_stock/portfolio.py` | 子策略合成、组合刹车、按整股模拟（IBKR 佣金） |
| `scripts/run_backtest.py` | 单策略回测：SPY 200 日均线 |
| `scripts/run_portfolio.py` | 多策略组合回测：子策略、相关性、$1 万与 $100 万对比、参数变体 |

## 第一个策略：SPY 200 日均线趋势

收盘价高于 200 日均线时持有 SPY，否则空仓（可选持有 BIL 吃短债利息）。信号在 t 日收盘计算，t+1 日收盘成交，避免未来函数。熔断：权益较峰值回撤超过 15% 时清仓，等到新的入场信号再恢复。

## 多策略组合

| 子策略 | 规则 | 资金占比 |
|---|---|---|
| 杠杆趋势 | QQQ 在 200 日均线上方持有 TQQQ，否则 BIL | 40% |
| 短线均值回归 | SPY/QQQ 在 200 日线上方且 RSI(2)<10 时买入，收盘高于 5 日线或满 5 天卖出 | 25% |
| 日内动量 | SPY 第一小时涨，则最后半小时做多，收盘平仓 | 15%（只有约 2 年小时数据，单独回测，未进入长期组合） |
| 防御轮动 | 每月持有 TLT/GLD/BIL 中 6 个月动量最强者 | 20% |

组合刹车：组合回撤超过 25% 时仓位减半，回撤收窄到 10% 以内恢复。2010 年前的 TQQQ 用 3 倍 QQQ 合成（与真实 TQQQ 日收益相关系数 0.999）。
