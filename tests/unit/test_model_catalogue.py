from pathlib import Path

from roboz.cli import main as roboz_cli

from robozium import model_catalogue


def test_committed_providers_module_matches_generated_output(tmp_path):
    catalogue_dir = Path(model_catalogue.__file__).parent
    generated = tmp_path / "providers.py"
    exit_code = roboz_cli(
        ["inventory", "generate", "--path", str(catalogue_dir / "models.json"), "--output", str(generated)]
    )
    assert exit_code == 0
    committed = catalogue_dir / "providers.py"
    assert generated.read_text(encoding="utf-8") == committed.read_text(encoding="utf-8")
