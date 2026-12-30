import warnings

from image_api.framing import frame
from image_api.helpers import (
    accept,
    fixed_file_name,
    generate,
    join,
    load_json,
    load_metadata,
    save_json,
    save_metadata,
    save_prompt,
    saved_prompt,
)
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_clients import (
    CharacterReferenceClient,
    ObjectReferenceClient,
    ReferenceClientBase,
    RoomReferenceClient,
)
from image_api.scene_client import SceneClient

__all__ = [
    "CharacterReferenceClient",
    "ImageWebAPIClient",
    "ObjectReferenceClient",
    "ReferenceClientBase",
    "RoomReferenceClient",
    "SceneClient",
    "accept",
    "fixed_file_name",
    "frame",
    "generate",
    "join",
    "load_json",
    "load_metadata",
    "save_json",
    "save_metadata",
    "save_prompt",
    "saved_prompt"
]


def __getattr__(name: str):
    """The old name of ``CharacterReferenceClient``, kept for compatibility."""
    if name == "ReferenceImageClient":
        warnings.warn("ReferenceImageClient is deprecated, use CharacterReferenceClient", DeprecationWarning,
                      stacklevel=2)
        return CharacterReferenceClient
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
