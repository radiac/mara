import json
from datetime import datetime

from mara.storage.dict import DictStore


async def test_flat_store():
    store = DictStore(a=1, foo="bar")
    data = await store.store()
    assert data == '{"a": 1, "foo": "bar"}'


async def test_flat_restore():
    store = await DictStore.restore('{"a": 1, "foo": "bar"}')
    assert store.a == 1
    assert store.foo == "bar"


async def test_nested_store():
    store = DictStore(a=1, child=DictStore(b=2))
    data = await store.store()
    assert (
        data
        == '{"a": 1, "child": {"_store_class": "DictStore", "data": "{\\"b\\": 2}"}}'
    )


async def test_nested_restore():
    store = await DictStore.restore(
        '{"a": 1, "child": {"_store_class": "DictStore", "data": "{\\"b\\": 2}"}}'
    )
    assert store.a == 1
    assert isinstance(store.child, DictStore)
    assert store.child.b == 2


class HookedStore(DictStore):
    def freeze_when(self, key, value):
        return value.isoformat()

    @classmethod
    def thaw_when(cls, key, value):
        return datetime.fromisoformat(value)


async def test_freeze_and_thaw_hooks():
    when = datetime(2026, 12, 21, 9, 30)
    store = HookedStore(when=when, other=1)

    data = await store.store()
    assert json.loads(data) == {"when": "2026-12-21T09:30:00", "other": 1}

    restored = await HookedStore.restore(data)
    assert restored.when == when
    assert restored.other == 1
