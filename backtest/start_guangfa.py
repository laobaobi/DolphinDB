"""启动服务器批作业。终端退出后，作业继续运行。"""
import argparse
from pathlib import Path
from datetime import datetime
from publish_research import open_session

ROOT = Path(__file__).resolve().parent
GF = "dfs://cuhk_group2_BZY/广发证券"
MOD = "dfs://cuhk_group2_BZY/新改造"


def main(start):
    with open_session() as db:
        db.upload({"gfPath":GF,"modPath":MOD})
        for name in ("shanghai_engine_check.dos","flow_daily.dos","guangfa.dos","guangfa_run.dos"):
            db.run((ROOT/name).read_text(encoding="utf8"))
        for market,syms,ch in [('SZ','["000001.SZ","000002.SZ"]',0),('SH','["600000.SH"]',5)]:
            sample=db.run(f'gfBatch(2025.03.03,{syms},"{market}",{ch})')
            print(sample.to_string(index=False),flush=True)
        if not start:
            return
        db.run('if(!existsDatabase(modPath)){database(modPath,VALUE,schema(database(gfPath)).partitionSchema,engine="TSDB")}')
        db.run('gfDays=exec distinct trade_date from loadTable("dfs://demo_level2_stock_db","snapshot") where security_id="000001.SZ",trade_date between 2025.03.03:2025.03.31 order by trade_date')
        assert db.run('size(gfDays)')==21
        tag=datetime.now().strftime("%m%d%H%M%S")
        # 单一作业顺序处理两个市场，以免同时创建同名结果表。
        db.run('def gfBoth(days,p1,p2){gfRun("SZ",days,p1,p2);gfRun("SH",days,p1,p2)}')
        job=db.run(f'submitJob("gf5_{tag}","GF group2 order research",gfBoth,gfDays,gfPath,modPath)')
        print("JOB",job,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start",action="store_true")
    main(parser.parse_args().start)
