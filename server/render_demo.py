"""Render entry point for the isolated fictional-only read-only demo."""

import os
import sqlite3
from pathlib import Path

from argon2 import PasswordHasher

from .core import create_app
from .demo import create_demo


def password_for(name):
    value = os.environ.get(f'{name}_DEMO_PASSWORD')
    if not isinstance(value, str) or len(value) < 12 or len(value) > 256:
        raise RuntimeError(f'{name}_DEMO_PASSWORD must contain 12-256 characters')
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
            conn.execute(
                'UPDATE users SET password_hash=? WHERE email=? AND role=? AND display_name=?',
                (hasher.hash(password), email, 'eho', name + ' (demo)'),
            )
    return database


database = prepare_demo(os.environ.get('RENDER_DEMO_DIR', '/tmp/eldwick-v2i-readonly-demo'))
application = create_app({'DATABASE': str(database), 'DEMO_READ_ONLY': True})
