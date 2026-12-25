from fastapi import FastAPI

app = FastAPI(title="Autopay Katha Tools")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
