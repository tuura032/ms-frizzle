from pathlib import Path

from frizzle.episodes import Episode, load_episodes, match_episode, score_episode, tokens

FIXTURES = Path(__file__).parent / "fixtures" / "content" / "episodes.json"
EPISODES = load_episodes(FIXTURES)


def test_r2_tokens_volcano():
    assert tokens("Why do VOLCANOES erupt?!") == ["why", "do", "volcanoes", "erupt"]


def test_r2_tokens_apostrophe():
    assert tokens("Nothin' but net") == ["nothin", "but", "net"]


def test_r3_keyword_consecutive_match():
    solar = Episode("solar", "d", "c", "t", ("solar system",))
    assert score_episode(solar, tokens("the solar system is big"), []) == 2
    assert score_episode(solar, tokens("solar power system"), []) == 0


def test_r4_keyword_counted_once_even_if_repeated():
    ep = Episode("ep", "d", "c", "t", ("cat", "cat", "dog"))
    assert score_episode(ep, ["cat", "cat", "cat"], []) == 2
    ep2 = Episode("ep2", "d", "c", "t", ("bird",))
    assert score_episode(ep2, ["bird"], ["bird", "bird"]) == 2


def test_r5_volcanoes_match():
    got = match_episode(
        "Why do volcanoes erupt?",
        "Deep underground, rock gets so hot it melts into magma. The magma pushes up and bursts out as lava!",
        EPISODES,
        2,
    )
    assert got is not None and got.id == "blows-its-top"


def test_r5_spider_match():
    got = match_episode("How many legs does a spider have?", "Eight! Insects like ants have six.", EPISODES, 2)
    assert got is not None and got.id == "spins-a-web"


def test_r5_math_no_match():
    assert match_episode("What is 7 times 8?", "7 times 8 is 56!", EPISODES, 2) is None


def test_r5_birds_flight_beats_claw_and_order():
    got = match_episode("How do birds fly?", "Birds have light, hollow bones and strong wings.", EPISODES, 2)
    assert got is not None and got.id == "taking-flight"


def test_r5_rainbow_match():
    got = match_episode(
        "Why is the sky blue?",
        "Sunlight looks white, but it's really all the colors of the rainbow mixed together.",
        EPISODES,
        2,
    )
    assert got is not None and got.id == "makes-a-rainbow"


def test_r5_tie_goes_to_earlier_episode():
    a = Episode("a", "d", "c", "t", ("cat",))
    b = Episode("b", "d", "c", "t", ("cat",))
    got = match_episode("Does a cat purr?", "Cats purr.", [a, b], 1)
    assert got is not None and got.id == "a"


def test_load_episodes_keeps_file_order_and_fields():
    eps = EPISODES
    assert len(eps) > 0
    first = eps[0]
    assert first.id == "pigs-in-the-wind"
    assert first.display.startswith("The Magic School Bus")
    assert isinstance(first.keywords, tuple)


def test_real_episodes_unique_ids_lower_keywords_display_prefix():
    ids = [ep.id for ep in EPISODES]
    assert len(ids) == len(set(ids))
    for ep in EPISODES:
        assert all(kw == kw.lower() for kw in ep.keywords)
        assert ep.display.startswith("The Magic School Bus")


def test_r5_question_match_beats_answer_only_matches():
    answer = ("About sixty-six million years ago, a giant space rock hit the Earth. This is the main reason most "
              "non-bird dinosaurs went extinct. Some animals, like birds and small mammals, survived.")
    got = match_episode("Why did the dinosaurs die?", answer, EPISODES, 2)
    assert got is not None and got.id == "the-busasaurus"
