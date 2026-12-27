#!/bin/bash
set -euo pipefail
cd /opt/newapi-gateway
umask 077
for svc in db cache; do
 ip=$(docker inspect --format '{{(index .NetworkSettings.Networks "newapi-gw_default").IPAddress}}' "newapi-gw-$svc-1")
 test -n "$ip"
 printf '%s=%s\n' "$svc" "$ip"
done > /run/na-receipts-hosts.tmp
source wallet/secure.env
docker compose exec -T cache redis-cli -x ACL SETUSER na_receipts reset on '~user:[0-9]*' +del +ping < <(printf '>%s' "$CACHE_SECRET") |grep -qx OK
mv /run/na-receipts-hosts.tmp /run/na-receipts-hosts
