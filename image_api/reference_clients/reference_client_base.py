"""What the reference clients share: their params, the file names and the search for the images."""

import os
from abc import ABC, abstractmethod

from PIL import Image, ImageOps

from image_api.helpers import fixed_file_name, generate, old_file_name, save_metadata, warn_old_name
from image_api.image_web_api_client import ImageWebAPIClient


class ReferenceClientBase(ABC):
    """Makes or finds the reference images of one character, object...

    Args:
        name:              The name, as the prompts should call it.  Without underscores: they separate the parts of the
                           file names.
        image_dir:         The directory of the images and their metadata, made if missing.
        postimage_gallery: The gallery of your postimages.org account that the references are uploaded to.
        resolution:        ``1k``, ``2k``..., as the model takes it.
    """

    def __init__(self, name: str, image_dir: str, postimage_gallery: str, resolution: str = "1k"):
        self.name = name
        self.image_dir = image_dir
        self.postimage_gallery = postimage_gallery
        self.resolution = resolution
        os.makedirs(image_dir, exist_ok=True)
        self.web_client = ImageWebAPIClient(postimage_gallery, image_dir, resolution)

    @abstractmethod
    def generate_ref(self, *args, **kwargs) -> Image.Image:
        """Generate a view from its saved prompt and its sources.  This is a paid call."""

    @abstractmethod
    def add_ref(self, image_path: str, *args, **kwargs) -> str:
        """Make a reference of a real photo, or any other image made elsewhere."""

    @abstractmethod
    def reference(self, *args, **kwargs):
        """Find the reference image of a view, or raise ``FileNotFoundError``."""

    def _file_name(self, *labels: str) -> str:
        """The fixed name of the image that ``labels`` tell: its view, or its tag and view."""
        return fixed_file_name(self.name, *labels)

    def _find_image(self, file_name: str, extensions: tuple[str, ...] = (".png",)) -> str | None:
        """The path of the image ``file_name`` with one of ``extensions``, also under its old name; None if missing."""
        for name in dict.fromkeys((file_name, old_file_name(file_name))):
            for extension in extensions:
                path = os.path.join(self.image_dir, name.removesuffix(".png") + extension)
                if os.path.exists(path):
                    if name != file_name:
                        warn_old_name(path, file_name.removesuffix(".png") + extension)
                    return path
        return None

    def _find_photo(self, file_name: str) -> str:
        """The path of the image ``file_name``: the accepted one, or else your own photo, which may be a JPEG."""
        path = self._find_image(file_name, (".png", ".jpg", ".jpeg"))
        if not path:
            raise FileNotFoundError(f"No image {file_name} of {self.name}: generate and accept it, or save your own "
                                    f"photo as {os.path.join(self.image_dir, file_name)} (or .jpg)")
        return path

    def _add_image(self, image_path: str, file_name: str, metadata: dict) -> str:
        """Save a copy of the image at ``image_path`` as ``file_name``, with ``metadata``, and return its path."""
        path = os.path.join(self.image_dir, file_name)
        with Image.open(image_path) as image:
            # Phones save photos lying on their side, with a mark how to turn them, which the model may not see.
            ImageOps.exif_transpose(image).save(path, "PNG")
        save_metadata(self.image_dir, file_name, metadata)
        return path

    def _generate_photo(self, file_name: str, metadata: dict, aspect_ratio: str | None, model: str | None,
                        images: list[str]) -> Image.Image:
        """Generate ``file_name`` with ``aspect_ratio``, or else with the one in its ``metadata``."""
        aspect_ratio = aspect_ratio or metadata.get("aspect_ratio")
        if not aspect_ratio:
            raise ValueError(f"Give the aspect ratio of {file_name}.")
        return generate(self.web_client, file_name, {**metadata, "aspect_ratio": aspect_ratio}, model, aspect_ratio,
                        images)
