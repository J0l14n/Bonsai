import os
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="Bonsái - Búsqueda web", version="1.0.1")

# Para desarrollo. En producción restringe allow_origins a los orígenes necesarios.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
TAVILY_URL = "https://api.tavily.com/search"


class SearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=400)


@app.get("/health")
async def health():
    return {"ok": True, "service": "bonsai-search"}


@app.post("/api/search")
async def search(request: SearchRequest):
    if not TAVILY_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="El servidor no tiene configurada la variable TAVILY_API_KEY.",
        )

    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="La consulta está vacía.")

    payload = {
        "query": query,
        "search_depth": "basic",
        "topic": "general",
        "max_results": 6,
        "include_answer": False,
        "include_raw_content": False,
    }
    headers = {
        "Authorization": f"Bearer {TAVILY_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            response = await client.post(TAVILY_URL, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="La búsqueda externa tardó demasiado.")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            detail = "Tavily rechazó la clave API. Verifica TAVILY_API_KEY."
        elif exc.response.status_code == 429:
            detail = "Se alcanzó el límite de solicitudes de Tavily. Revisa tu cuota."
        else:
            detail = f"El proveedor de búsqueda respondió HTTP {exc.response.status_code}."
        raise HTTPException(status_code=502, detail=detail)
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status_code=502, detail="No se pudo consultar el proveedor de búsqueda.")

    results = []
    for item in data.get("results", []):
        url = str(item.get("url", "")).strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue
        results.append({
            "title": str(item.get("title") or "Sin título"),
            "snippet": str(item.get("content") or ""),
            "url": url,
            "source": parsed.netloc,
        })

    return {"results": results}
