"""Reference images of an area that is not enclosed, seen from different views at different times: a plot of land, a
farm, a town square, a street...

Usage
-----
::

    from image_api import AreaReferenceClient, accept

    # The base view shows the whole area from above, with its sides labelled:
    farm = AreaReferenceClient(name="farm", image_dir="./farm", postimage_gallery="story_of_jane")
    farm.base_ref_prompt("", "overview", "a farmhouse in the north-west corner, a red barn east of it, a pond in the "
                                       "middle, a dirt road along the south side")
    accept(farm.generate_ref("", "overview", aspect_ratio="4:3"))  # farm_overview.png

    # Or made from a drawn plan, with its north at the top:
    farm.add_ref("./drawings/plan.jpg", view="plan")  # saved as farm_plan.png
    farm.derived_ref_prompt("", "overview", "wooden buildings, dry grass", sources={"views": ["plan"]})

    # A photo made from the overview, looking from the south side to the north:
    farm.derived_ref_prompt("day", "north", sources={"views": ["overview"]})
    accept(farm.generate_ref("day", "north", aspect_ratio="16:9"))

Everything works as for a room, see ``room_reference_client``, but there are no walls: with an overview among the
sources, ``north``, ``east``, ``south`` and ``west`` look across the area towards that side.  The overview is seen
obliquely from above the south side.
"""

from image_api.reference_clients.room_reference_client import WALLS, RoomReferenceClient

OVERVIEW_STYLE = (
    "Bird's-eye view: the camera is high above the south side of the area and looks north, obliquely down. The whole "
    "area is visible, its north side farthest from the camera and parallel to the top edge of the image. "
    "Labels outside the area: NORTH at the top, EAST on the right, SOUTH at the bottom, WEST on the left. "
    "True proportions, realistic materials, even lighting, sharp focus, plain white background, no people.")


class AreaReferenceClient(RoomReferenceClient):
    """Makes or finds the reference images of one area, named ``farm``, ``town square``, ``back garden``...

    The arguments are those of ``ReferenceClientBase``.
    """

    overview_style = OVERVIEW_STYLE

    @staticmethod
    def _look_from_overview(view: str, number: int) -> str:
        """How to make a photo from the overview, which is image ``number``."""
        prompt = (f"Image {number} is a model of the area seen from above, with its sides labelled. The photo is taken "
                  "in the real area, from the ground, without any labels. ")
        if view in WALLS:
            side = WALLS.index(view)
            prompt += (f"The camera stands at the {WALLS[(side + 2) % 4].upper()} side and looks across the area "
                       f"towards the side labelled {view.upper()}, with the {WALLS[side - 1].upper()} side on the left and "
                       f"the {WALLS[(side + 1) % 4].upper()} side on the right. ")
        return prompt
