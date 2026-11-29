#!/usr/bin/env bash
# Live view of the local models for a demo: what is listening (127.0.0.1 only), Wi-Fi state, then every model call.
#   scripts/watch_local.sh
set -uo pipefail
cd "$(dirname "$0")/.."
B=$'\e[1m'; D=$'\e[2m'; O=$'\e[38;5;209m'; G=$'\e[38;5;114m'; C=$'\e[38;5;117m'; R=$'\e[0m'

echo "${B}Hindsight: local models on this Mac${R}"
wifi=$(networksetup -getairportpower en0 2>/dev/null | awk '{print $NF}')
echo "Wi-Fi: ${B}${wifi:-unknown}${R}"
echo
echo "${B}Listening model servers${R} ${D}(address : port, process)${R}"
for port in 8080 8082 8765; do
  lsof -nP -iTCP:$port -sTCP:LISTEN 2>/dev/null | awk -v p=$port 'NR>1 {
    name = (p == 8080 ? "reviewer (fine-tuned 4B/2B)" : p == 8082 ? "Ask SQL model (fine-tuned 0.8B)" : "dashboard")
    printf "  %-22s %s\n", $9, name; exit }'
done
echo "${D}  127.0.0.1 = reachable only from this machine${R}"
echo
echo "${B}Model calls${R} ${D}(Ctrl+C to stop)${R}"

touch logs/tuned-server.log logs/sql-server.log logs/ask.jsonl
{
  tail -n 0 -F logs/tuned-server.log 2>/dev/null | sed -u 's/^/reviewer|/' &
  tail -n 0 -F logs/sql-server.log 2>/dev/null | sed -u 's/^/sql|/' &
  tail -n 0 -F logs/ask.jsonl 2>/dev/null | sed -u 's/^/ask|/' &
  trap 'kill $(jobs -p) 2>/dev/null' EXIT INT TERM
  wait
} | while IFS= read -r raw; do
  src=${raw%%|*}; line=${raw#*|}
  ts=$(date +%H:%M:%S)
  if [ "$src" = ask ]; then
    q=$(printf '%s' "$line" | python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); print(d.get("question",""))' 2>/dev/null)
    sql=$(printf '%s' "$line" | python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); print(d.get("sql",""))' 2>/dev/null)
    step=$(printf '%s' "$line" | python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); print(d.get("step",""), d.get("seconds",""))' 2>/dev/null)
    echo "  ${D}$ts${R} ${C}[Ask 0.8B]${R}  \"$q\""
    [ -n "$sql" ] && echo "             ${D}SQL:${R} $sql"
    echo "             ${D}-> $step s${R}"
  elif [[ "$line" == *"POST /v1/chat/completions"* ]]; then
    if [ "$src" = reviewer ]; then
      echo "  ${D}$ts${R} ${O}[Reviewer]${R}  call from $(echo "$line" | awk '{print $1}') -> reviewing a day on 127.0.0.1:8080"
    else
      echo "  ${D}$ts${R} ${C}[SQL model]${R} call from $(echo "$line" | awk '{print $1}') -> writing a query on 127.0.0.1:8082"
    fi
  elif [[ "$line" == *"Prompt processing progress"* ]] && [ "$src" = reviewer ]; then
    n=$(echo "$line" | grep -o '[0-9]*/[0-9]*$'); [ "${n%%/*}" = "${n##*/}" ] && echo "             ${D}read $n prompt tokens, generating…${R}"
  fi
done
