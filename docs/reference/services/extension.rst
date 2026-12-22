.. meta::
    :description: API reference for the ExtensionService and the Extension base class. In a craft app, extensions add parts and keys to a project before it's loaded.

.. py:currentmodule:: craft_application.services

.. _reference-ExtensionService:

``ExtensionService``
====================

The ``ExtensionService`` registers an application's extensions and applies them to
projects. An extension adds keys and parts to a project's raw data before the project
is rendered as a model.

An application uses extensions in three steps:

1. Register its extensions when it starts.
2. Apply the declared extensions when it pre-processes the project.
3. Optionally, add the ``extensions`` and ``expand-extensions`` commands.

Register extensions
-------------------

Register each extension with :py:meth:`ExtensionService.register` in the
application's startup function, next to where its services are registered. An
extension is registered by name, and its module is only imported when the extension
is used.

.. code-block:: python

    def create_app() -> craft_application.Application:
        register_services()
        craft_application.services.ExtensionService.register(
            "potion", "PotionExtension", module="witchcraft.extensions"
        )
        ...

The registered name must match the class's
:py:attr:`~craft_application.extensions.Extension.extension_name`, or using the
extension raises a :external+python:class:`ValueError`.

Apply extensions
----------------

Apply extensions in the project service's
:py:meth:`~craft_application.services.project.ProjectService._app_preprocess_project`
override:

.. code-block:: python

    @override
    def _app_preprocess_project(
        self, project, *, build_on, build_for, platform
    ) -> None:
        extension_service = self._services.get("extension")
        extension_service.apply_extensions(
            project,
            extension_service.get_declared_extensions(project),
            project_root=self.resolve_project_file_path().parent,
            platform=platform,
        )

:py:meth:`ExtensionService.apply_extensions` follows these rules:

- Extensions are applied in the order they're declared.
- An extension declared more than once is applied once, at its first position.
- Each extension sees the project as changed by the extensions before it.
- After all extensions are applied, the declarations are removed from the project,
  so they don't reach the project model.

By default, a project declares extensions in its top-level ``extensions`` key:

.. code-block:: yaml

    extensions:
      - potion

An application that declares extensions elsewhere, such as per app, overrides
:py:meth:`ExtensionService.get_declared_extensions` to return one ordered list of
names, and :py:meth:`ExtensionService.discard_declared_extensions` to remove the
declarations. An application that applies extensions in another order, such as
alphabetical, sorts the list in its ``get_declared_extensions()`` override.

Write an extension
------------------

An extension is a subclass of :py:class:`~craft_application.extensions.Extension`.
It must set ``extension_name`` and implement ``get_supported_bases()`` and
``is_experimental()``. It provides its changes as snippets:

.. list-table::
    :header-rows: 1

    * - Method
      - Merged into
    * - ``get_root_snippet()``
      - The root of the project.
    * - ``get_part_snippet()``
      - Each part already in the project.
    * - ``get_parts_snippet()``
      - The ``parts`` key, as new parts.

Snippets are merged with :py:func:`~craft_application.extensions.merge_snippet`,
where the project's values take precedence. A part that the project already defines
isn't replaced by a new part from the extension.

Applications add their own snippet types, such as Snapcraft's app snippet, by
subclassing ``Extension``, adding a ``get_*_snippet()`` method and overriding
:py:meth:`~craft_application.extensions.Extension.apply` to merge it with
:py:func:`~craft_application.extensions.merge_snippet_into`.

To add checks of its own, an extension overrides
:py:meth:`~craft_application.extensions.Extension._validate`.

Part names
~~~~~~~~~~

Each new part's name must be the extension name and the part name, joined by a
separator, such as ``potion.brewing``. Create these names with
:py:meth:`~craft_application.extensions.Extension.get_part_name`. The separator is
``.`` by default. Applications that need another separator, such as ``/`` on older
bases, override ``Extension._part_name_separator``.

Base checks
~~~~~~~~~~~

Supported bases and experimental status are both checked against
:py:attr:`~craft_application.extensions.Extension.project_base`:

- The base is the project's ``build-base`` if it's set, otherwise its ``base``.
- If the project has neither, the base checks are skipped.
- An extension must list every base it supports. An empty list means it supports no
  bases.

Applications that choose bases differently, such as from ``platforms``, override
``project_base``.

Experimental extensions
~~~~~~~~~~~~~~~~~~~~~~~

An extension is experimental on a base if its ``is_experimental()`` method returns
``True`` for that base. A project can only use it there if the
``enable_experimental_extensions`` configuration option is set, for example with the
``<APP>_ENABLE_EXPERIMENTAL_EXTENSIONS=1`` environment variable. If the application
has no config service, experimental extensions are disabled.

Extension commands
------------------

The extension commands aren't added by default. Applications that use extensions add
them with
:py:func:`~craft_application.commands.extensions.get_extensions_command_group`:

.. code-block:: python

    extensions = get_extensions_command_group()
    app.add_command_group(extensions.name, extensions.commands)

The group contains two commands:

- ``extensions`` lists the registered extensions with their supported and
  experimental bases.
- ``expand-extensions`` prints the project file with its extensions applied. It
  takes an optional ``--platform``. Other processing, such as grammar and variables,
  isn't applied.

API documentation
-----------------

.. vale off

.. autoclass:: ExtensionService
    :members:
    :member-order: bysource

.. autoclass:: craft_application.extensions.Extension
    :members:
    :private-members: _validate
    :member-order: bysource

.. autofunction:: craft_application.extensions.merge_snippet

.. autofunction:: craft_application.extensions.merge_snippet_into

.. autofunction:: craft_application.commands.extensions.get_extensions_command_group

.. autoclass:: craft_application.errors.ExtensionError

.. vale on
