from zeroconnect.guest import assistant


def test_document_answer_references_selected_source(monkeypatch):
    def reply(path, payload=None, timeout=5):
        if path == "/api/tags":
            return {"models": [{"name": "local:test", "size": 25}, {"name": "remote:cloud", "size": 25}]}
        if path == "/api/show":
            return {}
        assert payload["model"] == "local:test"
        assert "Friday" in payload["messages"][1]["content"]
        return {"message": {"content": '{"answer":"Due Friday.","citations":["S1","invented"]}'}}

    monkeypatch.setattr(assistant, "_request", reply)
    sources = assistant.document_sources("brief.md", b"# Report\nThe report is due Friday.\n")
    draft = assistant.generate("local:test", "Ask documents", "When is the report due?", sources)
    assert draft.answer == "Due Friday."
    assert len(draft.sources) == 1 and "lines 1–2" in draft.sources[0].label
    assert assistant.models() == ["local:test"]


def test_document_answer_requires_valid_citation(monkeypatch):
    monkeypatch.setattr(assistant, "models", lambda: ["local:test"])
    monkeypatch.setattr(assistant, "_request", lambda path, **kw: {})
    def reply(path, payload=None, timeout=5):
        return {"message": {"content": '{"answer":"Unsupported.", "citations":["S200"]}'}}
    monkeypatch.setattr(assistant, "_request", reply)
    result = assistant.generate("local:test", "Ask documents", "When?", [assistant.Source("Intro", "A local note.")])
    assert not result.sources and "couldn’t find" in result.answer
