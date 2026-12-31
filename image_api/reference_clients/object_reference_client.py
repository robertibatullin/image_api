"""Reference images of an object that reappears in several scenes: a thing, a car, a building...

Usage
-----
::

    from image_api.helpers import accept
    from image_api.reference_clients.object_reference_client import ObjectReferenceClient

    car = ObjectReferenceClient(name="Jane's car", image_dir="./car", postimage_gallery="story_of_jane")
    car.base_ref_prompt(view="front", description="red 1940s convertible, seen from the front")
    accept(car.generate_ref(view="front", aspect_ratio="4:3"))  # jane's car_front.png
    car.derived_ref_prompt(view="back", description="a spare wheel on the boot", sources={"": ["front"]})
    accept(car.generate_ref(view="back", aspect_ratio="4:3"))

    # The same view in another state:
    car.derived_ref_prompt("after the crash", "front", "the left headlight is broken", sources={"": ["front"]})
    accept(car.generate_ref("after the crash", "front", aspect_ratio="4:3"))  # jane's car_after the crash_front.png

    # A real photo, or any other image made elsewhere, as a reference:
    car.add_ref("./photos/IMG_1234.jpg", view="from above")  # saved as jane's car_from above.png

The tags and the views have any names you like.  They are empty by default, and an empty one is left out of the file
name: an object with a single image may have neither, ``mug.png``.  So a tag without a view and the same view without a
tag are the same file.

A photo that you save as ``./car/jane's car_front.png`` or ``.jpg`` by hand will do as well, without metadata.

The prompts and the metadata work as those of the characters, see ``character_reference_client``.  For scenes made from
these images, see ``scene_client``.
"""

from image_api.helpers import capitalize_first, fixed_file_name
from image_api.reference_clients.reference_client_base import ReferenceClientBase

PHOTO_STYLE = "Shot on a full-frame digital camera, sharp focus, true-to-life color."


class ObjectReferenceClient(ReferenceClientBase):
    """Makes or finds the reference images of one object, named ``mug``, ``Jane's car``...

    The arguments are those of ``ReferenceClientBase``.
    """

    def _build_prompt(self, tag: str, view: str, description: str, sources: dict[str, list[str]]) -> str:
        attached = self._attached(sources)
        if not attached:
            return f"Photo: {description}. {PHOTO_STYLE}"
        photos = "photo" if len(attached) == 1 else "photos"
        another = "another view of " if view and view not in [source_view for _, source_view in attached] else ""
        prompt = f"Photo: {another}{self.name} shown in the attached {photos}"
        labels = ", ".join(label for label in (tag, view) if label)
        prompt += f": {labels}. " if labels else ". "
        if description:
            prompt += f"{capitalize_first(description)}. "
        return (f"{prompt}Apart from that, shapes, materials, colors and details should be exactly the same as in the "
                f"attached {photos}. {PHOTO_STYLE}")

    def _file_name(self, tag: str, view: str) -> str:
        return fixed_file_name(self.name, tag, view)  # unlike the base class, a view is not needed
