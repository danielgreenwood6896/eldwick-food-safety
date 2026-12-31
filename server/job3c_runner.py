"""Run one private development scheduler tick; call periodically from a supervisor.

No email is sent. This process is not automatically installed or deployed.
"""
import sys
from datetime import datetime,timezone
from flask import g
from .core import create_app,db
from .management_reports import tick

def main():
    app=create_app()
    with app.app_context():
        g.app_db=app.config['DATABASE']
        instant=datetime.now(timezone.utc)
        print(tick(db(),instant))
        if '--deliver' in sys.argv:
            from .notification_delivery import dispatch,settings_from_env
            print(dispatch(db(),instant,settings_from_env()))

if __name__=='__main__':main()
