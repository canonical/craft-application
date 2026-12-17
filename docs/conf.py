import datetime
import os
import textwrap

# Configuration for the Sphinx documentation builder.
# All configuration specific to your project should be done in this file.
#
# A complete list of built-in Sphinx configuration values:
# https://www.sphinx-doc.org/en/master/usage/configuration.html
#
# The Sphinx Stack uses the Canonical Sphinx theme to keep all documentation consistent
# and on brand:
# https://github.com/canonical/canonical-sphinx


#######################
# Project information #
#######################

# Project name
project = "Craft Application"

# Author name; used in the default copyright statement in the page footer
author = "Canonical Ltd."

# Format the product name + version for the TOC and HTML title
# When the product begins versioning, uncomment this block
# release = <starcraft>.__version__
# if ".post" in release:
#     release = "dev"
# else:
#     major, minor, *_ = release.split(".")
#     release = f"{major}.{minor}"

# The year in the copyright statement
copyright = f"2023-{datetime.date.today().year}"

# Documentation website URL
ogp_site_url = "https://canonical-craft-application.readthedocs-hosted.com/"

# Preview name of the documentation website
ogp_site_name = project

# Preview image URL
ogp_image = "https://assets.ubuntu.com/v1/253da317-image-document-ubuntudocs.svg"

# Product favicon; shown in bookmarks, browser tabs, etc.
# html_favicon = '_dev/_static/favicon.png'

# Dictionary of values to pass into the Sphinx context for all pages:
# https://www.sphinx-doc.org/en/master/usage/configuration.html#confval-html_context
html_context = {
    # Product page URL; can be different from product docs URL
    "product_page": "github.com/canonical/craft-application",
    # Product tag image; the orange part of your logo, shown in the page header
    # 'product_tag': '_static/tag.png',
    "discourse": "",
    # Your Mattermost channel URL
    "mattermost": "",
    # Your Matrix channel URL
    "matrix": "https://matrix.to/#/#starcraft-development:ubuntu.com",
    # Your documentation GitHub repository URL
    "github_url": "https://github.com/canonical/craft-application",
    # Docs branch in the repo; used in links for viewing the source files
    "repo_default_branch": "main",
    # Docs location in the repo; used in links for viewing the source files
    "repo_folder": "/docs/",
    # List contributors on individual pages
    "display_contributors": False,
    # Required for feedback button
    "github_issues": "enabled",
    # Passes the top-level 'author' value to the theme
    "author": author,
    # Documentation license information
    "license": {
        "name": "LGPL-3.0",
        "url": "https://github.com/canonical/craft-application/blob/main/LICENSE",
    },
}

#html_extra_path = []

# Enable the edit button on pages
html_theme_options = {
  'source_edit_link': "https://github.com/canonical/craft-application",
}

# The project slug passed to the sphinx-notfound-page extension
slug = "craft-application"


#########################
# Sitemap configuration #
#########################

# Use RTD canonical URL to ensure duplicate pages have a specific canonical URL
html_baseurl = os.environ.get("READTHEDOCS_CANONICAL_URL", "/")

# sphinx-sitemap uses html_baseurl to generate the full URL for each page:
sitemap_url_scheme = '{link}'

# Include `lastmod` dates in the sitemap:
# sitemap_show_lastmod = True

# Exclude generated pages from the sitemap:
sitemap_excludes = [
    "404/",
    "genindex/",
    "search/",
]


################################
# Template and asset locations #
################################

html_static_path = ["_static"]
templates_path = ["_templates"]


#############
# Redirects #
#############

rediraffe_redirects = "redirects.txt"

# Strips '/index.html' from destination URLs when building with 'dirhtml'
rediraffe_dir_only = True

############################
# sphinx-llm configuration #
############################

# This description is included in llms.txt to provide some initial context for your
# product docs. Prefer reusing the first sentence of your home page (docs/index.rst)
# here, so the description stays in sync with the home page.
# If your home page does not have a sentence that works as a description yet, you can
# write one in the form "This is the documentation for <product name>, <summary>".
# Do not maintain a second, hand-authored description alongside the home page:
# it will drift from the home page over time.
llms_txt_description = textwrap.dedent(
    """\
    This is the documentation for Craft Application, the base library for all
    Starcraft applications.
    """
)

# The base URL for references built by sphinx-markdown-builder.
if os.environ.get("READTHEDOCS"):
    markdown_http_base = html_baseurl

###########################
# Link checker exceptions #
###########################

# A regex list of URLs that are ignored by 'make linkcheck'
linkcheck_anchors_ignore = [
    "#",
    ":",
    r"https://github\.com/.*",
]
linkcheck_ignore = [
    # Ignore releases, since we'll include the next release before it exists.
    r"^https://github.com/canonical/[a-z]*craft[a-z-]*/releases/.*",
    # Entire domains to ignore due to flakiness or issues
    r"^https://www.gnu.org/",
    r"^https://crates.io/",
    r"^https://([\w-]*\.)?npmjs.org",
    r"^https://rsync.samba.org",
    r"^https://ubuntu.com",
    r"^https://matrix.to/#",
    r"^https://gitlab.gnome.org",
]

# Give linkcheck multiple tries on failure
linkcheck_retries = 20

# Report timeouts as 'timeout' instead of 'broken'
linkcheck_report_timeouts_as_broken = False


########################
# Configuration extras #
########################

# Custom Sphinx extensions; see
# https://www.sphinx-doc.org/en/master/usage/extensions/index.html
# NOTE: The canonical_sphinx extension is required for the starter pack.
extensions = [
    "canonical_sphinx",
    "notfound.extension",
    "sphinx_design",
    "sphinx_rerediraffe",
    # "sphinx_tabs.tabs",
    # "sphinxcontrib.jquery"
    "sphinxext.opengraph",
    # "sphinx_config_options",
    # "sphinx_contributor_listing",
    # "sphinx_filtered_toctree",
    "sphinx_llm.txt",
    "sphinx_related_links",
    "sphinx_roles",
    "sphinx_terminal",
    # "sphinx_ubuntu_images",
    # "sphinx_youtube_links",
    # "sphinxcontrib.cairosvgconverter",
    # "sphinx_last_updated_by_git",
    "sphinx.ext.intersphinx",
    "sphinx_sitemap",
    # Custom Craft extensions
    "pydantic_kitbash",
    "sphinx.ext.autodoc",
    "sphinx.ext.doctest",
    "sphinx.ext.viewcode",
    "sphinx_substitution_extensions",
]

# Excludes files or directories from processing
exclude_patterns = [
    "README.md",  # Docs README
    # Common docs
    "common/README.md",
    "common/craft-application/how-to-guides/build-remotely.rst",
    "common/craft-application/how-to-guides/pack-a-pro-artifact.rst",
    "common/craft-application/how-to-guides/reuse-packages-between-builds.rst",
    "common/craft-application/how-to-guides/use-pkgproxy.rst",
    "common/craft-application/reference/remote-builds.rst",
    "common/craft-application/reference/fetch-service.rst",
    "common/craft-application/reference/strict-platform-names.rst",
    "common/craft-application/reference/craft-test-yaml.rst",
    "tutorials",
    "release-notes",
]

# Adds custom CSS files, located under 'html_static_path'
html_css_files = [
    'css/cookie-banner.css'
]

# Adds custom JavaScript files, located under 'html_static_path'
html_js_files = [
    'js/bundle.js',
]

# Specifies a reST snippet to be appended to each .rst file
rst_epilog = """
"""

# Feedback button at the top; enabled by default
# disable_feedback_button = True

# Your manpage URL
# manpages_url = 'https://manpages.ubuntu.com/manpages/{codename}/en/' + \
#     'man{section}/{page}.{section}.html'

# Specifies a reST snippet to be prepended to each .rst file
# This defines a :center: role that centers table cell content.
# This defines a :h2: role that styles content for use with PDF generation.
rst_prolog = """
.. role:: center
   :class: align-center
.. role:: h2
    :class: hclass2
.. role:: woke-ignore
    :class: woke-ignore
.. role:: vale-ignore
    :class: vale-ignore
"""

# Workaround for https://github.com/canonical/canonical-sphinx/issues/34
if "discourse_prefix" not in html_context and "discourse" in html_context:
    html_context["discourse_prefix"] = f"{html_context['discourse']}/t/"

# Add configuration for intersphinx mapping
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "craft-cli": (
        "https://documentation.ubuntu.com/craft-cli/latest",
        None,
    ),
    "craft-archives": (
        "https://documentation.ubuntu.com/craft-archives/latest",
        None,
    ),
    "craft-grammar": ("https://craft-grammar.readthedocs.io/en/latest", None),
    "craft-parts": (
        "https://documentation.ubuntu.com/craft-parts/latest",
        None,
    ),
    "craft-platforms": (
        "https://documentation.ubuntu.com/craft-platforms/en/latest",
        None,
    ),
    "craft-providers": (
        "https://documentation.ubuntu.com/craft-providers/latest",
        None,
    ),
    "craft-store": (
        "https://documentation.ubuntu.com/craft-store/latest",
        None,
    ),
    "launchpad": (
        "https://ubuntu.com/docs/launchpad",
        None,
    ),
    "starflow": (
        "https://documentation.ubuntu.com/starflow/latest", None
    ),
}

# Block Intersphinx from looking up external sources with internal references. In other
# words, only :external+<project>... will search in other projects.
intersphinx_disabled_reftypes = ["std:*"]


##############################
# Custom Craft configuration #
##############################

# Type hints configuration
set_type_checking_flag = True
typehints_fully_qualified = False
always_document_param_types = True

# Autodoc config
autodoc_class_signature = "separated"
