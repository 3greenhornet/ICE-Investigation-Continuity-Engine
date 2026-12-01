"""Research library: extraction helpers, store + search, mechanism cleaning,
acquisition decisions, ranking, and the MCP surface. No network, no LLM."""
import asyncio

import pytest

from library import acquire, mechanisms, search, store
from library.extract import abstract_of, chunk_sections, find_ids, guess_title, sections


PAGES = [
    {"page": 1, "text": "# Latching Dynamics for Free Association\n\nAuthors\n\n# Abstract\n\nWe model free "
                        "association as stochastic hops between attractors in a Potts network.\n\n"
                        "doi: 10.1234/abc.567\n\n# 1 Introduction\n\nIntro text.\n\n"},
    {"page": 2, "text": "# 3 Method\n\nThe transition probability is p_ij = exp(beta*o_ij)/Z where o_ij is the "
                        "overlap between attractors i and j.\n\n# References\n\n[1] Some cited work.\n\n"},
]


def test_extraction_helpers():
    secs = sections(PAGES)
    assert [s["section"] for s in secs][:3] == ["Latching Dynamics for Free Association", "Abstract", "1 Introduction"]
    assert guess_title(PAGES, "x") == "Latching Dynamics for Free Association"
    assert find_ids(PAGES)["doi"] == "10.1234/abc.567"
    assert "stochastic hops" in abstract_of(secs)
    chunks = chunk_sections(secs, PAGES)
    assert not any(c["section"] == "References" for c in chunks)      # citation lists are not indexed
    assert any("transition probability" in c["text"] and c["page_start"] == 2 for c in chunks)


def _seed(conn):
    store.upsert_paper(conn, {"paper_id": "p1", "path": "x.pdf", "title": "Latching Dynamics for Free Association",
                              "doi": "10.1234/abc.567", "year": 2020, "pages": 2, "status": "mechanisms",
                              "added_at": 1.0, "updated_at": 1.0})
    store.insert_chunks(conn, "p1", chunk_sections(sections(PAGES), PAGES))
    conn.execute("INSERT INTO mechanisms (paper_id, name, kind, summary, transferable, inversions, formulas, "
                 "variables, pages, code, code_ok, created_at) VALUES ('p1','Attractor latching','model',"
                 "'Stochastic hops between attractors weighted by overlap','Topic switching with related and rare far jumps',"
                 "'[\"use overlap as a novelty penalty\"]','[{\"latex\":\"p_{ij}=e^{\\\\beta o_{ij}}/Z\",\"meaning\":\"hop prob\",\"page\":2,\"verbatim\":true}]',"
                 "'{}','[2]','def hop(): pass',1,1.0)")
    conn.commit()


def test_search_mechanisms_and_passages():
    conn = store.connect()
    _seed(conn)
    cards = search.mechanisms("switch topics with occasional far jumps between attractors", conn=conn)
    assert cards and cards[0]["name"] == "Attractor latching" and cards[0]["pages"] == [2]
    assert cards[0]["formulas"][0]["page"] == 2
    hits = search.chunks("transition probability overlap attractors", conn=conn, rerank=False)
    assert hits and hits[0]["pages"].startswith("2")


def test_mechanism_cards_are_cleaned_and_code_checked():
    good = mechanisms._clean_card({"name": "X", "kind": "Design Principle", "pages": [1, 99, "2"],
                                   "code": "```python\ndef f(x):\n    return x\n```",
                                   "formulas": [{"latex": "a=b", "page": "3"}, {"latex": ""}]}, page_count=5)
    assert good["kind"] == "design_principle" and good["pages"] == [1, 2] and good["code_ok"] is True
    assert good["formulas"] == [{"latex": "a=b", "meaning": "", "page": 3, "verbatim": False}]
    bad = mechanisms._clean_card({"name": "Y", "code": "def f(:\n"}, page_count=5)
    assert bad["code_ok"] is False
    assert mechanisms._clean_card({"name": ""}, 5) is None


def test_method_sections_first_within_budget():
    chunks = [{"section": "Related Work", "page_start": 1, "text": "r" * 50},
              {"section": "3 Method", "page_start": 4, "text": "m" * 50}]
    txt = mechanisms.method_text(chunks, budget=80)
    assert "## 3 Method" in txt and "Related Work" not in txt


def test_decisions_never_download_without_approval(monkeypatch):
    conn = store.connect()
    now = store.now()
    for acq, url in (("A", "https://example.org/a.pdf"), ("B", None)):
        conn.execute("INSERT OR REPLACE INTO acquisitions (acq_id, title, oa_pdf_url, landing_url, status, "
                     "created_at, updated_at) VALUES (?,?,?,?, 'suggested', ?, ?)", (acq, f"paper {acq}", url,
                                                                                    "https://doi.org/x", now, now))
    conn.commit()
    called = []
    monkeypatch.setattr("httpx.stream", lambda *a, **k: called.append(a) or (_ for _ in ()).throw(RuntimeError("no")))
    assert acquire.fetch_approved(conn) == [] and called == []        # nothing approved -> nothing fetched
    out = {d["acq_id"]: d for d in acquire.decide(conn, ["A", "B"], approve=True)}
    assert out["A"]["status"] == "approved"
    assert out["B"]["status"] == "needs_user" and "inbox" in out["B"]["note"]


def test_rescore_skips_owned_titles_and_counts_distinct_papers(monkeypatch):
    conn = store.connect()
    _seed(conn)
    store.upsert_paper(conn, {"paper_id": "p2", "path": "y.pdf", "title": "copy", "status": "duplicate",
                              "added_at": 1.0, "updated_at": 1.0})
    now = store.now()
    conn.execute("INSERT OR REPLACE INTO acquisitions (acq_id, title, year, cited_by, requested_by, status, created_at, "
                 "updated_at) VALUES ('C','Attractor networks and free association in memory',2024,10,'p1|p2','suggested',?,?)",
                 (now, now))
    conn.execute("INSERT OR REPLACE INTO acquisitions (acq_id, title, status, requested_by, created_at, updated_at) VALUES "
                 "('D','Latching Dynamics for Free Association','suggested','p1',?,?)", (now, now))
    conn.commit()
    acquire.rescore(conn)
    c = conn.execute("SELECT reason, status FROM acquisitions WHERE acq_id='C'").fetchone()
    assert c["reason"].startswith("cited by one of your papers")      # the duplicate copy does not count twice
    assert conn.execute("SELECT status FROM acquisitions WHERE acq_id='D'").fetchone()["status"] == "ingested"


def test_mcp_server_tools_and_overview():
    from library import mcp_server

    names = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
    assert {"library_search", "library_mechanism", "library_get_papers", "library_queue"} <= names
    conn = store.connect()
    _seed(conn)
    out = mcp_server.library_search("far jumps between attractors")
    assert "Attractor latching" in out and "p.2" in out


def _seed_queue(conn):
    """Library: two AI papers. Queue: four near AI papers (co-cited, on-topic) and
    two far ones that compute the same thing (stochastic hops between attractors)
    in subfields the library does not have."""
    _seed(conn)
    store.update_paper(conn, "p1", field="Computer Science", subfield="Artificial Intelligence")
    store.upsert_paper(conn, {"paper_id": "p3", "path": "z.pdf", "title": "Dialogue agents and memory",
                              "field": "Computer Science", "subfield": "Artificial Intelligence",
                              "status": "mechanisms", "added_at": 1.0, "updated_at": 1.0})
    now = store.now()
    rows = [("N1", "Free association in dialogue agents", "Artificial Intelligence", "p1|p3"),
            ("N2", "Latching free association for chatbots", "Artificial Intelligence", "p1|p3"),
            ("N3", "Dialogue memory and free association", "Artificial Intelligence", "p1"),
            ("N4", "Agents with associative dialogue memory", "Artificial Intelligence", "p1"),
            ("F1", "Animal foraging as stochastic hops between attractors weighted by overlap", "Ecology", None),
            ("F2", "Rare far jumps in Levy flight search", "Statistical Physics", None)]
    for acq, title, sub, req in rows:
        conn.execute("INSERT OR REPLACE INTO acquisitions (acq_id, title, subfield, requested_by, status, created_at, "
                     "updated_at) VALUES (?,?,?,?,'suggested',?,?)", (acq, title, sub, req, now, now))
    conn.commit()
    acquire.rescore(conn)


def test_diverse_queue_has_labelled_lanes_and_beats_near_only():
    from library import diversity

    conn = store.connect()
    conn.execute("DELETE FROM acquisitions")
    _seed_queue(conn)
    far = conn.execute("SELECT explore_score, factors FROM acquisitions WHERE acq_id='F1'").fetchone()
    near = conn.execute("SELECT explore_score FROM acquisitions WHERE acq_id='N1'").fetchone()
    assert far["explore_score"] > near["explore_score"]          # structural match x novelty
    assert store.jload(far["factors"])["subfield_share_in_library"] == 0.0

    q = diversity.diverse_queue(conn, limit=4, share=0.5, seed=1)
    lanes = [i["lane"] for i in q["items"]]
    assert lanes.count("far") == 2 and lanes.count("near") == 2
    assert {i["acq_id"] for i in q["items"] if i["lane"] == "far"} == {"F1", "F2"}
    assert all(i["picked_by"].startswith(("near", "exploration pick")) for i in q["items"])
    assert q["diversity"]["score"] > q["baseline_near_only_diversity"]["score"]
    assert q["diversity"]["outside_your_subfields"] == 0.5
    assert lanes[0] != lanes[1] or lanes[1] != lanes[2]          # interleaved, not parked at the end

    null = diversity.diverse_queue(conn, limit=4, share=0.0, seed=1)   # null test: share 0 = near only
    assert {i["lane"] for i in null["items"]} == {"near"}
    lib = diversity.library_diversity(conn)
    assert lib["largest_subfield_share"] == 1.0 and lib["score"] == 0.0


def test_decisions_train_subfield_and_lane_arms():
    from library import diversity

    conn = store.connect()
    conn.execute("DELETE FROM acquisitions")
    conn.execute("DELETE FROM explore_arms")
    _seed_queue(conn)
    acquire.decide(conn, ["F1"], approve=True)
    acquire.decide(conn, ["N1"], approve=False)
    acquire.decide(conn, ["F1"], approve=True)                  # already decided: not counted twice
    post = diversity.arm_posteriors(conn)
    assert post["subfield:ecology"] == (1, 0) and post["lane:far"] == (1, 0)
    assert post["subfield:artificial intelligence"] == (0, 1) and post["lane:near"] == (0, 1)
    q = diversity.diverse_queue(conn, limit=4, share=0.5, seed=2)
    assert q["lane_feedback"]["lane:far"]["posterior_mean"] > q["lane_feedback"]["lane:near"]["posterior_mean"]


def test_store_migration_adds_columns_to_an_old_database(tmp_path):
    import sqlite3

    old = tmp_path / "old.db"
    c = sqlite3.connect(old)
    c.execute("CREATE TABLE acquisitions (acq_id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL "
              "DEFAULT 'suggested', created_at REAL NOT NULL, updated_at REAL NOT NULL)")
    c.commit()
    c.close()
    conn = store.connect(old)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(acquisitions)")}
    assert {"field", "subfield", "abstract", "explore_score", "factors"} <= cols
