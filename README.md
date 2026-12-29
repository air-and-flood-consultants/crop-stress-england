# crop-stress-england

**Are the fields here browner than they should be for the time of year, and what does that say about the harvest?**

This tool compares every 5 km square of English arable land with the same dates in every other year since 2000, using free satellite
pictures. It also forecasts the wheat and oilseed rape harvest for each region, weeks before harvest, and tells you how often such
forecasts have been right.

- A **drought officer** at a council, water company or the Environment Agency asks which counties' fields are worst off, and whether this
  has happened before.
- A **farm adviser or farming body** asks how a district compares with 2020, 2022 or 2025.
- A **community or food group** types in a postcode.

[Open the demo map](https://air-and-flood-consultants.github.io/crop-stress-england/) · [Method](docs/METHOD.md) ·
[Data and licences](DATA-LICENCES.md)

## What we found

- **June 2026 was one of the brownest on record.** Between 10 and 25 June, 69% of England's arable land was in its brownest tenth of
  years. Averaged over all years it is about 10%. Part of the 69% is probably crops ripening early: between 25 May and 9 June it was 33%.
- **A brown map is not a drought map.** Of the six brownest early summers since 2000, five came after a wet winter, which can stop farmers
  sowing, and three after a dry spring. The years 2020 and 2026 had both. Across all 27 years the link with winter rain rests on a few
  extreme years: the correlation is -0.48, but only -0.26 when the years are simply ranked, which could be chance.
- **A dry spring is a weak warning of a poor harvest.** Rain from March to June tells poor wheat harvests from the rest no better than a coin toss. For
  oilseed rape it points the wrong way: rape did better than usual after dry springs. A dry March alone did better for wheat, but it is one
  of several spells we tried, so treat it as a clue to test.
- **Greenness, rain and warmth together do better.** We tested on 17 harvests, from 2010 to 2026. Each forecast saw only earlier harvests,
  and only the pictures and weather in hand on that date.

| Typical error, tonnes per hectare | Wheat, 1 June | Wheat, 1 July | Rape, 1 May | Rape, 1 July |
|---|---|---|---|---|
| Average of the last five years | 0.64 | 0.64 | 0.43 | 0.43 |
| Average of all earlier years | 0.62 | 0.62 | 0.41 | 0.41 |
| Greenness alone | 0.58 | 0.53 | 0.38 | 0.33 |
| **Greenness, rain and warmth, with boosted trees (used here)** | **0.53** | **0.51** | **0.32** | **0.29** |

- **It is a modest gain, and it was partly our luck.** We picked the method after seeing this table. When the method is picked each year
  from earlier years alone, the gain gets smaller. On 1 July it drops from 18% to 16% for wheat and from 28% to 13% for rape. On 1 June it
  is 11% for wheat, and on 1 May only 1% for rape. Only wheat on 1 July and rape on
  1 June are then clearly more than chance.
- **It is not better everywhere.** The tool gives the record for the region you ask about, next to the record for all England.
- **Where it does not work, the tool says no.** For barley the forecast was no better than an average. For wheat on 1 May the gain
  disappeared when we changed the settings of the method. The tool refuses both.
- **2026 was a mixed result.** On 1 July it called the good rape harvest (forecast 10% above usual, actual 16% above). It missed the poor
  wheat harvest (forecast 1% above usual, actual 6% below).

## From 2027: fewer pictures

The tool reads two old NASA satellites. Terra
[stopped on 1 December 2026](https://science.nasa.gov/blogs/science-news/2026/11/17/nasas-terra-mission-to-end/). Aqua goes on alone, so there will be a new
picture every 16 days, not every 8. NASA's plan was for Aqua to
[stop in September 2027](https://science.nasa.gov/science-research/earth-science/terra-the-end-of-an-era/). That would cover next spring and summer, and not 2028.
Such dates can move: the same page had Terra stopping in February 2027.

We left Terra out of past years to see what you lose:

- **How the fields look: on half of the days, nothing changes.** On the other half, the answer comes from a picture eight days older. The words
  for a county then change in 50% of cases, for example from "about usual" to "browner than usual", and by two steps or more in 10%. For a
  single 5 km square, which is what a postcode gives you, it is 54% and 12.5%.
  In June 2026, 69% of England's arable land was in its brownest tenth on Terra's picture of 10 to 25 June. Aqua's picture of 2 to 17 June
  gave 48%.
- **The harvest forecasts are as good on average across England, but single ones move.** Here we left Terra out of the year being forecast only,
  and kept it in the years before. The typical errors stay within 0.01 tonnes per hectare of those in the table above, so all the forecasts stay
  in the tool. But a single wheat forecast moves by about 0.09 tonnes per hectare, and one in ten by more than 0.22 to 0.24. The largest move was 0.59.
  In 8% to 11% of cases a wheat forecast goes from above the average to below it, or the other way. Oilseed rape moves by about 0.03.
- **By region the difference is larger.** The typical error changes by more than 0.01 in 15 of 40 cases (a region, a crop and a date), up or down, and by 0.034 at
  most. For wheat in the South West on 1 July it goes from 0.56 to 0.59, against 0.62 for the average, so there the forecast is no longer clearly better. The tool gives the record of your region both ways.
- **More gaps.** On an average day 92% of the arable land has a clear picture from Aqua, against 99% from the two together.

Every answer about the fields now names its satellite, and so does the map. Where Terra took the picture, the tool also says what the answer would have been without it.

**Can another satellite take over? Not yet.** We tested Europe's Sentinel-3 against the NASA pictures of 2024 to 2026, with pass marks written down first.
It failed both. Its greenness layer as published was out by 104% to 146% of the usual year to year spread, depending on how we joined it, where the mark was under 25%. The makers of that
layer [changed how it is worked out](https://www.mdpi.com/2072-4292/16/20/3822) over the years. Worked out our own way from its red and near
infrared pictures, the gap fell to 58%. We tried that only after seeing the first result, and it still fails. For scale, even Aqua, guessed from Terra's pictures
eight days before and after, is off by 41%. Part of that is the eight days, while Sentinel-3 was compared on the same dates. The harvest forecasts got worse too. So nothing has been switched. If Aqua stops and no successor passes, the comparison
with past years ends there.

## Use it

Not a programmer? The [demo map](https://air-and-flood-consultants.github.io/crop-stress-england/) needs nothing installed. The rest is for
whoever looks after your data. You need [Python](https://www.python.org/downloads/) 3.10 or later and
[Git](https://git-scm.com/downloads). Type the commands into a terminal (Terminal on a Mac, PowerShell on Windows).

First make a private space for the tool, so it cannot disturb anything else, and step into it. On a Mac or Linux:

```bash
python3 -m venv crops && source crops/bin/activate
```

On Windows:

```powershell
py -m venv crops
Set-ExecutionPolicy -Scope Process RemoteSigned
crops\Scripts\activate
```

Each time you open a new terminal, step into it again: `source crops/bin/activate` on a Mac or Linux, or the last two lines above on Windows.

Then install it:

```bash
python -m pip install git+https://github.com/air-and-flood-consultants/crop-stress-england
```

**How are the fields here?** Give a postcode, a county, a region, or latitude and longitude:

```bash
crop-stress fields IP14 4BA
```
```bash
crop-stress fields Lincolnshire --date 2020-05-20
```

**Which counties are brownest?**

```bash
crop-stress brownest --date 2026-06-15 --top 10
```

**What does it say about the harvest?** Choose wheat or oilseed rape, and what was known by 1 June or 1 July. Oilseed rape also has 1 May:

```bash
crop-stress harvest East of England --crop wheat --known-by "1 July"
```

Add `--json` to any of them for the full answer.

**From an AI assistant.** The tool also runs as an MCP server, so an assistant can answer the same three questions:

```bash
python -m pip install "crop-stress-england[mcp] @ git+https://github.com/air-and-flood-consultants/crop-stress-england"
```
```json
{"mcpServers": {"crop-stress": {"command": "/full/path/to/crops/bin/crop-stress-mcp"}}}
```

Put the real path in. `which crop-stress-mcp` prints it on a Mac or Linux, and `where.exe crop-stress-mcp` on
Windows, where each `\` has to be written as `\\`.

## What is new here

Satellite yield forecasts are not new. University College London and the National Centre for Earth Observation
[forecast the UK's 2026 wheat yield](https://www.ucl.ac.uk/social-historical-sciences/news/2026/dec/ucl-satellite-forecast-predicts-uk-wheat-yields-within-1-final-figures)
in August, to within 1%. For the UK as a whole, late in the season, theirs is the better forecast. The UK Centre for Ecology and Hydrology
published [drought indices from satellites](https://www.data.gov.uk/dataset/gridded-drought-indices-based-on-remote-sensing-data-for-europe-2000-2015)
for Europe, for 2000 to 2015. On GitHub, [crop-stress-ews](https://github.com/parimalgavali/crop-stress-ews) warns about single wheat fields
in part of Germany.

We did not find an open tool that does these three things for England:

1. compares each district's fields with the same dates in every other year, by postcode, up to 2026;
2. forecasts by region from May or June, with every past forecast published next to what happened;
3. checks the idea that a dry spring means a poor harvest against 17 real harvests.

If you know of one, please open an issue and we will link to it.

## Limits

- **It sees greenness, not the cause.** Drought, waterlogging, late sowing, disease and a switch to spring crops all look alike.
- **It does not know which crop is in which field.** A square mixes everything grown on its arable land.
- **From the middle of June, brown also means ripe.** An early season looks like stress. The June 2026 figure is partly that.
- **It covers England only.** Squares on the border mix in Welsh or Scottish fields, and the tool says so.
- **Squares are 5 km wide.** It says nothing about one farm. Squares with less than about 215 hectares of arable land are left out, and so is
  grassland.
- **Seventeen harvests are few.** The eight regions share the same weather, so 136 regional harvests are not 136 separate tests.
- **The ranges are a little too narrow.** The "likely range" should hold the harvest 8 times in 10. In the test it held 7 in 10 for wheat and
  nearly 8 in 10 for rape.
- **There are fewer pictures from 2027, and later none.** One of the two satellites has stopped and the other is expected to. No successor has
  passed our test. See [From 2027](#from-2027-fewer-pictures).
- **Arable land is as mapped in 2021.** Fields that changed use before or since are missed.
- It is updated when we rebuild it, not every day. It is not financial advice.

## Rebuild it

`data/` holds the small tables the tool needs. To rebuild them, download Code-Point Open as described in
[DATA-LICENCES.md](DATA-LICENCES.md), then run these in order. The `green` step reads several GB over the network and keeps a few MB. To add
the newest pictures only, put `--years 2027` at the end of that command. On a Mac, XGBoost may first need `brew install libomp`.

```bash
git clone https://github.com/air-and-flood-consultants/crop-stress-england
```
```bash
cd crop-stress-england
```
```bash
python -m pip install -e ".[build,mcp,test]"
```
```bash
python scripts/fetch_greenness.py mask --out <folder>/crops
```
```bash
python scripts/fetch_greenness.py green --out <folder>/crops
```
```bash
python scripts/fetch_other.py --out <folder>/crops
```
```bash
python scripts/build_data.py --raw <folder>
```
```bash
python scripts/evaluate.py
```
```bash
python scripts/aqua_alone.py fields
```
```bash
python scripts/aqua_alone.py harvest
```
```bash
python scripts/aqua_alone.py why
```
```bash
python scripts/aqua_alone.py regions
```
```bash
python scripts/after_modis.py test
```
```bash
python scripts/make_map.py
```
```bash
pytest
```

The Sentinel-3 test reads the small table `data/sentinel3_by_area.csv.gz`. To make that table again, run `python scripts/fetch_sentinel3.py mask --out <folder>/crops`,
the same with `green` in place of `mask`, and then `python scripts/after_modis.py table --raw <folder>`.

## Licence

Code: Apache 2.0. Data: see [DATA-LICENCES.md](DATA-LICENCES.md). Built by
[Air & Flood Consultants](https://www.airandfloodconsultants.co.uk).
