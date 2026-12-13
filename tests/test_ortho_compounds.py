from belloc.ortho import word_problems


def test_compounds_allowed():
    for w in ("трохсотгадовая", "двухпавярховы", "разведінфармацыя",
              "медінстытут", "найагіднейшыя", "найяснейшы"):
        assert word_problems(w) == [], (w, word_problems(w))


def test_typos_still_flagged():
    assert word_problems("трохсодгадовая")
    assert word_problems("разветінфармацыя")
