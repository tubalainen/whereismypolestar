# Changelog

All notable changes to Where is My Polestar are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
This file is updated by the `/release` skill only.

## [Unreleased]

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
