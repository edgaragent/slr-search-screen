import re
import json
import os

def normalize_title(title: str) -> str:
    """Normalize title for comparison."""
    if not title:
        return ""
    # Lowercase, strip whitespace
    title = title.lower().strip()
    # Remove special characters and punctuation
    title = re.sub(r'[^a-z0-9 ]', '', title)
    # Normalize multiple spaces
    title = re.sub(r'\s+', ' ', title)
    return title

def is_duplicate(paper: dict, existing_papers: list) -> bool:
    """Check if a paper is already in the existing collection."""
    # Check by DOI if available
    doi = paper.get("doi")
    if doi and doi != "None" and doi != "":
        for existing in existing_papers:
            if existing.get("doi") == doi:
                return True
                
    # Check by normalized title
    normalized_title = normalize_title(paper.get("title", ""))
    if normalized_title:

        for existing in existing_papers:
            if normalize_title(existing.get("title", "")) == normalized_title:
                return True
                
    return False

def update_prisma_metrics(imported_count: int, duplicates_count: int, metrics_file: str = "prisma_metrics.json"):
    """Update PRISMA metrics file with identification and deduplication counts."""
    metrics = {}
    if os.path.exists(metrics_file):
        try:
            with open(metrics_file, 'r') as f:
                metrics = json.load(f)
        except (json.JSONDecodeError, IOError):
            pass

    # Ensure identification and screening keys exist
    if "identification" not in metrics:
        metrics["identification"] = {"total_found": 0}
    if "screening" not in metrics:
        metrics["screening"] = {"deduplicated": 0}

    # Identification: total papers found (selected for import)
    metrics["identification"]["total_found"] = metrics["identification"].get("total_found", 0) + imported_count + duplicates_count
    # Screening: total papers removed during deduplication
    metrics["screening"]["deduplicated"] = metrics["screening"].get("deduplicated", 0) + duplicates_count

    with open(metrics_file, 'w') as f:
        json.dump(metrics, f, indent=4)

def calculate_relevance(paper: dict, goals: list) -> tuple:
    """Calculate relevance of a paper based on research goals."""
    if not goals: 
        return "gray", "No Goals"
        
    text = (paper.get('title', '') + " " + (paper.get('abstract') or '')).lower()
    score = 0
    for goal in goals:
        keywords = goal.lower().split()
        matches = sum(1 for k in keywords if k in text)
        if matches > 0: 
            score += 1
        
    if score >= 2: 
        return "#28a745", "HIGH" # Green
    if score == 1: 
        return "#ffc107", "MEDIUM" # Yellow
    return "#dc3545", "LOW" # Red
