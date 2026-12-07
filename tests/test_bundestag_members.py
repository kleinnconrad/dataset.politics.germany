"""Tests of the collector of the members of the Bundestag (master data of www.bundestag.de and Wikidata)."""
import io
import json
import zipfile
from typing import Any, Optional

import pytest

import collectors.bundestag_members as bundestag_members
from collectors.bundestag_members import (
    OPEN_DATA_URL,
    WIKIDATA_SPARQL_URL,
    NameCandidate,
    NameMatcher,
    PoliticiansCollector,
    archive_url,
    extract_master_data,
    faction_code,
    is_bundestag_id,
    levenshtein,
    name_key,
    parse_master_data,
)
from collectors.feeds import TdmReservedError
from conftest import FIXTURES_DIR, read_dataset
from entities import Mandate, Politician, load_politicians, save_politicians
from state import CollectorEntry

MASTER_DATA = (FIXTURES_DIR / "bundestag" / "mdb_stammdaten.xml").read_bytes()
ARCHIVE_URL = "https://www.bundestag.de/resource/blob/472878/MdB-Stammdaten.zip"
OPEN_DATA_PAGE = ('<html><body><a href="/services/opendata/drucksachen">Drucksachen</a>'
                  '<a href="/resource/blob/472878/MdB-Stammdaten.zip">Stammdaten aller Abgeordneten seit 1949</a>'
                  '</body></html>')


def archive(xml: bytes = MASTER_DATA) -> bytes:
    """A ZIP archive as published by the Bundestag, with the DTD and a macOS resource file."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        zipped.writestr("MDB_STAMMDATEN.DTD", "<!ELEMENT DOCUMENT (VERSION, MDB+)>")
        zipped.writestr("__MACOSX/._MDB_STAMMDATEN.XML", b"\x00\x05\x16\x07")
        zipped.writestr("MDB_STAMMDATEN.XML", xml)
    return buffer.getvalue()


def sparql_row(qid: str, label: str, birth: Optional[str] = None) -> dict[str, Any]:
    """A row of the first part of the SPARQL result: a member of the electoral period."""
    row: dict[str, Any] = {"item": {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"},
                           "label": {"type": "literal", "xml:lang": "de", "value": label}}
    if birth:
        row["birth"] = {"type": "literal", "value": f"{birth}-01-01T00:00:00Z"}
    return row


def id_row(qid: str, bundestag_id: str) -> dict[str, Any]:
    """A row of the second part of the SPARQL result: an item that stores an id of the Bundestag."""
    return {"item": {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"},
            "bundestag_id": {"type": "literal", "value": bundestag_id}}


WIKIDATA_ROWS = [
    # Not tagged with the electoral period, found by the id of the Bundestag
    id_row("Q85783", "11003516"),
    # A former member; items outside the electoral period are not candidates for the matching by name
    id_row("Q9", "11000999"),
    sparql_row("Q2", "Christian von Stetten", "+1970"),
    sparql_row("Q3", "Jamila Schäfer", "+1993"),
    # Spelled differently; found by the Levenshtein distance
    sparql_row("Q4", "Christof Naser", "+1991"),
    sparql_row("Q5", "Anna Aeikens", "+1998"),
]


def bundestag_mandate(faction: str) -> list[Mandate]:
    return [Mandate(parliament="Bundestag", period="Bundestag 2025 - 2029", faction=faction)]


def legacy_registry() -> dict[str, Politician]:
    """The registry as written from abgeordnetenwatch: keyed by abgeordnetenwatch id, with state parliaments."""
    return {
        "79412": Politician(name="Alexander Dobrindt", first_name="Alexander", last_name="Dobrindt", party="CSU",
                            year_of_birth=1970, wikidata_qid="Q85783", mandates=bundestag_mandate("CDU_CSU")),
        "180001": Politician(name="Christian von Stetten", first_name="Christian", last_name="von Stetten",
                             party="CDU", wikidata_qid="Q2", mandates=bundestag_mandate("CDU_CSU")),
        "180002": Politician(name="Jamila Anna Schäfer", first_name="Jamila Anna", last_name="Schäfer",
                             party="GRUENE", wikidata_qid="Q3", mandates=bundestag_mandate("GRUENE")),
        "28881": Politician(name="Markus Söder", first_name="Markus", last_name="Söder", party="CSU",
                            wikidata_qid="Q61053",
                            mandates=[Mandate(parliament="Landtag Bayern", period="Bayern 2023 - 2028")]),
    }


def serve(fake_web, wikidata_rows: Optional[list[dict[str, Any]]] = WIKIDATA_ROWS) -> None:
    fake_web.add(OPEN_DATA_URL, OPEN_DATA_PAGE)
    fake_web.add(ARCHIVE_URL, archive(), content_type="application/zip")
    if wikidata_rows is not None:
        fake_web.add(WIKIDATA_SPARQL_URL, {"head": {"vars": ["item", "label", "birth", "bundestag_id"]},
                                           "results": {"bindings": wikidata_rows}},
                     content_type="application/sparql-results+json")


@pytest.fixture(autouse=True)
def few_members(monkeypatch) -> None:
    """The fixture has four current members."""
    monkeypatch.setattr(bundestag_members, "MIN_MEMBERS", 1)


# ---------------------------------------------------------------------------
# Master data
# ---------------------------------------------------------------------------

def test_parse_master_data_reads_the_current_members_of_the_latest_period() -> None:
    period, members = parse_master_data(MASTER_DATA)
    by_id = {member.member_id: member for member in members}
    assert period == 21
    # Members who left and members of earlier periods are not read
    assert sorted(by_id) == ["11003516", "11004853", "11005200", "11005629"]

    dobrindt = by_id["11003516"]
    assert (dobrindt.name, dobrindt.party, dobrindt.sex, dobrindt.year_of_birth) == ("Alexander Dobrindt", "CSU",
                                                                                       "male", 1970)
    assert dobrindt.mandate == Mandate(parliament="Bundestag", period="Bundestag 2025 - 2029", faction="CDU_CSU",
                                       constituency="225 - Weilheim", electoral_list="Landesliste Bayern")
    assert dobrindt.mandate_won == "constituency"

    stetten = by_id["11004853"]
    assert (stetten.name, stetten.first_name, stetten.last_name) == ("Christian Frhr. von Stetten", "Christian",
                                                                     "Stetten")
    assert stetten.mandate.electoral_list == "Landesliste Baden-Württemberg"
    assert stetten.mandate_won == "list"

    # The current name; academic titles and the suffix "(München)" are not part of it
    schaefer = by_id["11005200"]
    assert (schaefer.name, schaefer.sex, schaefer.party, schaefer.mandate.faction) == ("Jamila Schäfer", "female",
                                                                                       "GRUENE", "GRUENE")

    # Joined from the list after the start of the period, left the group, no party (Plos)
    naser = by_id["11005629"]
    assert (naser.party, naser.mandate.faction, naser.mandate_won) == ("NONE", "NONE", "moved_up")
    assert (naser.mandate.start_date, naser.mandate.constituency) == ("2026-05-27", None)


def test_parse_master_data_needs_a_label_of_the_period(monkeypatch) -> None:
    monkeypatch.setattr(bundestag_members, "PERIOD_LABELS", {20: "Bundestag 2021 - 2025"})
    with pytest.raises(ValueError, match="Electoral period 21 has no label"):
        parse_master_data(MASTER_DATA)


def test_faction_code_maps_the_names_of_the_groups() -> None:
    assert faction_code("Fraktion der Christlich Demokratischen Union/Christlich - Sozialen Union") == "CDU_CSU"
    assert faction_code("Fraktion Alternative für Deutschland") == "AFD"
    assert faction_code("Fraktionslos") == "NONE"
    assert faction_code("Gruppe BSW") == "BSW"
    assert faction_code("Fraktion der Partei der Zukunft") == "OTHER"
    assert faction_code("") is None


def test_archive_url_and_extract_master_data() -> None:
    assert archive_url(OPEN_DATA_PAGE) == ARCHIVE_URL
    with pytest.raises(ValueError, match="links no archive"):
        archive_url("<html><a href='/services/opendata/drucksachen'>Drucksachen</a></html>")
    assert extract_master_data(archive()) == MASTER_DATA
    with pytest.raises(ValueError, match="not a valid ZIP file"):
        extract_master_data(b"<html>error</html>")


def test_is_bundestag_id() -> None:
    assert is_bundestag_id("11003516")
    assert not is_bundestag_id("79412")


# ---------------------------------------------------------------------------
# Matching by name
# ---------------------------------------------------------------------------

def test_name_key_folds_umlauts_accents_titles_and_special_characters() -> None:
    assert name_key("Dr. Jürgen Kögel-Meier (Fulda)") == "juergen koegel meier"
    assert name_key("Ateş Gürpınar") == "ates guerpinar"
    assert name_key("Michael „Moses“ Arndt") == "michael moses arndt"
    assert name_key("Rainer Groß") == name_key("Rainer Gross")


def test_levenshtein() -> None:
    assert levenshtein("christoph naser", "christof naser") == 2
    assert levenshtein("", "abc") == 3
    assert levenshtein("same", "same") == 0


def test_name_matcher_rules() -> None:
    matcher = NameMatcher([
        NameCandidate("Q1", "Christian von Stetten", 1970),
        NameCandidate("Q2", "Johann Wadephul", None),
        NameCandidate("Q3", "Christof Naser", 1991),
        NameCandidate("Q4", "Thomas Müller", 1960),
        NameCandidate("Q5", "Thomas Müller", 1975),
        NameCandidate("Q6", "Lena Hahn", 1980),
    ])
    # Same first given name and last name; title of nobility and middle names are ignored
    assert matcher.match("Christian Frhr. von Stetten", 1970) == "Q1"
    assert matcher.match("Johann David Wadephul", 1963) == "Q2"
    # Levenshtein distance of at most 2
    assert matcher.match("Christoph Naser", 1991) == "Q3"
    # Two persons of the same name: the year of birth decides, else no result
    assert matcher.match("Thomas Müller", 1975) == "Q5"
    assert matcher.match("Thomas Müller", None) is None
    # Another year of birth rules a candidate out
    assert matcher.match("Christian von Stetten", 1971) is None
    # Too far apart
    assert matcher.match("Lena Hahnemann", 1980) is None


# ---------------------------------------------------------------------------
# Collector
# ---------------------------------------------------------------------------

def test_first_run_replaces_the_abgeordnetenwatch_registry(fake_web, make_ctx) -> None:
    serve(fake_web)
    ctx = make_ctx()
    save_politicians(ctx.settings.state_dir, legacy_registry())

    result = PoliticiansCollector().collect(ctx, CollectorEntry(first_run=ctx.today))

    counters = result.counters
    assert (counters["members"], counters["new"], counters["wikidata_by_id"], counters["wikidata_by_name"]) == (4, 4, 1, 3)
    assert counters["abgeordnetenwatch_matched"] == 3
    registry = load_politicians(ctx.settings.state_dir)
    assert sorted(registry) == ["11003516", "11004853", "11005200", "11005629"]
    assert {key: (p.wikidata_qid, p.abgeordnetenwatch_id) for key, p in registry.items()} == {
        "11003516": ("Q85783", "79412"),
        "11004853": ("Q2", "180001"),
        "11005200": ("Q3", "180002"),
        "11005629": ("Q4", None),
    }
    records = {record["politician_id"]: record for record in read_dataset(ctx.settings.output_dir, "politicians")}
    dobrindt = records["11003516"]
    assert dobrindt["record_id"] == "bt-politician:11003516"
    assert (dobrindt["source_id"], dobrindt["source_url"], dobrindt["license"]) == (
        "bundestag", ARCHIVE_URL, bundestag_members.LICENSE)
    assert dobrindt["abgeordnetenwatch_id"] == "79412"
    assert dobrindt["mandates"] == [{"parliament": "Bundestag", "period": "Bundestag 2025 - 2029",
                                     "faction": "CDU_CSU", "constituency": "225 - Weilheim",
                                     "electoral_list": "Landesliste Bayern", "start_date": None, "end_date": None,
                                     "mandate_won": "constituency"}]


def test_second_run_keeps_the_ids_and_writes_only_changes(fake_web, make_ctx) -> None:
    serve(fake_web)
    ctx = make_ctx()
    save_politicians(ctx.settings.state_dir, legacy_registry())
    PoliticiansCollector().collect(ctx, CollectorEntry(first_run=ctx.today))
    ctx.save_seen()
    fake_web.requested.clear()

    second = make_ctx()
    result = PoliticiansCollector().collect(second, CollectorEntry(first_run=ctx.today))

    # Every member has a Wikidata id, so Wikidata is not asked again
    assert not any(url.startswith(WIKIDATA_SPARQL_URL) for url in fake_web.requested)
    assert result.counters["wikidata_kept"] == 4
    assert "new" not in result.counters and "changed" not in result.counters
    registry = load_politicians(second.settings.state_dir)
    assert registry["11003516"].abgeordnetenwatch_id == "79412"


def test_without_wikidata_the_ids_of_the_former_registry_are_used(fake_web, make_ctx) -> None:
    serve(fake_web, wikidata_rows=None)
    ctx = make_ctx()
    save_politicians(ctx.settings.state_dir, legacy_registry())

    result = PoliticiansCollector().collect(ctx, CollectorEntry(first_run=ctx.today))

    assert result.counters["wikidata_unavailable"] == 1
    assert result.counters["wikidata_from_abgeordnetenwatch"] == 3
    registry = load_politicians(ctx.settings.state_dir)
    assert {key: p.wikidata_qid for key, p in registry.items()} == {
        "11003516": "Q85783", "11004853": "Q2", "11005200": "Q3", "11005629": None}


def test_dry_run_keeps_the_registry_file(fake_web, make_ctx) -> None:
    serve(fake_web)
    ctx = make_ctx(dry_run=True)
    save_politicians(ctx.settings.state_dir, legacy_registry())
    PoliticiansCollector().collect(ctx, CollectorEntry(first_run=ctx.today))
    assert sorted(load_politicians(ctx.settings.state_dir)) == ["180001", "180002", "28881", "79412"]


def test_fails_with_too_few_members(fake_web, make_ctx, monkeypatch) -> None:
    monkeypatch.setattr(bundestag_members, "MIN_MEMBERS", 500)
    serve(fake_web)
    with pytest.raises(ValueError, match="expected at least 500"):
        PoliticiansCollector().collect(make_ctx(), CollectorEntry(first_run=make_ctx().today))


def test_tdm_reservation_stops_the_collector(fake_web, make_ctx) -> None:
    serve(fake_web)
    fake_web.add("https://www.bundestag.de/.well-known/tdmrep.json",
                 json.dumps([{"location": "/*", "tdm-reservation": 1}]), content_type="application/json")
    with pytest.raises(TdmReservedError):
        PoliticiansCollector().collect(make_ctx(), CollectorEntry(first_run=make_ctx().today))


def test_a_wikidata_id_held_by_a_member_is_not_assigned_to_another(fake_web, make_ctx) -> None:
    # Wikidata gives the item of Stetten to a new member as well, by the id of the Bundestag
    serve(fake_web, wikidata_rows=[*WIKIDATA_ROWS, id_row("Q2", "11005629")])
    ctx = make_ctx()
    registry = {"11004853": Politician(name="Christian Frhr. von Stetten", wikidata_qid="Q2",
                                       mandates=bundestag_mandate("CDU_CSU"))}
    save_politicians(ctx.settings.state_dir, registry)

    result = PoliticiansCollector().collect(ctx, CollectorEntry(first_run=ctx.today))

    assert result.counters["wikidata_taken"] == 1
    qids = {key: p.wikidata_qid for key, p in load_politicians(ctx.settings.state_dir).items()}
    assert qids["11004853"] == "Q2" and qids["11005629"] is None

