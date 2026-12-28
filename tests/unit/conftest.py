import pytest

from robozium.analytics.database.connection import evaluation_sources, identifier


@pytest.fixture(scope="session")
def outputs():
    for source in evaluation_sources():
        if {"conversation_id", "model_name", "reprompts", "output_rejected"}.issubset(source.columns):
            return identifier(source.name)
    pytest.fail("No source of evaluated model outputs")
