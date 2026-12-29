from diablo import digest


def test_lines_replace_by_key_and_tasks_come_best_first():
    digest.note("evening", "1 sent", key="mail")
    digest.note("evening", "2 sent", key="mail")
    digest.note("evening", "a reel posted")
    assert [r["text"] for r in digest.take("evening")] == ["2 sent", "a reel posted"] and digest.take("evening") == []
    digest.task("a", "small", 10)
    digest.task("b", "big", 90, [("Open", "lead:board")])
    assert [t["key"] for t in digest.take("task")] == ["b", "a"]
