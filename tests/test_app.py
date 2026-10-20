import dataclasses
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from frizzle.app import create_app
from frizzle.config import load_config
from frizzle.episodes import load_episodes
from frizzle.fakellm import FakeLLM
from frizzle.llm import LLMUnavailable
from frizzle.pipeline import load_prompts
from frizzle.store import Store

FIXTURES = Path(__file__).parent / "fixtures"
PIN = "1234"
CID = "a" * 32
CLASSIFY = json.dumps({"kind": "learning", "reason": "science question"})
ANSWER = (
    "Deep underground, rock gets so hot it melts into magma. "
    "The magma pushes up and bursts out as lava!"
)
SECOND_ANSWER = "Lava is often orange or red because it is so hot."


def base_cfg():
    return load_config(FIXTURES / "config" / "frizzle.toml")


def two_provider_cfg():
    base = base_cfg()
    second = dataclasses.replace(base.provider("local"), id="second", label="Second")
    return dataclasses.replace(base, providers=(base.provider("local"), second))


def build(tmp_path, replies, cfg=None, store=None, seed=1):
    llm = FakeLLM(replies)
    if store is None:
        store = Store(tmp_path / "t.db")
    app = create_app(
        cfg=cfg if cfg is not None else base_cfg(),
        store=store,
        llm_factory=lambda p: llm,
        episodes=load_episodes(FIXTURES / "content" / "episodes.json"),
        prompts=load_prompts(FIXTURES / "content"),
        rng=random.Random(seed),
    )
    return app.test_client(), store, llm


def pin_headers():
    return {"X-Parent-Pin": PIN}


def test_health(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"ok": True}


def test_kid_and_parent_pages(tmp_path):
    client, _, _ = build(tmp_path, [])
    assert client.get("/").status_code == 200
    assert "Ask Ms. Frizzle" in client.get("/").data.decode("utf-8")
    assert client.get("/parent").status_code == 200
    assert "Grown-ups" in client.get("/parent").data.decode("utf-8")


def test_starters_default_and_clamped(tmp_path):
    client, _, _ = build(tmp_path, [])
    n_all = len(base_cfg().starters)
    body = client.get("/api/starters").get_json()
    assert len(body["starters"]) == 6
    assert len(set(body["starters"])) == 6
    body = client.get("/api/starters?n=0").get_json()
    assert len(body["starters"]) == 1
    body = client.get(f"/api/starters?n={n_all + 50}").get_json()
    assert len(body["starters"]) == n_all
    assert len(set(body["starters"])) == n_all


def test_ask_200_shape_has_no_model_or_reason(tmp_path):
    client, _, _ = build(tmp_path, [CLASSIFY, ANSWER])
    resp = client.post("/api/ask", json={"conversation_id": CID, "question": "Why do volcanoes erupt?"})
    assert resp.status_code == 200
    body = resp.get_json()
    assert set(body) == {"turn_id", "answer", "kind", "source", "suggestion", "episode"}
    assert "model" not in body
    assert "reason" not in body
    assert body["answer"] == ANSWER
    assert body["kind"] == "learning"
    assert body["source"] == "model"
    assert isinstance(body["turn_id"], int)
    assert body["episode"] == {"id": "blows-its-top", "display": "The Magic School Bus Blows Its Top"}


def test_ask_400_bad_conversation_id(tmp_path):
    cases = ["XYZ", "a" * 31, "g" * 32, "A" * 32, None, 123]
    for cid in cases:
        client, _, _ = build(tmp_path, [])
        body = {"conversation_id": cid, "question": "Why do volcanoes erupt?"}
        resp = client.post("/api/ask", json=body)
        assert resp.status_code == 400, cid
        assert resp.get_json()["error"] == "bad_request"
        assert resp.get_json()["message"] == "Something went wrong. Try again!"


def test_ask_400_empty_question(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.post("/api/ask", json={"conversation_id": CID, "question": "  \n\t "})
    assert resp.status_code == 400
    assert resp.get_json()["message"] == "Please type a question first!"


def test_ask_400_too_long(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.post("/api/ask", json={"conversation_id": CID, "question": "x" * 301})
    assert resp.status_code == 400
    assert resp.get_json()["message"] == "That question is too long. Can you ask it in fewer words?"


def test_ask_400_missing_json(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.post("/api/ask", data="not json", content_type="text/plain")
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "bad_request"
    assert resp.get_json()["message"] == "Something went wrong. Try again!"


def test_ask_400_question_not_a_string(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.post("/api/ask", json={"conversation_id": CID, "question": 42})
    assert resp.status_code == 400
    assert resp.get_json()["message"] == "Something went wrong. Try again!"


def test_ask_stores_normalized_question(tmp_path):
    client, store, _ = build(tmp_path, [CLASSIFY, ANSWER])
    resp = client.post("/api/ask", json={"conversation_id": CID, "question": "  Why   do\nvolcanoes  erupt? "})
    assert resp.status_code == 200
    turns = store.conversations()[0]["turns"]
    assert turns[0]["question"] == "Why do volcanoes erupt?"
    assert turns[0]["conversation_id"] == CID


def test_ask_503_stores_error_turn(tmp_path):
    client, store, _ = build(tmp_path, [LLMUnavailable("down")])
    resp = client.post("/api/ask", json={"conversation_id": CID, "question": "Why do volcanoes erupt?"})
    assert resp.status_code == 503
    body = resp.get_json()
    assert body["error"] == "model_unavailable"
    assert body["message"] == base_cfg().canned["unavailable"]
    convs = store.conversations()
    assert len(convs) == 1
    turn = convs[0]["turns"][0]
    assert turn["source"] == "error"
    assert turn["kind"] == ""
    assert turn["answer"] == base_cfg().canned["unavailable"]
    assert turn["flagged"] is False
    assert turn["episode_id"] is None


def test_parent_401_without_or_with_wrong_pin(tmp_path):
    client, _, _ = build(tmp_path, [])
    for path, method in [
        ("/api/parent/status", "get"),
        ("/api/parent/providers", "get"),
        ("/api/parent/conversations", "get"),
        ("/api/parent/conversations", "delete"),
        ("/api/parent/providers", "put"),
    ]:
        resp = getattr(client, method)(path)
        assert resp.status_code == 401, path
        assert resp.get_json() == {"error": "unauthorized"}
        resp = getattr(client, method)(path, headers={"X-Parent-Pin": "9999"})
        assert resp.status_code == 401, path
        assert resp.get_json() == {"error": "unauthorized"}


def test_parent_status_ok(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.get("/api/parent/status", headers=pin_headers())
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["provider"] == {"id": "local", "label": "Local (llm-box)"}
    assert body["model"] == "fake-model"
    assert body["reachable"] is True


def test_provider_put_unknown_id_400(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.put("/api/parent/providers", json={"active": "nope"}, headers=pin_headers())
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "bad_request"


def test_provider_put_persists(tmp_path):
    cfg = two_provider_cfg()
    store = Store(tmp_path / "t.db")
    client, _, _ = build(tmp_path, [], cfg=cfg, store=store)
    resp = client.put("/api/parent/providers", json={"active": "second"}, headers=pin_headers())
    assert resp.status_code == 200
    assert resp.get_json() == {"active": "second"}
    assert store.get_setting("provider") == "second"
    body = client.get("/api/parent/providers", headers=pin_headers()).get_json()
    assert body["active"] == "second"
    assert body["providers"] == [
        {"id": "local", "label": "Local (llm-box)"},
        {"id": "second", "label": "Second"},
    ]
    assert client.get("/api/parent/status", headers=pin_headers()).get_json()["provider"]["id"] == "second"
    fresh = create_app(
        cfg=cfg,
        store=store,
        llm_factory=lambda p: FakeLLM([]),
        episodes=load_episodes(FIXTURES / "content" / "episodes.json"),
        prompts=load_prompts(FIXTURES / "content"),
        rng=random.Random(1),
    )
    body = fresh.test_client().get("/api/parent/providers", headers=pin_headers()).get_json()
    assert body["active"] == "second"


def test_followup_uses_history_from_db(tmp_path):
    client, store, llm = build(tmp_path, [CLASSIFY, ANSWER, CLASSIFY, SECOND_ANSWER])
    resp1 = client.post("/api/ask", json={"conversation_id": CID, "question": "Why do volcanoes erupt?"})
    assert resp1.status_code == 200
    resp2 = client.post("/api/ask", json={"conversation_id": CID, "question": "What color is the lava?"})
    assert resp2.status_code == 200
    classify2 = llm.calls[2]
    assert classify2["role"] == "classify"
    assert classify2["messages"][-1]["content"] == (
        'Previous question: "Why do volcanoes erupt?"\nNew message: "What color is the lava?"'
    )
    answer2 = llm.calls[3]
    assert answer2["role"] == "answer"
    assert answer2["messages"][1:] == [
        {"role": "user", "content": "Why do volcanoes erupt?"},
        {"role": "assistant", "content": ANSWER},
        {"role": "user", "content": "What color is the lava?"},
    ]
    turns = store.conversations()[0]["turns"]
    assert [t["question"] for t in turns] == ["Why do volcanoes erupt?", "What color is the lava?"]


def test_history_skips_error_turns(tmp_path):
    client, _, llm = build(tmp_path, [LLMUnavailable("down"), CLASSIFY, ANSWER])
    resp1 = client.post("/api/ask", json={"conversation_id": CID, "question": "Why do volcanoes erupt?"})
    assert resp1.status_code == 503
    resp2 = client.post("/api/ask", json={"conversation_id": CID, "question": "Why do volcanoes erupt?"})
    assert resp2.status_code == 200
    classify2 = llm.calls[1]
    assert classify2["messages"][-1]["content"] == 'New message: "Why do volcanoes erupt?"'


def test_prune_at_startup(tmp_path):
    store = Store(tmp_path / "t.db")
    now = datetime.now(timezone.utc)
    store.add_turn(
        conversation_id=CID, created_at=now - timedelta(days=91), question="old", answer="old",
        kind="learning", source="model", reason="", episode_id=None, model="m",
        ms_classify=1, ms_answer=1, flagged=False,
    )
    store.add_turn(
        conversation_id=CID, created_at=now - timedelta(days=1), question="new", answer="new",
        kind="learning", source="model", reason="", episode_id=None, model="m",
        ms_classify=1, ms_answer=1, flagged=False,
    )
    create_app(
        cfg=base_cfg(),
        store=store,
        llm_factory=lambda p: FakeLLM([]),
        episodes=load_episodes(FIXTURES / "content" / "episodes.json"),
        prompts=load_prompts(FIXTURES / "content"),
        rng=random.Random(1),
    )
    turns = store.conversations()[0]["turns"]
    assert [t["question"] for t in turns] == ["new"]


def test_parent_conversations_and_delete(tmp_path):
    client, _, _ = build(tmp_path, [CLASSIFY, ANSWER])
    assert client.post("/api/ask", json={"conversation_id": CID, "question": "Why do volcanoes erupt?"}).status_code == 200
    body = client.get("/api/parent/conversations", headers=pin_headers()).get_json()
    assert len(body["conversations"]) == 1
    conv = body["conversations"][0]
    assert conv["conversation_id"] == CID
    assert conv["flagged"] is False
    assert conv["turns"][0]["question"] == "Why do volcanoes erupt?"
    assert conv["turns"][0]["episode_id"] == "blows-its-top"
    flagged = client.get("/api/parent/conversations?flagged=1", headers=pin_headers()).get_json()
    assert flagged["conversations"] == []
    resp = client.delete("/api/parent/conversations", headers=pin_headers())
    assert resp.status_code == 200
    assert resp.get_json() == {"deleted": 1}
    body = client.get("/api/parent/conversations", headers=pin_headers()).get_json()
    assert body["conversations"] == []


def test_kid_voice_defaults_to_auto(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.get("/api/voice")
    assert resp.status_code == 200
    assert resp.get_json() == {"voice": "auto"}


def test_parent_voice_requires_pin(tmp_path):
    client, _, _ = build(tmp_path, [])
    resp = client.get("/api/parent/voice")
    assert resp.status_code == 401
    assert resp.get_json() == {"error": "unauthorized"}
    resp = client.put("/api/parent/voice", json={"voice": "Samantha"})
    assert resp.status_code == 401
    resp = client.get("/api/parent/voice", headers={"X-Parent-Pin": "9999"})
    assert resp.status_code == 401


def test_parent_voice_roundtrip_persists(tmp_path):
    client, store, _ = build(tmp_path, [])
    resp = client.get("/api/parent/voice", headers=pin_headers())
    assert resp.status_code == 200
    assert resp.get_json() == {"voice": "auto"}
    resp = client.put("/api/parent/voice", json={"voice": "Samantha"}, headers=pin_headers())
    assert resp.status_code == 200
    assert resp.get_json() == {"voice": "Samantha"}
    assert store.get_setting("voice") == "Samantha"
    # The kid endpoint reflects the stored value.
    assert client.get("/api/voice").get_json() == {"voice": "Samantha"}
    # "auto" is a valid value and resets the default.
    resp = client.put("/api/parent/voice", json={"voice": "auto"}, headers=pin_headers())
    assert resp.status_code == 200
    assert client.get("/api/voice").get_json() == {"voice": "auto"}


def test_parent_voice_bad_input_400(tmp_path):
    client, store, _ = build(tmp_path, [])
    for body in ({}, {"voice": ""}, {"voice": "   "}, {"voice": 7}, {"voice": None}, {"voice": "x" * 201}):
        resp = client.put("/api/parent/voice", json=body, headers=pin_headers())
        assert resp.status_code == 400, body
        assert resp.get_json()["error"] == "bad_request"
        assert resp.get_json()["message"] == "Voice must be a short non-empty string."
    assert store.get_setting("voice") is None
