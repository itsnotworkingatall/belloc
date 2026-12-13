from belloc.lint import is_sound_word


def test_interjections():
    for w in ("Ооо", "хм", "хмм", "хммм", "угу-угу", "ой-ёй-ёй"):
        assert is_sound_word(w), w


def test_onomatopoeia():
    for w in ("ха-ха-ха", "цок-цок", "плюх-плюх"):
        assert is_sound_word(w), w


def test_not_sound():
    for w in ("эмоцыя", "эмацыйны", "пустее", "модерну", "САСТАРЕЛАЕ"):
        assert not is_sound_word(w), w
