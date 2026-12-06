"""MongoDB access.

All collections of the organisation system live in the same database as before but under a prefix (default "fw_"),
so they never clash with the collections of the old HR app (users, employees, departments, ...), which stay untouched.
"""
from bson import ObjectId
from django.conf import settings
from pymongo import MongoClient

_client = None


class _Prefixed:
    def __init__(self, database, prefix):
        self._d, self._p = database, prefix

    def __getattr__(self, name):
        return self._d[self._p + name]

    def __getitem__(self, name):
        return self._d[self._p + name]


def db():
    global _client
    if _client is None:
        _client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=4000)
    return _Prefixed(_client[settings.MONGO_DB], getattr(settings, "COLLECTION_PREFIX", "fw_"))


def oid(pk):
    return ObjectId(str(pk))


def clean(doc):
    """Template-friendly copy of a Mongo document: _id -> id, ObjectId -> str, secrets removed."""
    if isinstance(doc, list):
        return [clean(x) for x in doc]
    if isinstance(doc, dict):
        out = {}
        for k, v in doc.items():
            if k in ("password", "pwv"):
                continue
            out["id" if k == "_id" else k] = clean(v)
        return out
    if isinstance(doc, ObjectId):
        return str(doc)
    return doc
