from examples.demo import run


def test_recovery(capsys):
    assert run() == (["main"] * 3, ["spare"])
    assert "north down -> south/spare 200 Mint" in capsys.readouterr().out
