-- When the wearer fell asleep and woke up, as local wall-clock text
-- ('YYYY-MM-DD HH:MM:SS'). Garmin's *TimestampLocal fields are epoch
-- milliseconds that read as the local clock when rendered as UTC. The payload
-- was always stored whole, so existing nights are filled in from raw_json
-- without a single Garmin call.
ALTER TABLE sleep ADD COLUMN start_local TEXT;
ALTER TABLE sleep ADD COLUMN end_local TEXT;

UPDATE sleep SET
    start_local = strftime('%Y-%m-%d %H:%M:%S',
        json_extract(raw_json, '$.dailySleepDTO.sleepStartTimestampLocal') / 1000,
        'unixepoch'),
    end_local = strftime('%Y-%m-%d %H:%M:%S',
        json_extract(raw_json, '$.dailySleepDTO.sleepEndTimestampLocal') / 1000,
        'unixepoch')
WHERE CASE WHEN json_valid(raw_json) THEN
    json_type(raw_json, '$.dailySleepDTO.sleepStartTimestampLocal') IN ('integer', 'real')
    AND json_type(raw_json, '$.dailySleepDTO.sleepEndTimestampLocal') IN ('integer', 'real')
ELSE 0 END;
