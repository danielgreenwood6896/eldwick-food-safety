"""Local-only SQLite backup/restore utility; never uploads or overwrites files.

Backups contain all application data and must be protected as sensitive.
"""
import argparse
import os
import sqlite3
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent

def private_destination(value):
    path=Path(value).expanduser().resolve()
    if path==ROOT or ROOT in path.parents: raise ValueError('Destination must be outside the application repository')
    if not path.parent.is_dir(): raise ValueError('Destination directory must already exist')
    return path

def check(conn):
    rows=conn.execute('PRAGMA integrity_check').fetchall()
    if rows != [('ok',)]: raise ValueError('SQLite integrity check failed')
    if conn.execute('PRAGMA foreign_key_check').fetchone() is not None: raise ValueError('SQLite foreign key check failed')

def copy_verified(source,destination):
    src=Path(source).expanduser().resolve(); dest=private_destination(destination)
    if not src.is_file(): raise ValueError('Source database does not exist')
    if src==dest: raise ValueError('Source and destination must differ')
    # Reserve a new file with owner-only permissions; never overwrite a backup or live database.
    fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
    try:
        with sqlite3.connect(src.as_uri()+'?mode=ro',uri=True) as before, sqlite3.connect(dest) as after:
            check(before);before.backup(after);check(after)
        return {'path':str(dest),'completed_at_utc':datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),'integrity':'ok'}
    except Exception:
        dest.unlink(missing_ok=True);raise

def main():
    parser=argparse.ArgumentParser(description='Copy and verify a private SQLite backup or restore to a new path.')
    parser.add_argument('action',choices=['backup','restore'])
    parser.add_argument('source');parser.add_argument('destination')
    args=parser.parse_args()
    result=copy_verified(args.source,args.destination)
    print(f"{args.action} verified at {result['completed_at_utc']}: {result['path']}")

if __name__=='__main__':main()
