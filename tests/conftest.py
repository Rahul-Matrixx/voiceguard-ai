"""Keep pytest audit writes isolated from the developer's runtime database."""
import os
from pathlib import Path


TEST_DATABASE = Path(__file__).resolve().parents[1] / "test_voiceguard.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DATABASE.as_posix()}"
