from hygiene.checks import Fix
from hygiene.snapshot import Snapshot
from hygiene_bot import check_brake
from test_checks import contact


def fixes(n, obj="contacts"):
    return [Fix(obj, f"h{i}", f"c{i}", "state", "texas", "TX", "state") for i in range(n)]


def snapshot(n_contacts):
    return Snapshot([contact(f"c{i}") for i in range(n_contacts)], [], [])


def test_brake_on_total():
    assert check_brake(fixes(501), snapshot(2000), 500)


def test_brake_on_share_of_object_type():
    assert "40%" in check_brake(fixes(300), snapshot(600), 500)


def test_no_brake_for_normal_run():
    assert check_brake(fixes(200), snapshot(690), 500) is None
