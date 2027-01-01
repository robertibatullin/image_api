"""AreaReferenceClient: the prompts that differ from those of a room."""

import pytest
from PIL import Image

from image_api import AreaReferenceClient


@pytest.fixture
def farm(tmp_path):
    """A farm with an overview and a drawn plan."""
    for view in ("overview", "plan"):
        Image.new("RGB", (1, 1)).save(tmp_path / f"farm_{view}.png")
    return AreaReferenceClient("farm", str(tmp_path), "farm-gallery")


def assert_not_enclosed(prompt: str) -> None:
    for word in ("wall", "ceiling", "floor", "one-point", "inside"):
        assert word not in prompt.lower()


def test_overview(farm):
    prompt = farm.base_ref_prompt(view="overview", description="a pond in the middle")
    assert prompt.startswith("3D render of a farm. Bird's-eye view") and prompt.endswith("A pond in the middle.")
    assert "obliquely down" in prompt and "NORTH at the top" in prompt
    assert_not_enclosed(prompt)


def test_overview_from_a_plan(farm):
    prompt = farm.derived_ref_prompt(view="overview", sources={"views": ["plan"]})
    assert "Image 1 is a drawn plan" in prompt and "obliquely down" in prompt
    assert_not_enclosed(prompt)


@pytest.mark.parametrize("view, behind, left, right", [
    ("north", "SOUTH", "WEST", "EAST"), ("east", "WEST", "NORTH", "SOUTH"),
    ("south", "NORTH", "EAST", "WEST"), ("west", "EAST", "SOUTH", "NORTH")])
def test_sides_from_the_overview(farm, view, behind, left, right):
    prompt = farm.derived_ref_prompt("day", view, sources={"views": ["overview"]})
    assert "Image 1 is a model of the area" in prompt and "eye level" in prompt
    assert (f"stands at the {behind} side and looks across the area towards the side labelled {view.upper()}, with the "
            f"{left} side on the left and the {right} side on the right") in prompt
    assert_not_enclosed(prompt)


def test_any_other_view(farm):
    prompt = farm.derived_ref_prompt(view="from the gate", sources={"views": ["overview"]})
    assert "Image 1 is a model of the area" in prompt and "The camera stands" not in prompt
