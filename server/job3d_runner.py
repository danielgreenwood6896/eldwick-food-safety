"""Private independent scheduler worker; captures only, never sends email.

A supervisor may restart this process. The tick is idempotent for each outbox
key/report date. Missed whole days are NOT reconstructed by this worker.
"""
import argparse
import time
from datetime import datetime,timezone
from flask import g
from .core import create_app,db,dump,now,uid
from .management_reports import stamp,tick

def run_once(conn,instant):
    if instant.tzinfo is None:raise ValueError('Aware instant required')
    started=now()
    try:
        outcome=tick(conn,instant);state='success';detail=dump(outcome)
    except Exception as exc:
        state='failed';detail=dump({'error_type':type(exc).__name__})
        if conn.in_transaction:conn.rollback()
        conn.execute('INSERT INTO scheduler_runs(id,scheduled_at,started_at,finished_at,result,detail) VALUES(?,?,?,?,?,?)',(uid(),stamp(instant),started,now(),state,detail))
        raise
    conn.execute('INSERT INTO scheduler_runs(id,scheduled_at,started_at,finished_at,result,detail) VALUES(?,?,?,?,?,?)',(uid(),stamp(instant),started,now(),state,detail))
    return outcome

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once',action='store_true',help='Run once, then exit')
    parser.add_argument('--interval',type=int,default=60,help='Poll interval in seconds, minimum 10')
    args=parser.parse_args()
    if args.interval<10:parser.error('interval must be at least 10 seconds')
    app=create_app()
    with app.app_context():
        g.app_db=app.config['DATABASE']
        while True:
            try: print(run_once(db(),datetime.now(timezone.utc)),flush=True)
            except Exception as exc: print('Scheduler tick failed: '+type(exc).__name__,flush=True)
            if args.once:break
            time.sleep(args.interval)

if __name__=='__main__':main()
