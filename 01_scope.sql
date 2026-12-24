CREATE TABLE classified AS
SELECT incident_id,received,upper(trim(borough)) AS borough_raw,
       CASE
          WHEN upper(trim(borough)) IN ('RICHMOND','STATEN ISLAND','RICHMOND / STATEN ISLAND') THEN 'STATEN ISLAND'
          WHEN upper(trim(borough)) IN ('BRONX','BROOKLYN','MANHATTAN','QUEENS')
          THEN upper(trim(borough)) ELSE NULL END AS borough,
       initial_severity,response_seconds,upper(trim(valid_response)) AS valid_response,
       dispatch_seconds,travel_seconds,upper(trim(valid_dispatch)) AS valid_dispatch,
       CASE WHEN initial_severity BETWEEN 1 AND 3 THEN '1-3'
            WHEN initial_severity BETWEEN 4 AND 5 THEN '4-5'
            WHEN initial_severity BETWEEN 6 AND 8 THEN '6-8'
            ELSE 'other' END AS acuity,
       date_part('year',received)::SMALLINT AS yr,
       date_part('month',received)::TINYINT AS mo,
       floor(date_part('hour',received)/6)::TINYINT AS shift,
       (date_part('isodow',received) IN (6,7))::TINYINT AS weekend,
       date_trunc('hour',received) AS hour_start
FROM read_parquet(getvariable('snapshot'));

CREATE TABLE year_audit AS
SELECT yr,count(*) AS raw_n,
 sum(CASE WHEN incident_id IS NULL OR received IS NULL OR borough IS NULL THEN 1 ELSE 0 END)::BIGINT AS excluded_keys,
 sum(CASE WHEN incident_id IS NOT NULL AND received IS NOT NULL AND borough IS NOT NULL
          AND (valid_response IS NULL OR valid_response<>'Y') THEN 1 ELSE 0 END)::BIGINT AS excluded_flag,
 sum(CASE WHEN incident_id IS NOT NULL AND received IS NOT NULL AND borough IS NOT NULL AND valid_response='Y'
          AND (response_seconds IS NULL OR response_seconds<1 OR response_seconds>getvariable('max_response')) THEN 1 ELSE 0 END)::BIGINT AS excluded_range,
 sum(CASE WHEN incident_id IS NOT NULL AND received IS NOT NULL AND borough IS NOT NULL AND valid_response='Y'
          AND response_seconds BETWEEN 1 AND getvariable('max_response') THEN 1 ELSE 0 END)::BIGINT AS eligible_n
FROM classified GROUP BY yr ORDER BY yr;

CREATE TABLE borough_raw_counts AS
SELECT borough_raw,count(*) AS n FROM classified GROUP BY 1 ORDER BY n DESC,borough_raw;

CREATE TABLE hours AS
SELECT hour_start,count(*) AS load_in_hour
FROM classified
WHERE incident_id IS NOT NULL AND received IS NOT NULL AND borough IS NOT NULL
GROUP BY hour_start;

CREATE TABLE eligible AS
SELECT c.incident_id,c.yr,c.mo,c.borough,c.acuity,c.shift,c.weekend,c.response_seconds,
       (c.response_seconds>getvariable('slow_seconds')) AS slow,
       h.load_in_hour AS prior_city_load,
       (c.valid_dispatch='Y' AND c.dispatch_seconds>=0 AND c.travel_seconds>=0
        AND c.dispatch_seconds+c.travel_seconds=c.response_seconds) AS phase_ok,
       c.dispatch_seconds,c.travel_seconds
FROM classified c
LEFT JOIN hours h ON h.hour_start=c.hour_start-INTERVAL 1 HOUR
WHERE c.incident_id IS NOT NULL AND c.received IS NOT NULL AND c.borough IS NOT NULL
  AND c.valid_response='Y' AND c.response_seconds BETWEEN 1 AND getvariable('max_response');
