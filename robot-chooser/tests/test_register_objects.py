"""Custom objects registry (no RoboDK required)."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "robot_controller"))
from robot_control.config import SceneConfig  # noqa: E402


def test_register_objects_writes_vocab_and_labels(ch, repo):
    (repo / "computer-vision" / "data").mkdir(parents=True, exist_ok=True)
    (repo / "computer-vision" / "logs").mkdir(parents=True, exist_ok=True)

    # Active generated scene (never mutate scene.example.yaml — it is BASE_SCENE for arm import).
    example = ch.ctrl_cfg / "scene.example.yaml"
    assert example.is_file()
    scene_path = ch.ctrl_cfg / "scene.yaml"
    shutil.copy(example, scene_path)
    before_example = example.read_text(encoding="utf-8")

    out = ch.register_objects({
        "objects": [
            {"name": "Red Mug", "aliases": ["mug", "cup"], "role": "pickable"},
            {"id": "blue_bin", "name": "Blue Bin", "role": "container"},
        ]
    })
    assert len(out["objects"]) == 2
    assert ch.objects_path().is_file()
    vocab = json.loads(ch.vocab_path().read_text(encoding="utf-8"))
    assert any("mug" in k for k in vocab) or "red mug" in vocab

    # example template must stay untouched
    assert example.read_text(encoding="utf-8") == before_example

    data = yaml.safe_load(scene_path.read_text(encoding="utf-8"))
    assert isinstance(data.get("objects"), dict)
    assert "red_mug" in data["objects"]
    # ObjectDef forbids unknown keys like "description"
    assert "description" not in data["objects"]["red_mug"]
    labels = data["objects"]["red_mug"].get("class_labels") or []
    assert any("mug" in str(x).lower() or "red" in str(x).lower() for x in labels)


def test_register_creates_a_scene_when_the_controller_has_none(ch, repo):
    (repo / "computer-vision" / "data").mkdir(parents=True, exist_ok=True)
    (repo / "computer-vision" / "logs").mkdir(parents=True, exist_ok=True)
    example = ch.ctrl_cfg / "scene.example.yaml"
    before = example.read_text(encoding="utf-8")
    scene_path = ch.ctrl_cfg / "scene.yaml"
    if scene_path.is_file():
        scene_path.unlink()
    ch.register_objects({"objects": [{"name": "Red Mug", "role": "pickable"}]})
    assert example.read_text(encoding="utf-8") == before
    data = yaml.safe_load(scene_path.read_text(encoding="utf-8"))
    assert "red_mug" in data["objects"]
    assert "orange_screw_03" in data["objects"]
    mug = data["objects"]["red_mug"]
    assert mug["grasp_target"] == "red_mug_grasp"
    assert "station_item" not in mug
    bucket_y = data["targets"]["blue_bucket_01_grasp"]["pose_m_rad"][1]
    mug_y = data["targets"]["red_mug_grasp"]["pose_m_rad"][1]
    assert mug_y != bucket_y
    assert -0.38 <= mug_y <= 0.38
    saved = json.loads(ch.objects_path().read_text(encoding="utf-8"))
    assert saved["objects"][0]["spot"] == "free"
    assert saved["objects"][0]["grasp_m"][1] == mug_y
    SceneConfig.model_validate(data)
    example_after = example.read_text(encoding="utf-8")
    ch.apply()
    assert example.read_text(encoding="utf-8") == example_after
    again = yaml.safe_load(scene_path.read_text(encoding="utf-8"))
    assert again["objects"]["red_mug"]["grasp_target"] == "red_mug_grasp"
    assert again["targets"]["red_mug_grasp"]["pose_m_rad"][1] != again["targets"]["blue_bucket_01_grasp"]["pose_m_rad"][1]
    SceneConfig.model_validate(again)


def test_skill_grasp_follows_the_scene_the_controller_loads(ch, repo):
    (repo / "computer-vision" / "data").mkdir(parents=True, exist_ok=True)
    (repo / "computer-vision" / "logs").mkdir(parents=True, exist_ok=True)
    example = ch.ctrl_cfg / "scene.example.yaml"
    scene_path = ch.ctrl_cfg / "scene.yaml"
    if not scene_path.is_file():
        shutil.copy(example, scene_path)
    other_dir = ch.ctrl_cfg / "scenes"
    other_dir.mkdir(exist_ok=True)
    other = other_dir / "shifted.yaml"
    shifted = yaml.safe_load(example.read_text(encoding="utf-8"))
    for target in (shifted.get("targets") or {}).values():
        pose = target.get("pose_m_rad") if isinstance(target, dict) else None
        if isinstance(pose, list) and len(pose) >= 2:
            pose[1] = float(pose[1]) - 0.1
    other.write_text(yaml.safe_dump(shifted), encoding="utf-8")
    catalog = ch.catalog_path.read_text(encoding="utf-8").replace(
        "scene_file: scene.example.yaml", "scene_file: shifted.yaml", 1
    )
    ch.catalog_path.write_text(catalog, encoding="utf-8")
    ch.register_objects({"objects": [{"name": "Red Mug", "role": "pickable"}]})
    saved = json.loads(ch.objects_path().read_text(encoding="utf-8"))
    live = yaml.safe_load(scene_path.read_text(encoding="utf-8"))
    copy = yaml.safe_load(other.read_text(encoding="utf-8"))
    assert saved["objects"][0]["grasp_m"][1] == live["targets"]["red_mug_grasp"]["pose_m_rad"][1]
    assert saved["objects"][0]["grasp_m"][1] != copy["targets"]["red_mug_grasp"]["pose_m_rad"][1]
