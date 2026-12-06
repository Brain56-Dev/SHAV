// core-cpp/core.cpp — ядро БАЗЫ сигнатур shav-db 0.5.1 (C++17, только stdlib).
// Версия ядра своя и не совпадает с версией связки shav.
// Роль: проверка, статистика, дельты, дедуп базы. Сканом занимается ядро Rust (bin/shav-scan).
// Команды:
//   version
//   selftest [--db Ф]
//   verify <база>                  строки "E|<N>|<причина>" + итог "total=.. errors=.."
//   stats <база>                   "total=.. hash=.. regex=.. name=.. severity.. dup=.."
//   delta <старая> <новая> <out|-> строки "-старая" и "+новая" (порядок старой, затем новой)
//   apply <база> <дельта> <out>    применить дельту: удаления на местах, дополнения в конец
//   dedup <база> <out>             убрать точные дубли строк записей (первое вхождение остаётся)
#include <cctype>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>
#include <unordered_set>
#include <vector>
#include <unistd.h>

namespace {

bool is_rec(const std::string& s) {
  return s.size() >= 3 && (s[0]=='H' || s[0]=='R' || s[0]=='F') && s[1]=='|';
}

bool hex64(const std::string& s) {
  if (s.size() != 64) return false;
  for (unsigned char c : s) if (!std::isxdigit(c)) return false;
  return true;
}

bool sev_ok(const std::string& s) {
  return s=="low" || s=="medium" || s=="high" || s=="critical";
}

struct Report {
  long total=0, hash=0, regex=0, name=0, dup=0, errors=0;
  long sev_low=0, sev_medium=0, sev_high=0, sev_critical=0;
  std::vector<std::string> err;  // "N|причина"
};

Report scan_db(const std::string& path) {
  Report r;
  std::ifstream in(path);
  if (!in) { r.err.push_back("0|файл не читается: " + path); r.errors=1; return r; }
  std::string line;
  long n=0;
  std::unordered_set<std::string> seen;
  while (std::getline(in, line)) {
    n++;
    if (!line.empty() && line.back()=='\r') line.pop_back();
    if (line.empty() || line[0]=='#') continue;
    int bars=0;
    for (char c : line) if (c=='|') bars++;
    if (bars < 3) { r.err.push_back(std::to_string(n)+"|меньше четырёх полей"); continue; }
    // поля: тип|значение(может содержать '|')|имя|severity — резать справа
    size_t b1=line.find('|');
    size_t last=line.rfind('|');
    size_t prev=line.rfind('|', last-1);
    std::string t  = line.substr(0, b1);
    std::string v  = line.substr(b1+1, prev-b1-1);
    std::string nm = line.substr(prev+1, last-prev-1);
    std::string sv = line.substr(last+1);
    bool ok=true;
    if (t=="H") { if (hex64(v)) r.hash++; else { r.err.push_back(std::to_string(n)+"|H: не sha256-hex64"); ok=false; } }
    else if (t=="R") { if (!v.empty()) r.regex++; else { r.err.push_back(std::to_string(n)+"|R: пустой паттерн"); ok=false; } }
    else if (t=="F") { if (!v.empty()) r.name++; else { r.err.push_back(std::to_string(n)+"|F: пустой паттерн"); ok=false; } }
    else { r.err.push_back(std::to_string(n)+"|неизвестный тип '"+t+"'"); ok=false; }
    if (!sev_ok(sv)) { r.err.push_back(std::to_string(n)+"|неверная severity: "+sv); ok=false; }
    else if (sv=="low") r.sev_low++;
    else if (sv=="medium") r.sev_medium++;
    else if (sv=="high") r.sev_high++;
    else r.sev_critical++;
    if (nm.empty()) { r.err.push_back(std::to_string(n)+"|пустое имя сигнатуры"); ok=false; }
    if (ok) {
      r.total++;
      if (!seen.insert(line).second) r.dup++;
    }
  }
  r.errors = (long)r.err.size();
  return r;
}

std::vector<std::string> rec_lines(const std::string& path) {
  std::vector<std::string> out;
  std::ifstream in(path);
  std::string line;
  while (std::getline(in, line)) {
    if (!line.empty() && line.back()=='\r') line.pop_back();
    if (is_rec(line)) out.push_back(line);
  }
  return out;
}

bool write_lines(const std::string& path, const std::vector<std::string>& ls) {
  std::ofstream o(path);
  if (!o) return false;
  for (const auto& l : ls) o << l << "\n";
  return true;
}

bool wf(const std::string& path, const std::string& content) {
  std::ofstream o(path);
  if (!o) return false;
  o << content;
  return true;
}

void dedup_run(const std::string& in, const std::string& out, long& removed, long& kept) {
  std::ifstream f(in);
  std::ofstream o(out);
  std::unordered_set<std::string> seen;
  std::string l;
  removed=0; kept=0;
  while (std::getline(f, l)) {
    if (!l.empty() && l.back()=='\r') l.pop_back();
    if (is_rec(l)) {
      if (!seen.insert(l).second) { removed++; continue; }
    }
    o << l << "\n";
    kept++;
  }
}

int selftest() {
  int fails=0;
  auto rep=[&](const char* what, bool ok){
    std::printf("SELFTEST\t%s\t%s\n", what, ok ? "ok" : "fail");
    if (!ok) fails++;
  };

  rep("hex64-valid", hex64("275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f"));
  rep("hex64-short", !hex64("275a"));
  rep("sev-enum", sev_ok("high") && !sev_ok("hest"));

  std::string tdir="/tmp/shav-dbtest-" + std::to_string((long)::getpid());
  std::string bad_db=tdir+"/bad.db";
  std::string old_db=tdir+"/old.db", new_db=tdir+"/new.db";
  std::string d_file=tdir+"/d.delta", ap=tdir+"/applied.db";
  std::string dupdb=tdir+"/dup.db", ded=tdir+"/dedup.db";
  std::system(("mkdir -p " + tdir).c_str());

  wf(bad_db, std::string("H|короткий|Bad|high\n") + "R|ok|Fine|low\n" + "X|foo|Bar|low\n" + "H|275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f|EICAR|неверно\n");
  Report rb=scan_db(bad_db);
  rep("verify-catches", rb.errors==3 && rb.total==1);

  const std::string old_c=std::string("H|275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f|EICAR|high\n") + "R|webshell|Web|medium\n";
  const std::string new_c=std::string("H|275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f|EICAR|high\n") + "R|delta-payload|Delta|low\n";
  bool wrote = wf(old_db, old_c) && wf(new_db, new_c);

  bool delta_ok=false, apply_ok=false;
  if (wrote) {
    auto oldr=rec_lines(old_db), newr=rec_lines(new_db);
    std::unordered_set<std::string> os(oldr.begin(), oldr.end()), ns(newr.begin(), newr.end());
    std::vector<std::string> d;
    for (const auto& l : oldr) if (!ns.count(l)) d.push_back("-"+l);
    for (const auto& l : newr) if (!os.count(l)) d.push_back("+"+l);
    delta_ok = (d.size()==2) && write_lines(d_file, d);

    std::unordered_set<std::string> del;
    std::vector<std::string> add;
    {
      std::ifstream in(d_file);
      std::string l;
      while (std::getline(in, l)) {
        if (!l.empty() && l.back()=='\r') l.pop_back();
        if (l.size()>=2 && l[0]=='-') del.insert(l.substr(1));
        else if (l.size()>=2 && l[0]=='+') add.push_back(l.substr(1));
      }
    }
    std::vector<std::string> merged;
    {
      std::ifstream in(old_db);
      std::string l;
      while (std::getline(in, l)) {
        if (!l.empty() && l.back()=='\r') l.pop_back();
        if (del.count(l)) continue;
        merged.push_back(l);
      }
    }
    for (const auto& l : add) merged.push_back(l);
    write_lines(ap, merged);
    auto a=rec_lines(ap);
    apply_ok = (a.size()==newr.size());
    if (apply_ok) {
      std::unordered_set<std::string> as(a.begin(), a.end());
      for (const auto& l : newr) if (!as.count(l)) apply_ok=false;
    }
  }
  rep("delta-build", delta_ok);
  rep("delta-apply", apply_ok);

  long rm=0, kp=0;
  if (wf(dupdb, std::string("R|a|One|low\n") + "R|a|One|low\n" + "R|b|Two|high\n")) {
    dedup_run(dupdb, ded, rm, kp);
  }
  rep("dedup", rm==1 && kp==2);

  std::system(("rm -rf " + tdir).c_str());
  std::printf("SELFTEST\tRESULT\t%s\n", fails==0 ? "OK" : "FAIL");
  return fails==0 ? 0 : 1;
}

} // namespace

int main(int argc, char** argv) {
  if (argc < 2) {
    std::fprintf(stderr, "shav-db: укажи команду: version|selftest|verify|stats|delta|apply|dedup\n");
    return 2;
  }
  std::string cmd=argv[1];
  auto need=[&](int k){
    if (argc < 2+k) {
      std::fprintf(stderr, "shav-db %s: не хватает аргументов\n", cmd.c_str());
      std::exit(2);
    }
  };

  if (cmd=="version") { std::printf("shav-db 0.5.1\n"); return 0; }
  if (cmd=="selftest") return selftest();

  if (cmd=="verify") {
    need(1);
    Report r=scan_db(argv[2]);
    for (const auto& e : r.err) std::printf("E|%s\n", e.c_str());
    std::printf("total=%ld hash=%ld regex=%ld name=%ld errors=%ld\n", r.total, r.hash, r.regex, r.name, r.errors);
    return r.errors==0 ? 0 : 2;
  }

  if (cmd=="stats") {
    need(1);
    Report r=scan_db(argv[2]);
    std::printf("total=%ld hash=%ld regex=%ld name=%ld critical=%ld high=%ld medium=%ld low=%ld dup=%ld\n",
                r.total, r.hash, r.regex, r.name, r.sev_critical, r.sev_high, r.sev_medium, r.sev_low, r.dup);
    return 0;
  }

  if (cmd=="delta") {
    need(3);
    auto o=rec_lines(argv[2]), n=rec_lines(argv[3]);
    std::unordered_set<std::string> os(o.begin(), o.end()), ns(n.begin(), n.end());
    std::vector<std::string> d;
    for (const auto& l : o) if (!ns.count(l)) d.push_back("-"+l);
    for (const auto& l : n) if (!os.count(l)) d.push_back("+"+l);
    std::string out=argv[4];
    if (out=="-") {
      for (const auto& l : d) std::printf("%s\n", l.c_str());
    } else if (!write_lines(out, d)) {
      std::fprintf(stderr, "shav-db: не записан %s\n", out.c_str());
      return 2;
    }
    return 0;
  }

  if (cmd=="apply") {
    need(3);
    std::unordered_set<std::string> del;
    std::vector<std::string> add;
    {
      std::ifstream in(argv[3]);
      std::string l;
      while (std::getline(in, l)) {
        if (!l.empty() && l.back()=='\r') l.pop_back();
        if (l.size()>=2 && l[0]=='-') del.insert(l.substr(1));
        else if (l.size()>=2 && l[0]=='+') add.push_back(l.substr(1));
      }
    }
    std::ifstream in(argv[2]);
    std::ofstream out(argv[4]);
    if (!in || !out) { std::fprintf(stderr, "shav-db: файлы не открываются\n"); return 2; }
    std::string l;
    while (std::getline(in, l)) {
      if (!l.empty() && l.back()=='\r') l.pop_back();
      if (del.count(l)) continue;
      out << l << "\n";
    }
    for (const auto& a : add) out << a << "\n";
    return 0;
  }

  if (cmd=="dedup") {
    need(2);
    long rm=0, kp=0;
    dedup_run(argv[2], argv[3], rm, kp);
    std::printf("removed=%ld kept=%ld\n", rm, kp);
    return 0;
  }

  std::fprintf(stderr, "shav-db: неизвестная команда: %s\n", cmd.c_str());
  return 2;
}
