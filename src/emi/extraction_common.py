"""Private shared limits for the closed synthetic HTML/CSV profiles."""
from .security import ContractError, walk

MAX_INPUT = 64 * 1024
MAX_ROWS = 20
MAX_COLUMNS = 10
MAX_FRAGMENTS = 100
MAX_CANDIDATES = 25
MAX_LITERAL = 512
MAX_ENVELOPE = 150_000

def fail(code):
    raise ContractError(code)

def check_literal(text):
    if len(text) > MAX_LITERAL:
        fail("LITERAL_LIMIT")
    walk(text)

def fragment(raw, locator, role):
    check_literal(raw)
    return {"raw": raw, "locator": locator, "role": role}
