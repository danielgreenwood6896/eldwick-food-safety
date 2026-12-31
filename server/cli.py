"""Private operator bootstrap. Never run with real data until security review."""
import getpass
import os
import sqlite3
from .core import bootstrap, create_app

def main():
    app=create_app()
    print('Create the FIRST administrator in an empty database. No defaults are supplied.')
    email=input('Email: ').strip(); name=input('Display name: ').strip()
    password=getpass.getpass('Password (at least 12 characters): ')
    confirm=getpass.getpass('Repeat password: ')
    if password!=confirm: raise SystemExit('Passwords do not match; no user created.')
    conn=sqlite3.connect(app.config['DATABASE'],isolation_level=None)
    try: bootstrap(conn,email,name,password)
    finally: conn.close()
    print('Administrator created. Keep database, backups and operator access private.')

if __name__=='__main__': main()
