# DolphinDB 上游复评

论文和图的离线复现使用 `reproduce.py`。本页用于有课程数据库权限、需要复跑上游统计的组员。

## 依赖与授权数据

使用 README 的 Python 环境安装 `requirements-db.txt`。团队公共加载器使用与原评价相同的提交。

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-db.txt
git clone https://github.com/njychina2004/project.git .upstream/team
git -C .upstream/team checkout 59d2b6663d9f534d86b9888cfd68bdb6d38d924b
$env:DOLPHINDB_URL = "http://你的服务器:端口"
```

Python 取数脚本在终端交互读取账号和密码，也识别环境变量 `DOLPHINDB_USER` 与 `DOLPHINDB_PASSWORD`。数据库访问需要相应授权。

| 数据 | 路径及说明 |
| --- | --- |
| Level 2 行情与价格 | `dfs://demo_level2_stock_db` 的逐笔、快照与行情表，研究区间 2025-03 |
| 复权价格 | `dfs://cuhk_group2_preprocessed`。读取方法见团队 `backtest_five_day_factors.py` |
| 团队因子版本 | `dfs://cuhk_group2_factors/{bzy,njy,lc}` 的 `factor_values`，按 `factor_id` 和 `parameter_id` 查取 |
| BZY 日值与口径复核 | `dfs://cuhk_group2_BZY/国泰君安快照` 的 `快照日值`、`撤单` 库的 `cancel_daily`、`广发证券` 库的 `order_daily`、`口径复核` 库的 `snapshot_convention_daily_v2` |
| 本地授权缓存 | `backtest/output/flow5/{SH,SZ}/daily.parquet` 为分钟资金流派生底表，`private/guangfa_long_n1/2025-03-DD_{SH,SZ}.parquet` 为按市场交易日生成的长单成交股数派生值 |

资金流底表的服务端聚合由 `backtest/flow_daily.dos` 与 `backtest/collect_flow.py` 组织。对后者分别传入 `SH` 和 `SZ`。沪市委托恢复及核对见 `backtest/shanghai_engine_check.dos` 和 `backtest/shanghai_order_audit.dos`。长单笔数与成交股数核对见 `backtest/audit_guangfa_long_n1.py`。撤单、快照和口径复核分别使用 `cancel_daily.dos`、`gtja_snapshot.dos`、`convention_audit.dos`。这些研究脚本中有些提供提交服务器作业的入口，运行前应核对目标实例和写入路径。

## 复评顺序

在固定目标值与本地缓存就绪后，从仓库根目录依次运行。

```powershell
& .\.venv\Scripts\python.exe -X utf8 scripts/review_live_factor_roster.py
& .\.venv\Scripts\python.exe -X utf8 scripts/thesis_evaluate.py
& .\.venv\Scripts\python.exe -X utf8 scripts/thesis_exchange_comparison.py
```

候选重评写入 `outputs/team_live_5day_20261201/`，逐日分层、窗口对照和市场对照写入 `private/evaluation/`。复评脚本从冻结名单读取 50 项的参数版本，保存在 `private/evaluation/` 的股票日缓存可在重复计算时复用。如果数据库内容更新，应核对版本是否仍存在，并使用新目录启动复评。

离线构建的固定数据保存在 `data/`。复评后可对照其中的指标、日数、分层和秩相关。数据源改动或窗口变更应作为新版本留档。
