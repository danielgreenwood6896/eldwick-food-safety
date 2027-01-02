"""Render entry point for the isolated fictional-only read-only demo."""

import logging
import os
import sqlite3
from pathlib import Path

from argon2 import PasswordHasher

from .core import create_app
from .demo import create_demo

log = logging.getLogger(__name__)


def password_for(name):
    variable = f'{name}_DEMO_PASSWORD'
    raw = os.environ.get(variable, '')
    # Values pasted into a hosting dashboard can carry invisible spaces or newlines.
    value = raw.strip()
    if len(value) < 12 or len(value) > 256:
        raise RuntimeError(f'{variable} must contain 12-256 characters')
    if value != raw:
        log.warning('%s had surrounding spaces or newlines; they were ignored', variable)
    if value[0] == value[-1] and value[0] in '\'"':
        log.warning('%s is wrapped in quotation marks; the marks are part of the password', variable)
    return value


def prepare_demo(directory):
    directory = Path(directory).resolve()
    database = directory / 'demo.sqlite3'
    if not database.is_file():
        if directory.exists() and directory.is_dir():
            if any(directory.iterdir()) and not (directory / 'demo.sqlite3').exists():
                raise RuntimeError('Render demo directory is occupied and is not an isolated demo database')
            if not any(directory.iterdir()):
                directory.rmdir()
        create_demo(directory)

    marlon_password = password_for('MARLON')
    louisa_password = password_for('LOUISA')
    if marlon_password == louisa_password:
        raise RuntimeError('Marlon and Louisa demo passwords must be separate')

    hasher = PasswordHasher()
    with sqlite3.connect(database) as conn:
        marker = conn.execute('SELECT marker FROM fictional_demo_marker').fetchall()
        if marker != [('fictional-only-v1',)]:
            raise RuntimeError('Invalid fictional demo database marker')
        for name, password in (
            ('Marlon', marlon_password),
            ('Louisa', louisa_password),
        ):
            email = name.lower() + '-demo@example.test'
            updated = conn.execute(
                'UPDATE users SET password_hash=? WHERE email=? AND role=? AND display_name=?',
                (hasher.hash(password), email, 'eho', name + ' (demo)'),
            )
            if updated.rowcount != 1:
                raise RuntimeError(f'{name} demo account is missing from the demo database')
    return database


database = prepare_demo(os.environ.get('RENDER_DEMO_DIR', '/tmp/eldwick-v2i-readonly-demo'))
application = create_app({'DATABASE': str(database), 'DEMO_READ_ONLY': True})
