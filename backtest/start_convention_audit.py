"""在 DolphinDB 端启动撤单和快照口径复核。"""

import argparse
from datetime import datetime
from pathlib import Path

from formation_10d import CANCEL_DB, SNAP_DB
from publish_research import open_session
from run_cancel import prices


HERE = Path(__file__).resolve().parent
TARGET = 'dfs://cuhk_group2_BZY/口径复核'
FAMILIES = {'cancel': ('saCancelCollect', CANCEL_DB), 'snapshot': ('saSnapshotCollect', SNAP_DB)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('family', choices=FAMILIES)
    args = parser.parse_args()
    function, source = FAMILIES[args.family]
    _, days = prices()
    stamp = datetime.now().strftime('%m%d_%H%M%S')
    job = f'bzy_conventions_{args.family}_{stamp}'
    with open_session() as db:
        for name in ('gtja_snapshot_evaluation.dos', 'cancel_daily.dos', 'convention_audit.dos'):
            db.run((HERE / name).read_text(encoding='utf-8'))
        db.upload(dict(saPath=TARGET, saSourcePath=source, saDaysText=list(days.strftime('%Y-%m-%d')), saJob=job))
        db.run('saDays=date(saDaysText)')
        if args.family == 'cancel':
            pilot = db.run('saCancelDaily(2025.03.03,"SZ",`000001.SZ`000002.SZ,loadTable(saSourcePath,"cancel_daily"))')
        else:
            pilot = db.run('saSnapshotDaily(2025.03.03,"SZ",`000001.SZ`000002.SZ,loadTable(saSourcePath,"快照日值"))')
        if len(pilot) != 2:
            raise ValueError('试算未覆盖两只样本股')
        if args.family == 'snapshot' and not pilot.filter(regex=r'^alt_(ask|bid)').notna().all().all():
            raise ValueError('快照斜率反向试算出现空值')
        print(pilot.to_string(index=False), flush=True)
        submitted = db.run(f'''
            if(!existsDatabase(saPath)){{database(saPath,VALUE,saDays,engine="TSDB")}}
            submitJob(saJob,"BZY formula convention comparison",{function},saPath,saSourcePath,saDays)
        ''')
        print(f'{TARGET} 作业 {submitted}', flush=True)


if __name__ == '__main__':
    main()
