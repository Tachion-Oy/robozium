import sqlite3
from contextlib import closing

import pytest

from robozium.analytics.database.connection import (
    create_indexes_and_views,
    create_tables,
    evaluation_sources,
    identifier,
)


@pytest.fixture(scope="session")
def outputs():
    with closing(sqlite3.connect(":memory:")) as db:
        create_tables(db)
        create_indexes_and_views(db)
        for name, _, _ in evaluation_sources():
            columns = {row[1] for row in db.execute("SELECT * FROM pragma_table_info(?)", (name,))}
            if {"conversation_id", "model_name", "reprompts", "output_rejected"} <= columns:
                return identifier(name)
    pytest.fail("No source of evaluated model outputs")
