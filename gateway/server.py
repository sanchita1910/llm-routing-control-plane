import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


if __name__ == "__main__":
    uvicorn.run(
        "gateway.app:app",
        host="127.0.0.1",
        port=int(os.getenv("GATEWAY_PORT", "28000")),
    )
