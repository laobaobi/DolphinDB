# 沪深 A 股 Level 2 交易行为因子研究

本仓库存档 50 项因子的论文终稿、因子簇图、公式、绘图与组稿代码，以及生成这两个成品所需的固定评价数据。因子按交易行为归入 16 簇，共 16 个原生因子和 34 个改造因子。

- [论文终稿（Word）](artifacts/沪深A股Level2交易行为因子研究_金融学解读修订版.docx)
- [50 项因子簇高清图（PNG）](artifacts/50因子簇_原名与论文名.png)

## 从固定研究数据重建论文和图

已验证的环境为 Windows 11、64 位 Python 3.12。系统安装 TeX Live 和 Poppler，并确保在同一终端能运行 `pdflatex --version` 和 `pdftoppm -v`。TeX Live 需要 `amsmath`、`amssymb` 和 `geometry`。绘图读取 Windows 自带的微软雅黑常规、微软雅黑粗体与 Consolas（`msyh.ttc`、`msyhbd.ttc`、`consola.ttf`）。字体在其他目录时，通过 `LEVEL2_FONT_DIR` 指定。带 `--word` 的构建还需要本机桌面版 Microsoft Word。

```powershell
git clone https://github.com/laobaobi/DolphinDB.git
cd DolphinDB
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -X utf8 reproduce.py --selection --word
```

结果写入 `build/`。其中包括金融学解读修订版 Word、50 项因子簇 PNG 和排版检查用 PDF。归档的原始成品位于 `artifacts/`。

- `--selection` 从固定的 73 个候选版本指标和秩相关矩阵重跑筛选，输出到 `build/selection/`。论文始终使用已确认的 50 项清单，以保持原稿一致。
- 省略 `--word` 也可生成正文、图、公式和表格齐全的 DOCX。目录是 Word 字段，页码可在 Word 中更新。使用 `--word` 会自动刷新目录、另存排版预览 PDF。
- 构建完成时，程序对照归档成品检查论文正文、表格、内嵌图数量、簇图尺寸和像素，并报告字节相同的内嵌图片数。字体渲染、TeX 或 Word 版本差异可影响图片像素和分页。DOCX 打包时间等元数据也会随构建变化。

这一步直接使用仓库中的汇总数据，无需连接 DolphinDB。第五章的市场与窗口对照使用归档的配对统计。

## 输入、代码与输出

| 目录或文件 | 内容 |
| --- | --- |
| `data/team_live_5day_20261201/` | 统一复评的 73 个候选配置、秩相关及共同评价日数 |
| `data/level2_factor_lineage_live_20261201/` | 入选 50 项的顺序、版本、构造及指标，和 50×50 秩相关矩阵 |
| `data/evaluation/` | 750 条因子日分层记录、五日与十日配对结果、沪深市场对照及价格覆盖日志 |
| `data/bzy_github_20261128/`、`data/guangfa_long_n1/` | 原名索引、广发长单成交股数版的参数标识 |
| `data/omml/` | 组稿中间步骤使用的 Word 公式 XML。最终公式由 LaTeX 源码重新编译 |
| `scripts/thesis_factors.py`、`scripts/thesis_latex_formulas.py`、`scripts/thesis_financial_readings.py` | 论文名、公式与最终金融学解读 |
| `scripts/thesis_factor_charts.py`、`scripts/draw_thesis_factor_name_chart.py` | 分层收益图、原生因子相关性热力图及独立因子簇图 |
| `scripts/build_level2_factor_thesis.py`、`scripts/revise_thesis_formulas.py`、`scripts/revise_thesis_financial_readings.py` | Word 组稿、公式替换及最终解读写入 |
| `backtest/` 与 `scripts/*evaluate*.py` | BZY 底层计算、取数和评价脚本。依赖见 [数据库复评说明](docs/database.md) |

## 数据与评价口径

研究样本为 2025 年 3 月沪深 A 股的 21 个交易日。五日信号使用截至 T 日收盘的五个交易日，以 T+1 收盘至 T+2 收盘的后复权收益评价，共 15 个可评价信号日。十日对照在共同信号日和共同股票上重排，市场对照固定收益标签并在各股票池独立排序。Rank IC 使用日度截面 Spearman 相关，ICIR 为日度 Rank IC 均值除以样本标准差，表中普通 t 值使用 ICIR 乘以有效天数的平方根。Q5−Q1 是最高分组与最低分组的等权收益差。

因子簇图使用“原名（论文名）”格式，原中文名缺失的条目列原数据库编号。成员与参数版本可在论文附录的索引中核对。因子筛选和结果均来自同一短样本。

## 需访问数据库的复评

[数据库复评说明](docs/database.md)列出数据表、上游团队代码版本和本地缓存要求。GitHub 只随附已汇总的研究输入，逐笔行情、单股因子值与数据库账号密码在有权限的环境中另行取得。
