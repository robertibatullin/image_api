import pytest

from image_api.framing import frame


def test_contemporary_photo_by_default():
    prompt = frame("A dog.")
    assert prompt.startswith("Photo: A dog. Shot on a full-frame digital camera")


def test_era_and_genre():
    assert frame("A dog.", "black and white photo", "1940s") == (
        "1940s black and white photo: A dog. Press photo, high contrast, slightly blurred edges, aged print.")
    assert frame("A dog.", "TV still").startswith("TV still: A dog.")


def test_several_tails_are_drawn_by_the_prompt():
    prompts = [frame(f"Dog {n}.", "amateur photo", "1970s") for n in range(20)]
    assert len({prompt.split(". ", 1)[1] for prompt in prompts}) == 2
    assert prompts == [frame(f"Dog {n}.", "amateur photo", "1970s") for n in range(20)]


def test_missing_era_takes_the_contemporary_tail():
    assert frame("A dog.", "selfie", "1950s") == "1950s selfie: A dog. " + frame("A dog.", "selfie").split("A dog. ")[1]


@pytest.mark.parametrize("genre, era, message", [
    ("cartoon", "-", "image_genre"),
    ("photo", "1500s", "image_era"),
    ("amateur photo", "1940s", "no amateur photo"),
    ("reportage photo", "1920s", "no reportage photo"),
])
def test_refused(genre, era, message):
    with pytest.raises(ValueError, match=message):
        frame("A dog.", genre, era)
