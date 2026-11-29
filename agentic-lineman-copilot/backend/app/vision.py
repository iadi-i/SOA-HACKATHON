"""AI pre-check of repair photos (STUB).

This only produces a *suggestion* for the human reviewer. A human always makes
the final approve / reject / escalate decision.

# VISION-MODEL PLUG-IN POINT ------------------------------------------------
# Replace `precheck()` with a real model call, e.g.:
#   - a fine-tuned image classifier (silica gel colour, oil leak, burnt bushing)
#   - a hosted vision LLM with a prompt such as
#     "Does this photo show a repaired <fault> on a distribution transformer?"
# Keep the return shape: {"label", "confidence", "model", "notes"}.
# ---------------------------------------------------------------------------
"""
import hashlib
import random

LABELS = ("looks fixed", "unclear", "problem visible")


def precheck(image_bytes: bytes, likely_fault: str) -> dict:
    # Placeholder: deterministic pseudo-random result seeded by the image hash,
    # so the same photo always gets the same suggestion. NOT a real analysis.
    seed = int(hashlib.sha256(image_bytes).hexdigest()[:8], 16)
    rng = random.Random(seed)
    label = rng.choices(LABELS, weights=(0.6, 0.3, 0.1))[0]
    confidence = round(rng.uniform(0.55, 0.93), 2)
    return {
        "label": label,
        "confidence": confidence,
        "model": "placeholder-stub-v0",
        "notes": f"Stub suggestion for '{likely_fault}'. Plug in a real vision model in backend/app/vision.py.",
    }
