import pytest

from mara import App, Mara


def test_app__deprecated_subclass_of_mara():
    with pytest.warns(DeprecationWarning, match="removed in version 2.3"):
        app = App()

    assert isinstance(app, Mara)
