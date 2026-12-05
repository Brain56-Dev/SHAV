// core-cpp/core.cpp — shav 2.5.1: нативное ядро (C++17, только stdlib)
// Компоненты: sha256, база сигнатур (hash/regex/name), сканер, карантин, selftest.
// Протокол вывода (теги, разделитель \t):
//   DB  total=N hash=H regex=R name=F
//   THREAT  <path>  <Name>  <sev>  <type>  <detail>
//   QMOV <orig> <id>   |  QRES <path>  |  QITEM <id> <orig> <name> <date>  |  QPURGE <n>
//   DBADD <name>  |  DBSKIP <name>
//   SKIP <path> <reason>   (только при --progress)
//   PROG <path>            (только при --progress)
//   DONE scanned=N skipped=M threats=K seconds=S core=cpp
//   SELFTEST <case> ok|fail / SELFTEST RESULT OK|FAIL
// Коды возврата: 0 — чисто, 1 — найдены угрозы, 2 — ошибка.

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <regex>
#include <sstream>
#include <string>
#include <sys/stat.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>
#include <unordered_map>
#include <vector>

namespace fs = std::filesystem;

#include <cmath>
#include <cctype>
#include <cstdio>

// ---------------------------------------------------------------- sha256
static const uint32_t SHA_K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
    0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
    0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
    0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
    0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
    0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
    0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

struct Sha256 {
  uint32_t h[8];
  uint64_t len = 0;
  unsigned char buf[64];
  size_t bl = 0;

  Sha256() { reset(); }
  void reset() {
    static const uint32_t H0[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                   0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    memcpy(h, H0, sizeof(h));
    len = 0;
    bl = 0;
  }
  void transform(const unsigned char *p) {
    uint32_t w[64];
    for (int i = 0; i < 16; i++)
      w[i] = (uint32_t(p[4 * i]) << 24) | (uint32_t(p[4 * i + 1]) << 16) |
             (uint32_t(p[4 * i + 2]) << 8) | uint32_t(p[4 * i + 3]);
    for (int i = 16; i < 64; i++) {
      uint32_t s0 = ((w[i - 15] >> 7) | (w[i - 15] << 25)) ^
                    ((w[i - 15] >> 18) | (w[i - 15] << 14)) ^ (w[i - 15] >> 3);
      uint32_t s1 = ((w[i - 2] >> 17) | (w[i - 2] << 15)) ^
                    ((w[i - 2] >> 19) | (w[i - 2] << 13)) ^ (w[i - 2] >> 10);
      w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], b = h[1], c = h[2], d = h[3];
    uint32_t e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; i++) {
      uint32_t S1 = ((e >> 6) | (e << 26)) ^ ((e >> 11) | (e << 21)) ^
                    ((e >> 25) | (e << 7));
      uint32_t ch = (e & f) ^ (~e & g);
      uint32_t t1 = hh + S1 + ch + SHA_K[i] + w[i];
      uint32_t S0 = ((a >> 2) | (a << 30)) ^ ((a >> 13) | (a << 19)) ^
                    ((a >> 22) | (a << 10));
      uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
      uint32_t t2 = S0 + maj;
      hh = g; g = f; f = e; e = d + t1;
      d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d;
    h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
  }
  void update(const unsigned char *p, size_t n) {
    len += n;
    while (n) {
      size_t t = 64 - bl;
      if (t > n) t = n;
      memcpy(buf + bl, p, t);
      bl += t; p += t; n -= t;
      if (bl == 64) { transform(buf); bl = 0; }
    }
  }
  std::string hex() {
    uint64_t bits = len * 8;
    unsigned char pad = 0x80, z = 0;
    update(&pad, 1);
    while (bl != 56) update(&z, 1);
    unsigned char lb[8];
    for (int i = 0; i < 8; i++) lb[i] = (unsigned char)((bits >> (56 - 8 * i)) & 0xff);
    memcpy(buf + 56, lb, 8);
    bl = 64;
    transform(buf);
    bl = 0;
    char out[65];
    for (int i = 0; i < 8; i++) snprintf(out + i * 8, 9, "%08x", h[i]);
    return std::string(out, 64);
  }
};

static std::string sha256_bytes(const unsigned char *p, size_t n) {
  Sha256 s;
  s.update(p, n);
  return s.hex();
}

static std::string sha256_file(const std::string &path, uint64_t cap, bool &ok) {
  std::ifstream in(path, std::ios::binary);
  if (!in) { ok = false; return ""; }
  Sha256 s;
  char chunk[65536];
  uint64_t total = 0;
  while (in) {
    in.read(chunk, sizeof(chunk));
    std::streamsize got = in.gcount();
    if (got <= 0) break;
    if (cap && total + uint64_t(got) > cap) {
      s.update((unsigned char *)chunk, size_t(cap - total));
      total = cap;
      break;
    }
    s.update((unsigned char *)chunk, size_t(got));
    total += uint64_t(got);
  }
  ok = true;
  return s.hex();
}

// ---------------------------------------------------------------- утилиты
static std::string now_utc() {
  time_t t = time(nullptr);
  struct tm g;
  gmtime_r(&t, &g);
  char b[32];
  strftime(b, sizeof(b), "%Y-%m-%d %H:%M:%S", &g);
  return b;
}

static std::string sanitize(const std::string &s) {
  std::string r;
  for (unsigned char c : s)
    r += ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
          (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-')
             ? char(c)
             : '_';
  if (r.empty()) r = "file";
  return r;
}

static void err_out(const std::string &msg) {
  std::cerr << "ERR\t" << msg << "\n";
}

static void to_lower(std::string &s) {
  std::transform(s.begin(), s.end(), s.begin(),
                 [](unsigned char c) { return char(tolower(c)); });
}

// POSIX-классы символов -> ECMAScript для std::regex
static std::string posix_to_ecma(const std::string &pat) {
  static const std::pair<const char *, const char *> tbl[] = {
      {"[[:space:]]", "[ \\t\\r\\n\\v\\f]"},
      {"[[:alpha:]]", "[A-Za-z]"},
      {"[[:digit:]]", "[0-9]"},
      {"[[:alnum:]]", "[0-9A-Za-z]"},
      {"[[:lower:]]", "[a-z]"},
      {"[[:upper:]]", "[A-Z]"},
      {"[[:xdigit:]]", "[0-9A-Fa-f]"},
  };
  std::string s = pat;
  for (auto &kv : tbl) {
    size_t pos;
    while ((pos = s.find(kv.first)) != std::string::npos)
      s.replace(pos, strlen(kv.first), kv.second);
  }
  return s;
}

// ---------------------------------------------------------------- база
struct Sig {
  char kind;              // 'R' — контент, 'F' — имя файла
  std::string pattern, name, sev;
  std::regex re;
};

static std::vector<Sig> g_content, g_name;
static std::unordered_map<std::string, std::pair<std::string, std::string>> g_hash;
static long g_total = 0;

static bool load_db(const std::string &path, std::string &err) {
  g_content.clear(); g_name.clear(); g_hash.clear(); g_total = 0;
  std::ifstream in(path);
  if (!in) { err = "не найден файл базы: " + path; return false; }
  std::string line;
    // формат: K|паттерн|Имя|sev — паттерн может содержать '|', поэтому
    // разбираем с концов: первый '|' отделяет тип, последние два — имя и severity
    while (std::getline(in, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    size_t st = line.find_first_not_of(" \t");
    if (st == std::string::npos || line[st] == '#') continue;
    size_t p1 = line.find('|');
    if (p1 == std::string::npos) continue;
    char kind = (char)toupper((unsigned char)line[0]);
    std::string rest = line.substr(p1 + 1);
    size_t p3 = rest.rfind('|');
    if (p3 == std::string::npos) continue;
    std::string sev = rest.substr(p3 + 1);
    std::string rest2 = rest.substr(0, p3);
    size_t p2 = rest2.rfind('|');
    if (p2 == std::string::npos) continue;
    std::string pat = rest2.substr(0, p2);
    std::string name = rest2.substr(p2 + 1);
    if (kind == 'H') {
      std::string key = pat;
      to_lower(key);
      if (key.size() != 64) continue;
      g_hash[key] = {name, sev};
      g_total++;
    } else if (kind == 'R' || kind == 'F') {
      Sig s;
      s.kind = kind; s.pattern = pat; s.name = name; s.sev = sev;
      try {
        s.re = std::regex(posix_to_ecma(pat), std::regex::ECMAScript);
      } catch (const std::regex_error &) {
        std::cerr << "ERR\tбитая сигнатура в базе: " << name << "\n";
        continue;
      }
      if (kind == 'R') g_content.push_back(s); else g_name.push_back(s);
      g_total++;
    }
  }
  return true;
}

static void print_db_line() {
  long nh = (long)g_hash.size(), nr = (long)g_content.size(), nf = (long)g_name.size();
  std::cout << "DB\ttotal=" << g_total << "\thash=" << nh
            << "\tregex=" << nr << "\tname=" << nf << "\n";
}

// ---------------------------------------------------------------- карантин
struct QuOpts { std::string qu_dir; };

static std::string manifest_path(const QuOpts &o) { return o.qu_dir + "/manifest.db"; }

static std::vector<std::vector<std::string>> manifest_read(const QuOpts &o) {
  std::vector<std::vector<std::string>> rows;
  std::ifstream in(manifest_path(o));
  std::string line;
  while (std::getline(in, line)) {
    if (line.empty()) continue;
    std::vector<std::string> f;
    std::stringstream ss(line);
    std::string cur;
    while (std::getline(ss, cur, '|')) f.push_back(cur);
    if (!f.empty()) rows.push_back(f);
  }
  return rows;
}

static void manifest_write(const QuOpts &o,
                           const std::vector<std::vector<std::string>> &rows) {
  std::ofstream out(manifest_path(o), std::ios::trunc);
  for (auto &r : rows) {
    for (size_t i = 0; i < r.size(); i++) {
      if (i) out << '|';
      out << r[i];
    }
    out << '\n';
  }
}

static bool quarantine_add(const std::string &f, const std::string &signame,
                           const QuOpts &o) {
  std::error_code ec;
  fs::create_directories(o.qu_dir, ec);
  std::string base = sanitize(fs::path(f).filename().string());
  std::string id = std::to_string((long long)time(nullptr)) + "-" + base;
  std::string dst = o.qu_dir + "/" + id;
  int n = 0;
  while (fs::exists(dst, ec)) {
    char suf[16];
    snprintf(suf, sizeof(suf), "_%d", ++n);
    id = std::to_string((long long)time(nullptr)) + "-" + base + suf;
    dst = o.qu_dir + "/" + id;
  }
  fs::rename(f, dst, ec);
  if (ec) {
    if (!fs::copy_file(f, dst, fs::copy_options::none, ec) || ec) {
      err_out("не удалось поместить в карантин: " + f);
      return false;
    }
    fs::remove(f, ec);
  }
  ::chmod(dst.c_str(), 0);
  std::ofstream mf(manifest_path(o), std::ios::app);
  mf << id << '|' << f << '|' << signame << '|' << now_utc() << '\n';
  std::cout << "QMOV\t" << f << "\t" << id << "\n";
  return true;
}

// ---------------------------------------------------------------- сканер
struct Threat {
  std::string path, name, sev, type, detail;
};

struct Options {
  std::string db = "db/signatures.db";
  std::string qu_dir = "var/quarantine";
  bool quarantine = false;
  bool progress = false;
  uint64_t max_bytes = 200ull * 1024 * 1024;
  uint64_t regex_bytes = 512ull * 1024;
};

static bool path_excluded(const std::string &p, const Options &o) {
  std::string qdir = o.qu_dir;
  if (!qdir.empty() && qdir.back() == '/') qdir.pop_back();
  return p.rfind(qdir, 0) == 0;
}

static void emit(const Threat &t) {
  std::cout << "THREAT\t" << t.path << "\t" << t.name << "\t" << t.sev
            << "\t" << t.type << "\t" << t.detail << "\n";
}

// ==== FORGE: модули ядра (флаги выставляет tools/coreforge.py) ====
static const bool MOD_HASH = true;      // sha256-сигнатуры (H|)
static const bool MOD_REGEX = true;     // regex по содержимому (R|)
static const bool MOD_NAME = true;      // regex по имени (F|)
static const bool MOD_PROGRESS = true;  // PROG/SKIP для TUI
static const bool MOD_ENTROPY = true;   // эвристика энтропии
static const bool MOD_ELF = true;       // ELF-сегменты W+X
static const bool MOD_DBL = true;       // двойное расширение

// Энтропия Шеннона первых 256 КиБ (0..8): >=7.2 — подозрительно, >=7.5 — упаковщик.
static double entropy_head(const std::string &path) {
  std::ifstream f(path, std::ios::binary);
  if (!f) return 0.0;
  std::string b(256 * 1024, '\0');
  f.read(&b[0], std::streamsize(b.size()));
  size_t n = size_t(f.gcount());
  if (n < 4096) return 0.0;
  uint64_t hist[256] = {0};
  for (size_t i = 0; i < n; i++) hist[(unsigned char)b[i]]++;
  double H = 0.0, N = double(n);
  for (int i = 0; i < 256; i++)
    if (hist[i]) { double p = double(hist[i]) / N; H -= p * std::log2(p); }
  return H;
}

// ELF с PT_LOAD W+X — признак упаковщика/инжекта. 1 да, 0 нет, -1 не ELF.
static int elf_wx(const std::string &path) {
  std::ifstream f(path, std::ios::binary);
  if (!f) return -1;
  std::string h(1024 * 1024, '\0');
  f.read(&h[0], std::streamsize(h.size()));
  h.resize(size_t(f.gcount()));
  if (h.size() < 52 || h.compare(0, 4, "\x7f" "ELF", 4) != 0) return -1;
  auto rd = [&](size_t off, size_t len) -> uint64_t {
    if (off + len > h.size()) return ~(uint64_t)0;
    uint64_t v = 0;
    for (size_t i = 0; i < len; i++) v = (v << 8) | (unsigned char)h[off + i];
    return v;
  };
  bool is64 = (unsigned char)h[4] == 2;
  uint64_t phoff, phes, phn;
  if (is64) { phoff = rd(0x20, 8); phes = rd(0x36, 2); phn = rd(0x38, 2); }
  else      { phoff = rd(0x1C, 4); phes = rd(0x2A, 2); phn = rd(0x2C, 2); }
  if (!phn || phn > 96 || !phes) return -1;
  for (uint64_t i = 0; i < phn; i++) {
    uint64_t b = phoff + i * phes;
    uint64_t t = rd(b, 4);
    if (t == ~(uint64_t)0) return -1;
    if (t != 1) continue;                      // PT_LOAD
    uint64_t fl = is64 ? rd(b + 4, 4) : rd(b + 24, 4);
    if (fl == ~(uint64_t)0) return -1;
    if ((fl & 1) && (fl & 2)) return 1;        // X и W одновременно
  }
  return 0;
}

// Двойное расширение: photo.jpg.exe -> true (социальная инженерия).
static bool is_double_ext(const std::string &name) {
  std::string low;
  for (char c : name) low.push_back(char(std::tolower((unsigned char)c)));
  size_t p1 = low.rfind('.');
  if (p1 == std::string::npos) return false;
  std::string ext = low.substr(p1 + 1);
  static const char *EXEC[] = {"exe","scr","com","pif","bat","cmd","js","jse","vbs","vbe","ps1"};
  static const char *SAFE[] = {"jpg","jpeg","png","gif","bmp","webp","pdf","txt","doc","docx",
                               "xls","xlsx","ppt","pptx","mp3","mp4","avi","mkv"};
  bool isex = false;
  for (auto *e : EXEC) if (ext == e) isex = true;
  if (!isex) return false;
  size_t p2 = low.rfind('.', p1 - 1);
  if (p2 == std::string::npos) return false;
  std::string mid = low.substr(p2 + 1, p1 - p2 - 1);
  for (auto *x : SAFE) if (mid == x) return true;
  return false;
}

static int scan_file(const std::string &path, const Options &o, QuOpts &q) {
  if (MOD_PROGRESS && o.progress) std::cout << "PROG\t" << path << "\n";
  std::error_code ec;
  if (path_excluded(path, o)) return 0;
  uint64_t size = 0;
  {
    struct stat st;
    if (::stat(path.c_str(), &st) != 0 || !S_ISREG(st.st_mode)) return 0;
    size = (uint64_t)st.st_size;
  }
  int found = 0;
  if (size > o.max_bytes) {
    if (MOD_PROGRESS && o.progress) std::cout << "SKIP\t" << path << "\tкрупный файл (" << size << " байт)\n";
    return 0;
  }
  bool ok = false;
  std::string hex = sha256_file(path, o.max_bytes, ok);
  if (!ok) {
    if (MOD_PROGRESS && o.progress) std::cout << "SKIP\t" << path << "\tне читается\n";
    return 0;
  }
  if (MOD_HASH) {
    auto it = g_hash.find(hex);
    if (it != g_hash.end()) {
      emit({path, it->second.first, it->second.second, "hash", hex});
      found++;
    }
  }
  // содержимое (первые regex_bytes)
  std::ifstream in(path, std::ios::binary);
  std::string buf;
  if (in) {
    buf.resize(o.regex_bytes);
    in.read(&buf[0], std::streamsize(buf.size()));
    buf.resize(size_t(std::max<std::streamsize>(0, in.gcount())));
    if (MOD_REGEX) for (auto &s : g_content) {
      if (std::regex_search(buf, s.re)) {
        emit({path, s.name, s.sev, "content", s.pattern});
        found++;
      }
    }
  }
  // имя файла
  std::string base = fs::path(path).filename().string();
  if (MOD_NAME) for (auto &s : g_name) {
    if (std::regex_search(base, s.re)) {
      emit({path, s.name, s.sev, "name", s.pattern});
      found++;
    }
  }
  // --- эвристики: только если сигнатуры молчат ---
  if (found == 0) {
    if (MOD_DBL && is_double_ext(base)) {
      emit({path, "Heuristic.Double-Ext", "low", "heuristic", "двойное расширение"});
      found++;
    }
    if (MOD_ELF && elf_wx(path) == 1) {
      emit({path, "Heuristic.ELF-WX", "medium", "heuristic", "сегмент W+X"});
      found++;
    }
    if (MOD_ENTROPY) {
      double e = entropy_head(path);
      if (e >= 7.5) {
        char det[32]; snprintf(det, sizeof det, "энтропия %.2f", e);
        emit({path, "Heuristic.Packed", "medium", "heuristic", det});
        found++;
      } else if (e >= 7.2) {
        char det[32]; snprintf(det, sizeof det, "энтропия %.2f", e);
        emit({path, "Heuristic.High-Entropy", "low", "heuristic", det});
        found++;
      }
    }
  }
  if (found && o.quarantine) {
    // имя угрозы для манифеста берём из последней находки
    Threat last{path, "unknown", "", "", ""};
    // упрощённо: повторный поиск по hex
    auto it2 = g_hash.find(hex);
    if (it2 != g_hash.end()) last = {path, it2->second.first, "", "", ""};
    else if (!g_content.empty()) last = {path, g_content[0].name, "", "", ""};
    if (quarantine_add(path, last.name, q)) found = found; // mv уже сделан
  }
  return found;
}

struct Stats { long scanned = 0, skipped = 0, threats = 0; };

static Stats scan_path(const std::string &target, const Options &o) {
  QuOpts q{o.qu_dir};
  Stats st;
  std::error_code ec;
  fs::path p(target);
  if (fs::is_regular_file(p, ec)) {
    st.scanned = 1;
    st.threats = scan_file(target, o, q);
    return st;
  }
  if (!fs::is_directory(p, ec)) {
    err_out("нет такого файла или папки: " + target);
    exit(2);
  }
  fs::recursive_directory_iterator it(p, fs::directory_options::skip_permission_denied, ec), end;
  while (!ec && it != end) {
    const fs::directory_entry e = *it;
    std::error_code ec2;
    if (e.is_symlink(ec2) || ec2) {
      st.skipped++;
      if (MOD_PROGRESS && o.progress) std::cout << "SKIP\t" << e.path().string() << "\tсимвольная ссылка\n";
    } else if (e.is_directory(ec2)) {
      if (path_excluded(e.path().string(), o)) it.disable_recursion_pending();
    } else if (e.is_regular_file(ec2)) {
      st.scanned++;
      st.threats += scan_file(e.path().string(), o, q);
    }
    it.increment(ec);
    if (ec) { st.skipped++; break; }
  }
  return st;
}

// ---------------------------------------------------------------- selftest
static bool write_file_str(const std::string &path, const std::string &data) {
  std::ofstream o(path, std::ios::binary);
  if (!o) return false;
  o << data;
  return true;
}

static const char *EICAR =
    "X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*";

static int selftest(const Options &o) {
  std::string err;
  int fails = 0;
  auto rep = [&](const std::string &what, bool ok) {
    std::cout << "SELFTEST\t" << what << "\t" << (ok ? "ok" : "fail") << "\n";
    if (!ok) fails++;
  };
  rep("sha256-empty", sha256_bytes(nullptr, 0) ==
                          "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
  rep("sha256-abc", sha256_bytes((const unsigned char *)"abc", 3) ==
                        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  rep("sha256-eicar", sha256_bytes((const unsigned char *)EICAR, strlen(EICAR)) ==
                          "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f");
  if (!load_db(o.db, err)) { err_out(err); return 2; }
  rep("db-load", g_total >= 3);

  char tpl[] = "/tmp/shav-selftest.XXXXXX";
  if (!mkdtemp(tpl)) { err_out("mkdtemp"); return 2; }
  std::string dir = tpl;
  write_file_str(dir + "/eicar.com", EICAR);
  write_file_str(dir + "/demo.bin", "shav-demo-threat");
  write_file_str(dir + "/clean.txt", "привет, мир\n");

  Options so = o;
  so.quarantine = false;
  Stats st = scan_path(dir, so);
  rep("scan-threats", st.threats >= 3);
  char tpl2[] = "/tmp/shav-clean.XXXXXX";
  if (mkdtemp(tpl2)) {
    write_file_str(std::string(tpl2) + "/ok.txt", "обычный текст");
    Stats s2 = scan_path(tpl2, so);
    rep("scan-clean", s2.threats == 0);
    std::error_code ec2;
    fs::remove_all(tpl2, ec2);
  }
  std::error_code ec3;
  fs::remove_all(dir, ec3);
  std::cout << "SELFTEST\tRESULT\t" << (fails ? "FAIL" : "OK") << "\n";
  return fails ? 1 : 0;
}

// ---------------------------------------------------------------- команды
static void db_info(const Options &o) {
  std::string err;
  if (!load_db(o.db, err)) { err_out(err); exit(2); }
  print_db_line();
}

static void db_add_hash(const std::vector<std::string> &pos, const Options &o) {
  if (pos.size() < 3) { err_out("db add-hash <файл> <Имя> <low|medium|high|critical>"); exit(2); }
  bool ok = false;
  std::string hex = sha256_file(pos[0], 0, ok);
  if (!ok) { err_out("не читается файл: " + pos[0]); exit(2); }
  std::string newline = "H|" + hex + "|" + pos[1] + "|" + pos[2] + "\n";
  std::ifstream in(o.db);
  std::string line;
  while (std::getline(in, line))
    if (line == newline.substr(0, newline.size() - 1)) {
      std::cout << "DBSKIP\t" << pos[1] << "\n";
      return;
    }
  std::ofstream out(o.db, std::ios::app);
  out << newline;
  std::cout << "DBADD\t" << pos[1] << "\n";
}

static void db_add_sig(const std::vector<std::string> &pos, const Options &o) {
  if (pos.size() < 3) { err_out("db add-sig <regex> <Имя> <low|medium|high|critical>"); exit(2); }
  try {
    std::regex re(posix_to_ecma(pos[0]), std::regex::ECMAScript);
    (void)re;
  } catch (const std::regex_error &) {
    err_out("некорректный regex: " + pos[0]);
    exit(2);
  }
  std::string newline = "R|" + pos[0] + "|" + pos[1] + "|" + pos[2] + "\n";
  std::ifstream in(o.db);
  std::string line;
  while (std::getline(in, line))
    if (line == newline.substr(0, newline.size() - 1)) {
      std::cout << "DBSKIP\t" << pos[1] << "\n";
      return;
    }
  std::ofstream out(o.db, std::ios::app);
  out << newline;
  std::cout << "DBADD\t" << pos[1] << "\n";
}

static void qu_list(const Options &o) {
  QuOpts q{o.qu_dir};
  for (auto &r : manifest_read(q)) {
    std::cout << "QITEM";
    for (auto &f : r) std::cout << "\t" << f;
    std::cout << "\n";
  }
}

static void qu_restore(const std::string &id, const Options &o) {
  QuOpts q{o.qu_dir};
  auto rows = manifest_read(q);
  std::string orig;
  for (auto &r : rows)
    if (r.size() >= 2 && r[0] == id) { orig = r[1]; break; }
  if (orig.empty()) { err_out("нет такого объекта в карантине: " + id); exit(2); }
  std::error_code ec;
  fs::create_directories(fs::path(orig).parent_path(), ec);
  std::string dst = orig;
  int n = 0;
  while (fs::exists(dst, ec)) {
    char suf[32];
    snprintf(suf, sizeof(suf), ".restored%d", ++n);
    dst = orig + suf;
  }
  ::chmod((o.qu_dir + "/" + id).c_str(), 0600);
  fs::rename(o.qu_dir + "/" + id, dst, ec);
  if (ec) {
    err_out("не удалось восстановить: " + ec.message());
    exit(2);
  }
  // убрать строку из манифеста
  std::vector<std::vector<std::string>> keep;
  for (auto &r : rows)
    if (!(r.size() >= 2 && r[0] == id)) keep.push_back(r);
  manifest_write(q, keep);
  std::cout << "QRES\t" << dst << "\n";
}

static void qu_purge(const Options &o) {
  QuOpts q{o.qu_dir};
  auto rows = manifest_read(q);
  long n = 0;
  std::error_code ec;
  for (auto &r : rows) {
    if (r.empty()) continue;
    fs::remove(o.qu_dir + "/" + r[0], ec);
    n++;
  }
  fs::remove(manifest_path(q), ec);
  std::cout << "QPURGE\t" << n << "\n";
}

int main(int argc, char **argv) {
  std::ios::sync_with_stdio(false);
  if (argc < 2) {
    err_out("укажите команду: scan|check|db|quarantine|selftest|version");
    return 2;
  }
  std::string cmd = argv[1];
  Options o;
  std::vector<std::string> pos;
  for (int i = 2; i < argc; i++) {
    std::string a = argv[i];
    if (a == "--db" && i + 1 < argc) o.db = argv[++i];
    else if (a == "--quar-dir" && i + 1 < argc) o.qu_dir = argv[++i];
    else if (a == "--max-mb" && i + 1 < argc) o.max_bytes = strtoull(argv[++i], nullptr, 10) * 1024 * 1024;
    else if (a == "--regex-kb" && i + 1 < argc) o.regex_bytes = strtoull(argv[++i], nullptr, 10) * 1024;
    else if (a == "--quarantine") o.quarantine = true;
    else if (a == "--progress") o.progress = true;
    else pos.push_back(a);
  }

  auto t0 = std::chrono::steady_clock::now();

  if (cmd == "version") {
    std::cout << "shav-forge-cpp 3.0.1\n";
    return 0;
  }
  if (cmd == "selftest") return selftest(o);
  if (cmd == "db") {
    if (pos.empty()) { err_out("db info|add-hash|add-sig"); return 2; }
    if (pos[0] == "info") { db_info(o); return 0; }
    if (pos[0] == "add-hash") { db_add_hash(std::vector<std::string>(pos.begin() + 1, pos.end()), o); return 0; }
    if (pos[0] == "add-sig") { db_add_sig(std::vector<std::string>(pos.begin() + 1, pos.end()), o); return 0; }
    err_out("неизвестная подкоманда db: " + pos[0]);
    return 2;
  }
  if (cmd == "quarantine") {
    if (pos.empty()) { err_out("quarantine list|restore <id>|purge"); return 2; }
    if (pos[0] == "list") { qu_list(o); return 0; }
    if (pos[0] == "restore") { if (pos.size() < 2) { err_out("quarantine restore <id>"); return 2; } qu_restore(pos[1], o); return 0; }
    if (pos[0] == "purge") { qu_purge(o); return 0; }
    err_out("неизвестная подкоманда quarantine: " + pos[0]);
    return 2;
  }
  if (cmd == "check") {
    if (pos.empty()) { err_out("check <файл>"); return 2; }
    std::string err;
    if (!load_db(o.db, err)) { err_out(err); return 2; }
    print_db_line();
    QuOpts q{o.qu_dir};
    Options co = o;
    co.quarantine = false;
    int t = scan_file(fs::absolute(pos[0]).string(), co, q);
    Stats st; st.scanned = 1; st.threats = t;
    double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::cout << "DONE\tscanned=" << st.scanned << "\tskipped=" << st.skipped
              << "\tthreats=" << st.threats << "\tseconds=" << sec << "\tcore=cpp\n";
    return t ? 1 : 0;
  }
  if (cmd == "scan") {
    if (pos.empty()) { err_out("scan <путь> [--quarantine]"); return 2; }
    std::string err;
    if (!load_db(o.db, err)) { err_out(err); return 2; }
    print_db_line();
    Stats st = scan_path(pos[0], o);
    double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::cout << "DONE\tscanned=" << st.scanned << "\tskipped=" << st.skipped
              << "\tthreats=" << st.threats << "\tseconds=" << sec << "\tcore=cpp\n";
    return st.threats ? 1 : 0;
  }
  err_out("неизвестная команда: " + cmd);
  return 2;
}
