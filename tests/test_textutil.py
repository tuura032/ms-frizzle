from frizzle.textutil import clean_answer, find_banned, normalize_question, truncate_words


def test_r6_normalize_question():
    assert normalize_question("  why   is\nthe sky\tblue? ") == "why is the sky blue?"


def test_r7_find_banned_no_substring_match():
    assert find_banned("Hello there", ["hell"]) is None


def test_r7_find_banned_phrase():
    assert find_banned("As an AI, I", ["as an AI"]) == "as an AI"


def test_r7_find_banned_case_insensitive():
    assert find_banned("I'm a GPT-style helper", ["GPT"]) == "GPT"


def test_r7_find_banned_first_in_list_order():
    assert find_banned("a cat and a dog", ["dog", "cat"]) == "dog"


def test_r8_truncate_sentence_cut():
    assert truncate_words("A b c d e f. g h i j k l.", 10) == "A b c d e f."


def test_r8_truncate_ellipsis_cut():
    assert (
        truncate_words("One two three. Four five six seven eight nine ten eleven twelve.", 10)
        == "One two three. Four five six seven eight nine ten…"
    )


def test_r8_truncate_short_unchanged():
    assert truncate_words("Short answer.", 10) == "Short answer."


def test_r8_truncate_keeps_paragraph_break_before_cut():
    assert truncate_words("Para one two.\n\nThree four five.", 3) == "Para one two."


def test_r9_clean_answer_markdown_example():
    text = "<think>hmm</think>\n## Wow\n- **Bees** make honey.\n- They dance.\n\nCool!"
    assert clean_answer(text, 120, []) == ("Wow Bees make honey. They dance.\n\nCool!", None)


def test_r9_clean_answer_empty():
    assert clean_answer("<think>all of it</think>", 120, []) == ("", "empty")


def test_r9_clean_answer_trailing_thinkend_keeps_text_after():
    assert clean_answer("answer here</think> tail", 120, []) == ("tail", None)
    assert clean_answer("</think> fine", 120, []) == ("fine", None)


def test_r9_clean_answer_banned():
    got = clean_answer("Sure, GPT says so.", 120, ["GPT"])
    assert got == ("Sure, GPT says so.", "banned")


def test_r9_clean_answer_truncates_words():
    assert clean_answer("A b c d e f. g h i j k l.", 10, []) == ("A b c d e f.", None)


def test_r9_clean_answer_emphasis_star():
    assert clean_answer("*bold* and __under__ and `code`", 120, []) == ("bold and under and code", None)
