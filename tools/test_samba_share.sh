#!/usr/bin/env bash
# Run on the disposable hosted Linux runner after installing samba and cifs-utils.
set -euo pipefail

# The Samba guest account must be able to traverse the mount's backing path.
base=$(mktemp -d /tmp/dafree-smb.XXXXXX)
mount_dir="$base/scan/mount"
launcher=
port=1445
cleanup() {
  status=$?
  trap - EXIT
  if findmnt --noheadings --mountpoint "$mount_dir" >/dev/null; then
    if ! timeout --kill-after=5s 15s sudo -n umount "$mount_dir"; then
      echo 'Could not unmount SMB fixture' >&2
      status=1
      sudo -n umount --lazy "$mount_dir" || true
    fi
  fi
  if [[ -s "$base/run/launcher.pid" ]]; then
    read -r pid < "$base/run/launcher.pid"
    if [[ "$pid" =~ ^[1-9][0-9]*$ ]] &&
        read -r group session < <(ps -o pgid=,sid= -p "$pid") &&
        [[ "$group" == "$pid" && "$session" == "$pid" ]]; then
      # setsid created a process group exclusively for this fixture.
      sudo -n kill -TERM -- "-$pid" || true
      for _ in {1..50}; do
        if ! sudo -n kill -0 -- "-$pid" 2>/dev/null; then break; fi
        sleep 0.1
      done
      if sudo -n kill -0 -- "-$pid" 2>/dev/null; then
        sudo -n kill -KILL -- "-$pid" || true
      fi
    fi
  fi
  if [[ -n "$launcher" ]]; then
    for _ in {1..50}; do
      if ! sudo -n kill -0 "$launcher" 2>/dev/null; then break; fi
      sleep 0.1
    done
    if sudo -n kill -0 "$launcher" 2>/dev/null; then
      echo 'Samba fixture launcher did not exit' >&2
      status=1
    else
      wait "$launcher" || true
    fi
  fi
  if (( status != 0 )); then
    for log in "$base/smbd.log" "$base/samba.log"; do
      if [[ -e "$log" ]]; then sudo -n tail -n 100 "$log"; fi
    done
  fi
  if ! findmnt --noheadings --mountpoint "$mount_dir" >/dev/null; then
    sudo -n rm -rf --one-file-system -- "$base"
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

chmod 711 "$base"
mkdir -p "$base"/{share,scan/mount}
printf x > "$base/scan/local"
mkdir -m 700 "$base"/{run,private,state,cache,lock,rpc}
# Construct the directory name independently of the runner's shell locale.
nested=$(printf 'r\303\251pertoire')
mkdir "$base/share/$nested"
chmod 755 "$base/share" "$base/share/$nested"
printf abc > "$base/share/original"
ln "$base/share/original" "$base/share/link"
printf 12345 > "$base/share/$nested/file"
chmod 644 "$base/share/original" "$base/share/$nested/file"
cat > "$base/smb.conf" <<EOF
[global]
  server role = standalone server
  interfaces = 127.0.0.1
  bind interfaces only = yes
  hosts allow = 127.0.0.1
  smb ports = $port
  server min protocol = SMB3_11
  map to guest = Bad User
  pid directory = $base/run
  private dir = $base/private
  state directory = $base/state
  cache directory = $base/cache
  lock directory = $base/lock
  ncalrpc dir = $base/rpc
  log file = $base/samba.log
  disable spoolss = yes
  load printers = no
  printing = bsd
  printcap name = /dev/null
[fixture]
  path = $base/share
  guest ok = yes
  read only = yes
EOF
sudo -n setsid --wait sh -c 'printf "%s\n" "$$" > "$1"; shift; exec smbd "$@"' sh \
  "$base/run/launcher.pid" --foreground --no-process-group --configfile "$base/smb.conf" \
  > "$base/smbd.log" 2>&1 &
launcher=$!
ready=
for _ in {1..100}; do
  if [[ -s "$base/run/launcher.pid" ]]; then
    read -r pid < "$base/run/launcher.pid"
    # Confirm that our process owns the listener before attempting the mount.
    if sudo -n ss -Hltnp "sport = :$port" | awk -v addr="127.0.0.1:$port" -v pid="$pid" \
        '$4 == addr && index($0, "pid=" pid ",") { found = 1 } END { exit !found }'; then
      ready=1
      break
    fi
  fi
  sleep 0.1
done
if [[ -z "$ready" ]]; then
  echo 'Samba fixture did not start on loopback' >&2
  exit 1
fi

for identity in noserverino serverino; do
  mount_started=$(date '+%Y-%m-%d %H:%M:%S')
  timeout --kill-after=5s 30s sudo -n mount -t cifs //127.0.0.1/fixture "$mount_dir" \
    -o "guest,username=dafree_fixture_guest,vers=3.1.1,port=$port,$identity,iocharset=utf8,soft,ro,uid=$(id -u),gid=$(id -g)" || {
    mount_status=$?
    timeout --kill-after=2s 8s sudo -n journalctl --kernel --since "$mount_started" \
      --grep='CIFS|SMB' --lines=30 --no-pager || true
    exit "$mount_status"
  }
  options=$(findmnt --noheadings --output OPTIONS --mountpoint "$mount_dir")
  case ",$options," in
    *,serverino,*) measured=serverino ;;
    *) measured=noserverino ;;
  esac
  if [[ "$measured" != "$identity" ]]; then
    echo "Requested $identity, but the kernel reports $options" >&2
    exit 1
  fi
  DAFREE_TEST_SMB_MOUNT="$mount_dir" DAFREE_TEST_SMB_INODE_MODE="$identity" \
    python -m pytest tests/integration/test_network.py -q -o timeout=45
  timeout --kill-after=5s 15s sudo -n umount "$mount_dir"
done
