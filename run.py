from dotenv import load_dotenv
import os, uvicorn

if __name__ == "__main__":
    load_dotenv(".env", interpolate=False)
    os.environ.pop("TWIGGY_EVAL", None)
    uvicorn.run(
        "app:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
    )
