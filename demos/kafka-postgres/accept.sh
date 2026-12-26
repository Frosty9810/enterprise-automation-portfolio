#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="${PG_BIN:-/usr/lib/postgresql/18/bin}:$PATH"
work=$(mktemp -d /tmp/event-recovery.XXXXXXXX)
broker=
cleanup() {
    status=$?
    trap - EXIT
    set +e
    if [[ -n $broker ]]; then
        kill "$broker" 2>/dev/null
        wait "$broker"
    fi
    if [[ -f $work/db/postmaster.pid ]]; then
        pg_ctl -D "$work/db" -m fast -w stop || exit 1
    fi
    if (( status )) && compgen -G "$work/*.log" >/dev/null; then
        tail -30 "$work"/*.log
    fi
    rm -rf "$work"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

name=kafka_2.13-3.9.1
archive=${KAFKA_ARCHIVE:-$work/$name.tgz}
if [[ -z ${KAFKA_ARCHIVE:-} ]]; then
    curl -fsSL "https://archive.apache.org/dist/kafka/3.9.1/$name.tgz" -o "$archive"
fi
digest=1ea204ba73411737a275429ca976d440f007ff0957b90b19be41dc5a4bae52617267769be9f0b5791714d0b3c4c760605bd426faea39edd90763585523fa2cfe
printf '%s  %s\n' "$digest" "$archive" | sha512sum -c -
tar -xzf "$archive" -C "$work"
bin=$work/$name/bin
initdb -D "$work/db" -U demo --no-locale -E UTF8 --auth-local=trust --auth-host=reject >/dev/null
pg_ctl -D "$work/db" -l "$work/postgres.log" -o "-k $work -h ''" -w start

cat > "$work/server.properties" <<CONFIG
process.roles=broker,controller
node.id=1
controller.quorum.voters=1@127.0.0.1:19093
listeners=PLAINTEXT://127.0.0.1:19092,CONTROLLER://127.0.0.1:19093
advertised.listeners=PLAINTEXT://127.0.0.1:19092
controller.listener.names=CONTROLLER
listener.security.protocol.map=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT
log.dirs=$work/data
offsets.topic.replication.factor=1
offsets.topic.num.partitions=1
group.initial.rebalance.delay.ms=0
auto.create.topics.enable=false
CONFIG
export KAFKA_HEAP_OPTS="-Xms256m -Xmx512m"
"$bin/kafka-storage.sh" format -t "$("$bin/kafka-storage.sh" random-uuid)" -c "$work/server.properties"
"$bin/kafka-server-start.sh" "$work/server.properties" > "$work/kafka.log" 2>&1 &
broker=$!
for _ in {1..60}; do
    kill -0 "$broker"
    if grep -q 'Kafka Server started' "$work/kafka.log"; then
        timeout 120 uv run --no-project recovery.py "$work"
        exit 0
    fi
    sleep 1
done
exit 1
