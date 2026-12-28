"""The simulator (ml/) has its own copy of the limit of wrong codes, because it cannot import the
service: that needs the database."""

import ast
from datetime import timedelta
from pathlib import Path

from app.services import redemption

SIMULATOR = Path(__file__).parents[2] / "ml" / "simulate.py"


def constant(name: str) -> str:
    """The text to the right of "NAME =" in the simulator."""
    [value] = [
        node.value
        for node in ast.parse(SIMULATOR.read_text()).body
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == name
    ]
    return ast.unparse(value)


def test_the_simulator_stops_wrong_codes_as_the_application_does():
    assert constant("MOST_WRONG") == str(redemption.MOST_WRONG)
    call = ast.parse(constant("WRONG_WITHIN"), mode="eval").body
    assert ast.unparse(call.func) == "timedelta"
    amounts = {each.arg: ast.literal_eval(each.value) for each in call.keywords}
    assert timedelta(**amounts) == redemption.WRONG_WITHIN
