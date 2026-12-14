"""
models.py — one function per local Hugging Face model.

The model counterpart of apicalls.py: each function runs a model on a batch of
inputs and returns plain Python data. No caching here (pipeline.py does that),
and no DataFrames.

`transformers` is imported inside the loader, so importing this module (from
tests or the dashboard) doesn't load torch. Each model is loaded once per run.
"""

from functools import lru_cache

from .settings import (
    NER_BATCH_SIZE,
    NER_MAX_CHARS,
    NER_MODEL,
    NER_MODEL_REVISION,
    SENTIMENT_BATCH_SIZE,
    SENTIMENT_MODEL,
    SENTIMENT_MODEL_REVISION,
)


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


@lru_cache(maxsize=1)
def sentiment_pipeline():
    """The aspect-based sentiment model (~700 MB on first use, then reused).

    top_k=None returns all three labels' probabilities, not just the winner.
    """
    from transformers import pipeline

    return pipeline(
        "text-classification",
        model=SENTIMENT_MODEL,
        revision=SENTIMENT_MODEL_REVISION,
        top_k=None,
    )


def score_aspects(texts: list, aspects: list) -> list:
    """How each text feels about its aspect (a player name as written in it):
    one {"p_neg", "p_neu", "p_pos"} per (text, aspect) pair, summing to 1.

        score_aspects(["Maxey was great, Embiid washed"], ["Embiid"])
        -> [{"p_neg": 0.99, "p_neu": 0.01, "p_pos": 0.00}]
    """
    inputs = [{"text": text, "text_pair": aspect} for text, aspect in zip(texts, aspects)]
    results = sentiment_pipeline()(inputs, batch_size=SENTIMENT_BATCH_SIZE,
                                   truncation=True)
    keys = {"negative": "p_neg", "neutral": "p_neu", "positive": "p_pos"}
    return [{keys[r["label"].lower()]: float(r["score"]) for r in result}
            for result in results]
