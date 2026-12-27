#!/bin/bash
set -euo pipefail
cd /opt/newapi-gateway/p40
umask 077
d=$(mktemp -d /opt/newapi-gateway/p40/.build.XXXXXX)
install -d -m 0755 "$d/etc" "$d/tmp" "$d/ssh"
ssh=/usr/bin/ssh
{ echo "$ssh"; ldd "$ssh" | awk '{ for(i=1;i<=NF;i++)if($i ~ /^\//)print $i }'; } | while read -r f; do
 install -D -m 0755 "$f" "$d$f"
done
find "$d" -type d -exec chmod 0755 {} +
echo 'link:x:10245:10245:Gateway link:/tmp:/bin/false' >"$d/etc/passwd"
echo 'link:x:10245:' >"$d/etc/group"
echo 'hosts: files dns' >"$d/etc/nsswitch.conf"
chmod 0644 "$d"/etc/{passwd,group,nsswitch.conf}
tar -C "$d" -cf - . | docker import -c 'USER 10245:10245' -c 'ENTRYPOINT ["/usr/bin/ssh"]' - newapi-p40-ssh:local-1
if [[ "$d" == /opt/newapi-gateway/p40/.build.?????? ]]; then rm -rf -- "$d"; fi
docker run --rm --network none --pull never --read-only --cap-drop ALL newapi-p40-ssh:local-1 -V
