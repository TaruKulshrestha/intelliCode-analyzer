import copy
from typing import Any, Dict, List, Optional


def _matches_condition(doc: Dict[str, Any], key: str, expected: Any) -> bool:
    if isinstance(expected, dict):
        if "$exists" in expected:
            exists = key in doc
            return exists if expected["$exists"] else not exists
        return doc.get(key) == expected
    return doc.get(key) == expected


def _matches_query(doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
    if not query:
        return True

    if "$and" in query:
        return all(_matches_query(doc, part) for part in query["$and"])

    if "$or" in query:
        return any(_matches_query(doc, part) for part in query["$or"])

    for key, expected in query.items():
        if key.startswith("$"):
            continue
        if not _matches_condition(doc, key, expected):
            return False
    return True


class _FindCursor:
    def __init__(self, docs: List[Dict[str, Any]], projection: Optional[Dict[str, int]] = None):
        self._docs = docs
        self._projection = projection or {}
        self._sort_key: Optional[str] = None
        self._sort_dir = -1
        self._skip = 0
        self._limit: Optional[int] = None

    def sort(self, key: str, direction: int = -1):
        self._sort_key = key
        self._sort_dir = direction
        return self

    def skip(self, count: int):
        self._skip = count
        return self

    def limit(self, count: int):
        self._limit = count
        return self

    async def to_list(self, length: int):
        docs = copy.deepcopy(self._docs)
        if self._sort_key:
            docs.sort(
                key=lambda d: d.get(self._sort_key) or "",
                reverse=self._sort_dir < 0,
            )
        docs = docs[self._skip :]
        if self._limit is not None:
            docs = docs[: self._limit]
        return [self._apply_projection(doc) for doc in docs]

    def _apply_projection(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        if not self._projection:
            return doc
        if self._projection.get("_id") == 0:
            doc = {k: v for k, v in doc.items() if k != "_id"}
        for field, include in self._projection.items():
            if field == "_id":
                continue
            if include == 0 and field in doc:
                del doc[field]
        return doc


class InMemoryCollection:
    def __init__(self):
        self.documents: List[Dict[str, Any]] = []

    async def insert_one(self, doc: Dict[str, Any]):
        self.documents.append(copy.deepcopy(doc))

    async def delete_one(self, query: Dict[str, Any]):
        for index, doc in enumerate(self.documents):
            if _matches_query(doc, query):
                del self.documents[index]
                return type("DeleteResult", (), {"deleted_count": 1})()
        return type("DeleteResult", (), {"deleted_count": 0})()

    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any]):
        for doc in self.documents:
            if _matches_query(doc, query):
                if "$set" in update:
                    doc.update(update["$set"])
                return

    async def count_documents(self, query: Dict[str, Any]) -> int:
        return len(await self.find(query).to_list(None))

    def find(self, query: Dict[str, Any], projection: Optional[Dict[str, int]] = None):
        matched = [doc for doc in self.documents if _matches_query(doc, query)]
        return _FindCursor(matched, projection)

    async def find_one(
        self, query: Dict[str, Any], projection: Optional[Dict[str, int]] = None
    ):
        cursor = self.find(query, projection)
        docs = await cursor.to_list(1)
        return docs[0] if docs else None


class InMemoryDatabase:
    def __init__(self):
        self.analyses = InMemoryCollection()
        self.projects = InMemoryCollection()
        self.suppressions = InMemoryCollection()
