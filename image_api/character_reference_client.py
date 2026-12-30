"""Deprecated: moved to ``reference_clients.character_reference_client``, kept for compatibility."""

import warnings

from image_api.reference_clients.character_reference_client import *  # noqa: F403

warnings.warn("image_api.character_reference_client is deprecated, use "
              "image_api.reference_clients.character_reference_client", DeprecationWarning, stacklevel=2)
