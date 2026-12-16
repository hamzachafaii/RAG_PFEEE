"""Unit tests for metadata validation and merge helpers."""

from app.rag.decision import filiere_from_answers, looks_biomedical
from app.rag.metadata import (
    DEFAULT_FILIERE,
    FILIERES,
    declared_filiere,
    finalize,
    merge_existing,
    normalize_keywords,
    valid_filiere,
    valid_year,
)


def test_finalize_validates_and_defaults():
    result = finalize(
        {
            "title": "  Detection de defauts  ",
            "author": "A. Eleve",
            "year": "2024",
            "filiere": "gi ilsI",
            "encadrant": "Pr. Hosni",
            "keywords": ["vision", "YOLO", "vision"],
        }
    )
    assert result["title"] == "Detection de defauts"
    assert result["year"] == 2024
    assert result["filiere"] == "GI-ILSI"
    assert result["keywords"] == ["vision", "YOLO"]


def test_finalize_rejects_invalid_values():
    result = finalize({"year": 1800, "filiere": "not-a-track"})
    assert result["year"] == 0
    assert result["filiere"] == DEFAULT_FILIERE == "UNKNOWN"


def test_merge_existing_only_fills_empty_fields():
    merged = merge_existing(
        {"title": "LLM title", "author": "", "year": 0, "keywords": []},
        {
            "name": "Admin title",
            "author": "Admin author",
            "year": 2020,
            "filiere": "GIP",
            "keywords": "vision, yolo",
        },
    )
    assert merged["title"] == "LLM title"
    assert merged["author"] == "Admin author"
    assert merged["year"] == 2020
    assert merged["filiere"] == "GIP"
    assert merged["keywords"] == ["vision", "yolo"]


def test_keyword_normalization_is_deduplicated_and_bounded():
    keywords = normalize_keywords("a, A; b, c", limit=2)
    assert keywords == ["a", "b"]


def test_filiere_and_year_validation():
    assert valid_filiere("gi-ilSI") == "GI-ILSI"
    assert valid_filiere("UNKNOWN") == "UNKNOWN"
    assert valid_filiere("not-a-track") == ""
    assert valid_year("published in 2019") == 2019
    assert valid_year(1000) == 0
    assert set(FILIERES).issuperset({"GIP", "GI-ILSI", "GM-CISM", "UNKNOWN"})


def test_declared_filiere_reads_cover_page():
    assert declared_filiere("Filière : Génie Civil") == "CIVIL"
    assert declared_filiere("GI-ILSI — Ingénierie Logicielle") == "GI-ILSI"
    assert declared_filiere("Génie Mécanique et Productique") == "GMP"
    assert (
        declared_filiere(
            "Génie Mécanique — Conception et Industrialisation des Systèmes "
            "Mécaniques"
        )
        == "GM-CISM"
    )
    assert declared_filiere("no department here") is None
    assert declared_filiere("GEE et GIP") is None


def test_filiere_decision_uses_confidence_threshold():
    high = {"filiere": {"type": "choice", "choice": "IATD", "confidence": 0.9}}
    low = {"filiere": {"type": "choice", "choice": "IATD", "confidence": 0.4}}

    assert filiere_from_answers(high).filiere == "IATD"
    assert filiere_from_answers(low).filiere == "UNKNOWN"
    assert filiere_from_answers({}).filiere == "UNKNOWN"


def test_biomedical_reports_are_unknown():
    answers = {
        "biomedical": {"type": "noul", "noul": 0.92},
        "filiere": {"type": "choice", "choice": "IATD", "confidence": 0.97},
    }
    assert filiere_from_answers(answers).filiere == "UNKNOWN"


def test_biomedical_guard():
    assert looks_biomedical("Automated platelet analysis in patients")
    assert looks_biomedical("Mouse brain extraction from MRI volumes")
    assert looks_biomedical("Clinical diagnosis of glioma")
    assert not looks_biomedical("SSIM contrast thresholds for displays")
    assert not looks_biomedical("Deep reinforcement learning for robot control")
