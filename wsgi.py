"""WSGI entry point for a production server."""

from app import create_app

app = create_app()

