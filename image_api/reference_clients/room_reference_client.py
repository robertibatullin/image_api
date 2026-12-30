"""Reference images of a room, seen from different views at different times.

Usage
-----
::

    from image_api.helpers import accept
    from image_api.reference_clients.room_reference_client import RoomReferenceClient

    room = RoomReferenceClient(name="living room", image_dir="./living room", postimage_gallery="story_of_jane")
    room.ref_prompt("day", "north", description="1940s living room, a sofa in the middle seen from the side, "
                                                "a fireplace on the left wall, two tall windows in the wall ahead")
    accept(room.generate_ref("day", "north", aspect_ratio="16:9"))  # living room_day_north.png

    # Another view, made from one or several others:
    room.ref_prompt("day", "west", description="the fireplace is in the wall ahead, the windows are on the right, "
                                               "the sofa is seen from behind", sources={"day": ["north"]})
    accept(room.generate_ref("day", "west", aspect_ratio="16:9"))

    # The same view at another time:
    room.ref_prompt("night", "north", description="the lamps are lit", sources={"day": ["north"]})
    accept(room.generate_ref("night", "north", aspect_ratio="16:9"))

    # A real photo, or any other image made elsewhere, as a reference:
    room.add_ref("./photos/IMG_1234.jpg", "day", "south")  # saved as living room_day_south.png

The tag tells the time.  The tags and the views have any names you like.  A name like ``north`` hardly tells the model where to look: say in
``description`` what is ahead, on the left and on the right.  Four views, each facing a wall, show the whole room, and
neighbouring ones have walls in common, which keeps them consistent.

A photo that you save as ``./living room/living room_day_north.png`` or ``.jpg`` by hand will do as well, without
metadata.

The prompts and the metadata work as those of the characters, see ``character_reference_client``; the fixed name of an
image is ``<name>_<tag>_<view>.png``.  For scenes in the room, see ``scene_client``.
"""

from PIL import Image

from image_api.helpers import join, load_metadata, save_prompt, saved_prompt
from image_api.reference_clients.reference_client_base import ReferenceClientBase

PHOTO_STYLE = "Shot on a full-frame digital camera, wide-angle lens, eye level, sharp focus, true-to-life color."


class RoomReferenceClient(ReferenceClientBase):
    """Makes or finds the reference images of one room, named ``living room``, ``Jane's office``...

    The arguments are those of ``ReferenceClientBase``.
    """

    def ref_prompt(self, tag: str, view: str, description: str | None = None,
                   sources: dict[str, list[str]] | None = None) -> str:
        """Build and save the prompt for a view of the room.

        ``description`` and ``sources`` that are None are taken from the metadata of this view.

        Args:
            tag:         The time: ``day``, ``night``, ``winter morning``..., told in the prompt.
            view:        Any name of the view: ``north``, ``from the door``...  The prompt tells it only with
                         ``sources``.
            description: Without ``sources``, the room as seen in this view.  With them, what the attached images don't
                         show, and where the things they show are in this view.
            sources:     The views to attach by their tags, generated or your own photos: ``{"day": ["north"]}``.
                         ``{}`` for the room's first image.  If this view is among them, with another tag, only the
                         light is changed.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is neither a description nor a source.
            FileNotFoundError: If a source has no image.
        """
        file_name = self._file_name(tag, view)
        saved = load_metadata(self.image_dir, file_name)
        if description is None:
            description = saved.get("description")
        if sources is None:
            sources = saved.get("sources", {})
        attached = [(source_tag, source_view) for source_tag, views in sources.items() for source_view in views]
        if not (description or attached):
            raise ValueError(f"Describe {self.name} in the view '{view}': there is no source to take it from.")
        for source in attached:
            self.reference(*source)  # raises if missing
        if attached:
            images = join([f"image {number} (view: {source_view}, time: {source_tag})"
                           for number, (source_tag, source_view) in enumerate(attached, start=1)])
            same_view = [number for number, source in enumerate(attached, start=1) if source[1] == view]
            if same_view:
                prompt = (f"Photo: the {self.name} shown in the attached {images}, at another time: {tag}. "
                          f"The camera position and the framing should be exactly the same as in image {same_view[0]}, "
                          "only the light changes. ")
            else:
                prompt = (f"Photo: another view of the {self.name} shown in the attached {images}. "
                          f"View: {view}. Time: {tag}. ")
            if description:
                prompt += f"{description[:1].upper()}{description[1:]}. "
            prompt += ("The layout of the room, the furniture and its places, the shapes, materials and details should "
                       "be exactly the same as in the attached images. ")
        else:
            prompt = f"Photo: {description}. Time: {tag}. "
        prompt += PHOTO_STYLE
        save_prompt(self.image_dir, file_name, {
            "name": self.name, "tag": tag, "view": view, "sources": sources, "description": description,
            "prompt": prompt})
        return prompt

    def generate_ref(self, tag: str, view: str, aspect_ratio: str | None = None,
                     model: str | None = None) -> Image.Image:
        """Generate a view from its saved prompt and its sources.  This is a paid call.

        Args:
            tag:          The time, as given to ``ref_prompt``.
            view:         The view, as given to ``ref_prompt``.
            aspect_ratio: ``1:1``, ``3:4``, ``16:9``..., as the model takes it.  If None, the one this view was last
                          made with.
            model:        The nanobanana.io model ID.  If None, the one this view was last made with, or
                          ``DEFAULT_MODEL``.

        Returns:
            The image, saved in ``image_dir`` under a temporary name.

        Raises:
            ValueError: If no prompt was built for this view, or there is no aspect ratio, neither given nor saved.
            FileNotFoundError: If a source has no image.
        """
        file_name = self._file_name(tag, view)
        metadata = saved_prompt(self.image_dir, file_name)
        images = [self.reference(source_tag, source_view)
                  for source_tag, views in metadata["sources"].items() for source_view in views]
        return self._generate_photo(file_name, metadata, aspect_ratio, model, images)

    def add_ref(self, image_path: str, tag: str, view: str) -> str:
        """Make a reference of a real photo, or any other image made elsewhere, without a description and a prompt.

        A PNG copy is saved in ``image_dir`` under its fixed name, replacing an earlier image and its metadata.

        Args:
            image_path: The image file.
            tag:        The time.
            view:       Any name of the view.

        Returns:
            The path of the reference.

        Raises:
            FileNotFoundError: If there is no file at ``image_path``.
        """
        return self._add_image(image_path, self._file_name(tag, view), {"name": self.name, "tag": tag, "view": view})

    def reference(self, tag: str, view: str) -> str:
        """The path of the image of a view: the accepted one, or else your own photo, which may be a JPEG.

        Raises:
            FileNotFoundError: If there is no image under the fixed name of the view.
        """
        return self._find_photo(self._file_name(tag, view))
