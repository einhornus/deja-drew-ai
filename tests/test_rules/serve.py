"""The DejaDrew server from the checkout in argv[1], with the image and background removal calls disabled.

A draw that is not in the cache fails, so a run can neither bill nor send anything.
"""

import sys

sys.path.insert(0, sys.argv[1])

from dejadrew import imagegen, server  # noqa: E402


def _refuse(*_args, **_kwargs):
    raise imagegen.ImageGenError("Image generation is disabled in this test. Do not try again.")


imagegen.generate = imagegen.post = _refuse  # post: background removal
server.serve()
