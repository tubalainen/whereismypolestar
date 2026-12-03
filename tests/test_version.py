from app.version import app_version


def test_version_comes_from_pyproject(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\nversion = "1.2.3"\n', encoding="utf-8")
    assert app_version(path) == "1.2.3"


def test_version_is_dev_without_pyproject(tmp_path):
    assert app_version(tmp_path / "missing.toml") == "dev"
