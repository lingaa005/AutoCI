from typer.testing import CliRunner

from autoci import __version__
from autoci.cli import app

runner = CliRunner()


def test_cli_version():
    res = runner.invoke(app, ["version"])
    assert res.exit_code == 0
    assert __version__ in res.stdout


def test_cli_help_lists_six_stage_pipeline():
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    assert "6-stage" in res.stdout
    assert "7-stage" not in res.stdout


def test_cli_doctor_runs():
    res = runner.invoke(app, ["doctor"])
    assert res.exit_code == 0
    assert "python" in res.stdout.lower()