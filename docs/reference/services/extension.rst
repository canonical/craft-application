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
once, and the declarations are removed from the project. The
platform passed to each extension is ``None`` when no platform was selected.

By default, extensions are declared in the project's top-level ``extensions``
key. Apps that declare them elsewhere, such as Snapcraft's per-app
``apps.<app>.extensions``, override
``ExtensionService._get_declared_extensions()``. It returns each declared
extension's targets, such as the apps that declared it, which the extension
receives as its ``targets`` attribute.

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
    :private-members: _get_declared_extensions

.. autoclass:: craft_application.extensions.Extension
    :members:
    :private-members: _validate

.. autofunction:: craft_application.extensions.merge_snippet

.. autofunction:: craft_application.extensions.get_project_base
