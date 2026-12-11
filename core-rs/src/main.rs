// core-rs/src/main.rs — ядро СКАНА shav-scan 0.5.1 (Rust, только stdlib).
// Версия ядра своя и не совпадает с версией связки shav.
#![allow(dead_code)]
// Роли: скан здесь; база — core-cpp (bin/shav-db); карантин/сеть/события — sh-связка пускача.
// Компоненты: sha256, mini-regex (NFA/Pike VM), база сигнатур, сканер, карантин, selftest.
// Протокол вывода — тот же, что у C++-ядра (теги, разделитель \t):
//   DB / THREAT / SKIP / PROG / DONE / SELFTEST / ERR
// Коды возврата: 0 — чисто, 1 — найдены угрозы, 2 — ошибка.

use std::collections::HashMap;
use std::env;
use std::fs;
use std::fs::OpenOptions;
use std::io::{Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::exit;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

// ================================================================ sha256
const SHA_K: [u32; 64] = [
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
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

struct Sha256 {
    h: [u32; 8],
    len: u64,
    buf: [u8; 64],
    bl: usize,
}

impl Sha256 {
    fn new() -> Self {
        Sha256 {
            h: [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19],
            len: 0, buf: [0; 64], bl: 0,
        }
    }

    fn transform(&mut self, p: &[u8]) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([p[4 * i], p[4 * i + 1], p[4 * i + 2], p[4 * i + 3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let (mut a, mut b, mut c, mut d) = (self.h[0], self.h[1], self.h[2], self.h[3]);
        let (mut e, mut f, mut g, mut hh) = (self.h[4], self.h[5], self.h[6], self.h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ (!e & g);
            let t1 = hh.wrapping_add(s1).wrapping_add(ch)
                .wrapping_add(SHA_K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g; g = f; f = e; e = d.wrapping_add(t1);
            d = c; c = b; b = a; a = t1.wrapping_add(t2);
        }
        self.h[0] = self.h[0].wrapping_add(a);
        self.h[1] = self.h[1].wrapping_add(b);
        self.h[2] = self.h[2].wrapping_add(c);
        self.h[3] = self.h[3].wrapping_add(d);
        self.h[4] = self.h[4].wrapping_add(e);
        self.h[5] = self.h[5].wrapping_add(f);
        self.h[6] = self.h[6].wrapping_add(g);
        self.h[7] = self.h[7].wrapping_add(hh);
    }

    fn update(&mut self, mut p: &[u8]) {
        self.len = self.len.wrapping_add(p.len() as u64);
        while !p.is_empty() {
            let take = usize::min(64 - self.bl, p.len());
            self.buf[self.bl..self.bl + take].copy_from_slice(&p[..take]);
            self.bl += take;
            p = &p[take..];
            if self.bl == 64 {
                let b = self.buf;
                self.transform(&b);
                self.bl = 0;
            }
        }
    }

    fn hex(mut self) -> String {
        let bits = self.len.wrapping_mul(8);
        self.update(&[0x80]);
        while self.bl != 56 {
            self.update(&[0]);
        }
        let lb = bits.to_be_bytes();
        self.buf[56..64].copy_from_slice(&lb);
        let b = self.buf;
        self.transform(&b);
        self.bl = 0;
        let mut out = String::with_capacity(64);
        for x in self.h.iter() {
            out.push_str(&format!("{:08x}", x));
        }
        out
    }
}

fn sha256_bytes(data: &[u8]) -> String {
    let mut s = Sha256::new();
    s.update(data);
    s.hex()
}

fn sha256_file(path: &str, cap: u64) -> Option<String> {
    let mut f = fs::File::open(path).ok()?;
    let mut s = Sha256::new();
    let mut chunk = [0u8; 65536];
    let mut total: u64 = 0;
    loop {
        let n = f.read(&mut chunk).ok()?;
        if n == 0 { break; }
        if cap > 0 && total + n as u64 > cap {
            s.update(&chunk[..(cap - total) as usize]);
            break;
        }
        s.update(&chunk[..n]);
        total += n as u64;
    }
    Some(s.hex())
}

// ================================================================ mini-regex (Pike VM)
// Поддержка, достаточная для сигнатур: литералы, '.', экранирование, классы [..]
// с диапазонами и POSIX-классами ([[:space:]] и др.), группы (…), альтернатива |,
// квантификаторы * + ? {m} {m,} {m,n}, якоря ^ $.

#[derive(Clone)]
enum Node {
    Lit(char),
    Any,
    Class { neg: bool, ranges: Vec<(char, char)> },
    Start,
    End,
    Group(Vec<Vec<Node>>),
    Repeat { node: Box<Node>, min: u32, max: u32 },
}

enum Inst {
    Char { neg: bool, ranges: Vec<(char, char)> },
    Any,
    Split(usize, usize),
    Jmp(usize),
    Match,
    AssertStart,
    AssertEnd,
}

fn posix_ranges(name: &str) -> Option<Vec<(char, char)>> {
    Some(match name {
        "space" => vec![(' ', ' '), ('\t', '\t'), ('\r', '\r'), ('\n', '\n'), ('\x0b', '\x0c')],
        "alpha" => vec![('A', 'Z'), ('a', 'z')],
        "digit" => vec![('0', '9')],
        "alnum" => vec![('0', '9'), ('A', 'Z'), ('a', 'z')],
        "lower" => vec![('a', 'z')],
        "upper" => vec![('A', 'Z')],
        "xdigit" => vec![('0', '9'), ('A', 'F'), ('a', 'f')],
        _ => return None,
    })
}

fn cls_match(neg: bool, ranges: &[(char, char)], c: char) -> bool {
    let inside = ranges.iter().any(|&(lo, hi)| c >= lo && c <= hi);
    inside != neg
}

fn escape_char(e: char) -> char {
    match e {
        'n' => '\n', 't' => '\t', 'r' => '\r',
        other => other,
    }
}

struct ParseErr(String);

fn parse_alt(ch: &[char], pos: &mut usize) -> Result<Vec<Vec<Node>>, ParseErr> {
    let mut alts = Vec::new();
    alts.push(parse_seq(ch, pos)?);
    while *pos < ch.len() && ch[*pos] == '|' {
        *pos += 1;
        alts.push(parse_seq(ch, pos)?);
    }
    Ok(alts)
}

fn parse_seq(ch: &[char], pos: &mut usize) -> Result<Vec<Node>, ParseErr> {
    let mut out: Vec<Node> = Vec::new();
    while *pos < ch.len() {
        let c = ch[*pos];
        if c == '|' || c == ')' { break; }
        let atom = parse_atom(ch, pos)?;
        out.push(apply_quant(atom, ch, pos)?);
    }
    Ok(out)
}

fn apply_quant(atom: Node, ch: &[char], pos: &mut usize) -> Result<Node, ParseErr> {
    if *pos >= ch.len() { return Ok(atom); }
    match ch[*pos] {
        '*' => { *pos += 1; Ok(Node::Repeat { node: Box::new(atom), min: 0, max: u32::MAX }) }
        '+' => { *pos += 1; Ok(Node::Repeat { node: Box::new(atom), min: 1, max: u32::MAX }) }
        '?' => { *pos += 1; Ok(Node::Repeat { node: Box::new(atom), min: 0, max: 1 }) }
        '{' => {
            let save = *pos;
            *pos += 1;
            let mut min_s = String::new();
            while *pos < ch.len() && ch[*pos].is_ascii_digit() {
                min_s.push(ch[*pos]); *pos += 1;
            }
            if min_s.is_empty() { *pos = save; return Ok(atom); }
            let min: u32 = min_s.parse().map_err(|_| ParseErr("плохой {m,n}".into()))?;
            let mut max = min;
            if *pos < ch.len() && ch[*pos] == ',' {
                *pos += 1;
                let mut max_s = String::new();
                while *pos < ch.len() && ch[*pos].is_ascii_digit() {
                    max_s.push(ch[*pos]); *pos += 1;
                }
                max = if max_s.is_empty() {
                    u32::MAX
                } else {
                    max_s.parse().map_err(|_| ParseErr("плохой {m,n}".into()))?
                };
            }
            if *pos < ch.len() && ch[*pos] == '}' {
                *pos += 1;
                // лимиты повтора: {m,n} разворачивается в n инструкций, и база
                // из сети с a{1,2000000} иначе съедает память/время.
                // max == u32::MAX — это {m,} (без верхней границы), не предел.
                if min > 4096 || (max != u32::MAX && max.saturating_sub(min) > 1024) {
                    return Err(ParseErr("повтор {m,n} слишком большой".into()));
                }
                Ok(Node::Repeat { node: Box::new(atom), min, max })
            } else {
                *pos = save;
                Ok(atom)
            }
        }
        _ => Ok(atom),
    }
}

fn parse_atom(ch: &[char], pos: &mut usize) -> Result<Node, ParseErr> {
    let c = ch[*pos];
    match c {
        '(' => {
            *pos += 1;
            // (?: ... ) — незахватывающая группа: содержимое разбираем как группу
            if *pos + 1 < ch.len() && ch[*pos] == '?' && ch[*pos + 1] == ':' {
                *pos += 2;
            }
            let alts = parse_alt(ch, pos)?;
            if *pos >= ch.len() || ch[*pos] != ')' {
                return Err(ParseErr("нет закрывающей )".into()));
            }
            *pos += 1;
            Ok(Node::Group(alts))
        }
        '[' => parse_class(ch, pos),
        '.' => { *pos += 1; Ok(Node::Any) }
        '^' => { *pos += 1; Ok(Node::Start) }
        '$' => { *pos += 1; Ok(Node::End) }
        '\\' => {
            *pos += 1;
            if *pos >= ch.len() {
                return Err(ParseErr("обрыв после \\".into()));
            }
            let e = ch[*pos]; *pos += 1;
            Ok(Node::Lit(escape_char(e)))
        }
        '*' | '+' | '?' => Err(ParseErr("квантификатор без атома".into())),
        _ => { *pos += 1; Ok(Node::Lit(c)) }
    }
}

fn parse_class(ch: &[char], pos: &mut usize) -> Result<Node, ParseErr> {
    *pos += 1; // '['
    let mut neg = false;
    if *pos < ch.len() && ch[*pos] == '^' { neg = true; *pos += 1; }
    let mut ranges: Vec<(char, char)> = Vec::new();
    let mut first = true;
    while *pos < ch.len() {
        if ch[*pos] == '[' && *pos + 1 < ch.len() && ch[*pos + 1] == ':' {
            let mut p2 = *pos + 2;
            let mut name = String::new();
            while p2 < ch.len() && ch[p2].is_ascii_alphabetic() {
                name.push(ch[p2]); p2 += 1;
            }
            if p2 + 1 < ch.len() && ch[p2] == ':' && ch[p2 + 1] == ']' {
                if let Some(r) = posix_ranges(&name) {
                    ranges.extend(r);
                    *pos = p2 + 2;
                    first = false;
                    continue;
                }
            }
            // не POSIX-класс — '[' трактуем как литерал
        }
        let c = ch[*pos];
        if c == ']' && !first {
            *pos += 1;
            return Ok(Node::Class { neg, ranges });
        }
        first = false;
        *pos += 1;
        let lo = if c == '\\' {
            if *pos >= ch.len() { return Err(ParseErr("обрыв в классе".into())); }
            let e = ch[*pos]; *pos += 1;
            escape_char(e)
        } else { c };
        if *pos + 1 < ch.len() && ch[*pos] == '-' && ch[*pos + 1] != ']' {
            *pos += 1;
            let hc = ch[*pos]; *pos += 1;
            let hi = if hc == '\\' {
                if *pos >= ch.len() { return Err(ParseErr("обрыв в классе".into())); }
                let e = ch[*pos]; *pos += 1;
                escape_char(e)
            } else { hc };
            ranges.push((lo, hi));
        } else {
            ranges.push((lo, lo));
        }
    }
    Err(ParseErr("нет закрывающей ]".into()))
}

// --- предфильтр: обязательные литералы (sound-необходимое условие) ---
enum Pred {
    Lit(String),           // должна встретиться подстрока
    AnyOf(Vec<String>),    // хотя бы одна из подстрок
}

fn required(branch: &[Node]) -> Vec<Pred> {
    let mut out: Vec<Pred> = Vec::new();
    let mut lit = String::new();
    for n in branch {
        match n {
            Node::Lit(c) => lit.push(*c),
            Node::Class { .. } | Node::Any => {
                if !lit.is_empty() { out.push(Pred::Lit(std::mem::take(&mut lit))); }
            }
            Node::Start | Node::End => {
                // якорь рвёт непрерывность: накопленное требуем как отдельную подстроку
                if !lit.is_empty() { out.push(Pred::Lit(std::mem::take(&mut lit))); }
            }
            Node::Repeat { node, min, .. } => {
                if *min >= 1 {
                    // литералы до повторa — отдельная подстрока, иначе склеятся с последующими
                    if !lit.is_empty() { out.push(Pred::Lit(std::mem::take(&mut lit))); }
                    out.extend(required(std::slice::from_ref(node.as_ref())));
                } else if !lit.is_empty() {
                    out.push(Pred::Lit(std::mem::take(&mut lit)));
                }
            }
            Node::Group(alts) => {
                if !lit.is_empty() { out.push(Pred::Lit(std::mem::take(&mut lit))); }
                let subs: Vec<Vec<Pred>> = alts.iter().map(|b| required(b)).collect();
                // Sound-упрощение: если каждая ветка даёт ровно один Lit — AnyOf
                let mut singles: Vec<String> = Vec::new();
                let mut ok = true;
                for s in &subs {
                    if s.len() == 1 {
                        if let Pred::Lit(x) = &s[0] { singles.push(x.clone()); } else { ok = false; break; }
                    } else { ok = false; break; }
                }
                if ok && !singles.is_empty() {
                    out.push(Pred::AnyOf(singles));
                }
            }
        }
    }
    if !lit.is_empty() { out.push(Pred::Lit(lit)); }
    out
}

pub struct Re {
    pre: Vec<Vec<Pred>>,
    prog: Vec<Inst>,
}

fn compile_node(n: &Node, prog: &mut Vec<Inst>) {
    match n {
        Node::Lit(c) => prog.push(Inst::Char { neg: false, ranges: vec![(*c, *c)] }),
        Node::Any => prog.push(Inst::Any),
        Node::Class { neg, ranges } => prog.push(Inst::Char { neg: *neg, ranges: ranges.clone() }),
        Node::Start => prog.push(Inst::AssertStart),
        Node::End => prog.push(Inst::AssertEnd),
        Node::Group(alts) => {
            let mut jmps = Vec::new();
            for (i, alt) in alts.iter().enumerate() {
                if i + 1 < alts.len() {
                    let sp = prog.len();
                    prog.push(Inst::Split(0, 0));
                    let bs = prog.len();
                    for node in alt { compile_node(node, prog); }
                    let j = prog.len();
                    prog.push(Inst::Jmp(0));
                    jmps.push(j);
                    let nx = prog.len();
                    prog[sp] = Inst::Split(bs, nx);
                } else {
                    for node in alt { compile_node(node, prog); }
                }
            }
            let end = prog.len();
            for j in jmps { prog[j] = Inst::Jmp(end); }
        }
        Node::Repeat { node, min, max } => {
            let child = (**node).clone();
            match (*min, *max) {
                (0, u32::MAX) => {
                    let l1 = prog.len();
                    prog.push(Inst::Split(0, 0));
                    let l2 = prog.len();
                    compile_node(&child, prog);
                    prog.push(Inst::Jmp(l1));
                    let l3 = prog.len();
                    prog[l1] = Inst::Split(l2, l3);
                }
                (1, u32::MAX) => {
                    let l1 = prog.len();
                    compile_node(&child, prog);
                    let sp = prog.len();
                    prog.push(Inst::Split(0, 0));
                    let l2 = prog.len();
                    prog[sp] = Inst::Split(l1, l2);
                }
                (0, 1) => {
                    let sp = prog.len();
                    prog.push(Inst::Split(0, 0));
                    let cs = prog.len();
                    compile_node(&child, prog);
                    let end = prog.len();
                    prog[sp] = Inst::Split(cs, end);
                }
                (m, u32::MAX) => {
                    for _ in 0..m { compile_node(&child, prog); }
                    let star = Node::Repeat { node: Box::new(child.clone()), min: 0, max: u32::MAX };
                    compile_node(&star, prog);
                }
                (m, n) => {
                    for _ in 0..m { compile_node(&child, prog); }
                    let mut sps = Vec::new();
                    for _ in m..n {
                        let sp = prog.len();
                        prog.push(Inst::Split(0, 0));
                        sps.push(sp);
                        compile_node(&child, prog);
                    }
                    let end = prog.len();
                    for sp in sps { prog[sp] = Inst::Split(sp + 1, end); }
                }
            }
        }
    }
}

/// Максимальная глубина вложенности групп вне классов символов.
/// Дешёвая проверка до рекурсивного разбора — защита от переполнения стека.
fn nesting_depth(pat: &str) -> usize {
    let mut depth = 0usize;
    let mut max = 0usize;
    let mut esc = false;
    let mut cls = false;
    for c in pat.chars() {
        if esc { esc = false; continue; }
        match c {
            '\\' => esc = true,
            '[' if !cls => cls = true,
            ']' if cls => cls = false,
            '(' if !cls => { depth += 1; if depth > max { max = depth; } }
            ')' if !cls => { depth = depth.saturating_sub(1); }
            _ => {}
        }
    }
    max
}

impl Re {
    fn parse(pat: &str) -> Result<Re, String> {
        // глубина вложенности ограничена: рекурсивный разбор и компиляция
        // иначе взрывают стек на базе из сети/каталога источников
        if nesting_depth(pat) > 64 {
            return Err("слишком глубокая вложенность скобок (лимит 64)".into());
        }
        let chars: Vec<char> = pat.chars().collect();
        let mut pos = 0usize;
        let alts = parse_alt(&chars, &mut pos).map_err(|e| e.0)?;
        if pos != chars.len() {
            return Err("лишняя закрывающая )".into());
        }
        let pre: Vec<Vec<Pred>> = alts.iter().map(|b| required(b)).collect();
        let mut prog = Vec::new();
        // все ветки как одна группа
        let group = Node::Group(alts);
        compile_node(&group, &mut prog);
        if prog.len() > 65536 {
            return Err(format!("слишком большая программа ({} инструкций, лимит 65536)",
                               prog.len()));
        }
        prog.push(Inst::Match);
        Ok(Re { pre, prog })
    }

    fn pre_ok(&self, text: &str) -> bool {
        if self.pre.is_empty() { return true; }
        self.pre.iter().any(|preds| {
            preds.iter().all(|p| match p {
                Pred::Lit(s) => text.contains(s.as_str()),
                Pred::AnyOf(v) => v.iter().any(|s| text.contains(s.as_str())),
            })
        })
    }

    fn is_match(&self, s: &[char]) -> bool {
        let n = self.prog.len();
        let mut clist: Vec<usize> = Vec::with_capacity(n);
        let mut nlist: Vec<usize> = Vec::with_capacity(n);
        let mut onlist = vec![false; n];
        let len = s.len();
        for pos in 0..=len {
            // новое поколение потоков: сбрасываем visited целиком,
            // иначе Split/Jmp остаются помеченными и переходы теряются
            for m in onlist.iter_mut() { *m = false; }
            add_thread(&self.prog, &mut clist, &mut onlist, 0, s, pos);
            if clist.iter().any(|&pc| matches!(self.prog[pc], Inst::Match)) {
                return true;
            }
            if pos == len { break; }
            let c = s[pos];
            for &pc in &clist {
                match &self.prog[pc] {
                    Inst::Char { neg, ranges } => {
                        if cls_match(*neg, ranges, c) {
                            add_thread(&self.prog, &mut nlist, &mut onlist, pc + 1, s, pos + 1);
                        }
                    }
                    Inst::Any => {
                        if c != '\n' {
                            add_thread(&self.prog, &mut nlist, &mut onlist, pc + 1, s, pos + 1);
                        }
                    }
                    _ => {}
                }
            }
            std::mem::swap(&mut clist, &mut nlist);
            nlist.clear();
        }
        false
    }
}

fn add_thread(prog: &[Inst], list: &mut Vec<usize>, onlist: &mut [bool], mut pc: usize, s: &[char], pos: usize) {
    loop {
        if onlist[pc] { return; }
        onlist[pc] = true;
        match prog[pc] {
            Inst::Jmp(x) => pc = x,
            Inst::Split(x, y) => {
                add_thread(prog, list, onlist, x, s, pos);
                pc = y;
            }
            Inst::AssertStart => { if pos != 0 { return; } pc += 1; }
            Inst::AssertEnd => { if pos != s.len() { return; } pc += 1; }
            _ => { list.push(pc); return; }
        }
    }
}

fn re_is_match(re: &Re, text: &str) -> bool {
    if !re.pre_ok(text) { return false; }
    let chars: Vec<char> = text.chars().collect();
    re.is_match(&chars)
}

// ================================================================ база
struct Sig {
    name: String,
    sev: String,
    re: Re,
}

struct Db {
    total: usize,
    bad: usize,
    hashes: HashMap<String, (String, String)>,
    content: Vec<Sig>,
    name: Vec<Sig>,
}

fn load_db(path: &str) -> Result<Db, String> {
    let text = fs::read_to_string(path)
        .map_err(|_| format!("не найден файл базы: {}", path))?;
    let mut db = Db { total: 0, bad: 0, hashes: HashMap::new(), content: Vec::new(), name: Vec::new() };
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') { continue; }
        // формат: K|паттерн|Имя|sev — паттерн может содержать '|', поэтому
        // разбираем с концов: первый '|' отделяет тип, последние два — имя и severity
        let (kind_s, rest) = match line.split_once('|') { Some(x) => x, None => { db.bad += 1; continue } };
        let kind = kind_s.to_uppercase();
        let (rest2, sev) = match rest.rsplit_once('|') { Some(x) => x, None => { db.bad += 1; continue } };
        let (pat, name) = match rest2.rsplit_once('|') { Some(x) => x, None => { db.bad += 1; continue } };
        match kind.as_str() {
            "H" => {
                let key = pat.to_lowercase();
                if key.len() != 64 { db.bad += 1; continue; }
                db.hashes.insert(key, (name.to_string(), sev.to_string()));
                db.total += 1;
            }
            "R" | "F" => {
                match Re::parse(pat) {
                    Ok(re) => {
                        let sig = Sig { name: name.to_string(), sev: sev.to_string(), re };
                        if kind == "R" { db.content.push(sig); } else { db.name.push(sig); }
                        db.total += 1;
                    }
                    Err(e) => {
                        db.bad += 1;
                        eprintln!("ERR\tбитая сигнатура в базе: {} ({})", name, e);
                    }
                }
            }
            _ => { db.bad += 1; }
        }
    }
    Ok(db)
}

fn print_db_line(db: &Db) {
    println!("DB\ttotal={}\thash={}\tregex={}\tname={}",
             db.total, db.hashes.len(), db.content.len(), db.name.len());
}

// ================================================================ утилиты
fn now_utc() -> String {
    let secs = SystemTime::now().duration_since(UNIX_EPOCH)
        .unwrap_or_default().as_secs() as i64;
    let days = secs.div_euclid(86400);
    let rem = secs.rem_euclid(86400);
    let (hh, mi, ss) = (rem / 3600, (rem % 3600) / 60, rem % 60);
    let z = days + 719468;
    let era = z.div_euclid(146097);
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let mut y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    if m <= 2 { y += 1; }
    format!("{:04}-{:02}-{:02} {:02}:{:02}:{:02}", y, m, d, hh, mi, ss)
}

fn sanitize(s: &str) -> String {
    let mut r: String = s.chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '.' || c == '_' || c == '-' { c } else { '_' })
        .collect();
    if r.is_empty() { r = "file".into(); }
    r
}

fn err_out(msg: &str) {
    eprintln!("ERR\t{}", msg);
}

// ================================================================ карантин
fn manifest_path(qu_dir: &str) -> String {
    format!("{}/manifest.db", qu_dir)
}

fn manifest_read(qu_dir: &str) -> Vec<Vec<String>> {
    let mut rows = Vec::new();
    if let Ok(text) = fs::read_to_string(manifest_path(qu_dir)) {
        for line in text.lines() {
            if line.is_empty() { continue; }
            rows.push(line.split('|').map(|s| s.to_string()).collect());
        }
    }
    rows
}

fn manifest_write(qu_dir: &str, rows: &[Vec<String>]) {
    let mut out = String::new();
    for r in rows {
        out.push_str(&r.join("|"));
        out.push('\n');
    }
    let _ = fs::write(manifest_path(qu_dir), out);
}

fn quarantine_add(f: &str, signame: &str, qu_dir: &str) -> bool {
    let _ = fs::create_dir_all(qu_dir);
    let base = sanitize(&Path::new(f).file_name().map(|s| s.to_string_lossy().to_string()).unwrap_or_default());
    let mut id = format!("{}-{}", SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs(), base);
    let mut n = 0;
    while Path::new(&format!("{}/{}", qu_dir, id)).exists() {
        n += 1;
        id = format!("{}-{}_{}", SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs(), base, n);
    }
    let dst = format!("{}/{}", qu_dir, id);
    if fs::rename(f, &dst).is_err() {
        if fs::copy(f, &dst).is_err() {
            err_out(&format!("не удалось поместить в карантин: {}", f));
            return false;
        }
        let _ = fs::remove_file(f);
    }
    if let Ok(md) = fs::metadata(&dst) {
        let mut p = md.permissions();
        p.set_mode(0);
        let _ = fs::set_permissions(&dst, p);
    }
    if let Ok(mut mf) = OpenOptions::new().create(true).append(true).open(manifest_path(qu_dir)) {
        let _ = writeln!(mf, "{}|{}|{}|{}", id, f, signame, now_utc());
    }
    println!("QMOV\t{}\t{}", f, id);
    true
}

// ================================================================ сканер
struct Options {
    db: String,
    qu_dir: String,
    progress: bool,
    max_bytes: u64,
    regex_bytes: usize,
    // #125: fast — только хэши и имена; deep — плюс regex по содержимому
    profile: String,
}

#[derive(Default)]
struct Stats {
    scanned: i64,
    skipped: i64,
    threats: i64,
}

fn path_excluded(p: &str, qu_dir: &str) -> bool {
    let q = qu_dir.trim_end_matches('/');
    if q.is_empty() { return false; }
    Path::new(p).starts_with(q)
}

fn emit_threat(path: &str, name: &str, sev: &str, typ: &str, detail: &str) {
    println!("THREAT\t{}\t{}\t{}\t{}\t{}", path, name, sev, typ, detail);
}

// ==== FORGE: модули ядра (константы выставляет tools/coreforge.py) ====
// Каждый модуль можно выключить при генерации своего ядра (shav forge).
pub const MOD_HASH: bool = true;      // sha256-сигнатуры (H|)
pub const MOD_REGEX: bool = true;     // regex по содержимому (R|)
pub const MOD_NAME: bool = true;      // regex по имени файла (F|)
pub const MOD_PROGRESS: bool = true;  // строки PROG/SKIP для TUI
pub const MOD_SELFTEST: bool = true;  // самопроверка
pub const MOD_ENTROPY: bool = true;   // эвристика энтропии (упаковщики)
pub const MOD_ELF: bool = true;       // ELF-сегменты W+X
pub const MOD_DBL: bool = true;       // двойное расширение (photo.jpg.exe)

/// Энтропия Шеннона первых cap байт: 0.0..8.0. Упаковщики/шифрованные
/// вставки дают >= 7.2. Файлы короче 4 КиБ не оцениваем — шум.
fn entropy_head(path: &str, cap: usize) -> Option<f64> {
    let mut f = fs::File::open(path).ok()?;
    let mut buf = vec![0u8; cap];
    let mut got = 0usize;
    while got < cap {
        let n = match f.read(&mut buf[got..]) { Ok(0) => break, Ok(n) => n, Err(_) => break };
        got += n;
    }
    if got < 4096 { return None; }
    let mut hist = [0u64; 256];
    for &b in &buf[..got] { hist[b as usize] += 1; }
    let n = got as f64;
    let mut h = 0f64;
    for &c in hist.iter() {
        if c > 0 { let p = c as f64 / n; h -= p * p.log2(); }
    }
    Some(h)
}

/// ELF с сегментом PT_LOAD, у которого одновременно W и X — признак
/// упаковщика или инжекта. Разбираем program headers ELF32/ELF64 вручную.
fn elf_wx(path: &str) -> Option<bool> {
    let mut f = fs::File::open(path).ok()?;
    let mut head = vec![0u8; 1024 * 1024];
    let mut got = 0usize;
    while got < head.len() {
        let n = match f.read(&mut head[got..]) { Ok(0) => break, Ok(n) => n, Err(_) => break };
        got += n;
    }
    if got < 52 || head[0..4] != [0x7f, b'E', b'L', b'F'] { return None; }
    let rd = |off: usize, len: usize| -> Option<u64> {
        // checked_add: у крафтового заголовка off+len может переполнить usize,
        // и без проверки чтение head[off+i] паникует (DoS на повреждённом файле)
        let end = off.checked_add(len)?;
        if end > got { return None; }
        let mut v: u64 = 0;
        for i in (0..len).rev() { v = (v << 8) | head[off + i] as u64; }
        Some(v)
    };
    let is64 = head[4] == 2;
    let (phoff, phentsize, phnum) = if is64 {
        (rd(0x20, 8)?, rd(0x36, 2)? as usize, rd(0x38, 2)? as usize)
    } else {
        (rd(0x1C, 4)?, rd(0x2A, 2)? as usize, rd(0x2C, 2)? as usize)
    };
    if phnum == 0 || phnum > 96 || phentsize == 0 { return None; }
    for i in 0..phnum {
        // checked_*: переполнение адреса таблицы сегментов — не повод паниковать
        let base = (phoff as usize).checked_add(i.checked_mul(phentsize)?)?;
        if rd(base, 4)? != 1 { continue; } // PT_LOAD
        let flags = if is64 { rd(base.checked_add(4)?, 4)? }
                    else { rd(base.checked_add(24)?, 4)? };
        if flags & 0x1 != 0 && flags & 0x2 != 0 { return Some(true); } // X и W
    }
    Some(false)
}

/// Двойное расширение (photo.jpg.exe) — классика социальной инженерии.
fn is_double_ext(name: &str) -> bool {
    let low = name.to_lowercase();
    let parts: Vec<&str> = low.split('.').collect();
    if parts.len() < 3 { return false; }
    const EXEC: [&str; 11] = ["exe","scr","com","pif","bat","cmd","js","jse","vbs","vbe","ps1"];
    const SAFE: [&str; 14] = ["jpg","jpeg","png","gif","bmp","pdf","txt","doc","docx","xls","xlsx","mp3","mp4","avi"];
    if !EXEC.contains(&parts[parts.len() - 1]) { return false; }
    parts[1..parts.len() - 1].iter().any(|p| SAFE.contains(p))
}

fn scan_file(path: &str, db: &Db, o: &Options) -> i32 {
    if MOD_PROGRESS { println!("PROG\t{}", path); }
    if path_excluded(path, &o.qu_dir) { return 0; }
    let md = match fs::metadata(path) {
        Ok(m) => m,
        Err(_) => return 0,
    };
    if !md.is_file() { return 0; }
    let size = md.len();
    if size > o.max_bytes {
        if MOD_PROGRESS && o.progress {
            println!("SKIP\t{}\tкрупный файл ({} байт)", path, size);
        }
        return 0;
    }
    let hex = match sha256_file(path, o.max_bytes) {
        Some(h) => h,
        None => {
            if MOD_PROGRESS && o.progress { println!("SKIP\t{}\tне читается", path); }
            return 0;
        }
    };
    let mut found = 0i32;
    if MOD_HASH {
        if let Some((name, sev)) = db.hashes.get(&hex) {
            emit_threat(path, name, sev, "hash", &hex);
            found += 1;
        }
    }
    if MOD_REGEX && o.profile != "fast" && !db.content.is_empty() {
        if let Ok(mut f) = fs::File::open(path) {
            let want = usize::min(o.regex_bytes, size as usize);
            let mut buf = vec![0u8; want];
            let mut got = 0usize;
            while got < want {
                let n = match f.read(&mut buf[got..]) { Ok(n) => n, Err(_) => break };
                if n == 0 { break; }
                got += n;
            }
            if got > 0 {
                let text = String::from_utf8_lossy(&buf[..got]).to_string();
                let chars: Vec<char> = text.chars().collect();
                for sig in &db.content {
                    if sig.re.pre_ok(&text) && sig.re.is_match(&chars) {
                        emit_threat(path, &sig.name, &sig.sev, "content", "regex");
                        found += 1;
                    }
                }
            }
        }
    }
    if MOD_NAME && !db.name.is_empty() {
        let base = Path::new(path).file_name().map(|s| s.to_string_lossy().to_string()).unwrap_or_default();
        let chars: Vec<char> = base.chars().collect();
        for sig in &db.name {
            if sig.re.pre_ok(&base) && sig.re.is_match(&chars) {
                emit_threat(path, &sig.name, &sig.sev, "name", "regex");
                found += 1;
            }
        }
    }
    // --- эвристики: только если сигнатуры молчат (неизвестные угрозы).
    // В профиле fast не запускаются — паритет с py-ядром (#125) ---
    if found == 0 && o.profile != "fast" {
        let base = Path::new(path).file_name().map(|s| s.to_string_lossy().to_string()).unwrap_or_default();
        if MOD_DBL && is_double_ext(&base) {
            emit_threat(path, "Heuristic.Double-Ext", "low", "heuristic", "двойное расширение");
            found += 1;
        }
        if MOD_ELF {
            if let Some(true) = elf_wx(path) {
                emit_threat(path, "Heuristic.ELF-WX", "medium", "heuristic", "сегмент W+X");
                found += 1;
            }
        }
        if MOD_ENTROPY {
            if let Some(h) = entropy_head(path, 256 * 1024) {
                if h >= 7.5 {
                    emit_threat(path, "Heuristic.Packed", "medium", "heuristic", &format!("энтропия {h:.2}"));
                    found += 1;
                } else if h >= 7.2 {
                    emit_threat(path, "Heuristic.High-Entropy", "low", "heuristic", &format!("энтропия {h:.2}"));
                    found += 1;
                }
            }
        }
    }
    found
}

fn scan_dir(dir: &Path, db: &Db, o: &Options, st: &mut Stats) {
    let rd = match fs::read_dir(dir) {
        Ok(r) => r,
        Err(_) => { st.skipped += 1; return; }
    };
    for entry in rd {
        let entry = match entry { Ok(e) => e, Err(_) => { st.skipped += 1; continue; } };
        let p: PathBuf = entry.path();
        let meta = match fs::symlink_metadata(&p) { Ok(m) => m, Err(_) => { st.skipped += 1; continue; } };
        let ps = p.to_string_lossy().to_string();
        if meta.file_type().is_symlink() {
            st.skipped += 1;
            if MOD_PROGRESS && o.progress { println!("SKIP\t{}\tсимвольная ссылка", ps); }
            continue;
        }
        if meta.is_dir() {
            if path_excluded(&ps, &o.qu_dir) { continue; }
            scan_dir(&p, db, o, st);
        } else if meta.is_file() {
            st.scanned += 1;
            st.threats += scan_file(&ps, db, o) as i64;
        } else {
            st.skipped += 1;
        }
    }
}

fn scan_path(target: &str, db: &Db, o: &Options) -> Stats {
    let mut st = Stats::default();
    let p = Path::new(target);
    if p.is_file() {
        st.scanned = 1;
        st.threats = scan_file(target, db, o) as i64;
        return st;
    }
    if !p.is_dir() {
        err_out(&format!("нет такого файла или папки: {}", target));
        exit(2);
    }
    scan_dir(p, db, o, &mut st);
    st
}

// ================================================================ selftest
const EICAR: &str = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*";

fn selftest(o: &Options) -> i32 {
    let mut fails = 0;
    macro_rules! rep {
        ($what:expr, $ok:expr) => {
            println!("SELFTEST\t{}\t{}", $what, if $ok { "ok" } else { "fail" });
            if !$ok { fails += 1; }
        };
    }
    rep!("sha256-empty", sha256_bytes(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    rep!("sha256-abc", sha256_bytes(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    rep!("sha256-eicar", sha256_bytes(EICAR.as_bytes()) == "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f");

    let db = match load_db(&o.db) {
        Ok(d) => d,
        Err(e) => { err_out(&e); return 2; }
    };
    rep!("db-load", db.total >= 3);
    rep!("db-no-bad", db.bad == 0);
    rep!("regex-eicar-str", {
        match Re::parse("[E]ICAR-STANDARD-ANTIVIRUS-TEST-FILE") {
            Ok(re) => re_is_match(&re, EICAR),
            Err(_) => false,
        }
    });
    rep!("regex-webshell", {
        match Re::parse(r"<\?php[[:space:]]*(eval|assert|system|passthru|shell_exec)[[:space:]]*\(") {
            Ok(re) => {
                let t = "<?php eval($_POST['x']);";
                let ok = re_is_match(&re, t);
                if !ok {
                    eprintln!("ERR\tотладка webshell: pre_ok={}", re.pre_ok(t));
                }
                ok
            }
            Err(e) => { eprintln!("ERR\tотладка webshell parse: {}", e); false }
        }
    });
    rep!("regex-neg", {
        match Re::parse(r"<\?php[[:space:]]*(eval|assert|system|passthru|shell_exec)[[:space:]]*\(") {
            Ok(re) => !re_is_match(&re, "привет, это просто php-файл без вредоносного кода"),
            Err(_) => false,
        }
    });

    let tpl = format!("/tmp/shav-selftest-rs-{}", std::process::id());
    let _ = fs::remove_dir_all(&tpl);
    if fs::create_dir_all(&tpl).is_err() { err_out("mkdtemp"); return 2; }
    let _ = fs::write(format!("{}/eicar.com", tpl), EICAR);
    let _ = fs::write(format!("{}/demo.bin", tpl), "shav-demo-threat");
    let _ = fs::write(format!("{}/clean.txt", tpl), "привет, мир\n");

    let so = Options {
        db: o.db.clone(),
        qu_dir: o.qu_dir.clone(),
        progress: false,
        max_bytes: o.max_bytes,
        regex_bytes: o.regex_bytes,
        profile: "deep".into(),
    };
    let st = scan_path(&tpl, &db, &so);
    rep!("scan-threats", st.threats >= 3);

    let tpl2 = format!("/tmp/shav-clean-rs-{}", std::process::id());
    let _ = fs::remove_dir_all(&tpl2);
    if fs::create_dir_all(&tpl2).is_ok() {
        let _ = fs::write(format!("{}/ok.txt", tpl2), "обычный текст");
        let s2 = scan_path(&tpl2, &db, &so);
        rep!("scan-clean", s2.threats == 0);
    }
    let _ = fs::remove_dir_all(&tpl);
    let _ = fs::remove_dir_all(&tpl2);
    println!("SELFTEST\tRESULT\t{}", if fails == 0 { "OK" } else { "FAIL" });
    if fails == 0 { 0 } else { 1 }
}

// ================================================================ команды
fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.is_empty() {
        err_out("укажите команду: scan|check|selftest|version");
        exit(2);
    }
    let cmd = args[0].clone();
    let mut o = Options {
        db: "db/signatures.db".into(),
        qu_dir: "var/quarantine".into(),
        progress: false,
        max_bytes: 200 * 1024 * 1024,
        regex_bytes: 512 * 1024,
        profile: "deep".into(),
    };
    let mut pos: Vec<String> = Vec::new();
    let mut i = 1usize;
    while i < args.len() {
        match args[i].as_str() {
            "--db" => { i += 1; if let Some(v) = args.get(i) { o.db = v.clone(); } }
            "--quar-dir" => { i += 1; if let Some(v) = args.get(i) { o.qu_dir = v.clone(); } }
            "--max-mb" => {
                i += 1;
                if let Some(v) = args.get(i).and_then(|s| s.parse::<u64>().ok()) {
                    o.max_bytes = v * 1024 * 1024;
                }
            }
            "--regex-kb" => {
                i += 1;
                if let Some(v) = args.get(i).and_then(|s| s.parse::<usize>().ok()) {
                    o.regex_bytes = v * 1024;
                }
            }
            "--progress" => o.progress = true,
            "--profile" => {
                i += 1;
                match args.get(i).map(|s| s.as_str()) {
                    Some("fast") | Some("deep") => {
                        o.profile = args[i].clone();
                    }
                    Some(other) => {
                        err_out(&format!("--profile: fast|deep, получено: {}", other));
                        exit(2);
                    }
                    None => { err_out("--profile: нужно fast|deep"); exit(2); }
                }
            }
            // флаги py-ядра (эвристики/кэш): rs их не знает — съедаем со значением
            "--heur" | "--cache" => { i += 1; }
            other => pos.push(other.to_string()),
        }
        i += 1;
    }

    let t0 = Instant::now();

    match cmd.as_str() {
        "version" => {
            println!("shav-scan 0.5.1");
        }
        "selftest" => {
            if !MOD_SELFTEST { err_out("selftest: модуль отключён в этом ядре"); exit(2); }
            exit(selftest(&o))
        }
        "check" => {
            if pos.is_empty() { err_out("check <файл>"); exit(2); }
            let db = match load_db(&o.db) {
                Ok(d) => d,
                Err(e) => { err_out(&e); exit(2); }
            };
            print_db_line(&db);
            let co = Options {
                db: o.db.clone(), qu_dir: o.qu_dir.clone(),
                progress: false,
                max_bytes: o.max_bytes, regex_bytes: o.regex_bytes,
                profile: o.profile.clone(),
            };
            let abs = fs::canonicalize(&pos[0])
                .map(|p| p.to_string_lossy().to_string())
                .unwrap_or_else(|_| pos[0].clone());
            let t = scan_file(&abs, &db, &co);
            let sec = t0.elapsed().as_secs_f64();
            println!("DONE\tscanned=1\tskipped=0\tthreats={}\tseconds={:.3}\tcore=rs\tprofile={}", t, sec, o.profile);
            exit(if t > 0 { 1 } else { 0 });
        }
        "scan" => {
            if pos.is_empty() { err_out("scan <путь>"); exit(2); }
            let db = match load_db(&o.db) {
                Ok(d) => d,
                Err(e) => { err_out(&e); exit(2); }
            };
            print_db_line(&db);
            let st = scan_path(&pos[0], &db, &o);
            let sec = t0.elapsed().as_secs_f64();
            println!("DONE\tscanned={}\tskipped={}\tthreats={}\tseconds={:.3}\tcore=rs\tprofile={}",
                     st.scanned, st.skipped, st.threats, sec, o.profile);
            exit(if st.threats > 0 { 1 } else { 0 });
        }
        other => {
            err_out(&format!("неизвестная команда: {}", other));
            exit(2);
        }
    }
}
