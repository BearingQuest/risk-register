"""An `Emitted` that `emit` did not make, and a `Rendered` that no `render_*` function made, for
tests of the writers only.

`RegisterFs` writes only an `Emitted`, and only `emit` can make one. A test of the writers that
needs bytes `emit` would never produce (over `MAX_BYTES`, arbitrary content) forges one here.
Nothing in `src/` may do this: tests/test_architecture.py scans `src/` for the token.
"""

from bearing_register.scaffold import _RENDER_TOKEN, Rendered
from bearing_register.yamlio.emitter import _TOKEN, Emitted


def forge_emitted_for_tests(data: bytes) -> Emitted:
    return Emitted(data, _TOKEN)


def forge_rendered_for_tests(text: str) -> Rendered:
    return Rendered(text, _RENDER_TOKEN)
