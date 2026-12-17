# Changelog

All notable changes to Where is My Polestar are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
This file is updated by the `/release` skill only.

## [Unreleased]

## [0.8.1] - 2026-12-17

### Fixed
- The Docker image installs Debian security updates when it is built, which fixes CVE-2026-150246 (High) in `passwd` from the base image found by the daily security scan (#88)

## [0.8.0] - 2026-12-14

### Changed
- The Docker image now runs on Python 3.15 (`python:3.15-slim`) (#69)

### Other
- Updated Python dependencies: fastapi 0.167.0, holidays 0.110, pypdf 7.3.1, ruff 0.17.7 (#70)

## [0.7.0] - 2026-12-14

### Added
- The ship card says clearly when the likely ship has reached Zeebrugge, also when only the carrier schedule's date is known, and the ship leaves the map. A new "Time in Zeebrugge" block shows days since arrival, the likely stay, the chance the car is still there and which UECC sailing it may have left on (#79)

### Fixed
- The models are named "Polestar 4 Cupé" and "Polestar 4 SUV" (#82)

### Changed
- The "Pickup appointment" field is removed from the order form: with a confirmed pickup day there is nothing left to estimate (#84)
- **`docker compose up` now downloads the published image from ghcr.io instead of building it.** Set `APP_VERSION` in `.env` to run a given release; development and test copies build from source with `compose.dev.yaml` (#77)
- **The app's data now lives in `./data` next to `compose.yaml`** instead of a named Docker volume. Existing installs must move their data once: see "Moving data from the old `data` volume" in the README (#68)

### Other
- Docker images are published to `ghcr.io/tubalainen/whereismypolestar`: `:X.Y.Z` and `:X.Y` for each release, `:latest` from `main` (#68)
- Daily security scan of dependencies, workflows and the Docker image, plus Dependabot updates (#68)

## [0.6.0] - 2026-12-05

### Added
- Swedish and Norwegian translations with a language switcher in the header. Port names are translated too, and values you have typed stay when you switch language (#63)
- Refined light and dark themes with AA text contrast, and a layout that works down to 360 px wide screens (#62)

### Other
- How to run the app behind nginx and Cloudflare (docs/reverse-proxy.md). The trusted proxy addresses can now be set with `FORWARDED_ALLOW_IPS` in `.env` (#64)

## [0.5.1] - 2026-12-03

### Fixed
- When the likely ship has been seen arriving in Zeebrugge, the result page now says so first: the car has most likely been unloaded. That ship's position, speed and tracking link are dropped and it leaves the map. Other possible ships are listed as "still at sea" or named as arrived. Positions read "51.3° N, 3.2° E" instead of bare numbers (#60)

## [0.5.0] - 2026-12-03

### Added
- Truck time to the handover point in Norway now depends on the city's region (Østlandet, Sør- og Vestlandet, Trøndelag, Nord-Norge), so far-away cities like Tromsø get a later, wider estimate (#57)

### Other
- Research on how cars travel from Drammen to Norwegian dealers (#56)

## [0.4.0] - 2026-12-03

### Added
- Saving the order form in the browser is now opt-in: a "Remember my answers in this browser" checkbox, unticked by default. Nothing is stored on the device unless it is ticked; unticking it or "Clear my data" removes the saved data. Answers saved by earlier versions without asking are removed, so fill in the form once more and tick the box (#52)
- The footer shows the app version and links to a "How we calculate" page (#50)

## [0.3.0] - 2026-12-03

### Added
- After Zeebrugge, the page lists the short-sea sailings the car can take to Sweden or Norway, from UECC's tentative schedule, and the estimate ends the crossing with the first sailing the car can catch. When the ship is followed in AIS, its arrival seen in the Nordic port or its own ETA replaces the scheduled date (#47)
- The leg after Zeebrugge is split into the short-sea crossing, the Nordic port and the truck to the handover point, with ports per country: Gothenburg and Wallhamn (Tjörn) for Sweden, Drammen and Gothenburg for Norway (#46)
- UECC's Scandinavia short-sea schedule is fetched once a day, and its sailings from Zeebrugge to Nordic ports are stored (#45)
- Nordic ports (Gothenburg, Wallhamn, Drammen, Malmö) and the short-sea route (Skagen, Kattegat, Øresund, outer Oslofjord) are watched for car carriers in AIS (#44)
- The likely ship's actual arrival in Zeebrugge is seen in AIS and ends the sea leg, instead of an estimated arrival (#43)
- Possible ships for Polestar 4 cars built in Hangzhou Bay, China, from the Shanghai and Taicang sailing schedules (#38)

## [0.2.0] - 2026-12-02

### Added
- The likely ship now comes from the car carriers' own sailing schedule (EUKOR and Wallenius Wilhelmsen, Masan → Zeebrugge), read once a day. Ships that left Masan around the "loaded on ship" date are listed with voyage and scheduled Zeebrugge arrival, which is used in the estimate. Links to VesselFinder and the carrier's schedule; live AIS positions are matched by IMO (#34)
- Optional VIN field that shows where the car was built, from the 11th character (K Busan, F Hangzhou Bay, L Luqiao, B Chengdu), with a short guide. A Korean VIN removes the China note for the Polestar 4 coupé; a China-built car shows that ship tracking is not available yet instead of guessing a ship (#35)

## [0.1.1] - 2026-11-30

### Fixed
- The likely ship is now one that left Korea around the "loaded on ship" date and is bound for Europe. Its departure is worked back from where it was seen on the route (Singapore Strait, Cape Town, Gibraltar), which are now watched. Before, any car carrier seen in Zeebrugge could be picked, such as a short-sea ship that never left Europe. Every possible ship is listed with a VesselFinder link, and without one the page says when the ship should pass the next watched point (#28)

## [0.1.0] - 2026-11-30

First release of Where is My Polestar: an unofficial web app that estimates when a Polestar 4 built in South Korea reaches the dealer in Sweden or Norway.

### Added
- Result page with a progress bar to pickup, a map with the car's estimated position on the sea route, the likely ship with a VesselFinder link, and a new layout (#25)
- Tracking of every car carrier seen in the Korean loading ports and Zeebrugge, followed worldwide (#24)
- Shimmering Polestar 4 photo background in dark mode (#23)
- App icon for the browser tab, phones, the README and GitHub (#21)
- Matching of the most likely ship from the loading date (#16)
- Live car-carrier positions from aisstream.io (#15)
- Timeline with the current stage and a "How is this calculated?" section (#14)
- Order form for model, milestone dates and delivery city, saved only in the browser (#13)
- Arrival estimate with work days that skip Swedish and Norwegian holidays (#12)

### Fixed
- Dropdown options were black on black in dark mode (#20)

### Other
- Shipping research: how Busan-built Polestars reach Sweden and Norway, with sources (#11)
