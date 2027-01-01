"""What the reference clients share: their params, the names of the images, and how references are made and found.

A reference of any kind has a name, a tag and a view, which its file name consists of: ``<name>_<tag>_<view>.png``.
An empty tag is left out: ``<name>_<view>.png``.

The references to attach are given everywhere in the same way, as the ``sources`` of another reference and as the
``characters`` and the ``objects`` of a scene: a look, ``{"tag": "day", "views": ["north", "west"]}``, or a list of
looks.  The tag may be left out if it is empty.  For a character, ``"retain": ["clothing"]`` tells what to take from
the look.

The order of the arguments is defined here and is the same in all subclasses.  What a subclass adds is keyword-only.
"""

import os
from abc import ABC, abstractmethod

from PIL import Image, ImageOps

from image_api.helpers import (
    fixed_file_name,
    generate,
    load_metadata,
    load_prompt_metadata,
    save_metadata,
    save_prompt_metadata,
)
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

    can_retain = False
    """Whether the looks may tell what to retain from them."""

    def __init__(self, name: str, image_dir: str, postimage_gallery: str, resolution: str = "1k"):
        self.name = name
        self.image_dir = image_dir
        self.postimage_gallery = postimage_gallery
        self.resolution = resolution
        os.makedirs(image_dir, exist_ok=True)
        self.web_client = ImageWebAPIClient(postimage_gallery, image_dir, resolution)

    def base_ref_prompt(self, tag: str = "", view: str = "", description: str | None = None,
                        sources: dict | list[dict] | None = None, images: list[str] | None = None) -> str:
        """Build and save the prompt for a reference made from a description, which others can be derived from.

        Args:
            tag:         The look, the time...  May be empty.
            view:        The view.  Only an object can do without it.
            description: What the image shows.  If None, taken from the metadata of this reference, where you can edit
                         it.
            sources:     References to attach, if any, as for ``derived_ref_prompt``.
            images:      The paths of any other images to attach, such as a picture on the wall.  The prompt does not
                         mention them: say in ``description`` what they are, "the wedding photo from the attached
                         image".  They are numbered after the sources.  If None, taken from the metadata; ``[]`` drops
                         the saved ones.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is no description, neither given nor saved, or the tag, the view or a source is not
                        allowed.
            FileNotFoundError: If a source or one of ``images`` does not exist.
        """
        file_name = self._file_name(tag, view)
        description, sources, images = self._given_or_saved(file_name, description, sources, images)
        if not description:
            raise ValueError(f"Describe {self.name}: a base reference needs a description.")
        prompt = self._build_prompt(tag, view, description, sources)
        self._image_paths(sources, images)  # raises if missing
        self._save_prompt(file_name, tag, view, description, sources, images, prompt)
        return prompt

    def derived_ref_prompt(self, tag: str = "", view: str = "", description: str | None = None,
                           sources: dict | list[dict] | None = None, images: list[str] | None = None) -> str:
        """Build and save the prompt for a reference made from other ones.

        Args:
            tag:         As for ``base_ref_prompt``.
            view:        As for ``base_ref_prompt``.
            description: Only what the attached images don't show, if anything.  If None, taken from the metadata of
                         this reference, where you can edit it; ``""`` drops the saved one.
            sources:     The references to attach, a look or a list of looks: ``{"tag": "day", "views": ["north",
                         "west"]}``; for a character also what to retain: ``{"tag": "red dress", "views": ["front"],
                         "retain": ["shoes"]}``.  If None, taken from the metadata too; ``[]`` drops the saved ones.
            images:      As for ``base_ref_prompt``.

        Returns:
            The prompt.

        Raises:
            ValueError: If there are no sources, neither given nor saved, or the tag, the view or a source is not
                        allowed.
            FileNotFoundError: If a source or one of ``images`` does not exist.
        """
        file_name = self._file_name(tag, view)
        description, sources, images = self._given_or_saved(file_name, description, sources, images)
        if not sources:
            raise ValueError(f"Give the sources of {self.name}: a derived reference is made from other ones.")
        prompt = self._build_prompt(tag, view, description, sources)
        self._image_paths(sources, images)  # raises if missing
        self._save_prompt(file_name, tag, view, description, sources, images, prompt)
        return prompt

    def generate_ref(self, tag: str = "", view: str = "", aspect_ratio: str | None = None,
                     model: str | None = None) -> Image.Image:
        """Generate a reference from its saved prompt and its sources.  This is a paid call.

        Args:
            tag:          As given to the prompt method.
            view:         As given to the prompt method.
            aspect_ratio: ``1:1``, ``3:4``, ``16:9``..., as the model takes it.  If None, the one this reference was
                          last made with.
            model:        The nanobanana.io model ID.  If None, the one this reference was last made with, or
                          ``DEFAULT_MODEL``.

        Returns:
            The image, saved in ``image_dir`` under a temporary name.

        Raises:
            ValueError: If no prompt was built for it, or there is no aspect ratio, neither given nor saved.
            FileNotFoundError: If a source or another attached image does not exist.
        """
        file_name = self._file_name(tag, view)
        metadata = load_prompt_metadata(self.image_dir, file_name, model, aspect_ratio)
        return generate(self.web_client, file_name, metadata,
                        self._image_paths(metadata["sources"], metadata.get("images", [])))

    def add_ref(self, image_path: str, tag: str = "", view: str = "") -> str:
        """Make a reference of a real photo, or any other image made elsewhere, without a description and a prompt.

        A PNG copy is saved in ``image_dir`` under its fixed name, replacing an earlier image and its metadata.

        Returns:
            The path of the reference.

        Raises:
            ValueError: If the tag or the view is not allowed.
            FileNotFoundError: If there is no file at ``image_path``.
        """
        file_name = self._file_name(tag, view)
        path = os.path.join(self.image_dir, file_name)
        with Image.open(image_path) as image:
            # Phones save photos lying on their side, with a mark how to turn them, which the model may not see.
            ImageOps.exif_transpose(image).save(path, "PNG")
        save_metadata(self.image_dir, file_name, self._labels(tag, view))
        return path

    def reference(self, tag: str = "", view: str = "") -> str:
        """The path of a reference: the accepted image, or else your own photo, which may be a JPEG.

        Raises:
            ValueError: If the tag or the view is not allowed.
            FileNotFoundError: If there is no image under its fixed name.
        """
        file_name = self._file_name(tag, view)
        path = os.path.join(self.image_dir, file_name)
        for extension in (".png", ".jpg", ".jpeg"):
            found = path.removesuffix(".png") + extension
            if os.path.exists(found):
                return found
        raise FileNotFoundError(f"No image {file_name} of {self.name}: generate and accept it, or add your own with "
                                f"add_ref, or save your photo as {path} (or .jpg)")

    def looks(self, looks: dict | list[dict]) -> list[dict]:
        """A look or a list of looks as a list, each with its tag, views and what to retain.

        Raises:
            ValueError: If one is not a look, has no views, or tells what to retain though ``can_retain`` is False.
        """
        checked = []
        for look in [looks] if isinstance(looks, dict) else looks:
            if not (isinstance(look, dict) and look.keys() <= {"tag", "views", "retain"} and look.get("views")
                    and isinstance(look["views"], list) and isinstance(look.get("retain", []), list)):
                raise ValueError(f"Not a look of {self.name}: {look}.  Give it as {{'tag': ..., 'views': [...]}}.  "
                                 "If it is from the metadata of an older version, run "
                                 "'python -m image_api.convert_metadata <directory>'.")
            if look.get("retain") and not self.can_retain:
                raise ValueError(f"'retain' is only for characters: tell in the description what to take from the "
                                 f"images of {self.name}.")
            checked.append({"tag": look.get("tag", ""), "views": look["views"], "retain": look.get("retain", [])})
        return checked

    def reference_paths(self, looks: dict | list[dict]) -> list[str]:
        """The paths of the images of the looks, in the order of their numbers in the prompt.

        Raises:
            ValueError: As ``looks``, or if a tag or a view is not allowed.
            FileNotFoundError: If one of the images does not exist.
        """
        return [self.reference(look["tag"], view) for look in self.looks(looks) for view in look["views"]]

    @abstractmethod
    def _build_prompt(self, tag: str, view: str, description: str, sources: list[dict]) -> str:
        """The prompt for a reference, without checking that the images of the sources exist.

        ``sources`` are as ``looks`` returns them.
        """

    def _given_or_saved(self, file_name: str, description: str | None, sources: dict | list[dict] | None,
                        images: list[str] | None) -> tuple[str, list[dict], list[str]]:
        """The description, the sources and the other images, each taken from the metadata if None, or else empty."""
        saved = load_metadata(self.image_dir, file_name)
        if description is None:
            description = saved.get("description", "")
        if sources is None:
            sources = saved.get("sources", [])
        if images is None:
            images = saved.get("images", [])
        return description, self.looks(sources), images

    def _save_prompt(self, file_name: str, tag: str, view: str, description: str, sources: list[dict],
                     images: list[str], prompt: str) -> None:
        save_prompt_metadata(self.image_dir, file_name, {
            **self._labels(tag, view), "sources": sources, "images": images, "description": description,
            "prompt": prompt})

    def _image_paths(self, sources: list[dict], images: list[str]) -> list[str]:
        """The paths of all images to attach, in the order of their numbers in the prompt: the sources come first."""
        for path in images:
            if not os.path.isfile(path):
                raise FileNotFoundError(f"No image {path} to attach.")
        return self.reference_paths(sources) + images

    def _labels(self, tag: str, view: str) -> dict[str, str]:
        """What the metadata of any reference tells."""
        return {"name": self.name, "tag": tag, "view": view}

    def _file_name(self, tag: str, view: str) -> str:
        """The fixed name of a reference."""
        if not view:
            raise ValueError(f"A reference of {self.name} needs a view.")
        return fixed_file_name(self.name, tag, view)
