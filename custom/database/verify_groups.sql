-- Read-only. Compare model counts with catalog.json using a local test database.
BEGIN READ ONLY;
SELECT "group", count(DISTINCT model) AS model_count, count(*) AS route_count
FROM public.abilities WHERE enabled GROUP BY "group" ORDER BY "group";
SELECT name, "group", models, status FROM public.channels ORDER BY name;
SELECT key, value FROM public.options WHERE key IN (
    'GroupRatio', 'UserUsableGroups', 'group_ratio_setting.group_special_usable_group'
) ORDER BY key;
ROLLBACK;
