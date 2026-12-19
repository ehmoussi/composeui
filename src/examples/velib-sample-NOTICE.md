# The recording of the Vélib' feed

[`velib-sample.json.gz`](velib-sample.json.gz) contains information from the open data feed of
Vélib' Métropole, which is made available under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The recording
is a database derived from it, and stays under the ODbL. The code of the repository is under the
MIT License: this notice applies to the recording only.

Source: [Vélib' Métropole, open data GBFS](https://www.velib-metropole.fr/donnees-open-data-gbfs-du-service-velib-metropole).

The recording holds 15 readings of the feed, from 19:29 to 20:41 (Paris time) on 19 December
2026. It keeps the fields that [`velib.py`](velib.py) reads, in the form of the feed:

- `station_information`: the code, the name, the latitude and the longitude of each station.
- `station_status`: one reading about every 5 minutes, with its time (`lastUpdatedOther`) and, for
  each station, its code, its bikes by kind, its free docks, and whether it rents bikes.

The tests of the example and the screenshots of the documentation read it, so that they need no
network.
