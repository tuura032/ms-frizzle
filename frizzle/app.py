import random
import re
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory

from frizzle import paths
from frizzle.config import load_config
from frizzle.episodes import load_episodes
from frizzle.llm import LLMClient, LLMUnavailable
from frizzle.pipeline import ask, load_prompts
from frizzle.store import Store
from frizzle.textutil import normalize_question
from frizzle.tts import Speaker, cache_name, prune_audio
from frizzle import voices
from frizzle.voice import Transcriber, VoiceBadReply, VoiceUnavailable

CONV_ID = re.compile(r"^[0-9a-f]{32}$")
STATIC_DIR = Path(__file__).resolve().parent / "static"
ART_NAMES = ("hero", "avatar")
ART_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")
MAX_AUDIO_BYTES = 8 * 1024 * 1024  # a kid's question is a few seconds long

EMPTY_QUESTION_MSG = "Please type a question first!"
LONG_QUESTION_MSG = "That question is too long. Can you ask it in fewer words?"
GENERIC_BAD_MSG = "Something went wrong. Try again!"
NO_AUDIO_MSG = "I didn't hear anything. Can you try again?"
VOICE_OFF_MSG = "Listening isn't set up yet. Can you type it instead?"


def create_app(cfg=None, store=None, llm_factory=None, episodes=None, prompts=None, rng=None, transcriber=None, speaker_factory=None, audio_dir=None) -> Flask:
    if cfg is None:
        cfg = load_config(paths.config_path())
    if store is None:
        store = Store(paths.db_path())
    if llm_factory is None:
        llm_factory = lambda p: LLMClient(p, paths.log_path())
    if episodes is None:
        episodes = load_episodes(paths.content_dir() / "episodes.json")
    if prompts is None:
        prompts = load_prompts(paths.content_dir())
    if rng is None:
        rng = random.Random()
    if transcriber is None and paths.transcribe_url():
        transcriber = Transcriber(
            paths.transcribe_url(), paths.transcribe_model(), log_path=paths.log_path()
        )
    if speaker_factory is None and paths.speech_url():
        def speaker_factory(voice):
            return Speaker(
                paths.speech_url(), voice, paths.speech_speed(), log_path=paths.log_path()
            )

    speakers: dict = {}

    def active_voice() -> str:
        saved = store.get_setting("speaker")
        return saved if saved in voices.ALL_IDS else paths.speech_voice()

    def speaker_for(voice: str):
        if speaker_factory is None:
            return None
        if voice not in speakers:
            speakers[voice] = speaker_factory(voice)
        return speakers[voice]

    audio_dir = Path(audio_dir) if audio_dir else paths.audio_dir()
    audio_dir.mkdir(parents=True, exist_ok=True)
    prune_audio(audio_dir)

    store.prune(datetime.now(timezone.utc), cfg.transcript_days)

    provider_ids = {p.id for p in cfg.providers}
    clients: dict = {}

    def active_provider_id() -> str:
        pid = store.get_setting("provider")
        return pid if pid in provider_ids else cfg.default_provider

    def client_for(provider_id: str):
        if provider_id not in clients:
            clients[provider_id] = llm_factory(cfg.provider(provider_id))
        return clients[provider_id]

    def authorized() -> bool:
        pin = request.headers.get("X-Parent-Pin")
        return pin is not None and pin == cfg.parent_pin

    def bad_request(message: str):
        return jsonify(error="bad_request", message=message), 400

    app = Flask("frizzle", static_folder=None)

    @app.get("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html")

    @app.get("/parent")
    def parent_page():
        return send_from_directory(STATIC_DIR, "parent.html")

    @app.get("/static/<path:filename>")
    def static_file(filename: str):
        return send_from_directory(STATIC_DIR, filename)

    # Pictures: an owner file in content/art/ (hero.png, avatar.jpg, ...) wins over the built-in SVG.
    @app.get("/art/<name>")
    def art(name: str):
        if name not in ART_NAMES:
            return jsonify(error="not_found"), 404
        art_dir = paths.content_dir() / "art"
        for ext in ART_EXTS:
            if (art_dir / (name + ext)).is_file():
                return send_from_directory(art_dir, name + ext, max_age=300)
        return send_from_directory(STATIC_DIR / "img", name + ".svg", max_age=300)

    @app.get("/api/health")
    def health():
        return jsonify(ok=True)

    @app.get("/api/starters")
    def starters():
        try:
            n = int(request.args.get("n", 6))
        except (TypeError, ValueError):
            n = 6
        n = max(1, min(n, len(cfg.starters)))
        return jsonify(starters=rng.sample(cfg.starters, n))

    @app.get("/api/voice")
    def kid_voice():
        return jsonify(voice=store.get_setting("voice", "auto"))

    # Whether the mic button should appear at all (owner sets it in compose).
    @app.get("/api/listening")
    def listening():
        return jsonify(listening=transcriber is not None)

    @app.post("/api/transcribe")
    def transcribe_route():
        if transcriber is None:
            return jsonify(error="listening_unavailable", message=VOICE_OFF_MSG), 503
        f = request.files.get("audio")
        if f is None or not f.filename:
            return bad_request(NO_AUDIO_MSG)
        data = f.read()
        if not data or len(data) > MAX_AUDIO_BYTES:
            return bad_request(NO_AUDIO_MSG if not data else LONG_QUESTION_MSG)
        try:
            text = transcriber.transcribe(data, f.filename)
        except VoiceBadReply:
            return bad_request(NO_AUDIO_MSG)
        except VoiceUnavailable:
            return jsonify(error="listening_unavailable", message=cfg.canned["unavailable"]), 503
        text = normalize_question(text)
        if not text:
            return bad_request(NO_AUDIO_MSG)
        if len(text) > cfg.max_question_chars:
            return bad_request(LONG_QUESTION_MSG)
        return jsonify(question=text)

    # Whether a server voice is configured (the page prefers it over the browser's).
    @app.get("/api/speaking")
    def speaking():
        voice = active_voice() if speaker_factory else ""
        return jsonify(
            speaking=bool(speaker_factory),
            voice=voice,
            voices=(voices.as_options() if speaker_factory else []),
        )

    # Spoken answer for one stored turn. Only saved answers can be voiced, so this
    # cannot be used to make the server say arbitrary text. Cached per answer+voice.
    @app.get("/api/speech")
    def speech():
        if speaker_factory is None:
            return jsonify(error="speaking_unavailable", message=cfg.canned["unavailable"]), 503
        try:
            turn_id = int(request.args.get("turn_id", ""))
        except (TypeError, ValueError):
            return bad_request(GENERIC_BAD_MSG)
        text = store.answer(turn_id)
        if text is None:
            return jsonify(error="not_found"), 404
        voice = active_voice()
        speaker = speaker_for(voice)
        path = audio_dir / cache_name(text, voice)
        if not path.is_file():
            try:
                audio = speaker.synthesize(text)
            except (VoiceBadReply, VoiceUnavailable):
                return jsonify(error="speaking_unavailable", message=cfg.canned["unavailable"]), 503
            tmp = path.with_suffix(".part")
            tmp.write_bytes(audio)
            tmp.replace(path)
        return send_file(path, mimetype="audio/wav", max_age=86400)

    # --- Speaker toggle (grown-ups page) ---
    @app.get("/api/parent/speaker")
    def parent_speaker():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        return jsonify(
            voice=active_voice(),
            speaking=bool(speaker_factory),
            voices=(voices.as_options() if speaker_factory else []),
        )

    @app.put("/api/parent/speaker")
    def parent_set_speaker():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        body = request.get_json(silent=True)
        v = body.get("voice") if isinstance(body, dict) else None
        if not isinstance(v, str) or not voices.is_known(v):
            return bad_request("Pick one of the listed voices.")
        store.set_setting("speaker", v)
        return jsonify(voice=v)

    @app.post("/api/ask")
    def ask_route():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return bad_request(GENERIC_BAD_MSG)
        cid = body.get("conversation_id")
        question = body.get("question")
        if not isinstance(cid, str) or not CONV_ID.match(cid) or not isinstance(question, str):
            return bad_request(GENERIC_BAD_MSG)
        question = normalize_question(question)
        if not question:
            return bad_request(EMPTY_QUESTION_MSG)
        if len(question) > cfg.max_question_chars:
            return bad_request(LONG_QUESTION_MSG)
        client = client_for(active_provider_id())
        history = store.history(cid, cfg.history_turns)
        episode_shown = store.episode_shown(cid)
        now = datetime.now(timezone.utc)
        try:
            result = ask(
                question,
                history,
                llm=client,
                cfg=cfg,
                prompts=prompts,
                episodes=episodes,
                episode_shown=episode_shown,
                rng=rng,
            )
        except LLMUnavailable:
            store.add_turn(
                conversation_id=cid,
                created_at=now,
                question=question,
                answer=cfg.canned["unavailable"],
                kind="",
                source="error",
                reason="",
                episode_id=None,
                model="",
                ms_classify=0,
                ms_answer=0,
                flagged=False,
            )
            return jsonify(error="model_unavailable", message=cfg.canned["unavailable"]), 503
        turn_id = store.add_turn(
            conversation_id=cid,
            created_at=now,
            question=question,
            answer=result.answer,
            kind=result.kind,
            source=result.source,
            reason=result.reason,
            episode_id=result.episode.id if result.episode else None,
            model=result.model,
            ms_classify=result.ms_classify,
            ms_answer=result.ms_answer,
            flagged=result.flagged,
        )
        episode = (
            {"id": result.episode.id, "display": result.episode.display}
            if result.episode
            else None
        )
        return jsonify(
            turn_id=turn_id,
            answer=result.answer,
            kind=result.kind,
            source=result.source,
            suggestion=result.suggestion,
            episode=episode,
        )

    @app.get("/api/parent/status")
    def parent_status():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        pid = active_provider_id()
        provider = cfg.provider(pid)
        client = client_for(pid)
        try:
            model = client.model_name()
        except LLMUnavailable:
            model = None
        return jsonify(
            provider={"id": provider.id, "label": provider.label},
            model=model,
            reachable=client.ping(),
        )

    @app.get("/api/parent/providers")
    def parent_providers():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        return jsonify(
            providers=[{"id": p.id, "label": p.label} for p in cfg.providers],
            active=active_provider_id(),
        )

    @app.put("/api/parent/providers")
    def parent_set_provider():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        body = request.get_json(silent=True)
        pid = body.get("active") if isinstance(body, dict) else None
        if not isinstance(pid, str) or pid not in provider_ids:
            return bad_request("Unknown provider id.")
        store.set_setting("provider", pid)
        return jsonify(active=pid)

    @app.get("/api/parent/voice")
    def parent_voice():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        return jsonify(voice=store.get_setting("voice", "auto"))

    @app.put("/api/parent/voice")
    def parent_set_voice():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        body = request.get_json(silent=True)
        v = body.get("voice") if isinstance(body, dict) else None
        if not isinstance(v, str) or not v.strip() or len(v) > 200:
            return bad_request("Voice must be a short non-empty string.")
        store.set_setting("voice", v)
        return jsonify(voice=v)

    @app.get("/api/parent/conversations")
    def parent_conversations():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        flagged_only = request.args.get("flagged") == "1"
        try:
            limit = int(request.args.get("limit", 50))
        except (TypeError, ValueError):
            limit = 50
        return jsonify(conversations=store.conversations(flagged_only=flagged_only, limit=limit))

    @app.delete("/api/parent/conversations")
    def parent_delete_conversations():
        if not authorized():
            return jsonify(error="unauthorized"), 401
        return jsonify(deleted=store.delete_all())

    return app
