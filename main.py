import logging

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from services.ai_service import extract_document_data
from services.asycuda_service import build_asycuda_xml

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="Trade Document to XML API")

# បើក CORS ឱ្យ Frontend Vue 3 អាចភ្ជាប់មកកាន់ Backend បាន
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def health_check():
    return {"status": "running", "message": "Backend API is ready"}


@app.post("/api/convert")
async def convert_document(
    file: UploadFile = File(...), doc_type: str = Form(...)
):
    try:
        file_bytes = await file.read()
        mime_type = file.content_type

        # ផ្ទៀងផ្ទាត់ MIME Type បើសិនជា Browser មិនបានកំណត់ច្បាស់
        if not mime_type or mime_type == "application/octet-stream":
            filename = (file.filename or "").lower()
            if filename.endswith(".pdf"):
                mime_type = "application/pdf"
            elif filename.endswith((".png", ".jpg", ".jpeg")):
                mime_type = "image/jpeg"
            else:
                raise HTTPException(
                    status_code=400,
                    detail="File as PDF ឬ image (JPG, PNG)",
                )

        # ១. ទាញទិន្នន័យជា JSON តាមរយៈ AI
        extracted_json = await extract_document_data(
            file_bytes, mime_type, doc_type
        )

        # ២. បម្លែង JSON ទៅជា ASYCUDA XML
        xml_output = build_asycuda_xml(extracted_json, doc_type=doc_type)

        return {
            "status": "success",
            "filename": file.filename,
            "xml_data": xml_output,
        }

    except HTTPException:
        raise
    except TimeoutError:
        logger.exception("Document conversion timed out")
        return JSONResponse(
            status_code=504,
            content={
                "status": "error",
                "error": "AI service timed out while reading the document. "
                "Please try again.",
            },
        )
    except Exception as e:
        logger.exception("Document conversion failed")
        return JSONResponse(
            status_code=500,
            content={"status": "error", "error": str(e) or "Conversion failed"},
        )