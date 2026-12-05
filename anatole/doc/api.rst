API
===

The package exports the model, the file functions and the exports:

.. code-block:: python

   from anatole import Acronym, Group, Notation, NotationSet, Rendered, Style, Translated
   from anatole import export, load, save

Model
-----

.. automodule:: anatole.model

Types
-----

.. automodule:: anatole.typing

Notation files
--------------

.. automodule:: anatole.io

Exports
-------

.. automodule:: anatole.export
   :members: SUFFIXES, export, language_of, to_text

.. automodule:: anatole.export.latex

.. automodule:: anatole.export.typst

.. automodule:: anatole.export.office

LaTeX import
------------

.. automodule:: anatole.latex_import

Pandoc
------

.. automodule:: anatole.pandoc

Preview
-------

.. automodule:: anatole.preview

Command line
------------

.. automodule:: anatole.cli

Graphical interface
-------------------

.. automodule:: anatole.gui

.. automodule:: anatole.gui.form

.. automodule:: anatole.gui.app

.. automodule:: anatole.gui.groups

.. automodule:: anatole.gui.prompts

Logging
-------

.. automodule:: anatole.logging
