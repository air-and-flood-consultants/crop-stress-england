# Data, licences and attribution

The code is Apache 2.0. The tables in `data/` are derived from the open data below and are published under the same terms as their
sources, which allow commercial use with attribution. None needs an account or a key.

| Data | Publisher | Licence | Used for |
|---|---|---|---|
| [MODIS MOD13Q1 and MYD13Q1 version 6.1](https://planetarycomputer.microsoft.com/dataset/modis-13Q1-061), February to August, 2000 to 2026 | NASA | [No restrictions](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD13Q1#terms-of-use) on use, sale or redistribution | greenness |
| [WorldCover 2021, version 200](https://esa-worldcover.org/en/data-access) | European Space Agency | [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) | which land is arable |
| [Cereal and oilseed rape production](https://www.gov.uk/government/statistics/cereal-and-oilseed-rape-production), regional tables | Department for Environment, Food and Rural Affairs | Open Government Licence v3.0 | official yields |
| [UK and regional series](https://www.metoffice.gov.uk/research/climate/maps-and-data/uk-and-regional-series), from [HadUK-Grid](https://www.metoffice.gov.uk/hadobs/hadukgrid/) | Met Office | Open Government Licence v3.0 | monthly rain, temperature and sunshine for six districts |
| [Regions, counties and unitary authorities, and countries, December 2024](https://geoportal.statistics.gov.uk/) | Office for National Statistics | Open Government Licence v3.0 | which area a square is in, and which squares cross the border |
| [Code-Point Open](https://www.ordnancesurvey.co.uk/products/code-point-open) | Ordnance Survey | Open Government Licence v3.0 | finding a postcode |

Attribution to keep if you reuse the tables:

> MODIS data from NASA. © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover
> consortium. Contains public sector information licensed under the Open Government Licence v3.0. Yields: Department for Environment, Food and
> Rural Affairs. Weather: Met Office. Source: Office for National Statistics licensed under the Open Government Licence v3.0. Contains OS
> data © Crown copyright and database right 2026. Contains Royal Mail data © Royal Mail copyright and database right 2026. Contains National
> Statistics data © Crown copyright and database right 2026.

NASA asks for these citations: Didan, K. (2021), MOD13Q1 v061, [doi:10.5067/MODIS/MOD13Q1.061](https://doi.org/10.5067/MODIS/MOD13Q1.061), and
MYD13Q1 v061, [doi:10.5067/MODIS/MYD13Q1.061](https://doi.org/10.5067/MODIS/MYD13Q1.061).

The demo page draws its background from OpenStreetMap tiles, © OpenStreetMap contributors. No OpenStreetMap data is in the tables or the
results.

## Where the build script looks for the downloads

```
crops/arable.npz, green/      written by scripts/fetch_greenness.py
crops/met/, uk-cops.ods, regions.geojson, counties.geojson, countries.geojson   written by scripts/fetch_other.py
os/codepo_gb.zip              Code-Point Open, CSV version, downloaded by hand
```
