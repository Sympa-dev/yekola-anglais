import io
import re
from pathlib import Path
from typing import Any

from pypdf import PdfReader

_PAGE_CHUNK_SIZE = 3


def _clean_text(raw: str) -> str:
    return re.sub(r"\s+", " ", raw or "").strip()


def _title_from_filename(file_name: str) -> str:
    stem = Path(file_name).stem
    cleaned = re.sub(r"[-_]+", " ", stem).strip()
    return cleaned.title() if cleaned else "Cours importé depuis PDF"


def parse_pdf_to_course_draft(
    pdf_bytes: bytes,
    *,
    file_name: str,
    target_level: str = "B1",
    auto_structure: bool = True,
) -> dict[str, Any]:
    """Extract text and build a structured ParsedPdfResult draft from a PDF."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)

    pages_text: list[str] = []
    for page in reader.pages:
        try:
            text = _clean_text(page.extract_text() or "")
        except Exception:
            text = ""
        pages_text.append(text)

    suggested_title = _title_from_filename(file_name)
    first_page_snippet = next((p[:180] for p in pages_text if p), "")

    modules: list[dict[str, Any]] = []
    if auto_structure and total_pages > 0:
        for mod_idx, start in enumerate(range(0, total_pages, _PAGE_CHUNK_SIZE), start=1):
            chunk = pages_text[start : start + _PAGE_CHUNK_SIZE]
            end_page = min(start + len(chunk), total_pages)
            combined = "\n\n".join(p for p in chunk if p)
            summary = combined[:220] + ("..." if len(combined) > 220 else "")
            if not summary:
                summary = f"Contenu extrait des pages {start + 1} à {end_page}."

            paragraphs = [p for p in chunk if p]
            if not paragraphs:
                paragraphs = [
                    "Aucun texte natif détecté sur ces pages (PDF scanné : complétez ou utilisez OCR)."
                ]

            lesson = {
                "id": f"les-{mod_idx}-1",
                "title": f"Section {mod_idx} — Pages {start + 1}–{end_page}",
                "type": "reading",
                "durationMinutes": max(10, len(chunk) * 5),
                "summary": summary,
                "content": combined[:2000] if combined else summary,
                "pdfPageRange": f"p. {start + 1}–{end_page}",
                "pdfSourceText": combined[:4000],
                "sections": [
                    {
                        "id": f"sec-{mod_idx}-1",
                        "heading": f"Pages {start + 1} à {end_page}",
                        "paragraphs": [p[:1500] for p in paragraphs[:3]],
                        "callout": "Vérifiez et enrichissez cet extrait depuis l'éditeur de cours.",
                        "example": first_page_snippet if mod_idx == 1 and first_page_snippet else None,
                    }
                ],
                "keyTakeaways": [
                    f"Synthétiser les notions clés présentées pages {start + 1}–{end_page} (niveau {target_level})."
                ],
                "practice": {
                    "prompt": f"Résumez en 3 à 4 phrases en anglais les points essentiels des pages {start + 1}–{end_page}.",
                    "taskType": "writing",
                    "hint": "Utilisez le vocabulaire clé vu dans cette section.",
                    "modelAnswer": None,
                },
                "quizQuestions": [
                    {
                        "id": f"q-{mod_idx}-1",
                        "prompt": f"Avez-vous bien identifié l'idée principale des pages {start + 1}–{end_page} ?",
                        "options": [
                            "Oui, l'idée principale est maîtrisée",
                            "Je dois relire cet extrait",
                            "Non, section non encore étudiée",
                        ],
                        "correctIndex": 0,
                        "explanation": "Question modèle générée automatiquement — à adapter dans l'éditeur admin.",
                        "level": target_level,
                        "skill": "Reading",
                    }
                ],
            }
            modules.append(
                {
                    "id": f"mod-{mod_idx}",
                    "title": f"Partie {mod_idx} — Pages {start + 1} à {end_page}",
                    "lessons": [lesson],
                }
            )

    return {
        "fileName": file_name,
        "totalPages": total_pages,
        "suggestedTitle": suggested_title,
        "objectives": [
            f"Comprendre et réutiliser les concepts clés de « {suggested_title} » (niveau {target_level}).",
            "Valider chaque module via la pratique guidée et le quiz de fin de leçon.",
        ],
        "modules": modules,
    }

