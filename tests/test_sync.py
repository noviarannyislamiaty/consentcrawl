from consentcrawl.outputs import read_jsonl
from consentcrawl.sync import apply_changes


def test_replaying_change_sets_reproduces_the_knowledge_base(demo):
    store = {}

    def upsert(ids, texts, metas):
        for i, t, m in zip(ids, texts, metas):
            assert all(isinstance(v, (str, int, float, bool)) for v in m.values())
            store[i] = t

    def delete(ids):
        for i in ids:
            store.pop(i, None)

    a = apply_changes(demo.out_dir / "run1" / "changes.jsonl", upsert, delete, batch_size=5)
    b = apply_changes(demo.out_dir / "changes.jsonl", upsert, delete)
    assert a == {"upserted": 27, "deleted": 0} and b == {"upserted": 7, "deleted": 3}
    final = {r["id"]: r["page_content"] for r in read_jsonl(demo.out_dir / "chunks.jsonl")}
    assert store == final
