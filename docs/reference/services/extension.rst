.. meta::
    :description: API reference for the extension service, which registers project extensions and applies them to a project's raw data.

.. _reference-services-extension:

Extension service
=================

The extension service registers project extensions and applies them to a
project's raw data.

Each extension class sets its name in ``extension_name``, and apps register it
under that name with ``ExtensionService.register()``, giving the class's name and
module. Extensions are only imported when they're used. To apply extensions,
apps get the ordered list of declared extensions from
``ExtensionService.get_declared_extensions()`` and pass it to
``ExtensionService.apply_extensions()``, from their
``ProjectService._app_preprocess_project()`` override:

.. code-block:: python

    extension_service = self._services.get("extension")
    extension_service.apply_extensions(
        project,
        extension_service.get_declared_extensions(project),
        project_root=self.resolve_project_file_path().parent,
        platform=platform,
    )

Extensions are applied in the order they're declared in, and each extension is
applied once even if declared more than once. Every extension can change the
whole project. The platform passed to each extension is ``None`` when no
platform was selected.

By default, extensions are declared in the project's top-level ``extensions``
key. Extensions can see the declarations while they're applied, and
``apply_extensions()`` then removes them with
``ExtensionService.discard_declared_extensions()`` so they don't reach the
project model. Apps that declare extensions elsewhere override both
``get_declared_extensions()``, to flatten their declarations into one ordered
list, and ``discard_declared_extensions()``, to remove them. For example,
Snapcraft can return the names declared in each app's ``apps.<app>.extensions``,
in the order they first appear, and its extensions can check which apps declared
them.

Parts added by an extension are named ``<extension>.<part>``, as ``/`` isn't
allowed in part names on newer bases. Apps that need another separator override
``Extension._part_name_separator``.

An extension's supported bases and experimental status are checked against
``Extension.project_base``. This is the project's ``build-base`` if it has one,
otherwise its ``base``. For example, a project with ``base: bare`` and
``build-base: ubuntu@26.04`` is checked against ``ubuntu@26.04``. If the project
has neither, these checks are skipped. Extensions must list every base they
support in ``get_supported_bases()``.

This is deliberately minimal. Apps that choose their bases differently, such as
from the project's platforms, override ``project_base`` in their own extension
base class.

Apps that use extensions should declare the ``extensions`` key in their own
project model.

Extensions that are experimental on the project's base are only applied when the
``enable_experimental_extensions`` configuration option is set, for example with
the ``<APP>_ENABLE_EXPERIMENTAL_EXTENSIONS`` environment variable.

Apps can add their own snippet sections by subclassing
:py:class:`~craft_application.extensions.Extension`, adding a method for the new
snippet and overriding ``apply()`` to merge it with ``merge_snippet_into()``.

API documentation
-----------------

.. autoclass:: craft_application.services.ExtensionService
    :members:

.. autoclass:: craft_application.extensions.Extension
    :members:
    :private-members: _validate, _part_name_separator

.. autofunction:: craft_application.extensions.merge_snippet

.. autofunction:: craft_application.extensions.merge_snippet_into
