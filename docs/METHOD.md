# Method

## 1. How green the fields are

**Pictures.** NASA's MODIS vegetation index (NDVI) at 250 m. Each picture is the best view from 16 days. The Terra satellite gives one every
16 days from 2000, and Aqua fills the gaps from July 2002, so there is a new one about every eight days. We use pictures that start between
18 February and 28 July, and only pixels that NASA marks as good or usable.

**Arable land.** A 250 m pixel counts when at least 70% of it is cropland in the European Space Agency's WorldCover map for 2021. That leaves
out small fields among grass and woods. It gives 3,197 squares of 5 km with 2.84 million hectares between them. A square needs at least 40 such
pixels, about 215 hectares. A few squares reach into Wales or Scotland and mix fields on both sides. The tool says so when you ask about one.

**A square's greenness** is the average over its arable pixels. It counts only when at least a third of them were clear.

**Browner than usual.** Each picture is compared with the same dates in all the other years. "Browner than 24 of 26 other years" is a plain
count. A square is in its brownest tenth when at least 90% of the other years were greener. Averaged over all years that is about 10% of the
land by design, but it comes in bunches: under 5% in most years and over half in a few.

## 2. Rain, greenness and harvests

Winter rain is October to February, spring rain is March to May, both against the 27-year average for the region's Met Office district. Early
summer greenness is the average of the pictures that start between 17 May and 2 June, against each region's normal.

| Across 27 years | Correlation with early summer greenness | Chance by luck | Same, with years only ranked | Chance by luck |
|---|---|---|---|---|
| Rain in the winter before | -0.48 | 0.010 | -0.26 | 0.19 |
| Rain in the spring | 0.10 | 0.626 | -0.09 | 0.65 |

The two tests of winter rain disagree because the link rests on a few extreme years. "Wet winter" means over 105% of average, which happened
11 times in 27 years. "Dry spring" means under 80%, which happened 7 times. The six brownest early summers:

| Year | Winter rain | Spring rain |
|---|---|---|
| 2020 | 132% | 50% |
| 2013 | 111% | 100% |
| 2001 | 138% | 127% |
| 2025 | 89% | 43% |
| 2024 | 144% | 154% |
| 2026 | 127% | 67% |

Five followed a wet winter and three a dry spring. This is a link, not proof of cause. A likely reason for the first is that farmers could
not sow in autumn and either left fields bare or sowed later in spring, but the pictures cannot show that.

After the seven springs with under 80% of normal rain, wheat came in at 98% of its average and oilseed rape at 105%. In the other years they
were at 101% and 98%.

## 3. The harvest forecast

**Target.** Official yields in tonnes per hectare for eight regions, 2000 to 2026, from the Department for Environment, Food and Rural Affairs.
London is counted in the South East.

**What each forecast may see.** Pictures take about a week to arrive.

| Known by | Pictures up to | Weather up to |
|---|---|---|
| 1 May | those that start by 7 April | April |
| 1 June | those that start by 9 May | May |
| 1 July | those that start by 2 June | June |

On each date the inputs are: greenness in each part of the season so far, against normal; winter rain; spring rain and its square, because both
drought and flood do harm; and the average daily high of each month from March. Every input and the yield are differences from the region's own average over
the years the forecast may learn from. All eight regions are fitted together.

**Methods.** The average of earlier years; the average of the last five; a straight line on rain; on greenness; on everything; and boosted trees on
everything (XGBoost, 150 trees, depth 3). The straight lines are held back by an amount settled by leaving out one year at a time.

**The test.** For each harvest from 2010 to 2026, every method learns from earlier years only. The gain is one minus the ratio of average
errors. The range is from drawing the 17 years again at random, 5,000 times.

| Boosted trees against the average of earlier years | 1 May | 1 June | 1 July |
|---|---|---|---|
| Wheat: gain, and 90% range | 13% (2% to 23%) | 15% (4% to 25%) | 18% (10% to 25%) |
| Wheat: years better | 11 of 17 | 11 of 17 | 13 of 17 |
| Oilseed rape: gain, and 90% range | 21% (12% to 28%) | 20% (12% to 28%) | 28% (19% to 36%) |
| Oilseed rape: years better | 13 of 17 | 12 of 17 | 14 of 17 |

**Picking the method.** We chose boosted trees after seeing the results, which flatters them. As a check, we let each year pick whichever
method had done best in the years before it, starting from forecasts for 2005:

| Method picked on earlier years only | 1 May | 1 June | 1 July |
|---|---|---|---|
| Wheat: gain, and 90% range | 6% (-6% to 19%) | 11% (-2% to 24%) | 16% (6% to 25%) |
| Oilseed rape: gain, and 90% range | 1% (-13% to 13%) | 14% (4% to 24%) | 13% (0% to 26%) |

These depend a little on where the picking starts. With any first year from 2003 to 2008, the gain on 1 July is 13% to 18% for wheat and
13% to 21% for rape. For rape on 1 May it is 1% to 18%.

**Changing the settings.** A gain that only one setting gives is not to be trusted. The same inputs with three other tree methods, none of them tuned:

| Gain over the average | Wheat, 1 May | Wheat, 1 June | Wheat, 1 July | Rape, 1 May | Rape, 1 June | Rape, 1 July |
|---|---|---|---|---|---|---|
| XGBoost as it comes | -5% | 10% | 16% | 19% | 20% | 24% |
| scikit-learn gradient boosting as it comes | 2% | 8% | 8% | 18% | 16% | 28% |
| random forest | 10% | 9% | 17% | 17% | 19% | 23% |

For wheat on 1 May the gain comes and goes, so the tool gives no wheat forecast on that date. The wheat forecast on 1 July is the one we trust
most.

**Region by region.** The gains above are for all eight regions together. In some regions it is smaller or missing, so the tool gives the record
for the region asked about. `data/outlook.csv.gz` holds every forecast next to what happened.

**Telling a poor harvest from the rest.** Poor means at least 10% below the average of earlier years. The score is the chance that a poor
harvest is ranked below one that was not: 0.5 is a coin toss, 1 is perfect.

| | This forecast, 1 July | Dry March to June | Dry March to May | Dry March |
|---|---|---|---|---|
| Wheat | 0.79 | 0.52 | 0.58 | 0.76 |
| Oilseed rape | 0.90 | 0.32 | 0.35 | 0.32 |

A dry March alone scores nearly as well as this forecast for wheat, and it is known three months sooner. We looked at several spells, so one of
them may look good by luck, and it fails for rape. It is worth testing on new harvests.

**Range and chance of a poor harvest.** Both come from the method's own errors in earlier years. The likely range should hold 80% of harvests.
It held 70% for wheat and 78% for oilseed rape on 1 July. When the tool said about a 47% chance of a poor wheat harvest, 43% were poor. For oilseed rape
it was too calm: when it said about 49%, 88% were poor.

**Barley.** From 1 May on, no method beat the plain averages by more than chance would. For spring barley, boosted trees were 10% worse. The tool gives no forecast for either.

**On 1 April** the boosted trees were not reliably better than the average for any crop, so the tool starts later. A simple line on greenness, rain and warmth
was 7% better for oilseed rape (1% to 13%).

## 4. After the two NASA satellites

### The rules, written before any result was seen

**Test 1, Aqua alone.** Terra's pictures start on days 49, 65, 81 and so on of the year, and Aqua's on days 57, 73, 89 and so on. So Terra can be
taken out of the published table by date.

- *Browner than usual.* For every county, every year from 2003 to 2026 and every Terra date, we compare the tool's answer now (the Terra
  picture) with its answer without Terra (the Aqua picture that started eight days before, compared with Aqua's own years). We publish how far
  "browner than" and "arable land in its brownest tenth" move, and how often the words change.
- *Harvest.* The same test as in section 3, for wheat and oilseed rape, 2010 to 2026, done two ways. First as 2027 will be: earlier years keep both
  satellites and the forecast year has Aqua alone. Then with Aqua alone in every year, so that 2000 to 2002 teach nothing. The settings stay
  as they are. A forecast stays in the tool only if it still meets the rule it met before: the 90% range of the gain is above zero, and
  so is the gain with each of the three other tree methods. This must hold as 2027 will be.

**Test 2, Sentinel-3 as the successor.** Pictures: the European SYN V10 greenness, 1 km, one for every ten days, Sentinel-3A and 3B averaged. A 1 km
pixel counts when at least 70% of it is cropland. For each MODIS date the Sentinel-3 pictures are averaged by the number of days they share
with its 16 days. The joins learn from 2019 to 2023 only. The years 2024 to 2026 are held back. Three joins:

1. *One offset* for each region and date. This is the rival.
2. *County offsets*: one for each county and date.
3. *Fitted join*: county offsets, and one slope for each region that stretches or shrinks the departure from the average.

A join passes only if both of these hold:

- *Greenness.* In every one of the eight regions, the average gap between joined Sentinel-3 and MODIS in 2024 to 2026, over the region's counties and all
  dates, is under a quarter of the usual year to year spread. The spread is the standard deviation of MODIS over 2003 to 2023 for the same
  county and date, averaged. Only counties with at least 5,000 hectares of mapped arable land count, as in the tool's ranking.
- *Harvest.* With joined Sentinel-3 in place of MODIS for the forecast year, the typical error of the 1 July forecasts for 2024 to 2026 is
  no higher than with MODIS, to the nearest 0.01 tonnes per hectare, for wheat and for oilseed rape.

If the fitted join does not beat the single offset on the greenness gap for England, the single offset is the one that counts. If none
passes, nothing is switched. Three years is a thin test either way.

## 5. What we would do next

- Know the crop in each field, from the Crop Map of England, so that spring crops do not look like stress.
- Move to the newer VIIRS satellites and check that the numbers line up.
- Use soil moisture, not only rain.
