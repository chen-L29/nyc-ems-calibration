CREATE TABLE annual AS
SELECT yr,count(*) AS n,count(*) FILTER(WHERE slow) AS slow_count,
       count(*) FILTER(WHERE response_seconds>600) AS over_600,
       count(*) FILTER(WHERE response_seconds>1200) AS over_1200,
       quantile_cont(response_seconds,0.5) AS p50_seconds,
       quantile_cont(response_seconds,0.9) AS p90_seconds,
       quantile_cont(response_seconds,0.95) AS p95_seconds,
       count(*) FILTER(WHERE phase_ok) AS matched_phases,
       avg(dispatch_seconds) FILTER(WHERE phase_ok) AS avg_dispatch_seconds,
       avg(travel_seconds) FILTER(WHERE phase_ok) AS avg_travel_seconds,
       count(*) FILTER(WHERE prior_city_load IS NULL) AS missing_prior_hour
FROM eligible GROUP BY yr ORDER BY yr;

CREATE TABLE monthly_score AS
SELECT yr,mo,count(*) AS n,count(*) FILTER(WHERE slow) AS slow_count,
       quantile_cont(response_seconds,0.9) AS p90_seconds
FROM eligible GROUP BY yr,mo ORDER BY yr,mo;

CREATE TABLE monthly_cells AS
SELECT yr,mo,borough,shift,acuity,count(*) AS n,count(*) FILTER(WHERE slow) AS slow_count
FROM eligible WHERE yr IN (getvariable('validation'),getvariable('test'))
GROUP BY ALL ORDER BY yr,mo,borough,shift,acuity;

CREATE TABLE model_rows AS
SELECT yr,borough,acuity,shift,weekend,prior_city_load,count(*) AS n,
       count(*) FILTER(WHERE slow) AS slow_count
FROM eligible WHERE prior_city_load IS NOT NULL
GROUP BY ALL ORDER BY yr,borough,acuity,shift,weekend,prior_city_load;
