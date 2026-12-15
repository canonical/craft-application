.. |app| replace:: Craft Application
.. |app-command| replace:: <craft-app>
.. |artifact| replace:: artifact
.. |artifact-indefinite| replace:: an artifact

Cache packages with pkgproxy
============================

pkgproxy is a systemwide package caching proxy that keeps a local copy of the
apt packages, snaps, Go modules and LXD images your builds download, so the
next download comes from disk instead of the internet.

Compared to :doc:`reuse-packages-between-builds`, pkgproxy needs no dedicated
cache container and caches more than apt, including the LXD build images
themselves.

Requirements
------------

- pkgproxy installed on the machine that runs |app|:
  ``sudo snap install pkgproxy``
- LXD as the build provider
- Your user in the ``lxd`` group, as for any LXD build

Enable the integration
----------------------

pkgproxy is an opt-in configuration item. If |app| is installed as a snap,
enable it with ``snap set``; the snap's configure hook points the |app| LXD
project at pkgproxy immediately, without waiting for the next build:

.. code-block:: bash
    :substitutions:

    sudo snap set |app-command| pkgproxy=true

Otherwise, enable it with the ``CRAFT_PKGPROXY`` environment variable, and
the next build points the LXD project at pkgproxy before launching the build
environment:

.. code-block:: bash
    :substitutions:

    CRAFT_PKGPROXY=true |app-command| pack

The setup deletes stale base instances, so the next build takes longer while
they are created again with pkgproxy in place. It persists in the LXD
project: later builds use pkgproxy even without the environment variable.

To use a pkgproxy running on another machine instead, set the variable to
that machine's ``host:port`` address:

.. code-block:: bash
    :substitutions:

    CRAFT_PKGPROXY=192.168.1.10:3142 |app-command| pack

The fetch-service, when enabled with ``--enable-fetch-service``, supersedes
pkgproxy: when it is active, pkgproxy is skipped for that run.

Unset the option to undo the setup: with a snap install, ``snap unset``
(or setting it to ``false``) undoes the setup right away; otherwise the
next build without ``CRAFT_PKGPROXY`` undoes it. Only a setup applied by
|app| itself is undone; a setup applied by hand with ``pkgproxyctl`` is
left alone.

Check that it works
-------------------

After a build, run:

.. code-block:: bash

    pkgproxyctl stats

If the numbers grew, the build used pkgproxy.

Undo the setup
--------------

The undo described above covers setups applied by |app|. A setup applied by
hand can be removed the same way it was applied:

.. code-block:: bash
    :substitutions:

    pkgproxyctl setup lxd -undo -project |app-command| | sh
