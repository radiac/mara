============
Contributing
============

Contributions are welcome, preferably via pull request. Check the github issues and to
see what needs work.

If you have an idea for a new feature, it's worth opening a new ticket to discuss
whether it's suitable for the project, or would be better as a separate pacakge.


Installing
==========

The easiest way to work on Mara is to fork the project on github, clone it, then use
`uv <https://docs.astral.sh/uv/>`_ to install it with its development dependencies::

    git clone git@github.com:USERNAME/mara.git
    cd mara
    uv sync --group dev
    uv run pre-commit install

(replacing ``USERNAME`` with your username).

This installs Mara in editable mode along with the testing and linting tools.


Testing
=======

It is greatly appreciated when contributions come with tests, and they will lead to a
faster merge and release of your work.

Use ``pytest`` to run the tests::

  uv run pytest

These will also generate a ``coverage`` HTML report.


Code style
==========

Use `ruff <https://docs.astral.sh/ruff/>`_ for formatting and linting.

The pre-commit hooks will run it for you; to run it by hand::

  uv run ruff check --fix
  uv run ruff format


Documentation
=============

Build the documentation with::

  uv run --group docs sphinx-build -b html docs docs/_build/html
