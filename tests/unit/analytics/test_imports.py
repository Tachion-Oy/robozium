"""Check analytics entry points in isolation from the test collection imports."""

import subprocess
import sys


def test_fact_writer_loads_before_the_transform_package():
    subprocess.run(
        [sys.executable, "-c", "from robozium.analytics.load.facts import insert_facts"],
        check=True,
    )
