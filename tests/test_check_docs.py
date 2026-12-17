"""scripts/check_docs.py: the documents name the right package and link to files that exist."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_docs", ROOT / "scripts" / "check_docs.py")
check_docs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_docs)


def test_an_install_command_for_the_wrong_package_is_found(tmp_path):
    doc = tmp_path / "README.md"
    doc.write_text('pip install "voxa[xtts]"\npip install "voxa-dub[xtts]"\n'
                   "uv tool install voxa-dub\nthe voxa command\n", encoding="utf-8")
    found = check_docs.check([doc], tmp_path)
    assert found == ["README.md:1: install `voxa-dub[...]`, not `voxa[...]`"]


def test_a_link_to_a_missing_file_is_found_and_others_are_not(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "USAGE.md").write_text("x", encoding="utf-8")
    doc = tmp_path / "README.md"
    doc.write_text("[usage](docs/USAGE.md#speech) [gone](docs/GONE.md) "
                   "[site](https://voxa.servoogle.com) [top](#top) [mail](mailto:a@b.c)\n",
                   encoding="utf-8")
    assert check_docs.check([doc], tmp_path) == [
        "README.md:1: link to docs/GONE.md, which isn't there"]


def test_the_repository_documents_pass():
    assert check_docs.check(check_docs.tracked()) == []
