"""ImageWebAPIClient with the network and the Credential Manager faked."""

import io

import pytest
import requests
from PIL import Image

from image_api import image_web_api_client as web_api
from image_api.image_web_api_client import ImageWebAPIClient

KEYS = {web_api.POSTIMAGES_KEYRING_SERVICE: "post-key", web_api.NANOBANANA_KEYRING_SERVICE: "nano-key"}

ACCEPTED = '<data success="1"><links><hotlink>https://i.postimg.cc/x/{name}.png</hotlink></links></data>'
REFUSED = '<data success="0"><error>Wrong key</error></data>'


class Response:
    def __init__(self, content: bytes = b"", data: dict | None = None, status_code: int = 200):
        self.content = content
        self.data = data
        self.status_code = status_code
        self.ok = status_code < 400
        self.text = content.decode(errors="replace")

    def json(self) -> dict:
        return {"data": self.data}

    def raise_for_status(self) -> None:
        if not self.ok:
            raise requests.HTTPError(str(self.status_code))


class Web:
    """Answers the client's requests and records what it posted."""

    def __init__(self):
        self.posts = []
        self.refuse = False
        self.statuses = ["processing", "completed"]
        self.create_status_code = 200
        self.result_format = "PNG"
        self.dead_urls = set()

    def head(self, url, **kwargs):
        return Response(status_code=404 if url in self.dead_urls else 200)

    def post(self, url, data=None, json=None, **kwargs):
        self.posts.append((url, data or json))
        if url == web_api.POSTIMAGES_UPLOAD_URL:
            answer = REFUSED if self.refuse else ACCEPTED.format(name=data["name"])
            return Response(answer.encode())
        if url.endswith("/create"):
            return Response(b"no credits", {"task_id": "task-1"}, self.create_status_code)
        status = self.statuses.pop(0)
        return Response(data={"status": status, "failed_reason": "unsafe",
                              "data": {"results": ["https://cdn.example/result.png"]}})

    def get(self, url, **kwargs):
        buffer = io.BytesIO()
        Image.new("RGB", (3, 4)).save(buffer, self.result_format)
        return Response(buffer.getvalue())


@pytest.fixture
def web(monkeypatch):
    web = Web()
    monkeypatch.setattr(web_api.requests, "post", web.post)
    monkeypatch.setattr(web_api.requests, "get", web.get)
    monkeypatch.setattr(web_api.requests, "head", web.head)
    monkeypatch.setattr(web_api.keyring, "get_password", lambda service, user: KEYS[service])
    monkeypatch.setattr(web_api.time, "sleep", lambda seconds: None)
    return web


@pytest.fixture
def client(tmp_path):
    return ImageWebAPIClient(postimages_gallery="references", destination_dir=str(tmp_path / "images"))


def image_file(tmp_path, name: str) -> str:
    path = tmp_path / f"{name}.png"
    Image.new("RGB", (1, 1)).save(path)
    return str(path)


def test_missing_key(web, monkeypatch, client):
    monkeypatch.setattr(web_api.keyring, "get_password", lambda service, user: None)
    with pytest.raises(RuntimeError, match=web_api.NANOBANANA_KEYRING_SERVICE):
        client.get_image_nanobanana("nano-banana-2-1", "a cat", "3:4")


def test_missing_key_uploads_nothing(web, monkeypatch, client, tmp_path):
    monkeypatch.setattr(web_api.keyring, "get_password",
                        lambda service, user: {web_api.POSTIMAGES_KEYRING_SERVICE: "post-key"}.get(service))
    with pytest.raises(RuntimeError, match=web_api.NANOBANANA_KEYRING_SERVICE):
        client.get_image_nanobanana("nano-banana-2-1", "a cat", "3:4", images=[image_file(tmp_path, "a")])
    assert web.posts == []


def test_urls_need_no_postimages_key(web, monkeypatch, client):
    monkeypatch.setattr(web_api.keyring, "get_password",
                        lambda service, user: {web_api.NANOBANANA_KEYRING_SERVICE: "nano-key"}.get(service))
    client.get_image_nanobanana("nano-banana-2-1", "a cat", "3:4", images=["https://example.com/dress.png"])


def test_upload(web, client, tmp_path, capsys):
    urls = client.upload_to_postimages(image_file(tmp_path, "a"), image_file(tmp_path, "b"))
    assert urls == ["https://i.postimg.cc/x/a.png", "https://i.postimg.cc/x/b.png"]
    sent = web.posts[0][1]
    assert (sent["key"], sent["gallery"], sent["type"], sent["optsize"]) == ("post-key", "references", "png", "0")
    assert "uploaded successfully to postimages. Web link: https://i.postimg.cc/x/b.png" in capsys.readouterr().out


def test_unchanged_image_is_uploaded_once(web, client, tmp_path):
    path = image_file(tmp_path, "red_dress")
    assert client.upload_to_postimages(path) == client.upload_to_postimages(path)
    assert len(web.posts) == 1


@pytest.mark.parametrize("size", [(1, 1), (2, 2)])  # unchanged and changed since the upload
def test_dead_link_is_uploaded_again(web, client, tmp_path, monkeypatch, size):
    path = image_file(tmp_path, "a")
    web.dead_urls.update(client.upload_to_postimages(path))
    Image.new("RGB", size).save(path)
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("asked about a dead link"))
    client.upload_to_postimages(path)
    assert len(web.posts) == 2


@pytest.mark.parametrize("timeouts", [web_api.LINK_CHECK_TRIES - 1, web_api.LINK_CHECK_TRIES])
def test_link_that_times_out_is_tried_again(web, client, tmp_path, monkeypatch, timeouts):
    tries = []

    def head(url, **kwargs):
        tries.append(url)
        if len(tries) <= timeouts:
            raise requests.ConnectTimeout()
        return web.head(url)

    path = image_file(tmp_path, "a")
    urls = client.upload_to_postimages(path)
    monkeypatch.setattr(web_api.requests, "head", head)
    if timeouts < web_api.LINK_CHECK_TRIES:
        assert client.upload_to_postimages(path) == urls
    else:
        with pytest.raises(requests.ConnectTimeout):
            client.upload_to_postimages(path)
    assert len(tries) == web_api.LINK_CHECK_TRIES
    assert len(web.posts) == 1


def test_same_name_in_another_gallery_is_uploaded(web, client, tmp_path):
    path = image_file(tmp_path, "a")
    client.upload_to_postimages(path)
    client.postimages_gallery = "other"
    client.upload_to_postimages(path)
    assert len(web.posts) == 2


@pytest.mark.parametrize("answers, uploads", [(["u"], 1), (["what?", "R"], 2)])
def test_changed_image_asks(web, client, tmp_path, monkeypatch, answers, uploads):
    path = image_file(tmp_path, "red_dress")
    client.upload_to_postimages(path)
    Image.new("RGB", (2, 2)).save(tmp_path / "red-dress.png")
    monkeypatch.setattr("builtins.input", lambda prompt: answers.pop(0))
    assert len(client.upload_to_postimages(str(tmp_path / "red-dress.png"))) == 1
    assert len(web.posts) == uploads
    assert answers == []


def test_upload_refused(web, client, tmp_path):
    web.refuse = True
    with pytest.raises(RuntimeError, match="Wrong key"):
        client.upload_to_postimages(image_file(tmp_path, "a"))


def test_get_image(web, client, tmp_path, capsys):
    image = client.get_image_nanobanana("nano-banana-2-1", "a cat", "3:4", seed=7)
    assert image.size == (3, 4)
    assert (tmp_path / "images" / "task-1.png").exists()
    assert web.posts[0][1] == {"model": "nano-banana-2-1",
                               "input": {"prompt": "a cat", "resolution": "1k", "aspect_ratio": "3:4", "seed": 7}}
    assert "waiting for the response" in capsys.readouterr().out


def test_jpeg_result_is_saved_as_png(web, client, tmp_path):
    web.result_format = "JPEG"
    client.get_image_nanobanana("nano-banana-2-1", "a cat", "3:4")
    assert [path.name for path in (tmp_path / "images").iterdir()] == ["task-1.png"]
    with Image.open(tmp_path / "images" / "task-1.png") as saved:
        assert saved.format == "PNG"


def test_local_and_remote_references_keep_order(web, client, tmp_path):
    images = [image_file(tmp_path, "a"), "https://example.com/dress.png", image_file(tmp_path, "b")]
    client.get_image_nanobanana("nano-banana-2-1", "a cat", "3:4", images=images)
    create = next(body for url, body in web.posts if url.endswith("/create"))
    assert create["input"]["images"] == ["https://i.postimg.cc/x/a.png", "https://example.com/dress.png",
                                         "https://i.postimg.cc/x/b.png"]


def test_refused_request(web, client):
    web.create_status_code = 402
    with pytest.raises(requests.HTTPError, match="no credits"):
        client.get_image_nanobanana("nano-banana-2-1", "a cat", "3:4")


def test_failed_task(web, client):
    web.statuses = ["failed"]
    with pytest.raises(RuntimeError, match="unsafe"):
        client.get_image_nanobanana("nano-banana-2-1", "a cat", "3:4")
