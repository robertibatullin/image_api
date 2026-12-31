"""build_metadata on directories of empty files."""

import json

from image_api.build_reference_metadata import build_metadata


def test_metadata_from_file_names(tmp_path, capsys):
    names = ["jane_red dress_front.png", "jane_red dress_back.png", "jane_suit_side.png", "jane_front.png"]
    wrong_names = ["5f8aaf10-2e4b.png", "jane__front.png", "jane_suit_top.png", "jane_suit_back.jpg",
                   "Jane_Suit_back.png", "jane_red_dress_back.png"]
    for name in [*names, *wrong_names, "postimages_uploads.json"]:
        (tmp_path / name).touch()
    (tmp_path / "old").mkdir()

    build_metadata(str(tmp_path))

    assert json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8")) == {
        "jane_red dress_front.png": {"name": "jane", "tag": "red dress", "view": "front"},
        "jane_red dress_back.png": {"name": "jane", "tag": "red dress", "view": "back"},
        "jane_suit_side.png": {"name": "jane", "tag": "suit", "view": "side"},
        "jane_front.png": {"name": "jane", "tag": "", "view": "front"}}
    shown = capsys.readouterr().out
    assert shown.count("Warning") == len(wrong_names)
    assert all(f"Warning: {name} " in shown for name in wrong_names)


def test_existing_metadata_is_kept(tmp_path):
    described = {"name": "Jane", "tag": "suit", "view": "front", "description": "woman in a suit"}
    (tmp_path / "metadata.json").write_text(json.dumps({"jane_suit_front.png": described}), encoding="utf-8")
    for name in ["jane_suit_front.png", "jane_suit_back.png"]:
        (tmp_path / name).touch()

    build_metadata(str(tmp_path))

    images = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
    assert images["jane_suit_front.png"] == described
    assert images["jane_suit_back.png"]["view"] == "back"
