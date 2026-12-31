"""WSGI entry point. Explicit FOOD_HUB_DB is required."""
from .core import create_app
application=create_app()
