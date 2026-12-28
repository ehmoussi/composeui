# The recordings of the Vélib' example

[`velib-sample.json.gz`](velib-sample.json.gz) contains information from the open data feed of
Vélib' Métropole, which is made available under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The recording
is a database derived from it, and stays under the ODbL.

Source: [Vélib' Métropole, open data GBFS](https://www.velib-metropole.fr/donnees-open-data-gbfs-du-service-velib-metropole).

The recording of the feed holds 15 readings, from 19:29 to 20:41 (Paris time) on 19 December
2026. It keeps the fields that [`velib.py`](velib.py) reads, in the form of the feed:

- `station_information`: the code, the name, the latitude and the longitude of each station.
- `station_status`: one reading about every 5 minutes, with its time (`lastUpdatedOther`) and, for
  each station, its code, its bikes by kind, its free docks, and whether it rents bikes.

[`velib-districts.json.gz`](velib-districts.json.gz) contains information from the outlines of the
districts that the City of Paris makes available under the same license, and stays under it. It
keeps the outline and the number (`c_ar`) of each of the 20 districts, as published on 28 December
2026.

Source: [City of Paris, Arrondissements](https://opendata.paris.fr/explore/dataset/arrondissements/).

The code of the repository is under the MIT License: this notice applies to the two recordings only.

The tests of the example and the screenshots of the documentation read them, so that they need no
network.
