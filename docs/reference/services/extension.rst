.. meta::
    :description: API reference for the extension service, which registers project extensions and applies them to a project's raw data.

.. _reference-services-extension:

Extension service
=================

The extension service registers project extensions and applies them to a
project's raw data.

Apps register extensions with ``ExtensionService.register()``. To apply them,
apps call ``ExtensionService.apply_extensions()`` from their
``ProjectService._app_preprocess_project()`` override. Extensions are applied in
alphabetical order, each extension is applied once even if declared more than
once, and the ``extensions`` key is removed from the project. The
platform passed to each extension is ``None`` when no platform was selected.

An extension's supported bases and experimental status are checked against the
project's ``base``, not its ``build-base``, so an extension that supports
``bare`` can be used in a ``bare`` project.

Apps that use extensions should declare the ``extensions`` key in their own
project model.

Extensions that are experimental on the project's base are only applied when the
``enable_experimental_extensions`` configuration option is set, for example with
the ``<APP>_ENABLE_EXPERIMENTAL_EXTENSIONS`` environment variable.

Apps can add their own snippet sections by subclassing
:py:class:`~craft_application.extensions.Extension`, adding a method for the new
snippet and overriding ``apply()``.

API documentation
-----------------

.. autoclass:: craft_application.services.ExtensionService
    :members:

.. autoclass:: craft_application.extensions.Extension
    :members:
    :private-members: _validate

.. autofunction:: craft_application.extensions.merge_snippet

.. autofunction:: craft_application.extensions.get_project_base
