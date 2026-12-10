# lib/report.awk — 4.5.0. Превращает вывод ядра (THREAT/QMOV/DONE) в отчёт.
# Режимы (-v mode=): json — полный отчёт, jsonl — строка аудита, gate — число
# находок не ниже порога (-v failon=low|medium|high|critical).
# Вход: файл вывода ядра; -v pathfile= — файл со списком путей сканирования.

function esc(s,   o, i, c) {
  o = ""
  for (i = 1; i <= length(s); i++) {
    c = substr(s, i, 1)
    if (c == "\\") o = o "\\\\"
    else if (c == "\"") o = o "\\\""
    else if (c == "\t") o = o "\\t"
    else if (c == "\r") o = o "\\r"
    else if (c == "\n") o = o "\\n"
    else o = o c
  }
  return o
}

function rank(s) {
  if (s == "low") return 1
  if (s == "medium") return 2
  if (s == "high") return 3
  if (s == "critical") return 4
  return 0
}

BEGIN {
  FS = "\t"
  n = 0; scanned = 0; skipped = 0; secs = 0; threats = 0; nq = 0; core = "?"
  if (pathfile != "") {
    while ((getline l < pathfile) > 0) {
      if (l == "") continue
      np++; P[np] = l
    }
    close(pathfile)
  }
}

$1 == "ERR" {
  nerr++
  next
}

$1 == "THREAT" {
  n++
  TP[n] = $2; TN[n] = $3; TS[n] = $4; TT[n] = $5
  d = ""
  for (i = 6; i <= NF; i++) d = d (i > 6 ? "\t" : "") $i
  TD[n] = d
  next
}

$1 == "QMOV" { Q[$2] = $3; nq++; next }

$1 == "DONE" {
  for (i = 2; i <= NF; i++) {
    split($i, kv, "=")
    k = kv[1]; v = kv[2]
    if (k == "scanned") scanned += v + 0
    else if (k == "skipped") skipped += v + 0
    else if (k == "seconds") secs += v + 0
    else if (k == "threats") threats += v + 0
    else if (k == "core" && v != "") core = v
  }
  next
}

END {
  if (threats == 0 && n > 0) threats = n
  if (threats < n) threats = n

  if (mode == "gate") {
    g = 0
    for (i = 1; i <= n; i++) if (rank(TS[i]) >= rank(failon)) g++
    printf "%d\n", g
    exit 0
  }

  for (i = 1; i <= n; i++) SV[TS[i]]++

  if (mode == "jsonl") {
    printf "{\"ts\":\"%s\",\"version\":\"%s\",\"core\":\"%s\",\"paths\":[", esc(ts), esc(ver), esc(core)
    for (i = 1; i <= np; i++) printf "%s\"%s\"", (i > 1 ? "," : ""), esc(P[i])
    printf "],\"scanned\":%d,\"skipped\":%d,\"threats\":%d,\"quarantined\":%d,\"errors\":%d,\"by_severity\":{\"critical\":%d,\"high\":%d,\"medium\":%d,\"low\":%d},\"seconds\":%.3f}\n", \
      scanned, skipped, threats, nq, nerr, SV["critical"], SV["high"], SV["medium"], SV["low"], secs
    exit 0
  }

  printf "{\"tool\":\"shav\",\"version\":\"%s\",\"core\":\"%s\",", esc(ver), esc(core)
  printf "\"paths\":["
  for (i = 1; i <= np; i++) printf "%s\"%s\"", (i > 1 ? "," : ""), esc(P[i])
  printf "],"
  printf "\"scanned\":%d,\"skipped\":%d,\"threats\":%d,\"quarantined\":%d,\"errors\":%d,\"seconds\":%.3f,", \
    scanned, skipped, threats, nq, nerr, secs
  printf "\"coverage\":{\"input\":%d,\"checked\":%d,\"skipped\":%d,\"errors\":%d},", \
    np, scanned, skipped, nerr
  printf "\"by_severity\":{\"critical\":%d,\"high\":%d,\"medium\":%d,\"low\":%d},", \
    SV["critical"], SV["high"], SV["medium"], SV["low"]
  printf "\"findings\":["
  for (i = 1; i <= n; i++) {
    printf "%s{\"path\":\"%s\",\"name\":\"%s\",\"severity\":\"%s\",\"type\":\"%s\",\"detail\":\"%s\"", \
      (i > 1 ? "," : ""), esc(TP[i]), esc(TN[i]), esc(TS[i]), esc(TT[i]), esc(TD[i])
    if (TP[i] in Q) printf ",\"quarantine_id\":\"%s\"", esc(Q[TP[i]])
    printf "}"
  }
  printf "],\"ok\":%s}\n", (threats > 0 || nerr > 0 ? "false" : "true")
}
