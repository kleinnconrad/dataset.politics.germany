"""
Collects the members of the Bundestag from the master data that the Bundestag publishes.

The Deutscher Bundestag publishes the master data of all members since 1949
(Stammdaten aller Abgeordneten) as an XML file in a ZIP archive, linked from
its open data page. ``PoliticiansCollector`` reads the link from that page,
downloads the archive and selects the members of the latest electoral period
whose membership has not ended. It rebuilds the politician registry
(``state/politicians.json``), keyed by the eight-digit id of the member in the
master data, and writes a ``politicians`` record for each member who is new or
whose name, party, sex, year of birth, Wikidata id or mandate changed. It runs
once a week. The requests to www.bundestag.de follow robots.txt and the TDM
reservations of the host; the SPARQL service of Wikidata is a documented API
and is called under its own terms, like the other Wikidata requests of the
pipeline.

The master data contain no Wikidata ids. A member keeps the Wikidata id of
the previous registry. For the other members the collector asks Wikidata with
one SPARQL query for the members of the electoral period and for all items
that store an id of the Bundestag (catalog code P528 with catalog Q51850225),
and assigns an item by the id of the Bundestag, else by name among the
members of the period with ``NameMatcher``. If Wikidata cannot be reached or
has no matching item, the member gets no Wikidata id in this run, and the
query is repeated in the next run.

Until 2026-11-17 the registry was read from abgeordnetenwatch, keyed by the
abgeordnetenwatch id, and also held the members of the 16 state parliaments;
abgeordnetenwatch answers automated requests with a bot-protection challenge
since 2026-11-24. While the previous registry still holds such entries, each
member is assigned the entry with the same Wikidata id, or else the same name,
and keeps its id in ``abgeordnetenwatch_id``, so that the records written
before can be linked. The Wikidata id of that entry is used if Wikidata gives
none.
"""
import io
import logging
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any, Optional
from urllib.parse import urljoin
from zipfile import BadZipFile, ZipFile

from bs4 import BeautifulSoup

from collectors.base import Collector, CollectorResult, RunContext
from collectors.bundestag_votes import BASE_URL, LICENSE, PERIOD_LABELS, SOURCE_ID, clean_text, fold_name, party_code
from collectors.feeds import TdmReservedError
from entities import NO_FACTION, Mandate, Politician, load_politicians, save_politicians
from schema import PoliticianRecord
from state import CollectorEntry, content_hash
from web import FetchError

logger = logging.getLogger(__name__)

DATASET = "politicians"
PARLIAMENT = "Bundestag"
OPEN_DATA_URL = f"{BASE_URL}/services/opendata"
MASTER_DATA_FILE = "MDB_STAMMDATEN.XML"
# The archive has about 1 MB and the XML file about 15 MB; larger files are rejected before they are unpacked
MAX_ARCHIVE_BYTES = 20_000_000
MAX_XML_BYTES = 200_000_000
# Fewer current members than this means that the format of the master data changed
MIN_MEMBERS = 500
WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
# Wikidata items: the position "member of the German Bundestag" and the catalog of the ids of the Bundestag
WIKIDATA_MEMBER_POSITION = "Q1939555"
WIKIDATA_ID_CATALOG = "Q51850225"
# Wikidata items of the electoral periods (parliamentary term, P2937). A new electoral period must be added
# here when it starts; until then its members get no Wikidata id.
WIKIDATA_TERMS: dict[int, str] = {21: "Q124661964"}
# Largest Levenshtein distance between two normalized full names that still counts as the same name
MAX_NAME_DISTANCE = 2
SEX_BY_LABEL: dict[str, str] = {"männlich": "male", "weiblich": "female", "divers": "diverse"}
# Party labels of the master data that the party registry does not resolve
PARTY_LABELS: dict[str, str] = {"Plos": NO_FACTION}
# Names of the parliamentary groups in the master data
FACTION_CODES: dict[str, str] = {
    "Fraktion der Christlich Demokratischen Union/Christlich - Sozialen Union": "CDU_CSU",
    "Fraktion der Sozialdemokratischen Partei Deutschlands": "SPD",
    "Fraktion Alternative für Deutschland": "AFD",
    "Fraktion BÜNDNIS 90/DIE GRÜNEN": "GRUENE",
    "Fraktion Die Linke": "LINKE",
    "Fraktionslos": NO_FACTION,
}
FACTION_TYPE = "Fraktion/Gruppe"
STATE_NAMES: dict[str, str] = {
    "BW": "Baden-Württemberg", "BY": "Bayern", "BE": "Berlin", "BB": "Brandenburg", "HB": "Bremen",
    "HH": "Hamburg", "HE": "Hessen", "MV": "Mecklenburg-Vorpommern", "NI": "Niedersachsen",
    "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz", "SL": "Saarland", "SN": "Sachsen",
    "ST": "Sachsen-Anhalt", "SH": "Schleswig-Holstein", "TH": "Thüringen",
}
_ARCHIVE_LINK = re.compile(r"Stammdaten[^/]*\.zip$", re.IGNORECASE)
_FACTION_PREFIX = re.compile(r"^(Fraktion|Gruppe)( der| des)?\s+")
_PARENTHESES = re.compile(r"\([^)]*\)")
_NON_LETTERS = re.compile(r"[^a-z]+")
_GERMAN_DATE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_YEAR = re.compile(r"^[+-]?(\d{4})-")
# The members of the electoral period with German label and date of birth, and the id of the Bundestag of
# all items that store one
_SPARQL_QUERY = """SELECT ?item ?label ?birth ?bundestag_id WHERE {{
  {{
    ?item p:P39 ?position . ?position ps:P39 wd:{position} ; pq:P2937 wd:{term} .
    ?item rdfs:label ?label . FILTER(LANG(?label) = "de")
    OPTIONAL {{ ?item wdt:P569 ?birth }}
  }} UNION {{
    ?item p:P528 ?code . ?code ps:P528 ?bundestag_id ; pq:P972 wd:{catalog} .
  }}
}}"""


# ---------------------------------------------------------------------------
# Master data
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Member:
    """A current member of the Bundestag, as read from the master data.

    Attributes:
        member_id (str): Eight-digit id of the member in the master data.
        name (str): Full name without academic titles: first name, title of nobility, prefix and last name.
        first_name (str): First names.
        last_name (str): Last name without prefix and without the suffix that tells members of the same name apart.
        party (Optional[str]): Party code, NONE without party, OTHER for parties not in the registry.
        sex (Optional[str]): female, male or diverse.
        year_of_birth (Optional[int]): Year of birth.
        mandate (Mandate): The mandate in the current electoral period.
        mandate_won (Optional[str]): constituency, list, or moved_up for a member who joined later from a list.
    """
    member_id: str
    name: str
    first_name: str
    last_name: str
    party: Optional[str]
    sex: Optional[str]
    year_of_birth: Optional[int]
    mandate: Mandate
    mandate_won: Optional[str]


def archive_url(html: str) -> str:
    """Returns the URL of the ZIP archive of the master data linked from the open data page.

    Args:
        html: The open data page of the Bundestag.

    Returns:
        str: The absolute URL of the archive.

    Raises:
        ValueError: If the page links no archive of the master data.
    """
    for link in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        href = str(link["href"]).strip()
        if _ARCHIVE_LINK.search(href.split("?", 1)[0]):
            return urljoin(BASE_URL, href)
    raise ValueError(f"The page {OPEN_DATA_URL} links no archive of the master data; its format may have changed.")


def extract_master_data(archive: bytes) -> bytes:
    """Returns the XML file of the master data from the ZIP archive.

    Args:
        archive: The ZIP archive.

    Returns:
        bytes: The content of MASTER_DATA_FILE.

    Raises:
        ValueError: If the archive is invalid, lacks the file or the file is too large.
    """
    try:
        with ZipFile(io.BytesIO(archive)) as zipped:
            infos = [info for info in zipped.infolist()
                     if info.filename.rsplit("/", 1)[-1].upper() == MASTER_DATA_FILE
                     and not info.filename.startswith("__MACOSX")]
            if not infos:
                raise ValueError(f"The archive of the master data has no file {MASTER_DATA_FILE}.")
            if infos[0].file_size > MAX_XML_BYTES:
                raise ValueError(f"{MASTER_DATA_FILE} has {infos[0].file_size} bytes; the limit is {MAX_XML_BYTES}.")
            return zipped.read(infos[0])
    except BadZipFile as e:
        raise ValueError(f"The archive of the master data is not a valid ZIP file: {e}") from e


def _text(element: Optional[ET.Element], path: str) -> str:
    """Returns the stripped text of a child element, or an empty string."""
    if element is None:
        return ""
    return (element.findtext(path) or "").strip()


def _german_date(value: str) -> Optional[date]:
    """Parses a date in the form DD.MM.YYYY; returns None for empty or invalid values."""
    match = _GERMAN_DATE.match(value.strip())
    if not match:
        return None
    try:
        return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
    except ValueError:
        return None


def faction_code(label: str) -> Optional[str]:
    """Returns the party code of the name of a parliamentary group in the master data.

    Args:
        label: For example "Fraktion BÜNDNIS 90/DIE GRÜNEN" or "Fraktionslos".

    Returns:
        Optional[str]: The party code, NONE without group, OTHER for unknown groups, or None for an empty label.
    """
    text = clean_text(label)
    if not text:
        return None
    if text in FACTION_CODES:
        return FACTION_CODES[text]
    return party_code(_FACTION_PREFIX.sub("", text))


def _current_name(mdb: ET.Element) -> Optional[ET.Element]:
    """Returns the current name entry of a member: the one without an end date, else the last one."""
    names = mdb.findall("NAMEN/NAME")
    current = [name for name in names if not _text(name, "HISTORIE_BIS")]
    return (current or names or [None])[-1]


def _current_faction(period: ET.Element) -> Optional[str]:
    """Returns the party code of the current parliamentary group in an electoral period."""
    memberships = [item for item in period.findall("INSTITUTIONEN/INSTITUTION")
                   if _text(item, "INSART_LANG") == FACTION_TYPE]
    current = [item for item in memberships if not _text(item, "MDBINS_BIS")] or memberships
    if not current:
        return None
    latest = max(current, key=lambda item: _german_date(_text(item, "MDBINS_VON")) or date.min)
    return faction_code(_text(latest, "INS_LANG"))


def parse_master_data(xml: bytes) -> tuple[int, list[Member]]:
    """Reads the current members of the latest electoral period from the master data.

    Args:
        xml: The content of MDB_STAMMDATEN.XML.

    Returns:
        tuple: The number of the electoral period and its members whose membership has not ended.

    Raises:
        ValueError: If the file is not valid XML, has no electoral periods, or the
            latest period has no label in PERIOD_LABELS.
    """
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError(f"{MASTER_DATA_FILE} is not valid XML: {e}") from e
    periods = [(mdb, period) for mdb in root.findall("MDB") for period in mdb.findall("WAHLPERIODEN/WAHLPERIODE")
               if _text(period, "WP").isdigit()]
    if not periods:
        raise ValueError(f"{MASTER_DATA_FILE} contains no electoral periods; its format may have changed.")
    number = max(int(_text(period, "WP")) for _mdb, period in periods)
    label = PERIOD_LABELS.get(number)
    if label is None:
        raise ValueError(f"Electoral period {number} has no label in PERIOD_LABELS; add it.")
    in_period = [(mdb, period) for mdb, period in periods if int(_text(period, "WP")) == number]
    starts = [start for _mdb, period in in_period if (start := _german_date(_text(period, "MDBWP_VON")))]
    period_start = min(starts) if starts else None
    members: list[Member] = []
    for mdb, period in in_period:
        member_id = _text(mdb, "ID")
        name = _current_name(mdb)
        if _text(period, "MDBWP_BIS") or not member_id or name is None:
            continue
        first_name = clean_text(_text(name, "VORNAME"))
        last_name = clean_text(_text(name, "NACHNAME"))
        parts = (first_name, _text(name, "ADEL"), _text(name, "PRAEFIX"), last_name)
        start = _german_date(_text(period, "MDBWP_VON"))
        joined_later = start is not None and period_start is not None and start > period_start
        mandate_type = _text(period, "MANDATSART")
        mandate_won = {"Direktwahl": "constituency", "Landesliste": "moved_up" if joined_later else "list"}.get(
            mandate_type)
        state = _text(period, "LISTE")
        constituency = " - ".join(part for part in (_text(period, "WKR_NUMMER"), _text(period, "WKR_NAME")) if part)
        party_label = _text(mdb, "BIOGRAFISCHE_ANGABEN/PARTEI_KURZ")
        birth = _german_date(_text(mdb, "BIOGRAFISCHE_ANGABEN/GEBURTSDATUM"))
        members.append(Member(
            member_id=member_id,
            name=" ".join(clean_text(part) for part in parts if clean_text(part)),
            first_name=first_name,
            last_name=last_name,
            party=PARTY_LABELS.get(party_label) or party_code(party_label),
            sex=SEX_BY_LABEL.get(_text(mdb, "BIOGRAFISCHE_ANGABEN/GESCHLECHT")),
            year_of_birth=birth.year if birth else None,
            mandate=Mandate(
                parliament=PARLIAMENT,
                period=label,
                faction=_current_faction(period),
                constituency=constituency or None,
                electoral_list=f"Landesliste {STATE_NAMES.get(state, state)}" if state else None,
                start_date=start.isoformat() if joined_later and start else None,
                end_date=None,
            ),
            mandate_won=mandate_won,
        ))
    return number, members


# ---------------------------------------------------------------------------
# Matching by name
# ---------------------------------------------------------------------------

def name_key(name: str) -> str:
    """Normalizes a name for matching.

    Academic titles and parentheses are removed, umlauts are written as ae, oe
    and ue, accents are dropped, and every character other than a letter
    separates words.

    Args:
        name: For example "Dr. Jürgen Kögel-Meier (Fulda)".

    Returns:
        str: For example "juergen koegel meier".
    """
    return " ".join(_NON_LETTERS.sub(" ", fold_name(_PARENTHESES.sub(" ", name))).split())


def short_key(key: str) -> str:
    """Returns the first and the last word of a normalized name: first given name and last name.

    Args:
        key: A name as returned by ``name_key``, e.g. "christian frhr von stetten".

    Returns:
        str: For example "christian stetten"; empty for an empty name.
    """
    words = key.split()
    return f"{words[0]} {words[-1]}" if words else ""


def levenshtein(first: str, second: str) -> int:
    """Returns the Levenshtein distance: the number of inserted, deleted or replaced characters.

    Args:
        first: A string.
        second: Another string.

    Returns:
        int: The distance.
    """
    previous = list(range(len(second) + 1))
    for row, char in enumerate(first, start=1):
        current = [row]
        for column, other in enumerate(second, start=1):
            current.append(min(previous[column] + 1, current[column - 1] + 1, previous[column - 1] + (char != other)))
        previous = current
    return previous[-1]


@dataclass(frozen=True)
class NameCandidate:
    """A person that a member can be matched to.

    Attributes:
        key (str): Id of the person in the other list, e.g. a Wikidata id.
        name (str): Full name as written in the other list.
        year_of_birth (Optional[int]): Year of birth, if known.
    """
    key: str
    name: str
    year_of_birth: Optional[int]


class NameMatcher:
    """Finds the person in another list who has the name of a member.

    The rules, in this order: the same normalized full name; the same first
    given name and last name (which ignores middle names, titles of nobility
    and prefixes); a Levenshtein distance of the full names of at most
    MAX_NAME_DISTANCE. A rule that finds several persons ends the search
    without a result, and a candidate with another year of birth is not
    considered.
    """

    def __init__(self, candidates: Iterable[NameCandidate]) -> None:
        """Builds the lookup tables.

        Args:
            candidates: The persons of the other list.
        """
        self._candidates: list[tuple[str, NameCandidate]] = []
        self._by_full: dict[str, list[NameCandidate]] = defaultdict(list)
        self._by_short: dict[str, list[NameCandidate]] = defaultdict(list)
        for candidate in candidates:
            key = name_key(candidate.name)
            if not key:
                continue
            self._candidates.append((key, candidate))
            self._by_full[key].append(candidate)
            self._by_short[short_key(key)].append(candidate)

    def match(self, name: str, year_of_birth: Optional[int]) -> Optional[str]:
        """Returns the key of the person with the name, if exactly one matches.

        Args:
            name: Full name of the member.
            year_of_birth: Year of birth of the member, if known.

        Returns:
            Optional[str]: The key of the candidate, or None if no or several candidates match.
        """
        key = name_key(name)
        if not key:
            return None
        for found in (self._by_full.get(key, []), self._by_short.get(short_key(key), [])):
            found = [candidate for candidate in found if _same_year(candidate, year_of_birth)]
            if found:
                return found[0].key if len(found) == 1 else None
        close = [candidate for other, candidate in self._candidates
                 if _same_year(candidate, year_of_birth) and abs(len(other) - len(key)) <= MAX_NAME_DISTANCE
                 and levenshtein(key, other) <= MAX_NAME_DISTANCE]
        return close[0].key if len(close) == 1 else None


def _same_year(candidate: NameCandidate, year_of_birth: Optional[int]) -> bool:
    """Tells whether a candidate's year of birth is unknown or equal to the member's."""
    return candidate.year_of_birth is None or year_of_birth is None or candidate.year_of_birth == year_of_birth


def _unique(assigned: dict[str, Optional[str]]) -> dict[str, str]:
    """Drops keys that were assigned to more than one member."""
    counts = Counter(value for value in assigned.values() if value)
    return {member_id: value for member_id, value in assigned.items() if value and counts[value] == 1}


def _add_new(held: dict[str, str], found: dict[str, str]) -> int:
    """Adds found ids to the ids held by members, except ids that another member already holds.

    Args:
        held: Id by member id, updated in place.
        found: Newly assigned id by member id.

    Returns:
        int: The number of found ids that were dropped because another member holds them.
    """
    taken = set(held.values())
    dropped = 0
    for member_id, value in found.items():
        if value in taken:
            logger.warning("Id %s found for member %s is already held by another member; not assigned.",
                           value, member_id)
            dropped += 1
            continue
        held[member_id] = value
        taken.add(value)
    return dropped


# ---------------------------------------------------------------------------
# Wikidata
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WikidataMembers:
    """The members of an electoral period at Wikidata.

    Attributes:
        by_member_id (dict[str, str]): Wikidata id by id of the Bundestag, for the items that store it.
        candidates (list[NameCandidate]): The members of the electoral period, for the matching by name.
    """
    by_member_id: dict[str, str]
    candidates: list[NameCandidate]


def _binding(row: dict[str, Any], name: str) -> Optional[str]:
    """Returns the value of a SPARQL result binding, or None."""
    value = row.get(name)
    return value.get("value") if isinstance(value, dict) and isinstance(value.get("value"), str) else None


def fetch_wikidata_members(ctx: RunContext, period: int) -> WikidataMembers:
    """Reads the members of an electoral period and the ids of the Bundestag from Wikidata with one SPARQL query.

    Args:
        ctx: The run context.
        period: Number of the electoral period.

    Returns:
        WikidataMembers: The items with label, year of birth and, if stored, id of the Bundestag.

    Raises:
        FetchError: If the query fails.
        ValueError: If the period has no item in WIKIDATA_TERMS or the response is not a SPARQL result.
    """
    term = WIKIDATA_TERMS.get(period)
    if term is None:
        raise ValueError(f"Electoral period {period} has no Wikidata item in WIKIDATA_TERMS; add it.")
    query = _SPARQL_QUERY.format(position=WIKIDATA_MEMBER_POSITION, term=term, catalog=WIKIDATA_ID_CATALOG)
    body = ctx.web.get(WIKIDATA_SPARQL_URL, params={"query": query, "format": "json"},
                       headers={"Accept": "application/sparql-results+json"}, respect_robots=False).json()
    results = body.get("results") if isinstance(body, dict) else None
    rows = results.get("bindings") if isinstance(results, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Wikidata returned no SPARQL result.")
    labels: dict[str, str] = {}
    years: dict[str, set[int]] = defaultdict(set)
    member_ids: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        item = _binding(row, "item")
        if not item:
            continue
        qid = item.rsplit("/", 1)[-1]
        label, member_id = _binding(row, "label"), _binding(row, "bundestag_id")
        if member_id:
            member_ids[member_id].add(qid)
        if label:
            labels[qid] = label
            birth = _YEAR.match(_binding(row, "birth") or "")
            if birth:
                years[qid].add(int(birth.group(1)))
    by_member_id = {member_id: next(iter(qids)) for member_id, qids in member_ids.items() if len(qids) == 1}
    candidates = [NameCandidate(qid, label, next(iter(years[qid])) if len(years[qid]) == 1 else None)
                  for qid, label in sorted(labels.items())]
    return WikidataMembers(by_member_id, candidates)


# ---------------------------------------------------------------------------
# Collector
# ---------------------------------------------------------------------------

def is_bundestag_id(politician_id: str) -> bool:
    """Tells whether a registry key is an id of the Bundestag (eight digits), not an abgeordnetenwatch id."""
    return len(politician_id) == 8 and politician_id.isdigit()


def politician_fields(member: Member, wikidata_qid: Optional[str], abgeordnetenwatch_id: Optional[str]) -> dict[str, Any]:
    """Returns the tracked fields of the politician record.

    Args:
        member: The member.
        wikidata_qid: Wikidata id, if known.
        abgeordnetenwatch_id: Id at abgeordnetenwatch, if known.

    Returns:
        dict: The record-specific fields; their hash decides whether a new revision is written.
    """
    return {
        "politician_id": member.member_id,
        "name": member.name,
        "party": member.party,
        "sex": member.sex,
        "year_of_birth": member.year_of_birth,
        "wikidata_qid": wikidata_qid,
        "abgeordnetenwatch_id": abgeordnetenwatch_id,
        "mandates": [{**member.mandate.model_dump(), "mandate_won": member.mandate_won}],
    }


class PoliticiansCollector(Collector):
    """Keeps the registry of the current members of the Bundestag and writes new and changed entries.

    Runs once a week: mandates change rarely, and a change is recorded with the next run.
    """
    name = "politicians"
    datasets = (DATASET,)
    min_days_between_runs = 6
    source_id = SOURCE_ID

    def collect(self, ctx: RunContext, entry: CollectorEntry) -> CollectorResult:
        """Reads the master data, assigns the Wikidata and abgeordnetenwatch ids and writes the changes.

        Args:
            ctx: The run context.
            entry: Run history of this collector.

        Returns:
            CollectorResult: Counters; the collector keeps no cursor.

        Raises:
            ValueError: If the master data cannot be found or read, or name fewer than MIN_MEMBERS members.
            TdmReservedError: If the host declares a text-and-data-mining reservation.
        """
        url, xml = self._download(ctx)
        period, members = parse_master_data(xml)
        if len(members) < MIN_MEMBERS:
            raise ValueError(f"The master data name {len(members)} current members of electoral period {period}; "
                             f"expected at least {MIN_MEMBERS}.")
        counters: Counter[str] = Counter(members=len(members))
        previous = load_politicians(ctx.settings.state_dir)
        legacy = {key: politician for key, politician in previous.items() if not is_bundestag_id(key)
                  and any(mandate.parliament == PARLIAMENT for mandate in politician.mandates)}
        qids = {member.member_id: previous[member.member_id].wikidata_qid for member in members
                if member.member_id in previous and previous[member.member_id].wikidata_qid}
        counters["wikidata_kept"] = len(qids)
        found = self._wikidata_ids(ctx, period, [member for member in members if member.member_id not in qids],
                                   counters)
        counters["wikidata_taken"] += _add_new(qids, found)
        aw_ids = {member.member_id: previous[member.member_id].abgeordnetenwatch_id for member in members
                  if member.member_id in previous and previous[member.member_id].abgeordnetenwatch_id}
        if legacy:
            matched = self._legacy_ids(legacy, [member for member in members if member.member_id not in aw_ids], qids)
            counters["abgeordnetenwatch_matched"] = len(matched)
            _add_new(aw_ids, matched)
            fallback = {member_id: legacy[aw_id].wikidata_qid or "" for member_id, aw_id in matched.items()
                        if member_id not in qids and legacy[aw_id].wikidata_qid}
            counters["wikidata_from_abgeordnetenwatch"] = len(fallback) - _add_new(qids, fallback)
        counters["without_wikidata"] = sum(1 for member in members if not qids.get(member.member_id))

        seen = ctx.seen(DATASET)
        registry: dict[str, Politician] = {}
        records: list[PoliticianRecord] = []
        for member in sorted(members, key=lambda item: item.member_id):
            qid, aw_id = qids.get(member.member_id), aw_ids.get(member.member_id)
            registry[member.member_id] = Politician(
                name=member.name, first_name=member.first_name, last_name=member.last_name, party=member.party,
                sex=member.sex, year_of_birth=member.year_of_birth, wikidata_qid=qid, abgeordnetenwatch_id=aw_id,
                mandates=[member.mandate],
            )
            fields = politician_fields(member, qid, aw_id)
            status = seen.classify(member.member_id, content_hash(fields))
            if status == "unchanged":
                continue
            counters[status] += 1
            revision = seen.mark(member.member_id, content_hash(fields), ctx.today)
            records.append(PoliticianRecord(
                **ctx.envelope(
                    DATASET, f"bt-politician:{member.member_id}", revision=revision, source_id=SOURCE_ID,
                    source_url=url, license=LICENSE, jurisdiction="DE", backfilled=False,
                ),
                **fields,
            ))
        ctx.emit(DATASET, records)
        counters["left"] = sum(1 for key in previous if is_bundestag_id(key) and key not in registry)
        if not ctx.dry_run:
            save_politicians(ctx.settings.state_dir, registry)
        logger.info("Politicians: %d members of the Bundestag, %d new, %d changed, %d left, %d without a Wikidata id.",
                    len(registry), counters["new"], counters["changed"], counters["left"],
                    counters["without_wikidata"])
        return CollectorResult(counters=dict(counters))

    @staticmethod
    def _download(ctx: RunContext) -> tuple[str, bytes]:
        """Downloads the archive of the master data and returns its URL and the XML file.

        Raises:
            ValueError: If the archive cannot be found or read.
            TdmReservedError: If the host declares a text-and-data-mining reservation.
        """
        page = ctx.web.get(OPEN_DATA_URL)
        if ctx.web.tdm_reserved(page.url, page):
            raise TdmReservedError(OPEN_DATA_URL)
        url = archive_url(page.text)
        response = ctx.web.get(url)
        if ctx.web.tdm_reserved(response.url, response):
            raise TdmReservedError(url)
        if len(response.content) > MAX_ARCHIVE_BYTES:
            raise ValueError(f"The archive {url} has {len(response.content)} bytes; the limit is {MAX_ARCHIVE_BYTES}.")
        return url, extract_master_data(response.content)

    @staticmethod
    def _wikidata_ids(ctx: RunContext, period: int, members: list[Member], counters: Counter[str]) -> dict[str, str]:
        """Assigns Wikidata ids to members without one: by the id of the Bundestag, then by name.

        A failed query is logged and leaves the members without an id until a later run.

        Args:
            ctx: The run context.
            period: Number of the electoral period.
            members: The members without a Wikidata id.
            counters: Counters of the run, updated in place.

        Returns:
            dict[str, str]: Wikidata id by member id.
        """
        if not members:
            return {}
        try:
            wikidata = fetch_wikidata_members(ctx, period)
        except (FetchError, ValueError) as e:
            logger.warning("Wikidata ids of %d members not assigned: %s", len(members), e)
            counters["wikidata_unavailable"] += 1
            return {}
        matcher = NameMatcher(wikidata.candidates)
        assigned: dict[str, Optional[str]] = {}
        for member in members:
            qid = wikidata.by_member_id.get(member.member_id)
            if qid:
                counters["wikidata_by_id"] += 1
            else:
                qid = matcher.match(member.name, member.year_of_birth)
                if qid:
                    counters["wikidata_by_name"] += 1
            assigned[member.member_id] = qid
        unique = _unique(assigned)
        unmatched = [member.name for member in members if member.member_id not in unique]
        if unmatched:
            logger.warning("%d members without a Wikidata id: %s", len(unmatched), ", ".join(unmatched[:20]))
        return unique

    @staticmethod
    def _legacy_ids(legacy: dict[str, Politician], members: list[Member], qids: dict[str, str]) -> dict[str, str]:
        """Assigns the entries of the former abgeordnetenwatch registry: by Wikidata id, then by name.

        Args:
            legacy: Entries of the former registry with a Bundestag mandate, by abgeordnetenwatch id.
            members: The members without an abgeordnetenwatch id.
            qids: Wikidata id by member id.

        Returns:
            dict[str, str]: abgeordnetenwatch id by member id.
        """
        by_qid: dict[str, list[str]] = defaultdict(list)
        for aw_id, politician in legacy.items():
            if politician.wikidata_qid:
                by_qid[politician.wikidata_qid].append(aw_id)
        matcher = NameMatcher(NameCandidate(aw_id, politician.name, politician.year_of_birth)
                              for aw_id, politician in legacy.items())
        assigned: dict[str, Optional[str]] = {}
        for member in members:
            same_qid = by_qid.get(qids.get(member.member_id) or "", [])
            assigned[member.member_id] = (same_qid[0] if len(same_qid) == 1
                                          else matcher.match(member.name, member.year_of_birth))
        return _unique(assigned)
