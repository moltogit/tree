"""Uvicorn entrypoint: uvicorn tree_app.infrastructure.http.main:app."""

from tree_app.infrastructure.http import create_app

app = create_app()
