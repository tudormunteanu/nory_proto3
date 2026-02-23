import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROTO_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROTO_DIR.parent / "data"

PROVIDER_HOST = os.getenv(
    "PROVIDER_HOST",
    "https://bedrock-runtime.eu-west-1.amazonaws.com/openai/v1",
)
PROVIDER_AUTH = os.getenv("AI_API_AUTHORIZATION", "AI_API_AUTHORIZATION_REPLACE_ME")
CHAT_MODEL = os.getenv("CHAT_MODEL", "openai.gpt-oss-120b-1:0")

MAX_TOOL_ITERATIONS = 10
DEFAULT_RUNS = 3
