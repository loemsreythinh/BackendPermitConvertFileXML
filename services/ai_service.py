import asyncio
import io
import json
import logging
import os
import shutil

import pypdfium2 as pdfium
from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

import pdfplumber
import pytesseract

logger = logging.getLogger("uvicorn.error")

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    logger.warning(
        "GEMINI_API_KEY is not set. AI document extraction will fail. "
        "Set it in the environment (Render dashboard) or in .env locally."
    )

_client: "genai.Client | None" = None


def get_client() -> "genai.Client":
    global _client
    if _client is None:
        api_key = GEMINI_API_KEY or os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not configured on the server."
            )
        _client = genai.Client(api_key=api_key)
    return _client

MODEL_CANDIDATES = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
]
MODEL_TIMEOUT_SECONDS = 45
MODEL_MAX_ATTEMPTS = 2
MODEL_RETRY_DELAY_SECONDS = 2

TESSERACT_AVAILABLE = shutil.which("tesseract") is not None


class Party(BaseModel):
    code: str = Field(default="")
    name: str = Field(default="")
    address: str = Field(default="")
    country_code: str = Field(default="")
    country_name: str = Field(default="")


class Item(BaseModel):
    item_no: str = Field(default="")
    description: str = Field(default="")
    hs_code: str = Field(default="")
    origin_country_code: str = Field(default="")
    origin_country_name: str = Field(default="")
    quantity: str = Field(default="")
    unit: str = Field(default="")
    packages: str = Field(default="")
    package_type: str = Field(default="")
    marks: str = Field(default="")
    net_weight: str = Field(default="")
    gross_weight: str = Field(default="")
    cbm: str = Field(default="")
    unit_price: str = Field(default="")
    total_value: str = Field(default="")
    currency: str = Field(default="")


class Container(BaseModel):
    item_no: str = Field(default="")
    number: str = Field(default="")
    type: str = Field(default="")
    seal: str = Field(default="")
    packages: str = Field(default="")
    package_type: str = Field(default="")
    gross_weight: str = Field(default="")
    description: str = Field(default="")


class Vehicle(BaseModel):
    item_no: str = Field(default="")
    type: str = Field(default="")
    brand: str = Field(default="")
    model: str = Field(default="")
    year: str = Field(default="")
    condition: str = Field(default="")
    steering: str = Field(default="")
    chassis: str = Field(default="")
    engine: str = Field(default="")
    color: str = Field(default="")
    fuel_type: str = Field(default="")
    engine_power: str = Field(default="")
    engine_power_unit: str = Field(default="")
    max_speed: str = Field(default="")
    additional_information: str = Field(default="")


class DocumentData(BaseModel):
    doc_number: str = Field(default="")
    date: str = Field(default="")
    flow: str = Field(default="")
    office_code: str = Field(default="")
    office_name: str = Field(default="")
    declaration_number: str = Field(default="")
    declaration_date: str = Field(default="")
    exporter: Party = Field(default_factory=Party)
    importer: Party = Field(default_factory=Party)
    declarant: Party = Field(default_factory=Party)
    declarant_representative: str = Field(default="")
    invoice_number: str = Field(default="")
    invoice_date: str = Field(default="")
    currency: str = Field(default="")
    exchange_rate: str = Field(default="")
    total_value: str = Field(default="")
    incoterm: str = Field(default="")
    incoterm_place: str = Field(default="")
    bl_number: str = Field(default="")
    vessel: str = Field(default="")
    voyage: str = Field(default="")
    transport_mode: str = Field(default="")
    port_of_loading: str = Field(default="")
    port_of_discharge: str = Field(default="")
    arrival_date: str = Field(default="")
    total_cartons: str = Field(default="")
    total_net_weight: str = Field(default="")
    total_gross_weight: str = Field(default="")
    total_cbm: str = Field(default="")
    items: list[Item] = Field(default_factory=list)
    containers: list[Container] = Field(default_factory=list)
    vehicles: list[Vehicle] = Field(default_factory=list)


def _is_pdf(file_bytes: bytes, mime_type: str) -> bool:
    return "pdf" in (mime_type or "").lower() or file_bytes[:4] == b"%PDF"


def _pdf_to_images(file_bytes: bytes, max_pages: int = 1, scale: float = 2.0):
    pdf = pdfium.PdfDocument(file_bytes)
    images = []
    try:
        for index in range(min(max_pages, len(pdf))):
            page = pdf[index]
            images.append(page.render(scale=scale).to_pil().convert("RGB"))
    finally:
        pdf.close()
    return images


def extract_text_fast(file_bytes: bytes, mime_type: str) -> str:
    """ទាញយក Text ដោយផ្ទាល់ ឬប្រើ Local OCR ដែលលឿនជាង Gemini Vision"""
    if _is_pdf(file_bytes, mime_type):
        # ១. សាកល្បងអាន Text ពី PDF ផ្ទាល់
        try:
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                pages_text = []
                for page in pdf.pages:
                    text = page.extract_text(layout=True)
                    if text:
                        pages_text.append(text)
                combined = "\n".join(pages_text).strip()
                if len(combined) > 40:
                    return combined
        except Exception:
            pass

        # ២. Scanned PDF -> render ទំព័រទៅជារូបភាព រួច OCR
        if TESSERACT_AVAILABLE:
            try:
                for img in _pdf_to_images(file_bytes, max_pages=1):
                    img.thumbnail((1200, 1200), Image.Resampling.BILINEAR)
                    ocr_text = pytesseract.image_to_string(img)
                    if len(ocr_text.strip()) > 30:
                        return ocr_text
            except Exception:
                pass
        return ""

    # ៣. រូបភាព JPG/PNG -> Local OCR
    if TESSERACT_AVAILABLE:
        try:
            img = Image.open(io.BytesIO(file_bytes))
            img = img.convert("RGB")
            img.thumbnail((1200, 1200), Image.Resampling.BILINEAR)
            ocr_text = pytesseract.image_to_string(img)
            if len(ocr_text.strip()) > 30:
                return ocr_text
        except Exception:
            pass

    return ""


def _prepare_vision_image(file_bytes: bytes, mime_type: str) -> bytes:
    """បម្លែង PDF ឬរូបភាព ទៅជា JPEG តូចមួយសម្រាប់ Vision"""
    if _is_pdf(file_bytes, mime_type):
        images = _pdf_to_images(file_bytes, max_pages=1)
        if not images:
            raise ValueError("មិនអាចអានទំព័រពី PDF នេះបានទេ")
        img = images[0]
    else:
        img = Image.open(io.BytesIO(file_bytes)).convert("RGB")

    img.thumbnail((1024, 1024), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=70)
    return buf.getvalue()


def _is_retryable(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code == 429 or code >= 500
    return True


async def _generate_content(contents, schema):
    """ហៅ Gemini បែប async និងព្យាយាម Model បម្រុង បើ Model សំខាន់មានបញ្ហា"""
    last_error = None
    saw_timeout = False

    for model in MODEL_CANDIDATES:
        for attempt in range(1, MODEL_MAX_ATTEMPTS + 1):
            try:
                response = await asyncio.wait_for(
                    get_client().aio.models.generate_content(
                        model=model,
                        contents=contents ,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=schema,
                            temperature=0.0,
                        ),
                    ),
                    timeout=MODEL_TIMEOUT_SECONDS,
                )
                text = getattr(response, "text", None)
                if not text:
                    raise ValueError("Gemini returned an empty response")
                return json.loads(text)
            except TimeoutError as exc:
                saw_timeout = True
                last_error = exc
                logger.warning(
                    "Gemini model %s timed out after %ss (attempt %s/%s)",
                    model,
                    MODEL_TIMEOUT_SECONDS,
                    attempt,
                    MODEL_MAX_ATTEMPTS,
                )
                break
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Gemini model %s failed (attempt %s/%s): %s",
                    model,
                    attempt,
                    MODEL_MAX_ATTEMPTS,
                    exc,
                )
                if not _is_retryable(exc):
                    break
            if attempt < MODEL_MAX_ATTEMPTS:
                await asyncio.sleep(MODEL_RETRY_DELAY_SECONDS * attempt)

    if saw_timeout:
        raise TimeoutError(
            "AI service timed out while reading the document. Please try again."
        ) from last_error
    raise RuntimeError(f"AI extraction failed: {last_error}") from last_error


async def extract_document_data(
    file_bytes: bytes, mime_type: str, doc_type: str
) -> dict:
    # ជំហានទី ១: ទាញ Text ក្នុង Thread ដើម្បីកុំឱ្យ Block Event Loop
    raw_text = await run_in_threadpool(extract_text_fast, file_bytes, mime_type)

    if raw_text:
        prompt = (
            f"{_extraction_instructions(doc_type)}\n\n"
            f"DOCUMENT TEXT:\n{raw_text[:8000]}"
        )
        return await _generate_content(prompt, DocumentData)

    # ជំហានទី ២: ប្រើ Vision ជាជម្រើសចុងក្រោយ (គាំទ្រទាំង PDF និងរូបភាព)
    jpeg_bytes = await run_in_threadpool(
        _prepare_vision_image, file_bytes, mime_type
    )
    doc_part = types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg")
    prompt = _extraction_instructions(doc_type)
    return await _generate_content([doc_part, prompt], DocumentData)


def _extraction_instructions(doc_type: str) -> str:
    return (
        f"Extract customs declaration data from this {doc_type} document into "
        "the provided schema. Use an empty string for anything not visible. "
        "Never invent values.\n"
        "- flow: 'I' for import, 'E' for export.\n"
        "- doc_number/date: document or permit reference and its date.\n"
        "- office_code/office_name: customs office, if shown.\n"
        "- exporter/importer/declarant: code (TIN), name, address, country "
        "code and country name.\n"
        "- invoice_number/date, currency, exchange_rate, total_value, "
        "incoterm and incoterm_place.\n"
        "- bl_number, vessel, voyage, transport_mode, port_of_loading, "
        "port_of_discharge, arrival_date.\n"
        "- total_cartons, total_net_weight, total_gross_weight, total_cbm.\n"
        "- items: one entry per product line. Use numeric-only values for "
        "quantity, packages, weights, unit_price and total_value. hs_code "
        "must contain digits only. package_type may be a code such as CT, "
        "PK, BX or NE.\n"
        "- containers: container number, ISO type, seal, packages, "
        "gross_weight and goods description.\n"
        "- vehicles: brand, model, year, condition, chassis, engine, color, "
        "fuel_type, engine power and additional information."
    )
