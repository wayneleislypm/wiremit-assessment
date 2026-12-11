import os

import psycopg
from psycopg.rows import DictRow, dict_row


def connect() -> psycopg.Connection[DictRow]:
    """Open a database connection for use in a transaction context manager."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise psycopg.OperationalError("DATABASE_URL is not configured")
    return psycopg.connect(database_url, connect_timeout=3, row_factory=dict_row)
