"""Entity search for hass-mcp: words, meaning, and query understanding.

Search by words always works. Search by meaning needs the optional ``vectordb`` extra.
"""

from app.core.vectordb.classification import (
    classify_intent,
    extract_action,
    extract_entities,
    extract_parameters,
    predict_domain,
    process_query,
    refine_query,
)
from app.core.vectordb.config import VectorDBConfig, get_vectordb_config
from app.core.vectordb.description import (
    generate_entity_description_batch,
    generate_entity_description_enhanced,
)
from app.core.vectordb.indexing import (
    EntityIndex,
    get_entity_index,
    get_indexing_status,
    index_entities,
    vector_search_unavailable_reason,
)
from app.core.vectordb.lexical import LexicalIndex, describe_entity
from app.core.vectordb.manager import VectorDBManager, get_vectordb_manager
from app.core.vectordb.search import search_home, semantic_search

__all__ = [
    "VectorDBConfig",
    "get_vectordb_config",
    "VectorDBManager",
    "get_vectordb_manager",
    "EntityIndex",
    "get_entity_index",
    "get_indexing_status",
    "index_entities",
    "vector_search_unavailable_reason",
    "LexicalIndex",
    "describe_entity",
    "generate_entity_description_enhanced",
    "generate_entity_description_batch",
    "search_home",
    "semantic_search",
    "classify_intent",
    "predict_domain",
    "extract_action",
    "extract_entities",
    "extract_parameters",
    "refine_query",
    "process_query",
]
