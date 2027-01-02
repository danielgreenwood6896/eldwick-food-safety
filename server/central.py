"""Serve only the explicit central development UI assets; never expose the repo."""
from pathlib import Path
from flask import Blueprint, abort, current_app, make_response, send_file

central = Blueprint('central', __name__)
ROOT = Path(__file__).resolve().parent.parent
ASSETS = {
    'app.css': ROOT / 'css' / 'app.css',
    'central.css': ROOT / 'css' / 'central.css',
    'central.js': ROOT / 'js' / 'central.js',
    'eldwick-logo.webp': ROOT / 'eldwick-logo.webp',
}

def response(path, demo=False):
    if demo:
        html = path.read_text(encoding='utf-8')
        result = make_response(html.replace('<body>', '<body data-demo-read-only="true">', 1))
    else:
        result = send_file(path, conditional=False)
    result.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    return result

@central.get('/central')
def central_page():
    return response(ROOT / 'central.html', demo=bool(current_app.config.get('DEMO_READ_ONLY')))

@central.get('/central-assets/<name>')
def central_asset(name):
    path = ASSETS.get(name)
    if path is None:
        abort(404)
    return response(path)
