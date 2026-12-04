"""Keep local tests from writing to a configured shared S3 runtime."""

import os

os.environ["S3_STATE_BUCKET"] = ""
os.environ["SESSION_SIGNING_SECRET"] = "test-only-session-signing-secret-32-characters"
os.environ["GITHUB_APP_ID"] = ""
os.environ["GITHUB_PRIVATE_KEY"] = ""
os.environ["GITHUB_PRIVATE_KEY_PATH"] = ""
os.environ["GITHUB_INSTALLATION_ID"] = ""
os.environ["GITHUB_ORG"] = ""
