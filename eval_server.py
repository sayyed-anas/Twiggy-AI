"""Run simulated judges' accounts in a separate process and SQLite file."""

import os, uvicorn

if __name__ == "__main__":
    os.environ["TWIGGY_EVAL"] = "1"
    uvicorn.run(
        "app:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8001")),
    )
