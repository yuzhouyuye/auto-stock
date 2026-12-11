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
| `src/auto_stock/targets.py` | 正式策略的唯一定义，回测和模拟盘共用 |
| `src/auto_stock/live/` | IBKR 连接（只允许模拟账户）和下单计划 |
| `scripts/rebalance.py` | 模拟盘调仓：默认只预览，`--execute` 才下单 |
| `scripts/run_portfolio.py` | 多策略组合回测：子策略、相关性、$1 万与 $100 万对比、参数变体 |

## 第一个策略：SPY 200 日均线趋势

收盘价高于 200 日均线时持有 SPY，否则空仓（可选持有 BIL 吃短债利息）。信号在 t 日收盘计算，t+1 日收盘成交，避免未来函数。熔断：权益较峰值回撤超过 15% 时清仓，等到新的入场信号再恢复。

## 多策略组合

| 子策略 | 规则 | 资金占比 |
|---|---|---|
| 杠杆趋势 | QQQ 在 200 日均线上方持有 TQQQ，否则 BIL | 50% |
| 短线均值回归 | SPY/QQQ 在 200 日线上方且 RSI(2)<20 时买入对应 3 倍 ETF（UPRO/TQQQ），收盘高于 5 日线或满 10 天卖出 | 30% |
| 日内动量 | SPY 第一小时涨，则最后半小时做多，收盘平仓 | 0%（免费小时数据回测亏损，只单独回测） |
| 防御轮动 | 每月持有 TLT/GLD/BIL 中 6 个月动量最强者 | 20% |

组合刹车（回撤超过阈值时减半仓）和单策略止损代码都在，但回测显示它们降收益却几乎不降回撤，默认关闭；参数对比见 `run_portfolio.py` 输出的 variants 表。杠杆 ETF 上市前的历史用指数 ETF 合成（与真实基金日收益相关系数 0.996 以上）。

## IBKR 模拟盘

只连模拟账户：端口必须是 4002（IB Gateway 模拟）或 7497（TWS 模拟），账户号必须以 `DU` 开头，否则直接拒绝，代码里没有关闭这个保护的开关。账号密码只在 IB Gateway 里登录，不进代码。

一次性设置：
1. 打开 IB Gateway，选 **IB API** 和 **Paper Trading**，用模拟账户登录
2. Configure → Settings → API → Settings：勾选 Enable ActiveX and Socket Clients，取消 Read-Only API，端口确认是 4002，Trusted IPs 留 127.0.0.1
3. `cp .env.example .env`

每个交易日（纽约时间 15:45 前，盘前也可以）运行：

```bash
uv run python scripts/rebalance.py              # 预览：只读连接，列出要下的单
uv run python scripts/rebalance.py --execute    # 确认后下收盘价市价单（MOC）
uv run python scripts/rebalance.py --budget 10000   # 只用账户里的 1 万美元跑策略
```

信号用上一个完整交易日的收盘价算，订单在当天收盘竞价成交，和回测的时序一致。每次运行的记录存在 `logs/`。
