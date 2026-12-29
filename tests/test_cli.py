import sys

import pytest

from mara import Mara
from mara.cli import find_target, load_app, main
from mara.exceptions import TargetError


@pytest.fixture
def project(tmp_path, monkeypatch):
    """
    An empty folder which scripts and packages can be imported from

    Anything imported from it is forgotten afterwards.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "modules", dict(sys.modules))
    monkeypatch.setattr(sys, "argv", ["mara"])
    return tmp_path


def write_app(path):
    path.write_text("from mara import Mara\n\napp = Mara()\n")


def test_find_target__script__finds_script(project):
    write_app(project / "myscript.py")

    assert find_target("myscript.py") == project / "myscript.py"


def test_find_target__script_without_extension__finds_script(project):
    write_app(project / "myscript.py")

    assert find_target("myscript") == project / "myscript.py"


def test_find_target__package__finds_package(project):
    (project / "mypackage").mkdir()
    (project / "mypackage" / "__init__.py").touch()

    assert find_target("mypackage/") == project / "mypackage"


def test_find_target__directory_without_init__raises(project):
    (project / "mypackage").mkdir()

    with pytest.raises(TargetError, match="Cannot find mypackage"):
        find_target("mypackage")


def test_load_app__script__returns_instance(project):
    write_app(project / "myscript.py")

    assert isinstance(load_app("myscript"), Mara)


def test_load_app__script_in_folder__can_import_its_neighbours(project):
    (project / "sub").mkdir()
    (project / "sub" / "helper.py").write_text("NAME = 'helper'\n")
    (project / "sub" / "myscript.py").write_text(
        "from mara import Mara\nimport helper\n\napp = Mara()\n"
    )

    assert isinstance(load_app("sub/myscript.py"), Mara)


def test_load_app__script_is_not_main__guarded_run_does_not_start(project):
    (project / "myscript.py").write_text(
        "from mara import Mara\n\napp = Mara()\n\n"
        "if __name__ == '__main__':\n    raise SystemExit('ran')\n"
    )

    assert isinstance(load_app("myscript"), Mara)


def test_load_app__package__finds_instance_in_init(project):
    (project / "mypackage").mkdir()
    write_app(project / "mypackage" / "__init__.py")

    assert isinstance(load_app("mypackage"), Mara)


def test_load_app__package_with_mara_name__finds_instance_there(project):
    (project / "mypackage").mkdir()
    (project / "mypackage" / "__init__.py").write_text(
        "__mara__ = 'mypackage.server'\n"
    )
    write_app(project / "mypackage" / "server.py")

    assert isinstance(load_app("mypackage"), Mara)


def test_load_app__mara_with_name__finds_named_instance(project):
    (project / "mypackage").mkdir()
    (project / "mypackage" / "__init__.py").write_text(
        "__mara__ = 'mypackage.server:second'\n"
    )
    (project / "mypackage" / "server.py").write_text(
        "from mara import Mara\n\nfirst = Mara()\nsecond = Mara()\n"
    )

    assert load_app("mypackage") is load_app("mypackage:second")
    assert load_app("mypackage:first") is not load_app("mypackage")


def test_load_app__name_in_target__finds_named_instance(project):
    (project / "myscript.py").write_text(
        "from mara import Mara\n\nfirst = Mara()\nsecond = Mara()\n"
    )

    assert load_app("myscript:second") is not load_app("myscript:first")


def test_load_app__name_not_found__raises(project):
    (project / "myscript.py").write_text(
        "from mara import Mara\n\napp = Mara()\nvalue = 1\n"
    )

    with pytest.raises(TargetError, match="No Mara instance named other"):
        load_app("myscript:other")
    with pytest.raises(TargetError, match="No Mara instance named value"):
        load_app("myscript:value")


def test_load_app__no_instance__raises(project):
    (project / "myscript.py").write_text("value = 1\n")

    with pytest.raises(TargetError, match="No Mara instance found in myscript"):
        load_app("myscript")


def test_load_app__two_instances__raises_with_names(project):
    (project / "myscript.py").write_text(
        "from mara import Mara\n\nfirst = Mara()\nsecond = Mara()\n"
    )

    with pytest.raises(TargetError, match="first, second"):
        load_app("myscript")


def test_load_app__same_instance_under_two_names__returns_it(project):
    (project / "myscript.py").write_text(
        "from mara import Mara\n\napp = Mara()\napplication = app\n"
    )

    assert isinstance(load_app("myscript"), Mara)


def test_main__no_arguments__shows_usage(capsys):
    assert main([]) == 2
    assert "Usage" in capsys.readouterr().out


def test_main__help__shows_usage(capsys):
    assert main(["--help"]) == 0
    assert "Usage" in capsys.readouterr().out


def test_main__run_missing_target__fails(project, capsys):
    assert main(["run", "nonexistent"]) == 2
    assert "Cannot find nonexistent" in capsys.readouterr().err


def test_main__run__passes_arguments_to_script(project):
    (project / "myscript.py").write_text(
        "import sys\nfrom mara import Mara\n\n"
        "app = Mara()\napp.run = lambda: None\nARGV = sys.argv\n"
    )

    assert main(["run", "myscript", "--port", "1"]) == 0
    assert sys.modules["myscript"].ARGV == ["myscript", "--port", "1"]


def test_main__angel_missing_target__fails(project, caplog):
    assert main(["angel", "nonexistent"]) == 2
    assert "Cannot find nonexistent" in caplog.text
