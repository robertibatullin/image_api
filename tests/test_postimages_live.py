"""Images of the same name, uploaded to the real postimages.org.  Not run by default: ``pytest -m live -s``.

It leaves two small images in the gallery ``GALLERY``: the API cannot delete them, do it on the website.
"""

import io

import pytest
import requests
from PIL import Image

from image_api import image_web_api_client as web_api
from image_api.image_web_api_client import ImageWebAPIClient

GALLERY = "temp_image_api_test"

RED, BLUE = (255, 0, 0), (0, 0, 255)


def color_at(url: str) -> str:
    """Which of the test images is behind ``url``."""
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    red, _, blue = Image.open(io.BytesIO(response.content)).convert("RGB").getpixel((50, 50))
    return "red" if red > blue else "blue"


@pytest.mark.live
def test_same_name(tmp_path, monkeypatch):
    answers = []
    post = requests.post

    def recorded_post(*args, **kwargs):
        response = post(*args, **kwargs)
        answers.append(response.text)
        print(response.text)
        return response

    monkeypatch.setattr(web_api.requests, "post", recorded_post)
    client = ImageWebAPIClient(postimages_gallery=GALLERY, destination_dir=str(tmp_path))
    path = tmp_path / "same_name.png"

    Image.new("RGB", (100, 100), RED).save(path)
    [red_url] = client.upload_to_postimages(str(path))
    assert "same-name" in red_url
    assert color_at(red_url) == "red"

    assert client.upload_to_postimages(str(path)) == [red_url]
    assert len(answers) == 1, "an unchanged image was uploaded again"

    Image.new("RGB", (100, 100), BLUE).save(path)
    monkeypatch.setattr("builtins.input", lambda prompt: "u")
    assert client.upload_to_postimages(str(path)) == [red_url]
    assert len(answers) == 1, "the image was uploaded though the existing one was chosen"

    monkeypatch.setattr("builtins.input", lambda prompt: "r")
    [blue_url] = client.upload_to_postimages(str(path))
    assert len(answers) == 2
    assert blue_url != red_url
    assert color_at(blue_url) == "blue"

    # The replacement is remembered: no question, no upload.
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("asked about an unchanged image"))
    assert client.upload_to_postimages(str(path)) == [blue_url]
    assert len(answers) == 2
