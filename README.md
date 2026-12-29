# German Politics Dataset
[![CI](https://github.com/kleinnconrad/dataset.politics.germany/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/kleinnconrad/dataset.politics.germany/actions/workflows/ci.yml)

> [!IMPORTANT]
> **The DIP API key expires on 31 May 2027.** Before that date, take the current key from the [DIP help page](https://dip.bundestag.de/%C3%BCber-dip/hilfe/api), replace the repository secret `DIP_API_KEY` (**Settings > Secrets and variables > Actions**) and the value in your local `.env`, and update the expiry date in `.github/workflows/pipeline.yml` (`DIP_KEY_VALID_UNTIL`) and in this note. The pipeline workflow shows a warning from 45 days before the date and fails from 14 days before, so that GitHub sends a notification.

A dataset of German politics for political analysis and the prediction of elections and other political events. A pipeline in GitHub Actions runs twice a week (Tuesdays and Fridays). It collects opinion polls, roll-call votes, parliamentary procedures, Wikipedia pageviews, news articles and press releases from public APIs, feeds and websites without bot protection, labels the news and press releases with Claude (`claude-sonnet-5-6`), and stores everything as partitioned JSON files in this repository.

The repository [kleinnconrad/dataset.monitoring](https://github.com/kleinnconrad/dataset.monitoring) monitors this dataset together with the other dataset repositories. Its [site](https://kleinnconrad.github.io/dataset.monitoring/), rebuilt once a week, shows whether each pipeline is healthy and up to date, lists the tables with their columns, and runs SQL queries in the browser on the records of the last 14 days; the tables of this dataset are in the schema `politics`.

## Table of Contents
- [Variable Overview](#variable-overview)
- [Dataset Overview](#dataset-overview)
- [Datasets](#datasets)
  - [News Items and Press Releases](#news-items-and-press-releases)
- [Data Model](#data-model)
- [Example Records](#example-records)
- [Sources and Fetch Rules](#sources-and-fetch-rules)
- [Pipeline](#pipeline)
- [Data Files](#data-files)
- [Workflows](#workflows)
- [Configuration](#configuration)
- [Running Locally](#running-locally)
- [Continuous Integration](#continuous-integration)
- [Setup](#setup)
- [License](#license)

## Variable Overview

The table lists the variables that carry content and the dataset (table) that stores them. Not listed are the fields that every record has, the ids of the items at their sources (polls, votes, procedures), ids that link the datasets (including the printed papers that link votes to procedures), Wikipedia titles, Wikidata and GESTA ids, URLs, the feed channel and the bookkeeping of revisions and annotations; all fields are in the [Data Model](#data-model). Of the common fields, `jurisdiction` gives the level of each record: `DE` for the federal level or the code of a state, e.g. `DE-BY` for a Landtag poll in Bavaria.

| Variable | Table | Description | Example |
|---|---|---|---|
| `parliament` | `polls` | Parliament the poll asks about: Bundestag, Landtag or European Parliament | `Bundestag` |
| `institute` | `polls` | Polling institute | `INSA` |
| `tasker` | `polls` | Client that commissioned the poll | `BILD` |
| `method` | `polls` | Survey method, e.g. online or telephone | `Online` |
| `fieldwork_start` | `polls` | First day of the fieldwork | `2026-10-16` |
| `fieldwork_end` | `polls` | Last day of the fieldwork | `2026-10-19` |
| `published_date` | `polls` | Publication date of the poll | `2026-10-20` |
| `sample_size` | `polls` | Number of respondents | `2002` |
| `results` | `polls` | Vote intention in percent by party code, without the other parties | `{"AFD": 30.0, "CDU_CSU": 18.0, "SPD": 14.0, "GRUENE": 14.0, "LINKE": 11.0, "FDP": 5.0, "BSW": 3.5}` |
| `others_share` | `polls` | Share of all other parties in percent | `4.5` |
| `entity_type` | `wikipedia_pageviews` | Subject of the article: party or politician | `politician` |
| `daily_views` | `wikipedia_pageviews` | Views by people per day of the German Wikipedia article of a party or politician, for the days since the previous run | `{..., "2026-10-17": 221, "2026-10-18": 242}` |
| `outlet_id` | `news_items` | Outlet that published the article | `berliner_zeitung` |
| `outlet_type` | `news_items` | Type of the outlet | `regional_daily` |
| `owner_group` | `news_items` | Publisher group of the outlet, or `public` | `Berliner Verlag` |
| `home_state` | `news_items` | State of a regional outlet (ISO 3166-2) | `DE-BE` |
| `title` | `news_items` | Title of the article | `Berliner Grüne und SPD geben grünes Licht für Koalitionsverhandlungen mit der Linken` |
| `published_at` | `news_items` | Publication time (UTC) | `2026-10-19T16:36:31Z` |
| `updated_at` | `news_items` | Last modification time (UTC) | `2026-10-19T19:59:42Z` |
| `section` | `news_items` | Section of the outlet | `Politik` |
| `feed_categories` | `news_items` | Categories of the item in the feed | `["Politik"]` |
| `keywords` | `news_items` | Keywords of the article page or news sitemap | `["Schienenverkehr", "Verkehrspolitik", "Nahverkehr"]` |
| `jsonld_type` | `news_items` | schema.org type of the page, e.g. news article or live blog | `NewsArticle` |
| `is_agency_copy` | `news_items` | Credited to a news agency | `false` |
| `author_count` | `news_items` | Number of named authors (names are not stored) | `1` |
| `word_count` | `news_items` | Word count stated by the article page (null if not given) | `null` |
| `is_paywalled` | `news_items` | Not accessible for free | `false` |
| `has_video` | `news_items` | Page embeds a video | `false` |
| `press_source_id` | `press_releases` | Government, ministry, parliament, parliamentary group, party or court that issued the release | `bundesregierung` |
| `actor_type` | `press_releases` | Type of the issuer | `federal_government` |
| `party` | `press_releases` | Party of an issuing party or parliamentary group | `LINKE` |
| `title` | `press_releases` | Title of the release | `Klares Zeichen für mehr Investitionen in Deutschland` |
| `published_at` | `press_releases` | Publication time (UTC) | `2026-10-19T12:41:48Z` |
| `feed_categories` | `press_releases` | Categories of the item in the feed | `["Gesundheit", "Antwort"]` |
| `is_political` | `text_annotations` | Item is about politics | `true` |
| `political_level` | `text_annotations` | Main political level: municipal, state, federal, EU or international | `State` |
| `states_concerned` | `text_annotations` | German states the item is mainly about | `["DE-BE"]` |
| `cap_topic` | `text_annotations` | Main policy topic (Comparative Agendas Project) | `Government operations` |
| `cap_topics_secondary` | `text_annotations` | Up to two further policy topics | `["Immigration", "Law and crime"]` |
| `issue_detail` | `text_annotations` | Specific issue in a few words | `Berlin coalition talks` |
| `article_type` | `text_annotations` | Form of the item: news, opinion, interview, analysis and others | `News` |
| `event_types` | `text_annotations` | Political events reported | `["Coalition formation", "Intra-party conflict"]` |
| `event_status` | `text_annotations` | Stage of the main event | `Ongoing` |
| `government_involved` | `text_annotations` | A government or its members act or are addressed | `true` |
| `mentioned_parties` | `text_annotations` | Parties the item refers to | `["CSU", "GRUENE", "SPD", "LINKE"]` |
| `party_roles` | `text_annotations` | Role of each mentioned party: initiator, target or commentator | `{"CSU": "Commentator", "GRUENE": "Target", "SPD": "Target", "LINKE": "Target"}` |
| `party_tone` | `text_annotations` | Tone toward each mentioned party | `{"CSU": "Neutral", "GRUENE": "Negative", "SPD": "Negative", "LINKE": "Negative"}` |
| `quoted_parties` | `text_annotations` | Parties whose representatives are quoted | `["CSU"]` |
| `mentioned_politicians` | `text_annotations` | Ids of the named politicians in the registry (Bundestag ids; abgeordnetenwatch ids in records before the switch to the Bundestag master data) | `["11003516"]` |
| `politician_tone` | `text_annotations` | Tone toward each named politician of the registry | `{"11003516": "Neutral"}` |
| `unresolved_person_count` | `text_annotations` | Number of named persons not in the registry (names are not stored) | `1` |
| `overall_tone` | `text_annotations` | Overall tone of the item | `Negative` |
| `government_tone` | `text_annotations` | Tone toward the federal government | `Neutral` |
| `frame` | `text_annotations` | Dominant news frame (Semetko and Valkenburg) | `Conflict` |
| `conflict_pairs` | `text_annotations` | Pairs of parties reported in dispute | `[["CSU", "GRUENE"], ["CSU", "SPD"], ["CSU", "LINKE"]]` |
| `reports_poll` | `text_annotations` | Poll results reported | `false` |
| `poll_institute` | `text_annotations` | Institute of a reported poll | `Forsa` |
| `upcoming_events` | `text_annotations` | Future events with type and date | `[{"event_type": "Party convention", "date": "2026-10-31"}]` |
| `communication_type` | `text_annotations` | Purpose of a press release; `Not applicable` for news | `Achievement claim` |
| `populism_markers` | `text_annotations` | Populist rhetoric in a press release: anti-elite, people-centric or exclusionary | `["Anti-elite"]` |
| `parliament_period` | `roll_call_votes` | Electoral period of the Bundestag | `Bundestag 2025 - 2029` |
| `vote_date` | `roll_call_votes` | Date of the vote | `2026-10-15` |
| `title` | `roll_call_votes` | Title of the vote | `Verlängerung des Bundeswehreinsatzes im Südsudan (UNMISS)` |
| `topics` | `roll_call_votes` | Topics assigned by abgeordnetenwatch (empty for votes from the Bundestag) | `["Außenpolitik und internationale Beziehungen", "Verteidigung"]` |
| `committees` | `roll_call_votes` | Committees in charge | `["Auswärtiger Ausschuss", "Haushaltsausschuss"]` |
| `accepted` | `roll_call_votes` | Motion accepted | `true` |
| `yes` | `roll_call_votes` | Number of yes votes | `496` |
| `no` | `roll_call_votes` | Number of no votes | `73` |
| `abstain` | `roll_call_votes` | Number of abstentions | `4` |
| `no_show` | `roll_call_votes` | Number of members who did not vote | `57` |
| `by_faction` | `roll_call_votes` | Yes, no, abstain and no_show counts per parliamentary group (`NONE` for members without a group) | `{"AFD": {"yes": 109, "no": 21, "abstain": 4, "no_show": 16}, ...}` |
| `cohesion` | `roll_call_votes` | Rice index of voting cohesion per parliamentary group (0 to 1) | `{"AFD": 0.6769, "CDU_CSU": 1.0, "GRUENE": 1.0, "LINKE": 1.0, "SPD": 1.0}` |
| `defectors` | `roll_call_votes` | Members per parliamentary group who voted against the group majority | `{"AFD": 21, "CDU_CSU": 0, "GRUENE": 0, "LINKE": 0, "SPD": 0}` |
| `vote_date` | `mp_votes` | Date of the vote | `2026-10-15` |
| `faction` | `mp_votes` | Parliamentary group of the member at the time of the vote (party code, `NONE` without a group) | `CDU_CSU` |
| `vote` | `mp_votes` | Vote of the member: yes, no, abstain or no_show | `yes` |
| `voted_against_faction` | `mp_votes` | Member voted against the majority of the group | `false` |
| `procedure_type` | `parliamentary_procedures` | Type of the procedure, e.g. legislation, motion or minor interpellation | `Gesetzgebung` |
| `electoral_period` | `parliamentary_procedures` | Electoral period of the Bundestag | `21` |
| `title` | `parliamentary_procedures` | Title of the procedure | `Gesetz zur Änderung des Tabaksteuergesetzes` |
| `initiators` | `parliamentary_procedures` | Initiators, e.g. the federal government, the Bundesrat or a parliamentary group | `["Bundesregierung"]` |
| `subject_areas` | `parliamentary_procedures` | Subject areas (Sachgebiete) of the DIP | `["Gesundheit", "Öffentliche Finanzen, Steuern und Abgaben"]` |
| `descriptors` | `parliamentary_procedures` | Subject descriptors of the DIP thesaurus | `["Ordnungsruf", "Parlamentarische Ordnung"]` |
| `consent_required` | `parliamentary_procedures` | Consent of the Bundesrat required | `false` |
| `status` | `parliamentary_procedures` | Current status (Beratungsstand) | `Verkündet` |
| `latest_document_date` | `parliamentary_procedures` | Date of the latest document of the procedure | `2026-10-16` |
| `name` | `politicians` | Full name | `Alexander Dobrindt` |
| `party` | `politicians` | Current party as party code (`NONE` without a party) | `CSU` |
| `sex` | `politicians` | Sex as stated in the master data of the Bundestag | `male` |
| `abgeordnetenwatch_id` | `politicians` | Id of the member at abgeordnetenwatch, which links the records written before the switch to the Bundestag master data; null for members who were not in the abgeordnetenwatch registry | `79412` |
| `year_of_birth` | `politicians` | Year of birth | `1970` |
| `mandates` | `politicians` | Current mandates: parliament, period, faction, constituency, electoral list, how the mandate was won, start and end date | `[{"parliament": "Bundestag", "period": "Bundestag 2025 - 2029", "faction": "CDU_CSU", "constituency": "225 - Weilheim", "electoral_list": "Landesliste Bayern", "start_date": null, "end_date": null, "mandate_won": "constituency"}]` |

## Dataset Overview
<!-- DATASET_OVERVIEW_START -->
**Last updated:** 2026-12-29 08:26 UTC

| Dataset | Records | Items | Files | Observed | Content |
|---|---|---|---|---|---|
| `polls` | 4,048 | 4,048 | 21 | 2026-10-19 to 2026-12-29 | One published opinion poll (Sonntagsfrage). |
| `wikipedia_pageviews` | 9,473 | 9,473 | 11 | 2026-10-19 to 2026-12-29 | Daily views of the German Wikipedia article of a party or politician. |
| `news_items` | 59,101 | 59,052 | 22 | 2026-10-20 to 2026-12-29 | Metadata of one news article. The text is not stored. |
| `press_releases` | 2,515 | 2,492 | 22 | 2026-10-20 to 2026-12-29 | Metadata of one press release. The text is not stored. |
| `text_annotations` | 9,028 | 9,028 | 22 | 2026-10-20 to 2026-12-29 | Labels of one news article or press release, assigned by a language model. |
| `roll_call_votes` | 270 | 270 | 8 | 2026-10-19 to 2026-12-22 | One roll-call vote (namentliche Abstimmung) in the Bundestag. |
| `mp_votes` | 187,167 | 187,167 | 8 | 2026-10-19 to 2026-12-22 | The vote of one member in one roll-call vote. |
| `parliamentary_procedures` | 23,746 | 21,842 | 22 | 2026-10-19 to 2026-12-29 | One parliamentary procedure (Vorgang) in the DIP, recorded when it appears or changes. |
| `politicians` | 3,380 | 3,254 | 7 | 2026-10-19 to 2026-12-15 | A politician with a current mandate, recorded when the entry appears or changes. |

**Runs**

- **Latest run:** 2026-12-29 08:08 UTC (normal)
  - `bundestag_votes`: ok
  - `feeds`: ok (news_items 2,087, press_releases 52, text_annotations 400)
  - `parliamentary_procedures`: ok (parliamentary_procedures 18)
  - `politicians`: ok
  - `polls`: ok (polls 1)
  - `wikipedia_pageviews`: ok (wikipedia_pageviews 641)

**Sources**

- **News outlets:** 40 configured (40 active)
- **Press-release sources:** 28 configured (26 active, 2 removed)

<details>
<summary>News outlets: items per source</summary>

| Source | Type | Status | Items | Last 30 days | Annotated | With lead text | Latest publication |
|---|---|---|---|---|---|---|---|
| Augsburger Allgemeine | regional daily | active | 1,885 | 771 | 8.7% (164) | 0.0% (0) | 2026-12-29 |
| Berliner Zeitung | regional daily | active | 1,006 | 449 | 16.1% (162) | 16.1% (162) | 2026-12-29 |
| Bild | tabloid | active | 3,244 | 1,300 | 5.3% (173) | 5.3% (173) | 2026-12-29 |
| BR24 | public broadcaster regional | active | 897 | 442 | 20.2% (181) | 0.0% (0) | 2026-12-29 |
| buten un binnen | public broadcaster regional | active | 147 | 62 | 76.9% (113) | 0.0% (0) | 2026-12-28 |
| Der Spiegel | weekly magazine | active | 1,808 | 794 | 9.2% (167) | 0.0% (0) | 2026-12-29 |
| Der Tagesspiegel | national daily | active | 2,599 | 1,100 | 6.5% (169) | 0.0% (0) | 2026-12-29 |
| Deutschlandfunk | public broadcaster national | active | 219 | 82 | 69.9% (153) | 69.9% (153) | 2026-12-28 |
| Die Welt | national daily | active | 4,639 | 2,050 | 4.0% (186) | 3.1% (145) | 2026-12-29 |
| Focus Online | weekly magazine | active | 2,220 | 874 | 7.8% (174) | 7.6% (168) | 2026-12-29 |
| Freie Presse | regional daily | active | 386 | 185 | 40.7% (157) | 0.0% (0) | 2026-12-29 |
| Hamburger Abendblatt | regional daily | active | 2,316 | 956 | 6.3% (147) | 3.7% (85) | 2026-12-29 |
| Handelsblatt | business | active | 1,655 | 728 | 10.3% (171) | 10.2% (169) | 2026-12-29 |
| hessenschau.de | public broadcaster regional | active | 298 | 140 | 44.3% (132) | 0.0% (0) | 2026-12-28 |
| Lausitzer Rundschau | regional daily | active | 1,024 | 479 | 15.7% (161) | 0.0% (0) | 2026-12-29 |
| MDR | public broadcaster regional | active | 1,129 | 533 | 15.3% (173) | 0.0% (0) | 2026-12-29 |
| n-tv.de | online only | active | 2,674 | 1,104 | 6.5% (175) | 6.5% (174) | 2026-12-29 |
| NDR | public broadcaster regional | active | 414 | 200 | 42.3% (175) | 0.0% (0) | 2026-12-29 |
| Neue Osnabrücker Zeitung | regional daily | active | 5,571 | 2,269 | 3.2% (176) | 0.0% (0) | 2026-12-29 |
| Nordkurier | regional daily | active | 1,667 | 701 | 9.5% (159) | 9.5% (159) | 2026-12-29 |
| Nürnberger Nachrichten | regional daily | active | 651 | 260 | 25.2% (164) | 0.0% (0) | 2026-12-29 |
| rbb24 | public broadcaster regional | active | 300 | 130 | 51.3% (154) | 0.0% (0) | 2026-12-29 |
| Rheinische Post | regional daily | active | 2,013 | 921 | 8.1% (164) | 0.0% (0) | 2026-12-29 |
| Saarbrücker Zeitung | regional daily | active | 350 | 158 | 45.1% (158) | 42.9% (150) | 2026-12-29 |
| shz.de | regional daily | active | 2,066 | 842 | 8.1% (167) | 0.0% (0) | 2026-12-29 |
| Stuttgarter Zeitung | regional daily | active | 1,248 | 592 | 13.2% (165) | 0.0% (0) | 2026-12-29 |
| SWR Aktuell | public broadcaster regional | active | 262 | 99 | 59.9% (157) | 0.0% (0) | 2026-12-28 |
| Süddeutsche Zeitung | national daily | active | 506 | 219 | 34.0% (172) | 0.0% (0) | 2026-12-29 |
| Südkurier | regional daily | active | 1,097 | 451 | 14.3% (157) | 0.0% (0) | 2026-12-29 |
| t-online | online only | active | 1,514 | 672 | 11.2% (169) | 0.0% (0) | 2026-12-29 |
| tagesschau.de | public broadcaster national | active | 1,314 | 572 | 13.2% (174) | 0.0% (0) | 2026-12-29 |
| taz | national daily | active | 1,223 | 536 | 13.8% (169) | 0.0% (0) | 2026-12-28 |
| Thüringer Allgemeine | regional daily | active | 1,820 | 716 | 8.1% (148) | 3.9% (71) | 2026-12-29 |
| Trierischer Volksfreund | regional daily | active | 508 | 233 | 30.7% (156) | 30.7% (156) | 2026-12-29 |
| Volksstimme | regional daily | active | 2,561 | 1,202 | 6.2% (158) | 0.0% (0) | 2026-12-29 |
| WAZ | regional daily | active | 1,620 | 669 | 9.5% (154) | 4.3% (69) | 2026-12-29 |
| WDR | public broadcaster regional | active | 612 | 263 | 27.9% (171) | 0.0% (0) | 2026-12-29 |
| Weser-Kurier | regional daily | active | 399 | 186 | 40.6% (162) | 0.0% (0) | 2026-12-29 |
| Wiesbadener Kurier | regional daily | active | 1,795 | 769 | 9.0% (162) | 0.0% (0) | 2026-12-29 |
| ZDFheute | public broadcaster national | active | 1,444 | 622 | 12.3% (178) | 8.5% (123) | 2026-12-29 |

</details>

<details>
<summary>Press-release sources: items per source</summary>

| Source | Type | Status | Items | Last 30 days | Annotated | With lead text | Latest publication |
|---|---|---|---|---|---|---|---|
| AfD | party | active | 32 | 10 | 100.0% (32) | 100.0% (32) | 2026-12-18 |
| AfD-Fraktion im Bundestag | parliamentary group | active | 161 | 64 | 100.0% (161) | 100.0% (161) | 2026-12-28 |
| Bayerische Staatsregierung | state government | active | 661 | 231 | 100.0% (661) | 90.8% (600) | 2026-12-28 |
| Bundeskanzleramt | federal government | active | 74 | 29 | 100.0% (74) | 100.0% (74) | 2026-12-18 |
| Bundesministerium der Justiz und für Verbraucherschutz | federal ministry | active | 13 | 2 | 100.0% (13) | 92.3% (12) | 2026-12-08 |
| Bundesministerium der Verteidigung | federal ministry | active | 77 | 29 | 100.0% (77) | 0.0% (0) | 2026-12-28 |
| Bundesministerium des Innern | federal ministry | active | 12 | 3 | 100.0% (12) | 91.7% (11) | 2026-12-09 |
| Bundesministerium für Bildung, Familie, Senioren, Frauen und Jugend | federal ministry | active | 73 | 24 | 100.0% (73) | 100.0% (73) | 2026-12-21 |
| Bundesministerium für Digitales und Staatsmodernisierung | federal ministry | active | 12 | 0 | 100.0% (12) | 100.0% (12) | 2026-11-20 |
| Bundesministerium für Gesundheit | federal ministry | active | 11 | 6 | 100.0% (11) | 100.0% (11) | 2026-12-21 |
| Bundesministerium für Umwelt, Klimaschutz, Naturschutz und nukleare Sicherheit | federal ministry | active | 45 | 19 | 100.0% (45) | 0.0% (0) | 2026-12-28 |
| Bundesministerium für wirtschaftliche Zusammenarbeit und Entwicklung | federal ministry | active | 14 | 4 | 100.0% (14) | 100.0% (14) | 2026-12-09 |
| Bundesministerium für Wohnen, Stadtentwicklung und Bauwesen | federal ministry | active | 7 | 5 | 100.0% (7) | 100.0% (7) | 2026-12-23 |
| Bundesrat | bundesrat | active | 12 | 5 | 100.0% (12) | 0.0% (0) | 2026-12-07 |
| Bundesregierung | federal government | active | 221 | 88 | 100.0% (221) | 100.0% (221) | 2026-12-28 |
| Bündnis 90/Die Grünen Bundestagsfraktion | parliamentary group | active | 50 | 27 | 100.0% (50) | 100.0% (50) | 2026-12-22 |
| Bündnis Sahra Wagenknecht | party | removed | 1 | 0 | 100.0% (1) | 100.0% (1) | 2026-10-20 |
| CDU | party | active | 41 | 14 | 100.0% (41) | 100.0% (41) | 2026-12-27 |
| CSU | party | active | 3 | 2 | 100.0% (3) | 100.0% (3) | 2026-12-18 |
| Deutscher Bundestag | bundestag | active | 526 | 217 | 100.0% (526) | 100.0% (526) | 2026-12-28 |
| Die Linke | party | active | 40 | 14 | 100.0% (40) | 100.0% (40) | 2026-12-28 |
| FDP | party | active | 126 | 39 | 100.0% (126) | 100.0% (126) | 2026-12-26 |
| Fraktion Die Linke im Bundestag | parliamentary group | active | 161 | 51 | 100.0% (161) | 99.4% (160) | 2026-12-28 |
| Niedersächsische Landesregierung | state government | active | 60 | 31 | 100.0% (60) | 96.7% (58) | 2026-12-27 |
| Saarländische Landesregierung | state government | removed | 0 | 0 | 0.0% (0) | 0.0% (0) | none |
| Senatskanzlei Berlin | state government | active | 18 | 6 | 100.0% (18) | 77.8% (14) | 2026-12-29 |
| SPD | party | active | 3 | 3 | 100.0% (3) | 66.7% (2) | 2026-12-08 |
| SPD-Bundestagsfraktion | parliamentary group | active | 61 | 32 | 100.0% (61) | 100.0% (61) | 2026-12-18 |

</details>

**Annotations**

- **Annotated items:** 9,042 of 61,616 (14.7%)
- **Text seen by the model:** title_only 31,135, title_teaser 26,214, lead_text 4,267

**Main topics of political items, last 30 days** (3,586 items)

| Topic | Items | Share |
|---|---|---|
| Government operations | 892 | 24.9% |
| International affairs | 456 | 12.7% |
| Law and crime | 278 | 7.8% |
| Macroeconomics | 258 | 7.2% |
| Defense | 237 | 6.6% |
| Civil rights and liberties | 221 | 6.2% |
| Health | 178 | 5.0% |
| Social welfare | 156 | 4.4% |
| Culture | 129 | 3.6% |
| Energy | 117 | 3.3% |

**Fields** (Filled: records with a value that is not null and not empty)

<details>
<summary><code>polls</code>: 21 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (4,048) | 4,048 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (4,048) | 1 |
| `dataset` | Name of the dataset. | 100.0% (4,048) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (4,048) | 3 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (4,048) | 22 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (4,048) | 1 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (4,048) | 1 |
| `license` | License or terms of the source. | 100.0% (4,048) | 1 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (4,048) | 17 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (4,048) | 2 |
| `poll_id` | Id of the poll at DAWUM. | 100.0% (4,048) | 4,048 |
| `parliament` | Parliament the poll asks about. | 100.0% (4,048) | 3 |
| `institute` | Polling institute. | 100.0% (4,048) | 22 |
| `tasker` | Client that commissioned the poll. | 100.0% (4,048) | 119 |
| `method` | Survey method. | 100.0% (4,048) | 6 |
| `fieldwork_start` | First day of the fieldwork. | 100.0% (4,048) | 2,204 |
| `fieldwork_end` | Last day of the fieldwork. | 100.0% (4,048) | 2,246 |
| `published_date` | Publication date of the poll. | 100.0% (4,048) | 2,474 |
| `sample_size` | Number of respondents. | 100.0% (4,048) | 1,064 |
| `results` | Vote intention in percent by party code, without the others. | 100.0% (4,048) | 26 |
| `others_share` | Share of all other parties in percent. | 100.0% (4,048) | 64 |

</details>

<details>
<summary><code>wikipedia_pageviews</code>: 15 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (9,473) | 9,473 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (9,473) | 1 |
| `dataset` | Name of the dataset. | 100.0% (9,473) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (9,473) | 3 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (9,473) | 1,489 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (9,473) | 1 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (9,473) | 9,473 |
| `license` | License or terms of the source. | 100.0% (9,473) | 1 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (9,473) | 1 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (9,473) | 2 |
| `entity_id` | Party code, or politician id as in politicians: the id of the Bundestag, or the abgeordnetenwatch id in records written before the registry moved to the Bundestag. | 100.0% (9,473) | 1,624 |
| `entity_type` | Type of the entity. | 100.0% (9,473) | 2 |
| `wikipedia_title` | Title of the article in the German Wikipedia. | 100.0% (9,473) | 995 |
| `wikidata_qid` | Wikidata id of the entity. | 98.7% (9,352) | 984 |
| `daily_views` | Views by human users per day (UTC), for the days since the previous run. | 100.0% (9,473) | 4,199 |

</details>

<details>
<summary><code>news_items</code>: 30 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (59,101) | 59,052 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (59,101) | 1 |
| `dataset` | Name of the dataset. | 100.0% (59,101) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (59,101) | 3 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (59,101) | 1,577 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (59,101) | 40 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (59,101) | 59,052 |
| `license` | License or terms of the source. | 100.0% (59,101) | 1 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (59,101) | 17 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (59,101) | 1 |
| `outlet_id` | Id of the outlet. | 100.0% (59,101) | 40 |
| `outlet_type` | Type of the outlet. | 100.0% (59,101) | 8 |
| `owner_group` | Publisher group of the outlet, or 'public' for public broadcasters. | 100.0% (59,101) | 20 |
| `home_state` | State of a regional outlet; null for national outlets. | 57.6% (34,042) | 16 |
| `channel` | Where the article was found: RSS/Atom feed or news sitemap. | 100.0% (59,101) | 2 |
| `url` | URL of the article. | 100.0% (59,101) | 59,052 |
| `canonical_url` | Canonical URL declared by the article page. | 3.9% (2,279) | 2,264 |
| `title` | Title of the article. | 100.0% (59,101) | 49,227 |
| `published_at` | Publication time (UTC). | 100.0% (59,090) | 48,557 |
| `updated_at` | Last modification time from the article page (UTC). | 3.3% (1,940) | 1,752 |
| `section` | Section of the outlet, from the page, the feed or the URL path. | 34.4% (20,305) | 1,184 |
| `feed_categories` | Categories of the item in the feed. | 33.7% (19,937) | 5,166 |
| `keywords` | Keywords from the article page or the news sitemap. | 27.4% (16,190) | 18,791 |
| `jsonld_type` | schema.org type of the article page, e.g. NewsArticle or OpinionNewsArticle. | 3.4% (1,996) | 3 |
| `is_agency_copy` | True if the article is credited to a news agency (dpa, AFP, Reuters, epd, KNA, AP). Null without page data. | 3.4% (1,996) | 2 |
| `author_count` | Number of named authors. Author names are not stored. Null without page data. | 3.4% (1,996) | 9 |
| `word_count` | Word count from the article page. Null if not given. | 0.0% (0) | 0 |
| `is_paywalled` | True if the page marks the article as not accessible for free. Null without page data. | 2.6% (1,508) | 2 |
| `has_video` | True if the article page embeds a video. Null without page data. | 3.9% (2,289) | 2 |
| `content_basis` | Text available for the annotation: title only, title and teaser, or lead text of the page. | 100.0% (59,101) | 3 |

</details>

<details>
<summary><code>press_releases</code>: 19 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (2,515) | 2,492 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (2,515) | 1 |
| `dataset` | Name of the dataset. | 100.0% (2,515) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (2,515) | 3 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (2,515) | 2,155 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (2,515) | 27 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (2,515) | 2,492 |
| `license` | License or terms of the source. | 100.0% (2,515) | 1 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (2,515) | 4 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (2,515) | 1 |
| `press_source_id` | Id of the press source. | 100.0% (2,515) | 27 |
| `actor_type` | Type of the issuing actor. | 100.0% (2,515) | 7 |
| `party` | Party of a party or parliamentary group; null for other actors. | 27.0% (679) | 8 |
| `url` | URL of the press release. | 100.0% (2,515) | 2,492 |
| `canonical_url` | Canonical URL declared by the page. | 46.2% (1,161) | 1,139 |
| `title` | Title of the press release. | 100.0% (2,515) | 2,361 |
| `published_at` | Publication time (UTC). | 97.7% (2,458) | 1,756 |
| `feed_categories` | Categories of the item in the feed. | 31.0% (779) | 195 |
| `content_basis` | Text available for the annotation. | 100.0% (2,515) | 3 |

</details>

<details>
<summary><code>text_annotations</code>: 41 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (9,028) | 9,028 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (9,028) | 1 |
| `dataset` | Name of the dataset. | 100.0% (9,028) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (9,028) | 3 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (9,028) | 712 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (9,028) | 67 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (9,028) | 8,997 |
| `license` | License or terms of the source. | 100.0% (9,028) | 1 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (9,028) | 17 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (9,028) | 1 |
| `item_dataset` | Dataset of the annotated item. | 100.0% (9,028) | 2 |
| `item_id` | record_id of the annotated item. | 100.0% (9,028) | 8,997 |
| `model` | Language model that produced the labels. | 100.0% (9,028) | 3 |
| `extraction_hash` | Hash of the prompt, response schema and model settings. Labels with the same hash were produced under the same conditions. | 100.0% (9,028) | 11 |
| `content_basis` | Text the model saw: title only, title and teaser, or lead text. | 100.0% (9,028) | 3 |
| `is_political` | Whether the item is about politics. | 100.0% (9,028) | 2 |
| `political_level` | Main political level of the item. | 100.0% (9,028) | 6 |
| `states_concerned` | States the item is mainly about. | 35.6% (3,212) | 16 |
| `cap_topic` | Main policy topic (Comparative Agendas Project). | 100.0% (9,028) | 22 |
| `cap_topics_secondary` | Further policy topics. | 60.9% (5,499) | 22 |
| `issue_detail` | Specific issue in a few words. | 90.1% (8,130) | 6,355 |
| `article_type` | Form of the item. | 100.0% (9,028) | 8 |
| `event_types` | Types of political events reported. | 73.4% (6,623) | 19 |
| `event_status` | Stage of the main event. | 100.0% (9,028) | 4 |
| `government_involved` | Whether a government or its members act or are addressed. | 100.0% (9,028) | 2 |
| `mentioned_parties` | Parties the item refers to. | 41.2% (3,723) | 13 |
| `party_roles` | Role of each mentioned party. | 41.2% (3,723) | 13 |
| `party_tone` | Tone toward each mentioned party. | 41.2% (3,723) | 13 |
| `quoted_parties` | Parties whose representatives are quoted. | 15.7% (1,413) | 11 |
| `mentioned_politicians` | Ids of the named politicians that are in the entity registry, as in politicians: ids of the Bundestag, or abgeordnetenwatch ids in records written before the registry moved to the Bundestag. | 25.0% (2,261) | 572 |
| `politician_tone` | Tone toward each resolved politician, by politician id. | 25.0% (2,261) | 572 |
| `unresolved_person_count` | Number of named persons that are not in the entity registry. Their names are not stored. | 100.0% (9,028) | 9 |
| `overall_tone` | Overall tone of the item. | 100.0% (9,028) | 4 |
| `government_tone` | Tone toward the federal government. | 100.0% (9,028) | 5 |
| `frame` | Dominant news frame (Semetko and Valkenburg). | 100.0% (9,028) | 6 |
| `conflict_pairs` | Pairs of parties reported in dispute, each pair sorted. | 5.7% (517) | 41 |
| `reports_poll` | Whether poll results are reported. | 100.0% (9,028) | 2 |
| `poll_institute` | Polling institute of a reported poll. | 1.4% (124) | 54 |
| `upcoming_events` | Future events with event_type and date (YYYY-MM-DD). | 9.4% (853) | 334 |
| `communication_type` | Purpose of a press release; 'Not applicable' for news. | 100.0% (9,028) | 9 |
| `populism_markers` | Populist rhetoric in a press release. | 4.0% (360) | 3 |

</details>

<details>
<summary><code>roll_call_votes</code>: 25 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (270) | 270 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (270) | 1 |
| `dataset` | Name of the dataset. | 100.0% (270) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (270) | 3 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (270) | 20 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (270) | 2 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (270) | 270 |
| `license` | License or terms of the source. | 100.0% (270) | 2 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (270) | 1 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (270) | 2 |
| `vote_id` | Id of the vote at the source: the poll id at abgeordnetenwatch (source_id abgeordnetenwatch, votes until 2026-11-13), or electoral period, session and vote number of the Bundestag, e.g. '21-109-4' (source_id bundestag). | 100.0% (270) | 270 |
| `parliament_period` | Electoral period, e.g. 'Bundestag 2025 - 2029'. | 100.0% (270) | 2 |
| `vote_date` | Date of the vote. | 100.0% (270) | 133 |
| `title` | Title of the vote. | 100.0% (270) | 262 |
| `topics` | Topics assigned by abgeordnetenwatch; empty for votes from the Bundestag. | 94.1% (254) | 29 |
| `committees` | Committees in charge; empty for votes from the Bundestag. | 74.8% (202) | 27 |
| `printed_papers` | Numbers of the Bundestag printed papers (Drucksachen) linked in the description of the vote, e.g. '21/7869'. They link the vote to procedures in the DIP (filter f.dokumentnummer). Empty for votes from the Bundestag. | 94.1% (254) | 437 |
| `accepted` | Whether the motion was accepted; null for votes from the Bundestag. | 94.8% (256) | 2 |
| `yes` | Number of yes votes. | 100.0% (270) | 194 |
| `no` | Number of no votes. | 100.0% (270) | 192 |
| `abstain` | Number of abstentions. | 100.0% (270) | 52 |
| `no_show` | Number of members who did not vote. | 100.0% (270) | 104 |
| `by_faction` | Counts of yes, no, abstain and no_show by parliamentary group at the time of the vote (party code, NONE for members without a group). | 100.0% (270) | 8 |
| `cohesion` | Rice index \|yes - no\| / (yes + no) per parliamentary group; null if the group cast no yes or no votes. Members without a group (NONE) are not included. | 100.0% (270) | 7 |
| `defectors` | Members per parliamentary group who voted yes while the group cast more no than yes votes, or no while it cast more yes than no votes. Members without a group (NONE) are not included. | 100.0% (270) | 7 |

</details>

<details>
<summary><code>mp_votes</code>: 16 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (187,167) | 187,167 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (187,167) | 1 |
| `dataset` | Name of the dataset. | 100.0% (187,167) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (187,167) | 3 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (187,167) | 23 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (187,167) | 2 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (187,167) | 178,361 |
| `license` | License or terms of the source. | 100.0% (187,167) | 2 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (187,167) | 1 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (187,167) | 2 |
| `vote_id` | Id of the vote at the source, as in roll_call_votes. | 100.0% (187,167) | 270 |
| `vote_date` | Date of the vote. | 100.0% (187,167) | 133 |
| `politician_id` | Id of the politician as in politicians: the id of the Bundestag, or the abgeordnetenwatch id in records written before the registry moved to the Bundestag. For votes from the Bundestag, assigned by matching the member's name to the politician registry. | 100.0% (187,167) | 1,639 |
| `faction` | Parliamentary group at the time of the vote as party code, NONE for members without a group. | 100.0% (187,167) | 8 |
| `vote` | The member's vote. | 100.0% (187,167) | 4 |
| `voted_against_faction` | True if the member voted yes while the group cast more no than yes votes, or no while it cast more yes than no votes. Always false for members without a group. | 100.0% (187,167) | 2 |

</details>

<details>
<summary><code>parliamentary_procedures</code>: 24 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (23,746) | 21,842 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (23,746) | 9 |
| `dataset` | Name of the dataset. | 100.0% (23,746) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (23,746) | 3 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (23,746) | 44 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (23,746) | 1 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (23,746) | 21,842 |
| `license` | License or terms of the source. | 100.0% (23,746) | 1 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (23,746) | 1 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (23,746) | 1 |
| `procedure_id` | Id of the procedure in the DIP. | 100.0% (23,746) | 21,842 |
| `change` | new for the first observation, status_changed if the status changed, updated for other tracked changes. | 100.0% (23,746) | 3 |
| `procedure_type` | Type of the procedure, e.g. Gesetzgebung, Antrag, Kleine Anfrage. | 100.0% (23,746) | 43 |
| `electoral_period` | Electoral period of the Bundestag. | 100.0% (23,746) | 1 |
| `title` | Title of the procedure. | 100.0% (23,746) | 21,659 |
| `initiators` | Initiators, e.g. Bundesregierung, Bundesrat or a parliamentary group. | 43.6% (10,361) | 88 |
| `subject_areas` | Subject areas (Sachgebiete) of the DIP. | 29.5% (7,000) | 28 |
| `descriptors` | Subject descriptors of the DIP thesaurus. | 87.5% (20,782) | 8,204 |
| `consent_required` | Whether the consent of the Bundesrat is required, from the latest statement of the DIP (bill, Bundestag decision or promulgation); null if not stated. | 3.4% (800) | 2 |
| `status` | Current status (Beratungsstand). | 84.4% (20,041) | 27 |
| `previous_status` | Status at the previous observation; null for new procedures. | 7.6% (1,816) | 19 |
| `gesta_id` | GESTA id of a bill. | 3.4% (798) | 483 |
| `dip_updated_at` | Last update of the procedure in the DIP (UTC). | 100.0% (23,746) | 11,281 |
| `latest_document_date` | Date of the latest document of the procedure (DIP field datum), e.g. of the printed paper or plenary record that set the current status. | 100.0% (23,735) | 431 |

</details>

<details>
<summary><code>politicians</code>: 18 fields</summary>

| Field | Description | Filled | Distinct values |
|---|---|---|---|
| `record_id` | Stable id of the item. Together with revision it identifies a record. | 100.0% (3,380) | 3,254 |
| `revision` | 0 for the first observation; incremented each time the source changes the item. | 100.0% (3,380) | 3 |
| `dataset` | Name of the dataset. | 100.0% (3,380) | 1 |
| `schema_version` | Version of the record schema. | 100.0% (3,380) | 2 |
| `observed_at` | UTC time at which the pipeline observed this version of the item. Filtering observed_at <= t gives the state of knowledge at time t. | 100.0% (3,380) | 7 |
| `source_id` | Id of the source (API, outlet or press source). | 100.0% (3,380) | 2 |
| `source_url` | URL of the item or of the API resource it was read from. | 100.0% (3,380) | 2,625 |
| `license` | License or terms of the source. | 100.0% (3,380) | 2 |
| `jurisdiction` | DE for the federal level, ISO 3166-2 code for a state. | 100.0% (3,380) | 17 |
| `backfilled` | True if the item is older than the start of collection for its dataset, so that observed_at does not reflect when it became public. | 100.0% (3,380) | 1 |
| `politician_id` | Eight-digit id of the member in the master data of the Bundestag (source_id bundestag); the id at abgeordnetenwatch in the records from abgeordnetenwatch. | 100.0% (3,380) | 3,254 |
| `name` | Full name. | 100.0% (3,380) | 2,637 |
| `party` | Current party as party code; NONE without party; OTHER for parties not in the registry; null if unknown. | 100.0% (3,380) | 12 |
| `sex` | Sex as stated by the source. | 99.7% (3,369) | 3 |
| `year_of_birth` | Year of birth. | 90.8% (3,068) | 61 |
| `wikidata_qid` | Wikidata id; for members of the Bundestag found by the id of the Bundestag or by name in the members of the electoral period at Wikidata. | 48.3% (1,631) | 984 |
| `abgeordnetenwatch_id` | Id of the politician at abgeordnetenwatch, which links the records written before the registry moved to the Bundestag; null for members who were not in the registry of abgeordnetenwatch. | 18.7% (631) | 630 |
| `mandates` | Current mandates with parliament, period, faction (party code, NONE without group), constituency and electoral_list the member stood in (null if none), mandate_won (constituency, list or moved_up), start_date and end_date (YYYY-MM-DD; null if equal to the start or end of the period). | 100.0% (3,380) | 2,660 |

</details>
<!-- DATASET_OVERVIEW_END -->

## Datasets

| Dataset | Content | Source | Kind |
|---|---|---|---|
| `polls` | Opinion polls (Sonntagsfrage) for the Bundestag, the 16 state parliaments and the European Parliament, since 2017 | DAWUM | event |
| `wikipedia_pageviews` | Daily views of the German Wikipedia articles of parties (since July 2015) and members of parliament | Wikimedia | event |
| `news_items` | Metadata of political news articles of German outlets | RSS feeds, news sitemaps, article pages | event |
| `press_releases` | Metadata of press releases of the federal government, ministries, parliaments, parliamentary groups, parties and courts | RSS feeds | event |
| `text_annotations` | Claude labels of up to 400 news articles and press releases per run (press releases first): topic, event types, parties and politicians with role and tone, frame, conflicts, polls, upcoming events | Claude | event |
| `roll_call_votes` | Roll-call votes of the Bundestag with counts, cohesion and defectors per parliamentary group, and the printed papers (Drucksachen) they refer to | abgeordnetenwatch.de (until 2026-11-13), Deutscher Bundestag (from 2026-11-14) | event |
| `mp_votes` | The vote of each member in each roll-call vote | abgeordnetenwatch.de (until 2026-11-13), Deutscher Bundestag (from 2026-11-14) | event |
| `parliamentary_procedures` | Procedures of the Bundestag and Bundesrat (bills, motions, interpellations), recorded when they appear or change | Bundestag DIP | change |
| `politicians` | Current members of the Bundestag with party, mandates, Wikidata id and abgeordnetenwatch id, recorded when they appear or change; until 2026-11-17 also the members of the 16 state parliaments | Deutscher Bundestag (master data; abgeordnetenwatch.de until 2026-11-17) | change |

> [!IMPORTANT]
> **`news_items` and `press_releases` differ in who publishes the text.**
> - **`news_items`** are articles of journalistic media (tagesschau, Spiegel, Bild, regional papers, ...). They show how the media report on politics.
> - **`press_releases`** are statements of the political actors themselves (federal government, ministries, Bundestag, Bundesrat, parliamentary groups, parties, state governments). They show what the actors want to communicate.
>
> Both are labelled in the same dataset, `text_annotations`; the field `item_dataset` tells which of the two an annotation belongs to. Do not pool the two in an analysis without this distinction, e.g. when counting how often a party is mentioned or with which tone. See [News Items and Press Releases](#news-items-and-press-releases).

**Fields of every record:** `record_id`, `revision`, `dataset`, `schema_version`, `observed_at`, `source_id`, `source_url`, `license`, `jurisdiction`, `backfilled`. All other fields are defined with descriptions in [src/schema.py](src/schema.py); the variables and the prediction targets they serve are described in [project_architecture.md](project_architecture.md).

**Point-in-time correctness.** `observed_at` is the time at which the pipeline observed the item. Filtering `observed_at <= t` gives the state of knowledge at time t, so that models can be tested on past data without information from the future. Records of items that are older than the start of collection (e.g. the poll history) have `backfilled: true`.

**Revisions.** Event datasets store each item once. If a source changes an item (e.g. DAWUM corrects a poll), a new record with the same `record_id` and the next `revision` is written. Change datasets write a record for each observed change. The valid version at time t is the record with the highest revision observed at or before t.

**No full texts.** News articles and press releases are stored as titles, URLs, metadata and derived variables. The lead text that Claude reads is not stored.

**Annotated sample.** Every new political item of a run is stored in `news_items` or `press_releases`. Up to 400 of them are annotated: all press releases, then news items in turns across the outlets, newest first. The other items are stored from the feed data without labels, so that the item counts per outlet stay complete and the annotated sample can be weighted against them.

### News Items and Press Releases

| | `news_items` | `press_releases` |
|---|---|---|
| **Author** | A journalistic outlet (`outlet_id`) | A political actor (`press_source_id`) |
| **Perspective** | Report about politics by a third party | Self-presentation of the actor |
| **Sources** | Public broadcasters, national and regional newspapers, magazines, online outlets, a tabloid | Federal government, ministries, Bundestag, Bundesrat, parliamentary groups, parties, state governments |
| **Fields that describe the author** | `outlet_type`, `owner_group`, `home_state` | `actor_type`, `party` |
| **Read from** | RSS feeds and news sitemaps (`channel`) | RSS feeds |
| **Page metadata** | `section`, `keywords`, `jsonld_type`, `is_agency_copy`, `author_count`, `word_count`, `is_paywalled`, `has_video`, `updated_at` | none |
| **Stored** | Political items only: from a politics section, or with a political term in title, teaser or keywords | Every release |
| **Annotation order** | After the press releases, in turns across the outlets | First |
| **Annotation fields used** | All except `communication_type` (`Not applicable`) and `populism_markers` (empty) | All, including `communication_type` (purpose of the release) and `populism_markers` |
| **Author in the annotation** | The outlet is not labelled as an actor | The issuing actor is labelled as `Initiator`, with the tone of its own presentation |

**Typical uses:**
- **`news_items`:** media attention (share of voice), tone toward parties and politicians, framing, and the events the media report.
- **`press_releases`:** agenda and communication strategy of the actors: topics, attacks on opponents, achievement claims, populist rhetoric.
- **Both together:** whether an actor gets its topics into the media, by comparing the topics of its press releases with the topics of the news items that mention it (planned feature `agenda_alignment`, see [project_architecture.md](project_architecture.md)).

## Data Model

The diagram shows the nine datasets with all their fields, the three reference lists they point to, and the fields that link them. Each field has a short comment; the full descriptions are in [src/schema.py](src/schema.py).

- **`common_fields`** lists the ten fields that every record of every dataset has. They are not repeated in the dataset entities.
- **`party`, `outlet` and `press_source`** are reference lists, not datasets: the party codes are defined in [src/entities.py](src/entities.py), the outlets and press-release sources in [config/sources.toml](config/sources.toml), with the dates `added` and `removed` of their coverage period.
- **Lines:** solid lines are joins on stored fields; the dashed line needs a lookup in the DIP API.
- **Types:** `list` and `map` are JSON arrays and objects; the comment names their content.

```mermaid
erDiagram
    common_fields {
        string record_id "stable id of the item, e.g. dawum:4360"
        int revision "0 for the first version, +1 per source change"
        string dataset "name of the dataset"
        string schema_version "version of the record schema"
        datetime observed_at "UTC time the pipeline saw this version"
        string source_id "id of the API, outlet or press source"
        string source_url "URL of the item or API resource"
        string license "license or terms of the source"
        string jurisdiction "DE or state code, e.g. DE-BY"
        bool backfilled "older than the start of collection"
    }
    party {
        string code PK "party code, e.g. CDU_CSU, SPD, OTHER"
        string name "official party name"
    }
    outlet {
        string id PK "outlet id, e.g. tagesschau"
        string name "display name"
        string outlet_type "e.g. regional_daily, tabloid"
        string owner_group "publisher group, or public"
        string home_state "state of a regional outlet"
        string paywall_model "free, mixed or hard"
        bool fetch_pages "article pages are fetched"
        date added "start of coverage"
        date removed "end of coverage"
    }
    press_source {
        string id PK "press source id, e.g. bmi"
        string name "issuing institution"
        string actor_type "e.g. federal_ministry, party"
        string party FK "party of a party or group"
        string jurisdiction "DE or state code"
        date added "start of coverage"
        date removed "end of coverage"
    }
    polls {
        string poll_id PK "DAWUM poll id"
        string parliament "Bundestag, Landtag or European Parliament"
        string institute "polling institute, e.g. INSA"
        string tasker "client that commissioned the poll"
        string method "survey method, e.g. Online"
        date fieldwork_start "first day of fieldwork"
        date fieldwork_end "last day of fieldwork"
        date published_date "publication date"
        int sample_size "number of respondents"
        map results "vote share in percent by party code"
        float others_share "share of all other parties in percent"
    }
    politicians {
        string politician_id PK "Bundestag id (abgeordnetenwatch id in older records)"
        string name "full name"
        string party FK "party code, NONE without party"
        string sex "female, male or diverse"
        int year_of_birth "year of birth"
        string wikidata_qid "Wikidata id, e.g. Q85783"
        string abgeordnetenwatch_id "abgeordnetenwatch id, links older records"
        list mandates "current mandates: parliament, period, faction, constituency, list"
    }
    roll_call_votes {
        string vote_id PK "id of the vote at the source"
        string parliament_period "e.g. Bundestag 2025 - 2029"
        date vote_date "date of the vote"
        string title "subject of the vote"
        list topics "abgeordnetenwatch topics"
        list committees "committees in charge"
        list printed_papers "Drucksache numbers, e.g. 21/8293"
        bool accepted "motion accepted"
        int yes "number of yes votes"
        int no "number of no votes"
        int abstain "number of abstentions"
        int no_show "members who did not vote"
        map by_faction "yes, no, abstain, no_show per group"
        map cohesion "Rice index per group"
        map defectors "members voting against their group"
    }
    mp_votes {
        string vote_id FK "roll-call vote"
        string politician_id FK "member of parliament"
        date vote_date "date of the vote"
        string faction FK "group at the time, party code or NONE"
        string vote "yes, no, abstain or no_show"
        bool voted_against_faction "voted against the group majority"
    }
    parliamentary_procedures {
        string procedure_id PK "DIP id of the procedure"
        string change "new, status_changed or updated"
        string procedure_type "e.g. Gesetzgebung, Kleine Anfrage"
        int electoral_period "electoral period, e.g. 21"
        string title "title of the procedure"
        list initiators "e.g. Bundesregierung, a parliamentary group"
        list subject_areas "DIP subject areas"
        list descriptors "DIP thesaurus terms"
        bool consent_required "Bundesrat consent required"
        string status "current status (Beratungsstand)"
        string previous_status "status at the previous observation"
        string gesta_id "GESTA id of a bill"
        datetime dip_updated_at "last update in the DIP"
        date latest_document_date "date of the latest document"
    }
    wikipedia_pageviews {
        string entity_id FK "party code or politician_id"
        string entity_type "party or politician"
        string wikipedia_title "title of the German Wikipedia article"
        string wikidata_qid "Wikidata id of the entity"
        map daily_views "views per day since the previous run"
    }
    news_items {
        string outlet_id FK "outlet"
        string outlet_type "type of the outlet"
        string owner_group "publisher group, or public"
        string home_state "state of a regional outlet"
        string channel "rss or news_sitemap"
        string url "URL of the article"
        string canonical_url "canonical URL of the page"
        string title "headline"
        datetime published_at "publication time (UTC)"
        datetime updated_at "last modification (UTC)"
        string section "section, e.g. Inland"
        list feed_categories "categories in the feed"
        list keywords "keywords of the page or sitemap"
        string jsonld_type "schema.org type, e.g. NewsArticle"
        bool is_agency_copy "credited to a news agency"
        int author_count "number of named authors"
        int word_count "word count stated by the page"
        bool is_paywalled "marked as not free"
        bool has_video "page embeds a video"
        string content_basis "title_only, title_teaser or lead_text"
    }
    press_releases {
        string press_source_id FK "press source"
        string actor_type "type of the issuing actor"
        string party FK "party of a party or group"
        string url "URL of the press release"
        string canonical_url "canonical URL of the page"
        string title "title"
        datetime published_at "publication time (UTC)"
        list feed_categories "categories in the feed"
        string content_basis "title_only, title_teaser or lead_text"
    }
    text_annotations {
        string item_dataset "news_items or press_releases"
        string item_id FK "record_id of the item"
        string model "Language model"
        string extraction_hash "hash of prompt, schema and settings"
        string content_basis "text the model saw"
        bool is_political "item is about politics"
        string political_level "municipal, state, federal, EU, international"
        list states_concerned "state codes the item is about"
        string cap_topic "main policy topic (CAP)"
        list cap_topics_secondary "up to two further topics"
        string issue_detail "issue in a few words"
        string article_type "news, opinion, interview, analysis, ..."
        list event_types "political events reported"
        string event_status "announced, ongoing or concluded"
        bool government_involved "a government acts or is addressed"
        list mentioned_parties FK "party codes"
        map party_roles "initiator, target or commentator per party"
        map party_tone "tone per party"
        list quoted_parties "parties whose representatives are quoted"
        list mentioned_politicians FK "politician ids"
        map politician_tone "tone per politician"
        int unresolved_person_count "named persons not in the registry"
        string overall_tone "positive, neutral, negative or mixed"
        string government_tone "tone toward the federal government"
        string frame "dominant news frame"
        list conflict_pairs "pairs of parties in dispute"
        bool reports_poll "poll results reported"
        string poll_institute "institute of a reported poll"
        list upcoming_events "event type and date of future events"
        string communication_type "purpose of a press release"
        list populism_markers "anti-elite, people-centric, exclusionary"
    }

    party |o--o{ politicians : "party"
    party |o--o{ mp_votes : "faction"
    party }o--o{ polls : "results keys"
    party |o--o{ wikipedia_pageviews : "entity_id"
    party |o--o{ press_source : "party"
    party |o--o{ press_releases : "party"
    party }o--o{ text_annotations : "mentioned_parties"
    outlet ||--o{ news_items : "outlet_id"
    press_source ||--o{ press_releases : "press_source_id"
    roll_call_votes ||--|{ mp_votes : "vote_id"
    politicians |o--o{ mp_votes : "politician_id"
    politicians |o--o{ wikipedia_pageviews : "entity_id"
    politicians }o--o{ text_annotations : "mentioned_politicians"
    news_items |o--o{ text_annotations : "item_id"
    press_releases |o--o{ text_annotations : "item_id"
    roll_call_votes }o..o{ parliamentary_procedures : "printed_papers via DIP"
```

**Reading the joins:**
- `politicians`, `parliamentary_procedures` and revised items have several records per key; for a point in time t, use the record with the highest revision observed at or before t.
- `politicians` holds the current members of the Bundestag. Members of the previous Bundestag who left have votes in `mp_votes` but no entry in `politicians`; the members of the state parliaments are no longer covered (records until 2026-11-17 contain them).
- `politician_id` is the eight-digit Bundestag id (new records of `politicians` and of `mp_votes`, the latter matched by name). Records written before the switch carry abgeordnetenwatch ids in `politicians.politician_id`, `mp_votes.politician_id`, `text_annotations.mentioned_politicians` and `politician_tone`, and `wikipedia_pageviews.entity_id`; `politicians.abgeordnetenwatch_id` links the two. The data in `data/` is not rewritten.
- Members without a Wikidata id get no Wikipedia pageviews. When a new electoral period starts, `WIKIDATA_TERMS` (`bundestag_members.py`) and `PERIOD_LABELS` (`bundestag_votes.py`) must be extended.
- An item has one annotation per `extraction_hash`, and none if it was stored without labels.
- `mentioned_politicians` holds only names that resolved to the registry; the others are counted in `unresolved_person_count`.
- The DIP API finds the procedure of a printed paper with the filter `f.dokumentnummer`.

## Example Records

One record per dataset, taken from the data the pipeline collected. Most examples are linked:
- **News and annotation:** the Bild article on the Berlin coalition talks (`news_items`) has its labels in `text_annotations` (`item_id`).
- **Politician:** the labels name politician `79412`, Alexander Dobrindt; 79412 is his abgeordnetenwatch id, which the records written before the switch to the Bundestag master data use as `politician_id`. In `politicians` he has the Bundestag id `11003516` and the field `abgeordnetenwatch_id` `79412`. He appears in `politicians`, in `wikipedia_pageviews` (`entity_id`) and in `mp_votes` (`politician_id`).
- **Vote:** his vote belongs to roll-call vote `6731` in `roll_call_votes` (`vote_id`).

The values are unchanged from the data files, where each record is one line; here they are formatted for reading. Only `daily_views` of the pageviews example is shortened.

<details>
<summary><code>polls</code>: an Allensbach poll for the Bundestag</summary>

```json
{
  "record_id": "dawum:4360",
  "revision": 0,
  "dataset": "polls",
  "schema_version": "1.0",
  "observed_at": "2026-10-23T04:52:19Z",
  "source_id": "dawum",
  "source_url": "https://api.dawum.de/",
  "license": "ODbL-1.0",
  "jurisdiction": "DE",
  "backfilled": false,
  "poll_id": "4360",
  "parliament": "Bundestag",
  "institute": "Allensbach",
  "tasker": "Frankfurter Allgemeine Zeitung",
  "method": "Face to face",
  "fieldwork_start": "2026-10-02",
  "fieldwork_end": "2026-10-16",
  "published_date": "2026-10-22",
  "sample_size": 1048,
  "results": {
    "AFD": 27.0,
    "CDU_CSU": 23.0,
    "SPD": 14.0,
    "GRUENE": 14.0,
    "LINKE": 11.0,
    "FDP": 4.0
  },
  "others_share": 7.0
}
```

</details>

<details>
<summary><code>politicians</code>: Alexander Dobrindt (CSU), member of the Bundestag</summary>

```json
{
  "record_id": "bt-politician:11003516",
  "revision": 0,
  "dataset": "politicians",
  "schema_version": "1.2",
  "observed_at": "2026-12-08T01:20:00Z",
  "source_id": "bundestag",
  "source_url": "https://www.bundestag.de/resource/blob/472878/MdB-Stammdaten.zip",
  "license": "Deutscher Bundestag; official work (§ 5 UrhG)",
  "jurisdiction": "DE",
  "backfilled": false,
  "politician_id": "11003516",
  "name": "Alexander Dobrindt",
  "party": "CSU",
  "sex": "male",
  "year_of_birth": 1970,
  "wikidata_qid": "Q85783",
  "abgeordnetenwatch_id": "79412",
  "mandates": [
    {
      "parliament": "Bundestag",
      "period": "Bundestag 2025 - 2029",
      "faction": "CDU_CSU",
      "constituency": "225 - Weilheim",
      "electoral_list": "Landesliste Bayern",
      "start_date": null,
      "end_date": null,
      "mandate_won": "constituency"
    }
  ]
}
```

</details>

<details>
<summary><code>roll_call_votes</code>: the Bundestag vote on the extension of the UNMISS mission in South Sudan</summary>

```json
{
  "record_id": "aw-poll:6731",
  "revision": 0,
  "dataset": "roll_call_votes",
  "schema_version": "1.0",
  "observed_at": "2026-10-19T18:46:46Z",
  "source_id": "abgeordnetenwatch",
  "source_url": "https://www.abgeordnetenwatch.de/api/v2/polls/6731",
  "license": "CC0-1.0",
  "jurisdiction": "DE",
  "backfilled": false,
  "vote_id": "6731",
  "parliament_period": "Bundestag 2025 - 2029",
  "vote_date": "2026-10-15",
  "title": "Verlängerung des Bundeswehreinsatzes im Südsudan (UNMISS)",
  "topics": [
    "Außenpolitik und internationale Beziehungen",
    "Verteidigung"
  ],
  "committees": [
    "Auswärtiger Ausschuss",
    "Haushaltsausschuss"
  ],
  "printed_papers": [
    "21/8293",
    "21/8613",
    "21/8615"
  ],
  "accepted": true,
  "yes": 496,
  "no": 73,
  "abstain": 4,
  "no_show": 57,
  "by_faction": {
    "AFD": {
      "yes": 109,
      "no": 21,
      "abstain": 4,
      "no_show": 16
    },
    "CDU_CSU": {
      "yes": 196,
      "no": 0,
      "abstain": 0,
      "no_show": 12
    },
    "GRUENE": {
      "yes": 81,
      "no": 0,
      "abstain": 0,
      "no_show": 4
    },
    "LINKE": {
      "yes": 0,
      "no": 52,
      "abstain": 0,
      "no_show": 12
    },
    "NONE": {
      "yes": 3,
      "no": 0,
      "abstain": 0,
      "no_show": 0
    },
    "SPD": {
      "yes": 107,
      "no": 0,
      "abstain": 0,
      "no_show": 13
    }
  },
  "cohesion": {
    "AFD": 0.6769,
    "CDU_CSU": 1.0,
    "GRUENE": 1.0,
    "LINKE": 1.0,
    "SPD": 1.0
  },
  "defectors": {
    "AFD": 21,
    "CDU_CSU": 0,
    "GRUENE": 0,
    "LINKE": 0,
    "SPD": 0
  }
}
```

</details>

<details>
<summary><code>mp_votes</code>: Alexander Dobrindt's vote in that roll-call vote</summary>

```json
{
  "record_id": "aw-vote:6731:79412",
  "revision": 0,
  "dataset": "mp_votes",
  "schema_version": "1.0",
  "observed_at": "2026-10-19T18:46:46Z",
  "source_id": "abgeordnetenwatch",
  "source_url": "https://www.abgeordnetenwatch.de/api/v2/votes/683166",
  "license": "CC0-1.0",
  "jurisdiction": "DE",
  "backfilled": false,
  "vote_id": "6731",
  "vote_date": "2026-10-15",
  "politician_id": "79412",
  "faction": "CDU_CSU",
  "vote": "yes",
  "voted_against_faction": false
}
```

</details>

<details>
<summary><code>parliamentary_procedures</code>: a status change of the bill amending the tobacco tax act</summary>

```json
{
  "record_id": "dip-vorgang:338367",
  "revision": 1,
  "dataset": "parliamentary_procedures",
  "schema_version": "1.0",
  "observed_at": "2026-10-23T04:52:16Z",
  "source_id": "dip",
  "source_url": "https://search.dip.bundestag.de/api/v1/vorgang/338367",
  "license": "DIP-Nutzungsbedingungen",
  "jurisdiction": "DE",
  "backfilled": false,
  "procedure_id": "338367",
  "change": "status_changed",
  "procedure_type": "Gesetzgebung",
  "electoral_period": 21,
  "title": "Gesetz zur Änderung des Tabaksteuergesetzes",
  "initiators": [
    "Bundesregierung"
  ],
  "subject_areas": [
    "Gesundheit",
    "Öffentliche Finanzen, Steuern und Abgaben"
  ],
  "descriptors": [
    "E-Zigarette",
    "Gesundheitsschutz",
    "Jugendschutz",
    "Steuererhöhung",
    "Tabaksteuer",
    "Tabaksteuergesetz",
    "Tabaksteuerverordnung",
    "Tabakwaren"
  ],
  "consent_required": false,
  "status": "Verkündet",
  "previous_status": "Bundesrat hat Vermittlungsausschuss nicht angerufen",
  "gesta_id": "D051",
  "dip_updated_at": "2026-10-21T10:41:06Z",
  "latest_document_date": "2026-10-16"
}
```

</details>

<details>
<summary><code>wikipedia_pageviews</code>: the article on Alexander Dobrindt, first run (daily_views shortened to the last 5 of 365 days)</summary>

```json
{
  "record_id": "pageviews:79412:2025-10-19:2026-10-18",
  "revision": 0,
  "dataset": "wikipedia_pageviews",
  "schema_version": "1.0",
  "observed_at": "2026-10-19T19:16:18Z",
  "source_id": "wikimedia_pageviews",
  "source_url": "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/de.wikipedia.org/all-access/user/Alexander_Dobrindt/daily/20251019/20261018",
  "license": "CC0-1.0",
  "jurisdiction": "DE",
  "backfilled": true,
  "entity_id": "79412",
  "entity_type": "politician",
  "wikipedia_title": "Alexander Dobrindt",
  "wikidata_qid": "Q85783",
  "daily_views": {
    "2026-10-14": 339,
    "2026-10-15": 301,
    "2026-10-16": 244,
    "2026-10-17": 221,
    "2026-10-18": 242
  }
}
```

</details>

<details>
<summary><code>news_items</code>: a Bild article on the Berlin coalition talks</summary>

```json
{
  "record_id": "news:86883a11854a9995",
  "revision": 0,
  "dataset": "news_items",
  "schema_version": "1.0",
  "observed_at": "2026-10-20T04:44:46Z",
  "source_id": "bild",
  "source_url": "https://www.bild.de/politik/inland/dobrindt-nach-berlin-sondierungen-rot-gruen-rot-hat-rein-gar-nichts-verstanden-6ad64519199dc15f1abd9a99",
  "license": "Publisher rights; metadata only",
  "jurisdiction": "DE",
  "backfilled": false,
  "outlet_id": "bild",
  "outlet_type": "tabloid",
  "owner_group": "Axel Springer",
  "home_state": null,
  "channel": "rss",
  "url": "https://www.bild.de/politik/inland/dobrindt-nach-berlin-sondierungen-rot-gruen-rot-hat-rein-gar-nichts-verstanden-6ad64519199dc15f1abd9a99",
  "canonical_url": "https://www.bild.de/politik/inland/dobrindt-nach-berlin-sondierungen-rot-gruen-rot-hat-rein-gar-nichts-verstanden-6ad64519199dc15f1abd9a99",
  "title": "Dobrindt nach Berlin-Sondierungen - Rot-Grün-Rot „hat rein gar nichts verstanden“!",
  "published_at": "2026-10-20T02:53:47Z",
  "updated_at": "2026-10-20T02:53:47Z",
  "section": "Inland",
  "feed_categories": [
    "Inland",
    "Berlin",
    "Antisemitismus",
    "Berlin-Wahl",
    "die Linke",
    "Dobrindt Alexander",
    "Die Linke Berlin"
  ],
  "keywords": [
    "Die Linke Berlin",
    "Berlin",
    "die Linke",
    "Antisemitismus",
    "Berlin-Wahl",
    "Dobrindt Alexander"
  ],
  "jsonld_type": "NewsArticle",
  "is_agency_copy": false,
  "author_count": 1,
  "word_count": null,
  "is_paywalled": false,
  "has_video": false,
  "content_basis": "lead_text"
}
```

</details>

<details>
<summary><code>press_releases</code>: a press release of the Linke parliamentary group</summary>

```json
{
  "record_id": "press:3876c647b5212498",
  "revision": 0,
  "dataset": "press_releases",
  "schema_version": "1.0",
  "observed_at": "2026-10-20T04:45:48Z",
  "source_id": "linke_fraktion",
  "source_url": "https://www.dielinkebt.de/presse/pressemitteilungen/detail/aeusserst-zweifelhaftes-demokratieverstaendnis/",
  "license": "Publisher rights; metadata only",
  "jurisdiction": "DE",
  "backfilled": false,
  "press_source_id": "linke_fraktion",
  "actor_type": "parliamentary_group",
  "party": "LINKE",
  "url": "https://www.dielinkebt.de/presse/pressemitteilungen/detail/aeusserst-zweifelhaftes-demokratieverstaendnis/",
  "canonical_url": "https://www.dielinkebt.de/presse/pressemitteilungen/detail/aeusserst-zweifelhaftes-demokratieverstaendnis/",
  "title": "Äußerst zweifelhaftes Demokratieverständnis",
  "published_at": "2026-10-18T10:54:30Z",
  "feed_categories": [
    "Pressemitteilung",
    "21. Legislatur",
    "Verkehr, Bau und Stadtentwicklung"
  ],
  "content_basis": "lead_text"
}
```

</details>

<details>
<summary><code>text_annotations</code>: the labels of the Bild article above</summary>

```json
{
  "record_id": "annotation:news:86883a11854a9995:c34252824e086aab",
  "revision": 0,
  "dataset": "text_annotations",
  "schema_version": "1.0",
  "observed_at": "2026-10-20T04:44:58Z",
  "source_id": "bild",
  "source_url": "https://www.bild.de/politik/inland/dobrindt-nach-berlin-sondierungen-rot-gruen-rot-hat-rein-gar-nichts-verstanden-6ad64519199dc15f1abd9a99",
  "license": "Derived data (ODbL-1.0)",
  "jurisdiction": "DE",
  "backfilled": false,
  "item_dataset": "news_items",
  "item_id": "news:86883a11854a9995",
  "model": "gemini-2.5-flash",
  "extraction_hash": "c34252824e086aab",
  "content_basis": "lead_text",
  "is_political": true,
  "political_level": "State",
  "states_concerned": [
    "DE-BE"
  ],
  "cap_topic": "Government operations",
  "cap_topics_secondary": [
    "Immigration",
    "Law and crime"
  ],
  "issue_detail": "Berlin coalition talks",
  "article_type": "News",
  "event_types": [
    "Coalition formation",
    "Intra-party conflict"
  ],
  "event_status": "Ongoing",
  "government_involved": true,
  "mentioned_parties": [
    "CSU",
    "GRUENE",
    "SPD",
    "LINKE"
  ],
  "party_roles": {
    "CSU": "Commentator",
    "GRUENE": "Target",
    "SPD": "Target",
    "LINKE": "Target"
  },
  "party_tone": {
    "CSU": "Neutral",
    "GRUENE": "Negative",
    "SPD": "Negative",
    "LINKE": "Negative"
  },
  "quoted_parties": [
    "CSU"
  ],
  "mentioned_politicians": [
    "79412"
  ],
  "politician_tone": {
    "79412": "Neutral"
  },
  "unresolved_person_count": 1,
  "overall_tone": "Negative",
  "government_tone": "Not applicable",
  "frame": "Conflict",
  "conflict_pairs": [
    [
      "CSU",
      "GRUENE"
    ],
    [
      "CSU",
      "SPD"
    ],
    [
      "CSU",
      "LINKE"
    ]
  ],
  "reports_poll": false,
  "poll_institute": null,
  "upcoming_events": [],
  "communication_type": "Not applicable",
  "populism_markers": []
}
```

</details>

## Sources and Fetch Rules

- **APIs:** DAWUM (polls), Bundestag DIP API (procedures; API key), Wikimedia Pageviews API, MediaWiki and Wikidata APIs (article titles), and the Wikidata SPARQL service (query.wikidata.org; one query per run of `politicians` for the Wikidata ids of members that have none). These documented APIs are used under their API terms.
- **Master data of the Bundestag:** the registry and `politicians` come from the master data (MdB-Stammdaten, XML in a ZIP archive) linked from https://www.bundestag.de/services/opendata. The records name the Deutscher Bundestag as source; the license is "Deutscher Bundestag; official work (§ 5 UrhG)". The abgeordnetenwatch API is no longer queried: it refuses automated requests since 2026-11-24. The roll-call votes until 2026-11-13 and the politicians until 2026-11-17 stay in the data with `source_id` abgeordnetenwatch.
- **Roll-call lists of the Bundestag:** from 2026-11-14 the roll-call votes come from the XLSX lists that the Deutscher Bundestag publishes for each vote on www.bundestag.de, requested under its robots.txt. The results with the names of the members are also part of the plenary minutes, which are official works without copyright protection (§ 5 UrhG); the records name the Deutscher Bundestag as their source.
- **Websites:** the news outlets and press-release sources in [config/sources.toml](config/sources.toml), read through RSS/Atom feeds, news sitemaps and, where permitted, the article pages.
- **robots.txt:** every website request is checked against the robots.txt of its host for the user agent `GermanPoliticsDataset`, with the longest-match rule of RFC 9309. A crawl delay is honored; a host that requires more than 120 seconds is not fetched. A host whose robots.txt cannot be fetched is not requested again in the same run.
- **Bot protection:** a source that answers with HTTP 401/403, a challenge page or a CAPTCHA is set to `blocked` and is not fetched again until it is reset by hand. This applies, for example, to the roll-call lists of the Bundestag: their collectors then have the status `blocked` in the run log. The pipeline does not use a headless browser.
- **Text and data mining reservations:** a source whose host or pages declare a machine-readable reservation (TDMRep header, `/.well-known/tdmrep.json` or meta tag) is set to `tdm_reserved` and is not used. For outlets whose robots.txt states a reservation under § 44b UrhG in plain text, article pages are not fetched (`fetch_pages = false`); their feed items are used with title and teaser only.
- **Pacing:** at most one request per second per host; retries for server errors and rate limits.
- **Broken sources:** a source whose feeds fail on 7 consecutive runs is `broken` and is retried weekly.
- **Source review:** on the first day of every month, `source_review.yml` checks the list and proposes removals, fixes and additions as a pull request (see [Workflows](#workflows)).

## Pipeline

```mermaid
sequenceDiagram
    participant Action as GitHub Actions
    participant Run as main.py / pipeline.py
    participant BT as www.bundestag.de
    participant DIP as Bundestag DIP
    participant DAWUM as DAWUM
    participant Wiki as Wikimedia / Wikidata
    participant Web as Feeds and pages
    participant Claude as Claude API
    participant Store as storage.py / state.py

    Action->>Run: Pipeline run (Tuesdays and Fridays, 02:07 Europe/Berlin)
    Run->>BT: Master data of the members of the Bundestag (politician registry, once a week)
    Run->>Wiki: Wikidata ids of members without one (one SPARQL query)
    Run->>Web: Feeds and news sitemaps of all due sources
    loop Up to 400 new items (press releases first), in turns across the sources
        Run->>Web: Article page (metadata, lead text), where permitted
        Run->>Claude: One message batch with 10 items per request
        Claude-->>Run: Labels per item
        Run->>Store: Items and annotations (every 100 items)
    end
    Run->>Store: Further new items without labels
    Run->>BT: New roll-call votes and the XLSX lists of the individual votes
    Run->>DIP: Procedures updated since the previous run
    Run->>DAWUM: Poll database, if it changed
    Run->>Wiki: Daily views since the last stored day (once a week)
    Action->>Action: Update the README overview, commit data/
```

The feeds run right after the politician registry, because news items leave the feeds after a few days; the data of the later collectors can also be fetched by a later run. `politicians` and `wikipedia_pageviews` run once a week, six days or more after their last complete run; pageviews are fetched for all days since the last stored day, so no day is lost.

**Run deadline.** The collectors start no new work 25 minutes after the start of the run (`RUN_DEADLINE_MINUTES`), so that the workflow commits the data before its timeout of 130 minutes. The time spent waiting for the message batch of the annotation (at most 60 minutes, and 10 to cancel it) is added to the deadline, and the labels of prepared items may be requested for 10 more minutes. A collector that stops at the deadline has the status `partial` and continues in the next run; a collector that has not started by then is skipped. Items of the feeds that are not annotated by the deadline are stored without labels.

Each collector runs in isolation: a failure is logged in `data/state/collectors.json` and the run log, the other collectors continue, and the data already written is kept. The run then ends with exit code 1, so that the workflow fails visibly.

## Data Files

| Path | Content |
|---|---|
| `data/<dataset>/year=YYYY/month=MM/<dataset>_YYYY-MM-DD.json` | Records of a dataset observed on one UTC day |
| `data/state/seen/<dataset>.json` | Items already written, with content hash and revision |
| `data/state/collectors.json` | First run, last run, failures and cursor per collector |
| `data/state/sources.json` | Health status of the news and press-release sources and of the APIs and websites read directly (`bundestag`, and `abgeordnetenwatch` until 2026-11-24) |
| `data/state/politicians.json` | Politician registry (current members of the Bundestag, keyed by Bundestag id) used to resolve names in the annotations and the member votes |
| `data/state/run_log.jsonl` | One line per run with the outcome and counters of each collector |
| `data/LICENSE.md` | License and attribution of the data |

Each data file is a JSON list with one record per line. The folder names `year=` and `month=` let DuckDB, Polars and pyarrow read a dataset as one table:

```python
import duckdb
polls = duckdb.sql("select * from read_json('data/polls/**/*.json', hive_partitioning=true)").df()
```

## Workflows

| Workflow | Schedule | Purpose |
|---|---|---|
| `pipeline.yml` | Tuesdays and Fridays, 02:07 Europe/Berlin | Runs the due collectors (timeout 130 minutes), updates the overview and commits `data/` and `README.md` |
| `notify.yml` | After each `normal` or `backfill` run of `pipeline.yml` | Posts a summary of the run (status and records per collector, annotated items, Claude tokens and estimated cost) as a commit comment that mentions the repository owner |
| `source_review.yml` | First day of every month, 07:17 Europe/Berlin | Checks the sources and proposes changes of `config/sources.toml` as a pull request |
| `ci.yml` | Pull requests, pushes to `main` | Lint, tests and commit message checks |

**Notification email.** GitHub sends an email for the mention in the comment of `notify.yml` if email notifications for participating and @mentions are enabled (the default, under **Settings > Notifications** of the GitHub account). The summary is built by `scripts/run_summary.py` from the last line of `data/state/run_log.jsonl`; the cost estimate uses the list prices in that script. `notify.yml` runs only once it is on the default branch.

**Source review.** `source_review.yml` (code in [src/source_review.py](src/source_review.py)) proposes changes of `config/sources.toml` as a pull request from the branch `source-review`; they take effect when the pull request is merged. The description lists every change with its reason.
- **Removals:** sources that are `blocked` or `tdm_reserved`, that are `broken` and still fail, that have no working feed left, whose robots.txt requires a crawl delay above 120 seconds, or that yielded no political item in 90 days. A removed source keeps its entry with `removed` and `removed_reason`, so that its coverage period stays known. To keep a source with low yield, set `keep = true` in its entry.
- **Fixes:** feeds that return HTTP 404 or 410, are disallowed by robots.txt or whose newest item is older than 180 days are removed; feeds that moved permanently get their new URL. Page fetching is turned off where robots.txt states a TDM reservation in natural language or requires a crawl delay above 10 seconds.
- **Additions:** Claude with web search looks for the official press-release feeds of the federal government and its ministries, of Bundestag groups and parties with seats that have no press source and of state governments without one, and for regional dailies in states without one. The feeds of a candidate are the proposed ones and those linked on its homepage; an HTML page among them, such as the overview page of the feeds of a ministry, is read for further feed links, and the proposed feeds are checked also when the homepage fails. Each candidate is checked with the fetch rules of the pipeline: readable robots.txt, no TDM reservation, no bot protection, and recent items (a press release in the last 60 days, or five political articles in the last 7 days). At most five sources are added per review, with `added` set to the review date.
- **Duplicates:** a candidate whose homepage redirects to a listed host, or whose feeds are all listed already (for example a ministry under its former name), is not added. The search prompt for the federal government lists the federal institutions that are in the list.
- **Exclusions:** rejected candidates are added to the `[[excluded]]` entries with their attributes, so that the search does not propose them again. Blocked, TDM-reserved and duplicate candidates stay excluded until the entry is changed by hand. Every review checks the candidates without a usable feed, without recent items or with a crawl delay above 120 seconds again, without a search request, and adds them when they pass.

Hosts that blocked automated requests or reserved TDM are not requested again. The review sends about four Claude requests with web search per month, which cost an estimated 1 to 2 US dollars (up to eight web searches of 0.01 US dollars per request, and the tokens). A pull request opened with the `GITHUB_TOKEN` starts no workflows, so the review starts `ci.yml` on its branch. The next review rebuilds the branch, so merge or close the pull request before the first day of the next month. A manual run can turn the search off.

**Manual runs.** The workflows can be started by hand: open the **Actions** tab, select **German Politics Pipeline** (or **Source Review**, **CI**), click **Run workflow**, and choose the branch and the inputs. The button appears once the workflow file is on the default branch. The modes of `pipeline.yml`:
- `normal`: same as the scheduled run; commits the data.
- `backfill`: imports the history of all collectors except the feeds, without the per-run caps and the weekly interval, and commits it (timeout 90 minutes, deadline 85 minutes). Run it once before the first `normal` run (see [Setup](#setup)).
- `shadow`: runs on a copy of the state in a temporary folder and uploads the output as an artifact; nothing is committed. Uses the same API keys and quotas.
- `dry-run`: runs the collectors without writing any data; the feeds collector reads the feeds and sitemaps only (no article pages, no Claude calls). The workflow log lists the new items per source and the counts.

The input `collectors` restricts a manual run to a comma-separated list of collectors, e.g. `feeds`; selected collectors run even if they are not due. For a first test, start with `dry-run` and `collectors` set to `feeds` (checks access to the sources and the number of new items per source), then `backfill`, then `shadow` (checks the API keys and a regular run without committing), then `normal`.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Key of the Claude API (required for news and press releases) |
| `DIP_API_KEY` | none | Bundestag DIP API key (required for the procedures) |
| `CLAUDE_MODEL` | `claude-sonnet-5-6` | Model for the annotation and the search of the source review; stored in every annotation record |
| `MAX_CLAUDE_CALLS_PER_RUN` | 50 | Claude requests per run, including the answers of the message batch and retries |
| `MAX_ANNOTATIONS_PER_RUN` | 400 | News articles and press releases annotated per run; further new items are stored without labels |
| `CLAUDE_BATCH_WAIT_MINUTES` | 60 | Minutes to wait for the answers of the Message Batches API; the open requests are then canceled and sent as normal requests |
| `CLAUDE_CONCURRENCY` | 4 | Normal Claude requests sent at the same time |
| `NEWS_LOOKBACK_HOURS` | 96 | Age limit of new feed and sitemap items |
| `NEWS_FETCH_PAGES` | on | Fetch article pages for metadata and lead text |
| `RUN_DEADLINE_MINUTES` | 25 | Minutes after the start after which the collectors start no new work (85 in `backfill` runs) |
| `COLLECTORS` | all due | Comma-separated list of collectors to run; listed collectors run even if they are not due |

Fixed thresholds, such as the source status rules, are constants in the modules that use them.

## Running Locally

```bash
uv sync
uv run python src/main.py --dry-run --collectors feeds          # read the feeds only
uv run python src/main.py --backfill                             # import the history (no feeds)
uv run python src/main.py --collectors polls,wikipedia_pageviews # selected collectors
uv run python src/main.py --max-annotations 20                   # a short full run
uv run python src/generate_dataset_overview.py                   # README overview
uv run python src/source_review.py --report review.md --no-search # source review; changes config/sources.toml
```

Secrets are read from a `.env` file in the repository root (`ANTHROPIC_API_KEY=...`, `DIP_API_KEY=...`); the file is listed in `.gitignore`. Local runs write to `~/Downloads/german_politics_dataset/` unless `--output-dir` is given; in GitHub Actions they write to `data/`. The collectors, in the order of a run, are `politicians`, `feeds`, `bundestag_votes`, `parliamentary_procedures`, `polls` and `wikipedia_pageviews`. The pipeline removes the entries of retired collectors (`RETIRED_COLLECTORS`, currently `roll_call_votes`) from `data/state/collectors.json` at the start of a run.

## Continuous Integration

The `CI` workflow runs on every pull request and on pushes to `main`:

| Job | Checks |
|---|---|
| `Lint` | `uv.lock` matches `pyproject.toml`; `ruff check`; `actionlint` (including `shellcheck`) on the workflow files |
| `Tests` | The tests in `tests/` on Python 3.11 and 3.14. They run offline, with a fake web and a fake Claude client, and check that every module imports with the locked dependencies. |
| `Conventional Commits` | Every commit of a pull request follows the Conventional Commits format (pull requests only) |
| `CI passed` | Succeeds only if all jobs above succeeded or were skipped; use it as the required status check of `main` |

Dependencies are managed with [uv](https://docs.astral.sh/uv/): `pyproject.toml` declares them, `uv.lock` pins them, and Dependabot proposes weekly updates. Run the checks locally before pushing:

```bash
uv lock --check
uv run ruff check .
uv run pytest
```

## Setup

1. Add the repository secrets `ANTHROPIC_API_KEY` and `DIP_API_KEY` under **Settings > Secrets and variables > Actions**. The current public DIP key is listed on the [DIP help page](https://dip.bundestag.de/%C3%BCber-dip/hilfe/api); it is replaced from time to time.
2. Under **Settings > Actions > General > Workflow permissions**, choose read and write permissions, so that the workflows can push, and allow GitHub Actions to create and approve pull requests, so that the source review can open its pull request.
3. Start `pipeline.yml` once by hand in the mode `backfill` before the first scheduled run. It imports the history: all polls since 2017, the pageviews of the party articles since July 2015 and of the members of parliament for one year, and all procedures of the current electoral period. It takes about 40 minutes. The regular runs then fetch only the changes; without the backfill, they import the history over several runs within the run deadline. The roll-call votes until 2026-11-13 were imported from abgeordnetenwatch, which no longer answers automated requests; `bundestag_votes` reads the votes from 2026-11-14 on.

## License
- **Data** (`data/`): Open Database License (ODbL) 1.0, individual contents under the Database Contents License (DbCL) 1.0, see [data/LICENSE.md](data/LICENSE.md). The poll data comes from [DAWUM](https://dawum.de/) under the ODbL. Titles and URLs of news articles and press releases remain subject to the rights of their publishers.
