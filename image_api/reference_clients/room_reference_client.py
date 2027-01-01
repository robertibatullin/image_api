"""Reference images of a room, or any other enclosed space, seen from different views at different times.

Usage
-----
::

    from image_api import RoomReferenceClient, accept

    # The base view shows the whole room from above, with its walls labelled:
    room = RoomReferenceClient(name="living room", image_dir="./living room", postimage_gallery="story_of_jane")
    room.base_ref_prompt("", "overview", "1940s living room, a fireplace in the north wall, two tall windows in the "
                                       "east wall, a door in the south wall, a sofa in the middle facing north")
    accept(room.generate_ref("", "overview", aspect_ratio="1:1"))  # living room_overview.png

    # A photo made from it, looking at the north wall:
    room.derived_ref_prompt("day", "north", sources={"views": ["overview"]})
    accept(room.generate_ref("day", "north", aspect_ratio="16:9"))

    # Another one, which should also look like the first:
    room.derived_ref_prompt("day", "east", sources=[{"views": ["overview"]}, {"tag": "day", "views": ["north"]}])
    accept(room.generate_ref("day", "east", aspect_ratio="16:9"))

    # The same view, changed: the tag and the description tell how.
    room.derived_ref_prompt("night", "north", "the lamps are lit", sources={"tag": "day", "views": ["north"]})
    accept(room.generate_ref("night", "north", aspect_ratio="16:9"))

    # A real photo, or any other image made elsewhere, as a reference:
    room.add_ref("./photos/IMG_1234.jpg", "day", "south")  # saved as living room_day_south.png

    # A picture that hangs in the room, attached by its path:
    room.base_ref_prompt("", "overview", "1940s living room, on the north wall the wedding photo from the attached "
                                         "image", images=["./scenes/wedding.png"])

    # An overview made from a drawn plan, with its north at the top, instead of a description of the layout:
    room.add_ref("./drawings/plan.jpg", view="plan")  # saved as living room_plan.png
    room.derived_ref_prompt("", "overview", "1940s furniture, wooden floor", sources={"views": ["plan"]})

The tag tells the time or any other state of the room, and may be left out.  An overview only shows the layout: a tag
given to it is used in its file name but not in the prompts, so describe the changes in ``description``.

The tags and the views have any names you like, but some views have a meaning of their own: ``overview`` and
``plan`` as above, and with an overview among the sources, ``north``, ``east``, ``south`` and ``west`` look at the wall
labelled so.  Only the layout is taken from a plan: say in ``description`` how everything looks.  For any other
view, say in ``description`` what is ahead, on the left and on the right.

A photo that you save as ``./living room/living room_day_north.png`` or ``.jpg`` by hand will do as well, without
metadata.

The prompts and the metadata work as those of the characters, see ``character_reference_client``.  For scenes in the
room, see ``scene_client``.
"""

from image_api.helpers import capitalize_first, join
from image_api.reference_clients.reference_client_base import ReferenceClientBase

OVERVIEW = "overview"
"""The view of the whole room from above, best made first."""

PLAN = "plan"
"""The view of a drawn plan, added with ``add_ref``.  Its top is the north."""

WALLS = ("north", "east", "south", "west")
"""The labels of the walls in an overview, clockwise from the top of the image."""

PHOTO_STYLE = "Shot on a full-frame digital camera, wide-angle lens, eye level, sharp focus, true-to-life color."

OVERVIEW_STYLE = (
    "The ceiling is removed, and the camera looks vertically down from high above the center of the floor: one-point "
    "perspective, with the vanishing point in the center of the image. The floor is a rectangle in the middle, its "
    "sides parallel to the edges of the image. The inner sides of the four walls surround it, all equally deep, fully "
    "visible and joined at all four corners. The top of everything on a wall points to the nearest edge of the image, "
    "so the things on the south wall appear upside down. "
    "Labels outside the walls: NORTH at the top, EAST on the right, SOUTH at the bottom, WEST on the left. "
    "True proportions, realistic materials, even lighting, sharp focus, plain white background, no people.")


class RoomReferenceClient(ReferenceClientBase):
    """Makes or finds the reference images of one room, named ``living room``, ``prison cell``, ``cathedral``...

    The arguments are those of ``ReferenceClientBase``.
    """

    overview_style = OVERVIEW_STYLE

    def _build_prompt(self, tag: str, view: str, description: str, sources: list[dict]) -> str:
        attached = [(look["tag"], source_view) for look in sources for source_view in look["views"]]
        kind, style = ("3D render", self.overview_style) if view == OVERVIEW else ("Photo", PHOTO_STYLE)
        if not attached:
            if view == OVERVIEW:  # the camera first: after a long description the model neglects it
                return f"{kind} of a {self.name}. {style} {capitalize_first(description)}."
            if not tag:
                return f"{kind} of a {self.name}. {description}. {style}"
            return f"{kind} of a {self.name}, {tag}. {description}. {style}"

        images = join([f"image {number} (view: {source_view}"
                       f"{f', {source_tag}' if source_tag and source_view != OVERVIEW else ''})"
                       for number, (source_tag, source_view) in enumerate(attached, start=1)])
        views = [source_view for _, source_view in attached]
        if view in views:
            changes = [change for change in ("" if view == OVERVIEW else tag, description) if change]
            prompt = (f"{kind}: the {self.name} shown in the attached {images}. The same "
                      f"{'overview' if view == OVERVIEW else 'view'} as in image "
                      f"{views.index(view) + 1}, with exactly the same camera position and framing")
            if changes:
                prompt += f", changed as follows: {'. '.join(changes)}. Apart from that, the layout"
            else:
                prompt += ". The layout"
        else:
            prompt = f"{kind}: another view of the {self.name} shown in the attached {images}. "
            if view != OVERVIEW:
                prompt += f"View: {view}, {tag}. " if tag else f"View: {view}. "
            if OVERVIEW in views:
                prompt += self._look_from_overview(view, views.index(OVERVIEW) + 1)
            prompt += "The layout"
        prompt += ", all things and their places"
        if any(source_view != PLAN for source_view in views):  # a plan does not show them
            prompt += ", the shapes, materials and details"
        prompt += " should be exactly the same as in the attached images"
        if view not in views and description:  # after the layout, as what may differ from it
            prompt += f", apart from any additions or changes described below. {capitalize_first(description)}"
        for number, source_view in enumerate(views, start=1):
            if source_view == PLAN:
                prompt += (f". Image {number} is a drawn plan, with the north at the top: take only the layout and the "
                           "proportions from it, without its lines, symbols, captions and dimensions")
        return f"{prompt}. {style}"

    @staticmethod
    def _look_from_overview(view: str, number: int) -> str:
        """How to make a photo from the overview, which is image ``number``."""
        prompt = (f"Image {number} is a model of the space seen from above, with the ceiling removed and the walls "
                  "labelled. The photo is taken inside the real space, without any labels. ")
        if view in WALLS:
            wall = WALLS.index(view)
            prompt += (f"The camera looks straight at the wall labelled {view.upper()}, with the "
                       f"{WALLS[wall - 1].upper()} wall on the left and the {WALLS[(wall + 1) % 4].upper()} wall on the "
                       "right; the opposite wall is behind the camera and not visible. ")
        return prompt
