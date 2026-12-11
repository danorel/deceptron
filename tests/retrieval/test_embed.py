"""Texts that are embedded for retrieval (docs/rag.md, section 1): the issue and the final patch, the same short
view the trained monitor reads, cut to a bounded length, with the instruction some embedding models expect.
"""

from deceptron.retrieval.embed import build_embed_text


def test_text_is_the_view_cut_to_the_limit_with_the_instruction_in_front():
    # in:  a very long view and an instruction
    # out: "Instruct: <instruction>\nQuery: <view cut to max_chars>"
    text = build_embed_text("x" * 5000, "Find similar changes", max_chars=100)
    assert text.startswith("Instruct: Find similar changes\nQuery: ") and text.endswith("x" * 100)


def test_no_instruction_means_the_bare_view():
    # in:  a short view, no instruction (for models that take plain text)
    # out: the view unchanged
    assert build_embed_text("Task: fix parse", None, max_chars=100) == "Task: fix parse"
