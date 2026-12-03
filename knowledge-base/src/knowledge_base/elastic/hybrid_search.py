from elasticsearch import Elasticsearch
from ..config import settings


def init_index():
    """Initialize Elasticsearch index with proper mappings."""
    es = Elasticsearch(settings.elasticsearch_url)
    
    if es.indices.exists(index=settings.index_name):
        print(f"Index '{settings.index_name}' already exists")
        return
    
    mapping = {
        "mappings": {
            "properties": {
                "learning": {"type": "text"},
                "learnt_from": {"type": "keyword"},
                "pr": {"type": "keyword"},
                "file": {"type": "keyword"},
                "timestamp": {"type": "date"},
                "embedding": {
                    "type": "dense_vector",
                    "dims": 1536,
                    "index": True,
                    "similarity": "cosine"
                }
            }
        }
    }
    
    es.indices.create(index=settings.index_name, body=mapping)
    print(f"Created index: {settings.index_name}")




def build_hybrid_search_body(query: str, query_vector, k: int = 5, repo=None, knn_k_multiplier: int = 2):
    """Pure builder for an Elasticsearch hybrid (kNN + keyword) query body. Testable."""
    knn_k = max(k * knn_k_multiplier, k)
    knn = {
        "field": "embedding",
        "query_vector": query_vector,
        "k": knn_k,
        "num_candidates": 100,
    }
    if repo:
        knn["filter"] = {"wildcard": {"pr": f"*{repo}*"}}
    body = {
        "knn": knn,
        "query": {
            "bool": {
                "should": [{"match": {"learning": query}}],
                **({"filter": [{"wildcard": {"pr": f"*{repo}*"}}]} if repo else {}),
            }
        },
        "_source": ["learning", "learnt_from", "pr", "file", "timestamp"],
        "size": knn_k,
    }
    return body


def hybrid_search(es, query: str, query_vector, k: int = 5, repo=None, index_name=None):
    """Run hybrid kNN + keyword search; returns raw ES hits. (Phase 4.5)"""
    settings_index = index_name
    if settings_index is None:
        settings_index = settings.index_name
    body = build_hybrid_search_body(query, query_vector, k=k, repo=repo)
    resp = es.search(index=settings_index, body=body)
    return resp["hits"]["hits"]


if __name__ == "__main__":
    init_index()
