"""Deprecated: the old name of ``reference_clients.character_reference_client``, kept for compatibility."""

import warnings

from image_api.reference_clients.character_reference_client import *  # noqa: F403
from image_api.reference_clients.character_reference_client import CharacterReferenceClient as ReferenceImageClient  # noqa: F401

warnings.warn("image_api.reference_image_client.ReferenceImageClient is deprecated, use "
              "image_api.reference_clients.character_reference_client.CharacterReferenceClient", DeprecationWarning, stacklevel=2)
