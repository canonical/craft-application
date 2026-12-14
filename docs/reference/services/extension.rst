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
the order they're declared in, each extension is applied once even if declared
more than once, and the declarations are removed from the project. The
platform passed to each extension is ``None`` when no platform was selected.

By default, extensions are declared in the project's top-level ``extensions``
key. Apps override ``ExtensionService._get_declared_extensions()`` to change
where extensions are declared or the order they're applied in. For example,
Rockcraft can sort the names to apply extensions alphabetically, and Snapcraft
can return the names declared in each app's ``apps.<app>.extensions``. Such
apps' extensions check which parts of the project declared them.

Parts added by an extension are named ``<extension>.<part>``, as ``/`` isn't
allowed in part names on newer bases. Apps that need another separator override
``Extension._part_name_separator``.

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
snippet and overriding ``apply()`` to merge it with ``merge_snippet_into()``.

API documentation
-----------------

.. autoclass:: craft_application.services.ExtensionService
    :members:
    :private-members: _get_declared_extensions

.. autoclass:: craft_application.extensions.Extension
    :members:
    :private-members: _validate, _part_name_separator

.. autofunction:: craft_application.extensions.merge_snippet

.. autofunction:: craft_application.extensions.merge_snippet_into
