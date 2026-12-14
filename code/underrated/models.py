"""
models.py — one function per local Hugging Face model.

The model counterpart of apicalls.py: each function runs a model on a batch of
inputs and returns plain Python data. No caching here (pipeline.py does that),
and no DataFrames.

`transformers` is imported inside the loader, so importing this module (from
tests or the dashboard) doesn't load torch. Each model is loaded once per run.
"""

from functools import lru_cache

from .settings import NER_BATCH_SIZE, NER_MAX_CHARS, NER_MODEL, NER_MODEL_REVISION


@lru_cache(maxsize=1)
def ner_pipeline():
    """The named-entity model, downloaded on first use (~400 MB) and then reused.

    aggregation_strategy="first" joins word pieces back into whole words, so
    "Wemby" comes back as one entity instead of "We" + "##mb".
    """
    from transformers import pipeline

    return pipeline(
        "token-classification",
        model=NER_MODEL,
        revision=NER_MODEL_REVISION,
        aggregation_strategy="first",
    )


def tag_entities(texts: list) -> list:
    """Named entities in each text: one list per text of
    {"label": "PER"|"ORG"|"LOC"|"MISC", "start", "end", "confidence"}.

    start/end are character positions in the text, so text[start:end] is the
    entity exactly as written. Texts are cut at NER_MAX_CHARS first.
    """
    clipped = [text[:NER_MAX_CHARS] for text in texts]
    results = ner_pipeline()(clipped, batch_size=NER_BATCH_SIZE)
    return [
        [
            {
                "label": entity["entity_group"],
                "start": int(entity["start"]),
                "end": int(entity["end"]),
                "confidence": float(entity["score"]),
            }
            for entity in entities
        ]
        for entities in results
    ]
