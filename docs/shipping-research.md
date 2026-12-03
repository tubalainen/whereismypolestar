# Shipping research: Busan-built Polestars to Sweden and Norway

Researched 2026-11-30 for issue #1. This is the factual basis for the estimate model (#2),
AIS collection (#5) and ship matching (#6).

**Labels used below**

- **Confirmed**: stated on a page that was read.
- **Snippet**: seen only in a search result summary; the page itself could not be opened.
- **Assumed**: our own inference. Every assumed number is a default to tune with real data.
- **Weak**: user forum or commercial blog.

**Bottom line.** No public source names the carrier, the loading port or the ships for
Busan-built Polestar 4s going to Europe. What is well supported: Polestar's Asian output to
Europe is carried by Wallenius Wilhelmsen and Höegh Autoliners, and every Polestar for Europe
is landed and processed in Zeebrugge. Everything Korea-specific about the sea leg is
inferred, so the app must identify ships dynamically from AIS data, not from a fixed list.

## 1. Which models come from Korea

| Fact | Status | Source |
|---|---|---|
| Polestar 4 SUV is built only in Busan (Renault Korea plant); production started Q2 2026, first customer deliveries planned for Q4 2026 | Confirmed | [just-auto, 2 Sep 2026](https://www.just-auto.com/news/polestar-adds-polestar-4-suv-to-line-up/) |
| Polestar 4 (coupé) is built in Busan since H2 2025 and also in Hangzhou Bay, China | Snippet | [just-auto](https://www.just-auto.com/?p=197334) |
| Busan output went to North America first (exports from Dec 2025, about 3,300 cars by Jun 2026) | Confirmed | [news-wa](https://www.news-wa.com/amp/automobiles/new-car/2026/04/23/20260423500005), [KNN](https://news.knn.co.kr/news/article/188448) |
| Busan recast as an export hub for Europe and Latin America; the North America plan was dropped | Confirmed | [Korea JoongAng Daily, 12 Oct 2026](https://www.koreajoongangdaily.com/business/renault-recasts-busan-plant-as-export-hub-for-europe-latin-america-as-us-route-closes/12914324) |
| First 5,000 Polestar 4 SUVs built in Korea for Europe | Confirmed | [ev.com, 21 Oct 2026](https://ev.com/news/polestar-builds-first-5000-polestar-4-suvs-in-south-korea-for-europe) |

**For the app:** model list = Polestar 4 SUV (always Korea) and Polestar 4 coupé (Korea or
China; the user may not know which, so mark the estimate as less certain). Other models
(Polestar 2, 3, 5) are out of scope.

## 2. Sea leg: Korea to Europe

### Carrier

| Fact | Status | Source |
|---|---|---|
| Wallenius Wilhelmsen and Höegh Autoliners carry finished Polestars from China to the Zeebrugge processing centre (2024) | Confirmed | [Automotive Logistics](https://www.automotivelogistics.media/sustainability/polestar-adopts-biofuels-to-cut-emissions-from-ocean-shipments/210526) |
| First Polestar 2s reached Zeebrugge on the Wallenius Wilhelmsen ship TORRENS (Jun 2020) | Confirmed | [Automotive Logistics](https://www.automotivelogistics.media/ev-and-battery/first-polestar-2-vehicles-delivered-through-zeebrugge/204581) |
| EUKOR is 80% owned by Wallenius Wilhelmsen, 20% by Hyundai/Kia | Snippet | [EUKOR](https://www.eukor.com/who-we-are) |
| Renault Korea has no in-house carrier; Hyundai Glovis serves Hyundai/Kia | Snippet | [NewDaily](https://biz.newdaily.co.kr/site/data/html/2026/08/03/2026080300149.html) |
| Carrier for Busan-built Polestar 4 to Europe | **Not found** | |

**Assumed:** Wallenius Wilhelmsen (or its EUKOR arm) or Höegh, given Polestar's existing
contracts. Hyundai Glovis is possible but less likely.

### Loading port

| Fact | Status | Source |
|---|---|---|
| Renault Korea loads its ro-ro car exports at Masan port (Gapo / Pier 4), e.g. 847 cars on 31 Jul 2026 | Snippet (two outlets agree) | [CEO Score Daily](https://ceoscoredaily.com/page/view/2026080314324614659), [NewDaily](https://biz.newdaily.co.kr/site/data/html/2026/08/03/2026080300149.html) |
| First QM6s for Europe were loaded at Masan Gapo New Port (2017) | Confirmed | [Newspim](https://newspim.com/news/view/20170327000243) |
| Carriers on Korea–Europe also load at Pyeongtaek and Ulsan; Busan calls occasional | Weak | [shglobalauto blog](https://shglobalauto.com/blog/korean-used-car-vessel-schedule) |

**Assumed:** Masan is the most likely loading port. Ship matching (#6) should watch port calls
at Masan, Busan, Pyeongtaek and Ulsan.

AIS port areas for matching (approximate centres; a radius of about 10 km is enough):

| Port | Lat | Lon |
|---|---|---|
| Masan (Gapo) | 35.17 | 128.57 |
| Busan (North + New Port) | 35.08 | 128.85 |
| Pyeongtaek-Dangjin | 36.97 | 126.83 |
| Ulsan | 35.50 | 129.38 |
| Zeebrugge | 51.33 | 3.20 |
| Gothenburg (Arendal / Älvsborg) | 57.69 | 11.84 |
| Drammen | 59.74 | 10.22 |

### Discharge port and routing

| Fact | Status | Source |
|---|---|---|
| All Polestar imports to Europe go through Zeebrugge (Port of Antwerp-Bruges) | Confirmed (2024) | [Automotive Logistics](https://www.automotivelogistics.media/sustainability/polestar-adopts-biofuels-to-cut-emissions-from-ocean-shipments/210526) |
| Wallenius Wilhelmsen's Asia–Europe ro-ro service calls Pyeongtaek and discharges at Gothenburg, Bremerhaven, Zeebrugge, Southampton | Snippet, undated | [globy](https://globy.com/shipping-schedules/wallenius-wilhelmsen) |
| Höegh's East Asia–Europe service calls Gothenburg directly every other week (from 2021) | Confirmed | [Höegh](https://www.hoeghautoliners.com/news/hoegh-autoliners-returns-to-gothenburg) |
| Wallenius Wilhelmsen routes via the Cape of Good Hope instead of the Red Sea since Dec 2023, adding 1–2 weeks | Confirmed | [Inderes](https://www.inderes.dk/releases/wallenius-wilhelmsen-wallenius-wilhelmsen-suspends-all-red-sea-transits-until-further-notice) |
| Still rerouting as of Dec 2025 / Mar 2026 | Snippet | [WW service updates](https://www.walleniuswilhelmsen.com/news-and-insights/service-updates/emea) |
| Container lines returning to Suez in late 2026; car carriers not reported | Snippet | [Seatrade Maritime](https://www.seatrade-maritime.com/containers/full-suez-return-for-container-carriers-expected-by-q1-2027) |
| Busan to Europe about 40 days by sea (Suez era, 2020) | Confirmed | [Asia Economy](https://view.asiae.co.kr/en/article/2020122809165255146) |
| Shanghai to Zeebrugge 36–44 days (Cape era, 2024) | Weak | [polestar.fans](https://polestar.fans/t/transport-verschiffung-tracking-lieferung/19047) |

**Assumed:** cars land in Zeebrugge, even if the ship calls Gothenburg on the same voyage
(Polestar processes all European cars in Zeebrugge). Default routing is the Cape of Good
Hope. When a live AIS position exists, it replaces the default sea time.

## 3. Europe: Zeebrugge to Sweden and Norway

| Fact | Status | Source |
|---|---|---|
| Polestar runs its own Vehicle Processing Centre (VPC) in Zeebrugge; Wallenius Wilhelmsen is the main processor, ICO the terminal operator | Confirmed | [Automotive Logistics](https://www.automotivelogistics.media/sustainability/polestar-adopts-biofuels-to-cut-emissions-from-ocean-shipments/210526) |
| Wallenius Wilhelmsen's Zeebrugge terminal ships onward by short-sea and inland links | Confirmed | [Wallenius Wilhelmsen](https://walleniuswilhelmsen.com/news/wallenius-wilhelmsen-receives-first-delivery-at-new-marine-terminal) |
| DFDS and CLdN run freight ro-ro between Zeebrugge and Gothenburg, 4 sailings a week each way | Snippet | [DFDS](https://www.dfds.com/en/freight-ferries-and-logistics/blog/dfds-and-cldn-extend-zeebrugge-gothenburg-deal) |
| Drammen is Norway's main car-import port (about 7 in 10 imported cars); UECC is a partner; pre-delivery work at the port | Confirmed | [Drammen Havn](https://drammenhavn.no/en/services/car-logistics/) |
| Zeebrugge to customer delivery about 3 weeks, sometimes up to 8 (Germany, 2024) | Weak | [polestar.fans](https://polestar.fans/t/transport-verschiffung-tracking-lieferung/19047) |
| How Polestars actually travel from Zeebrugge to Sweden and Norway | **Not found** | |

**Assumed:**

- Sweden: ro-ro Zeebrugge → Gothenburg (about 2 days at sea), or a short-sea car carrier to
  Wallhamn on Tjörn (a car-import port north of Gothenburg), then truck to the handover point.
  Gothenburg is treated as the more likely port.
- Norway: short-sea Zeebrugge → Drammen (more likely), or ro-ro to Gothenburg and truck to Norway.
- The app takes the typical days from the most likely port and widens the earliest and
  latest dates to cover the other port.

### Norway: Drammen to the dealer (2026-12-03, #54)

**Bottom line.** Most imported cars are prepared at Drammen and then go to Østlandet
dealers by truck, or by autorack train to regional terminals and then by truck to the
dealer. No source gives transit times or departure frequencies, and none names who handles
Polestar's cars in Norway. Most sources are from 2009–2024, so operators and shares may
have changed.

| Fact | Status | Source |
|---|---|---|
| About 7 in 10 cars imported to Norway arrive at Drammen first; 148,348 imported vehicles in 2025, mostly electric | Confirmed | [Drammen Havn](https://drammenhavn.no/en/services/car-logistics/) |
| Pre-delivery inspection, extra equipment and other services are done at the port before cars go to dealers across Norway | Confirmed | [Drammen Havn](https://drammenhavn.no/en/services/car-logistics/) |
| Car-logistics partners at the port include UECC, Wilhelmsen Port Services, Motorship, MOL, CargoNet, Axess Logistics, JAS Worldwide and Norsk Biltransport | Confirmed | [Drammen Havn](https://drammenhavn.no/en/services/car-logistics/) |
| Cars are loaded straight from ship to train on tracks a few metres from the quays; Bane NOR built a new loading terminal with ramps in 2016. Rail operators: CargoNet, Grenland Rail, Axess Logistics, JAS Worldwide | Confirmed | [Drammen Havn, rail](https://drammenhavn.no/en/services/rail-transport/) |
| About 60 % of cars go by truck to dealers in Østlandet; about 40 % go by train | Confirmed (2017) | [TU, 6 Mar 2017](https://www.tu.no/artikler/i-arevis-har-politikere-snakket-om-a-flytte-godstransport-fra-vei-til-tog-og-skip-her-far-de-det-til/377532) |
| Autolink (former Drammen Bilhavn) runs autorack trains from Drammen and Oslo to terminals in Stavanger, Bergen, Åndalsnes, Trondheim, Mosjøen, Mo i Rana, Bodø and Narvik; trucks take the cars from there to dealers | Confirmed (2009-era sources) | [Autolink (Wikipedia)](https://en.wikipedia.org/wiki/Autolink) |
| Axess Logistics and ATS move about 100,000 cars a year from Drammen; Axess has rail and local distribution in Stavanger, Bergen, Trondheim, Mo i Rana, Bodø and Narvik; ATS drives from Kristiansand to Kirkenes | Confirmed (2018) | [Anlegg & Transport, 7 Nov 2018](https://www.at.no/anlegg/459645) |
| ATS has terminals in Drammen, Bergen, Trondheim, Bodø and Narvik, and modular trucks (12 cars per load), mostly on Drammen–Trøndelag | Confirmed (2020) | [Anlegg & Transport, 5 Mar 2020](https://www.at.no/anlegg/483209) |
| Direct sea transport to Trondheim or the west coast pays only for large volumes of one model (Tesla does it); most cars go through Drammen or Oslo for preparation | Confirmed (2022) | [MT Logistikk, 11 Jan 2022](https://www.mtlogistikk.no/bilimport-drammen-havn-import/flere-nybiler-bor-ta-snarveien-til-vestkysten/630087) |
| Tesla prepares and hands over about half its Norwegian cars at its own Drammen site, about one hour per car when the flow is good | Confirmed (2024) | [Bilbransje24, 5 Nov 2024](https://www.bilbransje24.no/nyheter/977952) |
| Polestar cars land at Drammen (first Avis fleet cars) | Confirmed | [eletric-vehicles.com](https://eletric-vehicles.com/geely/polestar/polestar-partners-with-avis-in-norway-and-the-first-batch-off-55-vehicles-has-already-arrived/) |
| Who does pre-delivery work and onward transport for Polestar in Norway | **Not found** | |
| Transit times and departure frequencies by truck or train | **Not found** | |

**Assumed:**

- Østlandet (Oslo, Drammen, Fredrikstad, Hamar, Lillehammer, Sandefjord) is served by truck
  directly from Drammen, usually within a day or two.
- Kristiansand, Stavanger, Bergen, Ålesund, Trondheim, Bodø and Tromsø are served by train
  to the nearest terminal (or a long truck run) plus a truck to the dealer. Waiting for a
  full truck or the next train is likely the largest part of the time, so the far north
  takes longest.
- The truck time depends on the city's region (`cities.toml`), see section 4 (#55).

## 4. Leg durations (defaults for the estimate config)

Calendar days unless marked as work days. All values are **assumed** defaults built from the
facts above; tune them as real deliveries are reported.

| Leg | Min | Typical | Max | Basis |
|---|---|---|---|---|
| Loaded on ship → departure from Korea | 0 | 2 | 5 | Assumed (loading, port calls) |
| Sea, Korea → Zeebrugge, via Cape of Good Hope (default) | 45 | 52 | 62 | 40 days Suez + 10–14 days Cape detour |
| Sea, Korea → Zeebrugge, via Suez (if car carriers return) | 34 | 40 | 46 | 2020 figure, 2024 user reports |
| Zeebrugge VPC processing | 3 | 7 | 14 | Assumed; fits the 3–8 week user reports |
| Zeebrugge → Gothenburg: waiting for a sailing + crossing | 2 | 3 | 5 | 4 ro-ro sailings a week, about 1.5 days at sea |
| Zeebrugge → Wallhamn: waiting for a sailing + crossing | 2 | 4 | 8 | Assumed; fewer sailings than Gothenburg |
| Zeebrugge → Drammen: waiting for a sailing + crossing | 2 | 4 | 8 | Assumed; short-sea car carrier |
| In port: Gothenburg / Wallhamn / Drammen | 0 / 1 / 1 | 1 / 2 / 2 | 3 / 4 / 5 | Assumed; unloading, storage, waiting for a truck (pre-delivery work in Drammen) |
| Truck to the handover point, Sweden (from Gothenburg / Wallhamn) | 1 | 1 | 3 | Assumed |
| Truck to the handover point, Norway (from Drammen / Gothenburg), city's region unknown | 1 / 1 | 1 / 2 | 4 / 4 | Assumed |
| Truck, Norway, Østlandet (from Drammen / Gothenburg) | 1 / 1 | 1 / 2 | 3 / 4 | Assumed (#55) |
| Truck, Norway, Sør- og Vestlandet and Trøndelag (from Drammen / Gothenburg) | 1 / 1 | 2 / 2 | 5 / 5 | Assumed (#55): train or long truck run, then a truck |
| Truck, Norway, Nord-Norge (from Drammen / Gothenburg) | 2 / 2 | 4 / 4 | 8 / 8 | Assumed (#55): train to Bodø or Narvik, then a truck |
| At dealer: detailing and pickup scheduling | 5 work days | 5 work days | 5 work days | Product decision |

After Zeebrugge, the typical total is 3 + 1 + 1 = 5 days for Sweden (via Gothenburg) and
4 + 2 + 1 = 7 days for Norway (via Drammen), the same as the earlier single leg.

Check: Zeebrugge → pickup, typical, Sweden = 7 + 5 + about 7 calendar days ≈ 3 weeks, which
matches the user reports. Order to loading (production queue, production, awaiting
transport) is outside the app's main scope; the user enters the loading date if they know it.

Work days skip weekends and public holidays:

- Sweden: [Lag (1989:253) om allmänna helgdagar](https://lagen.nu/1989:253). Midsommarafton,
  julafton and nyårsafton are not legal holidays but are treated as non-work days (assumed).
- Norway: [Lov om helligdager og helligdagsfred](https://lovdata.no/lov/1995-02-24-12) and
  [Lov om 1. og 17. mai](https://arbeidstilsynet.no/globalassets/regelverkspdfer/lov-om-1-og-17-mai).
- Implementation: the Python [`holidays`](https://pypi.org/project/holidays/) package
  covers SE and NO (for SE pass `include_sundays=False`); add the Swedish eves by hand.

## 5. Customer milestones mapped to logistics

Polestar shows an estimated delivery that updates on the order page and in the app, and a
suggested handover slot appears a few weeks before delivery
([Polestar UK FAQ](https://www.polestar.com/uk/support/faq/delivery/), confirmed). The
Swedish site confirms order tracking in the app and handover details by email
([Polestar SE](https://www.polestar.com/se/how-to-buy-a-polestar/ordering-and-delivery),
confirmed). Exact Swedish/Norwegian status labels were **not found**; German users report
"Produktion", "Verschiffung" and "Transport" (weak).

| Milestone the user can enter | Means (assumed) | Used for |
|---|---|---|
| Order date | Order placed | Context only |
| In production queue / in production | Being built in Busan | Context only |
| Awaiting transport | Built, waiting at the port | Earliest possible loading |
| Loaded on ship / shipped | Departure from Korea, ± a few days | Start of the sea leg; ship matching (#6) |
| Registration number assigned | Car is in or near the country (registered for the Nordic market) | Tightens the estimate: in the handover-point leg |
| Handover appointment offered | Car at or near the handover point | Pickup ≈ appointment; 5 work days rule applies |

Forum users report that Polestar blocked VIN-based tracking, so owners infer their ship from
the date the status changes to "shipped" (weak). That is the approach this app automates.

## 6. Candidate ships (for AIS collection, #5)

IMO and MMSI numbers come from search summaries of public ship databases and **must be checked
against live AIS data before use**. No ship is confirmed on Korea–Europe carrying Busan-built
Polestars. Tier A: has carried Polestars to Zeebrugge (from China). Tier B: seen bound for
Gothenburg/Zeebrugge. Tier C: in a likely carrier's fleet.

| Ship | Operator | IMO | MMSI | Tier |
|---|---|---|---|---|
| TORRENS | Wallenius Wilhelmsen | 9293612 | 248923000 (conflicting value 232248000 seen) | A |
| TRAVIATA | Wallenius Wilhelmsen | 9700524 | 265012000 | A (weak) |
| MORNING LINDA | EUKOR | 9383106 | 370567000 | A (weak) |
| HOEGH AUSTRALIS | Höegh Autoliners | 9962691 | 257916000 | B |
| TITUS | Wallenius Wilhelmsen | 9700512 | 249011000 | C |
| TANNHAUSER | Wallenius Wilhelmsen | 9731640 | 265827240 | C |
| THERMOPYLAE | Wallenius Wilhelmsen | 9702443 | 229711000 | C |
| THALATTA | Wallenius Wilhelmsen | 9702455 | 229710000 | C |
| HOEGH AURORA | Höegh Autoliners | 9962677 | 257763000 | C |
| HOEGH BOREALIS | Höegh Autoliners | 9962689 | 259038250 | C |
| HOEGH SUNLIGHT | Höegh Autoliners | 9962706 | 257965000 | C |
| HOEGH SUNRISE | Höegh Autoliners | 9971264 | 258192000 | C |
| HOEGH MOONLIGHT | Höegh Autoliners | 9971252 | 259194000 | C |
| MORNING LYNN | EUKOR | 9383429 | 370808000 | C |

Sources: [MaritimeOptima](https://maritimeoptima.com/), [VesselFinder](https://www.vesselfinder.com/)
(per-ship pages), [Deltamarin](https://deltamarin.com/app/uploads/pregenerate_pdf/titus.pdf).

**Recommendation for #5 and #6:** a fixed list will miss ships. Better: subscribe to AIS
position reports in bounding boxes around the Korean loading ports and Zeebrugge, record any
vehicle carrier (AIS ship type 70–79 with a car-carrier name, or a ship whose reported
destination is Zeebrugge, Gothenburg or Bremerhaven), and use the list above only as a seed.
Check that aisstream.io's free tier supports this many bounding boxes.

## 7. Live AIS coverage (measured)

A 10-minute live probe through aisstream.io on 2026-11-30 (issue #17), with boxes of about
15 km around Masan, Busan, Pyeongtaek, Ulsan and Zeebrugge:

- **Korean ports: no messages at all.** aisstream.io has no receivers there, so departures
  from Korea cannot be seen with this source. Ship matching (#6) can only work from ships
  that are later seen elsewhere (for example arriving in Zeebrugge) or from their reported
  destination and ETA.
- **Zeebrugge: 82 position reports and static data for 33 ships.** Of the 10 cargo ships
  over 150 m, 4 were car carriers (CELESTE ACE, GLOVIS LIGHTHOUSE, ORCHID LEADER,
  NEPTUNE_AEGLI) and 6 were container or ro-ro freight ships. AIS ship type and size
  cannot tell car carriers apart, so the app recognises them by operator naming patterns
  (`app/ais/watch.toml`).
- aisstream.io allows 3 connections per account and 200 MMSIs per subscription.

### Short-sea leg: Zeebrugge to Sweden and Norway (2026-12-03, #40)

A second 10-minute probe on 2026-12-03 covered the Nordic end of the trip. Every area had
coverage:

| Area | Box (centre, half lat × half lon) | Position reports | Ships |
|---|---|---|---|
| Gothenburg | 57.69, 11.85 (0.10 × 0.20) | 237 | 94 |
| Skagen | 57.80, 10.70 (0.25 × 0.50) | 75 | 38 |
| Kattegat (Læsø) | 57.20, 11.30 (0.30 × 0.50) | 65 | 27 |
| Øresund (Helsingør) | 56.03, 12.62 (0.12 × 0.20) | 64 | 22 |
| Outer Oslofjord | 59.10, 10.60 (0.20 × 0.30) | 45 | 24 |
| Wallhamn (Tjörn) | 58.01, 11.70 (0.10 × 0.20) | 16 | 12 |
| Malmö | 55.62, 12.98 (0.08 × 0.15) | 14 | 8 |
| Drammen | 59.74, 10.22 (0.10 × 0.20) | 6 | 3 |

- Seen: GRANDE MICHIGAN (Grimaldi) at Wallhamn with destination `DKEBJ>SEWAL` (previous
  port first, so only the part after the last `>` names where it is going); DFDS
  FLANDRIA SEAWAYS in Zeebrugge with the route text `GOT-ZEE-GOT`; UECC AUTO ECO leaving
  Zeebrugge for `SEMMA` (Malmö).
- Wallhamn's UN/LOCODE is `SEWAL`. The app reads `SEGOT`, `SEWAL`, `NODRM` and `SEMMA` and
  free-text names (`app/ais/shortsea.py`), but no bare three-letter codes like `GOT`.
- A `NORDIC ` name prefix also matched the ferry NORDIC PEARL, so UECC's NORDIC RAY is
  listed as an exact name in `watch.toml`.
- All eight boxes are now in `watch.toml`, on the port watcher's one connection (no new
  connection). Arrivals count in the four ports (Gothenburg, Wallhamn, Drammen, Malmö);
  the four sea points only show that a ship passed.
- A third aisstream.io connection from the lab server was refused with HTTP 429 at the
  handshake while the `main` copy held its 2 connections, although the account should
  allow 3 (the cause, for example a per-IP limit, is not confirmed). The probe ran with
  `main`'s collector paused, and test copies run with `AIS_COLLECTOR=off`.

## 8. China-built cars (#37)

Researched 2026-12-03. Same labels as above; **Confirmed (carrier data)** means read from
the Wallenius Wilhelmsen/EUKOR schedule service the app uses.

**Bottom line.** No public source names the Chinese port where Hangzhou Bay-built
Polestar 4s for Europe are loaded. Shanghai has the best support, but only for Polestar 2
in 2020–2022. The app therefore shows Shanghai and Taicang sailings as *possible* ships
(always low confidence, never changing the dates) and does not claim a port.

### Which China-built cars still go to Europe

| Fact | Status | Source |
|---|---|---|
| Polestar 4 for mainland China and Europe comes off the line at Geely's Hangzhou Bay plant; Polestar 4s seen on the line on 12 Aug (year not printed; the article cites H1 2026 sales) | Confirmed | [123.com.cn](https://www.123.com.cn/kline/a1312606.html) |
| Polestar 3 production in Chengdu ended in March 2026; now only Ridgeville, USA | Confirmed (Wikipedia, citing Ars Technica 31 Mar 2026) | [Wikipedia](https://en.wikipedia.org/wiki/Polestar_3) |
| Whether Polestar 2 (Luqiao/Taizhou) is still built for Europe | **Not found** (source page blocked) | |

**For the app:** VIN plant code F (Hangzhou Bay) gets possible ships. L (Luqiao) and B
(Chengdu) get no ship guess.

### Carriers and loading ports

| Fact | Status | Source |
|---|---|---|
| Wallenius Wilhelmsen and Höegh Autoliners carry Polestars from China to Europe; every car for Europe is processed in Zeebrugge (12 Jun 2024) | Confirmed | [Automotive Logistics](https://www.automotivelogistics.media/sustainability/polestar-adopts-biofuels-to-cut-emissions-from-ocean-shipments/210526) |
| First Polestar 2s (built in Luqiao) reached Zeebrugge 26 Jun 2020; more had "sailed from Shanghai" | Confirmed (2020, Polestar 2) | [Autohome](https://www.autohome.com.cn/news/202006/1008004.html) |
| Buyers told their ships left Shanghai and Taicang, not Lianyungang | Snippet (forum; the page could not be opened) | [Polestar Forum](https://www.polestar-forum.com/threads/next-european-shipment-details.7783/) |
| WW and EUKOR sail directly Shanghai (Haitong ro-ro and Nangang terminals) → Zeebrugge every few days | Confirmed (carrier data) | [WW schedules](https://www.walleniuswilhelmsen.com/schedules/by-ports?from=CNSHG&to=BEZEE) |
| EUKOR lists Taicang (Haitong terminal) → Zeebrugge, mostly with transhipment | Confirmed (carrier data) | [EUKOR schedules](https://www.eukor.com/schedules/by-ports?from=CNTAC&to=BEZEE) |
| Ningbo-Zhoushan is not in the WW or EUKOR port lists | Confirmed (carrier data, `/ports`) | |
| Geely's own carrier Jisu Logistics (吉速物流) loads 3,000+ cars for Europe at Ningbo-Zhoushan (Meixi ro-ro terminal), 21 Sep 2025; Polestar is not named as cargo | Confirmed, but Polestar not named | [Zhejiang Seaport](https://www.zjseaport.com/jtnews/zjshgjt_nbzsgjt-ww/jtxw/202509/t20250923_6372972.shtml) |
| The loading port of Hangzhou Bay-built Polestar 4s for Europe | **Not found** | |
| Höegh Autoliners schedules | Not checked | |

### Sea time

34 direct Shanghai → Zeebrugge sailings (WW and EUKOR, departures 7 Jun 2026 – 15 Jan 2027,
read 2026-12-03): shortest 34 days, median 40, longest 52. These are the carriers'
scheduled times (later sailings are planned, not yet sailed). This is `sea_china` in
`legs.toml`, used for Hangzhou Bay cars only. Transhipments and "consecutive" rows (the same ship after an earlier port)
are left out.

### AIS coverage in China

None seen. Over the app's first three days of collecting (30 Nov – 3 Dec 2026), the 82 car
carriers it follows worldwide gave 5,034 positions and not one between 20–41° N and
117–125° E (the Chinese coast), nor in Korea. The nearest were in Australia. Watching
Chinese ports through aisstream.io would show nothing, so the app does not do it.

## 9. Open questions

1. Which carrier and ships actually carry Busan-built Polestar 4s to Europe. Owners discuss
   this on the [Polestar Forum](https://www.polestar-forum.com/threads/next-european-shipment-details.7783/),
   but the forum blocks automated reading; the user could check it by hand.
2. Whether car carriers still route via the Cape of Good Hope in late 2026.
3. How cars travel from Zeebrugge to Sweden and Norway, and where the Nordic handover points are.
   For Norway after Drammen, see section 3; still open: who handles Polestar's cars there
   (pre-delivery work, truck or rail partner) and the real transit times to each region.
4. The exact status labels in the Polestar app in Swedish and Norwegian.
5. Whether the Polestar 4 coupé for Europe comes from Busan, Hangzhou Bay or both
   (section 8 confirms Hangzhou Bay), and from which Chinese port those cars sail.
6. Real-world durations: every assumed number in section 4 should be tuned when users report
   actual dates.
