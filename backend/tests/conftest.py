"""Keep local tests from writing to a configured shared S3 runtime."""

import os

os.environ["S3_STATE_BUCKET"] = ""
