.. _reference-services-extension:

Extension service
=================

The extension service registers project extensions and applies them to a
project's raw data.

Apps register extensions with ``ExtensionService.register()`` and apply them
in their ``ProjectService._app_preprocess_project()`` override by calling
``ExtensionService.apply_extensions()``. The platform is ``None`` when no
platform was selected.

Apps can add their own snippet sections by subclassing
:py:class:`~craft_application.extensions.Extension` and overriding ``apply()``.

API documentation
-----------------

.. autoclass:: craft_application.services.ExtensionService
    :members:

.. autoclass:: craft_application.extensions.Extension
    :members:

.. autofunction:: craft_application.extensions.merge_snippet
